"""
Keşif: kaynağın (klasör veya zip) dosya indeksinden, analiz yapmadan ne bulunduğunu listeler.

Bulunanlar: multiproject (*.s7f), proje (*.s7p), block klasörleri (ombstx/offline/<8hex>/SUBBLK.DBF),
HW Config (*.s7h, .cfg export), symbol table (YDBs/SYMLIST.DBF, *.asc/*.sdf export),
WinCC OS projeleri (*.mcp içeren klasör), iç içe arşivler (*.zip/*.7z).
Tüm path'ler tam tutulur: aynı isimli dosyalar yüzlerce kez tekrar eder.
"""
from __future__ import annotations

import re
import struct
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .parsers import alm_keys, cfc_export, installed_sw
from .parsers.wincc_export import looks_like_export
from .source import Entry, Source, open_source

_HEX8 = re.compile(r"^[0-9A-Fa-f]{8}$")
_WINCC_BUILD = re.compile(rb"V0?\d\.\d\d\.\d\d\.\d\d")
_ARCHIVE_EXT = (".zip", ".7z", ".rar")
_SYMBOL_EXPORT_EXT = (".asc", ".sdf")


def _iso(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return "-"


def dbf_record_count_from_head(head: bytes) -> int | None:
    return struct.unpack("<I", head[4:8])[0] if len(head) >= 8 else None


def is_hw_cfg_head(head: bytes) -> bool:
    """HW Config export'u mu? (WinCC'nin TemplateControl.cfg vb. dosyalarını eler)."""
    return b"#STEP7_VERSION" in head or b"\nSTATION " in head or head.startswith(b"STATION ")


@dataclass
class BlockFolderInfo:
    path: str
    project: str
    dbf: str
    dbt: str | None
    dbf_size: int
    dbf_mtime: str
    n_records: int | None
    dbt_size: int | None
    dbt_mtime: str | None
    has_baustein: bool
    is_library: bool = False      # .s7l library projesi (ör. master data library) -> AS değil
    program_no: int = 1           # projedeki kaçıncı dolu block klasörü (S7 program)
    n_programs: int = 1           # projedeki dolu block klasörü sayısı

    @property
    def is_empty(self) -> bool:
        return self.n_records == 0

    @property
    def owner_name(self) -> str:
        """Proje / library adı; proje dosyası yoksa ombstx'in üstündeki klasör adı."""
        if self.project and self.project != "-":
            return Path(self.project).name or self.project
        parts = self.path.split("/")
        i = next((k for k, x in enumerate(parts) if x.lower() == "ombstx"), 0)
        return parts[i - 1] if i > 0 else "-"

    @property
    def label(self) -> str:
        """Okunur etiket: 'Proje', 'Proje · S7 program 2/3', 'Lib (library)'. Klasör hex'i path'te kalır."""
        name = self.owner_name
        if self.is_empty:
            return f"{name} (boş block klasörü {self.path.rsplit('/', 1)[-1]})"
        if self.is_library:
            return f"{name} (library)"
        if self.n_programs > 1:
            return f"{name} · S7 program {self.program_no}/{self.n_programs}"
        return name


@dataclass
class OsProjectInfo:
    path: str
    project: str            # içinde bulunduğu .s7p projesi ('-' = proje dışında: OS PC'den kopya)
    mcp: str
    wincc_build: str
    n_files: int
    custom_pictures: int
    faceplates_and_templates: int
    vbs_modules: int
    vbs_actions: int
    c_actions: int
    newest_mtime: str
    build_candidates: list = field(default_factory=list)   # .mcp'deki tüm versiyon dizileri
    is_library: bool = False                               # .s7l library projesinin içindeki OS (gerçek OS değil)
    root_name: str = ""                                    # .mcp kökte (path == ''): klasör / zip adı

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1] or self.root_name or "?"


@dataclass
class DiscoveryResult:
    root: str
    multiprojects: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    libraries: list[str] = field(default_factory=list)          # *.s7l (library projeleri, master data library)
    block_folders: list[BlockFolderInfo] = field(default_factory=list)
    s7h_files: list[str] = field(default_factory=list)
    cfg_exports: list[str] = field(default_factory=list)
    symbol_tables: list[str] = field(default_factory=list)
    symbol_exports: list[str] = field(default_factory=list)
    os_projects: list[OsProjectInfo] = field(default_factory=list)
    archives: list[str] = field(default_factory=list)
    wincc_exports: list[str] = field(default_factory=list)     # Configuration Studio tag/alarm export'ları (.txt)
    installed_sw_files: list[str] = field(default_factory=list)   # SIMATIC Installed Software Information export'u (.csv)
    alm_key_files: list[str] = field(default_factory=list)        # ALM 'License keys' export'u (.csv)
    cfc_ps_files: list[str] = field(default_factory=list)         # Global/*_PS.csv (CFC export: parametre / I/O; başlık imzası eşleşenler)
    cfc_b_files: list[str] = field(default_factory=list)          # Global/*_B.csv (CFC export: block listesi)
    cfc_hwc_files: list[str] = field(default_factory=list)        # CFC_HWC_data.xml
    sct_overview_files: list[str] = field(default_factory=list)   # Global/SCT/MP_Overview.xml
    warnings: list[str] = field(default_factory=list)
    markers: dict = field(default_factory=dict)     # "ne var / ne yok": {işaret: dosya sayısı}, ör. pdl, mdf, s7asrcom
    n_files: int = 0
    total_bytes: int = 0
    marker_examples: dict = field(default_factory=dict)   # işaret -> en çok 3 MASKELİ örnek yol (forensic_coverage.json found_path)
    unused = None       # (dataclass alanı DEĞİL) forensics.scan_unused özeti; rapor.json'a girmez

    def to_dict(self) -> dict:
        return asdict(self)

    def input_kinds(self) -> list[str]:
        """DAHİLİ girdi türü etiketi (0AS; backup türleri karıştırılmaz): multiproject / project / library / os_only / export_only /
        diagnostics. Kullanıcı çıktısına girmez (forensic_coverage.json)."""
        kinds: list[str] = []
        if self.multiprojects:
            kinds.append("multiproject")
        if self.projects:
            kinds.append("project")
        if self.libraries:
            kinds.append("library")
        real_os = [o for o in self.os_projects if not o.is_library]
        if real_os and not self.projects:
            kinds.append("os_only")
        mk = self.markers or {}
        if not self.projects and not real_os and (self.cfg_exports or self.symbol_exports or self.wincc_exports
                                                  or self.installed_sw_files or self.alm_key_files):
            kinds.append("export_only")
        if any(mk.get(k) for k in ("sql_errorlog", "evtx", "diagnose")):
            kinds.append("diagnostics")
        if mk.get("pc_image"):
            kinds.append("pc_image")
        # P-C (matris 1): ek backup türleri (DAHİLİ etiket). Ad listesi readiness.BACKUP_KINDS'e P-B tarafından eklenir.
        if any(o.project == "-" for o in real_os):
            kinds.append("os_server_copy")          # .s7p dışında duran OS projesi = OS PC'den kopya (içerik / rol ayrımı yapılmaz)
        if mk.get("archive_runtime"):
            kinds.append("runtime_archive")         # ArchiveManager/ veya <OS>Alg/Tlg segment dosyası izi (içerik okunmaz)
        if mk.get("batch"):
            kinds.append("batch")
        if mk.get("routecontrol"):
            kinds.append("route_control")
        if any(b.is_library and not b.is_empty for b in self.block_folders):
            kinds.append("master_data_library")     # içinde dolu block klasörü olan .s7l
        return kinds

    def standalone_projects(self) -> list[str]:
        """MP'ye bağlı olmayan .s7p (kullanıcı etiketi 'multiproject dışı proje'): backup'ta .s7f varken, proje klasörü hiçbir
        .s7f'nin klasörünün altında değilse. .s7f yoksa boş (multiproject kavramı yok; tek proje 'dışı' sayılmaz).
        Multiproject üyeliği .s7f içeriğinden okunmuyor (biçim bilinmiyor): klasör içerme kuralı, ÇIKARIM."""
        if not self.multiprojects:
            return []
        mp_dirs = [m.rsplit("/", 1)[0] if "/" in m else "" for m in self.multiprojects]
        out = []
        for p in self.projects:
            d = p.rsplit("/", 1)[0] if "/" in p else ""
            if not any(md == "" or d == md or d.startswith(md + "/") for md in mp_dirs):
                out.append(p)
        return out

    def project_label(self, rel: str) -> str:
        """Proje listesinde gösterilecek etiket: 'multiproject dışı proje' ya da boş."""
        return "multiproject dışı proje" if rel in self.standalone_projects() else ""


# Backup yeterlilik tablosu için sayılan işaretler (path küçük harf, '/' ile)
_MARKER_DIRS = {"s7asrcom": "/s7asrcom/", "s7cfc": "/s7cfc/", "homsave7": "/homsave7/", "ydbs": "/ydbs/",
                "gracs": "/gracs/", "s7netze": "/s7netze/"}
_MARKER_EXT = {".pdl": "pdl", ".mdf": "mdf", ".ldf": "ldf", ".evtx": "evtx", ".awl": "awl", ".scl": "scl",
               ".gsd": "gsd", ".gse": "gsd", ".gsg": "gsd", ".pck": "pck", ".fct": "fct",
               ".sbb": "batch", ".sbx": "batch",      # BATCH proje dosyaları (*.sbb / *.sbx)
               ".vhd": "pc_image", ".vhdx": "pc_image", ".vmdk": "pc_image", ".wim": "pc_image",
               ".tib": "pc_image", ".e01": "pc_image"}     # PC imajı (disk / sanal disk imajı; içi okunmaz)
# Route Control proje dosya adı kalıbı kaynakla teyit edilmedi: yalnız klasör adı 'routecontrol' (boşluksuz) sayılır.
_MARKER_DIRS["routecontrol"] = "/routecontrol/"
_MARKER_DIRS["archive_runtime"] = "/archivemanager/"
_BATCH_SIG = b"[BATCH_SOFTWARE]"       # BatchPrj/batch.ini bölüm başlığı (ad + imza birlikte aranır)
_BATCH_INI_MAX = 64 * 1024
_ARCHIVE_SEG = re.compile(r"(alg|tlg)(_.*)?\.(mdf|ldf)$")      # <OS>Alg.mdf, <OS>Tlg.ldf, <OS>_ALG_<tarih>.mdf (parsers.wincc.archive_files ile aynı kalıp)


def _markers(rel: str) -> list[str]:
    low = "/" + rel.lower()
    out = [k for k, d in _MARKER_DIRS.items() if d in low]
    name = low.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    if dot >= 0 and name[dot:] in _MARKER_EXT:
        out.append(_MARKER_EXT[name[dot:]])
    if _ARCHIVE_SEG.search(name) and "archive_runtime" not in out:
        out.append("archive_runtime")
    if name.startswith("gsdml") and name.endswith(".xml"):          # GSDML-<üretici>-<cihaz>-<tarih>.xml
        out.append("gsdml")
    if name == "loadprot.log":                                       # ES yükleme / compile protokolü
        out.append("loadprot")
    if name.startswith("errorlog"):
        out.append("sql_errorlog")
    if "/diagnose/" in low or "/diagnostics/" in low:
        out.append("diagnose")
    return out


# WinCC .mcp OLE compound (D0 CF 11 E0); bu imzalı .mcp dosyaları başka uygulamaların veritabanı (gerçek projede görüldü)
_NOT_WINCC_MCP = (b"\x00\x01\x00\x00Standard Jet", b"SQLite format 3\x00")


def pick_wincc_build(raw: bytes) -> tuple[str, list[str]]:
    """
    .mcp'deki versiyon dizilerinden WinCC build'i seçer. Gerçek projede (2026-10) .mcp'de 'V08.00.00.00' (format
    sürümü, build değil) ile 'V07.03.20.04' birlikte görüldü: sıfır build'li ('xx.00.00.00') diziler ancak başka aday
    yoksa kullanılır. -> (seçilen, tüm adaylar)
    """
    found = []
    for blob in (raw, raw.replace(b"\x00", b"")):          # ASCII veya UTF-16
        for m in _WINCC_BUILD.finditer(blob):
            v = m.group().decode()
            if v not in found:
                found.append(v)
    real = [v for v in found if not v.endswith(".00.00")]
    pick = real[0] if real else (found[0] if found else "")
    return pick, found


def owner_project(rel_dir: str, project_dirs: list[str]) -> str:
    """En yakın üst klasördeki .s7p projesi (yoksa '-')."""
    best = None
    for p in project_dirs:
        if (p == "" or rel_dir == p or rel_dir.startswith(p + "/")) and (best is None or len(p) > len(best)):
            best = p
    return best if best is not None else "-"


def _root_label(label: str) -> str:
    """Kaynak etiketinden (klasör yolu veya zip yolu) OS adı: klasör adı / zip dosya adı (uzantısız)."""
    p = Path(str(label).replace("\\", "/"))
    return (p.stem if p.suffix.lower() == ".zip" else p.name) or "?"


def _summarize_os(files: list[Entry], os_dir: str) -> Counter:
    c = Counter()
    newest = 0.0
    skip = len(os_dir) + 1 if os_dir else 0
    for e in files:
        parts = [p.lower() for p in e.rel[skip:].split("/")]
        low = parts[-1]
        c["n_files"] += 1
        newest = max(newest, e.mtime)
        if parts[0] == "gracs" and len(parts) == 2 and low.endswith(".pdl"):
            c["faceplates_and_templates" if low.startswith("@") else "custom_pictures"] += 1
        elif parts[0] == "scriptlib" and low.endswith(".bmo"):
            c["vbs_modules"] += 1
        elif parts[0] == "scriptact" and low.endswith(".bac"):
            c["vbs_actions"] += 1
        elif "pas" in parts[:-1] and low.endswith(".pas"):
            c["c_actions"] += 1
    c["newest"] = newest
    return c


def discover_source(src: Source) -> DiscoveryResult:
    res = DiscoveryResult(root=src.label, warnings=list(src.warnings))

    def head(rel: str, n: int) -> bytes:
        """Bozuk / şifreli zip üyesi veya erişilemeyen dosya keşfi durdurmaz: uyarı + boş."""
        try:
            return src.read_head(rel, n)
        except Exception as ex:  # noqa: BLE001
            res.warnings.append(f"Okunamadı: {rel} ({type(ex).__name__}: {ex})")
            return b""

    def whole(rel: str) -> bytes:
        try:
            return src.read_bytes(rel)
        except Exception as ex:  # noqa: BLE001
            res.warnings.append(f"Okunamadı: {rel} ({type(ex).__name__}: {ex})")
            return b""
    by_dir: dict[str, list[Entry]] = defaultdict(list)
    markers: Counter = Counter()
    examples: dict[str, list[str]] = {}
    try:
        from .inventory import mask_path as _mask       # lazy: inventory discovery'yi import eder
    except Exception:  # noqa: BLE001 - maskeleme yoksa örnek yol yazılmaz (ham yol sızmaz)
        _mask = None
    for e in src.entries:
        by_dir[e.parent].append(e)
        for m in _markers(e.rel):
            markers[m] += 1
            if _mask is not None and len(examples.get(m, ())) < 3:
                mp = _mask(e.rel)
                if mp not in examples.setdefault(m, []):
                    examples[m].append(mp)
        res.n_files += 1
        res.total_bytes += e.size
        low = e.name.lower()
        if low == "batch.ini" and 0 < e.size <= _BATCH_INI_MAX and _BATCH_SIG in head(e.rel, _BATCH_INI_MAX).replace(b"\x00", b"").upper():
            # SIMATIC BATCH izi: ad + [BATCH_SOFTWARE] bölümü. İçerik / sürüm okunmaz; 'BATCH yok' iddiası bundan çıkmaz.
            markers["batch"] += 1
            if _mask is not None and len(examples.get("batch", ())) < 3:
                mp = _mask(e.rel)
                if mp not in examples.setdefault("batch", []):
                    examples["batch"].append(mp)
        if e.size > 32 and "/wincproj/" not in f"/{e.rel.lower()}" and low.endswith((".csv", ".txt")):
            # ad kalıbı + başlık imzası (ikisi birden): Installed Software / ALM license keys
            if installed_sw.is_name(e.rel) and installed_sw.looks_like(head(e.rel, 4096)):
                res.installed_sw_files.append(e.rel)
                continue
            if alm_keys.is_name(e.rel) and alm_keys.looks_like(head(e.rel, 4096)):
                res.alm_key_files.append(e.rel)
                continue
            kind = cfc_export.is_name(e.rel) if low.endswith(".csv") else ""
            if kind and cfc_export.looks_like(head(e.rel, 4096), kind):      # ad kalıbı + başlık imzası
                (res.cfc_ps_files if kind == "ps" else res.cfc_b_files).append(e.rel)
                continue
        if low == "cfc_hwc_data.xml":
            res.cfc_hwc_files.append(e.rel)
            continue
        if low == "mp_overview.xml" and "/sct/" in f"/{e.rel.lower()}":
            res.sct_overview_files.append(e.rel)
            continue
        if low.endswith(".s7f"):
            res.multiprojects.append(e.rel)
        elif low.endswith(".s7p"):
            res.projects.append(e.rel)
        elif low.endswith(".s7l"):
            res.libraries.append(e.rel)
        elif low.endswith(".s7h"):
            res.s7h_files.append(e.rel)
        elif low.endswith(".cfg") and "/wincproj/" not in f"/{e.rel.lower()}":
            if is_hw_cfg_head(head(e.rel, 4096)):
                res.cfg_exports.append(e.rel)
        elif low.endswith(_SYMBOL_EXPORT_EXT):
            res.symbol_exports.append(e.rel)
        elif low == "symlist.dbf":
            res.symbol_tables.append(e.rel)
        elif low.endswith(_ARCHIVE_EXT):
            res.archives.append(e.rel)
        elif low.endswith(".txt") and e.size > 64 and "/wincproj/" not in f"/{e.rel.lower()}":
            if looks_like_export(head(e.rel, 16384)):
                res.wincc_exports.append(e.rel)
    res.markers = dict(markers)
    res.marker_examples = examples
    try:    # kullanılmayan dosya özeti (dahili, alan değil: rapor.json'a girmez; paket = orijinal aynı liste)
        from .forensics import scan_unused
        res.unused = scan_unused(src.entries)
    except Exception as ex:  # noqa: BLE001
        res.warnings.append(f"Kullanılmayan dosya listesi çıkarılamadı ({type(ex).__name__}: {ex})")
    project_dirs = [p.rsplit("/", 1)[0] if "/" in p else "" for p in res.projects]
    library_dirs = [p.rsplit("/", 1)[0] if "/" in p else "" for p in res.libraries]

    # Block klasörleri
    for d, files in sorted(by_dir.items()):
        parts = d.lower().split("/")
        if len(parts) < 3 or parts[-3:-1] != ["ombstx", "offline"] or not _HEX8.match(parts[-1]):
            continue
        names = {f.name.lower(): f for f in files}
        dbf = names.get("subblk.dbf")
        if not dbf:
            continue
        dbt = names.get("subblk.dbt")
        owner = owner_project(d, project_dirs + library_dirs)
        res.block_folders.append(BlockFolderInfo(
            path=d, project=owner, is_library=owner != "-" and owner in library_dirs and owner not in project_dirs,
            dbf=dbf.rel, dbt=dbt.rel if dbt else None,
            dbf_size=dbf.size, dbf_mtime=_iso(dbf.mtime),
            n_records=dbf_record_count_from_head(head(dbf.rel, 8)),
            dbt_size=dbt.size if dbt else None, dbt_mtime=_iso(dbt.mtime) if dbt else None,
            has_baustein="baustein.dbf" in names,
        ))
        if dbt is None:
            res.warnings.append(f"{d}: SUBBLK.DBT yok -> instance eşlemesi yapılamaz")
        elif abs(dbt.mtime - dbf.mtime) > 24 * 3600:
            res.warnings.append(f"{d}: SUBBLK.DBF ve .DBT tarihleri >1 gün farklı -> memo eşleşmesi kontrol edilmeli")

    # Projedeki S7 program sırası (dolu block klasörleri, path sırasıyla)
    by_owner: dict = defaultdict(list)
    for b in res.block_folders:
        if not b.is_empty:
            by_owner[(b.project, b.owner_name)].append(b)
    for bs in by_owner.values():
        for i, b in enumerate(sorted(bs, key=lambda x: x.path.lower()), 1):
            b.program_no, b.n_programs = i, len(bs)

    # OS projeleri: kök seviyesinde .mcp olan klasör
    os_dirs = sorted(d for d, files in by_dir.items() if any(f.name.lower().endswith(".mcp") for f in files))
    os_dirs = [d for d in os_dirs if not any(d != o and d.startswith(o + "/") for o in os_dirs)]
    for d in os_dirs:
        # d == "": girdi klasörün / zip'in kendisi WinCC projesi (.mcp kökte)
        pre = d + "/" if d else ""
        files = [e for e in src.entries if e.rel.startswith(pre)]
        mcp = next(f for f in sorted(by_dir[d], key=lambda x: x.name) if f.name.lower().endswith(".mcp"))
        raw = whole(mcp.rel) if mcp.size < 50_000_000 else b""
        if raw.startswith(_NOT_WINCC_MCP):
            continue           # .mcp uzantılı Access (Jet) / SQLite veritabanı (ör. proje 'u7' klasörü): WinCC projesi değil
        build, cands = pick_wincc_build(raw)
        s = _summarize_os(files, d)
        res.os_projects.append(OsProjectInfo(
            path=d, project=owner_project(d, project_dirs + library_dirs), mcp=mcp.name,
            wincc_build=build, build_candidates=cands, n_files=s["n_files"],
            is_library=owner_project(d, project_dirs + library_dirs) in library_dirs
            and owner_project(d, project_dirs + library_dirs) not in project_dirs,
            custom_pictures=s["custom_pictures"], faceplates_and_templates=s["faceplates_and_templates"],
            vbs_modules=s["vbs_modules"], vbs_actions=s["vbs_actions"], c_actions=s["c_actions"],
            newest_mtime=_iso(s["newest"]),
            root_name=_root_label(src.label) if d == "" else "",
        ))

    names = defaultdict(list)
    for p in res.projects:
        names[p.rsplit("/", 1)[-1].lower()].append(p)
    for n, paths in names.items():
        if len(paths) > 1:
            res.warnings.append(f"Aynı proje dosyası birden fazla yerde ({n}): {', '.join(paths)}")
    expanded = set(getattr(src, "expanded", []))
    if expanded:
        res.warnings.append(f"İç içe arşivler açılıp tarandı: {', '.join(sorted(expanded))}")
    unread = [a for a in res.archives if a not in expanded]
    if unread:
        res.warnings.append(f"{len(unread)} iç arşiv okunmadı ({', '.join(unread)}): klasöre açılmalı (path yapısı korunarak).")
    if not res.cfg_exports and res.s7h_files:
        res.warnings.append("HW Config .cfg export'u yok -> .s7h binary fallback kullanılacak (F-I/O ve detay eksik olabilir)")
    return res


def discover(path: Path, progress=None) -> DiscoveryResult:
    with open_source(path, progress) as src:
        return discover_source(src)


def render_markdown(r: DiscoveryResult) -> str:
    out = ["# Keşif raporu", "", f"- Kaynak: `{r.root}`",
           f"- {r.n_files} dosya, {r.total_bytes / 1e6:.1f} MB", ""]

    def lst(title: str, items: list[str]) -> None:
        out.append(f"## {title} ({len(items)})")
        out.extend(f"- `{i}`" for i in items) if items else out.append("- yok")
        out.append("")

    lst("Multiproject (*.s7f)", r.multiprojects)
    lst("Proje (*.s7p)", [f"{p} ({lab})" if (lab := r.project_label(p)) else p for p in r.projects])
    lst("Library projesi (*.s7l)", r.libraries)
    out.append(f"## Block klasörleri ({len(r.block_folders)})")
    if r.block_folders:
        out += ["| Klasör | Proje | Kayıt | DBF MB | DBT MB | DBF tarih | DBT tarih |", "|---|---|---|---|---|---|---|"]
        for b in r.block_folders:
            dbt = f"{b.dbt_size / 1e6:.1f}" if b.dbt_size is not None else "yok"
            rec = "boş" if b.is_empty else str(b.n_records)
            out.append(f"| `{b.path}` | `{b.project}` | {rec} | {b.dbf_size / 1e6:.1f} | {dbt} | {b.dbf_mtime} | {b.dbt_mtime or '-'} |")
    else:
        out.append("- yok")
    out.append("")
    lst("HW Config .cfg export", r.cfg_exports)
    lst("HW Config .s7h", r.s7h_files)
    lst("Symbol table (SYMLIST.DBF)", r.symbol_tables)
    lst("Symbol export (.asc/.sdf)", r.symbol_exports)
    lst("WinCC Configuration Studio export (.txt)", r.wincc_exports)
    lst("Installed Software export (.csv)", r.installed_sw_files)
    lst("ALM license keys export (.csv)", r.alm_key_files)
    lst("CFC export (PS.csv)", r.cfc_ps_files)
    lst("CFC export (B.csv)", r.cfc_b_files)
    lst("CFC_HWC_data.xml", r.cfc_hwc_files)
    lst("SCT MP_Overview.xml", r.sct_overview_files)
    out.append(f"## WinCC OS projeleri ({len(r.os_projects)})")
    if r.os_projects:
        out += ["| Klasör | Proje | WinCC build | Dosya | Custom picture | @pdl | .bmo | .bac | .pas | En yeni |",
                "|---|---|---|---|---|---|---|---|---|---|"]
        for o in r.os_projects:
            out.append(f"| `{o.path}` | `{o.project}` | {o.wincc_build or '?'} | {o.n_files} | {o.custom_pictures} | "
                       f"{o.faceplates_and_templates} | {o.vbs_modules} | {o.vbs_actions} | {o.c_actions} | {o.newest_mtime} |")
    else:
        out.append("- yok")
    out.append("")
    lst("İç içe arşivler", r.archives)
    lst("Uyarılar", r.warnings)
    return "\n".join(out)
