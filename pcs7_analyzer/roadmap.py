"""
Yol haritası: analiz sonucundan projeye özel, sıralı upgrade yolu (hedef PCS 7 V10.0 SP2).

Yeni bilgi ÜRETMEZ: her adım ya bir bulgudan (Finding ID + check'in manual referansı) ya da `report.prep_list` /
`readiness` içindeki manual kaynaklı kurallardan gelir. Manual'da olmayan, iç prosedürden gelen adımlar
"genel prosedür (iç)" kaynağıyla ve ÇIKARIM güveniyle işaretlenir.

    build_roadmap(an)  -> list[Phase]        (boş faz dönmez)
    roadmap_rows(an)   -> list[list[str]]    (ROADMAP_COLUMNS sırasıyla; Excel için)
    write_roadmap(an, out_dir, meta=None) -> Path   (yol_haritasi.html + yol_haritasi.md; dönüş: html)

Fazlar: P0 teklif öncesi, P1 hazırlık, P2 proje migration (ES), P3 AS / library, P4 OS / WinCC, P5 test / devreye alma.
Bulgu tetiklemeyen adım çıkarılır; zorunlu genel adımlar kalır (`generic=True`, "genel").
Yeni adım = ilgili `_phaseN` fonksiyonuna bir `_from_checks(...)` / `_generic(...)` satırı.
"""
from __future__ import annotations

import html
import re
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from .analyze import author_version, staged_path_from
from .checks import BASIS_README, SW_UPDATE, _folder_stations, _fw_tuple, _is_410h, action_for, get_check
from .model import Confidence
from .readiness import CIKARIM, KANIT, VERI_YOK, YOK, backup_coverage, is_h_station, quote_inputs

INTERNAL = "genel prosedür (iç)"
OWNER_SIEMENS, OWNER_CUSTOMER, OWNER_BOTH = "Siemens", "Müşteri", "Siemens + Müşteri"

ROADMAP_COLUMNS = ["Faz", "ID", "Adım", "Detay", "Neden (Finding ID)", "Sorumlu", "BLOCKER", "Kapsam (AS)", "Kaynak",
                   "Tip"]


@dataclass
class Step:
    id: str                    # "P3-02" (faz içinde sıralı, deterministik)
    title: str
    detail: str
    why: list[str] = field(default_factory=list)       # Finding ID'leri (F-001 …)
    checks: list[str] = field(default_factory=list)    # tetikleyen check id'leri
    owner: str = OWNER_SIEMENS
    blocking: bool = False
    scope: list[str] = field(default_factory=list)     # AS / station etiketleri
    sources: list[str] = field(default_factory=list)   # manual bölümü / check id / INTERNAL
    confidence: str = KANIT                            # KANIT / ÇIKARIM
    generic: bool = False                              # bulgudan değil, zorunlu genel adım


@dataclass
class Phase:
    id: str
    title: str
    steps: list[Step] = field(default_factory=list)


PHASES = [
    ("P0", "Teklif öncesi / müşteriden istenecekler"),
    ("P1", "Hazırlık (ES/OS PC, lisans, backup)"),
    ("P2", "Proje migration (ES)"),
    ("P3", "AS / library update"),
    ("P4", "OS / WinCC"),
    ("P5", "Test / devreye alma"),
]


# ---------------------------------------------------------------------------
# yardımcılar
# ---------------------------------------------------------------------------

def _fid_key(fid: str):
    m = re.search(r"(\d+)$", fid or "")
    return int(m.group(1)) if m else 10 ** 9


def _findings(an, *check_ids):
    ids = set(check_ids)
    return sorted((f for f in an.findings if f.check_id in ids and f.verified), key=lambda f: _fid_key(f.fid))


def _join_owner(owners) -> str:
    s = set()
    for o in owners:
        if not o:
            continue
        s |= {x.strip() for x in o.split("+")}
    if not s:
        return OWNER_SIEMENS
    if s >= {OWNER_SIEMENS, OWNER_CUSTOMER}:
        return OWNER_BOTH
    return next(iter(s)) if len(s) == 1 else " + ".join(sorted(s))


def _refs(check_ids) -> list[str]:
    out = []
    for cid in check_ids:
        try:
            c = get_check(cid)
        except KeyError:
            continue
        out.append(cid)
        if c.manual_ref and c.manual_ref != "-" and c.manual_ref not in out:
            out.append(c.manual_ref)
    return out


def _uniq(xs) -> list[str]:
    out = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out


def _from_checks(an, title: str, check_ids, detail: str | None = None, extra_sources=(), owner: str | None = None,
                 force_low: bool = False) -> Step | None:
    """Bulgu varsa adım; yoksa None. detail verilmezse check aksiyonları (ACTIONS) birleştirilir."""
    fs = _findings(an, *check_ids)
    if not fs:
        return None
    hit_ids = _uniq(f.check_id for f in fs)
    if detail is None:
        detail = " ".join(_uniq(action_for(c)[0] for c in hit_ids))
    conf = CIKARIM if force_low or any(f.confidence != Confidence.HIGH for f in fs) else KANIT
    return Step("", title, detail, why=[f.fid for f in fs if f.fid], checks=hit_ids,
                owner=owner or _join_owner(action_for(c)[1] for c in hit_ids),
                blocking=any(f.blocking for f in fs),
                scope=sorted({f.scope for f in fs if f.scope}),
                sources=_uniq(_refs(hit_ids) + list(extra_sources)), confidence=conf)


def _generic(title: str, detail: str, sources=(INTERNAL,), owner: str = OWNER_SIEMENS, why_an=None,
             check_ids=()) -> Step:
    """Zorunlu genel adım. Kaynak INTERNAL ise ÇIKARIM; ilgili bulgular varsa why'a eklenir."""
    srcs = list(sources)
    why, hit = [], []
    if why_an is not None and check_ids:
        fs = _findings(why_an, *check_ids)
        why = [f.fid for f in fs if f.fid]
        hit = _uniq(f.check_id for f in fs)
        srcs = _uniq(srcs + _refs(hit))
    conf = CIKARIM if INTERNAL in srcs else KANIT
    return Step("", title, detail, why=why, checks=hit, owner=owner, sources=srcs, confidence=conf, generic=True)


def _ver(fam: str | None):
    m = re.match(r"V(\d+)\.(\d+)", fam or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def _feats(an) -> set:
    return {x for b in an.as_folders for x in b.features}


# ---------------------------------------------------------------------------
# fazlar
# ---------------------------------------------------------------------------

def _phase0(an) -> list:
    steps = []
    for name, status, _ev, impact in backup_coverage(an):
        if status not in (YOK, VERI_YOK) or impact in ("", "-") or "normal)" in impact:
            continue
        steps.append(Step("", f"Eksik veri: {name}", impact, owner=OWNER_CUSTOMER,
                          sources=["Backup kapsamı (readiness.backup_coverage)"], confidence=KANIT, generic=True))
    for name, value, src in quote_inputs(an):
        if VERI_YOK in (value, src) or "eksik" in value:
            steps.append(Step("", f"Teklif girdisi: {name}", f"Mevcut değer: {value}. Müşteriden alınmalı veya "
                              "manuel giriş (--manual) ile tamamlanmalı.", owner=OWNER_CUSTOMER,
                              sources=["Teklif girdileri (readiness.quote_inputs)"], confidence=KANIT, generic=True))
    for cid, why in an.not_checked:
        try:
            title = get_check(cid).title
        except KeyError:
            title = cid
        steps.append(Step("", f"Kontrol edilemedi: {title}", f"{why}. Eksik veri sağlanınca analiz tekrarlanmalı.",
                          checks=[cid], owner=OWNER_CUSTOMER, sources=[cid], confidence=KANIT, generic=True))
    steps.append(_from_checks(an, "F-I/O için HW Config export'u", ["HW_F_EXPORT_MISSING"]))
    steps.append(_from_checks(an, "F program şifresi ve safety acceptance planı", ["LIB_F_SYSTEM"],
                              detail="F program şifresi müşteriden alınmalı (Update Block Types / compile sorar); "
                                     "safety acceptance (re-validation) planı müşteriyle netleşmeli.",
                              owner=OWNER_CUSTOMER))
    steps.append(_from_checks(an, "Know-how protected block şifreleri", ["BLK_KNOW_HOW"]))
    steps.append(_from_checks(an, "AS-AS / harici haberleşme bilgisi", ["COMM_AS_AS"]))
    return steps


def _phase1(an) -> list:
    fam = an.pcs7_family
    v = _ver(fam)
    path = staged_path_from(fam)
    feats = _feats(an)
    steps = [
        _generic("License key backup'ı",
                 "License key'ler update öncesi yedeklenmeli. Software update konfigürasyon değişikliğinden önce "
                 "tamamlanmalı.", sources=[f"{SW_UPDATE}, 4.3"]),
        _generic("Proje backup'ı", "Update öncesi multiproject archive (backup) alınmalı.",
                 sources=[INTERNAL]),
        _generic(f"Kademeli yol: {fam or 'mevcut sürüm'} → {' → '.join(path)}",
                 "İç prosedürde ara versiyonlardan geçilir; manual V7.1 SP4 ve üzeri projenin V10.0 SP2'ye doğrudan "
                 "update edilmesine izin veriyor [1, Bölüm 4.3]."
                 + ("" if fam else " Mevcut versiyon okunamadı: tüm ara versiyonlar listelendi."),
                 sources=[INTERNAL, f"{SW_UPDATE}, 4.3"]),
    ]
    if v is None or v < (9, 1):
        steps.append(_generic("ES / OS PC'ler: temiz kurulum",
                              "V9.1 SP2'den eski kurulumlarda PC yazılımı yerinde güncellenemez: Windows ve PCS 7 V10.0 SP2 "
                              "sıfırdan kurulur, proje upgrade edilir; lisanslar kademeli upgrade paketleriyle yükseltilir "
                              "(V9.1 SP2 ve V10.0 yerinde güncellenir). Desteklenen OS: Windows 10 Enterprise LTSC 2019/2021, Windows 11 Enterprise LTSC "
                              "2024, Windows Server 2019/2022/2025; SQL Server 2019. OS server, BATCH, Route Control, Web "
                              "server, PH ve central ES için server OS."
                              + (" Mevcut versiyon okunamadı: adım bu nedenle listelendi." if v is None else ""),
                              sources=[f"{SW_UPDATE}, 4.3", "PCS 7 Readme, 4.4.1.3"]))
    else:
        if v == (9, 1):
            steps.append(_generic("V9.1 servis paketi kontrolü",
                                  "V9.1 için servis paketini SIMATIC Manager'dan kontrol et: V9.1 SP2 ise PC yazılımı yerinde "
                                  "güncellenir; V9.1 ve V9.1 SP1 kurulumlarında PC yazılımı yerinde güncellenemez: Windows ve "
                                  "PCS 7 V10.0 SP2 sıfırdan kurulur, proje upgrade edilir.", sources=["PCS 7 Readme, 4.4.1.3"], owner=OWNER_CUSTOMER))
        steps.append(_generic("ES / OS PC'ler: OS ve SQL Server gereksinimi",
                              "Desteklenen OS (Windows 10 Enterprise LTSC 2019/2021, Windows 11 Enterprise LTSC 2024, "
                              "Windows Server 2019/2022/2025) ve SQL Server 2019 gerekir.",
                              sources=[f"{SW_UPDATE}, 4.3"]))
    steps += [
        _from_checks(an, "Upgrade lisansları (kademeli paketler)", ["LICENSES"]),
        _from_checks(an, "OS RT PO lisansı", ["OS_PO_INCREASE"]),
        _from_checks(an, "BOX RTX: donanım değişimi", ["HW_BOX_RTX"]),
        _from_checks(an, "AS RTX (WinLC RTX): tip ve sürüm teyidi", ["HW_AS_RTX"]),
        _from_checks(an, "Hardware uyumluluğu (Released Modules)", ["HW_RELEASED"]),
        _from_checks(an, "CPU / modül değişimleri ve FW güncellemeleri",
                     ["HW_CPU_PRE_0499", "HW_CPU_EXT_DRIVER_FW", "HW_CPU_INT_PN", "HW_ET200SP_IM", "HW_UNSUPPORTED_CP",
                      "HW_DIAG_REPEATER", "HW_CPU410_FW_TCIR", "HW_CPU_RT_SFC78", "HW_APL_S7400_ONLY", "HW_FF_AB7000"]),
        _from_checks(an, "Discontinued modüller (lifecycle)", ["HW_DISCONTINUED"]),
        _from_checks(an, "3rd party GSD dosyaları", ["HW_GSD_3RD_PARTY"],
                     detail="GSD dosyaları V10 ES'e kurulmalı (HW Config → Options → Install GSD File → 'from the STEP 7 "
                            "project'); üreticiden V10 uyumu alınmalı."),
    ]
    if "F-System" in feats:
        steps.append(_generic("S7 F Systems + F Configuration Pack kurulumu",
                              "F-block'lar var: hedef versiyonla uyumlu S7 F Systems / F Configuration Pack sürümü "
                              "Compatibility Tool ile kontrol edilmeli.", sources=[INTERNAL],
                              why_an=an, check_ids=["LIB_F_SYSTEM"]))
    steps.append(_from_checks(an, "PCS 7 Library V7.1 paketleri (ES + OS)", ["LIB_PCS7_V71", "LIB_STD_LIB"],
                              detail="Devam edilecekse ES'e PCS 7 Library V7.1 SP3 Upd4, ES ve tüm OS'lara Faceplates "
                                     "V7.1 SP3 Upd1 kurulmalı; aksi halde APL'e geçiş kararı (yeni konfigürasyon, "
                                     "[1, Bölüm 9.11]).",
                              extra_sources=[f"{SW_UPDATE}, 8.5"]))
    steps.append(_from_checks(an, "Modbus TCP / Siemens add-on", ["LIB_MODBUS_TCP"]))
    return steps


def _phase2(an) -> list:
    fam = an.pcs7_family
    v = _ver(fam)
    path = staged_path_from(fam)
    steps = [_from_checks(an, "Proje minimum versiyonu (V7.1 SP4)", ["PROJ_MIN_VERSION"])]
    for i, ver in enumerate(path, 1):
        steps.append(_generic(f"Migration adımı {i}/{len(path)}: {ver}",
                              f"ES'e {ver} software kurulumu; multiproject {ver}'de açılır ve migrate edilir; adım sonunda "
                              "multiproject archive alınır.", sources=[INTERNAL]))
    if v is not None and v >= (9, 0):
        steps.append(_generic("AS library update'siz geçiş seçeneği",
                              "Proje V9.0 SP3 ve üzeriyse AS library update'siz update mümkün; SP seviyesi "
                              "kontrol edilmeli.", sources=[f"{SW_UPDATE} (dokümantasyon tablosu)"]))
    steps.append(_from_checks(an, "OS projeleri: CCMigrator süresi", ["OS_MIGRATION_VOLUME"]))
    return steps


def _tcir_step(an) -> Step | None:
    if not an.stations:
        return None
    parts, scope = [], []
    for s in sorted(an.stations, key=lambda s: s.name):
        for order, fw, name in s.cpus:
            label = f"{s.name}: {name or order}" + (f" {fw}" if fw else "")
            if re.match(r"6ES7 ?410-", order or ""):
                m = re.match(r"V(\d+)\.(\d+)", fw or "")
                if m and (int(m.group(1)), int(m.group(2))) >= (8, 1):          # eşik V8.1 ([1] 4.3, kullanıcı kararı)
                    parts.append(f"{label} → TCiR mümkün")
                else:
                    parts.append(f"{label} → FW >= V8.1 değil veya okunamadı: TCiR için FW kontrol edilmeli")
            else:
                parts.append(f"{label} → TCiR yok (CPU 410-5H değil)")
            scope.append(s.name)
    if not parts:
        return None
    return Step("", "Library update yöntemi (TCiR, CPU bazında)",
                "Basis Library update TCiR ile sadece CPU 410-5H (FW >= V8.1, [1] 4.3); APL ≤V9.1 SP2 → ≥V10.0 geçişinde TCiR "
                "sadece 410-5H'de. " + "; ".join(parts) + ".",
                owner=OWNER_SIEMENS,
                scope=sorted(set(scope)), sources=[f"{BASIS_README}, 5.2", "APL Readme V10.0 SP2, 4.4"],
                confidence=KANIT, generic=True)


def _apl_procedure_step(an) -> Step | None:
    """APL / Basis V10.0 update prosedürü (Readme'ler: V9.1 SP2 >= Upd4 / V9.1.2.4 kaynaklı; V10.x ara adımlar)."""
    f = _feats(an)
    if not ({"APL", "Basis"} & f):
        return None
    return Step("", "APL / Basis V10.0 update prosedürü",
                "V9.1 SP2 >= Update 4 (Basis: V9.1.2.4) -> V10.0: Close Textual Interconnections = Yes, AS complete compilation "
                "+ complete download, OS complete compilation. "
                "V10.x ara adımlarda (SP1, SP1 Upd1, SP2): changes compile/download, OS complete compilation; "
                "Basis ara adımlarında 'generate module drivers' ile complete compile. Mevcut sürüm kontrol edilmeli.",
                owner=OWNER_SIEMENS, sources=["APL Readme V10.0 SP2, 5.1.3 / 5.2.3 / 5.3.2 / 5.4.3",
                                              "Basis Library Readme V10.0 SP2, 6.1.3 / 6.2.3"],
                confidence=KANIT, generic=True)


# ---------------------------------------------------------------------------
# Download etkisi (AS başına)
# ---------------------------------------------------------------------------
# Sınıf yalnız kaynaklı bir kuraldan atanır; kaynağı olmayan kombinasyon MANUAL (ekip belirler). Kurallar:
#   SFC system block'ları (FB245/246/300, FC240…250)        -> COMPLETE   [1] 9.5 (elle kopyalanır, complete compile zorunlu)
#   APL / Basis ≤V9.x -> V10.0 (V9.1 SP2 >= Upd4 -> V10.0)   -> COMPLETE   APL Readme 5.1.3 / Basis Readme 6.1.3
#   APL / Basis zaten V10.x (SP1, SP1 Upd1, SP2 ara adımı)  -> CHANGES-ONLY APL Readme 5.2.3 / 5.3.2 / 5.4.3, Basis 6.2.3
#   CPU 410-5H FW >= V8.1 + H-system, library ≤V9.x         -> TCiR       Basis Readme 5.2, APL Readme 4.4, [1] 4.3
#   APL / Basis / SFC block'u yok                           -> NO         (kaynak: genel prosedür (iç): update bu AS'in programını değiştirmez)
#       ... ancak bu AS'te HW değişimi / CPU FW bulgusu (HW_RELEASED, HW_CPU*, HW_DISCONTINUED …) varsa -> MANUAL (PK-6)
# Kaynaksız kombinasyonlar (MANUAL): SFC + TCiR birlikte; 410-5H H-system dışında; CPU / FW okunamadı; F-System'li AS'te
# TCiR / CHANGES-ONLY / NO; Logic Matrix / V7.1 / Modbus / eski library'li AS'te library bulgusuz 'NO'; sürümü okunamayan library.
# STOP: şu an hiçbir kural bu sınıfı atamaz (kaynaklı kural yok; 'AS STOP' ifadesi kullanıcı kararıyla çıktıdan kaldırıldı).
DL_NO, DL_CHANGES, DL_COMPLETE, DL_STOP, DL_TCIR, DL_MANUAL = "NO", "CHANGES-ONLY", "COMPLETE", "STOP", "TCiR", "MANUAL"
DOWNLOAD_CLASSES = {
    DL_NO: "update bu AS'in programını değiştirmez",
    DL_CHANGES: "changes compile + changes download",
    DL_COMPLETE: "complete compile + complete download",
    DL_STOP: "CPU STOP gerektiren download (şu an hiçbir kural atamaz)",
    DL_TCIR: "CPU 410-5H'de TCiR ile library update",
    DL_MANUAL: "kaynaklı kural yok, ekip belirler",
}
DOWNLOAD_COLUMNS = ["AS", "CPU", "Download etkisi", "Gerekçe", "Dayanak (check)", "Kaynak"]

_SRC_APL_UPD = "APL Readme V10.0 SP2, 5.1.3"
_SRC_BASIS_UPD = "Basis Library Readme V10.0 SP2, 6.1.3"
_SRC_APL_V10 = "APL Readme V10.0 SP2, 5.2.3 / 5.3.2 / 5.4.3"
_SRC_BASIS_V10 = "Basis Library Readme V10.0 SP2, 6.2.3"
_SRC_TCIR = [f"{BASIS_README}, 5.2", "APL Readme V10.0 SP2, 4.4", f"{SW_UPDATE}, 4.3"]
_SRC_SFC = f"{SW_UPDATE}, 9.5"
# Library kapsamında olup download şekli kaynakta yazmayan özellikler (APL / Basis / SFC dışında): 'NO' dendirmez
_OTHER_LIB_CHECKS = ("LIB_LOGIC_MATRIX", "LIB_PCS7_V71", "LIB_MODBUS_TCP", "LIB_STD_LIB", "LIB_LEGACY_AUTHOR")


# HW değişimi / CPU FW gerektirebilen check'ler: bu AS'te bulgu varsa 'NO' (program değişmez) sonucu verilmez.
_HW_CHANGE_CHECKS = ("HW_RELEASED", "HW_RELEASED_DROPPED", "HW_DISCONTINUED", "HW_UNSUPPORTED_CP", "HW_ET200SP_IM",
                     "HW_DIAG_REPEATER", "HW_BOX_RTX", "HW_AS_RTX", "HW_APL_S7400_ONLY", "HW_FF_AB7000")


def _is_hw_change_check(cid: str) -> bool:
    return cid in _HW_CHANGE_CHECKS or (cid or "").startswith("HW_CPU")


def _scope_matches(f, keys, others=()) -> bool:
    """HW bulgusu bu AS'e / station'ına ait mi: kapsam eşleşir, ya da bulgu metni AS / station adını anar. Kapsamı boş ve
    başka AS'i anan bulgu bu AS'e atfedilmez; kapsamı boş, hiçbir AS'i anmayan bulgu atfedilemez -> ilgili sayılır (temkinli)."""
    sc = (f.scope or "").casefold().strip()
    if sc and any(sc == k or sc.startswith((k + " ", k + ":", k + "/")) for k in keys):
        return True
    text = (getattr(f, "detail", "") or "").casefold()
    word = lambda k: re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", text) is not None   # noqa: E731
    if any(word(k) for k in keys):
        return True
    return not sc and not any(word(o) for o in others)


@dataclass
class DownloadRow:
    as_label: str
    cpu: str                 # okunan CPU'lar + H durumu
    cls: str                 # DL_*
    reason: str
    checks: list = field(default_factory=list)       # karar kuralının dayandığı check id'leri
    fired: list = field(default_factory=list)        # bunlardan bu AS'te bulgu üretenler
    sources: list = field(default_factory=list)      # manual bölümü / INTERNAL
    why: list = field(default_factory=list)          # Finding ID'leri

    def checks_text(self) -> str:
        return ", ".join(c if c in self.fired else f"{c} (bulgu yok)" for c in self.checks) or "-"


def _cpu_state(sts) -> tuple[str, bool | None, str]:
    """(CPU metni, H mi, durum): durum ok | fw_low | fw_unknown | not_h | no410 | cpu_unknown (TCiR uygunluğu; eşik V8.1)."""
    cpus = [(o, fw, n) for s in sts for o, fw, n in s.cpus]
    h = any(is_h_station(s) for s in sts) if sts else None
    if not cpus:
        return "CPU okunamadı", h, "cpu_unknown"
    text = "; ".join(_uniq(f"{n or o} {fw}".strip() for o, fw, n in cpus)) + (" · H" if h else " · H değil")
    c410 = [(o, fw, n) for o, fw, n in cpus if _is_410h(o)]
    if not c410:
        return text, h, "no410"
    tuples = [_fw_tuple(fw) for _, fw, _ in c410]
    if any(t is None for t in tuples):
        return text, h, "fw_unknown"
    if any(t < (8, 1, 0) for t in tuples):
        return text, h, "fw_low"
    return text, h, ("ok" if h else "not_h")


def download_impact(an) -> list[DownloadRow]:
    """AS başına download etkisi (sınıflar `DOWNLOAD_CLASSES`). Girdiler: H / H değil (`readiness.is_h_station`), CPU 410-5H FW
    (HW_CPU410_FW_TCIR eşiği), LIB_INTERFACE / LIB_SFC / LIB_F_SYSTEM bulguları ve library sürümü. Kural kaynakları modül
    başındaki yorumda; kaynaksız kombinasyon = MANUAL. Block klasörü boş / okunmamış AS satır üretmez."""
    fired_by: dict[str, dict[str, list]] = {}
    for f in an.findings:
        if f.verified and f.scope:
            fired_by.setdefault(f.check_id, {}).setdefault(f.scope, []).append(f.fid)
    rows: list[DownloadRow] = []
    all_keys = {k.casefold() for x in an.as_folders for k in [x.as_label] if k}
    for b in sorted(an.as_folders, key=lambda x: (x.as_label or "")):
        if not b.counts or getattr(b, "as_kind", "proses") == "boş":
            continue
        lab = b.as_label
        fired = lambda cid: bool(fired_by.get(cid, {}).get(lab))          # noqa: E731
        sts = _folder_stations(an, b)
        cpu_text, h, st = _cpu_state(sts)
        sfc, iface, fsys = fired("LIB_SFC"), fired("LIB_INTERFACE"), fired("LIB_F_SYSTEM")
        keys = [k.casefold() for k in [lab] + [s.name for s in sts] if k]
        other_keys = all_keys - set(keys)
        hw_hits = [f for f in an.findings if f.verified and _is_hw_change_check(f.check_id)
                   and _scope_matches(f, keys, other_keys)]
        other = [c for c in _OTHER_LIB_CHECKS if fired(c)]
        vers: dict[str, set] = {}
        for lib in ("APL", "Basis Library"):
            for a in b.libraries.get(lib, {}):
                vers.setdefault(lib, set()).add(author_version(a))
        flat = {v for vs in vers.values() for v in vs}
        has_lib = bool(vers)
        unk_ver = has_lib and "" in flat
        all_v10 = has_lib and not unk_ver and all(v.startswith("V10") for v in flat)
        old = has_lib and any(v and not v.startswith("V10") for v in flat)
        upd_src = ([_SRC_APL_UPD] if "APL" in vers else []) + ([_SRC_BASIS_UPD] if "Basis Library" in vers else [])
        v10_src = ([_SRC_APL_V10] if "APL" in vers else []) + ([_SRC_BASIS_V10] if "Basis Library" in vers else [])
        checks = ["LIB_SFC", "LIB_INTERFACE"]
        for cid in ("LIB_MIXED_VERSIONS", "LIB_APL_V8"):
            if fired(cid) and has_lib:
                checks.append(cid)
        srcs: list[str] = []
        n300 = b.fb_instances.get(300, 0)

        def tcir_text() -> str:
            return {"ok": "CPU 410-5H (FW >= V8.1) H-system'de",
                    "fw_low": "CPU 410-5H FW < V8.1 (TCiR yok)",
                    "fw_unknown": "CPU 410-5H FW okunamadı",
                    "not_h": "CPU 410-5H H-system değil (tek CPU)",
                    "no410": "CPU 410-5H değil (TCiR yok)",
                    "cpu_unknown": "CPU okunamadı"}[st]

        if sfc:
            checks = ["LIB_SFC"] + [c for c in checks if c != "LIB_SFC"]
            if st == "ok" and (old or iface):
                cls = DL_MANUAL
                reason = ("SFC system block'ları (complete compile zorunlu, [1] 9.5) ve CPU 410-5H TCiR birlikte: "
                          "bu kombinasyon için kaynaklı kural yok.")
                srcs = [INTERNAL]
                checks.append("HW_CPU410_FW_TCIR")
            else:
                cls = DL_COMPLETE
                reason = ("SFC system block'ları elle kopyalanır, complete compile zorunlu [1, 9.5]"
                          + (f"; {n300} SFC instance (FB300)" if n300 else "") + ".")
                srcs = [_SRC_SFC]
        elif all_v10:
            cls = DL_CHANGES
            reason = "APL / Basis block'ları zaten V10.x: V10.x ara adımlarında changes compile + changes download (OS'ta complete compilation)."
            srcs = v10_src
        elif old or (iface and not unk_ver):
            checks.append("HW_CPU410_FW_TCIR")
            if st == "ok":
                cls, srcs = DL_TCIR, list(_SRC_TCIR) + upd_src
                reason = "Library ≤V9.x -> V10.0 update: " + tcir_text() + ", TCiR ile update mümkün."
            elif st in ("fw_low", "no410"):
                cls, srcs = DL_COMPLETE, upd_src or [_SRC_APL_UPD]
                reason = f"Library ≤V9.x -> V10.0 update: {tcir_text()}; complete compile + complete download."
            else:
                cls, srcs = DL_MANUAL, [INTERNAL]
                reason = f"Library ≤V9.x -> V10.0 update: {tcir_text()}; TCiR uygunluğu için kaynaklı kural yok (CPU / FW / H-system bilgisi gerekli)."
        elif unk_ver:
            cls, srcs = DL_MANUAL, [INTERNAL]
            reason = "APL / Basis block'larının sürümü author kodundan okunamadı; download şekli için kaynaklı kural yok."
        elif other or fsys:
            cls, srcs = DL_MANUAL, [INTERNAL]
            reason = ("Logic Matrix / PCS 7 Library V7.1 / Modbus / eski library veya F-System kapsamında block var; "
                      "bu özellikler için download şeklini veren kaynaklı kural yok.")
        elif hw_hits:
            cls, srcs = DL_MANUAL, [INTERNAL]
            reason = ("APL / Basis / SFC block'u yok, ancak bu AS için HW değişimi / CPU FW bulgusu var "
                      f"({', '.join(_uniq(f.check_id for f in hw_hits))}): download şekli için kaynaklı kural yok; "
                      "'program değişmez' sonucu verilmedi.")
            checks += [f.check_id for f in hw_hits]
        else:
            cls, srcs = DL_NO, [INTERNAL]
            reason = "APL / Basis / SFC block'u yok: Update Block Types bu AS'in programını değiştirmez."
        if fsys:
            checks.append("LIB_F_SYSTEM")
            if cls in (DL_TCIR, DL_CHANGES, DL_NO):
                reason = (f"F-System'li AS: {cls} için kaynaklı kural yok (F program download'u); "
                          f"library kuralına göre {cls} olurdu.")
                cls, srcs = DL_MANUAL, [INTERNAL]
        if other and cls != DL_MANUAL:
            checks += [c for c in other if c not in checks]
        checks = _uniq(checks)
        fired_ids = [c for c in checks if fired(c)]
        why = sorted({fid for c in fired_ids for fid in fired_by.get(c, {}).get(lab, []) if fid}, key=_fid_key)
        if cls == DL_MANUAL and hw_hits:             # HW bulguları station adıyla da kapsanmış olabilir
            fired_ids = _uniq(fired_ids + [f.check_id for f in hw_hits])
            why = sorted(set(why) | {f.fid for f in hw_hits if f.fid}, key=_fid_key)
        rows.append(DownloadRow(lab, cpu_text, cls, reason, checks, fired_ids, _uniq(_ref_pages(srcs)), why))
    return rows


def _ref_pages(srcs) -> list[str]:
    """Kaynak etiketlerine doküman sayfası (docrefs; sayfa bilinmiyorsa değişmez)."""
    from .checks import _ref
    return [s if s == INTERNAL else _ref(s) for s in srcs]


def download_impact_rows(an, rows: list[DownloadRow] | None = None) -> list[list[str]]:
    """DOWNLOAD_COLUMNS sırasıyla satırlar (başlık hariç); rapor Ek A, Excel ve yol haritası aynı kaynağı kullanır."""
    rows = rows if rows is not None else download_impact(an)
    return [[r.as_label, r.cpu, r.cls, r.reason, r.checks_text(), "; ".join(r.sources) or "-"] for r in rows]


def download_impact_summary(rows: list[DownloadRow]) -> str:
    """'COMPLETE: AS01, AS02; TCiR: AS03; MANUAL: AS04' (sınıf sırası sabit)."""
    order = [DL_NO, DL_CHANGES, DL_COMPLETE, DL_STOP, DL_TCIR, DL_MANUAL]
    return "; ".join(f"{c}: {', '.join(r.as_label for r in rows if r.cls == c)}" for c in order if any(r.cls == c for r in rows))


def _download_step(an) -> Step | None:
    rows = download_impact(an)
    if not rows:
        return None
    manual = [r for r in rows if r.cls == DL_MANUAL]
    detail = ("AS başına download etkisi: " + download_impact_summary(rows) + ". "
              + "; ".join(f"{c}: {DOWNLOAD_CLASSES[c]}" for c in dict.fromkeys(r.cls for r in rows)) + "."
              + (" MANUAL: kaynaklı kural yok, ekip belirler (rapor Ek A 'Download etkisi')." if manual else ""))
    why = sorted({f for r in rows for f in r.why}, key=_fid_key)
    return Step("", "Download etkisi (AS bazında)", detail, why=why,
                checks=_uniq(c for r in rows for c in r.fired), owner=OWNER_SIEMENS,
                scope=[r.as_label for r in rows], sources=_uniq(s for r in rows for s in r.sources),
                confidence=CIKARIM if manual or any(INTERNAL in r.sources for r in rows) else KANIT, generic=not why)


# ---------------------------------------------------------------------------
# PK-6: compile sırası, dry-run test planı, rol bazında update / clean install
# ---------------------------------------------------------------------------
COMPILE_COLUMNS = ["Sıra", "Adım", "Detay", "Kapsam", "Kaynak"]
DRY_RUN_COLUMNS = ["Alan", "Test case", "Neden (Finding ID)", "Sorumlu", "Kaynak"]
INSTALL_COLUMNS = ["Rol", "Mevcut sürüm", "Yöntem", "OS gereksinimi", "Kaynak"]
_SRC_PCS7_README = "PCS 7 Readme, 4.4.1.3"


def compile_sequence(an) -> list[list[str]]:
    """Dry-run'da uygulanacak compile / download sırası (12 adım; sıra iç prosedür, kaynaklı kısımlar Readme'den).
    Satır: COMPILE_COLUMNS sırasıyla; projede uygulanmayan adımın Kapsam'ı 'Bu projede gerekmez (...)' yazar."""
    feats = _feats(an)
    apl = bool({"APL", "Basis"} & feats)
    has_as = bool(an.as_folders)
    has_os = bool(an.os_projects)
    sfc = bool(_findings(an, "LIB_SFC")) or "SFC" in feats
    no_as = "Bu projede gerekmez (AS block klasörü okunmadı)"
    no_os = "Bu projede gerekmez (OS projesi okunmadı)"
    as_scope = "Tüm AS" if has_as else no_as
    os_scope = "Tüm OS" if has_os else no_os
    apl_srcs = "APL Readme V10.0 SP2, 5.1.3; Basis Library Readme V10.0 SP2, 6.1.3"
    rows = [
        ("Update Block Types", "APL / Basis library update, ardından Update Block Types ve tüm block'ları tek versiyona getirme.",
         as_scope if apl else "Bu projede gerekmez (APL / Basis block'u yok)", apl_srcs),
        ("HW Config: save and compile", "Station'lar V10 ES'te açılır; HW Config save and compile (CPU properties kontrolü).",
         as_scope, f"{INTERNAL}; {SW_UPDATE}, 9.3.3"),
        ("NetPro: save and compile", "Connection / Local ID tutarlılığı için NetPro save and compile; hata varsa AS compile'dan önce giderilir.",
         as_scope, INTERNAL),
        ("Close Textual Interconnections", "V9.1 SP2 >= Update 4 -> V10.0 geçişinde Close Textual Interconnections = Yes.",
         as_scope if apl else "Bu projede gerekmez (APL / Basis block'u yok)", "APL Readme V10.0 SP2, 5.1.3"),
        ("AS: complete compile (CFC / SFC)", "CFC chart'lar için entire program compile"
         + ("; SFC system block'ları elle kopyalandıysa complete compile zorunlu." if sfc else "."),
         as_scope, (f"{SW_UPDATE}, 9.5; " if sfc else "") + apl_srcs),
        ("Generate module drivers", "Basis V10.x ara adımlarında 'generate module drivers' ile complete compile.",
         as_scope if apl else "Bu projede gerekmez (APL / Basis block'u yok)", "Basis Library Readme V10.0 SP2, 6.2.3"),
        ("AS: download", "Complete / changes / TCiR sınıfı AS bazında 'Download etkisi' tablosundan alınır.",
         as_scope, "roadmap.download_impact; " + INTERNAL),
        ("OS Project Editor", "Area -> OS ataması, compile seçenekleri ve server / standby / client dağılımı kontrol edilir.",
         os_scope, INTERNAL),
        ("OS: complete compilation", "APL / Basis V10.0 update'inde OS complete compilation.",
         os_scope, "APL Readme V10.0 SP2, 5.1.3 / 5.2.3"),
        ("Picture object generation", "Picture object update: @TemplateAPLVer10.PDL / @PCS7TypicalsAPLVer10.PDL + TemplateControl.cfg; "
         "block icon'lar yeniden üretilir.", os_scope, f"{SW_UPDATE}, 9.6.1"),
        ("OS: download", "Server / standby / client'lara dağıtım; redundant çiftte sıralı download.",
         os_scope, INTERNAL),
        ("Save and reorganize", "Multiproject save and reorganize, ardından archive (backup) alınır.", "Tüm proje", INTERNAL),
    ]
    return [[str(i), t, d, k, s] for i, (t, d, k, s) in enumerate(rows, 1)]


def dry_run_plan(an) -> list[list[str]]:
    """Dry-run test planı: yalnız bulgudan türeyen (kaynaklı) veya genel prosedür (iç) test case'leri.
    Satır: DRY_RUN_COLUMNS sırasıyla. Bulgusuz özellik için case üretilmez."""
    rows: list[list[str]] = []

    def add(area, case, check_ids=(), owner=OWNER_BOTH, base=(INTERNAL,)):
        fs = _findings(an, *check_ids) if check_ids else []
        if check_ids and not fs:
            return
        hit = _uniq(f.check_id for f in fs)
        srcs = _uniq(_refs(hit) + list(base)) if fs else list(base)
        rows.append([area, case, ", ".join(f.fid for f in fs if f.fid) or "-", owner, "; ".join(srcs)])

    dl = download_impact(an)
    _dry_run_process_head(an, add)
    if an.as_folders:
        add("AS", "Download sonrası CPU RUN durumu ve diagnostic buffer'da hata yok (AS bazında).")
        add("AS", "Update Block Types sonrası entire program compile hatasız; block interface farkları kontrol edilir.",
            ["LIB_INTERFACE", "LIB_APL_V8", "LIB_MIXED_VERSIONS"], OWNER_SIEMENS)
        if any(r.cls == DL_TCIR for r in dl):
            add("AS", "TCiR ile library update sonrası H-system sync durumu ve CPU'ların RUN-Redundant durumu.", (),
                OWNER_SIEMENS, tuple(_SRC_TCIR))
        add("AS", "SFC chart'ları start / stop / step geçişleri (system block'lar elle kopyalandıktan sonra).",
            ["LIB_SFC"], OWNER_SIEMENS)
        add("AS", "Custom block'ların fonksiyon testi (compile + davranış).", ["BLK_CUSTOM", "BLK_KNOW_HOW"])
        add("AS", "Update sonrası CPU properties (Local Data, clock, OB1 PIP, OB85) kontrolü.", ["HW_CPU_PROPS"],
            OWNER_SIEMENS)
        add("AS", "Değişen / halefi seçilen donanımın STOP-RUN geçişi ve HW diagnostic'i.",
            ["HW_RELEASED", "HW_RELEASED_DROPPED", "HW_DISCONTINUED", "HW_UNSUPPORTED_CP", "HW_ET200SP_IM",
             "HW_CPU_PRE_0499", "HW_CPU_EXT_DRIVER_FW", "HW_CPU_INT_PN"], OWNER_BOTH)
    if an.os_projects:
        add("OS", "AS ↔ OS connection'ları: tag değerleri, alarm ve archive akışı.")
        add("OS", "Faceplate ve picture'lar V10 template ile açılır; picture object / block icon'lar çalışır.")
        add("OS", "SFC visualization: chart listesi ve durum gösterimi.", ["SFC_VISU"])
        add("OS", "OPC bağlantıları: 3rd party OPC server veri alışverişi.", ["OPC_3RD_PARTY", "OS_OPC"])
        add("OS", "Arşiv segmentleri, SQL log ve (varsa) Process Historian aktarımı.", ["ARCHIVES", "CAS_PH"])
        add("OS", "Client içerik farkları: client'lar baz alınan OS ile aynı içeriğe sahip.", ["CONS_CLIENTS", "CONS_ES_SERVER"])
        if any(o.role == "standby" for o in an.os_projects):
            add("OS", "OS server ↔ standby redundancy ve sıralı download sonrası senkron durumu.")
    if any(is_h_station(s) for s in an.stations):
        add("AS", "H-system redundancy switchover (master / reserve değişimi) sırasında alarm ve veri sürekliliği.")
    add("F", "F program signature (collective signature) karşılaştırması; değiştiyse safety acceptance (re-validation).",
        ["LIB_F_SYSTEM"], OWNER_BOTH)
    add("F", "F-I/O modülleri HW'de görünüyor ve F-monitoring time / passivation davranışı.", ["HW_F_EXPORT_MISSING"], OWNER_BOTH)
    add("Haberleşme", "AS-AS / harici haberleşme (partner, Local ID, bağlantı durumu) çalışıyor.",
        ["COMM_STD", "COMM_AS_AS", "COMM_ID_CONFLICT", "COMM_PEER_UNREAD"])
    add("Haberleşme", "Modbus TCP / Siemens add-on block'ları ile cihaz veri alışverişi.", ["LIB_MODBUS_TCP"])
    add("Haberleşme", "3rd party GSD cihazları V10 ES'te kuruldu ve cihaz diagnostic'i çalışıyor.", ["HW_GSD_3RD_PARTY"])
    _dry_run_process_tail(an, add)
    return rows


def _dry_run_process_head(an, add) -> None:
    """Dry-run süreç adımları (hazırlık, baseline, migration). Kaynak yok = genel prosedür (iç); bulguya bağlı olanlar
    yalnız bulgu varsa. Sertifikasyon / kabul testi / eğitim adımı yok (kapsam dışı)."""
    has_as, has_os = bool(an.as_folders), bool(an.os_projects)
    add("Hazırlık", "Orijinal backup salt-okur saklanır (hash alınır); üzerinde çalışılmaz, hiçbir adım orijinale yazmaz.")
    add("Hazırlık", "Dry-run ayrı paket / klasör olarak açılır (orijinalin kopyası); canlı AS ve OS PC'lerine bağlantı yok.")
    add("Hazırlık", "Hedef sürüm (V10.0 SP2) kurulu ayrı ES hazırlanır; kurulum yöntemi rol bazında 'update / temiz kurulum' tablosundan alınır.",
        (), OWNER_BOTH)
    add("Hazırlık", "Multiproject kopyada retrieve edilir; retrieve hataları ve eksik dosya uyarıları kaydedilir.")
    if has_as:
        add("Baseline", "Baseline compile: mevcut sürümde her AS için entire program compile; hata ve uyarı sayısı AS bazında kaydedilir.")
        add("Baseline", "Baseline HW Config ve NetPro save and compile sonuçları (hata / uyarı) kaydedilir.")
        add("Baseline", "Baseline block listesi (tür, numara, sürüm, author, instance sayısı) ve symbol table dışa alınır.")
        add("Baseline", "Download etkisi (Ek A) AS bazında not edilir; dry-run sonuçları bununla karşılaştırılır.", (), OWNER_SIEMENS)
    if has_os:
        add("Baseline", "Baseline OS compile uyarıları ile picture / script / tag ve alarm sayıları kaydedilir.")
    add("Migration", "Project upgrade (migration) çalıştırılır; migration log'u tam saklanır.", (), OWNER_BOTH)
    add("Migration", "Migration log'undaki hata / uyarılar library ve interface bulgularıyla eşleştirilir.",
        ["LIB_APL_V8", "LIB_MIXED_VERSIONS", "LIB_INTERFACE", "LIB_LEGACY_AUTHOR"], OWNER_BOTH)
    add("Migration", "Master data'dan silinecek block'lar (OB_DIAG / OR_M_16 / OR_M_32) silinir, ardından library update yapılır.",
        ["LIB_MASTERDATA_DELETE"], OWNER_SIEMENS)
    add("Migration", "IM_DRV block'ları update öncesi system chart'tan taşınır.", ["IM_DRV"], OWNER_SIEMENS)
    add("Migration", "SFC system block'ları (FB245 / FB246 / FB300, FC240...250) elle kopyalanır; complete compile yapılır.",
        ["LIB_SFC"], OWNER_SIEMENS)
    if has_as or has_os:
        n = sum(1 for r in compile_sequence(an) if not r[3].startswith("Bu projede gerekmez"))
        add("Migration", f"Compile sırası tablosundaki {n} uygulanabilir adım sırayla uygulanır; her adımın hata / uyarı sonucu kaydedilir.",
            (), OWNER_BOTH)


def _dry_run_process_tail(an, add) -> None:
    """Dry-run sonrası baseline karşılaştırma ve kapanış adımları."""
    has_as, has_os = bool(an.as_folders), bool(an.os_projects)
    if has_as:
        add("Karşılaştırma", "Baseline karşılaştırma: block sayısı, numara, sürüm ve interface farkları baseline listesiyle çıkarılır.")
        add("Karşılaştırma", "Compile uyarı / hata sayısı baseline ile karşılaştırılır; yeni çıkan uyarılar tek tek incelenir.")
        add("Karşılaştırma", "Symbol table ↔ block klasörü farkları baseline ile karşılaştırılır.", ["BLK_SYMBOL_MISMATCH", "BLK_UNUSED"])
        add("Karşılaştırma", "Custom block compile uyarıları baseline ile karşılaştırılır; yeni uyarı kaynak ile düzeltilir.",
            ["BLK_CUSTOM", "BLK_KNOW_HOW"])
    if has_os:
        add("Karşılaştırma", "OS picture / script / tag ve alarm sayıları baseline ile karşılaştırılır.")
    add("Kapanış", "Dry-run'da çıkan sorunlar ve ölçülen compile / migration süreleri kaydedilir; saha uygulama planı güncellenir.")
    add("Kapanış", "'Teyit edilecek noktalar' listesindeki maddeler dry-run sonuçlarıyla güncellenir; kapananlar listeden düşer.", (), OWNER_BOTH)
    add("Kapanış", "Geri dönüş: orijinal backup'tan retrieve edilebildiği doğrulanır; dry-run paketi arşivlenir, orijinale geri yazılmaz.")


def install_mode_rows(an) -> list[list[str]]:
    """Rol bazında PC yazılımı: yerinde update mi, temiz kurulum mu (kural `report.DIRECT_UPDATE_RULE`: V9.1 SP2 ve V10.0
    yerinde, daha eski sıfırdan). Satır: INSTALL_COLUMNS sırasıyla (ES / OS server / OS client / PH)."""
    from .report import DIRECT_UPDATE_RULE
    fam = an.pcs7_family
    v = _ver(fam)
    src = f"{_SRC_PCS7_README}; {SW_UPDATE}, 4.3"
    if v is None:
        method = ("Sürüm okunamadı: V9.1 SP2 ve V10.0 yerinde güncellenir; daha eski sürümde Windows ve PCS 7 V10.0 SP2 "
                  "sıfırdan kurulur, proje upgrade edilir. Kurulu sürümü müşteriden al.")
    elif v < (9, 1):
        method = "Temiz kurulum: " + DIRECT_UPDATE_RULE
    elif v == (9, 1):
        method = ("V9.1 SP2 ise yerinde update; V9.1 / V9.1 SP1 ise temiz kurulum (Windows ve PCS 7 V10.0 SP2 sıfırdan, "
                  "proje upgrade). Servis paketi SIMATIC Manager'dan kontrol edilmeli.")
    else:
        method = "Yerinde update (V10.0 kurulumu)."
    roles = [("ES", "Windows 10 Enterprise LTSC 2019/2021 veya Windows 11 Enterprise LTSC 2024; central ES için server OS."),
             ("OS server", "Windows Server 2019/2022/2025; SQL Server 2019."),
             ("OS client", "Windows 10 Enterprise LTSC 2019/2021 veya Windows 11 Enterprise LTSC 2024."),
             ("PH (Process Historian)", "Windows Server 2019/2022/2025; SQL Server 2019.")]
    return [[r, fam or "okunamadı", method, req, src] for r, req in roles]


def _phase3(an) -> list:
    return [
        _from_checks(an, "Master data: eski block'ları sil", ["LIB_MASTERDATA_DELETE"]),
        _from_checks(an, "Master data ↔ AS block klasörü farkları", ["LIB_MASTERDATA_DIFF"]),
        _from_checks(an, "IM_DRV block'larını system chart'tan taşı", ["IM_DRV"]),
        _from_checks(an, "SFC için ayrılmış block numaraları (rename)", ["LIB_RESERVED_NUMBERS"]),
        _from_checks(an, "Eski library block'ları / PA_CPU / OS-AS APL şartı",
                     ["LIB_LEGACY_AUTHOR", "BLK_PA_CPU_MANUAL", "LIB_APL_MULTI_AS"]),
        _apl_procedure_step(an),
        _from_checks(an, "Logic Matrix kararı / library update", ["LIB_LOGIC_MATRIX"]),
        _tcir_step(an),
        _from_checks(an, "APL / Basis library update + Update Block Types", ["LIB_APL_V8", "LIB_MIXED_VERSIONS"],
                     detail="APL / Basis library update, Update Block Types ve tüm block'ları tek versiyona getirme; "
                            "ardından entire program compile (dry-run'da)."),
        _from_checks(an, "Interface'i değişen block tipleri", ["LIB_INTERFACE"]),
        _from_checks(an, "SFC system block'ları", ["LIB_SFC"]),
        _from_checks(an, "F-System (Failsafe Blocks)", ["LIB_F_SYSTEM"],
                     detail="F-library V1.3 veya üzeri olmalı; F-@ chart'lar silinmemeli; F block update / compile "
                            "signature'ı değiştirirse safety acceptance gerekir."),
        _from_checks(an, "Modbus TCP / haberleşme block'ları", ["LIB_MODBUS_TCP", "COMM_STD"]),
        _from_checks(an, "Runtime group FC'leri (64 KB)", ["BLK_FC_SIZE"]),
        _from_checks(an, "Custom block'lar: source + compile", ["BLK_CUSTOM", "BLK_KNOW_HOW"]),
        _from_checks(an, "Symbol table ↔ block klasörü / kullanılmayan block'lar", ["BLK_SYMBOL_MISMATCH", "BLK_UNUSED"]),
        _from_checks(an, "Büyük AS: compile / test süresi", ["AS_SIZE"]),
        _generic("HW Config / NetPro: save and compile",
                 "AS compile'dan önce HW Config ve NetPro save and compile; connection / Local ID hataları giderilir.",
                 sources=[INTERNAL]) if an.as_folders else None,
        _generic("Update sonrası CPU properties (bilgi)",
                 "Update sonrası CPU properties'te Local Data boyutu, Diagnostics/Clock ('In AS' = As slave, 'On MPI' = None), "
                 "OB1 process image ve OB85 ayarlarına bak.",
                 sources=(f"{SW_UPDATE}, 9.3.3",)),
    ]


def _phase4(an) -> list:
    steps = [
        _from_checks(an, "Baz alınacak OS projesi (ENG / SRV / OS PC kopyası)", ["CONS_ES_SERVER", "WINCC_DIFF"]),
        _from_checks(an, "Client içerik farkları", ["CONS_CLIENTS"]),
    ]
    if an.os_projects:
        steps.append(_generic("OS design ve picture object update",
                              "OS design 'WinCC 3D' olmalı (diğer design'lar PCS 7'de onaylı değil); picture object "
                              "update için @TemplateAPLVer10.PDL / @PCS7TypicalsAPLVer10.PDL + TemplateControl.cfg.",
                              sources=[f"{SW_UPDATE}, 9.6.1"]))
    if an.os_projects:
        steps.append(_generic("OS Project Editor ve picture object generation",
                              "AS compile + download sonrası OS Project Editor ayarları (area -> OS ataması) kontrol edilir; "
                              "picture object generation (block icon'lar) yeniden çalıştırılır; sonra OS compile.",
                              sources=[INTERNAL, f"{SW_UPDATE}, 9.6.1"]))
    steps += [
        _from_checks(an, "OPC / 3rd party OPC server", ["OPC_3RD_PARTY", "OS_OPC"]),
        _from_checks(an, "OS bağlantısı: named connection", ["OS_CONN_REDUNDANCY"]),
        _from_checks(an, "SFC visualization", ["SFC_VISU"]),
        _from_checks(an, "Arşiv: CAS → Process Historian", ["CAS_PH"], extra_sources=[f"{SW_UPDATE}, 9.8"]),
        _from_checks(an, "Arşiv segmentleri / SQL log", ["ARCHIVES"]),
    ]
    return steps


def _phase5(an) -> list:
    steps = []
    if an.as_folders:
        has_410 = any(re.match(r"6ES7 ?410-5H", o or "", re.I) for s in an.stations for o, _, _ in s.cpus)
        steps.append(_generic("AS: complete compile + download",
                              "Update Block Types sonrası complete compile + complete download"
                              + (" (CPU 410-5H'de TCiR)" if has_410 else "")      # TCiR adımıyla çelişmesin
                              + ". Download'da CPU local data yeterliliği kontrol edilmeli.",
                              sources=[INTERNAL], why_an=an, check_ids=["LIB_INTERFACE", "LIB_SFC", "BLK_FC_SIZE"]))
        steps.append(_download_step(an))
    steps.append(_from_checks(an, "Custom block fonksiyon testleri", ["BLK_CUSTOM"],
                              detail="Custom block'lar için dry-run'da compile ve fonksiyon testi (AS bazında)."))
    steps.append(_from_checks(an, "F-System: safety acceptance", ["LIB_F_SYSTEM"],
                              detail="F program signature'ı değiştiyse safety acceptance (re-validation) yapılmalı.",
                              owner=OWNER_BOTH))
    if an.os_projects:
        sfc = bool(_findings(an, "SFC_VISU"))
        steps.append(_generic("OS compile + download",
                              "OS compile ve download" + (" ('SFC visualization' işaretli)" if sfc else "")
                              + "; server / standby / client'lara dağıtım.",
                              sources=[INTERNAL], why_an=an, check_ids=["SFC_VISU"]))
    if [o for o in an.os_projects if o.role in ("server", "standby")] and any(o.role == "standby" for o in an.os_projects):
        steps.append(_generic("Redundant OS: sıralı download",
                              "Redundant OS çiftine iki server aynı anda download edilmez; sıralı complete download, ardından "
                              "yeni archive segment / redundancy durumu kontrolü (iç doküman: redundant OS download donma analizi).",
                              sources=[INTERNAL], owner=OWNER_BOTH))
    steps.append(_generic("Save and reorganize + final backup",
                          "Dry-run sonunda multiproject save and reorganize, ardından archive (backup) alınır.",
                          sources=[INTERNAL]))
    fat = ["AS ↔ OS connection'ları", "alarm ve archive", "faceplate / picture'lar"]
    from .readiness import is_h_station          # H sayımının tek kaynağı
    if any(is_h_station(s) for s in an.stations):
        fat.append("H-system redundancy switchover")
    if [o for o in an.os_projects if o.role == "standby"]:
        fat.append("OS server ↔ standby redundancy")
    if _findings(an, "OPC_3RD_PARTY", "OS_OPC"):
        fat.append("OPC bağlantıları")
    if _findings(an, "COMM_STD", "COMM_AS_AS", "LIB_MODBUS_TCP"):
        fat.append("AS-AS / harici haberleşme")
    if "F-System" in _feats(an):
        fat.append("F-I/O ve safety fonksiyonları")
    steps.append(_generic("FAT / SAT kontrol listesi", "Test edilecekler: " + ", ".join(fat) + ".", sources=[INTERNAL],
                          owner=OWNER_BOTH))
    return steps


_BUILDERS = {"P0": _phase0, "P1": _phase1, "P2": _phase2, "P3": _phase3, "P4": _phase4, "P5": _phase5}


def build_roadmap(an) -> list[Phase]:
    """Sıralı fazlar; boş faz dönmez. Bir faz üretilemezse (beklenmeyen veri) hata adımı + an.warnings."""
    out = []
    for pid, title in PHASES:
        try:
            steps = [s for s in _BUILDERS[pid](an) if s is not None]
        except Exception as e:  # noqa: BLE001 - gerçek backup'ta çökme yok
            if hasattr(an, "warnings"):
                an.warnings.append(f"Yol haritası {pid}: {e}\n{traceback.format_exc()}")
            steps = [Step("", "Bu faz otomatik üretilemedi", f"hata: {e}", sources=[INTERNAL], confidence=CIKARIM,
                          generic=True)]
        if not steps:
            continue
        for i, s in enumerate(steps, 1):
            s.id = f"{pid}-{i:02d}"
        out.append(Phase(pid, title, steps))
    return out


def roadmap_rows(an, phases: list[Phase] | None = None) -> list[list[str]]:
    """ROADMAP_COLUMNS sırasıyla satırlar (başlık hariç)."""
    phases = phases if phases is not None else build_roadmap(an)
    return [[f"{p.id} {p.title}", s.id, s.title, s.detail, ", ".join(s.why) or "-", s.owner,
             "BLOCKER" if s.blocking else "-", ", ".join(s.scope) or "-", "; ".join(s.sources) or "-",
             "genel" if s.generic else "bulgu"] for p in phases for s in p.steps]


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------

def _leaf(s) -> str:
    """Kaynak etiketinde mutlak yol yerine sadece klasör / zip adı."""
    x = str(s or "").strip().replace("\\", "/").rstrip("/")
    return x.rsplit("/", 1)[-1] or x


def _title(an) -> str:
    fam = an.pcs7_family or "mevcut sürüm"
    return f"Upgrade yol haritası {fam} → {an.target.replace('SP', ' SP')}"


def extra_tables(an) -> list[tuple[str, list[str], list[list[str]]]]:
    """yol_haritasi ek tabloları: compile sırası, dry-run test planı, rol bazında update / clean install (boş olmayanlar)."""
    out = []
    for title, cols, fn in (("Compile sırası (dry-run)", COMPILE_COLUMNS, compile_sequence),
                            ("Dry-run test planı", DRY_RUN_COLUMNS, dry_run_plan),
                            ("PC yazılımı: update / temiz kurulum (rol bazında)", INSTALL_COLUMNS, install_mode_rows)):
        try:
            rows = fn(an)
        except Exception as e:  # noqa: BLE001 - gerçek backup'ta çökme yok
            if hasattr(an, "warnings"):
                an.warnings.append(f"Yol haritası ek tablo '{title}': {e}\n{traceback.format_exc()}")
            continue
        if rows:
            out.append((title, cols, rows))
    return out


def render_markdown(an, phases: list[Phase] | None = None) -> str:
    phases = phases if phases is not None else build_roadmap(an)
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = [f"# {_title(an)}", "",
             f"Proje: {an.project_name} · Kaynak: {_leaf(an.source)}",
             "",
             "Her adım bir bulgudan (Finding ID, ayrıntı: rapor / Excel 'Bulgular') veya manual kuralından gelir. "
             f"'{INTERNAL}' kaynaklı adımlar standart iş akışıdır.", ""]
    for p in phases:
        lines += [f"## {p.id} · {p.title}", "",
                  "| ID | Adım | Detay | Neden | Sorumlu | Kapsam | Kaynak |",
                  "|---|---|---|---|---|---|---|"]
        for s in p.steps:
            t = ("**BLOCKER** " if s.blocking else "") + s.title + (" (genel)" if s.generic else "")
            lines.append("| " + " | ".join(cell(x) for x in (s.id, t, s.detail, ", ".join(s.why) or "-", s.owner,
                                                               ", ".join(s.scope) or "-", "; ".join(s.sources))) + " |")
        lines.append("")
    for title, cols, rows in extra_tables(an):
        lines += [f"## {title}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(cell(x) for x in r) + " |" for r in rows]
        lines.append("")
    return "\n".join(lines)


_EXTRA_CSS = """
.path { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin: 10px 0 4px; }
.path span { background: var(--deep-blue); color: var(--white); padding: 3px 12px; border-radius: 12px; font-weight: 700; }
.path i { color: var(--petrol); font-style: normal; font-weight: 700; }
.step-id { font-family: Consolas, monospace; white-space: nowrap; }
.gen { color: var(--deep-blue-500); font-size: 12px; }
.fid { font-family: Consolas, monospace; font-size: 12px; }
"""

_MIN_CSS = """
body { margin: 0; background: #F3F3F0; color: #000028; font-family: "Segoe UI", Arial, sans-serif; font-size: 14px; }
header { background: #000028; color: #fff; padding: 24px 40px; border-bottom: 4px solid #009999; }
main { max-width: 1200px; margin: 0 auto; padding: 24px 40px; }
section { background: #fff; padding: 16px 24px; margin: 0 0 18px; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th { text-align: left; border-bottom: 2px solid #000028; padding: 6px 8px; }
td { border-bottom: 1px solid #9999A9; padding: 6px 8px; vertical-align: top; }
.badge { padding: 1px 8px; border-radius: 10px; font-size: 12px; font-weight: 700; color: #fff; }
.badge.high { background: #D72339; } .badge.medium { background: #E9A000; color: #000028; }
.badge.ok { background: #00A36E; } .badge.neutral { background: #66667E; } .badge.low { background: #009999; }
:root { --deep-blue: #000028; --white: #fff; --petrol: #009999; --deep-blue-500: #66667E; }
"""


def _css() -> str:
    try:
        from .report import _css as report_css
        return report_css() + _EXTRA_CSS
    except Exception:  # noqa: BLE001 - report.py yoksa / değişmişse minimal stil
        return _MIN_CSS + _EXTRA_CSS


def _badge(v: str) -> str:
    try:
        from .report import badge_class
        cls = badge_class(v)
    except Exception:  # noqa: BLE001
        cls = {"KANIT": "ok", "ÇIKARIM": "medium", "BLOCKER": "high"}.get(v)
    e = html.escape(v)
    return f'<span class="badge {cls}">{e}</span>' if cls else e


def render_html(an, phases: list[Phase] | None = None, meta=None) -> str:
    phases = phases if phases is not None else build_roadmap(an)
    e = html.escape
    fam = an.pcs7_family or "mevcut sürüm"
    customer = (getattr(meta, "customer", "") or an.project_name)
    path = staged_path_from(an.pcs7_family)
    n_steps = sum(len(p.steps) for p in phases)
    n_block = sum(1 for p in phases for s in p.steps if s.blocking)
    kpis = [(str(len(phases)), "Faz"), (str(n_steps), "Adım"), (str(n_block), "BLOCKER")]
    toc = "".join(f'<a href="#{p.id}">{e(p.id)} {e(p.title)}</a>' for p in phases)
    body = [
        '<section><div class="topline">YOL HARİTASI</div><h2>Özet</h2>'
        '<div class="kpis">' + "".join(f"<div class='kpi'><b>{e(v)}</b><span>{e(k)}</span></div>" for v, k in kpis) + "</div>"
        '<div class="path"><span>' + e(fam) + "</span>" + "".join(f"<i>→</i><span>{e(x)}</span>" for x in path) + "</div>"
        f'<div class="note"><b>Not:</b> Her adım bir bulgudan (Finding ID; ayrıntı rapor / Excel \'Bulgular\') veya manual '
        f"kuralından gelir. '{e(INTERNAL)}' kaynaklı adımlar standart iş akışıdır.</div></section>"
    ]
    for p in phases:
        rows = []
        for s in p.steps:
            title = (_badge("BLOCKER") + " " if s.blocking else "") + f"<b>{e(s.title)}</b>" \
                + (' <span class="gen">(genel)</span>' if s.generic else "")
            rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in (
                f'<span class="step-id">{e(s.id)}</span>', title, e(s.detail),
                f'<span class="fid">{e(", ".join(s.why) or "-")}</span>', e(s.owner), e(", ".join(s.scope) or "-"),
                e("; ".join(s.sources)))) + "</tr>")
        widths = [6, 18, 36, 10, 10, 8, 12]
        cols = "".join(f'<col style="width:{w}%">' for w in widths)
        head = "".join(f"<th>{h}</th>" for h in ("ID", "Adım", "Detay", "Neden", "Sorumlu", "Kapsam", "Kaynak"))
        body.append(f'<section id="{e(p.id)}"><div class="topline">FAZ {e(p.id[1:])}</div><h2>{e(p.title)}</h2>'
                    f'<div class="tw"><table><colgroup>{cols}</colgroup><thead><tr>{head}</tr></thead>'
                    f"<tbody>{''.join(rows)}</tbody></table></div></section>")
    for title, cols, rows in extra_tables(an):
        head = "".join(f"<th>{e(h)}</th>" for h in cols)
        trs = "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in rows)
        body.append(f'<div class="ek" style="background:#fff;padding:16px 24px;margin:0 0 18px"><h2>{e(title)}</h2>'
                    f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{trs}</tbody></table></div></div>')
    classification = getattr(meta, "classification", "Restricted") if meta else "Restricted"
    return f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Yol Haritası – {e(customer)}</title>
<style>{_css()}</style></head>
<body>
<header><div class="topline">{e(customer)} &nbsp;|&nbsp; SIMATIC PCS 7</div>
<h1>{e(_title(an))}</h1>
<div class="sub">Analiz sonucundan üretilen sıralı upgrade yolu · Kaynak: {e(_leaf(an.source))}</div></header>
<nav>{toc}</nav>
<main>{''.join(body)}</main>
<footer>{e(classification)} · pcs7_analyzer {e(getattr(an, 'tool_version', ''))} · Otomatik üretilmiştir.</footer>
</body></html>
"""


def write_roadmap(an, out_dir, meta=None) -> Path:
    """yol_haritasi.html + yol_haritasi.md yazar; html yolunu döner."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    phases = build_roadmap(an)
    (out / "yol_haritasi.md").write_text(render_markdown(an, phases), encoding="utf-8")
    p = out / "yol_haritasi.html"
    p.write_text(render_html(an, phases, meta), encoding="utf-8")
    return p


__all__ = ["Phase", "Step", "PHASES", "ROADMAP_COLUMNS", "INTERNAL", "build_roadmap", "roadmap_rows", "render_markdown",
           "render_html", "write_roadmap", "DownloadRow", "DOWNLOAD_CLASSES", "DOWNLOAD_COLUMNS", "download_impact",
           "download_impact_rows", "download_impact_summary", "compile_sequence", "dry_run_plan", "install_mode_rows",
           "extra_tables", "COMPILE_COLUMNS", "DRY_RUN_COLUMNS", "INSTALL_COLUMNS"]
