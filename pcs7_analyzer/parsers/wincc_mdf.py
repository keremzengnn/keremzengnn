"""
WinCC OS projesi .mdf: tablo adına göre satır sayıları (tag / alarm / archive tag / dil / kullanıcı / grup).

SQL Server veri sayfası ham ayrıştırması (probes._mdf_rows, wincc_conn ile aynı okuyucu; SQL Server gerekmez, sadece okuma).
Tablo adı çözümü (ÇIKARIM, Confidence LOW): sayfa başlığındaki nesne kimliği (ofset 24, int32) -> sistem tablosu
sysschobjs (nesne kimliği 34) satırındaki ad (sabit alan ofset 0 int32 = kimlik, ilk değişken sütun = ad).
Doğrulama: bu eşleme ancak mevcut wincc_conn mantığında görülen yapıyla tutarlıysa kullanılır, yani MCPTCONNECTION ve
MCPTCHANNELUNIT adları çözülür VE MCPTCHANNELUNIT sayfalarında 18 baytlık sabit alan + 1 nvarchar satırlar görülür.
Tutarsızsa HİÇBİR sayı üretilmez (validated=False); tablo adı / sütun sayısı listesi sadece probe'a (probes.wincc_mdf_probe) gider.

Satır sayısı = tablonun veri sayfalarındaki slot toplamı (ghost kayıt dahil olabilir, ÇIKARIM).
Hangi tablonun hangi metriğe karşılık geldiği (`COUNT_TABLES`) gerçek tablo adı görülmeden DOLDURULMAZ: şu an boş,
yani hiçbir metrik sayılmaz. yapi_tanisi.txt'deki 'WinCC derin' bölümünden gerçek tablo adı teyit edilince buraya eklenir.
Hiçbir hücre değeri okunmaz / saklanmaz (sadece tablo adı ve sayılar).
"""
from __future__ import annotations

import re
import struct
from collections import Counter
from dataclasses import dataclass, field

MAX_MDF = 128 * 1024 * 1024
_SYSSCHOBJS = 34
_ANCHORS = ("MCPTCONNECTION", "MCPTCHANNELUNIT")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$# ]{0,127}$")
_SEGMENT = re.compile(r"(?:alg|tlg)(?:_.*)?\.mdf$", re.I)

METRICS = {"tags_internal": "İç tag", "tags_external": "Dış tag", "alarms": "Alarm", "archive_tags": "Archive tag",
           "languages": "Text library dili", "users": "Kullanıcı", "groups": "Kullanıcı grubu"}
# metrik -> tablo adları (büyük harf). GERÇEK ADLAR görülmeden doldurulmaz (probe -> yapı teyidi -> buraya).
COUNT_TABLES: dict[str, tuple[str, ...]] = {}


@dataclass
class TableInfo:
    name: str
    rows: int                    # veri sayfalarındaki slot toplamı
    ncols: int | None = None     # ayrıştırılabilen satırlardaki sütun sayısı (en sık görülen); yoksa None


@dataclass
class MdfScan:
    validated: bool = False
    tables: dict[str, TableInfo] = field(default_factory=dict)   # AD (büyük harf) -> TableInfo; sadece adı çözülenler
    objects: dict[int, tuple[int, int | None]] = field(default_factory=dict)   # nesne kimliği -> (satır, sütun sayısı)
    n_pages: int = 0


@dataclass
class MdfCounts:
    os_project: str
    source: str                      # .mdf yolu
    validated: bool
    counts: dict[str, int] = field(default_factory=dict)   # sadece COUNT_TABLES ile eşlenen ve okunan metrikler
    n_tables: int = 0


def _dec(v: bytes) -> str | None:
    try:
        s = v.decode("utf-16-le")
    except UnicodeDecodeError:
        return None
    return s if s and s.isprintable() and _IDENT.match(s) else None


def scan_mdf(data: bytes) -> MdfScan:
    """Tablo adı -> satır sayısı / sütun sayısı. Doğrulanamazsa validated=False ve tables boş."""
    from ..probes import _mdf_rows
    res = MdfScan(n_pages=len(data) // 8192)
    slots: Counter = Counter()
    for pg in range(res.n_pages):
        o = pg * 8192
        if data[o + 1] != 1 or struct.unpack_from("<h", data, o + 6)[0] not in (0, 1):
            continue
        slots[struct.unpack_from("<i", data, o + 24)[0]] += struct.unpack_from("<H", data, o + 22)[0]
    names: dict[int, str] = {}
    ncols: dict[int, Counter] = {}
    unit_shape = 0
    obj_of_page: dict[int, int] = {}
    for pg, nc, fx, vals in _mdf_rows(data):
        obj = obj_of_page.get(pg)
        if obj is None:
            obj = obj_of_page[pg] = struct.unpack_from("<i", data, pg * 8192 + 24)[0]
        if obj == _SYSSCHOBJS:
            if vals and len(fx) >= 4:
                n = _dec(vals[0])
                if n:
                    names.setdefault(struct.unpack_from("<i", fx, 0)[0], n)
            continue
        ncols.setdefault(obj, Counter())[nc] += 1
        if len(vals) == 1 and len(fx) == 18:
            ncols[obj]["unit_shape"] += 1
    by_name = {n.upper() for n in names.values()}
    for obj, c in ncols.items():
        if names.get(obj, "").upper() == "MCPTCHANNELUNIT":
            unit_shape = c.get("unit_shape", 0)
    # doğrulama: iki çapa tablo adı çözüldü ve kanal birimi tablosu bilinen satır yapısında
    res.validated = all(a in by_name for a in _ANCHORS) and bool(unit_shape)
    for oid, rows in slots.items():
        c = Counter({k: v for k, v in ncols.get(oid, {}).items() if k != "unit_shape"})
        nc = c.most_common(1)[0][0] if c else None
        res.objects[oid] = (rows, nc)
        if oid in names:
            res.tables[names[oid].upper()] = TableInfo(names[oid], rows, nc)
    return res


def counts_from_scan(scan: MdfScan) -> dict[str, int]:
    """COUNT_TABLES ile eşlenen metrikler. Doğrulanmamış taramada veya tablo yoksa boş."""
    out: dict[str, int] = {}
    if not scan.validated:
        return out
    for metric, tabs in COUNT_TABLES.items():
        found = [scan.tables[t.upper()] for t in tabs if t.upper() in scan.tables]
        if found:
            out[metric] = sum(t.rows for t in found)
    return out


def read_wincc_mdf(src, unknown, os_project_paths: list[str], max_mdf: int = MAX_MDF) -> list[MdfCounts]:
    res: list[MdfCounts] = []
    for osp in os_project_paths:
        pref = (osp + "/") if osp else ""
        osname = osp.rsplit("/", 1)[-1] if osp else "?"
        for e in src.entries:
            low = e.rel.lower()
            if not low.endswith(".mdf") or not e.rel.startswith(pref) or "wincproj" not in low or _SEGMENT.search(e.name):
                continue
            if e.size > max_mdf:
                unknown.add("wincc_mdf", e.rel, f".mdf {e.size} bayt > {max_mdf}: tablo sayıları okunmadı")
                continue
            try:
                scan = scan_mdf(src.read_bytes(e.rel))
            except Exception as ex:  # noqa: BLE001
                unknown.add("wincc_mdf", e.rel, f".mdf okunamadı ({type(ex).__name__}: {ex})")
                continue
            if not scan.validated:          # Tag Management şeması görülmedi / doğrulanamadı: sayı yok
                continue
            counts = counts_from_scan(scan)
            if not COUNT_TABLES:
                unknown.add("wincc_mdf", e.rel, "tag / alarm / archive tag / dil / kullanıcı tablo adları bilinmiyor: "
                            "sayılmadı (yapi_tanisi.txt 'WinCC derin' bölümü tablo adlarını listeler)", where="COUNT_TABLES")
            res.append(MdfCounts(osname, e.rel, True, counts, len(scan.tables)))
    return res


def summarize(items: list[MdfCounts]) -> dict[str, dict[str, int]]:
    """{os_project: {metrik: toplam}} (aynı OS'in birden fazla .mdf'i toplanır)."""
    out: dict[str, dict[str, int]] = {}
    for m in items:
        d = out.setdefault(m.os_project, {})
        for k, v in m.counts.items():
            d[k] = d.get(k, 0) + v
    return out
