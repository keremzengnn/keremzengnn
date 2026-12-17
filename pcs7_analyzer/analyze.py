"""
Analiz: keşif sonucunu parser'larla işleyip rapordan bağımsız `Analysis` modelini üretir.

Her sonuç kaynağını (dosya yolu) ve gerekiyorsa güven seviyesini taşır. Bir dosya okunamazsa
analiz durmaz: uyarı eklenir, ilgili bölüm "okunamadı" olarak raporlanır.
"""
from __future__ import annotations

import copy
import re
import traceback
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import __version__
from .discovery import BlockFolderInfo, DiscoveryResult, OsProjectInfo, discover_source, owner_project
from .parsers.subblk import (CUSTOM_LIKE, STANDARD_LIBRARY, block_category, effective_instances, is_siemens_author,
                             record_instance_issues,
                             unknown_authors)
from .unknown import UnknownRecorder
from .model import Confidence, Finding
from .parsers import (
    compare_os, hw_inventory, library_summary, parse_cfg, parse_subblk,
    parse_symbol_asc, parse_symlist_dbf, scan_s7h,
)
from .parsers.wincc import archive_files, list_os_entries, picture_kind, sfc_visualization
from .parsers.wincc_role import read_role
from .parsers.wincc_export import (
    alarms, assign_os, by_os, compare_exports, connections, lm_usage, looks_like_export, parse_export, sfc_struct_tags,
    tag_totals,
)
from .released_modules import MatchStatus, ReleasedModules, fw_matches
from .source import Source, open_source

DATA_DIR = Path(__file__).resolve().parent / "data"


def data_dirs() -> list[Path]:
    """Released Modules CSV arama sırası: exe/çalışma klasörü yanındaki data/, sonra paket içi."""
    import sys
    dirs = [Path.cwd() / "data"]
    if getattr(sys, "frozen", False):
        dirs.insert(0, Path(sys.executable).resolve().parent / "data")
    return dirs + [DATA_DIR]

# ---------------------------------------------------------------------------
# Versiyon eşlemeleri
# ---------------------------------------------------------------------------

# STEP 7 (USED_S7_VERSIONS ilk token'ı major.minor.sp) -> aday PCS 7 ailesi.
# PCS 7 V8.1 = STEP 7 V5.5 SP4 (PCS 7 Readme V8.1 SP1, Bölüm 5). V5.5 SP4 sonraki sürümlerde de kullanılmış
# olabileceğinden tek başına kesin kabul edilmez.
STEP7_TO_PCS7 = {"5.5.4": "V8.1"}

# WinCC build (mcp) major.minor -> (WinCC adı, PCS 7 ailesi, doğrulandı mı)
WINCC_TO_PCS7 = {
    "07.03": ("WinCC V7.3", "V8.1", True),     # PCS 7 Readme V8.1 SP1, Bölüm 5
    "07.02": ("WinCC V7.2", "V8.0", False), "07.04": ("WinCC V7.4", "V8.2", False),
    "07.05": ("WinCC V7.5", "V9.x", False), "08.00": ("WinCC V8.0", "V10.x", False),
    "07.04.01": ("WinCC V7.4 SP1", "V9.0", False),   # PCS 7 V9.0 / SP1-SP3 = WinCC V7.4 SP1 (V8.2 = V7.4); build 3. hanesi SP
}


def wincc_family(build: str) -> tuple[str, str | None, bool]:
    """.mcp build ('V07.04.01.13') -> (WinCC adı, PCS 7 ailesi, doğrulandı mı): önce major.minor.SP, sonra major.minor."""
    mm = re.match(r"V0?(\d+)\.(\d\d)(?:\.(\d\d))?", build or "")
    if not mm:
        return f"WinCC {build}", None, False
    k2 = f"{int(mm.group(1)):02d}.{mm.group(2)}"
    if mm.group(3) and f"{k2}.{mm.group(3)}" in WINCC_TO_PCS7:
        return WINCC_TO_PCS7[f"{k2}.{mm.group(3)}"]
    return WINCC_TO_PCS7.get(k2, (f"WinCC {build}", None, False))

# İç prosedür: kademeli yol
STAGED_PATH = ["V8.2 SP1", "V9.1 SP2", "V10.0 SP2"]     # iç prosedür (kullanıcı: 8.2.1 ve 9.1.2)


def staged_path_from(pcs7: str | None) -> list[str]:
    if not pcs7:
        return STAGED_PATH
    m = re.match(r"V(\d+)\.(\d+|x)", pcs7)
    if not m:
        return STAGED_PATH
    major = int(m.group(1))
    minor = int(m.group(2)) if m.group(2).isdigit() else 0
    if major >= 10:
        return ["V10.0 SP2"]
    if major == 9:
        return ["V10.0 SP2"] if minor >= 1 else ["V9.1 SP2", "V10.0 SP2"]
    if major == 8 and minor >= 2:
        return ["V9.1 SP2", "V10.0 SP2"]
    return STAGED_PATH


# Sürüm taşıyan author önekleri (AdvLib81, DRIVER81, F_SAFE13, COMM71 …). ELEM_400 / ELEM_300 = CPU ailesi, sürüm değil.
_VERSIONED_AUTHOR = re.compile(r"^(AdvLi?b|DRIV(?:ER|R)|F_SAFE|COMM|SFC|LIB)\D*(\d{2,3})$", re.I)


def author_version(author: str) -> str:
    """'AdvLib81' -> 'V8.1', 'AdvLib91' -> 'V9.1', 'AdvLb100' / 'DRIVR100' -> 'V10.0' (3 hane, ÇIKARIM),
    'F_SAFE13' -> 'V1_3'; 'ELEM_400' / 'AdvLibIL' -> ''."""
    a = author.strip()
    m = _VERSIONED_AUTHOR.match(a)
    if not m:
        return ""
    d = m.group(2)
    major, minor = (d[:-1], d[-1])          # 81 -> 8.1, 100 -> 10.0
    return f"V{major}_{minor}" if a.upper().startswith("F_SAFE") else f"V{major}.{minor}"


# ---------------------------------------------------------------------------
# Sonuç modelleri
# ---------------------------------------------------------------------------

@dataclass
class VersionInfo:
    item: str
    value: str
    source: str
    confidence: str = Confidence.HIGH.value


@dataclass
class Station:
    name: str
    source: str
    project: str = "-"
    kind: str = "cfg"                     # cfg / hwtree / s7h
    cpus: list[tuple[str, str, str]] = field(default_factory=list)      # (order, fw, name)
    cps: list[tuple[str, str, str]] = field(default_factory=list)
    slaves: Counter = field(default_factory=Counter)                     # {"ET 200iSP (6ES7 152-...)": n}
    gsd: Counter = field(default_factory=Counter)
    h_sync: int = 0
    f_capable: bool | None = None
    pdm_used: bool | None = None
    f_modules: int = 0
    used_s7_versions: str = ""
    station_text: str = ""                                               # STATION satırı + modül isimleri
    inventory: Counter = field(default_factory=Counter)                  # {(order, fw): n}
    tree_sure: bool = False                                              # hwtree: PN dışındaki tüm düğümler doğrulanmış
    field_io: str = ""                                                   # hwtree: 'ET 200M ×5 (IM 153-2) · GSD ×2 · PN ×1'
    low_nodes: int = 0                                                   # hwtree: doğrulanamayan düğüm sayısı
    names: dict = field(default_factory=dict)                            # {MLFB: HW Config adı} (.cfg) -> model sütunları
    as_kind: str = "proses"                                              # 'proses' | 'haberleşme' (block klasörü / chart yok); `_classify_as_kind`
    as_kind_reason: str = ""                                             # sınıflandırma kanıtı (haberleşme ise dolu)

    @property
    def hw_unread(self) -> bool:
        """kind='hobject': station varlığı HOBJECT1'den biliniyor, HW verisi (.s7h / export) backup'ta okunamadı."""
        return self.kind == "hobject"


@dataclass
class HwMatch:
    order: str
    fw: str
    count: int
    stations: list[str]
    status: str
    note: str = ""
    listed_fw: str = ""          # listedeki FW değerleri (ör. "V6.x")
    fw_status: str = ""          # uyumlu / uyumsuz / belirsiz (…)
    discontinued: str = ""       # listedeki discontinuation tarihi (hâlâ destekli olabilir)
    kind: str = "modül"          # modül / GSD / 3rd party


@dataclass
class CustomBlock:
    kind: str
    number: int
    name: str
    family: str
    author: str
    lang: str
    version: str
    instances: int
    headerless: bool
    category: str = ""              # subblk.block_category (Custom / Şifreli, tanınmayan author / Tanınmayan author / Header'sız)


@dataclass
class BlockFolderResult:
    info: BlockFolderInfo
    as_label: str
    mapping: str                    # nasıl eşlendi
    mapping_confidence: str
    counts: dict = field(default_factory=dict)
    libraries: dict = field(default_factory=dict)          # {lib: {author: n}}
    mixed_versions: dict = field(default_factory=dict)     # {lib: [versions]}
    custom_blocks: list[CustomBlock] = field(default_factory=list)
    top_instances: list[tuple[str, int]] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    unused_library_fbs: list[str] = field(default_factory=list)
    f_driver_instances: int = 0
    unresolved_instances: int = 0
    # Instance çözümleme nedenleri / DBT formatı (parsers.subblk; record_instance_issues ile unknown'a yazılır)
    unresolved_reasons: dict = field(default_factory=dict)   # {INSTANCE_ISSUE_*: n}
    unresolved_examples: list = field(default_factory=list)  # [(DB no, neden, ham hex)]
    memo_format: str = ""                                    # 'db3' / 'db4' ('' = DBT okunmadı)
    memo_block_size: int = 0
    memo_issues: dict = field(default_factory=dict)          # {DBT anomali: n}
    bad_records: int = 0
    truncated_records: int = 0                            # kesik SUBBLK.DBF: header'a göre dosyada olmayan kayıt
    dbt_missing_in_package: bool = False                  # paket manifestinde listeli SUBBLK.DBT'nin içeriği pakette yok
    fb_no_interface: int = 0                              # plaintext interface kaydı (SUBBLKTYP 00004) olmayan FB sayısı: multi-instance çağrısı taranamaz
    sfb_instances: dict = field(default_factory=dict)     # {SFB no: instance DB sayısı}
    other_types: dict = field(default_factory=dict)       # {SUBBLKTYP kodu: kayıt sayısı} (bilinmeyen alt kayıt)
    standard_blocks: list = field(default_factory=list)  # header'sız, isimden Siemens standart block (ÇIKARIM)
    protected: list = field(default_factory=list)        # Siemens DIŞI know-how protected block'lar ["FB909", …] (ÇIKARIM)
    protected_siemens: int = 0                           # şifreli Siemens library block sayısı (normal, listelenmez)
    unknown_authors: list = field(default_factory=list)  # Siemens kalıbına uymayan, integratör olmayan author'lar
    local_data: dict = field(default_factory=dict)       # {"OB35": 2048, …} block'un kendi local data'sı (byte)
    code_len: dict = field(default_factory=dict)         # {"FC18": 51234, …} derlenmiş kod boyutu (MC5LEN, byte)
    memo_available: bool = False
    fb_numbers: list[int] = field(default_factory=list)
    block_keys: list = field(default_factory=list)          # [(tip, no)] tüm block'lar (symbol çapraz kontrolü)
    fb_instances: dict = field(default_factory=dict)       # {fb_nr: instance sayısı}
    fb_instances_eff: dict = field(default_factory=dict)   # {fb_nr: etkin instance} (instance DB + multi-instance kullanımı)
    multi_instances: dict = field(default_factory=dict)    # {"FB12": ["FB127", ...]} multi-instance olarak çağıran FB'ler
    code_bytes: int = 0                                    # program kod boyutu (MC5LEN toplamı, byte)
    data_bytes: int = 0                                    # program veri boyutu (byte)
    newest_block_ts: object = None                         # en yeni block zaman damgası (datetime)
    block_names: list[str] = field(default_factory=list)   # header'daki FB/FC isimleri
    fb_by_name: dict = field(default_factory=dict)          # {isim: FB no}
    fb_library: dict = field(default_factory=dict)          # {FB no: (isim, library, author)}
    f_blocks_from_symbols: list[str] = field(default_factory=list)
    symbol_source: str = ""
    symbol_only: list[str] = field(default_factory=list)   # symbol'de var, block klasöründe yok
    block_only: list[str] = field(default_factory=list)    # block'ta var, symbol'de yok
    # XUTILS çağrı ağacı (parsers.xutils; ÇIKARIM): {FB no: [(çağıran tip, no, CT kayıt sayısı)]}, FC için aynısı
    callers: dict = field(default_factory=dict)
    fc_callers: dict = field(default_factory=dict)
    callers_source: str = ""                                # XUTILS CT dosyası + eşleme yöntemi
    callers_confidence: str = ""                            # "low" (XUTILS varsa)
    callers_stale: bool = False                             # XUTILS çağıran bilgisi eski / düşük kapsamlı: bulgu gerekçesi yapılmaz
    callers_note: str = ""                                  # "çağıran bilgisi referans verisinden (tarih, kapsam %)" (XUTILS varsa)
    as_kind: str = "proses"                                 # 'proses' | 'haberleşme' | 'boş' (AS tablolarına yalnız 'proses')
    as_kind_reason: str = ""                                # sınıflandırma kanıtı (proses dışı ise dolu)
    error: str = ""


@dataclass
class OsProject:
    info: OsProjectInfo
    role: str
    in_es: bool
    pictures: Counter = field(default_factory=Counter)
    f_faceplates: list[str] = field(default_factory=list)
    scripts: list[str] = field(default_factory=list)
    opc: list[str] = field(default_factory=list)       # OPC KULLANIM kanıtı (OPC bağlantısı / kanal birimi); klasör varlığı değil
    opc_folder: list[str] = field(default_factory=list)  # varsayılan 'opc' klasörü (her WinCC projesinde var): kanıt DEĞİL, sadece bilgi
    cas_packages: list[str] = field(default_factory=list)
    role_note: str = ""
    role_evidence: str = ""                             # rol NetPro PC station kanıtıyla atandıysa not (readiness.apply_role_evidence)
    role_source: str = ""                               # rol dosyadan okunduysa kaynak (winccom/SETTINGS.OM), adıyla ise boş
    license_role: str = ""                              # lisans sayımı için rol: 'single' (SETTINGS.OM ProjectType=1) / '' = role ile aynı
    apc_typicals: bool = False                         # @PCS7TypicalsAPC.pdl (iç prosedürde silinir)
    sfc: dict = field(default_factory=dict)            # parsers.wincc.sfc_visualization
    archives: dict = field(default_factory=dict)       # parsers.wincc.archive_files
    script_info: object = None                         # parsers.wincc_scripts.ScriptInfo (script yoksa None)
    options: list = field(default_factory=list)        # parsers.wincc.OsOption (Web Navigator, DataMonitor, Reports …)


@dataclass
class OsDiff:
    a: str
    b: str
    a_label: str
    b_label: str
    only_a: list[str]
    only_b: list[str]
    newer_a: list[str]
    newer_b: list[str]
    n_size_diff: int
    kind: str = "copy"          # copy: ES projesi <-> OS PC kopyası | os_pair: iki ayrı OS projesi (ör. ENG <-> SRV1)

    def relevant(self, lst: list[str]) -> list[str]:
        return [r for r in lst if picture_kind(r) != "other"
                or r.lower().startswith(("scriptlib/", "scriptact/", "<pc>/pas/")) or "/pas/" in r.lower()]


@dataclass
class ClientGroup:
    members: list[str]
    n_files: int
    only_in_group: list[str] = field(default_factory=list)      # referansa göre
    missing_in_group: list[str] = field(default_factory=list)
    is_reference: bool = False
    size_diff: int = 0          # referansla aynı isimli ama boyutu farklı dosya sayısı


@dataclass
class WinccOs:
    """Bir OS projesinin Configuration Studio export özeti."""
    name: str
    files: list[str] = field(default_factory=list)
    dm_tag: int = 0
    dm_structtag: int = 0
    connections: list = field(default_factory=list)          # parsers.wincc_export.Connection
    alarms: int = 0
    alarm_classes: Counter = field(default_factory=Counter)
    alarm_areas: Counter = field(default_factory=Counter)
    sfc_struct_tags: int = 0
    lm_refs: int = 0

    @property
    def total_tags(self) -> int:
        return self.dm_tag + self.dm_structtag


@dataclass
class ManualInputs:
    """Backup'tan okunamayan, kullanıcının girdiği bilgiler (ek prompt bölüm 11). Boş = eksik."""
    as_rt_po: str = ""
    os_po: str = ""
    archive_tags: str = ""
    license_keys: str = ""
    pc_stations: list[str] = field(default_factory=list)
    notes: str = ""
    per_mp: dict = field(default_factory=dict)      # {MP: {"as_rt_po": .., "os_po": .., "archive_tags": ..}}
    existing_licenses: dict = field(default_factory=dict)   # mevcut lisanslar (licenses.parse_existing şeması)
    load_warnings: list[str] = field(default_factory=list)  # manuel JSON doğrulama uyarıları (analize eklenir)
    alm_existing: dict = field(default_factory=dict)        # ALM export'undan okunan lisanslar ({anahtar: ExistingLicense}); manuel öncelikli

    @classmethod
    def load(cls, path: Path | None) -> "ManualInputs":
        if not path:
            return cls()
        import json
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        st = d.get("pc_stations", [])
        if isinstance(st, str):
            st = [x.strip() for x in re.split(r"[,;\n]", st) if x.strip()]
        from .licenses import KNOWN_MANUAL_KEYS, parse_existing
        warns = [f"Manuel giriş: tanınmayan alan '{k}' yok sayıldı (geçerli: {', '.join(sorted(KNOWN_MANUAL_KEYS))})."
                 for k in d if not str(k).startswith("_") and k not in KNOWN_MANUAL_KEYS]
        _, w2 = parse_existing(d.get("existing_licenses"))
        return cls(str(d.get("as_rt_po", "")), str(d.get("os_po", "")), str(d.get("archive_tags", "")),
                   str(d.get("license_keys", "")), st, str(d.get("notes", "")),
                   {k: {kk: str(vv) for kk, vv in v.items()} for k, v in (d.get("per_mp") or {}).items()},
                   d.get("existing_licenses") or {}, warns + w2)


PROJECT_CLASS_CUSTOM_RATIO = 0.20      # custom FB / toplam FB: bunun üstü -> Standart dışı
PROJECT_CLASS_CUSTOM_COUNT = 25        # custom FB sayısı: bunun üstü -> Standart dışı
PROJECT_STANDARD, PROJECT_NONSTANDARD = "Standart", "Standart dışı"


@dataclass
class ProjectClass:
    label: str                                   # 'Standart' | 'Standart dışı'
    reasons: list = field(default_factory=list)  # list[str]: sayılabilir ölçütler
    metrics: dict = field(default_factory=dict)  # custom_fb, total_fb, ratio, ... ('confirmed': teyitli ölçüt var mı)


@dataclass
class RequiredSetup:
    name: str                       # ürün / library adı
    reason: str                     # hangi author / block / kaynak
    source: str                     # dosya yolu / kaynak
    installed: str                  # 'Evet (V10.0 SP1)' / 'Listede yok' / 'Installed Software verilmedi' / '-'
    confidence: str = Confidence.HIGH.value
    setup_id: str = ""


@dataclass
class BackupCopy:
    name: str
    paths: list[str]
    newest: list[str]
    newest_path: str


@dataclass
class Analysis:
    source: str
    target: str
    tool_version: str
    created: str
    discovery: DiscoveryResult
    versions: list[VersionInfo] = field(default_factory=list)
    pcs7_family: str | None = None
    pcs7_family_confidence: str = Confidence.LOW.value
    pcs7_family_source: str = ""                                   # 'library' / 'STEP 7' / 'WinCC' / 'Installed Software'
    stations: list[Station] = field(default_factory=list)
    hw_matches: list[HwMatch] = field(default_factory=list)
    released_list: str = ""
    block_folders: list[BlockFolderResult] = field(default_factory=list)
    os_projects: list[OsProject] = field(default_factory=list)
    os_diffs: list[OsDiff] = field(default_factory=list)
    client_groups: list[ClientGroup] = field(default_factory=list)
    backups: list[BackupCopy] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    not_checked: list[tuple[str, str]] = field(default_factory=list)
    open_items: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stale_dirs: list[str] = field(default_factory=list)   # analiz dışı bırakılan eski kopyalar
    wincc: dict = field(default_factory=dict)             # {OS adı: WinccOs}
    export_diffs: list = field(default_factory=list)      # parsers.wincc_export.ExportDiff
    lm_status: dict = field(default_factory=dict)         # {AS: {"blocks": n, "instances": n, "wincc": n, "status": str}}
    manual: ManualInputs = field(default_factory=ManualInputs)
    missing_os_projects: list[str] = field(default_factory=list)   # PC station'ı olup wincproj'u olmayan
    extra_os_projects: list[str] = field(default_factory=list)     # wincproj'u olup PC station listesinde olmayan
    unmatched_os_copies: list[str] = field(default_factory=list)   # OS PC kopyası (.s7p dışı), aynı adlı ES OS projesi yok
    unknown: UnknownRecorder = field(default_factory=UnknownRecorder)   # analiz edilemeyenler
    kb_refs: dict = field(default_factory=dict)                    # {check_id: [kb.KbRef]} (doküman KB varsa)
    blockmap: object = None                                          # blockmap.BlockMap (ID zinciri)
    diag: object = None                                              # parsers.diag.DiagResult (DIAGNOSTICS arşivi varsa)
    wincc_conn: list = field(default_factory=list)                   # parsers.wincc_conn.WinccConn (OS .mdf Tag Management)
    wincc_mdf: list = field(default_factory=list)                    # parsers.wincc_mdf.MdfCounts (OS .mdf tablo sayıları)
    wincc_alg: dict = field(default_factory=dict)                    # {os_proje: {languages, as_prefixes, archive_tags_table, source}} (<os>Alg.mdf / <os>Tlg.mdf)
    xutils: list = field(default_factory=list)                       # parsers.xutils.XutilsSet.summary() (çağrı ağacı setleri)
    installed_software: object = None                                # parsers.installed_sw.InstalledSoftware (export yoksa None)
    alm_licenses: object = None                                      # parsers.alm_keys.AlmKeys (list[LicenseKey]; export yoksa None)
    hw_tree: list = field(default_factory=list)                      # parsers.hwtree.HwNode (station'ın HW kaynağı olarak kabul edilenler)
    po: object = None                                                # parsers.po_count.PoEstimate (backup'tan PO; kesin değil)
    netpro: object = None                                            # parsers.netpro.NetPro (bağlantılar; okunamadıysa None)
    net_structure: object = None                                     # {proje: parsers.netze.NetStructure} (netpro_view)
    project_class: object = None                                     # ProjectClass (AS block klasörü yoksa None)
    required_setups: list = field(default_factory=list)              # list[RequiredSetup]
    opc_pc_stations: list = field(default_factory=list)              # NetPro'da OPC / OpenPCS 7 adlı PC station (OPC kullanım kanıtı)
    global_features: list = field(default_factory=list)              # proje geneli özellikler (ör. 'Safety Matrix': Installed Software'den)
    comm_instances: dict = field(default_factory=dict)               # {AS etiketi: [parsers.comm_params.CommInstance]} (ID / R_ID okunan haberleşme instance'ları)
    comm_matches: list = field(default_factory=list)                 # list[parsers.comm_params.CommMatch] (instance ID <-> NetPro bağlantısı)
    tcon_pars: dict = field(default_factory=dict)                    # {AS etiketi: [parsers.comm_params.TconPar]} (Modbus TCON_PAR IP / port)
    plant_hierarchies: dict = field(default_factory=dict)            # {proje adı: PlantHierarchy.summary() + root_names / source} (AMObjs/AMDBase.db)
    plant_hier_libraries: list = field(default_factory=list)         # AMDBase.db'si olan library (.s7l) proje adları (PH okunmadı, ayrı not)
    chart_counts: list = field(default_factory=list)                 # [dict(label, project_dir, scope, charts, sfc, system)] (`chart_count_rows`)
    loadprot: dict = field(default_factory=dict)                     # {AS etiketi: {first, last, errors, ...}} (ES_LOC/<n>/GEN/LOADPROT.LOG; bilgi, online karşılaştırma yok)

    @property
    def as_folders(self) -> list:
        """AS'e ait block klasörleri (library projeleri ve PC station'ın S7 programı hariç: PC station AS değildir)."""
        pcs = {(getattr(p, "project", None), (getattr(p, "name", "") or "").casefold())
               for p in (getattr(self.netpro, "pc_stations", None) or [])}
        return [b for b in self.block_folders if not b.info.is_library
                and (getattr(b.info, "project", None), (b.as_label or "").casefold()) not in pcs]

    def mp_of(self, rel_dir: str) -> str:
        """Bir proje klasörünün multiproject adı (s7f klasörü ata ise; tek MP varsa o)."""
        best = None
        for m in self.discovery.multiprojects:
            d = m.rsplit("/", 1)[0] if "/" in m else ""
            if (d == "" or rel_dir == d or rel_dir.startswith(d + "/")) and (best is None or len(d) > len(best[0])):
                best = (d, m)
        if best:
            return Path(best[1]).stem
        mps = [m for m in self.discovery.multiprojects]
        return Path(mps[0]).stem if len(mps) == 1 else "-"

    @property
    def project_name(self) -> str:
        mps = self.discovery.multiprojects
        if mps:
            return ", ".join(Path(m).stem for m in mps)
        if self.discovery.projects:
            return Path(self.discovery.projects[0]).stem
        return Path(self.source).stem


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------

_CP_S7 = re.compile(r"^6ES7 ?34[01]-")          # S7-300 CP 340 / 341 (hw_view.kind_of ile aynı)
from .hw_view import _CPU  # noqa: E402  tek tanım (S7-400 / S7-300 / ET 200S-pro CPU)
_HSYNC = re.compile(r"^6ES7 ?960-1AA")
_F_ORDER = re.compile(r"^6ES7 ?(13[68]-|326-|336-)")   # F-DI/F-DO/F-AI (ET 200S/iSP F, SM326/336)


def _unk(an: "Analysis", module: str, path: str, reason: str, **kw) -> None:
    """Analiz edilemeyen öğe: hem uyarı listesine hem UnknownRecorder'a."""
    an.unknown.add(module, path, reason, **kw)
    an.warnings.append(f"{path}: {reason}")


# Failsafe sanılmaması gereken "F_" ile başlayan standart block'lar (IEC edge trigger vb.)
NOT_F_BLOCKS = {"F_TRIG"}


def is_f_block_name(name: str) -> bool:
    """F-System block adı mı? (F_CH_DI, F_PLK … evet; F_TRIG = IEC falling edge, hayır)."""
    n = (name or "").strip().upper()
    return n.startswith("F_") and n not in NOT_F_BLOCKS


def _norm(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def _name_match(a: str, b: str) -> bool:
    na, nb = _norm(a), _norm(b)
    return bool(na and nb) and (na == nb or re.fullmatch(rf"(.*\D)?{re.escape(na)}(\D.*)?", nb) is not None
                                or re.fullmatch(rf"(.*\D)?{re.escape(nb)}(\D.*)?", na) is not None)


def os_role(name: str) -> str:
    """Rol isimden: *_StBy standby, SRV/SERVER server, *_Ref* referans (client sayılmaz), ENG/ES engineering OS,
    OSC/CLIENT/OS(n) client; tanınmayan -> '?' (raporda 'client, teyit')."""
    n = name.upper()
    if re.search(r"STBY|STANDBY", n):
        return "standby"
    if re.search(r"_REF|REF\(|\bREF\b|^REF", n):
        return "reference"
    if re.search(r"SRV|SERVER", n):
        return "server"
    if re.search(r"^ENG|\bENG\b|\bES\b|ENGINEERING", n):
        return "es"
    if re.search(r"OSC|CLIENT|CLT|^OS\s*\(?\d|^OS\d", n):
        return "client"
    return "?"


# ---------------------------------------------------------------------------
# Bölümler
# ---------------------------------------------------------------------------

def _analyze_stations(src: Source, d: DiscoveryResult, an: Analysis, log) -> None:
    project_dirs = [p.rsplit("/", 1)[0] if "/" in p else "" for p in d.projects]
    projects_with_cfg = set()
    for rel in d.cfg_exports:
        try:
            cfg = parse_cfg(src.materialize(rel))
        except Exception as e:  # noqa: BLE001
            _unk(an, "hwconfig", rel, f"okunamadı ({type(e).__name__}: {e})")
            continue
        m = re.match(r'STATION\s+\S+\s*,\s*"([^"]*)"', cfg["station"])
        st = Station(name=m.group(1) if m else Path(rel).stem, source=rel, kind="cfg",
                     f_capable=cfg["f_capable"], pdm_used=cfg["pdm_used"],
                     used_s7_versions=cfg["used_s7_versions"])
        for pd in project_dirs:
            pname = pd.rsplit("/", 1)[-1]
            if _name_match(pname, st.name) or _name_match(pname, Path(rel).stem):
                st.project = pd
                projects_with_cfg.add(pd)
                break
        if st.project in ("", "-") and an.blockmap is not None:
            # proje adı station adına uymuyor (bir projede birden çok station): HOBJECT1 station listesinde aynı adlı
            # station TEK projedeyse o proje (birden çok projede aynı ad varsa atanmaz)
            hits = {p for (p, _sid), (nm, _t) in (an.blockmap.stations or {}).items()
                    if nm and nm.casefold() == st.name.casefold()}
            if len(hits) == 1:
                st.project = next(iter(hits))
                projects_with_cfg.add(st.project)
        st.station_text = cfg["station"] + " " + " ".join(m.name for m in cfg["modules"])
        for mod in cfg["modules"]:
            if mod.is_internal:
                continue
            if _CPU.match(mod.order_no):
                st.cpus.append((mod.order_no, mod.firmware, mod.name))
            elif mod.order_no.startswith("6GK7") or _CP_S7.match(mod.order_no):
                st.cps.append((mod.order_no, mod.firmware, mod.name))
            elif _HSYNC.match(mod.order_no):
                st.h_sync += 1
            if mod.is_station_header:
                (st.gsd if mod.is_gsd else st.slaves)[f"{mod.name} ({mod.order_no})"] += 1
            if _F_ORDER.match(mod.order_no):
                st.f_modules += 1
        for (order, fw, _), n in hw_inventory(cfg).items():
            if not (order.upper().endswith((".GSD", ".GSE", ".GSG")) or ":" in order):
                st.inventory[(order, fw)] += n
        for mod in cfg["modules"]:
            if not mod.is_internal and mod.name and mod.order_no:
                st.names.setdefault(mod.order_no, mod.name)
        an.stations.append(st)
        log(f"HW: {st.name} ({rel})")

    # .cfg yoksa: hOmSave7 donanım ağacı (hwtree) -> yetersizse .s7h ham tarama (proje bazında)
    tree_stations: set[tuple[str, str]] = set()               # (proje, station adı): ağaçtan alındı, .s7h'ye bakılmaz
    tree_projects: set[str] = set()
    rest_dirs = sorted({pd for pd in project_dirs if pd not in projects_with_cfg})
    if rest_dirs:
        _stations_from_tree(src, an, rest_dirs, tree_stations, tree_projects, log)

    by_project: dict[str, list[str]] = defaultdict(list)
    for rel in d.s7h_files:
        by_project[owner_project(rel.rsplit("/", 1)[0], project_dirs)].append(rel)
    groups: dict[tuple, list[str]] = defaultdict(list)      # (proje, station adı, tip) -> s7h dosyaları
    for pd, rels in sorted(by_project.items()):
        if pd in projects_with_cfg:
            continue
        for rel in rels:
            hit = an.blockmap.station_for_s7h(pd, rel) if an.blockmap is not None else None
            if (pd, hit[0] if hit else "") in tree_stations or (not hit and pd in tree_projects):
                continue       # ağaçtaki station'ın .s7h'si (veya eşlenemeyen kopyası): aynı modüller ikinci kez sayılmaz
            if not hit and an.blockmap is not None and an.blockmap.is_orphan_s7h(pd, rel):
                _unk(an, "hwconfig", rel, "station listesinde karşılığı olmayan .s7h (silinmiş station kaydı): sayılmadı")
                continue
            groups[(pd, hit[0] if hit else "", hit[1] if hit else "")].append(rel)
    built: list[Station] = []
    for (pd, sname, stype), rels in sorted(groups.items()):
        pname = pd.rsplit("/", 1)[-1] or "-"
        st = Station(name=sname or pname, source=", ".join(rels), project=pd, kind="s7h",
                     station_text=stype)
        seen_content: list[Counter] = []
        for rel in rels:
            try:
                one = scan_s7h(src.materialize(rel))
            except Exception as e:  # noqa: BLE001
                _unk(an, "hwconfig", rel, f".s7h okunamadı ({type(e).__name__}: {e})")
                continue
            if any(one == c for c in seen_content):
                _unk(an, "hwconfig", rel, "aynı station'ın özdeş .s7h kaydı: modüller bir kez sayıldı")
                continue
            seen_content.append(one)
            for (order, fw), n in one.items():
                st.inventory[(order, fw)] += n
        if not st.inventory:
            continue
        built.append(st)
    # Eşlenemeyen (proje bazlı) grup, aynı projedeki bir station grubunun alt kümesiyse onun kopyasıdır: ayrı AS sayılmaz
    for st in list(built):
        if sname_empty(st, groups):
            twins = [o for o in built if o is not st and o.project == st.project
                     and all(o.inventory.get(k, 0) >= n for k, n in st.inventory.items())]
            if twins:
                _unk(an, "hwconfig", st.source.split(", ")[0],
                     f"{twins[0].name} station'ının .s7h kaydının kopyası: ayrı station sayılmadı")
                built.remove(st)
    for st in built:
        fw_n = Counter()
        for (order, fw), n in st.inventory.items():
            if fw:
                fw_n[order] += n
        for key in [k for k, n in st.inventory.items() if not k[1] and n and fw_n.get(k[0]) == n]:
            del st.inventory[key]    # aynı cihazın FW'siz + FW'li kaydı (aynı adet): FW'li tek kayıt (hw_view ile aynı kural)
        for (order, fw), n in st.inventory.items():
            if _CPU.match(order):
                st.cpus += [(order, fw, "")] * n
            elif order.startswith("6GK7") or _CP_S7.match(order):
                st.cps += [(order, fw, "")] * n
            elif _HSYNC.match(order):
                st.h_sync += n
            if _F_ORDER.match(order):
                st.f_modules += n
        an.stations.append(st)
        log(f"HW (.s7h fallback): {st.name}" + (f" ({st.station_text}, ID zinciri)" if st.station_text else " (proje bazında)"))
    _add_unread_stations(d, an, log)


def _add_unread_stations(d: DiscoveryResult, an: Analysis, log) -> None:
    """Station varlığı HOBJECT1'den (OBJLEVEL 5 / STATION_TYPES) ve S7 program zincirinden bilinir; HW verisi (.s7h / export)
    okunamasa da AS sayılır: kind='hobject', cpus / inventory boş. Mevcut station'larla (ad + proje) çift sayılmaz."""
    if an.blockmap is None:
        return
    from .blockmap import mapped_stations
    lib_dirs = {p.rsplit("/", 1)[0] if "/" in p else "" for p in d.libraries}
    cands = mapped_stations(an.blockmap, lib_dirs)
    by_proj: dict[str, int] = Counter(c[0] for c in cands)
    have: dict[str, int] = Counter(s.project for s in an.stations)
    for pd, sid, name, stype in cands:
        if have.get(pd, 0) >= by_proj[pd]:
            continue                       # projedeki tüm station'lar zaten okunmuş (ad farkı çift sayıma yol açmasın)
        if any(s.project in (pd, "-") and (_norm(s.name) == _norm(name) or _name_match(name, s.name))
               for s in an.stations):
            continue
        base = f"{pd}/" if pd else ""
        st = Station(name=name, source=f"{base}hOmSave7/s7hstatx/HOBJECT1.DBF", project=pd or "-", kind="hobject",
                     station_text=stype)
        an.stations.append(st)
        have[pd] += 1
        an.unknown.add("hwconfig", st.source, f"station {name}: HW verisi (.s7h / export) backup'ta okunamadı; "
                       "yalnız station varlığı HOBJECT1'den alındı")
        log(f"Station (HW okunamadı): {name}")


def sname_empty(st: Station, groups: dict) -> bool:
    """Station adı blockmap'ten gelmediyse (proje adı kullanıldı) True."""
    return not any(k[1] and k[0] == st.project and k[1] == st.name for k in groups)


def _stations_from_tree(src: Source, an: Analysis, project_dirs: list[str], tree_stations: set, tree_projects: set, log) -> None:
    """hOmSave7 ağacından station'lar (HW export yokken); yeterince doğrulanmayan / .s7h ile çelişen station .s7h'ye düşer."""
    from . import hw_view
    from .parsers.hwtree import build_hw_tree
    try:
        nodes = build_hw_tree(src, an.unknown, project_dirs)
    except Exception as e:  # noqa: BLE001 - ağaç hatası .s7h fallback'ini durdurmaz
        _unk(an, "hwtree", "-", f"donanım ağacı kurulamadı ({type(e).__name__}: {e})")
        return
    used: list = []
    stations = hw_view.tree_stations(nodes)
    rejected: set[str] = set()
    for ts in stations:
        if not hw_view.accepted(ts):
            an.unknown.add("hwtree", ts.project or "-", "donanım ağacı yetersiz doğrulandı: .s7h taramasına düşüldü",
                           "confidence", f"{ts.ratio:.2f}")
            rejected.add(ts.project)
            continue
        base = f"{ts.project}/" if ts.project else ""
        st = Station(name=ts.name, source=f"{base}hOmSave7/s7hstatx/HOBJECT1.DBF", project=ts.project, kind="hwtree",
                     station_text=ts.station_type + " " + " ".join(n.family for n in ts.nodes if n.family),
                     cpus=list(ts.cpus), cps=list(ts.cps), h_sync=ts.h_sync, f_modules=ts.f_modules,
                     inventory=Counter(ts.inventory), tree_sure=ts.sure, field_io=ts.distributed_text,
                     low_nodes=ts.low_nodes)
        for n in ts.nodes:
            if n.role == "head" and n.subsys == "DP":
                if n.gsd:
                    fam = n.family or n.gsd
                    st.gsd[fam if fam == n.gsd else f"{fam} ({n.gsd})"] += 1      # ad = dosya adı ise tek yazılır
                elif n.mlfb:
                    st.slaves[f"{n.family or n.mlfb} ({n.mlfb})"] += 1
        an.stations.append(st)
        used += ts.nodes
        tree_stations.add((ts.project, ts.name))
        tree_projects.add(ts.project)
        log(f"HW (hOmSave7 ağacı): {st.name}")
    an.hw_tree += used
    # Reddedilen station'ı olan projede eşlenemeyen .s7h atlanmaz (o station'ın tek kaynağı olabilir)
    tree_projects -= rejected
    lines = hw_view.confirm_lines([t for t in stations if hw_view.accepted(t)])
    an.open_items += lines


def _analyze_released(an: Analysis, released_csv: Path | None) -> None:
    csv_path = released_csv
    if csv_path is None:
        cands = [p for d in data_dirs() if d.is_dir() for p in sorted(d.glob(f"released_modules_{an.target}*.csv"))]
        csv_path = cands[0] if cands else None
    from .hw_view import is_network_component
    agg: dict[tuple[str, str], list] = {}
    for st in an.stations:
        for (order, fw), n in st.inventory.items():
            if is_network_component(order):
                continue                     # SCALANCE / SFP: upgrade kapsamı dışı
            a = agg.setdefault((order, fw), [0, set()])
            a[0] += n
            a[1].add(st.name)
    if csv_path is None or not Path(csv_path).exists():
        an.released_list = ""
        for (order, fw), (n, sts) in sorted(agg.items()):
            an.hw_matches.append(HwMatch(order, fw, n, sorted(sts), "kontrol edilmedi (liste yok)"))
        return
    an.released_list = str(csv_path)
    rm = ReleasedModules.load(Path(csv_path))
    for (order, fw), (n, sts) in sorted(agg.items()):
        r = rm.match(order, fw)
        note = r.note or "; ".join(sorted({e.note.split(" | ")[0] for e in r.entries if e.note}))
        listed = sorted({e.fw for e in r.entries if e.fw})
        if not r.entries:
            fws = "listede yok"
        elif r.status is MatchStatus.LISTED_FW_UNKNOWN:
            fws = "FW okunamadı"
        elif not listed:
            fws = "listede FW belirtilmemiş"
        elif any(fw_matches(fw, x) for x in listed):
            fws = "uyumlu"
        else:
            fws = "uyumsuz"
        disc = sorted({e.status.replace("discontinued ", "") for e in r.entries if e.status.startswith("discontinued")})
        an.hw_matches.append(HwMatch(order, fw, n, sorted(sts), r.status.value, note, ", ".join(listed), fws,
                                     ", ".join(disc)))
    # GSD / 3rd party cihazlar: Released Modules kapsamı dışında
    gsd: dict[str, list] = {}
    for st in an.stations:
        for k, cnt in st.gsd.items():
            a = gsd.setdefault(k, [0, set()])
            a[0] += cnt
            a[1].add(st.name)
    for k, (cnt, sts) in sorted(gsd.items()):
        an.hw_matches.append(HwMatch(k, "", cnt, sorted(sts), "GSD / 3rd party (liste kapsamı dışı)",
                                     "GSD dosyası V10 ES'e yeniden yüklenmeli", "", "-", "", kind="GSD / 3rd party"))


def _symbol_tables(src: Source, d: DiscoveryResult, an: Analysis) -> list[tuple[str, dict]]:
    out = []
    for rel in d.symbol_tables + d.symbol_exports:
        try:
            p = src.materialize(rel)
            rows = parse_symlist_dbf(p) if rel.lower().endswith(".dbf") else parse_symbol_asc(p)
        except Exception as e:  # noqa: BLE001
            _unk(an, "symbols", rel, f"symbol table okunamadı ({type(e).__name__}: {e})")
            continue
        syms = {(t, n): name for t, n, name, _ in rows if t in ("FB", "FC", "SFB", "SFC", "DB")}
        if syms:
            out.append((rel, syms))
    return out


def _not_in_package(e: BaseException) -> bool:
    """`source.PackageSource`: dosya manifest'te listeli ama içeriği pakette yok (FileNotFoundError 'pakette içerik yok')."""
    return isinstance(e, FileNotFoundError) and "pakette içerik yok" in str(e)


def fb_without_interface(bf) -> int:
    """Plaintext interface kaydı olmayan, Siemens DIŞI author'lu FB sayısı (multi-instance çağrısı taranamayan olası çağıranlar).
    Siemens library FB'si (APL / Basis / V7.1 …) müşteri block'unu multi-instance çağırmaz: sayılmaz."""
    return len({b.number for b in bf.blocks if b.kind == "FB" and b.number not in bf.interface_fbs
                and block_category(b, (b.kind, b.number) in bf.protected) in CUSTOM_LIKE})


def _analyze_block_folder(src: Source, info: BlockFolderInfo, log) -> BlockFolderResult:
    res = BlockFolderResult(info=info, as_label=info.label, mapping="-", mapping_confidence=Confidence.LOW.value)
    if info.is_empty:
        res.as_kind, res.as_kind_reason = "boş", "SUBBLK.DBF 0 kayıt (kullanılmayan S7 program)"
        return res
    if info.dbt:
        try:
            src.materialize(info.dbt)
        except OSError as e:          # DBT okunamazsa block sayımı yine yapılır, sadece instance eşlemesi olmaz
            res.error = f"DBT okunamadı ({e}) -> instance eşlemesi yok"
            res.dbt_missing_in_package = _not_in_package(e)

    def prog(n, total):
        log(f"  {info.path}: {n}/{total} kayıt")

    bf = parse_subblk(src.materialize(info.dbf), progress=prog)
    res.counts = bf.counts
    res.fb_numbers = sorted(b.number for b in bf.blocks if b.kind == "FB")
    res.block_keys = sorted({(b.kind, b.number) for b in bf.blocks})
    res.block_names = sorted({b.name for b in bf.blocks if b.name})
    res.fb_by_name = {b.name: b.number for b in bf.blocks if b.kind == "FB" and b.name}
    res.fb_library = {b.number: (b.name, b.library, b.author) for b in bf.blocks if b.kind == "FB"}
    res.memo_available = bf.memo_available
    res.unresolved_instances = bf.unresolved_instances
    res.unresolved_reasons = dict(bf.unresolved_reasons)
    res.unresolved_examples = list(bf.unresolved_examples)
    res.memo_format, res.memo_block_size = bf.memo_format, bf.memo_block_size
    res.memo_issues = dict(bf.memo_issues)
    res.bad_records = bf.bad_records
    res.truncated_records = getattr(bf, "truncated_records", 0)
    res.other_types = dict(bf.other_types)
    # Know-how protected: Siemens library block'ı şifreli olması normal (listelenmez, sadece sayılır); asıl risk
    # Siemens dışı şifreli block (integratör / tanınmayan author / header'sız; F-System ve standart hariç)
    hdr = {(b.kind, b.number): b for b in bf.blocks}
    for k, n in sorted(bf.protected):
        h = hdr.get((k, n))
        if h is None:
            continue                       # header yok (OB/DB/SFC): Siemens mi değil mi belirlenemez
        cat = block_category(h, True)
        if cat in CUSTOM_LIKE:
            res.protected.append(f"{k}{n}")
        elif is_siemens_author(h.author):
            res.protected_siemens += 1
    res.local_data = {f"{k}{n}": v for (k, n), v in sorted(bf.local_data.items())}
    res.code_len = {f"{k}{n}": v for (k, n), v in sorted(bf.code_len.items())}
    summary = library_summary(bf)
    res.unknown_authors = unknown_authors(bf)
    res.libraries = {lib: dict(c) for lib, c in sorted(summary.items())}
    for lib, c in summary.items():
        if lib in ("custom", "custom/unknown", "CFC generated"):
            continue
        versions = sorted({author_version(a) for a in c if author_version(a)},
                          key=lambda v: [int(x) for x in re.findall(r"\d+", v)])   # sadece gerçek sürümler
        if len(versions) > 1:                                                     # (ELEMENTA / ELEM_400 sürüm değil)
            res.mixed_versions[lib] = [f"{v} ({sum(n for a, n in c.items() if author_version(a) == v)})"
                                       for v in versions]
    inst = Counter(bf.instances_per_fb)
    res.fb_instances = {nr: n for (kind, nr), n in inst.items() if kind == "FB"}
    sfb_keys = {k for k in set(inst) | set(bf.multi_instances) if k[0] == "SFB"}
    res.sfb_instances = {k[1]: effective_instances(bf, k) for k in sorted(sfb_keys)}      # DB instance + multi-instance
    res.sfb_instances = {nr: n for nr, n in res.sfb_instances.items() if n}
    res.fb_instances_eff = {b.number: effective_instances(bf, ("FB", b.number)) for b in bf.blocks if b.kind == "FB"}
    res.fb_instances_eff = {nr: n for nr, n in res.fb_instances_eff.items() if n}
    res.fb_no_interface = fb_without_interface(bf)
    res.multi_instances = {f"{k}{n}": sorted({f"{ck}{cn}" for ck, cn in cs})
                           for (k, n), cs in sorted(bf.multi_instances.items())}
    res.code_bytes = int(getattr(bf, "code_bytes", 0) or 0)
    res.data_bytes = int(getattr(bf, "data_bytes", 0) or 0)
    res.newest_block_ts = getattr(bf, "newest_block_ts", None)
    fb_names = {b.number: b for b in bf.blocks if b.kind == "FB"}
    for b in bf.blocks:
        if b.kind != "FB":
            continue
        n = effective_instances(bf, ("FB", b.number))
        if b.library == STANDARD_LIBRARY:
            res.standard_blocks.append(f"FB{b.number} {b.name}")
        if b.library in ("custom", "custom/unknown"):
            res.custom_blocks.append(CustomBlock(b.kind, b.number, b.name, b.family, b.author, b.lang,
                                                 b.version, n, headerless=not b.author and not b.name,
                                                 category=block_category(b, (b.kind, b.number) in bf.protected) or ""))
        elif n == 0 and b.library not in ("SFC system", "SIMATIC system / Standard Library", STANDARD_LIBRARY):
            res.unused_library_fbs.append(f"FB{b.number} {b.name} ({b.author})")
        if b.name.upper().startswith("F_CH_") or b.library == "S7 F Systems Failsafe Blocks":
            res.f_driver_instances += n
    res.top_instances = [
        (f"{kind}{nr} {fb_names[nr].name if kind == 'FB' and nr in fb_names else ''}".strip(), n)
        for (kind, nr), n in inst.most_common(12)
    ]
    libs = set(summary)
    feat = []
    for lib, tag in [("APL", "APL"), ("Basis Library", "Basis"), ("Logic Matrix", "Logic Matrix"),
                     ("SFC system", "SFC"), ("PCS 7 Library V7.1", "PCS 7 Lib V7.1"),
                     ("S7 F Systems Failsafe Blocks", "F-System"), ("CFC ELEMENTA", "ELEMENTA")]:
        if lib in libs:
            feat.append(tag)
    names_up = {b.name.upper() for b in bf.blocks}
    if names_up & {"MB_CPCLI", "MB_REDCL", "MB_CPSRV", "MB_RED_CLNT", "MB_RED_SRV"} or \
            any(a.startswith("SIEMENS") for c in summary.values() for a in c):
        feat.append("Modbus TCP / Siemens add-on")
    if any(is_f_block_name(n) for n in names_up) and "F-System" not in feat:
        feat.append("F-System")
    res.features = feat
    res.as_kind, res.as_kind_reason = _block_folder_kind(res, bf, info)
    return res


# Proses (CFC / uygulama) block'u sayılan library'ler; bunların dışında kalanlar (Siemens standart / sistem, Modbus / haberleşme
# add-on) tek başına proses AS kanıtı değildir.
_PROCESS_LIBS = ("APL", "Basis Library", "CFC ELEMENTA", "CFC generated", "Logic Matrix", "SFC system",
                 "S7 F Systems Failsafe Blocks", "PCS 7 Industry Library", "custom", "custom/unknown",
                 "PCS 7 Library V7.1", "PCS 7 Library V6.x", "Redundant IO library", "Drive ES PCS 7 library")
EMPTY_MAX_RECORDS = 10        # bu kadar (veya daha az) kayıt ve hiç FB / FC yok -> 'boş' S7 program


def _block_folder_kind(res: BlockFolderResult, bf, info: BlockFolderInfo) -> tuple[str, str]:
    """Block klasörü sınıfı: 'boş' (<= EMPTY_MAX_RECORDS kayıt ve FB / FC yok) | 'haberleşme' (CFC / library / custom block yok:
    yalnız sistem / standart haberleşme block'ları) | 'proses' (CFC'nin ürettiği FC / DB (ES_MAP), APL / Basis / ELEMENTA / custom
    ... block'u var). Emin olunamayan (kayıt sayısı okunamadı) 'proses' kalır. -> (sınıf, kanıt)"""
    n_rec = info.n_records if info.n_records is not None else len(getattr(bf, "blocks", ()) or ())
    fbfc = (res.counts.get("FB", 0) or 0) + (res.counts.get("FC", 0) or 0)
    if n_rec <= EMPTY_MAX_RECORDS and fbfc == 0:
        return "boş", f"SUBBLK.DBF {n_rec} kayıt, FB / FC yok (S7 program boş / yalnız alt kayıt)"
    libs = {b.library for b in bf.blocks}
    hit = sorted(libs & set(_PROCESS_LIBS))
    if hit:
        return "proses", ""
    return "haberleşme", (f"SUBBLK.DBF {n_rec} kayıt; CFC (ES_MAP) / APL / Basis / custom block yok, yalnız sistem / standart block'lar"
                          " (ÇIKARIM: haberleşme için konmuş AS)")


def _dedupe_as_labels(an: Analysis) -> None:
    """Aynı AS etiketi birden çok dolu block klasöründe (ör. iki projede varsayılan 'SIMATIC H-Station' veya aynı H station'da
    iki S7 program) tablolarda yinelenen satır yaratır: etikete proje adı, o da aynıysa klasör no eklenir."""
    groups: dict[str, list] = defaultdict(list)
    for b in an.block_folders:
        if b.counts:
            groups[b.as_label.strip().lower()].append(b)
    for lst in groups.values():
        if len(lst) < 2:
            continue
        empty = [b for b in lst if getattr(b, "as_kind", "proses") == "boş"]
        if empty and len(empty) < len(lst):     # H station'ın yedek CPU programı (yalnız OB1): asıl AS etiketi sade kalır
            for b in empty:
                b.as_label = f"{b.as_label} (boş S7 program)"
            lst = [b for b in lst if b not in empty]
            if len(lst) < 2:
                continue
        projects = {b.info.project for b in lst}
        for b in lst:
            pname = (b.info.project or "-").rsplit("/", 1)[-1] or "-"
            tag = pname if len(projects) == len(lst) else f"{pname} · {b.info.path.rsplit('/', 1)[-1]}"
            b.as_label = f"{b.as_label} ({tag})"


def _project_dir(info: BlockFolderInfo) -> str:
    """Block klasörünün proje klasörü (rel): .s7p'nin klasörü (discovery `owner_project`: BlockFolderInfo.project zaten proje
    KLASÖRÜdür; eski kod bir üst klasörü, multiproject'i döndürüyordu); .s7p yoksa ombstx'in üstü."""
    if info.project and info.project != "-":
        return info.project[:-4].rsplit("/", 1)[0] if info.project.lower().endswith((".s7p", ".s7l")) else info.project
    low = info.path.lower().split("/")
    i = next((k for k, x in enumerate(low) if x == "ombstx"), None)
    return "/".join(info.path.split("/")[:i]) if i else ""


def _classify_as_kind(src: Source, an: Analysis) -> None:
    """AS sınıflandırması (kullanıcı geri bildirimi: haberleşme için konmuş AS'ler 'proses AS' sayılmasın).
    Block klasörü: `_block_folder_kind` ('proses' / 'haberleşme' / 'boş'); projede s7cfc içeriği (CFC chart) varsa ve projenin tek S7
    programı 'haberleşme' görünüyorsa 'proses' (chart var). Station: eşlenen block klasörü(leri)nden (proses > haberleşme); eşlenen
    klasör yoksa YALNIZ projedeki tüm block klasörleri başka station'lara eşlenmişse (zincir çözülmüş) 'haberleşme'; aksi halde
    belirsiz -> 'proses' (sayı düşürülmez). Kanıt `as_kind_reason` ve unknown.log / Analiz_Edilemeyenler."""
    s7cfc_files: Counter = Counter()
    for e in src.entries:
        low = e.rel.lower()
        i = low.find("/s7cfc/")
        if i >= 0:
            s7cfc_files[e.rel[:i]] += 1
    for b in an.as_folders:
        if b.as_kind == "haberleşme" and b.info.n_programs == 1 and s7cfc_files.get(_project_dir(b.info)):
            b.as_kind, b.as_kind_reason = "proses", ""
        if b.as_kind != "proses":
            an.unknown.add("as_kind", b.info.path, f"AS sınıfı '{b.as_kind}': {b.as_kind_reason}", where="SUBBLK.DBF")
    bm = an.blockmap
    # station anahtarı (proje klasörü, ad) -> eşlenen block klasörleri
    mapped: dict[tuple[str, str], list[BlockFolderResult]] = defaultdict(list)
    proj_folders: dict[str, list[BlockFolderResult]] = defaultdict(list)
    for b in an.as_folders:
        pd = _project_dir(b.info)
        proj_folders[pd].append(b)
        link = bm.for_folder(b.info.path) if bm else None
        names = set()
        if link and link.station_name:
            names.add(link.station_name.casefold())
        base = re.sub(r"\s*\([^)]*\)\s*$", "", b.as_label).strip().casefold()
        if base and not (link and link.station_name):
            names.add(base)
        for n in names:
            mapped[(pd.lower(), n)].append(b)
    all_mapped_names = {pd: {n for (p, n) in mapped if p == pd} for pd in {p for p, _ in mapped}}
    for st in an.stations:
        pd = (st.project or "-")
        key = ((pd if pd != "-" else "").lower(), (st.name or "").strip().casefold())
        folders = mapped.get(key)
        if folders is None and pd == "-":       # proje çözülemedi: ada göre (tüm projelerde)
            folders = [b for (p, n), bs in mapped.items() if n == key[1] for b in bs] or None
        if folders:
            if any(b.as_kind == "proses" for b in folders):
                st.as_kind, st.as_kind_reason = "proses", ""
            else:
                st.as_kind = "haberleşme"
                st.as_kind_reason = "; ".join(dict.fromkeys(b.as_kind_reason for b in folders if b.as_kind_reason)) \
                    or "block klasörü boş / yalnız sistem block'ları"
            continue
        # eşlenen klasör yok
        if pd == "-":
            continue
        pf = proj_folders.get(pd, [])
        chain_complete = bool(pf) and all(
            any(b in bs for bs in mapped.values()) for b in pf)          # projedeki her klasör bir station'a eşlendi
        others = all_mapped_names.get(pd.lower(), set())
        if chain_complete and others and key[1] not in others:
            st.as_kind = "haberleşme"
            st.as_kind_reason = ("projedeki tüm block klasörleri başka station'lara eşlendi; bu station'a bağlı S7 program / "
                                 "block klasörü yok")
    seen = set()
    for st in an.stations:
        if st.as_kind != "proses" and (st.project, st.name) not in seen:
            seen.add((st.project, st.name))
            an.unknown.add("as_kind", st.source or st.name, f"AS sınıfı 'haberleşme' ({st.name}): {st.as_kind_reason}")


def proses_stations(an: Analysis, stations: list | None = None) -> list:
    """Proses AS station'ları (haberleşme için konmuş olanlar hariç). `stations` verilmezse an.stations."""
    return [s for s in (an.stations if stations is None else stations) if getattr(s, "as_kind", "proses") == "proses"]


def comm_stations(an: Analysis, stations: list | None = None) -> list:
    return [s for s in (an.stations if stations is None else stations) if getattr(s, "as_kind", "proses") == "haberleşme"]


def _map_block_folders(an: Analysis, symtabs: list[tuple[str, dict]]) -> None:
    # 0) ID zinciri (blockmap): S7 program -> block klasörü -> CPU -> station; symbol table doğrudan
    # 1) yoksa symbol table <-> block klasörü: FB seti benzerliği (Jaccard, heuristic)
    used = set()
    bm = an.blockmap
    st_names = {s.name for s in an.stations if s.kind == "cfg"}
    for bfr in an.block_folders:
        if not bfr.counts:
            continue
        fbs = set(bfr.fb_numbers)
        link = bm.for_folder(bfr.info.path) if bm else None
        best, score, direct = None, 0.0, False
        check_note = ""
        folder_keys = set(getattr(bfr, "block_keys", ()) or ()) or {("FB", n) for n in fbs}
        if link and link.symbol_table:
            hit = next(((rel, syms) for rel, syms in symtabs if rel == link.symbol_table), None)
            if hit:
                best, direct = hit, True
                from .blockmap import symbol_cross_check
                sc, check_note = symbol_cross_check(link, folder_keys, set(hit[1]), st_names)
                score = sc if sc is not None else 0.0
        if not direct:
            for rel, syms in symtabs:
                sfb = {n for (t, n) in syms if t == "FB"}
                if not sfb or not fbs:
                    continue
                j = len(fbs & sfb) / len(fbs | sfb)
                if j > score:
                    best, score = (rel, syms), j
        if link and link.station_id is not None:
            if not direct:
                from .blockmap import cross_check
                cross_check(type(bm)(links=[link]), st_names, None)
            bfr.as_label = link.label
            bfr.mapping = (f"ID zinciri: S7 program '{link.program_name}' → CPU '{link.cpu_name}' → station "
                           f"'{link.station_name}'")
            bfr.mapping_confidence = Confidence.HIGH.value if link.confidence == "KANIT" else Confidence.LOW.value
        if best and (direct or score >= 0.5):
            rel, syms = best
            used.add(rel)
            bfr.symbol_source = (f"{rel} (ID zinciri YLNKLIST; {check_note})" if direct
                                 else f"{rel} (FB seti uyumu {score:.0%})")
            sfb = {n: nm for (t, n), nm in syms.items() if t == "FB"}
            bfr.symbol_only = [f"FB{n} {sfb[n]}" for n in sorted(set(sfb) - fbs)]
            bfr.block_only = [f"FB{n}" for n in sorted(fbs - set(sfb))]
            # F-block'ların header'ı boş (korumalı): symbol isminden tanı
            f_nrs = [n for n in fbs if is_f_block_name(sfb.get(n, ""))]
            if f_nrs:
                bfr.f_blocks_from_symbols = [f"FB{n} {sfb[n]}" for n in sorted(f_nrs)]
                # yalnız header'sız F-block'lar (F library block'ları korumalı, header boş) symbol adıyla F-System'e taşınır;
                # header'ında Siemens dışı author'u olan F_ block (SIS FB, kategori F-System) özel listede kalır
                bfr.custom_blocks = [c for c in bfr.custom_blocks if c.number not in f_nrs or not c.headerless]
                bfr.f_driver_instances += sum(bfr.fb_instances.get(n, 0) for n in f_nrs
                                              if sfb[n].upper().startswith("F_CH_"))
                if "F-System" not in bfr.features:
                    bfr.features.append("F-System")
            for c in bfr.custom_blocks:
                if c.headerless and (c.kind, c.number) in syms:
                    c.name = f"{syms[(c.kind, c.number)]} (symbol)"
            # Header'sız ama symbol adı Siemens standart block'u olanlar (FB63 TSEND, FB65 TCON …) custom değil
            from .parsers.subblk import STANDARD_BLOCK_NAMES
            std = [c for c in bfr.custom_blocks if c.headerless
                   and c.name.replace(" (symbol)", "").strip().upper() in STANDARD_BLOCK_NAMES]
            if std:
                bfr.standard_blocks += [f"FB{c.number} {c.name.replace(' (symbol)', '')}" for c in std]
                bfr.custom_blocks = [c for c in bfr.custom_blocks if c not in std]
            stem = Path(rel).stem
            if bfr.mapping == "-" and rel.lower().endswith((".asc", ".sdf")) and re.search(r"AS\s*\d+", stem, re.I):
                bfr.as_label = re.search(r"AS\s*\d+", stem, re.I).group().replace(" ", "").upper()
                bfr.mapping = "symbol export dosya adı + FB seti"
        # 2) proje adı
        if bfr.mapping == "-":
            bfr.as_label = bfr.info.label
            if bfr.info.is_library:
                bfr.mapping = "library projesi (.s7l): AS değil, master data / proje library'si"
            elif bfr.info.project == "-":
                bfr.mapping = "proje dosyası (.s7p) bulunamadı: klasör adı kullanıldı"
            elif bfr.info.n_programs == 1:
                bfr.mapping = "proje adı (projede tek dolu block klasörü)"
            else:
                bfr.mapping = (f"projede {bfr.info.n_programs} S7 program: CPU bağlantısı okunamadı "
                               f"(klasör {bfr.info.path.rsplit('/', 1)[-1]})")


def _analyze_xutils(src: Source, d: DiscoveryResult, an: Analysis, log) -> None:
    """XUTILS (cross-reference) çağrı ağacı -> BlockFolderResult.callers. Eşleme ve semantik ÇIKARIM."""
    from .parsers import xutils
    pdirs = sorted({p.rsplit("/", 1)[0] if "/" in p else "" for p in d.projects + d.libraries})
    sets = xutils.read_all(src, pdirs, progress=log)
    if not sets:
        return
    hit = xutils.map_sets_to_folders(sets, an.block_folders, an.blockmap)
    for bfr in an.block_folders:
        xs = hit.get(bfr.info.path.lower())
        if xs is not None:
            xutils.attach(bfr, xs)
            bfr.callers_stale = bool(xs.quality_note())
            g = xs.generated_datetime()
            cov = f", kapsam %{round(xs.coverage * 100)}" if xs.coverage is not None else ""
            bfr.callers_note = ("çağıran bilgisi referans verisinden (" + (f"{g:%Y-%m-%d}" if g else "tarih yok") + cov + ")")
    for xs in sets:
        for u in xs.unknown:
            path, _, reason = u.partition(" | ")
            an.unknown.add("xutils", path, reason)
        an.xutils.append(xs.summary())


def _analyze_os(src: Source, d: DiscoveryResult, an: Analysis) -> None:
    listings = {}
    display: dict[str, str] = {}      # normalize (küçük harf) -> orijinal dosya adı

    def disp(rels):
        return [display.get(r, r) for r in rels]

    for info in d.os_projects:
        lst = list_os_entries(src.entries, info.path)
        listings[info.path] = lst
        pre = info.path + "/" if info.path else ""       # '' = .mcp kökte (girdi WinCC projesinin kendisi)
        for e in src.entries:
            if e.rel.startswith(pre):
                display.setdefault(e.rel[len(pre):].lower(), e.rel[len(pre):])
        op = OsProject(info=info, role=os_role(info.name), in_es=info.project != "-")
        if info.is_library:
            op.role, op.role_note = "library", "library projesindeki (.s7l) OS: master data, karşılaştırmaya girmez"
        if not info.is_library and op.role in ("?", "client", "server"):
            # Dosyadan rol (winccom/SETTINGS.OM ProjectType, alan gözlemi): yüksek güvenle varsa addan üstündür.
            # standby / es / reference sadece addan gelir (dosyadan kanıtlanamaz), bunlara dokunulmaz.
            try:
                ev = read_role(src.entries, info.path, src.read_bytes)
            except Exception as e:  # noqa: BLE001 - rol okuma hatası analizi durdurmaz
                an.unknown.add("OS rolü", info.path or info.name, f"SETTINGS.OM okunamadı: {type(e).__name__}: {e}")
                ev = None
            if ev is not None and ev.confidence == "high" and ev.role in ("single", "server", "client"):
                op.role = "client" if ev.role == "client" else "server"     # single station = tek başına server işlevi
                op.license_role = "single" if ev.role == "single" else ""   # lisans: OS Single Station paketi (rol 'server' kalır)
                op.role_source = f"{ev.source_rel} (ProjectType={ev.project_type})"
                op.role_note = ""
        if op.role == "?":
            op.role, op.role_note = "client", "rol proje adından belirlenemedi, client olarak sınıflandırıldı"
        op.sfc = sfc_visualization(src.entries, info.path, src.read_bytes)
        op.archives = archive_files(src.entries, info.path, info.name)
        # İsimden client görünen ama runtime arşivi (Alg/Tlg / segment) olan proje: server (client'larda arşiv olmaz)
        arch = op.archives.get("alg_tlg") or op.archives.get("segments")
        if op.role == "client" and arch and not op.role_source:
            op.role = "server"
            op.role_note = ((op.role_note + "; ") if op.role_note else "") + \
                f"adı client kalıbında ama arşiv dosyaları var ({len(arch)}): server olarak sınıflandırıldı"
        for rel in lst:
            k = picture_kind(rel)
            if k != "other":
                op.pictures[k] += 1
            if rel.endswith("@pcs7typicalsapc.pdl"):
                op.apc_typicals = True
            if k == "f_faceplate":
                op.f_faceplates.append(display.get(rel, rel).rsplit("/", 1)[-1])
            if rel.endswith(".pck") and "cas" in rel.rsplit("/", 1)[-1]:
                op.cas_packages.append(display.get(rel, rel))
            if rel.startswith(("scriptlib/", "scriptact/")) and rel.endswith((".bmo", ".bac", ".act")):
                op.scripts.append(display.get(rel, rel))
        opc = sorted({"/".join(r.split("/")[:2]) for r in lst if r.startswith("opc/")} |
                     {r.split("/")[0] for r in lst if r.split("/")[0] in ("opc", "opcua", "opc_ua")})
        # 'opc' klasörü her WinCC projesinde vardır: OPC KULLANIM kanıtı değil (op.opc `_derive_opc` ile gerçek konfigürasyondan)
        op.opc_folder = [o for o in opc if "/" in o] or opc
        an.os_projects.append(op)

    # ES <-> OS PC kopyası (aynı isimli proje, biri .s7p içinde, diğeri dışında)
    by_name = defaultdict(list)
    for op in an.os_projects:
        by_name[op.info.name.lower()].append(op)
    for name, ops in by_name.items():
        es = [o for o in ops if o.in_es]
        copies = [o for o in ops if not o.in_es]
        if not es:
            # Farklı adlı eşleme TAHMİN EDİLMEZ (ÇIKARIM yok): sadece tam isim eşleşmesi
            an.unmatched_os_copies += [c.info.path or c.info.name for c in copies if c.role != "library"]
            continue
        for c in copies:
            a, b = listings[es[0].info.path], listings[c.info.path]
            r = compare_os(a, b)
            an.os_diffs.append(OsDiff(es[0].info.path, c.info.path, "ES", _copy_label(c.info.path),
                                      disp(r["only_a"]), disp(r["only_b"]), disp(r["newer_in_a"]),
                                      disp(r["newer_in_b"]), len(r["size_diff"])))
    if an.unmatched_os_copies:
        why = ("aynı adlı ES OS projesi yok (backup'ta .s7p içinde OS projesi bulunamadı)"
               if not any(o.in_es for o in an.os_projects) else "aynı adlı ES OS projesi yok")
        an.warnings.append(f"OS PC kopyası eşleşmedi ({len(an.unmatched_os_copies)}): {why} -> ES↔OS karşılaştırması "
                           f"yapılmadı: {', '.join(an.unmatched_os_copies[:5])}")

    # İki ayrı OS projesi: engineering OS (ENG) <-> OS server (SRV1). Master/kopya ilişkisi YOK (connection'lar
    # farklı: AS2_ES / AS2_SRV); farklar "iki proje ayrışmış" olarak raporlanır, online değişiklik yorumu yapılmaz.
    es_ops = [o for o in an.os_projects if o.in_es and o.role == "es"]
    srv_ops = [o for o in an.os_projects if o.in_es and o.role == "server"]
    for e in es_ops:
        for s in srv_ops:
            if an.mp_of(e.info.project) != an.mp_of(s.info.project):
                continue
            r = compare_os(listings[e.info.path], listings[s.info.path])
            an.os_diffs.append(OsDiff(e.info.path, s.info.path, e.info.name, s.info.name,
                                      disp(r["only_a"]), disp(r["only_b"]), disp(r["newer_in_a"]),
                                      disp(r["newer_in_b"]), len(r["size_diff"]), kind="os_pair"))

    # Client gruplama: içerik dosyalarının İSİM setine göre (boyut farkları ayrıca sayılır). Referans = en kalabalık grup.
    clients = [o for o in an.os_projects if o.role == "client" and o.in_es]
    groups: dict[frozenset, list[OsProject]] = defaultdict(list)
    from .inventory import client_signature           # tek tanım (envanter 'OS client' satırıyla aynı gruplar)
    for o in clients:
        groups[client_signature(listings[o.info.path])].append(o)
    if groups:
        ref_sig = max(groups, key=lambda s: (len(groups[s]), len(s)))
        ref_sizes = listings[groups[ref_sig][0].info.path]
        for sig, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            lst = listings[members[0].info.path]
            an.client_groups.append(ClientGroup(
                members=[m.info.path for m in members], n_files=len(sig),
                only_in_group=disp(sorted(sig - ref_sig)), missing_in_group=disp(sorted(ref_sig - sig)),
                is_reference=sig == ref_sig,
                size_diff=sum(1 for r in sig & ref_sig if lst[r][0] != ref_sizes[r][0]),
            ))
        ref_custom = min((o.pictures.get("custom", 0) for o in groups[ref_sig]), default=0)
        for o in clients:
            if o.pictures.get("custom", 0) > ref_custom and not o.role_source:      # rol dosyadan okunduysa teyit gerekmez
                o.role_note = (o.role_note + "; " if o.role_note else "") + \
                    f"diğer client'lardan farklı olarak {o.pictures['custom']} custom picture içeriyor: rolü teyit"

    # PC station listesi (manuel giriş) <-> wincproj
    if an.manual.pc_stations:
        names = {o.info.name.upper() for o in an.os_projects if o.in_es and o.role != "reference"}
        st = {s.upper() for s in an.manual.pc_stations}
        an.missing_os_projects = sorted(s for s in an.manual.pc_stations if s.upper() not in names)
        an.extra_os_projects = sorted(o.info.name for o in an.os_projects
                                      if o.in_es and o.role in ("client", "server") and o.info.name.upper() not in st)


def _analyze_wincc_exports(src: Source, d: DiscoveryResult, an: Analysis, extra: list[Path], log) -> None:
    """Configuration Studio tag/alarm export'ları: backup içindekiler + ayrıca verilen klasör/dosyalar."""
    os_names = sorted({o.info.name for o in an.os_projects})
    items: list[tuple[str, bytes]] = []
    for rel in d.wincc_exports:
        try:
            items.append((rel, src.materialize(rel).read_bytes()))
        except OSError as e:
            an.warnings.append(f"{rel}: okunamadı ({e})")
    for p in extra:
        p = Path(p)
        files = sorted(p.rglob("*.txt")) if p.is_dir() else [p]
        for f in files:
            try:
                data = f.read_bytes()
            except OSError as e:
                an.warnings.append(f"{f}: okunamadı ({e})")
                continue
            if looks_like_export(data[:16384]):
                items.append((str(f), data))
    exports = []
    for rel, data in items:
        e = parse_export(data, rel, assign_os(Path(rel).name, os_names))
        an.warnings += e.warnings
        if e.sections:
            exports.append(e)
            log(f"WinCC export: {rel} -> {e.os_name} ({e.kind})")
    for os_name, exps in by_os(exports).items():
        w = WinccOs(os_name, [e.path for e in exps])
        conns = {}
        for e in exps:
            tt = tag_totals(e)
            w.dm_tag += tt["DmTag"]
            w.dm_structtag += tt["DmStructtag"]
            for k, c in connections(e).items():
                if k in conns:
                    conns[k].tags += c.tags
                    conns[k].struct_tags += c.struct_tags
                    if not conns[k].parameter:
                        conns[k] = c
                else:
                    conns[k] = c
            al = alarms(e)
            w.alarms += len(al)
            w.alarm_classes.update(a.msg_class or "(boş)" for a in al.values())
            w.alarm_areas.update(a.area or "(area yok)" for a in al.values())
            w.sfc_struct_tags += sfc_struct_tags(e)
            w.lm_refs += lm_usage(e)
        w.connections = sorted(conns.values(), key=lambda c: c.name)
        an.wincc[os_name] = w
    grouped = by_os(exports)
    roles = {o.info.name: o.role for o in an.os_projects}
    es_names = [n for n in grouped if roles.get(n) == "es"]
    srv_names = [n for n in grouped if roles.get(n) == "server"]
    for a in es_names:
        for b in srv_names:
            an.export_diffs.append(compare_exports(a, grouped[a], b, grouped[b]))


LM_BLOCKS = ("LM_MATRIX", "LM_CAUSE", "LM_EFFECT", "LM_NODE")


def _analyze_diag(src: Source, an: Analysis, log) -> None:
    """Server fail / DIAGNOSTICS arşivi: sadece ilgili dosya varsa çalışır."""
    from .parsers.diag import is_diag_file, scan_diagnostics
    kinds = {k for k in (is_diag_file(e.rel) for e in src.entries) if k}
    if not kinds & {"sql_errorlog", "wincc_log", "evtx"}:      # sadece .csv varsa tarama yok (her projede CSV olabilir)
        return
    log("Diagnostics dosyaları taranıyor...")
    an.diag = scan_diagnostics(src.entries, src.read_bytes)
    an.warnings += [f"Diagnostics: {w}" for w in an.diag.warnings]
    for w in an.diag.warnings:
        an.unknown.add("diag", w.split(":", 1)[0] if ":" in w else "-", w)
    for rel in an.diag.files.get("evtx", []):
        an.unknown.add("diag", rel, ".evtx okunmadı (python-evtx / wevtutil yok): Event Viewer'dan CSV export alınmalı")
    if not any(an.diag.files.get(k) for k in ("sql_errorlog", "wincc_log", "evtx", "eventlog_csv")):
        an.diag = None


def _analyze_wincc_conn(src: Source, d, an: Analysis) -> None:
    from .parsers.wincc_conn import read_wincc_connections
    paths = [o.path for o in d.os_projects if not o.is_library]
    if paths:
        an.wincc_conn = read_wincc_connections(src, an.unknown, paths)


_OPC_PC_RE = re.compile(r"openpcs|\bopc\b|opc[_ -]?(server|ua|da)", re.I)


def _derive_opc(an: Analysis) -> None:
    """OPC kullanım kanıtı yalnız gerçek konfigürasyondan: OS .mdf'te OPC kanal birimi bağlantısı (wincc_conn), Configuration
    Studio export'unda OPC bağlantısı, NetPro'da OPC / OpenPCS 7 adlı PC station. 'opc' klasörü tek başına kanıt DEĞİL."""
    def key(x: str) -> str:
        return (x or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].casefold()
    per: dict[str, list[str]] = defaultdict(list)
    for c in an.wincc_conn or []:
        if getattr(c, "kind", "") == "opc":
            per[key(c.os_project)].append(c.source)
    exp: dict[str, int] = {}
    for name, w in (an.wincc or {}).items():
        n = sum(1 for cn in w.connections if cn.kind == "opc")
        if n:
            exp[key(name)] = n
    for op in an.os_projects:
        k = {key(op.info.name), key(op.info.path)}
        n_mdf = sum(len(v) for kk, v in per.items() if kk in k)
        n_exp = max((n for kk, n in exp.items() if kk in k), default=0)
        ev = []
        if n_mdf:
            ev.append(f"OPC bağlantısı ×{n_mdf} (.mdf Tag Management)")
        if n_exp:
            ev.append(f"OPC bağlantısı ×{n_exp} (tag export)")
        op.opc = ev
    pcs = sorted({str(getattr(p, "name", "")) for p in (getattr(an.netpro, "pc_stations", None) or [])
                  if _OPC_PC_RE.search(str(getattr(p, "name", "")))})
    an.opc_pc_stations = pcs


def opc_in_use(an: Analysis) -> bool:
    """OPC gerçekten kullanılıyor mu (OPC bağlantısı / OPC PC station / OPC_3RD_PARTY bulgusu); 'opc' klasörü sayılmaz."""
    return (any(o.opc for o in an.os_projects) or bool(getattr(an, "opc_pc_stations", None))
            or any(f.check_id in ("OS_OPC", "OPC_3RD_PARTY") for f in an.findings))


def _apply_role_evidence(an: Analysis) -> None:
    """Rolü addan çıkmayan OS projelerine NetPro PC station kanıtıyla rol atar (rol-bağımlı aşamalardan ÖNCE; envanter aynı
    fonksiyonu kullanır). İdempotent: checks.run_checks'teki çağrı zararsız tekrardır."""
    from .readiness import apply_role_evidence
    apply_role_evidence(an)


def _reconcile_roles(an: Analysis) -> None:
    """ProjectType=1 (single station) görünen ama client / standby olan bir ES'te server yoksa: Single Station'ın client'ı
    olamaz -> server (lisans: OS Server). Lisans sayımının 'Single' yanlış okumasını düzeltir (ÇIKARIM, role_source'a yazılır)."""
    pool = [o for o in an.os_projects if o.role not in ("library", "reference")]
    es_any = any(o.in_es for o in pool)
    pool = [o for o in pool if o.in_es or not es_any]
    singles = [o for o in pool if o.license_role == "single"]
    if not singles:
        return
    has_dep = any(o.role in ("client", "standby") and not o.license_role for o in pool)
    real_srv = any(o.role == "server" and o.license_role != "single" for o in pool)
    if has_dep and not real_srv:
        for o in singles:
            o.license_role = ""
            o.role_source = (o.role_source + "; " if o.role_source else "") + \
                "ProjectType=1 ama projede client / standby var ve başka server yok: server sayıldı"
            an.unknown.add("OS rolü", o.info.path or o.info.name,
                           "ProjectType=1 (single) ama client / standby projeleri var: server olarak sayıldı (ÇIKARIM)")


def _analyze_wincc_mdf(src: Source, d, an: Analysis) -> None:
    from .parsers.wincc_mdf import read_wincc_mdf
    paths = [o.path for o in d.os_projects if not o.is_library]
    if paths:
        an.wincc_mdf = read_wincc_mdf(src, an.unknown, paths)


def _analyze_wincc_alg(src: Source, d, an: Analysis) -> None:
    """ES içindeki OS projesi kökündeki <os>Alg.mdf (alarm metin dilleri, AS önekleri) ve <os>Tlg.mdf (archive tag tablosu).
    ArchiveManager segmentleri okunmaz. Tablo adı zinciri doğrulanamazsa değer yazılmaz (tahmin yok)."""
    from .parsers.wincc_alg import read_alg, read_tlg
    from .parsers.wincc_mdf import MAX_MDF, is_segment
    out: dict = {}
    for o in an.os_projects:
        if o.info.is_library or not getattr(o, "in_es", True):
            continue
        pref = (o.info.path + "/") if o.info.path else ""
        under = [e for e in src.entries if e.rel.startswith(pref)]
        roots = {e.rel.rsplit("/", 1)[0] if "/" in e.rel else "" for e in under if e.name.lower().endswith(".mcp")}
        rec: dict = {}
        for e in under:
            low = e.name.lower()
            if not low.endswith(("alg.mdf", "tlg.mdf")) or is_segment(e.rel):
                continue
            parent = e.rel.rsplit("/", 1)[0] if "/" in e.rel else ""
            if roots and parent not in roots:
                continue
            if e.size > MAX_MDF:
                an.unknown.add("wincc_alg", e.rel, f".mdf {e.size} bayt > {MAX_MDF}: okunmadı")
                continue
            try:
                data = src.read_bytes(e.rel)
                res = read_alg(data) if low.endswith("alg.mdf") else read_tlg(data)
            except Exception as ex:  # noqa: BLE001
                an.unknown.add("wincc_alg", e.rel, f".mdf okunamadı ({type(ex).__name__}: {ex})")
                continue
            if res is None:
                an.unknown.add("wincc_alg", e.rel, "tablo adı zinciri doğrulanamadı / beklenen tablo yok: sayı yazılmadı")
                continue
            if low.endswith("alg.mdf"):
                rec.update(res)
                rec["source"] = e.rel
            else:
                rec["archive_tags_table"] = res["archive_tags"]
                rec.setdefault("source", e.rel)
                rec["source_tlg"] = e.rel
        if rec:
            out[o.info.name] = rec
    an.wincc_alg = out


def _analyze_wincc_scripts(src: Source, d, an: Analysis) -> None:
    """Script analizi + opsiyon tespiti; OS projesi başına yalıtılmış (hata -> unknown)."""
    from .parsers.wincc import detect_options
    from .parsers.wincc_scripts import analyze_scripts
    for op in an.os_projects:
        if op.info.is_library:
            continue
        try:
            op.script_info = analyze_scripts(src.entries, op.info.path, src.read_bytes, op.info.name, an.unknown)
        except Exception as e:  # noqa: BLE001
            an.unknown.add("wincc_scripts", op.info.path or op.info.name, f"script analizi hatası ({type(e).__name__}: {e})")
        try:
            op.options = detect_options(src.entries, op.info.path)
        except Exception as e:  # noqa: BLE001
            an.unknown.add("wincc_options", op.info.path or op.info.name, f"opsiyon tespiti hatası ({type(e).__name__}: {e})")


def _lm_status(an: Analysis) -> None:
    """Logic Matrix: kurulu (block var) / kullanılıyor (instance veya WinCC'de LM tag/mesajı). Faceplate kanıt değil."""
    wincc_refs = sum(w.lm_refs for w in an.wincc.values())
    # 'kullanılmıyor' yalnız export'lar tüm server / single / ES OS projelerini kapsıyorsa kesinleşir (tek OS'in export'u yetmez)
    # (client / reference / standby / library hariç: standby server'ın eşi, client'lar ayrı proje değil)
    need = {o.info.name for o in an.os_projects if o.role in ("server", "es", "single", "?") and not o.info.is_library}
    wincc_cover = bool(an.wincc) and bool(need) and need <= set(an.wincc)
    n_exp = len(need & set(an.wincc))
    for b in an.block_folders:
        lm = {n: nr for n, nr in b.fb_by_name.items() if n.upper() in LM_BLOCKS}
        has_lib = "Logic Matrix" in b.features
        if not lm and not has_lib:
            continue
        inst = sum((b.fb_instances_eff or b.fb_instances).get(nr, 0) for nr in lm.values())
        if inst or wincc_refs:
            status = "kullanılıyor"
        elif wincc_cover:
            status = "kurulu, kullanılmıyor"
        elif an.wincc:
            status = (f"kurulu, AS'te instance yok (WinCC export'u {n_exp} / {len(need)} OS projesinde; "
                      "kullanılmadığı kesinleşmez)")
        else:
            status = "kurulu, AS'te instance yok (WinCC export'u olmadan kesinleşmez)"
        an.lm_status[b.as_label] = {"blocks": len(lm) or len(b.libraries.get("Logic Matrix", {})),
                                    "instances": inst, "wincc": wincc_refs, "status": status}


def _copy_label(path: str) -> str:
    parts = path.split("/")
    i = next((k for k, p in enumerate(parts) if p.lower() == "wincproj"), None)
    return "/".join(parts[:i]) if i else path


def _analyze_backups(src: Source, d: DiscoveryResult, an: Analysis) -> None:
    names = defaultdict(list)
    for p in d.projects:
        names[p.rsplit("/", 1)[-1].lower()].append(p.rsplit("/", 1)[0] if "/" in p else "")
    for name, dirs in names.items():
        if len(dirs) < 2:
            continue
        newest = {}
        for dd in dirs:
            ts = [e.mtime for e in src.entries if e.rel.startswith(dd + "/")] if dd else [e.mtime for e in src.entries]
            newest[dd] = max(ts) if ts else 0.0
        top = max(newest, key=newest.get)
        an.backups.append(BackupCopy(name, dirs, [datetime.fromtimestamp(newest[x]).isoformat(timespec="seconds")
                                                 for x in dirs], top))


def _without_stale_copies(d: DiscoveryResult, an: Analysis) -> DiscoveryResult:
    """Aynı projenin eski kopyalarını (en güncel olmayan) analiz dışı bırakır; keşifte kalırlar."""
    stale = [p for b in an.backups for p in b.paths if p != b.newest_path]
    if not stale:
        return d
    an.stale_dirs = stale

    def keep(rel: str) -> bool:
        return not any(rel == s or rel.startswith(s + "/") for s in stale)

    out = copy.copy(d)
    out.block_folders = [b for b in d.block_folders if keep(b.path)]
    out.os_projects = [o for o in d.os_projects if keep(o.path)]
    out.s7h_files = [x for x in d.s7h_files if keep(x)]
    out.cfg_exports = [x for x in d.cfg_exports if keep(x)]
    out.symbol_tables = [x for x in d.symbol_tables if keep(x)]
    out.symbol_exports = [x for x in d.symbol_exports if keep(x)]
    out.projects = [x for x in d.projects if keep(x)]
    return out


def _analyze_software(src: Source, d: DiscoveryResult, an: Analysis) -> None:
    """Installed Software + ALM license keys export'ları (backup içinde bulunduysa). Yoksa alanlar None kalır.
    Lisans anahtarı / seri değerleri okunmaz; host adı yok ('PC-1', 'PC-2')."""
    from dataclasses import replace
    from .parsers import alm_keys, installed_sw
    files = []
    for rel in d.installed_sw_files:
        try:
            files.append((rel, src.read_bytes(rel)))
        except Exception as e:  # noqa: BLE001
            _unk(an, "installed_sw", rel, f"okunamadı ({type(e).__name__}: {e})")
    if files:
        sw = installed_sw.parse_many(files)
        an.installed_software = sw
        an.warnings += sw.warnings
        for w in sw.warnings:
            an.unknown.add("installed_sw", sw.source_file, w)
    keys = None
    for rel in d.alm_key_files:
        try:
            one = alm_keys.parse(src.read_bytes(rel), rel.rsplit("/", 1)[-1])   # çıktıda yalnız dosya adı
        except Exception as e:  # noqa: BLE001
            _unk(an, "alm_keys", rel, f"okunamadı ({type(e).__name__}: {e})")
            continue
        if keys is None:
            keys = one
        else:
            keys.extend(one)
            keys.unknown = sorted(set(keys.unknown) | set(one.unknown))
            keys.warnings += one.warnings
            keys.source_file += ", " + one.source_file
    if keys is not None:
        an.alm_licenses = keys
        an.warnings += keys.warnings
        for w in keys.warnings:
            an.unknown.add("alm_keys", keys.source_file, w)
        an.manual = replace(an.manual, alm_existing=alm_keys.to_existing(keys))


def _analyze_po(src: Source, an: Analysis) -> None:
    """Backup'tan PO okuması (OS: Info.LicCount, AS: TransferLog / MELDOM). Değerler kesin değil: kaynak + tarihle yazılır.
    Library projesi (.s7l) / eski kopya hariç sürücü bilgisi block klasörlerinden okunur."""
    from .parsers.po_count import po_estimate
    an.po = po_estimate(src, unknown=an.unknown)


def _analyze_netpro(src: Source, d, an: Analysis) -> None:
    """NetPro bağlantıları (CONN/HOMOVERB…) + PC station adları. Hiç bağlantı / PC station bulunmadıysa an.netpro None kalır
    (rapor 'backup'tan okunamadı' maddesini o zaman gösterir)."""
    from .parsers.netpro import read_netpro
    pdirs = sorted({p.rsplit("/", 1)[0] if "/" in p else "" for p in d.projects})
    n = read_netpro(src, an.unknown, pdirs)
    if n.connections or n.pc_stations:
        an.netpro = n
    from . import netpro_view
    an.net_structure = netpro_view.collect_structure(src, pdirs, an.unknown) or None


def _analyze_comm(src: Source, d, an: Analysis, log) -> None:
    """AS-AS haberleşme: proses AS'lerde ID / R_ID girişli haberleşme instance'ları (instance DB memo'sundan) -> NetPro Local ID
    ile eşleme (an.comm_matches). Modbus / Siemens add-on block'u olan AS'lerde TCON_PAR (IP / port). Her AS ayrı yalıtılır."""
    from .parsers import comm_params
    station_of: dict[str, str] = {}
    for b in an.as_folders:
        if b.as_kind != "proses" or not b.counts or not b.info.dbt:
            continue
        link = an.blockmap.for_folder(b.info.path) if an.blockmap else None
        if link and link.station_name:
            station_of[b.as_label] = link.station_name
        try:
            dbf = src.materialize(b.info.dbf)
            dbt = src.materialize(b.info.dbt)
            insts = comm_params.read_comm_params(dbf, dbt, as_label=b.as_label)
            for i in insts:
                i.source = b.info.dbf                         # çıktıda mutlak / geçici yol yok
            if insts:
                an.comm_instances[b.as_label] = insts
            if "Modbus TCP / Siemens add-on" in b.features:
                tp = comm_params.find_tcon_par(dbf, dbt)
                if tp:
                    an.tcon_pars[b.as_label] = tp
        except Exception as e:  # noqa: BLE001
            an.unknown.add("comm", b.info.path, f"haberleşme parametreleri okunamadı: {type(e).__name__}: {e}", where="SUBBLK.DBF")
    if an.comm_instances and an.netpro is not None:
        an.comm_matches = comm_params.match_with_netpro(an.comm_instances, an.netpro, station_of)
    for insts in an.comm_instances.values():                  # JSON'a ham parametre değerleri girmez (ID / R_ID ids içinde)
        for i in insts:
            i.params = {}


def _load_required_setups() -> list[dict]:
    """data/required_setups.json (kullanıcı data/ klasörü paket içi dosyadan önce)."""
    import json
    for d in data_dirs():
        try:
            return list(json.loads((d / "required_setups.json").read_text(encoding="utf-8")).get("setups", []))
        except (OSError, ValueError, AttributeError):
            continue
    return []


def _fmt_few(items, n: int = 4) -> str:
    items = list(items)
    return ", ".join(items[:n]) + (f" (+{len(items) - n})" if len(items) > n else "")


def _installed_status(an: Analysis, rule: dict) -> tuple[bool, str]:
    """(eşleşti mi, 'Kurulu mu' metni). Installed Software export'u yoksa 'Installed Software verilmedi'."""
    sw = an.installed_software
    if sw is None or not getattr(sw, "items", None):
        return False, "Installed Software verilmedi"
    cat = rule.get("installed_category")
    pat = re.compile(rule["installed_regex"], re.I) if rule.get("installed_regex") else None
    labels, hit = [], False
    for i in sw.items:
        if (cat and i.category == cat) or (pat and pat.search(i.name)):
            hit = True
            if i.label and i.label not in labels:
                labels.append(i.label)
    if not hit:
        return False, "Listede yok"
    return True, "Evet" + (f" ({_fmt_few(labels, 3)})" if labels else "")


def _analyze_required_setups(an: Analysis) -> None:
    """Gerekli setup / add-on listesi: block author / feature / HW / WinCC izinden (data/required_setups.json) +
    tanınmayan author'lar. Kurulu mu: Installed Software listesi varsa eşleştirilir."""
    folders = [b for b in an.as_folders if b.counts]
    out: list[RequiredSetup] = []
    for r in _load_required_setups():
        det = r.get("detect", "")
        labels: list[str] = []
        srcs: list[str] = []
        if det == "pdm":
            sts = [s for s in an.stations if s.pdm_used]
            labels, srcs = sorted({s.name for s in sts}), [s.source.split(", ")[0] for s in sts]
        elif det == "os_opc":
            osl = [o for o in an.os_projects if o.opc]
            labels, srcs = sorted({o.info.name for o in osl}), [o.info.path for o in osl]
        elif det == "installed_only":
            ok, _ = _installed_status(an, r)
            if not ok:
                continue
            srcs = [an.installed_software.source_file] if an.installed_software.source_file else []
            if "Safety Matrix" not in an.global_features:
                an.global_features.append("Safety Matrix")
        else:
            for b in folders:
                if (r.get("library") and r["library"] in b.libraries) or (r.get("feature") and r["feature"] in b.features):
                    labels.append(b.as_label)
                    srcs.append(b.info.dbf)
        if not labels and det != "installed_only":
            continue
        uniq = list(dict.fromkeys(srcs))
        src = ", ".join(uniq[:2]) + (f" (+{len(uniq) - 2})" if len(uniq) > 2 else "")
        reason = r.get("evidence", "") + (f" ({_fmt_few(labels)})" if labels else "")
        out.append(RequiredSetup(r["name"], reason, src or "-", _installed_status(an, r)[1], Confidence.HIGH.value, r.get("id", "")))
    by_author: dict[str, list] = defaultdict(list)
    for b in folders:
        for a in b.unknown_authors:
            n = sum(b.libraries.get(k, {}).get(a, 0) for k in ("custom", "custom/unknown"))
            by_author[a].append((b, n))
    for a, lst in sorted(by_author.items()):
        total = sum(n for _, n in lst)
        out.append(RequiredSetup(f"Tanınmayan add-on: {a}",
                                 f"Siemens library kalıbına uymayan author, {total} block ({_fmt_few(sorted({b.as_label for b, _ in lst}))})",
                                 lst[0][0].info.dbf, "-", Confidence.LOW.value, "unknown_author"))
    an.required_setups = out


def custom_fb_count(an: Analysis) -> int:
    """'N custom FB' sayısının tek kaynağı: pricing.fb_sets (CAT_CUSTOM + CAT_PROTECTED_NON_SIEMENS, FB, AS'ler arası tekil;
    header'sız / tanınmayan author'lu ve F-System (SIS) hariç). Rapor, envanter ve teklif aynı sayıyı kullanır."""
    return len(unique_custom_fb((x.kind, x.number, x.name, x.category) for b in an.as_folders for x in b.custom_blocks))


def unique_custom_fb(blocks) -> set[tuple]:
    """Custom FB'lerin AS'ler arası tekil kümesi; blocks = (tür, numara, ad, kategori). pricing.fb_sets ile AYNI kural:
    yalnız CAT_CUSTOM + CAT_PROTECTED_NON_SIEMENS (header'sız / tanınmayan author'lu / F-System hariç), tekil anahtar (tür, numara, ad)."""
    from .parsers.subblk import CAT_CUSTOM, CAT_FSYS, CAT_PROTECTED_NON_SIEMENS
    sis: set = set()
    cust: set = set()
    for kind, number, name, cat in blocks:
        key = (kind, number, re.sub(r"\s*\(symbol\)$", "", name or "").strip().upper())
        if cat == CAT_FSYS:
            sis.add(key)
        elif cat in (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS):
            cust.add(key)
    return cust - sis


def collect_plant_hierarchies(src: Source, proj_dirs, lib_dirs=(), skip=(), errors: list | None = None):
    """AS projelerinin `AMObjs/AMDBase.db` dosyalarını okur (analiz + envanter tek kaynak).
    Döner: ([(proje klasörü, AMDBase.db rel, PlantHierarchy)], [AMDBase.db'si olan library proje klasörleri]).
    Library (.s7l) okunmaz (şablon hiyerarşisi); proje klasörü dışındaki AMDBase.db (OS vb.) yok sayılır. Okuma hatası
    istisna fırlatmaz: `errors` listesine (rel, neden) eklenir."""
    from .parsers.plant_hierarchy import parse_amdbase
    projs, libs, skipped = set(proj_dirs), set(lib_dirs), set(skip)
    found: list = []
    lib_found: list = []
    for e in sorted(src.entries, key=lambda x: x.rel.lower()):
        if e.name.lower() != "amdbase.db":
            continue
        par = e.parent
        if par.rsplit("/", 1)[-1].lower() != "amobjs":
            continue
        pd = par.rsplit("/", 1)[0] if "/" in par else ""
        if pd in skipped:
            continue
        if pd in libs and pd not in projs:
            lib_found.append(pd)
            continue
        if pd not in projs:
            continue
        try:
            ph = parse_amdbase(src.materialize(e.rel))
        except Exception as ex:  # noqa: BLE001 - gerçek backup'ta bozuk dosya: analiz sürer
            if errors is not None:
                errors.append((e.rel, f"okunamadı ({type(ex).__name__}: {ex})"))
            continue
        if ph.error:
            if errors is not None:
                errors.append((e.rel, ph.error))
            continue
        found.append((pd, e.rel, ph))
    return found, lib_found


def as_project_dirs(d) -> list[str]:
    """AS projesi klasörleri: dolu block klasörü (S7 program) olan, library olmayan projeler. OS-only projenin (boş S7 programlı)
    AMDBase.db'si PH değil OS kopyasıdır: okunmaz."""
    return sorted({_project_dir(b) for b in d.block_folders if not b.is_library and not b.is_empty})


def ph_label(pd: str) -> str:
    """Proje klasöründen kısa proje adı (envanter / rapor aynı etiketi kullanır)."""
    return Path(pd).name or pd or "-"


def _analyze_plant_hierarchy(src: Source, d, an: Analysis) -> None:
    """Plant Hierarchy: her AS projesinde AMObjs/AMDBase.db -> `an.plant_hierarchies` (özet). Okunamayan / doğrulanamayan
    unknown.log'a (okunamayan ayrıca uyarı); library (.s7l) okunmaz, yalnız not."""
    pdirs = as_project_dirs(d)
    ldirs = [p.rsplit("/", 1)[0] if "/" in p else "" for p in d.libraries]
    errors: list = []
    found, lib_found = collect_plant_hierarchies(src, pdirs, ldirs, errors=errors)
    for rel, why in errors:
        _unk(an, "plant_hierarchy", rel, f"Plant Hierarchy okunamadı: {why}")
    taken: set = set()
    an.ph_objects = {pd: ph for pd, _rel, ph in found}      # düz attribute (rapor.json'a girmez): chart deposu PH yolu eşlemesi için
    for pd, rel, ph in found:
        label = ph_label(pd)
        if label in taken:
            label = f"{label} ({pd})"
        taken.add(label)
        s = ph.summary()
        s.update({"source": rel, "project_dir": pd,
                  "root_names": [n.name for n in ph.roots[:5]] if ph.confidence == "high" else [],
                  "charts": s["objects"].get("chart", 0), "sfc": s["objects"].get("sfc", 0)})
        an.plant_hierarchies[label] = s
        if ph.confidence != "high":
            why = "; ".join(ph.problems[:3]) or "iç kontroller geçmedi"
            an.unknown.add("plant_hierarchy", rel, f"hiyerarşi yapısı doğrulanamadı, düz liste: {why}")
    an.plant_hier_libraries = sorted({ph_label(x) for x in lib_found})


def os_key(o) -> str:
    """`an.os_details` / `inv.os_details` anahtarı: OS proje yolu (tekil); .mcp kökteyse OS adı."""
    return getattr(o, "path", "") or getattr(o, "name", "") or "?"


def custom_fb_header_names(blocks) -> set[str]:
    """Custom FB header adları (faceplate eşlemesi için): yalnız integratör + şifreli tanınmayan author'lu FB (unique_custom_fb ile
    aynı kategori kuralı); symbol'den türetilen ad ('... (symbol)') header adı değildir. blocks = (tür, numara, ad, kategori)."""
    from .parsers.subblk import CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS
    return {n.strip().upper() for kind, _nr, n, cat in blocks
            if kind == "FB" and cat in (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS) and n and not n.rstrip().endswith("(symbol)")}


def _analyze_os_details(src: Source, d, an: Analysis) -> None:
    """Her gerçek OS projesi için `parsers.os_detail.os_detail` (picture boyutu, bağlantı, dil, time sync, picture tree, script,
    faceplate ...). PH özeti `an.plant_hierarchies`'ten verilir (AMDBase.db tekrar okunmaz). Bölüm hataları OsDetail.notes'ta;
    okunamayan her not uyarı + unknown.log'a. Bir OS'un hatası diğerlerini durdurmaz."""
    from .parsers.os_detail import os_detail, os_project_dir
    names = custom_fb_header_names((x.kind, x.number, x.name, x.category) for b in an.as_folders for x in b.custom_blocks)
    phs = list((an.plant_hierarchies or {}).values())
    an.os_details = {}
    for o in d.os_projects:
        if o.is_library:
            continue
        proj = os_project_dir(o.path)
        mine = [s for s in phs if s.get("project_dir") == proj] if proj else []
        try:
            det = os_detail(src, o, ph=mine or None, read_ph=False, custom_fb_names=names)
        except Exception as ex:  # noqa: BLE001 - bir OS projesinin hatası diğerlerini durdurmaz
            _unk(an, "os_detail", o.path or o.name, f"OS detayı okunamadı ({type(ex).__name__}: {ex})")
            continue
        an.os_details[os_key(o)] = det
        for n in det.notes:
            _unk(an, "os_detail", o.path or o.name, f"OS detayı: {n}")


# --- Chart sayımı (Plant Hierarchy + LOADREFS.LOG; analiz ve envanter aynı yardımcıları kullanır) -------------------------

def collect_loadrefs_system_charts(src: Source, proj_dirs, skip=(), errors: list | None = None) -> list[dict]:
    """AS projelerinin `ES_LOC/<n>/GEN/LOADREFS.LOG` dosyalarından '@' ile başlayan sistem chart sayısı. Her başlık yolu
    (`proje\\station\\CPU\\S7 program\\Charts`) ayrı kayıt; aynı yolun en son bölümü alınır. Kullanıcı chart sayısı alınmaz
    (PH'deki chart nesnesiyle karışmasın). Döner: [{project_dir, rel, station, cpu, program, system}]. Hata istisna fırlatmaz."""
    from .parsers.loadrefs import parse_loadrefs
    projs, skipped = set(proj_dirs), set(skip)
    out: list[dict] = []
    for e in sorted(src.entries, key=lambda x: x.rel.lower()):
        if e.name.lower() != "loadrefs.log":
            continue
        low = e.rel.lower()
        i = low.find("/es_loc/")
        if i < 0 or "/gen/" not in low[i:]:
            continue
        pd = e.rel[:i]
        if pd not in projs or pd in skipped:
            continue
        try:
            lr = parse_loadrefs(src.materialize(e.rel))
        except Exception as ex:  # noqa: BLE001 - bozuk log analizi düşürmez
            if errors is not None:
                errors.append((e.rel, f"okunamadı ({type(ex).__name__}: {ex})"))
            continue
        if lr.error:
            if errors is not None:
                errors.append((e.rel, lr.error))
            continue
        latest: dict = {}
        for sec in lr.sections:
            parts = sec.path_parts
            if len(parts) < 5:               # proje\station\CPU\S7 program\Charts değil: ada göre eşlenemez
                continue
            key = tuple(p.casefold() for p in parts[-4:-1])
            prev = latest.get(key)
            if prev is None or not prev.date_iso or (sec.date_iso and sec.date_iso >= prev.date_iso):
                latest[key] = sec
        for sec in latest.values():
            p = sec.path_parts
            out.append({"project_dir": pd, "rel": e.rel, "station": p[-4], "cpu": p[-3], "program": p[-2],
                        "system": len(sec.system_charts)})
    return out


def _lr_match(it: dict, station: str, program: str) -> bool:
    s_ok = bool(station) and it["station"].casefold() == station.casefold()
    p_ok = bool(program) and it["program"].casefold() == program.casefold()
    if s_ok:
        return p_ok or not program or not it["program"]
    return p_ok and not station


def chart_count_rows(folders, ph_by_project: dict, lr_items) -> list[dict]:
    """AS başına chart sayımı. folders: [(proje klasörü, AS etiketi, station adı, S7 program adı)]; ph_by_project:
    {proje klasörü: (chart, sfc)} (yalnız yapısı doğrulanmış hiyerarşi); lr_items: collect_loadrefs_system_charts.
    Kullanıcı chart + SFC sayısı yalnız Plant Hierarchy'den (klasörlere atanmış nesneler), '@' sistem chart sayısı yalnız
    LOADREFS'ten; ikisi birbirinin yerine kullanılmaz. Hiyerarşi projede birden çok AS varken AS'e bölünemez: proje satırı
    (`scope == 'project'`). Veri olmayan AS yazılmaz."""
    by_proj: dict = {}
    for pd, label, station, program in folders:       # AS = station (H station'ın ikinci S7 programı ayrı AS değildir)
        unit = by_proj.setdefault(pd, {}).setdefault((station or label).casefold(), {"label": label, "progs": []})
        if len(label) < len(unit["label"]):            # '(boş S7 program)' gibi ek sonekli etiket yerine sade ad
            unit["label"] = label
        unit["progs"].append((station or label, program or ""))
    rows: list[dict] = []
    for pd, units in by_proj.items():
        ph = ph_by_project.get(pd)
        labels = {u["label"]: u["progs"] for u in units.values()}
        for label, progs in labels.items():
            hit = {}
            for station, program in progs:
                for it in lr_items:
                    if it["project_dir"] == pd and _lr_match(it, station, program):
                        hit[(it["rel"], it["station"], it["cpu"], it["program"])] = it["system"]
            system = sum(hit.values()) if hit else None
            charts = sfc = None
            if ph and len(labels) == 1:
                charts, sfc = ph
            if charts is None and system is None:
                continue
            rows.append({"label": label, "project_dir": pd, "scope": "as", "charts": charts, "sfc": sfc, "system": system})
        if ph and len(labels) > 1:
            rows.append({"label": ph_label(pd), "project_dir": pd, "scope": "project", "charts": ph[0], "sfc": ph[1],
                         "system": None})
    return rows


def chart_text(row: dict) -> str:
    """'821 chart (hiyerarşide) · 86 sistem chart'ı · 13 SFC' (sayısı olmayan / sıfır SFC parçası yazılmaz)."""
    parts = []
    if row.get("charts") is not None:
        parts.append(f"{row['charts']} chart (hiyerarşide)")
    if row.get("system"):
        parts.append(f"{row['system']} sistem chart'ı")
    if row.get("sfc"):
        parts.append(f"{row['sfc']} SFC")
    return " · ".join(parts)


def chart_line(rows: list[dict]) -> str:
    """'AS01: 821 chart (hiyerarşide) · 86 sistem chart'ı · 13 SFC; AS02: …'; proje satırı 'X (proje, birden çok AS): …'."""
    out = []
    for r in rows:
        t = chart_text(r)
        if t:
            out.append(f"{r['label']}{' (proje, birden çok AS)' if r.get('scope') == 'project' else ''}: {t}")
    return "; ".join(out)


def ph_chart_map(summaries) -> dict:
    """[(proje klasörü, PlantHierarchy.summary())] -> {proje klasörü: (chart, sfc)}; yalnız yapısı doğrulanmış hiyerarşiler."""
    out = {}
    for pd, s in summaries:
        if s.get("confidence") == "high":
            ob = s.get("objects") or {}
            out[pd] = (ob.get("chart", 0), ob.get("sfc", 0))
    return out


def _analyze_chart_counts(src: Source, d, an: Analysis) -> None:
    """`an.chart_counts`: AS başına PH chart / SFC + LOADREFS sistem chart sayısı (veri yoksa boş)."""
    folders = []
    for b in an.as_folders:
        if not b.counts:
            continue
        link = an.blockmap.for_folder(b.info.path) if getattr(an, "blockmap", None) else None
        folders.append((_project_dir(b.info), b.as_label, link.station_name if link else "", link.program_name if link else ""))
    if not folders:
        return
    errors: list = []
    items = collect_loadrefs_system_charts(src, {f[0] for f in folders}, errors=errors)
    for rel, why in errors:
        _unk(an, "loadrefs", rel, f"LOADREFS.LOG okunamadı: {why}")
    ph = ph_chart_map((s.get("project_dir", ""), s) for s in an.plant_hierarchies.values())
    an.chart_counts = chart_count_rows(folders, ph, items)


def _cfc_project_dir(rel: str) -> str:
    """CFC export dosyasının proje klasörü: '<proje>/Global/<dosya>' -> '<proje>'."""
    low = rel.lower()
    i = low.rfind("/global/")
    if i >= 0:
        return rel[:i]
    return "" if low.startswith("global/") else rel.rsplit("/", 1)[0] if "/" in rel else ""


def _analyze_cfc_sct(src: Source, d, an: Analysis) -> None:
    """CFC export (PS / B CSV), CFC_HWC_data.xml ve SCT MP_Overview.xml. Dosya yoksa alanlar boş kalır ('export yok': negatif kanıt
    yazılmaz). `an.cfc_exports`: proje başına [{project_dir, sources, files_ps, files_b, per_chart (YALNIZ envanter), özet sayılar}];
    `an.cfc_chart_cross`: export'taki tekil chart ↔ `an.chart_counts` kullanıcı chart'ı (DAHİLİ; metni N3 yazar)."""
    from .parsers import cfc_export, sct_overview
    by_proj: dict[str, list] = {}
    for kind, files in (("ps", d.cfc_ps_files), ("b", d.cfc_b_files)):
        for rel in files:
            try:
                path = src.materialize(rel)
                ex = (cfc_export.parse_ps if kind == "ps" else cfc_export.parse_b)(path, an.unknown, rel)
            except Exception as e:  # noqa: BLE001 - tek dosya diğerlerini durdurmaz
                _unk(an, "cfc_export", rel, f"CFC export okunamadı ({type(e).__name__}: {e})")
                continue
            if ex.warnings:
                an.warnings += [f"{rel}: {w}" for w in ex.warnings]
            by_proj.setdefault(_cfc_project_dir(rel), []).append((rel, ex))
    for pd, items in sorted(by_proj.items()):
        exs = [e for _r, e in items]
        merged = cfc_export.merge(e for e in exs if e.readable)
        types: dict = {}
        for st in merged.values():
            for t in st.blocks.values():
                if t:
                    types[t] = types.get(t, 0) + 1
        an.cfc_exports.append({
            "project_dir": pd, "sources": [r for r, _e in items],
            "files_ps": sum(1 for e in exs if e.kind == "ps"), "files_b": sum(1 for e in exs if e.kind == "b"),
            "unreadable": sum(1 for e in exs if not e.readable),
            "charts": len(merged), "blocks": sum(len(s.blocks) for s in merged.values()),
            "block_types": dict(sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))),
            "io_rows": sum(s.io_rows for s in merged.values()),
            "interconnected": sum(s.interconnected for s in merged.values()),
            "watched": sum(s.watched for s in merged.values()),
            "per_chart": merged,
        })
        ph = [r.get("charts") for r in (an.chart_counts or []) if r.get("project_dir") == pd and r.get("charts") is not None]
        an.cfc_chart_cross.append({"project_dir": pd, "export_charts": len(merged),
                                   "ph_charts": sum(ph) if ph else None,
                                   "match": (len(merged) == sum(ph)) if ph else None})
    for rel in d.sct_overview_files:
        try:
            ov = sct_overview.parse_mp_overview(src.materialize(rel), rel)
        except Exception as e:  # noqa: BLE001
            _unk(an, "sct_overview", rel, f"MP_Overview.xml okunamadı ({type(e).__name__}: {e})")
            continue
        if ov.error:
            _unk(an, "sct_overview", rel, ov.error)
            continue
        an.sct_overview.append(ov)
    for rel in d.cfc_hwc_files:
        try:
            hw = sct_overview.parse_cfc_hwc(src.materialize(rel), rel)
        except Exception as e:  # noqa: BLE001
            _unk(an, "cfc_hwc", rel, f"CFC_HWC_data.xml okunamadı ({type(e).__name__}: {e})")
            continue
        if hw.error:
            _unk(an, "cfc_hwc", rel, hw.error)
            continue
        an.cfc_hwc.append(hw)


# --- CFC / SFC chart deposu (DOTS02), chart başına custom block, S7 source listesi (analiz ve envanter aynı yardımcıları kullanır) ---

def _stage_files(src: Source, pairs, root: Path) -> None:
    """[(kaynak rel, geçici klasörde göreli yol)]: pakette / zip'te olabilen dosyaları geçici klasöre kopyalar (parser'lar harf
    büyüklüğü sabit bir klasör düzeni bekler). Kaynağa yazılmaz."""
    import shutil
    from pathlib import PurePosixPath

    from .source import long_path
    for rel, dst_rel in pairs:
        dst = root / PurePosixPath(dst_rel)
        long_path(dst.parent).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src.materialize(rel), long_path(dst))


def _project_files(src: Source, proj_dirs, pattern, skip=()) -> dict:
    """{proje klasörü: [(rel, pattern eşleşmesi)]}: `pattern` proje klasörüne göreli yola (küçük harf) uygulanır; dosya en uzun
    önekli (en içteki) projeye yazılır."""
    prefixes = sorted(((pd + "/" if pd else ""), pd) for pd in proj_dirs if pd not in set(skip))
    prefixes.sort(key=lambda x: -len(x[0]))
    out: dict = {}
    for e in src.entries:
        for pre, pd in prefixes:
            if e.rel.startswith(pre):
                m = pattern.fullmatch(e.rel[len(pre):].lower())
                if m:
                    out.setdefault(pd, []).append((e.rel, m))
                break
    return out


_CHART_ENV_RE = re.compile(r"es_loc/([^/]+)/env/(dots02\.dat|dots00\.idx|dots00\.pro)")


def collect_chart_stores(src: Source, proj_dirs, ph_by_project: dict | None = None, skip=(), errors: list | None = None):
    """AS projelerinin `ES_LOC/<n>/ENV/DOTS02.DAT` chart deposu (`parsers.cfc_charts`): kullanıcı CFC / SFC chart sayısı, '@' sistem chart,
    Plant Hierarchy (`ph_by_project` = {proje klasörü: PlantHierarchy}) ile eşleşme. Döner: (satırlar, {proje: {chart adı (küçük harf):
    PH yolu}}). Satırlarda chart adı yok. Okuma hatası istisna fırlatmaz: `errors` listesine (rel, neden)."""
    import tempfile

    from .parsers import cfc_charts as cc
    rows: list[dict] = []
    paths: dict = {}
    for pd, hits in sorted(_project_files(src, proj_dirs, _CHART_ENV_RE, skip).items()):
        groups: dict = {}
        for rel, m in hits:
            groups.setdefault(m.group(1), []).append((rel, m.group(2)))
        for n, files in sorted(groups.items()):
            dat = next((r for r, f in files if f == "dots02.dat"), None)
            if dat is None:
                continue
            env_rel = dat.rsplit("/", 1)[0]
            try:
                with tempfile.TemporaryDirectory(prefix="pcs7_chart_") as tmp:
                    env = Path(tmp) / "ENV"
                    env.mkdir()
                    _stage_files(src, [(rel, f.upper()) for rel, f in files], env)
                    st = cc.parse_chart_store(env)
            except Exception as ex:  # noqa: BLE001 - bozuk / pakette içeriği olmayan dosya analizi düşürmez
                if errors is not None:
                    errors.append((dat, f"okunamadı ({type(ex).__name__}: {ex})"))
                continue
            if st.error:
                if errors is not None:
                    errors.append((dat, st.error))
                continue
            c = st.counts()
            row = {"project_dir": pd, "env": env_rel, "cfc": c["cfc"], "sfc": c["sfc"], "system": c["system"],
                   "records": c["records"], "ph_links": 0, "ph_matched": 0, "ph_linked": 0, "problems": [], "store": st}
            st.path = env_rel                                  # geçici klasör yolu değil, backup içi yol
            ph = (ph_by_project or {}).get(pd)
            info = None
            if ph is not None:
                try:
                    placed, info = cc.link_plant_hierarchy(st, ph)
                except Exception as ex:  # noqa: BLE001
                    if errors is not None:
                        errors.append((dat, f"Plant Hierarchy eşlemesi yapılamadı ({type(ex).__name__})"))
                else:
                    row.update(ph_links=info["ph_links"], ph_matched=info["matched"],
                               ph_linked=sum(1 for p in placed if p.ph_folder_id is not None and not p.record.system))
                    pp = paths.setdefault(pd, {})
                    for p in placed:
                        if p.ph_folder_id is not None and not p.record.system:
                            pp.setdefault(p.record.name.casefold(), p.ph_path)
            row["problems"] = cc.verify(st, info)
            rows.append(row)
    return rows, paths


def chart_store_text(rows: list[dict]) -> str:
    """'821 chart CFC · 13 SFC · 86 sistem; hiyerarşiye bağlı 834' (birden çok ENV: toplam). Veri yoksa ''."""
    if not rows:
        return ""
    cfc, sfc, sysc = (sum(r[k] for r in rows) for k in ("cfc", "sfc", "system"))
    linked = sum(r["ph_linked"] for r in rows)
    has_ph = any(r["ph_links"] for r in rows)
    parts = [f"{cfc} chart CFC", f"{sfc} SFC", f"{sysc} sistem"]
    txt = " · ".join(parts)
    return txt + (f"; hiyerarşiye bağlı {linked}" if has_ph else "")


def chart_store_line(rows: list[dict]) -> str:
    """Tek proje: `chart_store_text`; birden çok proje: 'Proje1: …; Proje2: …' (proje adı, chart adı değil)."""
    by: dict = {}
    for r in rows:
        by.setdefault(r["project_dir"], []).append(r)
    parts = [(ph_label(pd), chart_store_text(rs)) for pd, rs in sorted(by.items())]
    if len(parts) == 1:
        return parts[0][1]
    return "; ".join(f"{lab}: {txt}" for lab, txt in parts)


def _loadrefs_latest(src: Source, proj_dirs, skip=(), errors: list | None = None) -> list[dict]:
    """`collect_loadrefs_system_charts` ile aynı seçim (başlık yolu başına en son bölüm), ama `loadrefs.Section` nesnesiyle:
    [{project_dir, rel, station, cpu, program, system, sec}]."""
    from .parsers.loadrefs import parse_loadrefs
    projs, skipped = set(proj_dirs), set(skip)
    out: list[dict] = []
    for e in sorted(src.entries, key=lambda x: x.rel.lower()):
        if e.name.lower() != "loadrefs.log":
            continue
        low = e.rel.lower()
        i = low.find("/es_loc/")
        if i < 0 or "/gen/" not in low[i:]:
            continue
        pd = e.rel[:i]
        if pd not in projs or pd in skipped:
            continue
        try:
            lr = parse_loadrefs(src.materialize(e.rel))
        except Exception as ex:  # noqa: BLE001
            if errors is not None:
                errors.append((e.rel, f"okunamadı ({type(ex).__name__}: {ex})"))
            continue
        if lr.error:
            if errors is not None:
                errors.append((e.rel, lr.error))
            continue
        latest: dict = {}
        for sec in lr.sections:
            parts = sec.path_parts
            if len(parts) < 5:
                continue
            key = tuple(p.casefold() for p in parts[-4:-1])
            prev = latest.get(key)
            if prev is None or not prev.date_iso or (sec.date_iso and sec.date_iso >= prev.date_iso):
                latest[key] = sec
        for sec in latest.values():
            p = sec.path_parts
            out.append({"project_dir": pd, "rel": e.rel, "station": p[-4], "cpu": p[-3], "program": p[-2],
                        "system": len(sec.system_charts), "sec": sec})
    return out


def collect_chart_custom(src: Source, folders, ph_paths: dict | None = None, skip=(), errors: list | None = None) -> list[dict]:
    """Chart başına custom block kullanımı (LOADREFS 'chart.block [DBn]' + SUBBLK instance eşlemesi; `cfc_charts.chart_blocks`).
    folders: [(proje klasörü, AS etiketi, station adı, S7 program adı, SUBBLK.DBF rel)]. Yalnız custom (integratör + şifreli tanınmayan
    author) ve SIS (F-System) kategorili block'lar sayılır. Satır başına AS: {project_dir, label, charts, custom_charts, instances,
    rows: [{chart, ph_path, count, blocks}]} (rows en çok custom block'tan aza; chart adları yalnız envanter Excel'inde). LOADREFS bölümü /
    SUBBLK.DBT yoksa o AS yazılmaz. Hata istisna fırlatmaz."""
    from .parsers import cfc_charts as cc
    from .parsers import subblk as sb
    cats = (sb.CAT_CUSTOM, sb.CAT_PROTECTED_NON_SIEMENS, sb.CAT_FSYS)
    items = _loadrefs_latest(src, {f[0] for f in folders}, skip, errors)
    by_label: dict = {}
    for pd, label, station, program, dbf in folders:
        hit = [it for it in items if it["project_dir"] == pd and _lr_match(it, station, program)]
        if not hit:
            continue
        try:
            path = src.materialize_with_memo(dbf)
            db_fb = cc.db_instance_map(path)
            bf = sb.parse_subblk(path)
        except Exception as ex:  # noqa: BLE001
            if errors is not None:
                errors.append((dbf, f"chart instance eşlemesi için okunamadı ({type(ex).__name__}: {ex})"))
            continue
        if not db_fb:
            continue
        headers = {(h.kind, h.number): h for h in bf.blocks}
        agg = by_label.setdefault((pd, label), {"charts": {}, "all": set(), "seen": set()})
        for it in hit:
            if (it["rel"], it["station"], it["cpu"], it["program"]) in agg["seen"]:
                continue
            agg["seen"].add((it["rel"], it["station"], it["cpu"], it["program"]))
            cb, _info = cc.chart_blocks(it["sec"], db_fb, headers)
            for chart, uses in cb.items():
                agg["all"].add(chart.casefold())
                for u in uses:
                    h = headers.get(u.fb) if u.fb else None
                    if h is None or sb.block_category(h, u.fb in bf.protected) not in cats:
                        continue
                    lab = f"{u.fb[0]}{u.fb[1]}" + (f" {h.name}" if h.name else "")
                    agg["charts"].setdefault(chart, Counter())[lab] += 1
    out: list[dict] = []
    for (pd, label), agg in by_label.items():
        paths = (ph_paths or {}).get(pd, {})
        rows = [{"chart": ch, "ph_path": paths.get(ch.casefold(), ""), "count": sum(c.values()),
                 "blocks": [f"{k} ×{v}" if v > 1 else k for k, v in sorted(c.items())]}
                for ch, c in agg["charts"].items()]
        rows.sort(key=lambda r: (-r["count"], r["chart"].casefold()))
        out.append({"project_dir": pd, "label": label, "charts": len(agg["all"]), "custom_charts": len(rows),
                    "instances": sum(r["count"] for r in rows), "rows": rows})
    return out


def chart_custom_text(rows: list[dict]) -> str:
    """'AS01: 42 / 780 chart custom veya SIS block kullanıyor' (chart adı yok). Veri yoksa ''."""
    return "; ".join(f"{r['label']}: {r['custom_charts']} / {r['charts']} chart custom veya SIS block kullanıyor"
                     for r in sorted(rows, key=lambda r: r["label"]) if r["charts"])


_SRC_RE = re.compile(r"s7asrcom/(s7cntref\.dbf|[^/]+/(?:s7contai|s7links)\.dbf)")


def collect_sources(src: Source, proj_dirs, skip=(), errors: list | None = None) -> list[dict]:
    """AS projelerinin `s7asrcom` kaynak container listesi (`parsers.s7sources`; yalnız DBF'ler, kaynak METNİ okunmaz / pakete girmez).
    Satır: {project_dir, containers, sources, stl, scl, inp, problems}. Hata istisna fırlatmaz: `errors` (rel, neden)."""
    import tempfile

    from .parsers.s7sources import TYPE_INP, TYPE_SCL, TYPE_STL, parse_sources
    out: list[dict] = []
    for pd, hits in sorted(_project_files(src, proj_dirs, _SRC_RE, skip).items()):
        if not any(m.group(1) == "s7cntref.dbf" for _r, m in hits):
            continue
        rel0 = next(r for r, m in hits if m.group(1) == "s7cntref.dbf")
        try:
            with tempfile.TemporaryDirectory(prefix="pcs7_src_") as tmp:
                root = Path(tmp) / "P"
                pairs = []
                for r, m in hits:
                    parts = m.group(1).split("/")                  # 's7cntref.dbf' | '<ID>/s7contai.dbf'
                    pairs.append((r, "s7asrcom/" + "/".join(parts[:-1] + [parts[-1].upper()])))
                _stage_files(src, pairs, root)
                inv = parse_sources(root)
        except Exception as ex:  # noqa: BLE001
            if errors is not None:
                errors.append((rel0, f"okunamadı ({type(ex).__name__}: {ex})"))
            continue
        if inv.error:
            if errors is not None:
                errors.append((rel0, inv.error))
            continue
        k = Counter()
        for c in inv.containers:
            for s in c.sources:
                k[s.type_code] += 1
        inv.path = rel0.rsplit("/", 1)[0]                  # geçici klasör yolu değil, backup içi yol
        out.append({"inv": inv, "project_dir": pd, "containers": len(inv.containers), "sources": inv.total_sources,
                    "stl": k[TYPE_STL], "scl": k[TYPE_SCL], "inp": k[TYPE_INP],
                    "problems": len(inv.problems) + sum(len(c.problems) for c in inv.containers)})
    return out


def sources_text(rows: list[dict]) -> str:
    """'12 source (STL 9 · SCL 3)' (proje toplamı); source yoksa ''."""
    n = sum(r["sources"] for r in rows)
    if not n:
        return ""
    stl, scl, inp = (sum(r[k] for r in rows) for k in ("stl", "scl", "inp"))
    parts = [f"STL {stl}", f"SCL {scl}"] + ([f"SCL compile control {inp}"] if inp else [])
    return f"{n} source ({' · '.join(parts)})"


def _chart_data_folders(an: Analysis) -> list:
    """(proje klasörü, AS etiketi, station adı, S7 program adı, SUBBLK.DBF rel): dolu AS block klasörleri."""
    out = []
    for b in an.as_folders:
        if not b.counts:
            continue
        link = an.blockmap.for_folder(b.info.path) if getattr(an, "blockmap", None) else None
        out.append((_project_dir(b.info), b.as_label, link.station_name if link else "", link.program_name if link else "", b.info.dbf))
    return out


def _read_errors(an: Analysis, module: str, errors: list, what: str) -> None:
    """Okuma hataları: paket manifestinde listeli ama içeriği pakette olmayan dosya uyarı değil, yalnız unknown.log (eksik veri);
    diğerleri uyarı + unknown.log."""
    for rel, why in errors:
        if "pakette içerik yok" in why:
            an.unknown.add(module, rel, f"{what}: içerik pakette yok (paket manifestinde listeli)", where="paket manifesti")
        else:
            _unk(an, module, rel, f"{what}: {why}")


def _analyze_chart_store(src: Source, d, an: Analysis) -> None:
    """`an.chart_store`: ES_LOC/<n>/ENV/DOTS02.DAT chart adı sayıları (CFC / SFC / '@' sistem; PH eşleşmesi). Düz attribute (rapor.json'a
    girmez; chart adı yok). `an.chart_paths` {proje: {chart adı: PH yolu}} yalnız envanter Excel'i içindir."""
    errors: list = []
    ph = getattr(an, "ph_objects", None) or {}
    rows, paths = collect_chart_stores(src, as_project_dirs(d), ph, errors=errors)
    _read_errors(an, "chart_store", errors, "chart deposu okunamadı")
    for r in rows:
        for p in r["problems"]:
            an.unknown.add("chart_store", r["env"], f"chart deposu iç kontrolü: {p}")
    an.chart_store_info = rows
    an.chart_store = [r["store"] for r in rows]           # list[cfc_charts.ChartStore] (report.source_cmt_lines sözleşmesi)
    an.chart_paths = paths


def _analyze_chart_custom(src: Source, d, an: Analysis) -> None:
    """`an.chart_custom`: AS başına custom / SIS block kullanan chart sayısı + chart listesi (chart adı yalnız envanter Excel'inde)."""
    folders = _chart_data_folders(an)
    if not folders:
        return
    errors: list = []
    an.chart_custom = collect_chart_custom(src, folders, getattr(an, "chart_paths", None), errors=errors)
    _read_errors(an, "chart_custom", errors, "chart başına block okunamadı")


def _analyze_sources(src: Source, d, an: Analysis) -> None:
    """`an.sources`: proje başına S7 source sayısı (STL / SCL). Kaynak metni okunmaz."""
    errors: list = []
    an.source_info = collect_sources(src, as_project_dirs(d), errors=errors)
    an.sources = [r["inv"] for r in an.source_info]       # list[s7sources.SourceInventory] (report.source_cmt_lines sözleşmesi)
    _read_errors(an, "s7asrcom", errors, "source listesi okunamadı")


def _analyze_block_sources(src: Source, an: Analysis) -> None:
    """`an.block_sources` (dahili): her custom block için COMPILED / SOURCE ayrımı, köken sınıfı, kullanım kanıtı
    (`parsers.source_trace`). Kaynak metni okunmaz; eşleme yalnız isim + tür uyumu ile (aksi halde 'eşleme okunamadı')."""
    from .parsers import source_trace as st
    from .parsers import subblk as sb
    libs = []
    for mb in master_data_folders(an):
        libs.append((_project_dir(mb.info), mb.info.owner_name, [("FB", n) for n, _l, _a in mb.fb_library.values()]))
    exports = st.export_artifacts(e.rel for e in src.entries)
    chart_nrs: dict = {}
    for r in getattr(an, "chart_custom", None) or []:
        for row in r.get("rows", []):
            for lab in row.get("blocks", []):
                m = re.match(r"(FB|FC)(\d+)", lab)
                if m:
                    chart_nrs.setdefault((r["project_dir"], r["label"]), set()).add((m.group(1), int(m.group(2))))
    out = []
    for b in an.as_folders:
        if not b.custom_blocks:
            continue
        pd = _project_dir(b.info)
        ctx = st.build_context(pd, b.info.path, getattr(an, "source_info", None), libs, an.mp_of, exports)
        charts = chart_nrs.get((pd, b.as_label), set())
        prot = set(b.protected)
        refs = []
        for x in b.custom_blocks:
            h = sb.BlockHeader(x.kind, x.number, x.family, x.name, x.version, x.author, x.lang)
            key = f"{x.kind}{x.number}"
            callers = len((b.callers if x.kind == "FB" else b.fc_callers).get(x.number, ()))
            refs.append(st.BlockRef(x.kind, x.number, x.name, x.author, x.lang, sb.origin_class(h, key in prot),
                                    key in prot, b.code_len.get(key), b.fb_instances.get(x.number, 0), callers,
                                    (x.kind, x.number) in charts, bool(b.multi_instances.get(key))))
        out += st.trace_blocks(refs, ctx, b.info.path, b.as_label)
    an.block_sources = out


def collect_loadprot(src: Source, proj_dirs, skip=(), errors: list | None = None) -> list[dict]:
    """AS projelerinin `ES_LOC/<n>/GEN/LOADPROT.LOG` dosyalarından yükleme (download / compile) zaman damgaları. Her başlık yolu
    (`proje\\station\\CPU\\S7 program\\Charts`) ayrı kayıt; bölüm başlığı tarihleri (ilk / son), hata anahtar sözcük sayısı.
    16 MB üstü kesilen log'da son bölüm eksik olabilir: tarih yazılmaz (`errors`'a düşer). Döner: [{project_dir, rel, station,
    cpu, program, first, last, sections, errors, warnings}]. Hata istisna fırlatmaz."""
    from .parsers.loadrefs import parse_loadprot
    projs, skipped = set(proj_dirs), set(skip)
    out: list[dict] = []
    for e in sorted(src.entries, key=lambda x: x.rel.lower()):
        if e.name.lower() != "loadprot.log":
            continue
        low = e.rel.lower()
        i = low.find("/es_loc/")
        if i < 0 or "/gen/" not in low[i:]:
            continue
        pd = e.rel[:i]
        if pd not in projs or pd in skipped:
            continue
        try:
            lp = parse_loadprot(src.materialize(e.rel))
        except Exception as ex:  # noqa: BLE001 - bozuk log analizi düşürmez
            if errors is not None:
                errors.append((e.rel, f"okunamadı ({type(ex).__name__}: {ex})"))
            continue
        if lp.error:
            if errors is not None:
                errors.append((e.rel, lp.error))
            continue
        if lp.truncated:
            if errors is not None:
                errors.append((e.rel, "16 MB üstü, son bölüm okunamadı: son yükleme tarihi yazılmadı"))
            continue
        groups: dict = {}
        for sec in lp.sections:
            parts = sec.path_parts
            if len(parts) < 5:               # proje\station\CPU\S7 program\Charts değil: ada göre eşlenemez
                continue
            groups.setdefault(tuple(parts[-4:-1]), []).append(sec)
        for (station, cpu, program), secs in groups.items():
            dates = [s.date_iso for s in secs if s.date_iso]
            if not dates:
                continue
            out.append({"project_dir": pd, "rel": e.rel, "station": station, "cpu": cpu, "program": program,
                        "first": min(dates), "last": max(dates), "sections": len(secs),
                        "errors": sum(s.errors for s in secs), "warnings": sum(s.warnings for s in secs)})
    return out


def loadprot_by_label(folders, items) -> dict:
    """AS etiketi -> {first, last, sections, errors, warnings, source}. folders: `chart_count_rows` ile aynı
    [(proje klasörü, AS etiketi, station adı, S7 program adı)]; eşleme `_lr_match` (station + program adı). Veri yoksa AS yazılmaz."""
    by_proj: dict = {}
    for pd, label, station, program in folders:
        unit = by_proj.setdefault(pd, {}).setdefault((station or label).casefold(), {"label": label, "progs": []})
        if len(label) < len(unit["label"]):
            unit["label"] = label
        unit["progs"].append((station or label, program or ""))
    out: dict = {}
    for pd, units in by_proj.items():
        for u in units.values():
            hit = {}
            for station, program in u["progs"]:
                for it in items:
                    if it["project_dir"] == pd and _lr_match(it, station, program):
                        hit[(it["rel"], it["station"], it["cpu"], it["program"])] = it
            if not hit:
                continue
            its = list(hit.values())
            cur = out.get(u["label"])
            row = {"first": min(i["first"] for i in its), "last": max(i["last"] for i in its),
                   "sections": sum(i["sections"] for i in its), "errors": sum(i["errors"] for i in its),
                   "warnings": sum(i["warnings"] for i in its), "source": sorted({i["rel"] for i in its})[0]}
            if cur:                                   # aynı etiket birden çok projede: aralığı birleştir
                row.update(first=min(row["first"], cur["first"]), last=max(row["last"], cur["last"]),
                           sections=row["sections"] + cur["sections"], errors=row["errors"] + cur["errors"],
                           warnings=row["warnings"] + cur["warnings"], source=cur["source"])
            out[u["label"]] = row
    return out


def loadprot_text(rows: dict) -> str:
    """'AS01: 2022-07-27; AS02: 2021-03-02' (yalnız tarih; saat log'ta yerel, saat dilimi yok)."""
    return "; ".join(f"{k}: {v['last'][:10]}" for k, v in sorted(rows.items()) if v.get("last"))


def _analyze_loadprot(src: Source, d, an: Analysis) -> None:
    """`an.loadprot`: AS başına ES'te son yükleme zamanı (LOADPROT.LOG). Bilgi: online AS ile karşılaştırma yapılmaz."""
    folders = []
    for b in an.as_folders:
        if not b.counts:
            continue
        link = an.blockmap.for_folder(b.info.path) if getattr(an, "blockmap", None) else None
        folders.append((_project_dir(b.info), b.as_label, link.station_name if link else "", link.program_name if link else ""))
    if not folders:
        return
    errors: list = []
    items = collect_loadprot(src, {f[0] for f in folders}, errors=errors)
    for rel, why in errors:
        _unk(an, "loadprot", rel, f"LOADPROT.LOG okunamadı: {why}")
    an.loadprot = loadprot_by_label(folders, items)


def _analyze_project_class(an: Analysis) -> None:
    """Proje standart sınıfı: sayılabilir ölçütler (eşikler PROJECT_CLASS_*). Plant hierarchy okunuyor (`an.plant_hierarchies`)
    ama ölçüt DEĞİL: mevcut bir eşik kuralı yok (kullanıcı kararı bekliyor), yalnız metrics'te bilgi."""
    from .checks import std_lib_name_hits
    from .parsers.subblk import CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS, CAT_UNKNOWN_AUTHOR
    folders = [b for b in an.as_folders if b.counts]
    if not folders:
        return
    reasons: list[str] = []
    confirmed = False
    prot = sum(len(b.protected) for b in folders)
    if prot:
        # b.protected = Siemens DIŞI şifreli block'lar (integratör + tanınmayan author); 'tanınmayan' denmez (integratör bilinebilir)
        reasons.append(f"know-how protected, Siemens dışı author'lu block: {prot}")
    cats = Counter(c.category for b in folders for c in b.custom_blocks)
    integ = cats[CAT_CUSTOM]
    non_siemens = integ + cats[CAT_UNKNOWN_AUTHOR] + cats[CAT_PROTECTED_NON_SIEMENS]
    if non_siemens:
        authors = sorted({c.author for b in folders for c in b.custom_blocks
                          if c.author and c.category in (CAT_CUSTOM, CAT_UNKNOWN_AUTHOR, CAT_PROTECTED_NON_SIEMENS)})
        reasons.append(f"Siemens dışı / tanınmayan author'lu FB: {non_siemens}" + (f" ({_fmt_few(authors)})" if authors else ""))
        confirmed = confirmed or integ > 0
    old = []
    if any("PCS 7 Lib V7.1" in b.features for b in folders):
        old.append("PCS 7 Library V7.1")
        confirmed = True
    # Custom (entegratör / tanınmayan author) block'ları hariç: integratörün kendi 'MOTOR' FB'si Standard Library değildir
    if any(std_lib_name_hits(b) for b in folders):       # checks ile aynı tanım (author tabanlı; V7.1 / V6.x / custom hariç)
        old.append("Standard Library")
    legacy = sorted({a for b in folders for libs in b.libraries.values() for a in libs
                     if re.match(r"^(DRIVER|COMM)(60|70)$", a, re.I)})
    if legacy:
        old.append("eski author (" + ", ".join(legacy) + ")")
    if old:
        reasons.append("eski library: " + ", ".join(old))
    addons = []
    if any("Modbus TCP / Siemens add-on" in b.features for b in folders):
        addons.append("Modbus TCP / Siemens add-on")
    if any("PCS 7 Industry Library" in b.libraries for b in folders):
        addons.append("PCS 7 Industry Library")
    if addons:
        reasons.append("add-on library: " + ", ".join(addons))
        confirmed = True
    custom_fb = custom_fb_count(an)          # tek tanım (pricing.fb_sets): yalnız Custom + Şifreli tanınmayan author, tekil
    total_fb = sum(b.counts.get("FB", 0) for b in folders)
    ratio = custom_fb / total_fb if total_fb else 0.0
    if custom_fb > PROJECT_CLASS_CUSTOM_COUNT or ratio > PROJECT_CLASS_CUSTOM_RATIO:
        reasons.append(f"custom FB {custom_fb} / {total_fb} (%{ratio * 100:.0f}); eşik: >%{PROJECT_CLASS_CUSTOM_RATIO * 100:.0f} "
                       f"veya >{PROJECT_CLASS_CUSTOM_COUNT}")
        confirmed = True
    an.project_class = ProjectClass(
        PROJECT_NONSTANDARD if reasons else PROJECT_STANDARD, reasons,
        {"custom_fb": custom_fb, "total_fb": total_fb, "ratio": round(ratio, 3), "protected_non_siemens": prot,
         "non_siemens_author_fb": non_siemens, "ratio_threshold": PROJECT_CLASS_CUSTOM_RATIO,
         "count_threshold": PROJECT_CLASS_CUSTOM_COUNT, "confirmed": confirmed,
         # Plant hierarchy: yalnız bilgi (eşik YOK; sınıfa katılmaz, docs/DECISIONS.md: eşik kullanıcı kararı bekliyor)
         "plant_hierarchy_nodes": sum(s.get("nodes", 0) for s in (getattr(an, "plant_hierarchies", None) or {}).values())})


def author_version_confirmed(author: str) -> str:
    """PCS 7 sürümü için kullanılabilir author sürümü: 'AdvLib91' -> 'V9.1', 'AdvLb100' / 'DRIVR100' -> 'V10.0'
    (3 haneli kodlar kullanıcı teyitli, 2026-12-10: APL V10 / Basis Library V10)."""
    m = _VERSIONED_AUTHOR.match(author.strip())
    return author_version(author) if m else ""


# ---------------------------------------------------------------------------
# Master data library (.s7l) <-> AS block klasörü karşılaştırması (LIB_MASTERDATA_DIFF)
# ---------------------------------------------------------------------------

@dataclass
class MasterDataDiff:
    """Bir AS block klasörünün master data library (.s7l projeleri) ile block tipi / sürüm farkı. Yalnız backup'taki
    SUBBLK header'ları (isim + author) kullanılır; sürüm = author kodunun sürümü (`author_version`)."""
    as_label: str
    master: str                                     # karşılaştırılan library proje / klasör adları
    compared: int = 0                               # iki tarafta da bulunan FB tipi sayısı
    version_diff: list = field(default_factory=list)   # [(FB adı, master author'ları, AS author'u)]
    as_only: list = field(default_factory=list)        # [(FB adı, AS author'u)]: APL / Basis block'u, master data'da yok
    source: str = ""                                # AS block klasörü (SUBBLK.DBF yolu)

    @property
    def differs(self) -> bool:
        return bool(self.version_diff or self.as_only)


def _classify_author(author: str) -> str:
    from .parsers.subblk import classify_author
    return classify_author(author)


def master_data_folders(an: Analysis) -> list:
    """Master data olarak kullanılan library (.s7l) projelerinin okunmuş block klasörleri."""
    return [b for b in an.block_folders if b.info.is_library and b.counts]


def author_label(author: str) -> str:
    """'AdvLib91' -> 'AdvLib91 (V9.1)'; sürüm taşımayan author aynen."""
    v = author_version(author or "")
    return f"{author} ({v})" if v else (author or "-")


def _fb_name_authors(b) -> dict:
    """{FB adı (BÜYÜK HARF): (ad, {author})}: yalnız header'ı ve author'u olan FB'ler."""
    out: dict = {}
    for _nr, (name, _lib, author) in (getattr(b, "fb_library", None) or {}).items():
        a = (author or "").strip()
        if name and a:
            out.setdefault(name.upper(), (name, set()))[1].add(a)
    return out


def masterdata_diff(an: Analysis) -> list[MasterDataDiff]:
    """Her AS block klasörü için master data farkı. Master data (.s7l) okunamadıysa veya AS klasörü yoksa boş liste.
    Sürüm farkı: aynı FB adı, farklı author (library sürümü). AS'te olup master data'da olmayan: yalnız APL / Basis Library
    block'ları (custom / header'sız block'lar master data'da beklenmez; ES_MAP üretilmiş block'lar da değil)."""
    masters = master_data_folders(an)
    if not masters:
        return []
    m_fb: dict = {}
    m_names: set = set()
    for mb in masters:
        for key, (name, auths) in _fb_name_authors(mb).items():
            m_fb.setdefault(key, (name, set()))[1].update(auths)
        m_names |= {n.upper() for n in mb.block_names}
    label = ", ".join(sorted({mb.info.owner_name for mb in masters}))
    out = []
    for b in an.as_folders:
        if not b.counts:
            continue
        d = MasterDataDiff(b.as_label, label, source=b.info.dbf)
        for key, (name, auths) in sorted(_fb_name_authors(b).items()):
            mine = {a.upper() for a in auths}
            if key in m_fb:
                d.compared += 1
                theirs = {a.upper() for a in m_fb[key][1]}
                if not mine <= theirs:
                    d.version_diff.append((name, sorted(m_fb[key][1]), sorted(a for a in auths if a.upper() not in theirs)[0]))
            elif key not in m_names:
                a = sorted(auths)[0]
                if _classify_author(a) in ("APL", "Basis Library"):
                    d.as_only.append((name, a))
        out.append(d)
    return out


def _versions(an: Analysis) -> None:
    """Versiyon kaynakları: WinCC build (en güvenilir), APL author çoğunluğu, STEP 7 USED_S7_VERSIONS."""
    cands: list[tuple[str, str, bool]] = []      # (aile, kaynak türü, doğrulanmış)
    have_cfg = False
    for st in an.stations:
        tok = re.match(r"(\d+)\.(\d+)\.(\d+)", st.used_s7_versions or "")
        if not tok:
            continue
        have_cfg = have_cfg or st.kind == "cfg"
        key = ".".join(tok.groups())
        sp = f" SP{tok.group(3)}" if tok.group(3) != "0" else ""
        fam = STEP7_TO_PCS7.get(key)
        an.versions.append(VersionInfo(f"STEP 7 ({st.name})", f"V{tok.group(1)}.{tok.group(2)}{sp}"
                                       + (f" -> PCS 7 {fam} ailesi ile uyumlu" if fam else ""),
                                       st.source,      # .cfg export'tan okunan USED_S7_VERSIONS kesin; .s7h taraması değil
                                       Confidence.HIGH.value if st.kind == "cfg" else Confidence.LOW.value))
        if fam:
            cands.append((fam, "STEP 7", False))
    # .cfg (USED_S7_VERSIONS) yoksa / okunamadıysa: station kaydındaki STEP 7 sürümü (s7hstatx/HATTRME1 memo 111853,
    # dahili düşük güven). Aynı basamakta aday, ama tek başına / yalnız bununla "iki kaynak" yüksek güven vermez.
    s7_fallback_only = False
    try:
        from .blockmap import step7_fallback_versions
        fb_vers = step7_fallback_versions(an.blockmap, have_cfg)
    except Exception as e:                        # sürüm tespiti bu kaynak yüzünden çökmez
        fb_vers = []
        an.warnings.append(f"STEP 7 sürümü (station kaydından) okunamadı: {e}")
    if fb_vers:
        src_files = sorted({i.source for i in an.blockmap.station_step7.values() if i.versions})
        fb_src = src_files[0] if len(src_files) == 1 else f"{src_files[0]} (+{len(src_files) - 1} dosya)"
        s7_fallback_only = not any(c[1] == "STEP 7" for c in cands)
        for key in fb_vers:
            a, b, c = key.split(".")
            sp = f" SP{c}" if c != "0" else ""
            fam = STEP7_TO_PCS7.get(key)
            an.versions.append(VersionInfo("STEP 7 sürümü (station kaydından)", f"V{a}.{b}{sp}"
                                           + (f" -> PCS 7 {fam} ailesi ile uyumlu" if fam else ""),
                                           fb_src, Confidence.LOW.value))
            if fam:
                cands.append((fam, "STEP 7", False))
    seen = set()
    for op in an.os_projects:
        b = op.info.wincc_build
        if not b or b in seen or op.role == "library":
            continue
        seen.add(b)
        wn, fam, ok = wincc_family(b)
        others = [x for x in op.info.build_candidates if x != b]
        if b.endswith(".00.00"):
            # 'Vxx.00.00.00' .mcp format sürümü de olabilir (proje B: V08.00.00.00 + gerçek build V07.03.20.04;
            # proje C: sadece V08.00.00.00 ama block'lar APL V9.1) -> PCS 7 ailesi için kullanılmaz.
            an.versions.append(VersionInfo("WinCC", f"build tespit edilemedi: .mcp'de sadece '{b}' (format dizisi "
                                           f"olabilir; {wn} kesin değil)", f"{op.info.path}/{op.info.mcp}",
                                           Confidence.LOW.value))
            continue
        an.versions.append(VersionInfo("WinCC", f"{wn} (build {b})" + (f" -> PCS 7 {fam}" if fam else "")
                                       + (f"; .mcp'deki diğer diziler: {', '.join(others)}" if others else ""),
                                       f"{op.info.path}/{op.info.mcp}", Confidence.HIGH.value if ok else Confidence.LOW.value))
        if fam:
            cands.append((fam, "WinCC", ok))
    libs = Counter()
    apl_fams, basis_fams = Counter(), Counter()
    lib_all: dict = {"APL": Counter(), "Basis Library": Counter()}   # sürüm -> block (teyitsiz V10 kodu dahil), library projesi hariç
    as_ids = {id(b) for b in an.block_folders if not getattr(getattr(b, "info", None), "is_library", False)}
    for bfr in an.block_folders:
        for lib in ("APL", "Basis Library", "S7 F Systems Failsafe Blocks"):
            for a, n in bfr.libraries.get(lib, {}).items():
                av = author_version(a)
                # 3 haneli author (AdvLb100 / DRIVR100) PCS 7 sürümü değil: ham kod, 'author kodu' biçiminde
                label = av if not av or author_version_confirmed(a) else f"{a} ({lib} {av} author kodu)"
                libs[(lib, label or a, bfr.as_label)] += n
                if id(bfr) not in as_ids:
                    continue                    # library projesi (.s7l / master data) proje sürümünü göstermez
                if lib in lib_all:
                    lib_all[lib][av or a] += n
                if lib == "APL" and author_version_confirmed(a):
                    apl_fams[author_version_confirmed(a)] += n
                elif lib == "Basis Library" and author_version_confirmed(a):
                    basis_fams[author_version_confirmed(a)] += n
    # Sürüm adayı yalnız library'de en çok block'u olan sürüm teyitliyse: en çok block teyitsiz V10 kodundaysa
    # (DRIVR100 ×18 yanında DRIVER71 ×2) eski sürümden kalmış birkaç block projenin sürümünü göstermez.
    apl_fams = apl_fams if _top_confirmed(lib_all["APL"], apl_fams) else Counter()
    basis_fams = basis_fams if _top_confirmed(lib_all["Basis Library"], basis_fams) else Counter()
    per_lib = defaultdict(lambda: defaultdict(list))
    for (lib, v, asl), n in libs.items():
        per_lib[lib][v].append(asl)
    for lib, vs in per_lib.items():
        val = "; ".join(f"{v} ({', '.join(sorted(set(a)))})" for v, a in sorted(
            vs.items(), key=lambda x: ([int(t) for t in re.findall(r"\d+", x[0])], x[0])))
        an.versions.append(VersionInfo(lib, val, "block header author (SUBBLK.DBF)"))
    lib_fam = (apl_fams.most_common(1)[0][0] if apl_fams          # APL yoksa Basis Library author'ı aynı öncelikte
               else basis_fams.most_common(1)[0][0] if basis_fams else None)
    # V10 library block'ları V10'dan eski bir projeye kopyalanmış olabilir (iki gerçek projede WinCC 7.3 yanında AdvLb100):
    # WinCC / STEP 7 V10'dan eski gösteriyorsa library proje sürümünü belirlemez (açık konu aşağıda).
    if lib_fam and not (lib_fam.startswith("V10") and any(not f.startswith("V10") for f, _k, _o in cands)):
        cands.append((lib_fam, "APL", False))

    # Öncelik (kullanıcı, 2026-12-09): WinCC sürümü PCS 7 sürümünü göstermeyebilir (Update Collection / yalnız WinCC
    # yükseltilmiş). AS library author'ı (APL / Basis, projenin derlendiği library) > STEP 7 (HW export) > WinCC.
    order = sorted(cands, key=lambda c: (0 if c[1] == "APL" else 1 if c[1] == "STEP 7" else 2 if c[2] else 3))
    an.pcs7_family = order[0][0] if order else None
    an.pcs7_family_source = ("library" if order[0][1] == "APL" else order[0][1]) if order else ""
    fams = {c[0] for c in cands}
    # 3 haneli (V10.x) library author'ı sürüm adayı sayılmaz (teyitsiz kod); ama bulunan aile V10 değilse bu çelişki
    # kullanıcıya söylenir: proje kısmen V10'a geçmiş ya da V10 library block'ları kopyalanmış olabilir.
    v10 = sorted({a for bfr in an.block_folders for lib in ("APL", "Basis Library")
                  for a in bfr.libraries.get(lib, {}) if (author_version(a) or "").startswith("V10")})
    if v10 and an.pcs7_family and not an.pcs7_family.startswith("V10"):
        an.open_items.append(f"AS block klasöründe V10 library block'ları var ({', '.join(v10)}) ama proje "
                             f"sürümü {an.pcs7_family} görünüyor: projenin kısmen V10'a taşınıp taşınmadığını ya da "
                             "block'ların V10 library'den kopyalanıp kopyalanmadığını müşteriden öğren")
    sw_fam = _installed_versions(an)
    if len(fams) > 1:
        an.open_items.append("Versiyon kaynakları farklı: " + ", ".join(f"{'library' if k == 'APL' else k}: {f}"
                                                                    for f, k, _ in cands)
                             + f" -> '{an.pcs7_family}' esas alındı (WinCC Update Collection ile ya da ayrı yükseltilmiş "
                               "olabilir); kurulu PCS 7 sürümünü Installed Software / License Information'dan al")
    # yüksek güven: en az iki farklı kaynak türü aynı aileyi gösteriyor (tek kaynak = teyit)
    kinds = {k for _f, k, _ in cands if not (k == "STEP 7" and s7_fallback_only)}    # station kaydı tek başına teyit sayılmaz
    an.pcs7_family_confidence = (Confidence.HIGH.value if len(fams) == 1 and len(kinds) > 1
                                 else Confidence.LOW.value)
    if sw_fam:
        # Installed Software export'u KESİN kaynak: diğer kaynaklarla çelişirse açık konu, sürüm export'tan
        if fams and fams != {sw_fam[0]}:
            an.open_items.append("Installed Software export'undaki PCS 7 sürümü (" + sw_fam[1] + ") backup'tan çıkan sürüm "
                                 "işaretleriyle (" + ", ".join(sorted(fams)) + ") çelişiyor; export esas alındı.")
        an.pcs7_family, an.pcs7_family_confidence = sw_fam[0], Confidence.HIGH.value
        an.pcs7_family_source = "Installed Software"


def _top_confirmed(all_versions: Counter, confirmed: Counter) -> bool:
    """Library'de en çok block'u olan sürüm (teyitsiz kodlar dahil) teyitli bir sürüm mü (eşitlikte teyitli olan öne)."""
    if not confirmed or not all_versions:
        return False
    top = max(all_versions.values())
    return any(confirmed.get(v) == top for v, n in all_versions.items() if n == top)


def _installed_versions(an: Analysis) -> tuple[str, str] | None:
    """Installed Software export'undan STEP 7 / CFC / SFC / WinCC / PCS 7 sürüm satırları (KESİN kaynak); PCS 7 aile + etiket."""
    sw = an.installed_software
    if sw is None or not sw.items:
        return None
    src = sw.source_file
    multi = len(sw.hosts) > 1
    for cat, title in (("step7", "STEP 7"), ("cfc", "CFC"), ("sfc", "SFC")):
        by_label: dict[str, list[str]] = defaultdict(list)
        for i in sw.of(cat):
            by_label[i.label].append(i.host)
        for lbl, hosts in sorted(by_label.items()):
            an.versions.append(VersionInfo(f"{title} (kurulu)", lbl + (f" ({', '.join(hosts)})" if multi else ""), src))
    wv: dict[str, list[str]] = defaultdict(list)
    for h, lbl in sw.wincc_versions().items():
        wv[lbl].append(h)
    for lbl, hosts in sorted(wv.items()):
        an.versions.append(VersionInfo("WinCC (kurulu)", lbl + (f" ({', '.join(hosts)})" if multi else ""), src))
    pv = sw.pcs7_version()
    if pv:
        an.versions.append(VersionInfo("PCS 7 (kurulu)", pv[1], src))
    elif sw.pcs7_conflict():
        an.warnings.append("Installed Software: PCS 7 çekirdek paketleri farklı sürümlerde (" + sw.pcs7_conflict()
                           + "); PCS 7 sürümü belirlenmedi.")
    return pv


# ---------------------------------------------------------------------------
# Ana giriş
# ---------------------------------------------------------------------------

def _stage(an: Analysis, name: str, log, fn, *args) -> None:
    """Bir analiz bölümünü çalıştırır; hata olursa raporu durdurmaz, uyarı olarak yazar."""
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001 - gerçek backup'ta beklenmeyen format: diğer bölümler devam eder
        an.unknown.add("analiz", "-", f"{name} bölümü tamamlanamadı: {type(e).__name__}: {e}")
        an.warnings.append(f"{name} bölümü tamamlanamadı: {type(e).__name__}: {e}")
        log(f"UYARI: {name} bölümü tamamlanamadı ({e})")
        log(traceback.format_exc())


def analyze_source(src: Source, target: str = "V10.0SP2", released_csv: Path | None = None, log=None,
                   manual: ManualInputs | None = None, extra_exports: list[Path] | None = None) -> Analysis:
    log = log or (lambda msg: None)
    log("Keşif...")
    d = discover_source(src)
    an = Analysis(source=src.label, target=target, tool_version=__version__,
                  created=datetime.now().isoformat(timespec="minutes"), discovery=d, manual=manual or ManualInputs())
    an.os_details = {}      # düz attribute (rapor.json'a girmez): {OS proje yolu: OsDetail}; envanter yeniden okumaz
    # Düz attribute'lar (rapor.json'a girmez; chart adı yalnız envanter Excel'inde): chart deposu / custom block / source listesi
    an.ph_objects, an.chart_store, an.chart_store_info, an.chart_paths, an.chart_custom = {}, [], [], {}, []
    an.sources, an.source_info = [], []
    an.cfc_exports, an.cfc_hwc, an.sct_overview, an.cfc_chart_cross = [], [], [], []   # düz attribute'lar (dahili; export yoksa boş = 'export yok')
    an.block_sources = []     # düz attribute (dahili): parsers.source_trace.BlockSource listesi (custom block kaynak izi)
    an.warnings += d.warnings
    an.warnings += an.manual.load_warnings
    _stage(an, "Farklı tarihli backup'lar", log, _analyze_backups, src, d, an)
    try:
        d = _without_stale_copies(d, an)
    except Exception as e:  # noqa: BLE001
        an.warnings.append(f"Eski kopyalar ayıklanamadı: {e}")

    def _bm():
        from .blockmap import resolve
        pdirs = sorted({p.rsplit("/", 1)[0] if "/" in p else "" for p in d.projects + d.libraries})
        an.blockmap = resolve(src, pdirs)
        for u in an.blockmap.unknown:
            parts = [x.strip() for x in u.split("|", 2)]
            an.unknown.add("blockmap", parts[1] if len(parts) > 2 else "-", parts[-1])
        an.warnings += [f"Block↔AS zinciri: {u}" for u in an.blockmap.unknown]
    _stage(an, "Block klasörü ↔ AS ID zinciri", log, _bm)
    log("HW Config...")
    _stage(an, "HW Config", log, _analyze_stations, src, d, an, log)
    _stage(an, "Released Modules", log, _analyze_released, an, released_csv)

    log("Block klasörleri...")
    for i, info in enumerate(d.block_folders, 1):
        log(f"[{i}/{len(d.block_folders)}] {info.path} ({info.n_records} kayıt)")
        try:
            bfr = _analyze_block_folder(src, info, log)
        except Exception as e:  # noqa: BLE001
            bfr = BlockFolderResult(info=info, as_label=info.label, mapping="-",
                                    mapping_confidence=Confidence.LOW.value, error=f"{e}")
            if _not_in_package(e):           # paket (--collect) manifestinde listeli, içerik pakette yok: hata değil, eksik veri
                msg = "SUBBLK.DBF içeriği pakette yok (paket manifestinde listeli): bu klasörün block / instance sayıları yok"
                _unk(an, "blocks", info.dbf, msg, where="paket manifesti")
            else:
                _unk(an, "blocks", info.dbf, f"block klasörü okunamadı ({type(e).__name__}: {e})")
            if not isinstance(e, (OSError, ValueError)):     # beklenen okuma hatalarında traceback gürültü
                log(traceback.format_exc())
        if bfr.dbt_missing_in_package:
            msg = ("SUBBLK.DBT içeriği pakette yok (paket manifestinde listeli): instance eşlemesi yapılmadı; "
                   "instance'sız block bulgusu üretilmez")
            _unk(an, "blocks", info.dbt, msg, where="paket manifesti")
        if bfr.bad_records:
            _unk(an, "blocks", info.dbf, f"{bfr.bad_records} SUBBLK kaydı okunamadı (atlandı)", where="BLKNUMBER")
        if getattr(bfr, "truncated_records", 0):     # kesik dosya: sayılar eksik, sessiz geçilmez (uyarı + unknown.log)
            msg = (f"SUBBLK.DBF kesik, header'daki {bfr.truncated_records} kayıt dosyada yok; "
                   "bu klasörün block / instance sayıları eksik")
            _unk(an, "blocks", info.dbf, msg, where="SUBBLK.DBF")
        record_instance_issues(bfr, an.unknown, info.dbt or info.dbf)   # neden başına bir satır (+ DBT anomalileri)
        if bfr.other_types:
            an.unknown.add("blocks", info.dbf, "tanınmayan SUBBLKTYP alt kayıtları (sayılmadı): " + ", ".join(
                f"{c}×{n}" for c, n in sorted(bfr.other_types.items())), where="SUBBLKTYP")
        an.block_folders.append(bfr)

    log("Symbol table'lar...")
    symtabs: list = []
    _stage(an, "Symbol table", log, lambda: symtabs.extend(_symbol_tables(src, d, an)))
    _stage(an, "Block klasörü ↔ AS eşlemesi", log, _map_block_folders, an, symtabs)
    _stage(an, "AS etiketleri", log, _dedupe_as_labels, an)
    _stage(an, "AS sınıflandırması", log, _classify_as_kind, src, an)
    _stage(an, "XUTILS çağrı ağacı", log, _analyze_xutils, src, d, an, log)

    log("OS projeleri...")
    _stage(an, "OS projeleri", log, _analyze_os, src, d, an)
    log("WinCC export'ları...")
    _stage(an, "WinCC export", log, _analyze_wincc_exports, src, d, an, list(extra_exports or []), log)
    _stage(an, "WinCC bağlantıları (.mdf)", log, _analyze_wincc_conn, src, d, an)
    _stage(an, "WinCC tablo sayıları (.mdf)", log, _analyze_wincc_mdf, src, d, an)
    _stage(an, "WinCC alarm / archive tabloları (.mdf)", log, _analyze_wincc_alg, src, d, an)
    _stage(an, "WinCC script'leri / opsiyonlar", log, _analyze_wincc_scripts, src, d, an)
    _stage(an, "Logic Matrix kullanımı", log, _lm_status, an)
    _stage(an, "Diagnostics (SQL / WinCC / event log)", log, _analyze_diag, src, an, log)
    _stage(an, "Kurulu yazılım / lisans export'ları", log, _analyze_software, src, d, an)
    _stage(an, "PO sayımı", log, _analyze_po, src, an)
    _stage(an, "NetPro bağlantıları", log, _analyze_netpro, src, d, an)
    _stage(an, "AS-AS haberleşme parametreleri", log, _analyze_comm, src, d, an, log)
    _stage(an, "OPC kullanım kanıtı", log, _derive_opc, an)
    _stage(an, "OS rol kanıtı (NetPro PC station)", log, _apply_role_evidence, an)
    _stage(an, "OS rol uzlaştırma", log, _reconcile_roles, an)
    _stage(an, "Versiyon tespiti", log, _versions, an)
    _stage(an, "Gerekli setup / add-on", log, _analyze_required_setups, an)
    _stage(an, "Plant Hierarchy (AMDBase.db)", log, _analyze_plant_hierarchy, src, d, an)
    _stage(an, "Chart sayımı (PH + LOADREFS)", log, _analyze_chart_counts, src, d, an)
    _stage(an, "ES son yükleme (LOADPROT)", log, _analyze_loadprot, src, d, an)
    _stage(an, "CFC export / SCT (PS, B, CFC_HWC, MP_Overview)", log, _analyze_cfc_sct, src, d, an)
    _stage(an, "Chart deposu (DOTS02)", log, _analyze_chart_store, src, d, an)
    _stage(an, "Chart başına custom block", log, _analyze_chart_custom, src, d, an)
    _stage(an, "S7 source listesi (s7asrcom)", log, _analyze_sources, src, d, an)
    _stage(an, "Block kaynak izi", log, _analyze_block_sources, src, an)
    log("OS detayı (picture / bağlantı / dil / script)...")
    _stage(an, "OS detayı", log, _analyze_os_details, src, d, an)
    _stage(an, "Proje standart sınıfı", log, _analyze_project_class, an)

    log("Kontroller...")
    from .checks import run_checks
    _stage(an, "Kontroller", log, run_checks, an)
    _stage(an, "Açık konular", log, _open_items, an)
    return an


def _open_items(an: Analysis) -> None:
    items = an.open_items
    # Block klasörü ↔ AS eşlemesi ve OS rolü belirsizlikleri `confirm.collect` içinde (burada tekrarlanmaz)
    if an.missing_os_projects:
        items.append("PC station listesinde olup wincproj klasörü bulunmayan OS: " + ", ".join(an.missing_os_projects))
    if an.extra_os_projects:
        items.append("wincproj'u olup PC station listesinde olmayan OS projesi: " + ", ".join(an.extra_os_projects))
    missing_x = [n for n, v in (("Installed Software export'u", an.installed_software), ("ALM export'u", an.alm_licenses))
                 if v is None or (n.startswith("Installed") and not getattr(v, "items", True))]
    if missing_x:
        items.append(" / ".join(f"{n} verilmedi" for n in missing_x) + ": kurulu STEP 7 / CFC / SFC / WinCC / PCS 7 sürümü ve "
                     "mevcut lisanslar müşteriden istenmeli (SIMATIC Installed Software Information, ALM License keys)")
    nomap = [s.name for s in an.stations if s.project == "-"]
    if nomap:
        items.append("Projeye eşlenemeyen HW Config export'ları: " + ", ".join(nomap))
    if not an.stations and not an.hw_tree:      # HW hiç okunamadıysa; hOmSave7 okunduysa madde yok
        items.append("HW Config export'u (.cfg) alınmalı: HW Config → Station → Export (F Configuration Pack kurulu PC'den)")
    if any(b.counts and not b.memo_available for b in an.block_folders):
        items.append("Bazı block klasörlerinde SUBBLK.DBT yok: instance sayıları eksik")


def analyze(path: Path, target: str = "V10.0SP2", released_csv: Path | None = None, log=None,
            manual: ManualInputs | None = None, extra_exports: list[Path] | None = None) -> Analysis:
    with open_source(path, log) as src:
        return analyze_source(src, target, released_csv, log, manual, extra_exports)
