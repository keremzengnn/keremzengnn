"""
WinCC OS projesi .mdf: tablo adına göre satır sayıları (tag / alarm / archive tag / dil / kullanıcı / grup).

SQL Server veri sayfası ham ayrıştırması (probes._mdf_rows, wincc_conn ile aynı okuyucu; SQL Server gerekmez, sadece okuma).
Tablo adı çözümü (ÇIKARIM, Confidence LOW): sistem tabloları sayfa başlığındaki nesne kimliğiyle; kullanıcı tabloları
allocation unit zinciriyle (auid = indexId<<48 | objId<<16 -> sysallocunits.ownerid -> sysrowsets.idmajor -> sysschobjs ad).
Zincir çözülemezse eski davranış. Sütun adları syscolpars'tan teyit edilir (schema_ok); gerçek projede teyit edilmedi.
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

MAX_MDF = 512 * 1024 * 1024     # ana OS .mdf (gerçek projede 367 MB) okunur; daha büyüğü (OSRT) değil
_SYSSCHOBJS = 34
_ANCHORS = ("MCPTCONNECTION", "MCPTCHANNELUNIT")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$# ]{0,127}$")
# Archive segmentleri: ArchiveManager/ altındakiler veya Alg_* / Tlg_* adlı dosyalar. <os>Alg.mdf / <os>Tlg.mdf segment DEĞİL.
_SEGMENT_NAME = re.compile(r"^(?:alg|tlg)_.*\.mdf$", re.I)


def is_segment(rel: str) -> bool:
    parts = rel.replace("\\", "/").lower().split("/")
    return "archivemanager" in parts[:-1] or bool(_SEGMENT_NAME.match(parts[-1]))


METRICS = {"tags": "WinCC tag", "alarms": "Alarm (mesaj)", "languages": "Text library dili",
           "connections": "Bağlantı", "user_admin": "User Administrator kaydı"}
# metrik -> tablo adları (büyük harf). İki gerçek projenin .mdf'inde görülen WinCC tabloları (2026-12-10):
# MCPTVARIABLEDESC = Tag Management tag listesi, MSMsgs = Alarm Logging mesajları, TXTLanguages = text library dilleri,
# MCPTCONNECTION = bağlantılar, PW_USER = User Administrator (kullanıcı + grup kayıtları). Archive tag tablosu ana .mdf'te
# yok (Info.LicCount kullanılır). Sayım yalnız canlı (silinmemiş) kayıtlarla (TableInfo.live).
COUNT_TABLES: dict[str, tuple[str, ...]] = {"tags": ("MCPTVARIABLEDESC",), "alarms": ("MSMSGS",),
                                            "languages": ("TXTLANGUAGES",), "connections": ("MCPTCONNECTION",),
                                            "user_admin": ("PW_USER",)}


@dataclass
class TableInfo:
    name: str
    rows: int                    # veri sayfalarındaki slot toplamı
    ncols: int | None = None     # ayrıştırılabilen satırlardaki sütun sayısı (en sık görülen); yoksa None
    obj_type: str | None = None  # sysschobjs type ('U ' = kullanıcı tablosu, 'S ' = sistem); okunamazsa None
    live: int | None = None      # yalnız birincil (silinmemiş / ghost olmayan) kayıtlar; sayım için bu kullanılır


@dataclass
class MdfScan:
    validated: bool = False
    tables: dict[str, TableInfo] = field(default_factory=dict)   # AD (büyük harf) -> TableInfo; sadece adı çözülenler
    objects: dict[int, tuple[int, int | None]] = field(default_factory=dict)   # nesne kimliği -> (satır, sütun sayısı)
    n_pages: int = 0
    user_tables: set = field(default_factory=set)   # kullanıcı tablosu adları (büyük harf; tip 'U ' veya bilinmiyor)
    chain_ok: bool = False       # allocation unit zinciri en az bir kullanıcı tablosunu çözdü
    schema_ok: bool = False      # syscolpars sistem tablosu sütun adlarını teyit etti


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


_SYSALLOC, _SYSROWSETS, _SYSCOLPARS = 7, 5, 41
_USER_IDX = 256         # WinCC OS .mdf kullanıcı tablolarında sayfa başlığı m_indexId (gerçek Alg/Tlg .mdf, 2026-12)
_SYS_MAX = 100          # sistem tablolarında sayfa başlığındaki nesne kimliği doğrudan object_id
# Beklenen sütun adları (syscolpars ile teyit edilir; sabit alan ofsetleri bu şemanın sabit genişlikli sırasından):
# sysallocunits: auid bigint @0, type tinyint @8, ownerid bigint @9
# sysrowsets: rowsetid bigint @0, ownertype tinyint @8, idmajor int @9
# sysschobjs: id int @0, nsid int @4, nsclass tinyint @8, status int @9, type char(2) @13
_EXPECTED_COLS = {_SYSALLOC: {"auid", "type", "ownerid"}, _SYSROWSETS: {"rowsetid", "idmajor"},
                  _SYSSCHOBJS: {"id", "name", "nsid", "type"}}
_TYPE = re.compile(r"^[A-Z][A-Z ]$")


def _schobj_type(fx: bytes) -> str | None:
    if len(fx) < 15:
        return None
    t = fx[13:15].decode("latin1")
    return t if _TYPE.match(t) else None


def scan_mdf(data: bytes) -> MdfScan:
    """Tablo adı -> satır sayısı / sütun sayısı. Doğrulanamazsa validated=False ve tables boş.

    Kullanıcı tabloları allocation unit zinciriyle çözülür (ÇIKARIM): auid = (m_indexId << 48) | (m_objId << 16)
    -> sysallocunits (type 1) ownerid -> sysrowsets idmajor (object_id) -> sysschobjs ad. Zincir çözülemezse eski davranış
    (sayfa başlığındaki nesne kimliği = object_id, sadece sistem tabloları için doğru)."""
    from ..probes import _mdf_rows
    res = MdfScan(n_pages=len(data) // 8192)
    slots: Counter = Counter()                  # (obj, idx) -> slot toplamı
    for pg in range(res.n_pages):
        o = pg * 8192
        if data[o + 1] != 1:
            continue
        idx = struct.unpack_from("<H", data, o + 6)[0]
        if idx in (0, 1, _USER_IDX):
            slots[(struct.unpack_from("<i", data, o + 24)[0], idx)] += struct.unpack_from("<H", data, o + 22)[0]
    names: dict[int, tuple[str, str | None]] = {}
    ncols: dict[tuple[int, int], Counter] = {}
    auid_owner: dict[int, int] = {}
    rowset_obj: dict[int, int] = {}
    colnames: dict[int, set] = {}
    page_key: dict[int, tuple[int, int]] = {}
    for pg, nc, fx, vals in _mdf_rows(data):
        key = page_key.get(pg)
        if key is None:
            key = page_key[pg] = (struct.unpack_from("<i", data, pg * 8192 + 24)[0],
                                  struct.unpack_from("<H", data, pg * 8192 + 6)[0])
        obj = key[0] if key[1] in (0, 1) else -1     # sistem tabloları: heap / clustered; kullanıcı tablosu idx 256
        if obj == _SYSSCHOBJS:
            if vals and len(fx) >= 4:
                n = _dec(vals[0])
                if n:
                    names.setdefault(struct.unpack_from("<i", fx, 0)[0], (n, _schobj_type(fx)))
            continue
        if obj == _SYSALLOC:
            if len(fx) >= 17 and fx[8] == 1:
                auid_owner.setdefault(struct.unpack_from("<Q", fx, 0)[0], struct.unpack_from("<Q", fx, 9)[0])
            continue
        if obj == _SYSROWSETS:
            if len(fx) >= 13:
                rowset_obj.setdefault(struct.unpack_from("<Q", fx, 0)[0], struct.unpack_from("<i", fx, 9)[0])
            continue
        if obj == _SYSCOLPARS:
            n = _dec(vals[0]) if vals else None
            if n and len(fx) >= 4:
                colnames.setdefault(struct.unpack_from("<i", fx, 0)[0], set()).add(n.lower())
            continue
        c = ncols.setdefault(key, Counter())
        c[nc] += 1
        if len(vals) == 1 and len(fx) == 18:
            c["unit_shape"] += 1
    res.schema_ok = bool(colnames) and all(want <= colnames.get(i, set()) for i, want in _EXPECTED_COLS.items())

    def resolve(key: tuple[int, int]) -> int | None:
        obj, idx = key
        auid = (idx << 48) | ((obj & 0xFFFFFFFF) << 16)
        oid = rowset_obj.get(auid_owner.get(auid, -1))
        return oid

    # allocation unit zinciri: (obj, idx) -> object_id; sistem tablolarında (obj < 100) sayfa başlığı doğrudan object_id
    key_oid: dict[tuple[int, int], int] = {}
    for key in set(slots) | set(ncols):
        oid = resolve(key)
        if oid is not None:
            key_oid[key] = oid
    # Kullanıcı tablolarının sayfa başlığı küçük m_objId taşır ((30,256) gibi): zincir, çözülen object_id'ye bakılır
    res.chain_ok = any(oid >= _SYS_MAX for oid in key_oid.values())
    for key in set(slots) | set(ncols):
        if key not in key_oid and key[1] in (0, 1) and (key[0] < _SYS_MAX or not res.chain_ok):
            key_oid[key] = key[0]
    oid_rows: Counter = Counter()
    oid_nc: dict[int, Counter] = {}
    unit_shape: Counter = Counter()
    for key, oid in key_oid.items():
        oid_rows[oid] += slots.get(key, 0)
        for k, v in ncols.get(key, {}).items():
            if k == "unit_shape":
                unit_shape[oid] += v
            else:
                oid_nc.setdefault(oid, Counter())[k] += v
    by_name = {n.upper() for n, _t in names.values()}
    # doğrulama: iki çapa tablo adı çözüldü ve kanal birimi tablosu bilinen satır yapısında
    unit_ok = any(unit_shape[oid] for oid, (n, _t) in names.items() if n.upper() == "MCPTCHANNELUNIT")
    res.validated = all(a in by_name for a in _ANCHORS) and unit_ok
    for oid, rows in oid_rows.items():
        c = oid_nc.get(oid)
        nc = c.most_common(1)[0][0] if c else None
        res.objects[oid] = (rows, nc)
        if oid in names:
            n, t = names[oid]
            res.tables[n.upper()] = TableInfo(n, rows, nc, t, sum(c.values()) if c else 0)
            if t is None or t == "U ":
                res.user_tables.add(n.upper())
    return res


def counts_from_scan(scan: MdfScan) -> dict[str, int]:
    """COUNT_TABLES ile eşlenen metrikler. Doğrulanmamış taramada veya tablo yoksa boş."""
    out: dict[str, int] = {}
    if not scan.validated:
        return out
    for metric, tabs in COUNT_TABLES.items():
        found = [scan.tables[t.upper()] for t in tabs if t.upper() in scan.tables]
        if found:
            out[metric] = sum(t.live if t.live is not None else t.rows for t in found)
    return out


def read_wincc_mdf(src, unknown, os_project_paths: list[str], max_mdf: int = MAX_MDF) -> list[MdfCounts]:
    res: list[MdfCounts] = []
    for osp in os_project_paths:
        pref = (osp + "/") if osp else ""
        osname = osp.rsplit("/", 1)[-1] if osp else "?"
        for e in src.entries:
            low = e.rel.lower()
            if not low.endswith(".mdf") or not e.rel.startswith(pref) or "wincproj" not in low or is_segment(e.rel):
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


# ---------------------------------------------------------------------------
# Sütun şeması (syscolpars) -> sabit genişlikli sütun ofsetleri. Gerçek 5 OS .mdf'inde (2026-12-16) görülen sürümler arası
# şema farkları (sütun eklenmiş / silinmiş, nvarchar <-> nchar) yüzünden ofsetler SABİT KODLANMAZ, tablodan hesaplanır.
# Hiçbir hücre değeri / şifre alanı okunmaz: yalnız çağıranın istediği tamsayı sütunları.
# ---------------------------------------------------------------------------
_COLPARS_ID = 41
# xtype -> sabit boyut (None = değişken uzunluk). Tanınmayan xtype: ofset zinciri orada kesilir (sonrası güvenilmez).
_FIXED_XTYPE = {56: 4, 52: 2, 48: 1, 127: 8, 61: 8, 58: 4, 62: 8, 59: 4, 60: 8, 122: 4, 189: 8, 36: 16, 104: 1}
_LEN_XTYPE = {175, 239, 173}                       # char / nchar / binary: boyut = length (bayt)
_VAR_XTYPE = {231, 167, 165, 35, 99, 34, 241, 98}   # nvarchar / varchar / varbinary / text / ntext / image / xml / variant
_INT_FMT = {56: "<i", 52: "<h", 48: "<B"}
SECRET_COLUMNS = frozenset({"PASS", "PASSWORD", "PASSWORDHASH"})   # asla okunmaz


@dataclass(frozen=True)
class Col:
    colid: int
    name: str
    xtype: int
    length: int


def table_columns(data: bytes) -> dict[str, list[Col]]:
    """{TABLO ADI (büyük harf): [Col, ...] colid sırasıyla}: sysschobjs (34) adı + syscolpars (41) sütunları.
    Sistem tablosu sayfaları küçük olduğundan tek geçiş yeter; çözülemezse boş sözlük."""
    from .wincc_alg import _page_header, _page_rows
    names: dict[int, str] = {}
    cols: dict[int, list[Col]] = {}
    for pg in range(len(data) // 8192):
        h = _page_header(data, pg)
        if h is None or h[1] not in (0, 1) or h[0] not in (_SYSSCHOBJS, _COLPARS_ID):
            continue
        for fx, vals in _page_rows(data, pg):
            if not vals or len(fx) < 4:
                continue
            n = _dec(vals[0])
            if not n:
                continue
            oid = struct.unpack_from("<i", fx, 0)[0]
            if h[0] == _SYSSCHOBJS:
                names.setdefault(oid, n)
            elif len(fx) >= 17:
                cols.setdefault(oid, []).append(Col(struct.unpack_from("<i", fx, 6)[0], n, fx[10],
                                                    struct.unpack_from("<h", fx, 15)[0]))
    out: dict[str, list[Col]] = {}
    for oid, cl in cols.items():
        if oid in names:
            out.setdefault(names[oid].upper(), sorted(set(cl), key=lambda c: c.colid))
    return out


def _col_size(c: Col) -> int | None:
    if c.xtype in _LEN_XTYPE:
        return c.length if c.length > 0 else None
    return _FIXED_XTYPE.get(c.xtype)


def fixed_layouts(cols: list[Col], row_len: int) -> list[dict[str, tuple[int, int]]]:
    """Sabit bölüm uzunluğu `row_len` olan satırlar için sütun adı (büyük harf) -> (ofset, xtype) adayları.
    Silinmiş sütun (colid boşluğu) sabit alanda yer bırakabilir: fark (`row_len` - hesaplanan) tek boşluğa atanır;
    birden çok boşlukta her boşluk ayrı aday olur (çağıran doğrulayıcıyla seçer). Uzunluk tutmuyorsa []."""
    ordered = [c for c in cols if c.xtype not in _VAR_XTYPE]
    sizes = [_col_size(c) for c in ordered]
    if any(s is None for s in sizes):
        # tanınmayan sabit tür: ondan sonrası güvenilmez; öncesi kullanılabilir (uzunluk kontrolü yapılamaz)
        cut = sizes.index(None)
        ordered, sizes = ordered[:cut], sizes[:cut]
        known_total = None
    else:
        known_total = sum(sizes)
    extra = 0 if known_total is None else row_len - known_total
    if extra < 0:
        return []
    ids = [c.colid for c in cols]
    gaps = [g for g in range(1, (max(ids) if ids else 0) + 1) if g not in set(ids)]
    placements: list[int | None] = [None] if extra == 0 or not gaps else [*gaps, None]   # None: boşluk sonda
    out = []
    for g in placements:
        off, lay, done = 0, {}, g is None or not extra
        for c, s in zip(ordered, sizes):
            if not done and c.colid > g:
                # sütun bilgisi syscolpars'ta eksik (eski şema); boşluk adı '?<colid>' ile erişilebilir (ör. '?1' = ilk sütun)
                lay[f"?{g}"] = (off, {4: 56, 2: 52, 1: 48}.get(extra, -1))
                off += extra            # silinmiş sütunun bıraktığı boşluk, g'den sonraki ilk sütundan önce
                done = True
            lay[c.name.upper()] = (off, c.xtype)
            off += s
        out.append(lay)
    return out


def read_ints(fxs: list[bytes], cols: list[Col], names: list[str], validate=None) -> list[tuple] | None:
    """Satırların sabit baytlarından istenen TAMSAYI sütunları (sütun adı büyük/küçük harf fark etmez), her satır bir tuple.
    Şifre sütunları reddedilir. Sabit bölüm uzunluğu en sık görülen uzunluktur, farklı uzunluktaki satırlar atlanır.
    `validate(rows)` False dönerse sıradaki ofset adayı denenir; hiçbiri tutmuyorsa None (sayı üretilmez)."""
    want = [n.upper() for n in names]
    if any(n in SECRET_COLUMNS for n in want):
        raise ValueError("şifre sütunu okunmaz")
    if not fxs:
        return []
    row_len = Counter(len(f) for f in fxs).most_common(1)[0][0]
    for lay in fixed_layouts(cols, row_len):
        if not all(n in lay and lay[n][1] in _INT_FMT for n in want):
            continue
        spec = [(lay[n][0], _INT_FMT[lay[n][1]]) for n in want]
        rows = [tuple(struct.unpack_from(f, fx, o)[0] for o, f in spec) for fx in fxs if len(fx) == row_len]
        if validate is None or validate(rows):
            return rows
    return None
