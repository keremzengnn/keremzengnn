"""
Block klasörü ↔ S7 program ↔ CPU ↔ station eşlemesi (STEP 7 V5 proje dosyalarındaki ID zinciri).

Zincir (açık kaynak STEP 7 V5 proje okuyucularında kullanılan yapı; bu araçta GERÇEK projeyle henüz teyit edilmedi,
bkz. docs/blockmap_findings.md):
  1. hrs/S7RESOFF.DBF            S7 program: ID, NAME, RSRVD4_L (= hrs/linkhrs.lnk içindeki 512 byte'lık kaydın ofseti)
  2. hrs/linkhrs.lnk             kayıtta 01 60 11 00 imzasından sonraki int16 LE = block klasörü ID'si
                                 -> ombstx/offline/<ID 8 hex>/  (ombstx/offline/BSTCNTOF.DBF'de de ID olarak durur)
  3. hOmSave7/<s7hk41ax|s7hk31ax|s7hkcomx>/HRELATI1.DBF
                                 RELID = 16: SOBJID = CPU nesnesi, TOBJID = S7 program ID
                                 TOBJTYP 1314972 / 1315656 (H yedek CPU): SOBJID = CPU, TUNITID = station ID
                                 yedek: RELID 1315839, TOBJTYP station tipi (1314969/70, 1315650/51): SOBJID = CPU,
                                 TOBJID = station ID (H-system ikinci CPU, rack 1)
                                 ikinci bağımsız yol: hOmSave7/s7hstatx/HRELATI1.DBF RELID 1315838, SOBJID = station ID,
                                 TOBJID = CPU (TOBJTYP = CPU / WinCC Appl. OBJTYP). Yalnız eksik bağı doldurur; mevcut
                                 yollarla çelişirse mevcut yol kazanır ve `unknown`'a uyarı yazılır (data/hw_codes.json: confirmed=false)
  4. aynı klasörde HOBJECT1.DBF  ID = CPU -> NAME, SUBSTATN (rack), MODULN (slot)
  5. hOmSave7/s7hstatx/HOBJECT1.DBF  station: ID, NAME, OBJTYP (1314969 S7-300, 1314970 S7-400, 1315650 S7-400H,
                                 1315651 RTX); station HW dosyası hOmSave7/s7hstatx/<station ID hex>.s7h
  6. YDBs/YLNKLIST.DBF TOI = program ID -> SOI; YDBs/SYMLISTS.DBF _ID = SOI -> _DBPATH -> YDBs/<_DBPATH>/SYMLIST.DBF

Her adımın kanıtı (`evidence`) tutulur; eksik / tutarsız adım `unknown` listesine yazılır, tahmin yapılmaz.
Güven: zincir tam + bağımsız çapraz kontrol (HW export station adı, .s7h CPU MLFB, symbol table) tutarsa KANIT,
zincir tam ama çapraz kontrol yoksa ÇIKARIM.
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field

from ._vendor import dbfread
from ._vendor.dbfread.field_parser import FieldParser


class _TolerantParser(FieldParser):
    """STEP 7 DBF'lerinde mantıksal (L) alan \\x00 olabilir (ör. YDBs/SYMLISTS.DBF _SAVED/_DELETED): None döner, hata değil."""

    def parseL(self, field, data):
        try:
            return super().parseL(field, data)
        except ValueError:
            return None

class _RawMemoParser(_TolerantParser):
    """Memo alanı HAM byte döner (decode yok); bozuk indeks / okunamayan memo -> None."""

    def parseM(self, field, data):
        try:
            memo = self.get_memo(self._parse_memo_index(data))
        except (ValueError, OSError):
            return None
        return bytes(memo) if memo else None


class _RawMemoDBF(dbfread.DBF):
    """dbfread.DBF; memo dosyası `parsers.subblk.RawMemoFile` (DB3 / DB4 ham, akış)."""

    def _open_memofile(self):
        if self.memofilename and not self.raw:
            from .parsers.subblk import RawMemoFile          # yerel import: parsers -> blockmap döngüsü olmasın
            return RawMemoFile(self.memofilename)
        return super()._open_memofile()


@dataclass
class Step7Info:
    """Station başına STEP 7 sürümü (s7hstatx memo 111853). Dahili model; kullanıcı çıktısına girmez, .cfg yoksa düşük öncelikli kaynak."""
    versions: list = field(default_factory=list)       # 'major.minor.sp.build' dizgileri, yeniden eskiye
    source: str = ""
    confidence: str = "low"


STATION_TYPES = {1314969: "S7-300", 1314970: "S7-400", 1315650: "S7-400H", 1315651: "RTX"}
CPU_DIRS = ("s7hk41ax", "s7hk31ax", "s7hkcomx")
REL_PROGRAM = 16
REL_CPU_IN_STATION = (1314972, 1315656)
REL_CPU_TO_STATION_OBJ = 1315839                   # CPU -> station nesnesi (TOBJID = station ID); H-system ikinci CPU (rack 1) bu bağla gelir
STATION_OBJTYPS = tuple(STATION_TYPES)             # 1314969 / 1314970 / 1315650 / 1315651
REL_STATION_TO_CPU = 1315838                       # s7hstatx/HRELATI1: SOBJID = station, TOBJID = CPU / PC uygulaması (ikinci yol, confirmed=false)
ATTR_STATION_S7_VERSIONS = 111853                  # s7hstatx/HATTRME1 station memo'su: "5.5.4.5_6.1.0.1|..." (USED_S7_VERSIONS benzeri, confirmed=false)
_S7_VERSION_TOKEN = re.compile(r"(\d+\.\d+\.\d+\.\d+)_\d+(?:\.\d+){3}")
LINK_RECORD = 0x200
SIG_BLOCKFOLDER = b"\x01\x60\x11\x00"


@dataclass
class ProgramLink:
    project: str                         # proje klasörü (rel)
    program_id: int
    program_name: str
    block_folder: str | None = None      # ombstx/offline/<hex> (rel)
    cpu_name: str = ""
    rack: int | None = None
    slot: int | None = None
    station_id: int | None = None
    station_name: str = ""
    station_type: str = ""
    s7h: str | None = None
    symbol_table: str | None = None      # YDBs/<n>/SYMLIST.DBF (rel)
    evidence: list[str] = field(default_factory=list)
    confidence: str = "ÇIKARIM"          # KANIT / ÇIKARIM (cross_check sonrası)

    @property
    def label(self) -> str:
        """Rapor etiketi: station adı (yoksa S7 program adı)."""
        return self.station_name or self.program_name or f"program {self.program_id}"


@dataclass
class BlockMap:
    links: list[ProgramLink] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)       # modül | dosya | neden
    files: dict = field(default_factory=dict)              # {proje: {dosya: var/yok}}
    stats: dict = field(default_factory=dict)              # {proje: {sayısal tanı}} (isim yok)
    stations: dict = field(default_factory=dict)           # {(proje, station ID): (ad, tip)} (s7hstatx/HOBJECT1)
    station_ids: dict = field(default_factory=dict)        # {proje: {OBJLEVEL 5 nesne ID'leri, her tip}} (s7hstatx/HOBJECT1)
    station_step7: dict = field(default_factory=dict)      # {(proje, station ID): Step7Info} (s7hstatx/HATTRME1 memo 111853, low)

    def station_for_s7h(self, project: str, s7h_rel: str) -> tuple[str, str] | None:
        """hOmSave7/s7hstatx/<ID hex>.s7h -> (station adı, tip); bulunamazsa None."""
        stem = s7h_rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        try:
            sid = int(stem, 16)
        except ValueError:
            return None
        return self.stations.get((project, sid))

    def is_orphan_s7h(self, project: str, s7h_rel: str) -> bool:
        """Projenin station listesi okunduysa ve .s7h adı (ID hex) hiçbir station'a karşılık gelmiyorsa True: silinmiş
        station'dan kalan eski kayıt (HW Config dosyayı silmez). Station listesi yoksa False (karar verilmez)."""
        stem = s7h_rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        try:
            sid = int(stem, 16)
        except ValueError:
            return False
        ids = self.station_ids.get(project)
        return bool(ids) and sid not in ids

    def for_folder(self, path: str) -> ProgramLink | None:
        low = path.lower()
        return next((x for x in self.links if x.block_folder and x.block_folder.lower() == low), None)


def parse_step7_versions(memo: bytes | None) -> list[str]:
    """Station memo 111853 ('5.5.4.5_6.1.0.1|5.5.4.7_...') -> STEP 7 sürümleri ('5.5.4.5'), tekrarsız, yeniden eskiye.
    Sürüm deseni dışındaki her şey (ASCII olmayan byte, yarım kayıt) yok sayılır."""
    if not memo:
        return []
    txt = bytes(memo).decode("latin1", errors="replace")
    seen = {m.group(1) for m in _S7_VERSION_TOKEN.finditer(txt)}
    return sorted(seen, key=lambda v: tuple(int(x) for x in v.split(".")), reverse=True)


def step7_fallback_versions(bm: "BlockMap", have_cfg: bool = False) -> list[str]:
    """.cfg (USED_S7_VERSIONS) yoksa düşük öncelikli STEP 7 sürüm kaynağı: station memo'larındaki en yüksek sürümlerin
    'major.minor.sp' kümesi (STEP7_TO_PCS7 anahtarı biçimi), yeniden eskiye. .cfg varsa boş (öncelik .cfg'de)."""
    if have_cfg or bm is None:
        return []
    out = {".".join(info.versions[0].split(".")[:3]) for info in bm.station_step7.values() if info.versions}
    return sorted(out, key=lambda v: tuple(int(x) for x in v.split(".")), reverse=True)


def mapped_stations(bm: "BlockMap", library_projects=()) -> list[tuple[str, int, str, str]]:
    """HOBJECT1'de station kaydı olan VE bir S7 program zinciri ona bağlanan station'lar: [(proje, station ID, ad, tip)].
    HW verisi (.s7h / export) okunamasa da station vardır; library (.s7l) projeleri hariç. Sıra: proje, ID."""
    libs = set(library_projects)
    out: dict = {}
    for lk in bm.links:
        if lk.station_id is None or lk.project in libs:
            continue
        hit = bm.stations.get((lk.project, lk.station_id))
        if hit and hit[0] and hit[1] != STATION_TYPES[1315651]:       # PC station (RTX) AS değildir
            out.setdefault((lk.project, lk.station_id), (lk.project, lk.station_id, hit[0], hit[1]))
    return [out[k] for k in sorted(out)]


def orphan_s7h(src, rel: str, cache: dict | None = None) -> bool:
    """`BlockMap.is_orphan_s7h`in blockmap'siz hali (envanter): aynı klasördeki HOBJECT1.DBF'te station ID'leri okunur;
    .s7h adı (ID hex) bunlardan biri değilse True (silinmiş station kaydı). DBF yok / okunamadı / ad hex değil -> False."""
    folder, _, fn = rel.rpartition("/")
    try:
        sid = int(fn.rsplit(".", 1)[0], 16)
    except ValueError:
        return False
    cache = {} if cache is None else cache
    if folder not in cache:
        ids: set = set()
        hob = next((e.rel for e in src.entries if e.rel.lower() == f"{folder}/hobject1.dbf".lower()), None)
        if hob:
            try:
                for r in _rows(src, hob):
                    i, typ = _int(r.get("ID")), _int(r.get("OBJTYP"))
                    if i is not None and (_int(r.get("OBJLEVEL")) == 5 or typ in STATION_TYPES):
                        ids.add(i)
            except Exception:  # noqa: BLE001 - okunamayan DBF: karar verilmez
                ids = set()
        if hob and _dbf_truncated(src, hob):
            ids = set()                       # kesik DBF: eksik küme gerçek .s7h'yi sildirmesin
        cache[folder] = ids
    return bool(cache[folder]) and sid not in cache[folder]


def s7h_station_name(src, rel: str, cache: dict | None = None) -> str | None:
    """.s7h adı (ID hex) -> aynı klasördeki HOBJECT1.DBF'teki station adı (OBJLEVEL 5 / station tipi); bulunamazsa None."""
    folder, _, fn = rel.rpartition("/")
    try:
        sid = int(fn.rsplit(".", 1)[0], 16)
    except ValueError:
        return None
    cache = {} if cache is None else cache
    key = ("names", folder)
    if key not in cache:
        names: dict = {}
        hob = next((e.rel for e in src.entries if e.rel.lower() == f"{folder}/hobject1.dbf".lower()), None)
        if hob:
            try:
                for r in _rows(src, hob):
                    i, typ = _int(r.get("ID")), _int(r.get("OBJTYP"))
                    if i is not None and (_int(r.get("OBJLEVEL")) == 5 or typ in STATION_TYPES):
                        nm = str(r.get("NAME") or "").strip()
                        if nm:
                            names[i] = nm
            except Exception:  # noqa: BLE001 - okunamayan DBF: ad yok
                names = {}
        cache[key] = names
    return cache[key].get(sid)


def _dbf_truncated(src, rel: str) -> bool:
    """DBF dosyası header'ın bildirdiği kayıt sayısından kısaysa True (kesik backup): eksik ID kümesiyle karar verilmez."""
    try:
        import struct
        path = src.materialize(rel)
        with open(path, "rb") as f:
            h = f.read(12)
        if len(h) < 12:
            return True
        nrec, hl, rl = struct.unpack("<I", h[4:8])[0], struct.unpack("<H", h[8:10])[0], struct.unpack("<H", h[10:12])[0]
        import os
        return os.path.getsize(path) < hl + nrec * rl
    except Exception:  # noqa: BLE001
        return True


def _rows(src, rel: str) -> list[dict]:
    """DBF kayıtları; alan adları büyük harfe çevrilir (silinmiş kayıtlar dbfread tarafından atlanır)."""
    t = dbfread.DBF(str(src.materialize(rel)), encoding="latin1", char_decode_errors="replace",
                    ignore_missing_memofile=True, parserclass=_TolerantParser)
    return [{k.upper(): v for k, v in r.items()} for r in t]


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _str(v) -> str:
    return str(v or "").replace("\x00", "").strip()


def resolve(src, project_dirs: list[str]) -> BlockMap:
    """Her proje klasörü için zinciri çözer. src: pcs7_analyzer.source.Source."""
    bm = BlockMap()
    index = {e.rel.lower(): e.rel for e in src.entries}
    for pd in project_dirs:
        base = f"{pd}/" if pd else ""

        def find(sub: str) -> str | None:
            return index.get((base + sub).lower())

        try:
            _resolve_project(src, pd, find, index, bm)
        except Exception as e:  # noqa: BLE001 - bir projenin hatası diğerlerini durdurmaz
            bm.unknown.append(f"blockmap | {pd or '.'} | zincir okunamadı: {type(e).__name__}: {e}")
    return bm


def _resolve_project(src, pd: str, find, index: dict, bm: BlockMap) -> None:
    files = {"hrs/S7RESOFF.DBF": find("hrs/S7RESOFF.DBF"), "hrs/linkhrs.lnk": find("hrs/linkhrs.lnk"),
             "hOmSave7/s7hstatx/HOBJECT1.DBF": find("hOmSave7/s7hstatx/HOBJECT1.DBF"),
             "YDBs/YLNKLIST.DBF": find("YDBs/YLNKLIST.DBF"), "YDBs/SYMLISTS.DBF": find("YDBs/SYMLISTS.DBF"),
             "hOmSave7/s7hstatx/HRELATI1.DBF": find("hOmSave7/s7hstatx/HRELATI1.DBF"),
             "hOmSave7/s7hstatx/HATTRME1.DBF": find("hOmSave7/s7hstatx/HATTRME1.DBF")}
    for d in CPU_DIRS:
        files[f"hOmSave7/{d}/HRELATI1.DBF"] = find(f"hOmSave7/{d}/HRELATI1.DBF")
        files[f"hOmSave7/{d}/HOBJECT1.DBF"] = find(f"hOmSave7/{d}/HOBJECT1.DBF")
    bm.files[pd or "."] = {k: ("var" if v else "yok") for k, v in files.items()}
    if not files["hrs/S7RESOFF.DBF"]:
        pre = f"{pd}/ombstx/offline/".lower() if pd else "ombstx/offline/"
        filled = any(e.rel.lower().startswith(pre) and e.name.lower() == "subblk.dbf" and e.size > 900
                     for e in src.entries)                  # boş SUBBLK.DBF ≈ 834 byte (OS-only projede normal)
        if filled:
            bm.unknown.append(f"blockmap | {pd or '.'}/hrs/S7RESOFF.DBF | yok: S7 program listesi okunamadı")
        return

    # 1) S7 program'lar
    progs: dict[int, ProgramLink] = {}
    for r in _rows(src, files["hrs/S7RESOFF.DBF"]):
        pid = _int(r.get("ID"))
        if pid is None:
            bm.unknown.append(f"blockmap | {files['hrs/S7RESOFF.DBF']} | ID okunamadı: {r.get('ID')!r}")
            continue
        p = ProgramLink(pd, pid, _str(r.get("NAME")))
        p.evidence.append(f"{files['hrs/S7RESOFF.DBF']}: program ID {pid}")
        off = _int(r.get("RSRVD4_L"))
        p._link_offset = off  # type: ignore[attr-defined]
        progs[pid] = p

    # 2) linkhrs.lnk -> block klasörü
    if files["hrs/linkhrs.lnk"]:
        data = src.materialize(files["hrs/linkhrs.lnk"]).read_bytes()
        for p in progs.values():
            off = getattr(p, "_link_offset", None)
            if off is None or off < 0 or off >= len(data):
                bm.unknown.append(f"blockmap | {files['hrs/linkhrs.lnk']} | program {p.program_id}: ofset geçersiz ({off})")
                continue
            rec = data[off:off + LINK_RECORD]
            i = rec.find(SIG_BLOCKFOLDER)
            if i < 0 or i + 6 > len(rec):
                bm.unknown.append(f"blockmap | {files['hrs/linkhrs.lnk']} | program {p.program_id}: block klasörü imzası yok "
                                  f"(ofset {off})")
                continue
            fid = struct.unpack_from("<H", rec, i + 4)[0]
            rel = f"{pd}/ombstx/offline/{fid:08X}" if pd else f"ombstx/offline/{fid:08X}"
            hit = next((v for k, v in index.items() if k.startswith(rel.lower() + "/")), None)
            if hit is None:
                bm.unknown.append(f"blockmap | {files['hrs/linkhrs.lnk']} | program {p.program_id}: block klasörü "
                                  f"{fid:08X} backup'ta yok")
                continue
            p.block_folder = hit.rsplit("/", 1)[0]
            sub = index.get(f"{p.block_folder}/SUBBLK.DBF".lower())
            if sub:
                try:
                    with open(src.materialize(sub), "rb") as fh:
                        head = fh.read(8)
                    p._records = struct.unpack_from("<I", head, 4)[0] if len(head) >= 8 else None  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001 - tanı alanı, zinciri bozmaz
                    p._records = None  # type: ignore[attr-defined]
            p.evidence.append(f"{files['hrs/linkhrs.lnk']} @0x{off:X}: block klasörü {fid:08X}")
    else:
        bm.unknown.append(f"blockmap | {pd or '.'}/hrs/linkhrs.lnk | yok: program ↔ block klasörü bağı kurulamadı")

    # 3-5) program -> CPU -> station
    stations = {}
    if files["hOmSave7/s7hstatx/HOBJECT1.DBF"]:
        trunc = _dbf_truncated(src, files["hOmSave7/s7hstatx/HOBJECT1.DBF"])
        for r in _rows(src, files["hOmSave7/s7hstatx/HOBJECT1.DBF"]):
            sid, typ = _int(r.get("ID")), _int(r.get("OBJTYP"))
            if sid is not None and not trunc and (_int(r.get("OBJLEVEL")) == 5 or typ in STATION_TYPES):
                bm.station_ids.setdefault(pd, set()).add(sid)
            if sid is not None and typ in STATION_TYPES:
                stations[sid] = (_str(r.get("NAME")), STATION_TYPES[typ])
                bm.stations[(pd, sid)] = stations[sid]
    st = bm.stats.setdefault(pd or ".", {})
    st["program"] = len(progs)
    st["program_with_block_folder"] = sum(1 for p in progs.values() if p.block_folder)
    st["station_in_s7hstatx"] = len(stations)
    # ikinci bağımsız yol (RELID 1315838) + station STEP 7 sürüm memo'su: hata bu ikisini atlatır, ana zinciri bozmaz
    station_cpu_second: dict = {}
    try:
        station_cpu_second = _station_cpu_second(src, files["hOmSave7/s7hstatx/HRELATI1.DBF"], stations)
    except Exception as e:  # noqa: BLE001
        bm.unknown.append(f"blockmap | {files['hOmSave7/s7hstatx/HRELATI1.DBF']} | station -> CPU ikinci yolu okunamadı: "
                          f"{type(e).__name__}: {e}")
    st[f"station -> CPU ikinci yol (RELID {REL_STATION_TO_CPU}) çözülen CPU"] = len(station_cpu_second)
    try:
        _station_step7(src, pd, files["hOmSave7/s7hstatx/HATTRME1.DBF"], index, stations, bm)
    except Exception as e:  # noqa: BLE001
        bm.unknown.append(f"blockmap | {files['hOmSave7/s7hstatx/HATTRME1.DBF']} | station STEP 7 sürüm memo'su okunamadı: "
                          f"{type(e).__name__}: {e}")
    second_warned: set = set()
    for d in CPU_DIRS:
        rel_f, obj_f = files[f"hOmSave7/{d}/HRELATI1.DBF"], files[f"hOmSave7/{d}/HOBJECT1.DBF"]
        if not rel_f:
            continue
        rels = _rows(src, rel_f)
        st[f"{d}: HRELATI1 satır"] = len(rels)
        st[f"{d}: RELID=16 satır"] = sum(1 for r in rels if _int(r.get("RELID")) == REL_PROGRAM)
        prog_cpu_ids = {_int(r.get("SOBJID")) for r in rels
                        if _int(r.get("RELID")) == REL_PROGRAM and _int(r.get("TOBJID")) in progs} - {None}
        st[f"{d}: CPU-station ilişkisi (TOBJTYP 1314972/1315656)"] = sum(
            1 for r in rels if _int(r.get("TOBJTYP")) in REL_CPU_IN_STATION)
        cpus = {}
        cpu_unit: dict = {}
        if obj_f:
            for r in _rows(src, obj_f):
                cid = _int(r.get("ID"))
                if cid is not None:
                    cpus[cid] = (_str(r.get("NAME")), _int(r.get("SUBSTATN")), _int(r.get("MODULN")))
                    cpu_unit[cid] = _int(r.get("UNITID"))
        cpu_station = {}
        for r in rels:
            if _int(r.get("TOBJTYP")) in REL_CPU_IN_STATION and _int(r.get("SOBJID")) is not None:
                cid_, unit = _int(r.get("SOBJID")), _int(r.get("TUNITID"))
                # station listesindeki TUNITID önce gelir: CPU -> rack ilişkisi (TOBJTYP 1315656) TUNITID 0 / station dışı
                # değer taşıyabilir; ilk satır sonraki geçerli station bağını kapatmasın
                if cid_ not in cpu_station or (unit in stations and cpu_station[cid_] not in stations):
                    cpu_station[cid_] = unit
        # Yedek bağ: CPU (SOBJID) -> station tipli nesne (TOBJTYP station tipi, TOBJID = station ID, station listesinde).
        # Gerçek projelerde H-system'in ikinci CPU'su (rack 1) yalnız bu ilişkiyle station'a bağlı (alan gözlemi).
        cpu_station_obj: dict = {}
        for r in rels:
            cid_, tid_ = _int(r.get("SOBJID")), _int(r.get("TOBJID"))
            if (_int(r.get("RELID")) == REL_CPU_TO_STATION_OBJ and _int(r.get("TOBJTYP")) in STATION_OBJTYPS
                    and cid_ is not None and tid_ in stations):
                cpu_station_obj.setdefault(cid_, tid_)
        st[f"{d}: CPU-station yedek bağı (RELID {REL_CPU_TO_STATION_OBJ}) çözülen CPU"] = len(cpu_station_obj)
        for r in rels:
            if _int(r.get("RELID")) != REL_PROGRAM:
                continue
            cid, pid = _int(r.get("SOBJID")), _int(r.get("TOBJID"))
            p = progs.get(pid)
            if p is None:
                continue
            p._cpu_id = cid  # type: ignore[attr-defined]
            if cid in cpus:
                p.cpu_name, p.rack, p.slot = cpus[cid]
            p.evidence.append(f"{rel_f}: RELID 16 CPU {cid} -> program {pid}")
            sid = cpu_station.get(cid)
            if sid is None and cpu_unit.get(cid) in stations:      # H-system yedek CPU: HOBJECT1.UNITID = station
                sid = cpu_unit[cid]
                p.evidence.append(f"{obj_f}: CPU {cid} UNITID -> station {sid}")
            if sid is None and cid in cpu_station_obj:             # H-system ikinci CPU: RELID 1315839 -> station
                sid = cpu_station_obj[cid]
                p.evidence.append(f"{rel_f}: CPU {cid} -> station {sid} (RELID {REL_CPU_TO_STATION_OBJ}, yedek bağ)")
            second = station_cpu_second.get(cid)
            if second is not None:                                  # ikinci yol: eksik bağı doldurur, çelişirse mevcut yol kazanır
                s_rel = files["hOmSave7/s7hstatx/HRELATI1.DBF"]
                if sid is None:
                    sid = second
                    p.evidence.append(f"{s_rel}: station {sid} -> CPU {cid} (RELID {REL_STATION_TO_CPU}, ikinci yol)")
                elif sid != second and (pd, cid) not in second_warned:
                    second_warned.add((pd, cid))
                    bm.unknown.append(f"blockmap | {s_rel} | CPU {cid}: ikinci yol (RELID {REL_STATION_TO_CPU}) station {second} "
                                      f"diyor, mevcut yol station {sid}; mevcut yol esas alındı")
            if sid is not None:
                p.station_id = sid
                if sid in stations:
                    p.station_name, p.station_type = stations[sid]
                    p.evidence.append(f"{files['hOmSave7/s7hstatx/HOBJECT1.DBF']}: station {sid}")
                s7h = index.get(f"{pd}/hOmSave7/s7hstatx/{sid:x}.s7h".lower() if pd else f"homsave7/s7hstatx/{sid:x}.s7h")
                p.s7h = s7h
        # station'sız CPU tanısı (yalnız sayısal ID / rack / slot; ad yok), histogram CPU ID'sine göre
        orphans = []
        for cid in sorted(prog_cpu_ids):
            if (cpu_station.get(cid) is not None or cpu_unit.get(cid) in stations or cid in cpu_station_obj
                    or cid in station_cpu_second):
                continue
            name_rack_slot = cpus.get(cid, (None, None, None))
            hist: dict = {}
            for r in rels:
                if cid in (_int(r.get("SOBJID")), _int(r.get("TOBJID"))):
                    k = f"RELID {_int(r.get('RELID'))}/TOBJTYP {_int(r.get('TOBJTYP'))}"
                    hist[k] = hist.get(k, 0) + 1
            orphans.append(f"CPU ID {cid}: rack {name_rack_slot[1]}, slot {name_rack_slot[2]}, UNITID {cpu_unit.get(cid)}, "
                           f"UNITID station listesinde: {'evet' if cpu_unit.get(cid) in stations else 'hayır'}, "
                           f"ilişkiler {hist or 'yok'}")
        if orphans:
            st[f"{d}: station'a bağlanamayan CPU"] = orphans
    is_library = any(k.endswith(".s7l") and k.rsplit("/", 1)[0] == (pd.lower() if pd else "") for k in index)
    for p in progs.values():
        if p.block_folder and p.station_id is None and not is_library:
            if getattr(p, "_cpu_id", None) is not None:
                why = "CPU bulundu, station bağı yok (CPU-station ilişkisi / UNITID / RELID 1315839 yedek bağı eşleşmedi)"
            else:
                why = "CPU bulunamadı (HRELATI1 RELID 16 yok; CPU'suz program olabilir)"
            bm.unknown.append(f"blockmap | {pd or '.'} | program {p.program_id}: {why}")

    # 6) symbol table (hata olursa program/CPU/station sonuçları kaybolmaz)
    try:
        _symbol_links(src, pd, files, index, progs)
    except Exception as e:  # noqa: BLE001
        bm.unknown.append(f"blockmap | {pd or '.'}/YDBs | symbol table bağı okunamadı: {type(e).__name__}: {e}")
    bm.links += sorted(progs.values(), key=lambda x: (x.block_folder or "~", x.program_id))


def _station_cpu_second(src, rel: str | None, stations: dict) -> dict:
    """s7hstatx/HRELATI1: RELID 1315838, SOBJID = station (station listesinde), TOBJID = CPU / PC uygulaması.
    TOBJTYP station tipi olan satır CPU değildir (atlanır). {CPU ID: station ID}; ilk satır kazanır."""
    out: dict = {}
    if not rel:
        return out
    for r in _rows(src, rel):
        sid, cid = _int(r.get("SOBJID")), _int(r.get("TOBJID"))
        if (_int(r.get("RELID")) == REL_STATION_TO_CPU and sid in stations and cid is not None
                and _int(r.get("TOBJTYP")) not in STATION_OBJTYPS):
            out.setdefault(cid, sid)
    return out


def _station_step7(src, pd: str, rel: str | None, index: dict, stations: dict, bm: BlockMap) -> None:
    """s7hstatx/HATTRME1: ATTRIIDM 111853 memo'su (IDM = station ID) -> `bm.station_step7` (confidence low)."""
    if not rel:
        return
    t = _RawMemoDBF(str(src.materialize(rel)), encoding="latin1", char_decode_errors="replace",
                    ignore_missing_memofile=True, parserclass=_RawMemoParser)
    for r in t:
        if _int(r.get("ATTRIIDM")) != ATTR_STATION_S7_VERSIONS:
            continue
        sid = _int(r.get("IDM"))
        if sid not in stations:
            continue
        vers = parse_step7_versions(r.get("MEMOARRAYM"))
        if vers:
            bm.station_step7.setdefault((pd, sid), Step7Info(vers, f"{rel}: ATTRIIDM {ATTR_STATION_S7_VERSIONS}"))


def _symbol_links(src, pd: str, files: dict, index: dict, progs: dict) -> None:
    if files["YDBs/YLNKLIST.DBF"]:
        soi = {}
        for r in _rows(src, files["YDBs/YLNKLIST.DBF"]):
            if _int(r.get("TOI")) in progs:
                soi.setdefault(_int(r.get("TOI")), _int(r.get("SOI")))
        paths = {}
        if files["YDBs/SYMLISTS.DBF"]:
            for r in _rows(src, files["YDBs/SYMLISTS.DBF"]):
                paths[_int(r.get("_ID"))] = _str(r.get("_DBPATH"))
        for pid, sid in soi.items():
            sub = paths.get(sid) or (str(sid) if sid is not None else "")
            rel = index.get(f"{pd}/YDBs/{sub}/SYMLIST.DBF".lower() if pd else f"ydbs/{sub}/symlist.dbf")
            if rel:
                progs[pid].symbol_table = rel
                progs[pid].evidence.append(f"{files['YDBs/YLNKLIST.DBF']}: program {pid} -> symbol table {sub}")


def cross_check(bm: BlockMap, station_names: set[str], symtab_jaccard: dict | None = None) -> None:
    """Bağımsız kanıtla güveni yükseltir: HW export station adı eşleşmesi veya symbol table FB seti uyumu."""
    norm = {s.strip().lower() for s in station_names}
    for p in bm.links:
        why = []
        if p.station_name and p.station_name.strip().lower() in norm:
            why.append("station adı HW export ile aynı")
        if symtab_jaccard and p.symbol_table and symtab_jaccard.get(p.symbol_table, 0) >= 0.5:
            why.append(f"symbol table FB seti uyumu {symtab_jaccard[p.symbol_table]:.0%}")
        if p.block_folder and p.station_id is not None and why:
            p.confidence = "KANIT"
            p.evidence.append("çapraz kontrol: " + ", ".join(why))


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if (a or b) else 0.0


def symbol_cross_check(link: ProgramLink, folder_blocks: set, sym_blocks: set,
                       station_names=()) -> tuple[float | None, str]:
    """Block klasörü ↔ symbol table uyumu. (skor | None, kısa açıklama).

    FB setleri ikisinde de doluysa FB Jaccard (>= %50 KANIT). FB tarafı boşsa tüm tiplerle (FC/DB/SFB/SFC) karşılaştırır:
    en az 3 ortak block + Jaccard >= %50. Kontrol yapılamıyorsa None ("%0" yazılmaz). `link.confidence/evidence` set edilir
    (zincir tam + station var + bağımsız kanıt: HW export station adı veya bu uyum)."""
    fa = {x for x in folder_blocks if x[0] == "FB"}
    fs = {x for x in sym_blocks if x[0] == "FB"}
    score: float | None
    if fa and fs:
        score = _jaccard(fa, fs)
        note = f"FB seti uyumu {score:.0%}"
    elif not folder_blocks or not sym_blocks:
        score, note = None, "kontrol yapılamadı: symbol table'da karşılaştırılacak block yok" \
            if not sym_blocks else "kontrol yapılamadı: block klasöründe karşılaştırılacak block yok"
    else:
        common = len(set(folder_blocks) & set(sym_blocks))
        j = _jaccard(set(folder_blocks), set(sym_blocks))
        if common >= 3:
            score, note = j, f"FB yok, tüm tiplerle uyum {j:.0%} ({common} ortak block)"
        else:
            score, note = None, f"kontrol yapılamadı: FB yok, tüm tiplerde yalnız {common} ortak block (en az 3 gerekir)"
    why = []
    norm = {s.strip().lower() for s in station_names}
    if link.station_name and link.station_name.strip().lower() in norm:
        why.append("station adı HW export ile aynı")
    if score is not None and score >= 0.5:
        why.append(f"symbol table {note}")
    if link.block_folder and link.station_id is not None and why:
        link.confidence = "KANIT"
        link.evidence.append("çapraz kontrol: " + ", ".join(why))
    return score, note


def diagnostics(bm: BlockMap) -> str:
    """Müşteri adı İÇERMEYEN tanı metni (ID'ler, dosya var/yok, çözüm durumu) — geliştiriciyle paylaşılabilir."""
    out = ["Block klasörü ↔ AS zinciri tanısı (isimler maskeli)", ""]
    masks = {}
    for i, (pd, fs) in enumerate(sorted(bm.files.items()), 1):
        masks[pd] = f"<proje {i}>"
        out.append(f"## proje {i}")
        out += [f"- {k}: {v}" for k, v in fs.items()]
    out.append("")
    for i, (pd, stt) in enumerate(sorted(bm.stats.items()), 1):
        out.append(f"## proje {list(sorted(bm.files)).index(pd) + 1 if pd in bm.files else i} sayılar")
        out += [f"- {k}: {v}" for k, v in stt.items()]
    out.append("")
    for p in bm.links:
        out.append(f"- program {p.program_id}: block klasörü {p.block_folder.rsplit('/', 1)[-1] if p.block_folder else '-'}, "
                   f"CPU {'var' if p.cpu_name else '-'}, station {p.station_id if p.station_id is not None else '-'} "
                   f"({p.station_type or '-'}), symbol {'var' if p.symbol_table else '-'}, güven {p.confidence}"
                   + (f", kayıt {rec}{' (boş)' if rec == 0 else ''}"
                      if (rec := getattr(p, "_records", None)) is not None else ""))
    if bm.unknown:
        out += ["", "## çözülemeyenler"]
        for u in bm.unknown:
            for pd, m in sorted(masks.items(), key=lambda x: -len(x[0])):
                if pd not in (".", ""):
                    u = u.replace(pd, m)
            out.append(f"- {u}")
    return "\n".join(out) + "\n"


__all__ = ["BlockMap", "ProgramLink", "Step7Info", "parse_step7_versions", "step7_fallback_versions", "mapped_stations", "resolve", "cross_check", "symbol_cross_check", "diagnostics"]
