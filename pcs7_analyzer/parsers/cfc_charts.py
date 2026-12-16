"""
CFC / SFC chart listesi: `ES_LOC/<n>/ENV/DOTS02.DAT` (chart nesne kayıtları) + `DOTS00.IDX` (ad indeksi).

Biçim iki gerçek projeden (AS + library) GÖZLENDİ; ad / değer docs'a yazılmadı, bkz. docs/cfc_findings.md.
Chart içi block'lar `ES_LOC/<n>/UNIT/DOTS*`'ta (pakete alınmıyor, okunamaz); bunun yerine `LOADREFS.LOG`
'chart.block [DBn]' hedefleri + SUBBLK instance eşlemesi kullanılır (`chart_blocks`).

DOTS dosya düzeni (ENV kapsamı):
  - Dosya 1024 byte'lık sayfalardan oluşur; sayfa 0 başlık. `DOTS02.DAT` = chart kayıtları: 256 (0x100) byte sabit kayıt,
    ilk kayıt ofset 0x400. Boş kayıt = tümü 0 (okunmaz).
  - Kayıt: +0x00 u16 = 0x14 (nesne tipi 'chart'), +0x02 u8 = sınıf (1..7; anlamı bilinmiyor), +0x6C ve +0x72: iki 6 byte zaman
    damgası (int32 ms BE + uint16 gün BE, 1984-01-01'den; SUBBLK TIMESTAMP1 ile aynı), +0x85 chart adı (NUL ile biter),
    +0xDE u8 = 1 CFC / 2 SFC, +0xF8 u32 LE = nesne no (üst nibble = sınıf). **Plant Hierarchy nesne ID'si = +0xF8 + 2.**
  - `DOTS00.IDX` ad indeksi: 1024 byte'lık sayfalar, 34 byte'lık girdiler (sayfada ofset 0x27'den): ad[22] + u32 LE nesne ID +
    8 byte (ilk byte 0x14 = chart, 0x1B = runtime group). Eski / yinelenen girdiler olabilir.

Doğrulama (kodda `verify`): PH bağlantılarının tamamı DOTS02'de ID ile bulunur (bir projede 834/834); SFC ayrımı (+0xDE = 2)
PH 'sfc' bağlantılarıyla (13/13) örtüşür; IDX ad <-> ID çifti DOTS02 ile örtüşür (844/845, 48/48).
"""
from __future__ import annotations

import datetime
import struct
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

try:  # Windows uzun path
    from ..source import long_path as _long_path
except Exception:  # noqa: BLE001
    def _long_path(p):  # type: ignore[misc]
        return Path(p)

MAX_BYTES = 64 * 1024 * 1024
PAGE = 0x400
REC = 0x100
FIRST_REC = 0x400
OBJ_CHART = 0x14
OBJ_RUNTIME_GROUP = 0x1B
ID_BIAS = 2                       # PH ID = kayıt no (+0xF8) + 2 (iki bağımsız projede 834/834 ve 48/48 örtüştü)
IDX_ENTRY = 34
IDX_FIRST = 0x27
_EPOCH = datetime.datetime(1984, 1, 1)
KIND_CFC, KIND_SFC = "CFC", "SFC"


def _ts(b: bytes) -> str:
    """6 byte: int32 ms (BE) + uint16 gün (BE), 1984-01-01'den -> ISO; geçersizse ''."""
    if len(b) < 6 or not any(b):
        return ""
    ms, day = struct.unpack(">IH", b[:6])
    if ms >= 86_400_000:
        return ""
    try:
        return (_EPOCH + datetime.timedelta(days=day, milliseconds=ms)).strftime("%Y-%m-%d %H:%M:%S")
    except OverflowError:
        return ""


@dataclass
class ChartRecord:
    name: str
    obj_id: int                    # Plant Hierarchy'deki nesne ID'si (kayıt no + 2)
    kind: str = KIND_CFC           # CFC / SFC (+0xDE)
    group: int = 0                 # kayıt sınıfı (+0x02; anlamı bilinmiyor, ham)
    created: str = ""              # iki zaman damgasının küçüğü (ÇIKARIM: hangisi hangisi)
    modified: str = ""             # iki zaman damgasının büyüğü
    version: str = ""              # +0x79 metni ('3.0' vb.; bazı chart'larda boş). ÇIKARIM: chart versiyonu
    aux: int = 0                   # +0x80 u8 (anlamı bilinmiyor, ham)
    indexed: bool | None = None    # IDX'te ad + ID örtüşüyor mu (IDX okunduysa)

    @property
    def system(self) -> bool:
        return self.name.startswith("@")


@dataclass
class ChartStore:
    path: str = ""
    size: int = 0
    records: list[ChartRecord] = field(default_factory=list)
    idx_chart_entries: int = 0     # IDX'te 0x14 girdi sayısı (tekrarlar dahil)
    idx_runtime_groups: int = 0    # IDX'te 0x1B girdi sayısı (ad ≤ 22 karakter, tekrarlı: sayı olarak kullanılmaz)
    index_agreement: int | None = None
    problems: list[str] = field(default_factory=list)
    error: str = ""
    timestamp: str = ""            # DOTS00.PRO [TIMESTAMP] (varsa, ISO)
    pro_name: str = ""             # DOTS00.PRO Name= (ES PC kimliği; ad içerir -> raporlanmaz)

    @property
    def by_id(self) -> dict[int, ChartRecord]:
        return {r.obj_id: r for r in self.records}

    @property
    def user(self) -> list[ChartRecord]:
        return [r for r in self.records if not r.system]

    @property
    def system(self) -> list[ChartRecord]:
        return [r for r in self.records if r.system]

    def counts(self) -> dict:
        u = self.user
        return {"records": len(self.records), "cfc": sum(1 for r in u if r.kind == KIND_CFC),
                "sfc": sum(1 for r in u if r.kind == KIND_SFC), "system": len(self.system),
                "index_agreement": self.index_agreement, "idx_charts": self.idx_chart_entries}


def _read(path: Path, max_bytes: int) -> bytes:
    with open(_long_path(path), "rb") as f:
        return f.read(max_bytes)


def parse_records(buf: bytes) -> list[ChartRecord]:
    """DOTS02.DAT içeriğinden chart kayıtları (ad bulunan, tip 0x14)."""
    out: list[ChartRecord] = []
    for off in range(FIRST_REC, len(buf) - REC + 1, REC):
        r = buf[off:off + REC]
        if r[0x85] == 0 or r[0] != OBJ_CHART:
            continue
        name = r[0x85:0xDD].split(b"\0", 1)[0].decode("latin1").strip()
        if not name:
            continue
        rec_no = struct.unpack_from("<I", r, 0xF8)[0]
        ts = sorted(t for t in (_ts(r[0x6C:0x72]), _ts(r[0x72:0x78])) if t)
        ver = r[0x79:0x7E].split(b"\0", 1)[0].decode("latin1")
        out.append(ChartRecord(
            name=name, obj_id=rec_no + ID_BIAS,
            kind=KIND_SFC if r[0xDE] == 2 else KIND_CFC, group=r[2],
            created=ts[0] if ts else "", modified=ts[-1] if ts else "",
            version=ver if ver and ver.replace(".", "").isdigit() else "", aux=r[0x80]))
    return out


def parse_index(buf: bytes) -> list[tuple[str, int, int]]:
    """DOTS00.IDX -> [(ad, nesne ID, tip byte)] (tekrarlar korunur)."""
    out = []
    for p in range(PAGE, len(buf) - PAGE + 1, PAGE):
        pg = buf[p:p + PAGE]
        o = IDX_FIRST
        while o + IDX_ENTRY <= PAGE:
            nm = pg[o:o + 22]
            if nm[0]:
                out.append((nm.split(b"\0", 1)[0].decode("latin1"), struct.unpack_from("<I", pg, o + 22)[0], pg[o + 26]))
            o += IDX_ENTRY
    return out


def _pro(path: Path) -> tuple[str, str]:
    try:
        txt = _read(path, 64 * 1024).decode("latin1")
    except OSError:
        return "", ""
    name = ts = ""
    d = t = ""
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("Name="):
            name = line[5:]
        elif line.startswith("Date="):
            d = line[5:]
        elif line.startswith("Time="):
            t = line[5:]
    try:
        dd, mm, yy = (int(x) for x in d.split("."))
        hh, mi, ss = (int(x) for x in t.split(":"))
        ts = f"{yy:04d}-{mm:02d}-{dd:02d} {hh:02d}:{mi:02d}:{ss:02d}"
    except (ValueError, TypeError):
        ts = ""
    return name, ts


def parse_chart_store(env_dir, max_bytes: int = MAX_BYTES) -> ChartStore:
    """`ES_LOC/<n>/ENV` klasöründen chart listesi. Okunamayan / beklenmeyen biçim çökmez: `error` / `problems`."""
    env = Path(env_dir)
    st = ChartStore(path=str(env))
    dat = env / "DOTS02.DAT"
    try:
        buf = _read(dat, max_bytes)
    except OSError as ex:
        st.error = f"DOTS02.DAT okunamadı ({type(ex).__name__})"
        return st
    st.size = len(buf)
    if len(buf) < FIRST_REC + REC:
        st.error = "DOTS02.DAT kayıt alanı yok"
        return st
    try:
        st.records = parse_records(buf)
    except Exception as ex:  # noqa: BLE001
        st.error = f"DOTS02.DAT okunamadı ({type(ex).__name__})"
        return st
    ids = Counter(r.obj_id for r in st.records)
    if any(v > 1 for v in ids.values()):
        st.problems.append("tekrarlı chart nesne ID'si")
    idx_path = env / "DOTS00.IDX"
    if idx_path.exists():
        try:
            ents = parse_index(_read(idx_path, max_bytes))
        except Exception as ex:  # noqa: BLE001
            ents = []
            st.problems.append(f"DOTS00.IDX okunamadı ({type(ex).__name__})")
        by_id: dict[int, set[str]] = {}
        for n, i, t in ents:
            if t == OBJ_CHART:
                by_id.setdefault(i, set()).add(n)
                st.idx_chart_entries += 1
            elif t == OBJ_RUNTIME_GROUP:
                st.idx_runtime_groups += 1
        if ents:
            ok = 0
            for r in st.records:
                r.indexed = r.name[:22] in by_id.get(r.obj_id, ())
                ok += bool(r.indexed)
            st.index_agreement = ok
    st.pro_name, st.timestamp = _pro(env / "DOTS00.PRO")
    return st


def find_env_dirs(project_dir) -> list[Path]:
    """Proje klasörü altında `ES_LOC/<n>/ENV` (içinde DOTS02.DAT olanlar), numaraya göre sıralı."""
    root = Path(project_dir) / "ES_LOC"
    out: list[Path] = []
    try:
        for d in sorted(root.iterdir(), key=lambda p: (len(p.name), p.name)):
            e = d / "ENV"
            if (e / "DOTS02.DAT").exists():
                out.append(e)
    except OSError:
        return []
    return out


# --------------------------------------------------------------------------- Plant Hierarchy bağlantısı
@dataclass
class PlacedChart:
    record: ChartRecord
    ph_path: str = ""              # 'Kök\\Alt\\...' (PH ağacı tutarlıysa)
    ph_folder_id: int | None = None
    ph_kind: str = ""              # PH'deki nesne türü ('chart' / 'sfc')


def link_plant_hierarchy(store: ChartStore, ph) -> tuple[list[PlacedChart], dict]:
    """
    PH ('plant_hierarchy.PlantHierarchy') nesne bağlantılarını chart kayıtlarına bağlar.
    Dönüş: (chart listesi, {'ph_links', 'matched', 'unmatched_ph', 'unlinked_records', 'kind_agree', 'tree_ok'}).
    """
    by_id = store.by_id
    placed: dict[int, PlacedChart] = {}
    links = matched = kind_agree = 0
    for node in ph.nodes.values():
        for typ, oid, *_ in node.objects:
            kind = {0x1101002: "chart", 0x1101003: "sfc"}.get(typ)
            if kind is None:
                continue
            links += 1
            rec = by_id.get(oid)
            if rec is None:
                continue
            matched += 1
            if (kind == "sfc") == (rec.kind == KIND_SFC):
                kind_agree += 1
            path = ph.path_of(node.obj_id) if ph.tree_ok else ""
            placed[oid] = PlacedChart(rec, path, node.obj_id, kind)
    out = [placed.get(r.obj_id) or PlacedChart(r) for r in store.records]
    info = {"ph_links": links, "matched": matched, "unmatched_ph": links - matched,
            "unlinked_records": sum(1 for p in out if p.ph_folder_id is None),
            "kind_agree": kind_agree, "tree_ok": bool(ph.tree_ok)}
    return out, info


def verify(store: ChartStore, link_info: dict | None = None) -> list[str]:
    """İki bağımsız kaynakla örtüşme sorunları (boş liste = tutarlı)."""
    probs = list(store.problems)
    if link_info and link_info.get("ph_links"):
        if link_info["unmatched_ph"]:
            probs.append(f"PH chart bağlantısı {link_info['unmatched_ph']}/{link_info['ph_links']} DOTS02'de yok")
        if link_info["kind_agree"] != link_info["matched"]:
            probs.append("CFC/SFC ayrımı PH ile örtüşmüyor")
    if store.index_agreement is not None and store.records and store.index_agreement < 0.9 * len(store.records):
        probs.append(f"IDX ad örtüşmesi düşük ({store.index_agreement}/{len(store.records)})")
    return probs


# --------------------------------------------------------------------------- chart -> block instance (LOADREFS + SUBBLK)
def db_instance_map(dbf_path) -> dict[int, tuple[str, int]]:
    """
    SUBBLK.DBF'ten {DB no: ('FB'|'SFB', FB no)} (SSBPART byte0 0x0A / 0x0B + u16 LE; `subblk._resolve_instance` ile aynı kural).
    DBT yoksa boş. Yalnız DB ana kayıtları değerlendirilir; MC5CODE okunmaz (subblk ile aynı ayrıştırıcı).
    """
    from . import subblk as sb
    dbf = Path(dbf_path)
    if not dbf.with_suffix(".DBT").exists() and not dbf.with_suffix(".dbt").exists():
        return {}
    table = sb._SubblkDBF(str(dbf), encoding=sb.DBF_ENCODING, ignore_missing_memofile=False,
                          char_decode_errors="ignore", parserclass=sb._SubblkFieldParser)
    out: dict[int, tuple[str, int]] = {}
    for rec in table:
        if rec.get("SUBBLKTYP") != sb.SUBBLK_DB:
            continue
        try:
            nr = int(rec["BLKNUMBER"])
        except (TypeError, ValueError):
            continue
        ssb = rec.get("SSBPART")
        if not ssb:
            continue
        b = sb._to_bytes(ssb)
        ln = sb._int0(rec.get("SSBLEN"))
        if ln and len(b) > ln:
            b = b[:ln]
        if len(b) >= 3 and b[0] in (sb.SSB_FB_INSTANCE, sb.SSB_SFB_INSTANCE):
            fb = b[1] | (b[2] << 8)
            if fb <= sb.MAX_VALID_FB_NUMBER:
                out[nr] = ("FB" if b[0] == sb.SSB_FB_INSTANCE else "SFB", fb)
    return out


@dataclass
class BlockUse:
    instance: str                  # 'chart.block' (CFC instance DB sembolü)
    db: int
    fb: tuple[str, int] | None     # (FB|SFB, no); eşlenemediyse None
    fb_name: str = ""              # block header adı (varsa)
    library: str = ""              # subblk.classify_author sonucu ('' = bilinmiyor / header yok)
    category: str | None = None    # subblk.block_category (None = normal Siemens library)


def chart_blocks(section, db_fb: dict[int, tuple[str, int]], headers: dict | None = None) -> tuple[dict[str, list[BlockUse]], dict]:
    """
    LOADREFS bölümü (`loadrefs.Section`) + DB -> FB eşlemesi -> {chart adı: [BlockUse]} (yalnız kullanıcı chart'ları).
    `headers` = {(kind, no): subblk.BlockHeader} (örn. {(h.kind, h.number): h for h in bf.blocks}); verilirse ad / library / kategori dolar.
    Sahiplik: 'chart.block [DBn]' hedefinin ilk parçası = block'un bulunduğu chart (ÇIKARIM; CFC instance DB sembol kalıbı).
    Dönüş ikinci değeri: {'instances', 'dbs', 'resolved', 'unresolved'}.
    """
    from . import subblk as sb
    out: dict[str, list[BlockUse]] = {}
    n = res = 0
    for ch in section.user_charts:
        uses = []
        for inst, db in sorted(ch.instance_dbs.items()):
            fb = db_fb.get(db)
            h = headers.get(fb) if (headers and fb) else None
            lib = cat = None
            if h is not None:
                lib = h.library
                cat = sb.block_category(h, False)
            uses.append(BlockUse(inst, db, fb, h.name if h else "", lib or "", cat))
            n += 1
            res += fb is not None
        if uses:
            out[ch.name] = uses
    return out, {"instances": n, "dbs": len({u.db for v in out.values() for u in v}), "resolved": res, "unresolved": n - res}
