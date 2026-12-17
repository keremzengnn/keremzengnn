"""Lisans upgrade paketleri: hangi PCS 7 ailesinden V10.0'a hangi adımlarla, hangi paketlerle.

Kaynak: `data/license_upgrades_V10.0.csv` (Katalog ST PCS 7 2024, Update/upgrade packages, `tools/extract_license_upgrades.py`).
Fiyat / maliyet yok. V9.x -> V10.0 paketleri SP2 için de geçerlidir (kullanıcı bilgisi). Zincir kuralları `analyze.staged_path_from` ile uyumlu; ara adım / halef tahmini yapılmaz.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "license_upgrades_V10.0.csv"
CATALOG_SOURCE = "Katalog ST PCS 7 (2024), Update/upgrade packages"
UNSUPPORTED_NOTE = ("Katalogda bu paket yok / belgelenmiş geçiş yolu yok: lisans yolunu Siemens ile teyit et "
                    "(ara adım veya halef paket eklenmedi).")


# MLFB son kısmı (son 4 karakter: '-0YH5' -> '0YH5') -> teslim / lisans tipi. YALNIZ Katalog ST PCS 7 (2024) ürün satırlarında
# açıkça yazan ifadeler; katalog sonek kodlarını genel olarak tanımlamaz (ilk iki karakter '0Y' / '2Y' farkını da açıklamaz).
# Ortak kural (katalogda ürün satırlarında tutarlı): son rakam 0 = "single license for 1 installation" (Redundancy: 2 installations),
# 5 = "floating license for 1 user". Media package durumu ("With / Without SIMATIC PCS 7 Software Media Package") ürün satırında yazar.
DELIVERY: dict[str, str] = {
    "0YA0": "Goods delivery, license key USB + Certificate of License, SW Media Package ile; single license 1 installation (s. 5/9, 3/13)",
    "0YA5": "Goods delivery, SW Media Package ile; floating license 1 user (s. 3/13)",
    "0YB5": "Goods delivery, SW Media Package olmadan; floating license 1 user (s. 5/10, 3/13)",
    "0YH0": "Online delivery (license key download + online Certificate of License, SW Media Package ile); single license 1 installation (s. 5/9)",
    "0YH5": "Online delivery; floating license 1 user (s. 3/13, 5/10; media package durumu ürün satırında yazar)",
    "0YE0": "Upgrade package, goods delivery, SW Media Package ile; single license 1 installation (s. 16/5, 16/6)",
    "0YK0": "Upgrade package, online delivery; single license 1 installation (s. 16/5, 16/6)",
    "0YE5": "Upgrade package, goods delivery; floating license 1 user (s. 16/3)",
    "0YK5": "Upgrade package, online delivery; floating license 1 user (s. 16/3, 16/6)",
    "0YF0": "Upgrade package, goods delivery, SW Media Package olmadan; single license (s. 16/6, 16/8)",
    "0YF5": "Upgrade package, goods delivery, SW Media Package olmadan; floating license 1 user (s. 16/6)",
    "2YA0": "Goods delivery, SW Media Package ile (OS Redundancy); single license 2 installations (s. 5/16)",
    "2YB0": "Goods delivery, SW Media Package olmadan; single license 1 installation (s. 5/20, 6/7)",
    "2YH0": "Online delivery; single license (s. 5/16, 5/20, 6/7; media package durumu ürün satırında yazar)",
    "2YB5": "Goods delivery, SW Media Package olmadan; floating license 1 user (s. 5/11, 7/12)",
    "2YH5": "Online delivery; floating license 1 user (s. 5/11, 7/12)",
    "2YE0": "Upgrade / PH-IS upgrade package, goods delivery, SW Media Package olmadan (s. 16/7)",
    "2YK0": "Upgrade / PH-IS upgrade package, online delivery (s. 16/7)",
    "2YD0": "ConversionPack, goods delivery, SW Media Package olmadan (s. 5/17)",
    "2YJ0": "ConversionPack, online delivery (s. 5/17)",
    "0YB0": "Goods delivery, SW Media Package olmadan; single license 1 installation (s. 7/18)",
    "1YJ0": "ConversionPack (Single Station Redundancy -> Server Redundancy), online delivery; katalogda '-1YJ0' yazıyor (s. 5/17)",
    "2YC0": "ConversionPack (Single Station Redundancy -> Server Redundancy), goods delivery (s. 5/17)",
    "2CA0": "ASIA license key (USB), OS Redundancy; single license 2 installations (s. 5/16)",
    "2YA5": "Goods delivery (Version Cross Manager / Version Trail; TIA Engineering Toolset CD ile); floating license 1 user (s. 3/16, 3/17)",
    "2YE5": "Upgrade package (Version Cross Manager / Version Trail), goods delivery; floating license 1 user (s. 3/16, 3/17)",
    "2YK5": "Upgrade package (Version Cross Manager / Version Trail), online delivery; floating license 1 user (s. 3/16, 3/17)",
    "0YD0": "ConversionPack (OS Single Station -> Server), goods delivery (s. 5/10)",
    "0YJ0": "ConversionPack (OS Single Station -> Server), online delivery (s. 5/10)",
    "0XB0": "Volume license (OS PO), goods delivery, license key USB; single license 1 installation (s. 5/9)",
    "0XH0": "Volume license (OS PO), online delivery; single license 1 installation (s. 5/9)",
    "0XB5": "Volume license (AS RT PO), goods delivery; floating license 1 user (s. 13/17)",
    "0XH5": "Volume license (AS RT PO), online delivery; floating license 1 user (s. 13/17)",
    "0XE0": "CPU 410 Expansion Pack, goods delivery (s. 13/16)",
    "0XK0": "CPU 410 Expansion Pack, online delivery (s. 13/16)",
    "0CA0": "ASIA license key (USB), ASIA Software Media Package ile; single license (s. 5/9, 3/13)",
    "0CA5": "ASIA license key (USB), ASIA Software Media Package ile; floating license 1 user (s. 3/13)",
    "0CB5": "ASIA license key (USB), SW Media Package olmadan; floating license 1 user (s. 5/10)",
    "0CE0": "ASIA upgrade package, goods delivery (s. 16/5, 16/6)",
    "0CE5": "ASIA upgrade package, goods delivery; floating license (s. 16/3)",
    "0CF5": "ASIA upgrade package (OS Client / SFC Visu), goods delivery; floating license (s. 16/6)",
    "6CA0": "SN ASIA (SOFTNET-REDCONNECT dahil), ASIA ürünü (s. 3/13, 5/9)",
    "6CE0": "SN ASIA upgrade package (SOFTNET-REDCONNECT dahil), goods delivery (s. 16/3, 16/5)",
    "0YT8": "Software Media Package, goods delivery (USB / DVD + Certificate of License) (s. 1/3, 7/13)",
    "0YG8": "Software Media Package, online delivery (software download + online Certificate of License) (s. 1/3, 7/13)",
    "0AA0": "SIMATIC NET yazılımı (V18), goods delivery: DVD + license key USB (s. 5/17, 5/18)",
    "0AK0": "SIMATIC NET yazılımı (V18), online delivery: software + license key download (s. 5/17, 5/18)",
    "0AC0": "SIMATIC NET REDCONNECT PowerPack, goods delivery: license key USB (s. 5/18)",
    "0AK1": "SIMATIC NET REDCONNECT PowerPack, online delivery: license key download (s. 5/18)",
}


def delivery_text(mlfb: str) -> str:
    """MLFB sonekinin katalogdaki teslim / lisans tipi karşılığı; sözlükte yoksa ''. (Tahmin yok.)"""
    suffix = (mlfb or "").replace(" ", "").upper().rsplit("-", 1)[-1]
    return DELIVERY.get(suffix, "") if len(suffix) == 4 else ""


@dataclass(frozen=True)
class Step:
    from_v: str
    to_v: str
    source: str = CATALOG_SOURCE


@dataclass(frozen=True)
class Row:
    from_version: str
    to_version: str
    package: str
    station_type: str
    delivery: str
    mlfb: str
    catalog_page: str
    source: str


@dataclass
class QuoteLine:
    step: Step
    package: str
    station_type: str
    qty: int | None                      # None = sayı bilinmiyor (tahmin yok)
    mlfbs: dict[str, str] = field(default_factory=dict)   # teslim tipi -> MLFB
    page: str = ""


# station_type -> counts anahtarı
COUNT_KEYS = {
    "Engineering AS/OS": "es", "OS Single Station": "os_single", "OS Server": "os_server",
    "OS Client / SFC Visualization": "os_client", "Web Server": "web", "PH / IS": "ph_is",
    "Maintenance Station": "maintenance", "BATCH Server": "batch_server", "BATCH Client": "batch_client",
    "Route Control": "route_control", "Route Control Center": "route_control_center",
    "Logic Matrix Viewer": "logic_matrix", "SIMATIC Logon": "logon",
}


def _parse(family: str | None) -> tuple[int, int] | None:
    if not family:
        return None
    m = re.match(r"\s*V(\d+)\.(\d+|x)", family)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)) if m.group(2).isdigit() else 0


def upgrade_chain(pcs7_family: str | None) -> list[Step]:
    """V8.x -> [V8.x->V9.1, V9.x->V10.0]; V9.0/V9.1 -> [V9.x->V10.0]; V10.x -> []; diğerleri (V7.1, V6.x, bilinmeyen) -> []
    (bu durumda `chain_note` açıklar)."""
    v = _parse(pcs7_family)
    if v is None:
        return []
    major = v[0]
    if major >= 10:
        return []
    if major == 9:
        return [Step("V9.x", "V10.0")]
    if major == 8:
        return [Step("V8.x", "V9.1"), Step("V9.x", "V10.0")]
    return []


def chain_note(pcs7_family: str | None) -> str:
    """Zincir boşsa neden: V10.x = adım yok; diğerleri = kapsam dışı / teyit gerek."""
    v = _parse(pcs7_family)
    if v is not None and v[0] >= 10:
        return "Zaten V10.x; lisans upgrade adımı yok."
    if upgrade_chain(pcs7_family):
        return ""
    return UNSUPPORTED_NOTE


def _chain_text(steps: list[Step]) -> str:
    return " → ".join([steps[0].from_v] + [s.to_v for s in steps]) if steps else "-"


def chain_text(pcs7_family: str | None) -> str:
    """Kademe zinciri metni ('V8.x → V9.1 → V10.0'; zincir yoksa '-'). Tek kaynak: LICENSES check'i ve lisans görünümü."""
    return _chain_text(upgrade_chain(pcs7_family))


@lru_cache(maxsize=1)
def _rows() -> tuple[Row, ...]:
    out: list[Row] = []
    if not DATA.exists():
        return ()
    with DATA.open(encoding="utf-8", newline="") as f:
        lines = (ln for ln in f if not ln.startswith("#"))
        for r in csv.DictReader(lines):
            out.append(Row(**{k: (r.get(k) or "") for k in Row.__dataclass_fields__}))
    return tuple(out)


def _from_match(step_from: str, row_from: str) -> bool:
    if step_from == row_from:
        return True
    # V8.x adımı: V8.2 gibi belirli sürüm satırlarını da kapsar
    return step_from.endswith(".x") and row_from.startswith(step_from[:-1])


def packages_for(step: Step, station_type: str | None = None) -> list[Row]:
    out = [r for r in _rows() if r.to_version == step.to_v and _from_match(step.from_v, r.from_version)]
    if station_type:
        out = [r for r in out if r.station_type == station_type]
    return out


MIN_PO_DATA = Path(__file__).parent / "data" / "min_po_by_memory.csv"


@lru_cache(maxsize=1)
def _min_po_table() -> dict[tuple[int, int], int]:
    """FAQ 38855207: {(code_mb, data_mb): minimum PO}. Dosya yoksa boş."""
    if not MIN_PO_DATA.exists():
        return {}
    with MIN_PO_DATA.open(encoding="utf-8", newline="") as f:
        return {(int(r["code_mb"]), int(r["data_mb"])): int(r["min_po"]) for r in csv.DictReader(f)}


def min_po_for_memory(code_mb: int, data_mb: int) -> int | None:
    """CPU 41x-5H load memory (code MB, data MB; 1..16) için FAQ 38855207 tablosundaki minimum PO; tabloda yoksa None (tahmin yok)."""
    return _min_po_table().get((int(code_mb), int(data_mb)))


def _vkey(v: str) -> tuple[int, int]:
    m = re.match(r"\s*V(\d+)\.(\d+|x)", v or "")
    return (int(m.group(1)), int(m.group(2)) if m.group(2).isdigit() else 0) if m else (0, 0)


def _step_rows(step: Step) -> list[Row]:
    """Kademe için katalog satırları. Bir istasyon tipinde tam kademe paketi yoksa (ör. PH / IS V8.x -> V9.1), aynı from_version'dan
    daha düşük bir to_version'a giden en yüksek katalog paketi kullanılır (V8.x -> V9.0; sonraki V9.x -> V10.0 paketi V9.0'ı kapsar).
    Hiçbiri yoksa o istasyon tipi için satır çıkmaz (adet / paket 'belirlenmedi'); MLFB uydurulmaz."""
    rows = packages_for(step)
    have = {r.station_type for r in rows}
    lower = [r for r in _rows() if _from_match(step.from_v, r.from_version) and _vkey(r.to_version) < _vkey(step.to_v)
             and r.station_type not in have]
    best: dict[str, tuple[int, int]] = {}
    for r in lower:
        best[r.station_type] = max(best.get(r.station_type, (0, 0)), _vkey(r.to_version))
    return rows + [r for r in lower if _vkey(r.to_version) == best[r.station_type]]


def _count_key(row: Row) -> str:
    if row.station_type == "PH / IS" and row.package.startswith("SIMATIC PCS 7 IS "):
        return "is_only"
    return COUNT_KEYS.get(row.station_type, "")


def quote_lines(chain: list[Step], counts: dict[str, int | None] | None = None) -> list[QuoteLine]:
    """Her adım x paket için bir satır; `counts` anahtarları COUNT_KEYS değerleri (es, os_server, os_client, os_single,
    batch_server ...). Sayı yoksa qty=None. ASIA (SN) varyant paketleri listelenmez (ayrı bölgesel ürün)."""
    counts = counts or {}
    out: list[QuoteLine] = []
    for step in chain:
        by_pkg: dict[str, QuoteLine] = {}
        for r in _step_rows(step):
            if "ASIA" in r.package:
                continue
            ql = by_pkg.get(r.package)
            if ql is None:
                ql = by_pkg[r.package] = QuoteLine(step, r.package, r.station_type,
                                                   counts.get(_count_key(r)), {}, r.catalog_page)
            if r.delivery != "ASIA":
                ql.mlfbs.setdefault(r.delivery or "-", r.mlfb)
        out.extend(by_pkg.values())
    return out


# ---------------------------------------------------------------------------
# Mevcut lisans girişi (manuel), girdi sayıları ve rapor görünümü
# ---------------------------------------------------------------------------
PO_LABELS = {"as_rt_po": "AS RT PO", "os_po": "OS PO", "archive_tags": "Archive tag", "pdm_tags": "PDM tag"}
LICENSE_LABELS = {
    "es": "Engineering AS/OS (ES)", "os_single": "OS Single Station", "os_server": "OS Server",
    "os_client": "OS Client / SFC Visualization", "web": "Web Server", "ph_is": "PH / IS",
    "maintenance": "Maintenance Station", "batch_server": "BATCH Server", "batch_client": "BATCH Client",
    "route_control": "Route Control", "route_control_center": "Route Control Center",
    "logic_matrix": "Logic Matrix Viewer", "logon": "SIMATIC Logon", "openpcs": "OpenPCS 7",
}
EXISTING_KEYS = {**LICENSE_LABELS, **PO_LABELS}
ALIASES = {"engineering": "es", "engineering_station": "es"}
KNOWN_MANUAL_KEYS = {"as_rt_po", "os_po", "archive_tags", "license_keys", "pc_stations", "notes", "per_mp",
                     "existing_licenses"}
_QTY_KEYS, _VER_KEYS = ("qty", "adet"), ("version", "surum", "sürüm")
_VERSION_RE = re.compile(r"^V\d+(\.\d+|\.x)?(\s*SP\d+)?$", re.I)
PO_NOTE = "OS RT PO sayısı V10 update'inde artabilir [1, Bölüm 4.3]; adet PCS 7 License Information ile karşılaştırılır."
PO_NOTE_OTHER = "Adet PCS 7 License Information ile karşılaştırılır."


def po_note(key: str) -> str:
    """'Mevcut lisans kalemi' Upgrade paketi sütunu: 'artabilir' notu yalnız OS PO için (AS RT PO / archive / PDM değil)."""
    return PO_NOTE if key == "os_po" else PO_NOTE_OTHER


@dataclass(frozen=True)
class ExistingLicense:
    key: str
    qty: int | None
    version: str = ""
    raw: str = ""

    @property
    def text(self) -> str:
        q = str(self.qty) if self.qty is not None else self.raw
        return (f"{q} ({self.version})" if self.version and q else (self.version or q)).strip()


def _parse_qty(v) -> int | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if v == int(v) else None
    s = re.sub(r"[.,\s]", "", str(v))
    return int(s) if re.fullmatch(r"\d+", s) else None


def _norm_version(v: str) -> str:
    return re.sub(r"\.X\b", ".x", re.sub(r"\s+", " ", v.strip().upper()))


def parse_existing(raw) -> tuple[dict[str, ExistingLicense], list[str]]:
    """Manuel JSON `existing_licenses` -> ({anahtar: ExistingLicense}, uyarılar). Tanınmayan alan / alt alan / sayı
    olmayan adet / geçersiz sürüm sessizce atılmaz: uyarı. Tamamen boş girdi (şablon) sessizce geçilir."""
    out: dict[str, ExistingLicense] = {}
    warns: list[str] = []
    if raw in (None, "", {}, []):
        return out, warns
    if not isinstance(raw, dict):
        return out, ["Manuel giriş 'existing_licenses' alanı nesne olmalı; yok sayıldı."]
    for k, v in raw.items():
        if str(k).startswith("_"):
            continue
        key = ALIASES.get(str(k).lower(), str(k).lower())
        if key not in EXISTING_KEYS:
            warns.append(f"Manuel giriş: tanınmayan lisans alanı '{k}' yok sayıldı (geçerli: {', '.join(EXISTING_KEYS)}).")
            continue
        qty_raw, ver = v, ""
        if isinstance(v, dict):
            for sk in v:
                if not str(sk).startswith("_") and str(sk).lower() not in _QTY_KEYS + _VER_KEYS:
                    warns.append(f"Manuel giriş: '{k}' içinde tanınmayan alt alan '{sk}' yok sayıldı (geçerli: qty, version).")
            low = {str(a).lower(): b for a, b in v.items()}
            qty_raw = next((low[a] for a in _QTY_KEYS if a in low), "")
            ver = str(next((low[a] for a in _VER_KEYS if a in low), "") or "")
        raw_s = "" if qty_raw is None else str(qty_raw).strip()
        qty = _parse_qty(qty_raw)
        if raw_s and qty is None:
            warns.append(f"Manuel giriş: '{k}' adedi sayı değil ('{raw_s}'); adet bilinmiyor olarak işlendi.")
        if ver.strip():
            ver = _norm_version(ver)
            if not _VERSION_RE.match(ver):
                warns.append(f"Manuel giriş: '{k}' sürümü tanınmadı ('{ver}'; örnek V8.1, V9.1, V10.0); sürüm yok sayıldı.")
                ver = ""
        if not raw_s and not ver:
            continue
        out[key] = ExistingLicense(key, qty, ver, raw_s)
    return out, warns


def effective_existing(manual) -> dict[str, ExistingLicense]:
    """`existing_licenses` + eski üst düzey as_rt_po / os_po / archive_tags alanları (girilmişse, çakışmada yeni alan kazanır)."""
    out, _ = parse_existing(getattr(manual, "existing_licenses", None))
    for key in ("as_rt_po", "os_po", "archive_tags"):
        v = str(getattr(manual, key, "") or "").strip()
        if v and key not in out:
            out[key] = ExistingLicense(key, _parse_qty(v), "", v)
    # ALM 'License keys' export'undan okunanlar (analiz aşaması doldurur): manuel girilen anahtar öncelikli
    for key, lic in (getattr(manual, "alm_existing", None) or {}).items():
        out.setdefault(key, lic)
    return out


@dataclass
class LicenseInputs:
    counts: dict[str, int | None]
    notes: list[str] = field(default_factory=list)                       # nasıl sayıldı / neden boş
    flags: list[tuple[str, str, str]] = field(default_factory=list)      # (kalem, durum, kaynak)
    os_present: bool = False                                             # server / client / single OS projesi var (rol belirsiz olabilir)
    roles: frozenset = frozenset()                                       # bilinen roller ('single', 'server', 'standby', 'client', 'es')
    confirms: list[tuple[str, str]] = field(default_factory=list)        # teklif Teyit maddeleri (konu, aksiyon): adet kanıtı yok vb.


MANUAL_ONLY = "backup'tan okunamaz (manuel giriş)"
SINGLE_CONFIRM = "Single Station: redundant çift ise adet 2 (Single Station Redundancy)"


def lic_role(o) -> str:
    """Lisans sayımı için OS rolü: SETTINGS.OM ProjectType=1 -> 'single' (OsProject.license_role); yoksa `role`.
    `role` OS yapısı için 'server' kalır (single station = tek başına server işlevi)."""
    return getattr(o, "license_role", "") or o.role


def role_label(o) -> str:
    """Kullanıcıya gösterilen OS rolü: ProjectType=1 (single-user) -> 'single station', diğerleri `role`."""
    return "single station" if lic_role(o) == "single" else o.role


def single_pc_evidence(an, o) -> int:
    """Bir Single Station OS projesi için kanıtlanan PC sayısı (0 = kanıt yok, tek PC varsayılır): aynı adlı OS PC kopyaları
    (ES dışındaki aynı isimli OS projeleri) ya da NetPro'da aynı adlı PC station'lar; büyük olan. Yalnız >= 2 kanıt sayılır."""
    name = o.info.name.casefold()
    copies = sum(1 for x in an.os_projects if x.info.name.casefold() == name and not x.in_es and x.role != "library")
    np_ = getattr(an, "netpro", None)
    net = sum(1 for p in (getattr(np_, "pc_stations", None) or []) if str(getattr(p, "name", "")).casefold() == name)
    n = max(copies, net)
    return n if n >= 2 else 0


def counts_from_analysis(an) -> LicenseInputs:
    """Backup'tan istasyon sayıları. Rol proje adından gelir; kesinleşmemişse (role_note) server / client sayısı BOŞ
    (manuel). Standby server ayrı paket (redundant: server + standby). Sayı tahmin edilmez."""
    from .readiness import analysis_station_counts, pc_station_evidence, single_pcs
    pcev = pc_station_evidence(getattr(an, "netpro", None))
    sc = analysis_station_counts(an)      # istasyon sayıları (rapor / envanter / teklif ile TEK kaynak)
    es_any = any(o.in_es for o in an.os_projects)
    pool = [o for o in an.os_projects if (o.in_es or not es_any) and o.role not in ("library", "reference")]
    roles: dict[str, int] = {}
    for o in pool:
        roles[lic_role(o)] = roles.get(lic_role(o), 0) + 1
    counts: dict[str, int | None] = {k: None for k in {*COUNT_KEYS.values(), "is_only"}}
    notes: list[str] = []
    confirms: list[tuple[str, str]] = []
    if roles.get("es"):
        counts["es"] = max(roles["es"], sc["es"])
        notes.append(f"ES: {counts['es']}.")
    elif pcev["es"]:
        counts["es"] = len(pcev["es"])     # HW Config'te ES adlı PC station'lar
        notes.append(f"ES: {len(pcev['es'])} (PC station: {', '.join(pcev['es'][:6])}).")
    elif an.as_folders or getattr(getattr(an, "discovery", None), "projects", None) or any(o.in_es for o in an.os_projects):
        counts["es"] = 1          # ES'te çalışılan STEP 7 / OS projesi var (OS projesi adında ES / ENG yok): Engineering Station = 1
        notes.append("ES: 1 (backup'ın alındığı Engineering Station; ES OS projesi adında ES / ENG yok).")
    unsure_srv = sorted(o.info.name for o in pool if o.role_note and lic_role(o) == "server"
                        and not getattr(o, "role_evidence", ""))      # NetPro PC station kanıtıyla atanan rol belirsiz değil
    unsure_cli = sorted(o.info.name for o in pool if o.role_note and lic_role(o) == "client"
                        and not getattr(o, "role_evidence", ""))
    if unsure_srv:
        notes.append("OS Server sayısı boş: rol kesinleşmedi (" + ", ".join(unsure_srv[:6]) + "); adet manuel girilmeli.")
    else:      # server / standby rolü bilinen projeler: adet yazılır (redundant: server + standby = 2 paket)
        n_srv, n_stby = roles.get("server", 0), roles.get("standby", 0)
        if n_srv or n_stby or roles.get("client") or sc["server"]:   # HW Config PC station'ları: istasyon sayısıyla (rapor / teklif) aynı tek kaynak
            n_srv, n_stby = sc["server"], sc["standby"]
        if n_srv or n_stby:
            counts["os_server"] = n_srv + n_stby
            notes.append(f"OS Server: {n_srv} server + {n_stby} standby = {n_srv + n_stby} paket"
                         + (" (redundant: her server PC için ayrı paket)." if n_stby else "."))
    if unsure_cli:
        notes.append("OS Client sayısı boş: rol proje adından kesinleşmedi (" + ", ".join(unsure_cli[:6])
                     + "); adet manuel girilmeli.")
    elif roles.get("client") or sc["client"]:
        n_cli = max(roles.get("client", 0), sc["client"])   # client projesi tek, PC'ler 'WinCC Appl. Client Ref.'
        counts["os_client"] = n_cli
        notes.append(f"OS Client: {n_cli}" + (f" (HW Config client PC station: {', '.join(pcev['client'][:8])})"
                                              if n_cli > roles.get("client", 0) else "") + ".")
    singles = [o for o in pool if lic_role(o) == "single"]
    if singles:
        by_name: dict[str, list] = {}
        for o in singles:                       # OS-only girdide aynı projenin PC kopyaları ayrı proje görünür: ada göre tek sayılır
            by_name.setdefault(o.info.name.casefold(), []).append(o)
        total, blind = 0, []
        for grp in by_name.values():
            k = single_pc_evidence(an, grp[0])
            total += max(k, len(grp))
            if not k and len(grp) < 2:
                blind.append(grp[0].info.name)
        only_single = not any(roles.get(k) for k in ("server", "standby", "client"))
        if only_single and len(by_name) == 1 and len(single_pcs(pcev)) > total:
            total = len(single_pcs(pcev))          # WinCC Appl. (Ref.) taşıyan OS PC station'ları: aynı projeyi çalıştıran single station'lar
            blind = []
            notes.append(f"OS Single Station PC'leri (HW Config PC station, WinCC Appl. / Ref.): {', '.join(single_pcs(pcev))}.")
        total = max(total, sc["single"])
        counts["os_single"] = total
        notes.append(f"OS Single Station: {total} ({len(by_name)} OS projesi"
                     + ("; aynı OS projesinin birden fazla PC kopyası / PC station kaydı var" if total > len(by_name) else "") + ").")
        if blind:
            confirms.append(("OS Single Station adedi", SINGLE_CONFIRM + ": " + ", ".join(blind[:6])
                             + " (adet OS projesi sayısı; ikinci PC için kanıt yok)."))
    if pool and not unsure_srv and not unsure_cli:
        # tüm OS rolleri belli: backup'ta olmayan tür = 0 (bilinmiyor değil; hedef konfigürasyon farkı bununla hesaplanır).
        # Client olup server'ı olmayan yapı tutarsız (server backup dışında olabilir): server bilinmiyor kalır.
        zero = ["os_client", "os_single"] + ([] if counts.get("os_client") else ["os_server"])
        for k in zero:
            if counts.get(k) is None:
                counts[k] = 0
    ex = effective_existing(an.manual)
    flags: list[tuple[str, str, str]] = []
    ops = pool or list(an.os_projects)
    sfc = any(o.sfc.get("filled") for o in ops)
    flags.append(("SFC Visualization", "var" if sfc else (f"tespit edilmedi (okunan OS projeleri: {len(ops)})" if ops else "bilinmiyor"),
                  "OS projesi SfcRtBase / ChartLst" if ops else "OS projesi yok"))
    sts = [str(v.get("status", "")) for v in (an.lm_status or {}).values()]
    if any(s.startswith("kullanılıyor") for s in sts):
        lm = "var (kullanılıyor)"
    elif sts:
        lm = "kurulu, kullanılmıyor" if all(s.startswith("kurulu, kullanılmıyor") for s in sts) else "kurulu, AS'te instance yok"
    else:
        lm = f"tespit edilmedi (okunan block klasörleri: {len(an.as_folders)})" if an.as_folders else "bilinmiyor"
    flags.append(("Logic Matrix", lm, "block klasörü + WinCC"))
    for label, keys in (("BATCH", ("batch_server", "batch_client")), ("Route Control", ("route_control", "route_control_center")),
                        ("PH / IS", ("ph_is",)), ("OpenPCS 7", ("openpcs",))):
        have = any(k in ex for k in keys)
        if label == "PH / IS" and not have and pcev["ph"]:
            flags.append((label, "var (Process Historian PC station: " + ", ".join(pcev["ph"]) + ")", "HW Config PC station"))
            # Tek PH PC station: PH/IS upgrade paketi adedi 1 (katalog: PH/IS paketi PH sunucusu başına). Birden fazla PH
            # (redundant PH olabilir: ayrı Server Redundancy lisansı) adedi belirlenmez -> satır 'belirlenmedi'.
            counts["ph_is"] = 1 if len(pcev["ph"]) == 1 else None
            confirms.append(("Process Historian", "PC station " + ", ".join(pcev["ph"]) + ": PH sürümü, lisansı ve "
                             "update yolu müşteriden alınmalı (PH, OS server'lardan önce yükseltilir)."))
            continue
        flags.append((label, "var (manuel giriş)" if have else MANUAL_ONLY, "manuel giriş" if have else "-"))
    os_present = any(r != "es" for r in roles)
    return LicenseInputs(counts, notes, flags, os_present, frozenset(roles), confirms)


def _key_for(package: str, station_type: str) -> str:
    if station_type == "PH / IS" and package.startswith("SIMATIC PCS 7 IS "):
        return "is_only"
    return COUNT_KEYS.get(station_type, "")


COLUMNS = ["Kademe", "Paket", "İstasyon tipi", "Adet", "MLFB (goods)", "MLFB (online)", "Kaynak",
           "Mevcut lisans", "Gereken"]
EXISTING_COLUMNS = ["Mevcut lisans kalemi", "Adet", "Sürüm", "Upgrade paketi", "Backup'tan"]


def _date(ts) -> str:
    from datetime import datetime
    try:
        return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return "tarih yok"


def os_po_projects(an) -> list[tuple[str, int, float | None]]:
    """OS projesi (server) başına OS PO: [(etiket, N, mtime)]. 0 değerli kopyalar (standby / client) yazılmaz.
    Kaynak: `po.os_po_by_project` ({Info.LicCount yolu: (N, mtime)}); proje adı yoldan eşlenen OS projesinden."""
    po = getattr(an, "po", None)
    by = getattr(po, "os_po_by_project", None) or {}
    ops = [o for o in getattr(an, "os_projects", []) if o.info.path]
    rows: list[tuple[str, str, int, float | None]] = []
    for rel, (n, mt) in sorted(by.items()):
        if not n:
            continue
        best = None
        for o in ops:
            if rel == o.info.path or rel.startswith(o.info.path.rstrip("/") + "/"):
                if best is None or len(o.info.path) > len(best.info.path):
                    best = o
        if best is not None:
            rows.append((best.info.name, best.info.project if best.info.project != "-" else "", n, mt))
        else:
            parts = [p for p in rel.split("/") if p]
            rows.append((parts[-2] if len(parts) > 1 else rel, "", n, mt))
    names = Counter(r[0] for r in rows)
    out = []
    for name, proj, n, mt in rows:
        label = f"{name} ({proj})" if names[name] > 1 and proj else name
        out.append((label, n, mt))
    return out


def os_archive_projects(an) -> list[tuple[str, int, int, float | None]]:
    """OS projesi başına archive tag: [(etiket, ArchiveTags, ArchiveLongTimeTags, mtime)] (Info.LicCount; ham değerler ayrı).
    `po.os_archive_by_project` ({Info.LicCount yolu: (tags, long_time_tags, mtime)}); proje adı yoldan eşlenen OS projesinden."""
    by = getattr(getattr(an, "po", None), "os_archive_by_project", None) or {}
    ops = [o for o in getattr(an, "os_projects", []) if o.info.path]
    rows: list[tuple[str, str, int, int, float | None]] = []
    for rel, (a, lt, mt) in sorted(by.items()):
        best = None
        for o in ops:
            if rel == o.info.path or rel.startswith(o.info.path.rstrip("/") + "/"):
                if best is None or len(o.info.path) > len(best.info.path):
                    best = o
        if best is not None:
            rows.append((best.info.name, best.info.project if best.info.project != "-" else "", a, lt, mt))
        else:
            parts = [p for p in rel.split("/") if p]
            rows.append((parts[-2] if len(parts) > 1 else rel, "", a, lt, mt))
    names = Counter(r[0] for r in rows)
    return [(f"{name} ({proj})" if names[name] > 1 and proj else name, a, lt, mt) for name, proj, a, lt, mt in rows]


def po_from_backup(an) -> dict[str, dict]:
    """Backup'tan okunan PO (parsers.po_count): {anahtar: {'qty': N, 'exact': bool, 'text': kaynak + tarihli metin}}.
    OS PO OS projesi başına yazılır ('en büyük' değer yok); 'qty' toplam, 'values' proje değerleri, 'per_project' listesi.
    Metin: 'N (Info.LicCount, dosya tarihi)'; archive tag: Info.LicCount ArchiveTags + ArchiveLongTimeTags (ham ayrı). Okunamayan anahtar yoktur."""
    po = getattr(an, "po", None)
    out: dict[str, dict] = {}
    if po is None:
        return out
    per = os_po_projects(an)
    # Değer Info.LicCount dosyasından (dosya tarihiyle); son OS compile tarihi (TRANSFER.LOG) değildir.
    if len(per) > 1:
        out["os_po"] = {"qty": sum(n for _, n, _ in per), "exact": True, "values": [n for _, n, _ in per],
                        "per_project": per,
                        "text": "Info.LicCount: " + " · ".join(
                            f"{lb}: {n} ({_date(mt)})" for lb, n, mt in per)
                                + f"; toplam {sum(n for _, n, _ in per)}"}
    elif po.os_po is not None:
        n, mt = (per[0][1], per[0][2]) if per else (po.os_po, po.os_po_date)
        out["os_po"] = {"qty": n, "exact": True, "values": [n], "per_project": per,
                        "text": f"{n} (Info.LicCount, {_date(mt)})"}
    arc = os_archive_projects(an)
    if arc:
        totals = [a + lt for _, a, lt, _ in arc]
        if len(arc) > 1:
            txt = ("Info.LicCount: " + " · ".join(f"{lb}: {a + lt} ({a} + {lt} long time, {_date(mt)})" for lb, a, lt, mt in arc)
                   + f"; toplam {sum(totals)}")
        else:
            lb, a, lt, mt = arc[0]
            txt = f"{a + lt} (Info.LicCount: {a} + {lt} long time, {_date(mt)})"
        out["archive_tags"] = {"qty": sum(totals), "exact": True, "values": totals, "text": txt,
                               "per_project": [(lb, a + lt, mt) for lb, a, lt, mt in arc],
                               "tags": sum(a for _, a, _, _ in arc), "long_time_tags": sum(lt for _, _, lt, _ in arc)}
    by_proj = as_po_projects(po)
    # Birincil kaynak: MELDOM instance sayımı (driver FB'ler hariç, library .s7l hariç, projeler toplamı).
    # TransferLog yalnız MELDOM yoksa kullanılır (0 = çıkarılamadı, sayılmaz); fark kullanıcıya gösterilmez.
    meldom = getattr(po, "as_po_meldom", None)
    if meldom is None:
        meldom = getattr(po, "as_po_upper", None)
    exact_tl = getattr(po, "as_po_exact", None)
    if meldom is not None:
        out["as_rt_po"] = {"qty": meldom, "exact": True, "per_project": by_proj,
                           "text": f"{meldom} (kaynak: backup MELDOM instance sayımı, driver hariç)"}
    elif exact_tl is not None and exact_tl > 0:
        out["as_rt_po"] = {"qty": exact_tl, "exact": True, "per_project": by_proj,
                           "text": f"backup'taki OS compile kayıtlarına göre {exact_tl} "
                                   f"(kaynak: {po.as_po_exact_src}, {_date(po.as_po_exact_date)})"}
    return out


def as_po_projects(po) -> list[tuple[str, int]]:
    """AS RT PO proje başına döküm [(proje, N)] (MELDOM.DBF yolundan proje klasörü adı; library .s7l hariç)."""
    out = []
    for rel, n in sorted((getattr(po, "as_po_by_project", None) or {}).items()):
        r = rel.replace("\\", "/")
        i = r.lower().rfind("/meldeom/")
        pre = r[:i] if i >= 0 else r
        out.append((pre.rstrip("/").rsplit("/", 1)[-1] or rel, int(n)))
    return out


def clean_source(text: str) -> str:
    """Kullanıcıya görünen PO / lisans metninden '(kaynak: ...)' parantezlerini atar; tarih kalır."""
    t = re.sub(r"\s*\(kaynak:?\s*backup MELDOM[^)]*\)", "", text)
    t = re.sub(r"\s*\(kaynak:?\s*[^,)]*,\s*([^)]*)\)", r" (\1)", t)
    t = re.sub(r"\s*\(kaynak:?[^)]*\)", "", t)
    return t.strip()


def po_text(an, key: str) -> str:
    """Tek kalem için backup metni; yoksa 'veri yok, manuel giriş'."""
    b = po_from_backup(an).get(key)
    return clean_source(b["text"]) if b else "veri yok, manuel giriş"
NO_EXISTING = "Mevcut lisans girilmedi"


@dataclass
class LicenseView:
    family: str
    steps: list[Step]
    note: str                                   # zincir boşsa neden (dolu zincirde "")
    rows: list[list]                            # COLUMNS
    existing_rows: list[list]                   # EXISTING_COLUMNS (girilenler)
    existing_given: bool
    inputs: LicenseInputs
    confirm: list[tuple[str, str]] = field(default_factory=list)      # (konu, aksiyon)
    os_po: str = ""                             # OS PO, OS projesi başına (backup metni)
    as_po_projects: str = ""                    # AS RT PO proje başına döküm ("" = tek proje / veri yok)

    @property
    def chain_text(self) -> str:
        return _chain_text(self.steps)


_CORE_LIC_KEYS = ("es", "os_server", "os_single", "os_client")


def licensed_family(an) -> str | None:
    """Lisans upgrade yolu için başlangıç sürümü: ALM export'undaki çekirdek lisansların (ES / OS) en düşük sürümü.
    Lisans yolu proje migration yolundan bağımsızdır; ALM çekirdek lisansı yoksa None (proje / kurulu sürümü kullanılır)."""
    alm = getattr(getattr(an, "manual", None), "alm_existing", None) or {}
    vers = [e.version for k, e in alm.items() if k in _CORE_LIC_KEYS and e.version and _parse(e.version)]
    if not vers:
        return None
    return min(vers, key=lambda v: _parse(v))


def build_view(an) -> LicenseView:
    fam = an.pcs7_family
    lfam = licensed_family(an)
    if lfam:
        fam = lfam
    chain = upgrade_chain(fam)
    note = chain_note(fam) if not chain else ""
    ex = effective_existing(an.manual)
    inp = counts_from_analysis(an)
    bk = po_from_backup(an)
    qty: dict[str, int | None] = {}
    for k, n in inp.counts.items():
        e = ex.get(k)
        qty[k] = e.qty if e is not None and e.qty is not None else n
    rows: list[list] = []
    used: set[str] = set()
    unknown_qty: list[str] = []
    lm_used = any(a == "Logic Matrix" and b.startswith("var") for a, b, _ in inp.flags)
    # Projede bulunan istasyon tipleri adet bilinmese de listelenir (adet: "belirlenmedi"; tahmin yok).
    # Rolü bilinmeyen OS 'client (teyit)' olarak client sayılır -> satırlar kalır; yalnız Single Station (+ ES) varsa Server
    # satırı, client yokken Client / SFC Visualization paketi yazılmaz.
    always = ({"es"} | ({"os_server"} if inp.roles - {"es", "single"} else set())
              | ({"os_client"} if "client" in inp.roles else set()) | ({"os_single"} if "single" in inp.roles else set())
              | ({"ph_is"} if any(a == "PH / IS" and b.startswith("var (Process Historian") for a, b, _ in inp.flags) else set()))
    for ql in quote_lines(chain, qty):
        key = _key_for(ql.package, ql.station_type)
        e = ex.get(key)
        # Projede karşılığı olmayan, adedi 0 / bilinmeyen paket listelenmez (ör. Logic Matrix Viewer yalnız LM kullanılıyorsa).
        if e is not None and e.qty == 0:
            continue
        if e is None and not (ql.qty or 0) and not (key == "logic_matrix" and lm_used) and key not in always:
            continue
        if e is not None:
            used.add(key)
        if e is not None and e.qty is not None:
            need = f"{e.qty} (mevcut lisans kadar)"
        elif ql.qty is not None:
            need = str(ql.qty)
        else:
            need = "belirlenmedi"
            unknown_qty.append(ql.station_type)
        rows.append([f"{ql.step.from_v} → {ql.step.to_v}", ql.package, ql.station_type,
                     ql.qty if ql.qty is not None else "", ql.mlfbs.get("goods", ""), ql.mlfbs.get("online", ""),
                     ql.step.source, e.text if e is not None else "girilmedi", need])
    erows = []
    pkg_keys ={_key_for(r.package, r.station_type) for r in _rows()}
    for key, e in ex.items():
        if key in PO_LABELS:
            pk = po_note(key)
        else:
            pk = ("Kademe tablosunda" if key in used else
                  "Katalogda bu paket yok / zincir boş" if key not in pkg_keys or not chain else "Kademe tablosunda")
        btxt = clean_source((bk.get(key) or {}).get("text", "")) if key in PO_LABELS else ""
        b = bk.get(key)
        if btxt and b and e.qty is not None:      # Gereken (backup) <-> kurulu (ALM / giriş) karşılaştırması
            btxt += " · kurulu lisans gerekeni karşılıyor" if e.qty >= b["qty"] else " · kurulu lisans gerekenden az"
        erows.append([EXISTING_KEYS[key], e.qty if e.qty is not None else e.raw, e.version, pk, btxt])
    for key, b in bk.items():                 # backup'ta okunan ama girilmeyen PO kalemleri
        if key not in ex:
            erows.append([EXISTING_KEYS[key], "", "", po_note(key), clean_source(b["text"])])
    alm = getattr(an, "alm_licenses", None)
    if alm:                                   # ALM'de olup kademe tablosunda ayrı kalemi olmayan / sayılmayan ürünler
        from .parsers.alm_keys import other_rows
        erows += [[p, q, v, n, ""] for p, q, v, n in other_rows(alm)]
    conf: list[tuple[str, str]] = []
    if alm and any((k.status or "").strip().lower() == "unknown" for k in alm):
        conf.append(("ALM lisans durumu", "ALM export'unda durumu 'Unknown' olan lisanslar var: export lisansın geçerli / "
                     "kullanımda olduğunu göstermiyor; lisans PC'sinde Automation License Manager'dan durum teyit edilmeli."))
    bad = sorted({k.product for k in alm or () if not k.counted and k.status and not (k.reason or "").startswith("trial")})
    if bad:
        conf.append(("ALM geçersiz lisans", "ALM export'unda sayılmayan lisans (durum: bozuk / süresi dolmuş): "
                     + ", ".join(bad[:5]) + (f" (+{len(bad) - 5})" if len(bad) > 5 else "")
                     + ". Geçerli lisans olduğu ALM'den doğrulanmalı."))
    for key, b in bk.items():                 # girilen / ALM değeri ile backup değeri farkı
        e = ex.get(key)
        if e is None or e.qty is None or e.qty == b["qty"] or e.qty in b.get("values", ()):
            continue
        from_alm = ex.get(key) is (getattr(an.manual, "alm_existing", None) or {}).get(key)
        if from_alm and e.qty >= b["qty"]:
            continue                          # ALM'deki kurulu lisans gereken sayıyı karşılıyor: fark değil, kapasite fazlası
        if not b["exact"] and e.qty >= b["qty"]:
            continue                          # üst sınır: mevcut lisans ondan büyük / eşitse çelişki yok
        if from_alm:
            conf.append((f"{EXISTING_KEYS[key]} yetersiz olabilir", f"{EXISTING_KEYS[key]}: kurulu lisans (ALM) {e.qty}, backup'tan "
                         f"sayılan {b['qty']} ({clean_source(b['text'])}): ek lisans gerekip gerekmediğini PCS 7 License Information "
                         "ile doğrula."))
            continue
        conf.append((f"{EXISTING_KEYS[key]} farkı", f"{EXISTING_KEYS[key]}: girilen / ALM değeri {e.qty}, {clean_source(b['text'])}: "
                     "farkı PCS 7 License Information ile doğrula."))
    if "os_po" in bk and "os_po" not in ex:
        conf.append(("OS PO", "OS PO sayısı Info.LicCount dosyasındaki WinCC sayımıdır (dosya tarihi geçerli): PCS 7 License Information ile karşılaştır."))
    if not ex:
        conf.append(("Mevcut lisanslar", "Mevcut lisans listesi girilmedi: ALM / PCS 7 License Information çıktısı manuel girişe "
                     "(--manual, existing_licenses) eklenmeli."))
    pv = _parse(fam)
    if not chain and not (pv and pv[0] >= 10):
        conf.append(("Lisans upgrade yolu", f"{fam or 'Sürüm bilinmiyor'}: {note}"))
    if unknown_qty:
        conf.append(("Lisans adetleri", ", ".join(dict.fromkeys(unknown_qty)) + ": adet belirlenmedi; "
                     "müşteriden alınmalı veya manuel girişe eklenmeli."))
    asp = bk.get("as_rt_po") or {}
    as_proj = " · ".join(f"{p}: {n}" for p, n in asp.get("per_project", ())) if len(asp.get("per_project", ())) > 1 else ""
    return LicenseView(fam or "", chain, note, rows, erows, bool(ex), inp, conf, clean_source((bk.get("os_po") or {}).get("text", "")),
                       as_proj)


def _qty_summary(view: LicenseView) -> str:
    """Kademe tablosundaki istasyon tipleri için adet özeti (belirlenmeyen = 'belirlenmedi')."""
    seen: dict[str, str] = {}
    for r in view.rows:
        seen.setdefault(r[2], str(r[8]).split(" (")[0])
    return "; ".join(f"{t} {q}" for t, q in seen.items())


def section_lines(view: LicenseView) -> list[str]:
    """HTML / MD 'Gerekli upgrade lisansları' bölümünün madde satırları (tablo dışı)."""
    out = []
    if view.steps:
        out.append(f"**Kademe zinciri:** {view.family} → V10.0 SP2 için lisans kademeleri: "
                   + "; ".join(f"{s.from_v} → {s.to_v}" for s in view.steps) + ".")
    else:
        out.append(f"**Kademe zinciri:** {view.family or 'sürüm bilinmiyor'}: {view.note}")
    out.append("**Mevcut lisans:** " + ("girişe göre aşağıda." if view.existing_given else NO_EXISTING + "."))
    if view.rows:
        out.append("**Adetler:** " + _qty_summary(view) + ".")
    if view.os_po:
        out.append("**OS PO (OS projesi başına):** " + view.os_po + ".")
    if view.as_po_projects:
        out.append("**AS RT PO (AS projesi başına):** " + view.as_po_projects + ".")
    out.append("**Opsiyon durumu:** " + "; ".join(f"{a}: {b}" for a, b, _ in view.inputs.flags) + ".")
    return out
