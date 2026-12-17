"""
Rapor: Analysis -> doküman modeli -> HTML / Markdown / JSON (Word: word.py).

Doküman yapısı son rapor şablonunu izler:
  ÖZET        Sonuç başlığı, sonuç paragrafı, Tablo 1 (Konu / Durum / Not)
  PROJE ENVANTERİ  Proje bilgileri (maddeler), Tablo 2 AS envanteri, Tablo 3 OS yapısı, Tablo 4 Yazılım içeriği
  RİSKLER     Zorluklar (Tablo 5: Konu / Etki / Açıklama, AS bazında gruplu)
  Referans dokümanlar
  (full=True: + Teklif öncesi netleşmesi gerekenler + Ek A/B detaylar; HTML/Markdown çalışma raporu)
Metinde **kalın** işaretlemesi kullanılabilir; tablo hücresinde satır sonu = yeni paragraf.
"""
from __future__ import annotations

import copy
import html
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date
from enum import Enum
from pathlib import Path

from . import confirm, docrefs
from .confirm import ConfirmItem
from .fmt import fmt_date, fmt_num
from .analyze import Analysis, author_version, ph_label, staged_path_from
from .checks import CHECKS
from .model import Confidence, Finding, Severity
from .mlfb_info import describe
from .parsers.subblk import lang_name

# ---------------------------------------------------------------------------
# Doküman modeli
# ---------------------------------------------------------------------------


@dataclass
class Topline:
    text: str


@dataclass
class Heading:
    level: int
    text: str
    fold: bool = False   # HTML: level-1 bölüm kapalı <details> (ekler; ilk ekran kısa kalsın). Word / MD yok sayar.


@dataclass
class Para:
    text: str


@dataclass
class Note:
    text: str


@dataclass
class Bullets:
    items: list[str]


@dataclass
class Table:
    headers: list[str]
    rows: list[list[str]]
    caption: str = ""
    badge_cols: list[int] = field(default_factory=list)   # durum/etki sütunları (HTML rozet, Word kalın)
    widths: list[int] = field(default_factory=list)       # yüzde; boşsa eşit
    row_ids: list[list[str]] = field(default_factory=list)  # satır başına Finding ID'leri (report_ir / QA)


@dataclass
class ReportMeta:
    author: str = ""
    department: str = ""
    date: str = field(default_factory=lambda: date.today().isoformat())
    customer: str = ""        # kapak üst satırı, ör. "POLİPORT & POLİSAN7"
    classification: str = "Restricted"


STATUS_OK = "Uygun"
STATUS_ATTN = "Dikkat"
STATUS_DETAIL = "Aksiyon gerekli"
STATUS_CHANGE = "Aksiyon gerekli"
STATUS_NOT_CHECKED = "Kontrol edilmedi"
STATUS_CONFIRM = "Dikkat"

REFERENCES = [
    ["[1]", "SIMATIC PCS 7 Software update V10.0 SP2, Service Manual", "A5E52547272-AD", "06/2026"],
    ["[2]", "SIMATIC PCS 7 Released Modules (V10.0 SP2), List Manual", "A5E52547920-AD", "07/2026"],
    ["[3]", "SIMATIC PCS 7 Basis Library Readme V10.0 SP2 (Online)", "A5E55678980-AA", "07/2026"],
    ["[4]", "SIMATIC PCS 7 Software update with utilization of new functions V9.1, Service Manual", "A5E50318285-AA", "02/2021"],
    ["[5]", "SIMATIC PCS 7 Advanced Process Library Readme V10.0 SP2 (Online)", "A5E55664721-AA", "2026"],
    ["[6]", "SIMATIC PCS 7 Software update without utilization of new functions (V7.1 SP4 - V8.1 SP1), Service Manual", "A5E32786218-AB", "03/2015"],
    ["[7]", "SIMATIC PCS 7 Licenses and configuration limits (V10.0), Function Manual", "A5E52546770-AA", "07/2024"],
    ["[8]", "SIMATIC PCS 7 Released Modules (V9.1), List Manual", "A5E50382290-AB", "07/2021"],
    ["[9]", "SIMATIC PCS 7 FAQ 38855207: Minimum PO requirement depending on memory", "38855207", "-"],
]

GENERIC_OPEN_ITEMS = [
    "Lisans envanteri (ES / OS server / client / Web / PH)",
    "AS bazında izin verilen duruş süreleri",
    "OS PC'lerindeki 3rd party yazılımlar",
]
NETPRO_OPEN_ITEM = "NetPro bağlantıları ve PC station konfigürasyonları (backup'tan okunamadı)"


def generic_open_items(an) -> list[str]:
    """Genel açık konular; NetPro / PC station maddesi yalnız backup'tan okunamadıysa (an.netpro boş / yok)."""
    items = list(GENERIC_OPEN_ITEMS)
    if not getattr(an, "netpro", None):
        items.insert(2, NETPRO_OPEN_ITEM)
    return items

SITE_COMPACT_MAX = 8      # çalışma raporunda saha doğrulama planı: ilk 8 madde, kalanı Excel 'Saha_Dogrulama'
FULL_LIST_MAX = 10   # çalışma raporu (HTML/MD): uzun listelerde gösterilen satır; kalanı Excel sayfasına işaret

_SEV_ORDER = [Severity.LOW, Severity.MEDIUM, Severity.HIGH]

# Zorluklar tablosu gruplaması: check id -> (grup etiketi, sıra). {as} = bulgunun AS'i.
GROUPS = {
    "HW_RELEASED": ("AS hardware", 10),
    "LIB_F_SYSTEM": ("{as} F-System", 20), "HW_F_EXPORT_MISSING": ("{as} F-System", 20),
    "AS_SIZE": ("{as} opsiyonları", 30), "LIB_LOGIC_MATRIX": ("{as} opsiyonları", 30), "LIB_SFC": ("{as} opsiyonları", 30),
    "LIB_MODBUS_TCP": ("{as} opsiyonları", 30), "LIB_PCS7_V71": ("{as} opsiyonları", 30),
    "LIB_MIXED_VERSIONS": ("{as} opsiyonları", 30), "IM_DRV": ("{as} opsiyonları", 30),
    "LIB_INTERFACE": ("Block interface değişiklikleri", 45), "HW_BOX_RTX": ("AS hardware", 10),
    "LIB_STD_LIB": ("Eski PCS 7 Standard Library", 35),
    "LIB_APL_V8": ("Library update (APL)", 40),
    "BLK_CUSTOM": ("Custom block'lar", 50), "COMM_AS_AS": ("Custom block'lar", 50),
    "COMM_HIDDEN": ("Tanımsız haberleşme", 48), "COMM_ID_CONFLICT": ("Haberleşme (AS-AS)", 49),
    "COMM_PEER_MISMATCH": ("Haberleşme (AS-AS)", 49), "COMM_PEER_UNREAD": ("Haberleşme (AS-AS)", 49), "PROJ_STANDARD": ("Proje standart sınıfı", 52),
    "BLK_SYMBOL_MISMATCH": ("Custom block'lar", 50), "BLK_UNUSED": ("Custom block'lar", 50),
    "OS_OPC": ("OS migration", 60), "OS_MIGRATION_VOLUME": ("OS migration", 60),
    "CONS_ES_SERVER": ("ENG / SRV / Client tutarlılığı", 70), "CONS_CLIENTS": ("ENG / SRV / Client tutarlılığı", 70),
    "WINCC_DIFF": ("ENG / SRV / Client tutarlılığı", 70),
    "OPC_3RD_PARTY": ("3rd party OPC", 72), "OS_CONN_REDUNDANCY": ("OS bağlantısı (redundans)", 74),
    "SFC_VISU": ("SFC görselleştirme", 76), "ARCHIVES": ("Arşivler", 86),
    "LICENSES": ("Lisanslar", 80),
    "CAS_PH": ("Arşiv (CAS / PH)", 85),
    "HW_GSD_3RD_PARTY": ("3rd party GSD", 90),
    "LIB_MASTERDATA_DELETE": ("Diğer notlar", 99), "OS_PO_INCREASE": ("Diğer notlar", 99),
    "LIB_MASTERDATA_DIFF": ("Diğer notlar", 99),
    # Yeni donanım kontrolleri: "AS hardware" satırında toplanır
    "HW_CPU_PRE_0499": ("AS hardware", 10), "HW_CPU_EXT_DRIVER_FW": ("AS hardware", 10),
    "HW_CPU_INT_PN": ("AS hardware", 10), "HW_ET200SP_IM": ("AS hardware", 10),
    "HW_UNSUPPORTED_CP": ("AS hardware", 10), "HW_DIAG_REPEATER": ("AS hardware", 10),
    "HW_AS_RTX": ("AS hardware", 10), "HW_CPU410_FW_TCIR": ("AS hardware", 10),
    "HW_CPU_RT_SFC78": ("AS hardware", 10), "HW_APL_S7400_ONLY": ("AS hardware", 10),
    "HW_FF_AB7000": ("AS hardware", 10), "HW_DISCONTINUED": ("AS hardware", 10),
    # Library / block
    "LIB_APL_MULTI_AS": ("Library update (APL)", 40), "LIB_LEGACY_AUTHOR": ("Eski PCS 7 Standard Library", 35),
    "LIB_RESERVED_NUMBERS": ("Custom block'lar", 50), "BLK_PA_CPU_MANUAL": ("{as} opsiyonları", 30),
}
_CONS_PREFIX = {"CONS_ES_SERVER": "OS projeleri", "CONS_CLIENTS": "Client'lar",
                "WINCC_DIFF": "Tag / alarm"}

SLAVE_FAMILY = [
    (r"^6ES7 ?152-", "ET 200iSP"), (r"^6ES7 ?153-", "ET 200M"), (r"^6ES7 ?151-", "ET 200S"),
    (r"^6ES7 ?155-", "ET 200SP / ET 200M"), (r"^6ES7 ?157-", "DP/PA Link"), (r"^PAYLINK", "Y-Link / PA Link"),
    (r"^6ES7 ?154-", "ET 200pro"), (r"^6SL3", "SINAMICS"), (r"^6ES7 ?15[0-9]-", "ET 200"),
]


def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def title_name(name: str) -> str:
    """Kapak / başlık proje adı: uçlardaki ayırıcılar ('_', '-', '.') atılır, Türkçe-güvenli büyük harf ('tesis_' -> 'TESİS';
    'i' -> 'İ', 'ı' -> 'I'). Ad içindeki ayırıcılar korunur."""
    t = re.sub(r"\s+", " ", name or "").strip(" _-.")
    return tr_upper(t or (name or ""))


def _fmt_list(items, n=6) -> str:
    items = [str(i) for i in items]
    if not items:
        return "-"
    s = ", ".join(items[:n])
    return s + (f" … (+{len(items) - n})" if len(items) > n else "")


# Kullanıcıya gösterilen metinde dosya / alan adı yerine işlev adı (ana bölümler). Dosya yolu Kaynak sütununda kalır.
_PLAIN_TERMS = (
    ("Info.LicCount", "WinCC lisans sayacı"),
    ("CPU_RT var", "CPU runtime block'u (CPU_RT) kullanılıyor"),
    ("objects.dat", "SFC chart verisi"),
    ("iç prosedürümüz gereği", "kademeli geçiş gereği"),
    ("iç prosedür", "kademeli geçiş"),
)


def _plain(text):
    """Dahili terimleri sade ifadeyle değiştirir (str değilse olduğu gibi)."""
    if not isinstance(text, str):
        return text
    for a, b in _PLAIN_TERMS:
        if a in text:
            text = text.replace(a, b)
    return text


def _more(n_rest: int, sheet: str, what: str = "satır") -> str:
    return f"… +{n_rest} {what} daha: Excel '{sheet}' sayfası"


def _cap_rows(rows: list, sheet: str, n: int = FULL_LIST_MAX, ncols: int | None = None) -> list:
    """İlk `n` satır + (fazlası varsa) Excel sayfasına işaret eden son satır."""
    if len(rows) <= n:
        return rows
    ncols = ncols or (len(rows[0]) if rows else 1)
    return rows[:n] + [[_more(len(rows) - n, sheet)] + ["" for _ in range(ncols - 1)]]


def _b(lst):
    return [x.rsplit("/", 1)[-1] for x in lst]


def _sev_range(fs: list[Finding]) -> str:
    sv = sorted({f.severity for f in fs}, key=_SEV_ORDER.index)
    return sv[0].value if len(sv) == 1 else f"{sv[0].value}–{sv[-1].value}"


def _worst(fs: list[Finding]) -> Severity:
    return max((f.severity for f in fs), key=_SEV_ORDER.index)


# ---------------------------------------------------------------------------
# Bölüm içerikleri
# ---------------------------------------------------------------------------

def verified_view(an: Analysis) -> Analysis:
    """Ana tablolar için Analysis görünümü: yalnız doğrulanmış (HIGH) bulgular. Doğrulanmamışlar teyit bölümüne gider."""
    if all(f.verified for f in an.findings):
        return an
    v = copy.copy(an)
    v.findings = [f for f in an.findings if f.verified]
    v.all_findings = list(an.findings)        # kapsam notları için (ör. F-I/O export'ta yok: 'tüm modüller' denmez)
    return v


CONFIRM_HTML_MAX = 40      # HTML / MD / Word teyit bölümünde gösterilen madde; tamamı Excel 'Teyit_Edilecekler'


def _clean_status(s: str) -> str:
    """Eşleme durumundaki belirsizlik ekini atar ('bulunamadı, teyit edilmeli' -> 'bulunamadı')."""
    return re.sub(r",?\s*teyit (edilmeli|gerekli)", "", str(s)).strip()


def is_accessory(m) -> bool:
    """Released Modules listesinde ayrıca yer almayan aksesuar (H-Sync modülü / sync kablosu; released_modules.ACCESSORIES)."""
    return "aksesuar" in (getattr(m, "note", "") or "").lower()


def hw_status(m) -> str:
    """HwMatch -> kullanıcıya görünen durum. Aksesuar 'bulunamadı' yazılmaz: HW_Ozet / envanter ile aynı ifade
    (hw_view.ACCESSORY_STATUS) ve 'AS hardware' bulgusundaki sayıma girmez (checks HW_RELEASED aksesuarı hariç tutar)."""
    if is_accessory(m):
        from .hw_view import ACCESSORY_STATUS
        return ACCESSORY_STATUS
    return _clean_status(m.status)


def module_model(an, order: str) -> str:
    """Model / açıklama: Released Modules listesi -> projenin HW Config adı -> MLFB ailesi (hw_view / envanter ile aynı öncelik;
    aynı MLFB'ye rapor, Excel ve envanterde farklı model adı yazılmaz)."""
    from .mlfb_info import SRC_FAMILY
    desc, src = describe(order)
    if desc and src != SRC_FAMILY:
        return desc
    for s in getattr(an, "stations", []) or []:
        n = (getattr(s, "names", None) or {}).get(order)
        if n:
            return n
    return desc


def callers_basis_text(b, c) -> str:
    """Custom block'un çağıran bilgisi: önce interface'ten okunan multi-instance çağıranlar (kesin); XUTILS çağıranları yalnız
    referans verisi güncel / kapsamlıysa, 'çağıran bilgisi referans verisinden (tarih, kapsam %)' notuyla."""
    from .parsers.xutils import callers_text, fc_callers_text
    parts = []
    mi = (getattr(b, "multi_instances", None) or {}).get(f"{c.kind}{c.number}")
    if mi:
        parts.append("multi-instance: " + ", ".join(mi[:4]) + (f" +{len(mi) - 4}" if len(mi) > 4 else ""))
    if not getattr(b, "callers_stale", False):
        x = callers_text(b, c.number) if c.kind == "FB" else fc_callers_text(b, c.number) if c.kind == "FC" else ""
        if x:
            parts.append(x + (f"; {b.callers_note}" if getattr(b, "callers_note", "") else ""))
    return "; ".join(parts)


def _extra_confirm(an: Analysis) -> list[ConfirmItem]:
    """Rapor katmanında ana tablodan çıkarılan, doğrulanmamış bilgiler (tanınmayan author, belirsiz eşleme, çağıranlar …)."""
    out: list[ConfirmItem] = []
    auth_by_as = {b.as_label: b.unknown_authors for b in an.as_folders if b.unknown_authors}
    # Tanınmayan author'lar teyit maddesi değil: Opsiyon tablosunda ve block listelerinde yazılı (kullanıcı kararı, 2026-12-10)
    for b in an.block_folders:
        for c in b.custom_blocks:
            txt = callers_basis_text(b, c)
            if txt:
                out.append(ConfirmItem(f"{b.as_label} {c.kind}{c.number} {c.name or ''}".strip(),
                                       f"Çağıran FC/OB'leri ({txt}) kaynak kodda kontrol et; recompile sonrası fonksiyon testi yap.",
                                       b.info.path))
    # (PCS 7 sürümü, block klasörü eşlemesi, OS rolü, açık konular, kontrol edilemeyenler: `confirm.collect` kapsar)
    for v in an.versions:
        if v.confidence == Confidence.LOW.value:
            out.append(ConfirmItem(f"{v.item} sürümü", f"{v.value} değerini kaynak dosyada doğrula.", v.source))
    for w in an.warnings:
        if not confirm.is_clean(w):
            out.append(ConfirmItem("Uyarı", _first_sentence(w, 40)))
    cross = list(getattr(an, "cfc_chart_cross", None) or [])
    for x in cross:       # export ↔ DOTS02 chart sayısı farkı: tek teyit (confirm 'cfc_chart_count')
        if x.get("match") is False:
            pre = f"{ph_label(x['project_dir'])}: " if len(cross) > 1 else ""
            out.append(ConfirmItem("Chart sayısı", f"{pre}Chart sayısı: export {x['export_charts']}, proje {x['ph_charts']}; "
                                                   "export tarihi güncel mi?", "Global/*_PS.csv"))
    for r in quote_rows(an)[1]:
        out.append(ConfirmItem(f"Teklif girdisi: {r[0]}", f"{r[1]} değerini doğrula ({r[2]})."))
    for r in coverage_rows(an)[1]:
        out.append(ConfirmItem(f"Backup içeriği: {r[0]}", f"{r[3]}."))
    if an.diag is not None:
        for f in an.diag.findings:
            if f.confidence != "KANIT":
                out.append(ConfirmItem(f"Diagnostics: {f.title}", f"{f.detail} — log kaydını doğrula.", f.source))
    if an.blockmap is not None:
        lib_dirs = {b.info.path for b in an.block_folders if getattr(b.info, "is_library", False)}
        for lk in an.blockmap.links:
            if lk.confidence != "KANIT" and lk.block_folder not in lib_dirs:   # library programının CPU'su yoktur
                out.append(ConfirmItem(f"S7 program {lk.program_name or lk.program_id}",
                                       f"CPU / station eşlemesini ({lk.cpu_name or '-'} / {lk.station_name or '-'}) HW Config'te doğrula.",
                                       lk.block_folder or ""))
    from . import licenses
    for topic, action in licenses.build_view(an).confirm:
        out.append(ConfirmItem(topic, action))
    from . import netpro_view
    for topic, action, where in netpro_view.confirm_items(getattr(an, "netpro", None)):
        out.append(ConfirmItem(topic, action, where))
    return out


def confirm_items(an: Analysis) -> list[ConfirmItem]:
    """Teyit bölümü maddeleri: confirm.collect + doğrulanmamış bulguların aksiyonları + rapor katmanı maddeleri (tekrarsız)."""
    items: list[ConfirmItem] = list(confirm.collect(an))       # doğrulanmamış bulgular + açık konular + durum belirsizlikleri
    items += confirm.prune(an, _extra_confirm(an))
    ist = getattr(an, "isterler", None)
    if ist is not None:                                        # müşteri isterleri: farklar eklenir, cevaplanan konular düşer
        from .isterler import diff_items, drop_answered
        items += [ConfirmItem(t, a) for t, a in diff_items(an, ist)]
        items = drop_answered(ist, items, topic=lambda i: i.topic)
    seen, out = set(), []
    for it in _merge_confirm(an, items):
        it = ConfirmItem(it.topic, _user_text(it.action), it.where)
        k = it.action.strip().lower()
        if k not in seen:
            seen.add(k)
            out.append(it)
    return confirm.consolidate(out)         # konu bazında birleşik, aksiyon sahibine göre gruplu (Müşteri / Siemens / Ekip)


# Araç içi ifadeler (kullanıcı çıktısında olmaz): parametre / dosya yolu / check ID
_TOOL_TEXT = [
    (re.compile(r"\s*\(\s*--manual\s*,\s*existing_licenses\s*\)"), ""),
    (re.compile(r"--manual\b"), "manuel giriş"),
    (re.compile(r"\bexisting_licenses\b"), "mevcut lisanslar"),
    (re.compile(r"\s*\(?\bdata/[\w.<>\-]+\.csv\)?"), ""),
    (re.compile(r"\bdata/[\w.<>\-]+\.csv\b"), "referans veri dosyası"),
]


def _user_text(s: str) -> str:
    for pat, rep in _TOOL_TEXT:
        s = pat.sub(rep, s)
    ids = {c.id for c in CHECKS}                                    # check ID (yalnız bilinenler: author / block adları silinmez)
    s = re.sub(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b", lambda m: "" if m.group(0) in ids else m.group(0), s)
    return re.sub(r"\s{2,}", " ", s).replace(" .", ".").replace(" ;", ";").strip()


_MERGED = (("Know-how protection", "Know-how protection",
            "Korumalı block'ların FC çağrılarını SIMATIC Manager'da Cross-reference ile kontrol et."),
           ("AS-AS haberleşme", "AS-AS haberleşme",
            "AS-AS haberleşme block'larının karşı tarafını (AS / multiproject / 3rd party) NetPro'dan kontrol et."))


def _merge_confirm(an: Analysis, items: list[ConfirmItem]) -> list[ConfirmItem]:
    """AS başına tekrarlanan maddeleri tek maddeye indirger (AS'ler listelenir); tek OS projesinde (single station)
    uygulanamayan ENG ↔ SRV1 'kontrol edilemedi' maddelerini düşürür."""
    from .checks import _os_pool
    from .licenses import lic_role
    pool = _os_pool(an)
    single_only = len(pool) == 1 and lic_role(pool[0]) == "single"
    out: list[ConfirmItem] = []
    slots: dict[str, int] = {}
    scopes: dict[str, list[str]] = defaultdict(list)
    for it in items:
        if single_only and it.where in ("CONS_ES_SERVER", "WINCC_DIFF") and it.topic.startswith("Kontrol edilemedi"):
            continue
        key = next((k for k, pre, _ in _MERGED if it.topic.startswith(pre) and " · " in it.topic), None)
        if key is None:
            out.append(it)
            continue
        scopes[key].append(it.topic.split(" · ", 1)[1])
        if key not in slots:
            slots[key] = len(out)
            out.append(it)
    for key, pre, action in _MERGED:
        if key in slots:
            names = sorted(dict.fromkeys(scopes[key]), key=_natkey)
            out[slots[key]] = ConfirmItem(pre, f"{action} AS: {_fmt_list(names, 12)}.", out[slots[key]].where)
    return out


def _strip_conf(s: str) -> str:
    """Kullanıcıya görünen kaynak metninden güven etiketini (KANIT) atar."""
    return re.sub(r"\s*\(?\bKANIT\b\)?", "", str(s)).strip(" ,;/") or "-"


def _row_clean(r) -> bool:
    return all(confirm.is_clean(str(c)) for c in r)


def quote_rows(an: Analysis) -> tuple[list[list[str]], list[list[str]]]:
    """Teklif girdileri: (ana tablo satırları [Girdi, Değer, Kaynak], belirsizlik içerenler -> teyit bölümü)."""
    from .readiness import quote_inputs
    ok, dirty = [], []
    for r in quote_inputs(an):
        r = [r[0], r[1], _strip_conf(r[2])] if len(r) > 2 else list(r)
        (ok if _row_clean(r) else dirty).append(r)
    return ok, dirty


def coverage_rows(an: Analysis) -> tuple[list[list[str]], list[list[str]]]:
    """Backup yeterliliği: (ana tablo satırları, belirsizlik içerenler -> teyit bölümü)."""
    from .readiness import backup_coverage
    ok, dirty = [], []
    for r in backup_coverage(an):
        (ok if _row_clean(r) else dirty).append(r)
    return ok, dirty


def _confirm_line(it: ConfirmItem) -> str:
    return f"**{it.topic}:** {it.action}"          # kaynak yolu metne eklenmez (Excel 'Nerede' sütununda kalır)


def _confirm_section(an: Analysis, doc: list) -> None:
    """Çıktının son bölümü. Boşsa yazılmaz. Numarasız madde listesi (Word Tablo numaralandırması bozulmaz)."""
    items = confirm_items(an)
    if not items:
        return
    doc.append(Heading(1, confirm.HEADING))
    shown = items[:CONFIRM_HTML_MAX]
    groups = confirm.group_by_owner(shown)
    for n, (owner, grp) in enumerate(groups):
        doc.append(Para(f"**{owner}**"))                 # aksiyon sahibine göre gruplu (Müşteri / Siemens / Ekip)
        lines = [_confirm_line(i) for i in grp]
        if n == len(groups) - 1 and len(items) > CONFIRM_HTML_MAX:
            lines.append(_more(len(items) - CONFIRM_HTML_MAX, confirm.SHEET_ANALYSIS, "madde"))
        doc.append(Bullets(lines))


def group_findings(an: Analysis) -> list[tuple[str, list[Finding]]]:
    an = verified_view(an)
    groups: dict[str, list[Finding]] = defaultdict(list)
    order: dict[str, tuple] = {}
    for f in an.findings:
        label, o = GROUPS.get(f.check_id, (f.title, 95))
        if "{as}" in label:
            label = label.format(**{"as": f.scope or "Genel"})
        groups[label].append(f)
        order[label] = (o, label)
    return sorted(groups.items(), key=lambda kv: (-_SEV_ORDER.index(_worst(kv[1])), order[kv[0]]))


def _actions_text(fs: list[Finding], limit: int | None = None, words: int | None = None) -> str:
    """Gruplanmış bulguların aksiyonları (tekrarsız) + sorumlu + Finding ID'leri (Excel 'Bulgular' ile bağ)."""
    from .checks import action_for
    seen, out = set(), []
    for f in fs:
        act, who = action_for(f.check_id)
        if act and act not in seen and (limit is None or len(out) < limit):
            seen.add(act)
            out.append((act, who))
    ids = [f.fid for f in fs if f.fid]
    id_line = ""
    if ids:
        k = 3 if words else 6
        id_line = "[" + ", ".join(ids[:k]) + (f" +{len(ids) - k}" if len(ids) > k else "") + "]"
    if words:
        # Word hücresi: aksiyon ilk cümle (kesilirse '…'), sorumlu ve Finding ID'ler her zaman korunur
        left = max(words - len(id_line.split()), 4)
        capped = []
        for act, who in out:
            tail = f" ({who})" if who else ""
            budget = max(left - len(tail.split()) - 1, 3)      # -1: " …" işareti
            capped.append(_first_sentence(act, budget) + tail)
            left = max(left - len(capped[-1].split()), 0)
            if left < 5:
                break
        out = capped
    else:
        out = [f"{act} ({who})" for act, who in out]
    if id_line:
        out.append(id_line)
    return "\n".join(out)


WORD_MAX_FINDINGS = 3  # müşteri raporu: konu başına gösterilen bulgu / aksiyon; kalanı Excel 'Bulgular' (ID'ler satırda)
WORD_CELL_WORDS = 30   # müşteri raporu (Word) bulgu cümlesi limiti; tam metin HTML + Excel 'Bulgular'


_ABBREV = {"s.", "vb.", "ör.", "bkz.", "no.", "nr.", "max.", "min.", "yak.", "vs."}


def _first_sentence(d: str, limit: int = WORD_CELL_WORDS) -> str:
    """İlk cümle (ondalık / versiyon noktalarında, kısaltmada ('s. 19', 'vb.') ve açık köşeli / normal parantez içinde
    bölmez: '[1, Bölüm 4.3, s. 19]' yarım kalmasın), en fazla `limit` kelime."""
    s = d
    for m in re.finditer(r"(?<=[^\d\s][.!?])\s+(?=[A-ZÇĞİÖŞÜ0-9])", d):
        head = d[:m.start()]
        last = head.rsplit(None, 1)[-1].lstrip("([").lower() if head.split() else ""
        if last in _ABBREV or head.count("[") > head.count("]") or head.count("(") > head.count(")"):
            continue
        s = head
        break
    words = s.split()
    if len(words) <= limit:
        return s
    cut = words[:limit]
    # cümle ortasında kesmek yerine son yan cümle / liste sınırında (; , :) kes; sınır açık parantez içinde kalıyorsa
    # (örn. '(OS1(1): 1 kullanıcı; OS2 …') aday sayılmaz, yarım parantez bırakma
    for i in range(len(cut) - 1, max(limit // 2, 1) - 1, -1):
        if cut[i].endswith((";", ",", ":")) and _open_paren_pos(" ".join(cut[:i + 1])) < 0:
            cut = cut[:i + 1]
            if cut[-1].endswith(":") and len(cut) > 1:       # 'Basis:' gibi etiket tek başına kalmasın: etiket atılır
                cut = cut[:-1]
            break
    text = " ".join(cut)
    pos = _open_paren_pos(text)
    if pos >= 0:                                              # en dıştaki kapanmamış '(' / '[' öncesinde kes
        text = text[:pos]
    text = text.rstrip(" ;,:(-–")
    if not text:                                              # cümle doğrudan parantezle başlıyorsa: parantezleri düşür
        text = " ".join(cut).replace("(", "").replace("[", "").rstrip(" ;,:-–")
    return text + " …"


def _open_paren_pos(text: str) -> int:
    """En dıştaki kapanmamış '(' / '[' konumu; hepsi kapalıysa -1."""
    stack: list[int] = []
    for i, ch in enumerate(text):
        if ch in "([":
            stack.append(i)
        elif ch in ")]" and stack:
            stack.pop()
    return stack[0] if stack else -1


WORD_CELL_MAX = 25    # QA CELL_WORDS ile aynı: Word tablo hücresi kelime üst sınırı


def _wcap(text: str, n: int = WORD_CELL_MAX) -> str:
    """Hücreyi en fazla `n` kelimeye indirir: satırlar sırayla alınır, sığmayan satır cümle/kelime sınırında kesilir."""
    if len(text.split()) <= n:
        return text
    out, left = [], n
    for line in text.split("\n"):
        w = line.split()
        if len(w) <= left:
            out.append(line)
            left -= len(w)
        elif left >= 4:
            out.append(_first_sentence(line, left - 1))
            break
        else:
            break
    return "\n".join(out)


def _finding_text(f: Finding, group: str, short: bool = False, words: int = WORD_CELL_WORDS) -> str:
    d = _plain(docrefs.with_page(f.detail))
    if f.scope and group.startswith(f.scope + " ") and d.startswith(f.scope + ": "):
        d = d[len(f.scope) + 2:]
        d = d[:1].upper() + d[1:]
    if short:
        d = _first_sentence(d, words)
    if f.check_id in _CONS_PREFIX:
        d = f"**{_CONS_PREFIX[f.check_id]}:** {d}"
    return d


def os_script_summary(an: Analysis, o) -> str:
    """OS projesinin script hücresi (Ek A tablosu + Excel 'Script'): script dosyası sayısı + PDL içi gömülü C / VBS action
    (`an.os_details`). 0 'yok' diye okunmaz: dosya sisteminde bulunmadı yazılır; okunamayan 'okunamadı', PDL özeti yoksa belirtilir."""
    from .analyze import os_key
    from .parsers.os_detail import FOUND, NOT_IN_BACKUP
    files = len(o.scripts)
    det = (getattr(an, "os_details", None) or {}).get(os_key(o.info))
    sst = det.status.get("scripts") if det is not None else None
    base = f"{files} dosya" if files else "0 dosya (dosya sisteminde tespit edilmedi)"
    if sst is not None and sst.status != FOUND:
        base = f"script dosyaları okunamadı ({files} dosya listelendi)"
    est = det.status.get("embedded") if det is not None else None
    if est is None:
        return base + "; PDL içi action: PDL özeti yok, incelenmedi"
    e, custom = det.embedded, det.pdl.get("custom", 0)
    if est.status == NOT_IN_BACKUP:
        return base + "; PDL içi action: backup'ta PDL yok"
    if est.status == FOUND:
        if not custom:
            return base + "; PDL içi action: custom picture yok"
        if e.get("any", 0):
            return base + f"; PDL içi action: {e['any']} picture (C {e.get('c', 0)} · VBS {e.get('vbs', 0)})"
        return base + f"; PDL içi action tespit edilmedi ({e.get('examined', 0)} picture incelendi)"
    return base + f"; PDL içi action okunamadı ({e.get('examined', 0)}/{custom} picture incelendi)"


def decision(an: Analysis, dims_note: bool = False) -> tuple[str, str]:
    """(başlık, son cümle) — yalnız doğrulanmış bulgulardan; boyut durumları `readiness_dimensions` ile aynı kaynaktan
    (`verdict_state`): blocking = Hazır değil, hiçbir boyut değerlendirilemediyse = Veri yetersiz. `dims_note=True` (çalışma raporu):
    'Koşullu' boyutlar cümleye eklenir; boyut adları Word müşteri raporuna girmez."""
    an = verified_view(an)
    state, dims = verdict_state(an)
    if state == DIM_NO_DATA and an.pcs7_family and not no_as_data(an) and not any(f.blocking for f in an.findings):
        return ("Sonuç: Veri yetersiz, hüküm verilemedi",
                "Backup'tan okunabilen boyutların hiçbirinde değerlendirme yapılamadı: " + "; ".join(n.rstrip(".") for l, _s, n in dims if l in _VERDICT_DIMS) + ".")
    title, last = _decision_base(an, state)
    if state == DIM_COND and dims_note:
        cond = [lab for lab, st, _n in dims if st == DIM_COND and lab in _VERDICT_DIMS]    # kesit boyutları hükme girmez
        last += f" Koşullu boyut: {', '.join(cond)} (kontrol yapılamayan / teyit bekleyen madde var; Teyit edilecek noktalar)."
    return title, last


# Backup'tan belirlenebilen boyutlar; software (Installed Software export'u) ve saha dış veriyle değerlendirilir, genel hükmü belirlemez
_VERDICT_DIMS = ("Proje (library / block)", "Hardware", "OS / WinCC", "Lisans")


def verdict_state(an: Analysis) -> tuple[str, list]:
    """Genel hüküm durumu = backup'tan belirlenebilen boyutların (proje, hardware, OS, lisans) en kötüsü; hiçbiri değerlendirilemediyse
    'Veri yetersiz'. (durum, [(boyut, durum, not)]). Boyut hesabı patlarsa ('Analysis' eksik) durum boş döner."""
    try:
        dims = readiness_dimensions(an)
    except Exception:  # noqa: BLE001 - eksik alanlı Analysis: eski karar metni geçerli
        return "", []
    rated = [st for lab, st, _n in dims if lab in _VERDICT_DIMS and st != DIM_NO_DATA]
    if not rated:
        return DIM_NO_DATA, dims
    return max(rated, key=lambda s: _STATE_RANK.get(s, 0)), dims


def _decision_base(an: Analysis, state: str = "") -> tuple[str, str]:
    """Hüküm başlığı. `state` = `verdict_state` (6 boyuttan en kötü değerlendirilebilir olanı): başlık ondan türer
    (Hazır -> 'upgrade edilebilir'; Mühendislik / Donanım / Koşullu -> 'zorluklar var'); boş (hesaplanamadı) ise bulgulara düşer."""
    blocking = [f for f in an.findings if f.blocking]
    if blocking:
        return ("Sonuç: Proje mevcut haliyle upgrade edilemez",
                "Upgrade'i engelleyen konular: " + "; ".join(f.detail for f in blocking) + ".")
    if not an.pcs7_family:
        return ("Sonuç: Mevcut versiyon tespit edilemedi",
                "Versiyon belirlendikten sonra değerlendirme tamamlanmalı.")
    if no_as_data(an):       # AS hiç okunmadı: "engelleyici yok" kontrol edilmemiş alan için söylenmez
        return ("Sonuç: AS verisi yok, yalnız OS tarafı değerlendirildi",
                f"{NO_AS_TEXT} OS tarafında upgrade'i engelleyen bir konu bulunmadı."
                + (" Yüksek etkili konular aşağıda listelenmiştir." if any(f.severity is Severity.HIGH for f in an.findings) else ""))
    hw_high = [f for f in an.findings if f.severity is Severity.HIGH and f.check_id in _HW_HIGH_IDS]
    if hw_high:        # Yüksek etkili hardware bulgusu varken 'hardware engelleyen yok' denmez (çelişki)
        return ("Sonuç: Proje upgrade edilebilir, zorluklar var",
                "Upgrade'i engelleyen bir blok veya library bulunmadı; ancak Released Modules listesinde bulunmayan "
                "hardware var (değişim veya Siemens ile hardware seçimi gerekir); yüksek etkili konular aşağıda listelenmiştir.")
    if any(f.severity is Severity.HIGH for f in an.findings):
        return ("Sonuç: Proje upgrade edilebilir, zorluklar var",
                "Upgrade'i engelleyen bir blok, library veya hardware bulunmadı; yüksek etkili konular aşağıda listelenmiştir.")
    if state in (DIM_ENG, DIM_HW, DIM_COND):      # Yüksek bulgu yok ama bir boyut mühendislik / donanım aksiyonu istiyor
        return ("Sonuç: Proje upgrade edilebilir, zorluklar var",
                "Upgrade'i engelleyen bir blok, library veya hardware bulunmadı; aksiyon gerektiren konular aşağıda listelenmiştir.")
    return ("Sonuç: Proje upgrade edilebilir", "Upgrade'i engelleyen bir blok, library veya hardware bulunmadı.")


_HW_HIGH_IDS = ("HW_RELEASED", "HW_RELEASED_DROPPED", "HW_UNSUPPORTED_CP")      # Yüksek etkiyle çıkabilen hardware kontrolleri


NO_AS_TEXT = "AS verisi yok, AS kontrolleri yapılmadı (hardware, block, library)."


def no_as_data(an: Analysis) -> bool:
    """Backup'tan hiç AS verisi okunmadı (HW station / HW ağacı / dolu block klasörü yok): yalnız-OS girdi."""
    return not (an.stations or getattr(an, "hw_tree", None) or any(b.counts for b in an.block_folders))


DIM_READY, DIM_ENG, DIM_HW, DIM_COND, DIM_NOT_READY, DIM_NO_DATA = (
    "Hazır", "Mühendislik aksiyonuyla hazır", "Donanım değişimiyle hazır", "Koşullu", "Hazır değil", "Veri yetersiz")
_STATE_RANK = {DIM_READY: 0, DIM_ENG: 1, DIM_HW: 2, DIM_COND: 3, DIM_NOT_READY: 4}      # genel hüküm = en kötü boyut
DIMENSIONS = [("project", "Proje (library / block)"), ("hardware", "Hardware"), ("software", "Software"),
              ("os", "OS / WinCC"), ("license", "Lisans"), ("site", "Saha"),
              ("library", "Library"), ("network", "Network"), ("third_party", "Third-party"),
              ("backup_conf", "Backup confidence")]
# PROMPT_V2 134: ilk 6 boyut aynen (dimension_of / bulgu kategorisi değişmez); son 4 boyut kesittir: aynı bulguları başka açıdan gösterir
# ve genel hükmü ETKİLEMEZ (`_VERDICT_DIMS` yalnız backup'tan belirlenen 4 boyut).
EXTRA_DIMENSIONS = frozenset({"library", "network", "third_party", "backup_conf"})
_NETWORK_CHECKS = frozenset({"HW_CPU_INT_PN", "HW_DIAG_REPEATER", "HW_UNSUPPORTED_CP"})
_THIRD_PARTY_CHECKS = frozenset({"OPC_3RD_PARTY", "HW_GSD_3RD_PARTY", "WINCC_SCRIPT_RISK", "OS_OPC"})


def _extra_match(key: str, check_id: str) -> bool:
    if key == "library":
        return check_id.startswith("LIB_")
    if key == "network":
        return check_id.startswith("COMM_") or check_id in _NETWORK_CHECKS
    return check_id in _THIRD_PARTY_CHECKS
_OS_CHECKS = {"CONS_ES_SERVER", "CONS_CLIENTS", "WINCC_DIFF", "OPC_3RD_PARTY", "SFC_VISU", "ARCHIVES", "CAS_PH", "WINCC_SCRIPT_RISK"}
_LICENSE_CHECKS = {"LICENSES", "OS_PO_INCREASE", "AS_MIN_PO_MEMORY"}


def dimension_of(check_id: str) -> str:
    """Check -> hüküm boyutu (docs/PROMPT_KAPSAM.md §5: project / hardware / software / os / license / site).
    Software ve site boyutlarında check yok (veri kaynağı: Installed Software export / saha doğrulaması)."""
    if check_id.startswith("HW_"):
        return "hardware"
    if check_id in _LICENSE_CHECKS or check_id.startswith("LIC_"):
        return "license"
    if check_id in _OS_CHECKS or check_id.startswith("OS_"):
        return "os"
    return "project"                 # PROJ_*, LIB_*, BLK_*, COMM_*, IM_DRV, AS_SIZE


def _dim_state(fs: list, gap: int, hardware: bool = False) -> str:
    """Boyut durumu = en kötü doğrulanmış bulgu; kontrol edilemeyen / teyit bekleyen madde varsa Yüksek ile 'Koşullu',
    Orta / Yüksek yoksa 'Veri yetersiz' (docs/PROMPT_KAPSAM.md §5)."""
    high = any(f.severity is Severity.HIGH for f in fs)
    med = any(f.severity is Severity.MEDIUM for f in fs)
    if any(f.blocking for f in fs):
        return DIM_NOT_READY
    if gap and high:
        return DIM_COND
    if hardware and any(f.check_id in _HW_HIGH_IDS and f.severity is Severity.HIGH for f in fs):
        return DIM_HW
    if high or med:
        return DIM_ENG
    return DIM_NO_DATA if gap else DIM_READY


CONF_FULL, CONF_MOST, CONF_PARTIAL, CONF_LOW = "Tam", "Büyük kısmı", "Kısmen", "Yetersiz"


_CONF_BY_LEVEL = {"full": CONF_FULL, "most": CONF_MOST, "partial": CONF_PARTIAL, "low": CONF_LOW}


def conf_label(pct: float) -> str:
    """Backup tamlığı için düz Türkçe etiket (kullanıcı satırında yüzde yok; yüzde yalnız forensic_coverage.json)."""
    return CONF_FULL if pct >= 100 else CONF_MOST if pct >= 75 else CONF_PARTIAL if pct >= 40 else CONF_LOW


def backup_confidence(an) -> tuple[str, float, list[str]]:
    """(etiket, 'Okundu' yüzdesi, okunmayan alt sistemler): backup kapsamı tablosundaki 'Okundu' = Evet olan satır oranı.
    Yüzde yalnız JSON içindir (forensic_coverage.json'a yazan taraf kullanır); kullanıcı satırında yalnız etiket."""
    from .readiness import coverage_pct
    cp = coverage_pct(an)            # eşikler ve hesap tek kaynak: readiness.confidence_level / coverage_pct
    return _CONF_BY_LEVEL[cp["level"]], cp["pct"], cp["unread"]


def _extra_dimension(an: Analysis, key: str, label: str, ver: list, unv: list) -> tuple[str, str, str]:
    """Kesit boyutları (library / network / third-party / backup confidence); `_VERDICT_DIMS` dışında, hükmü etkilemez."""
    if key == "backup_conf":
        lab, _pct, unread = backup_confidence(an)
        tail = f" Okunmayan alt sistem: {_fmt_list(unread, 5)}." if unread else ""
        return (label, lab, "Backup kapsamı tablosundaki okunan alt sistemlere göre." + tail
                + " Hazırlık hükmünü etkilemez.")
    fs = [f for f in ver if _extra_match(key, f.check_id)]
    gap = sum(1 for cid, _w in an.not_checked if _extra_match(key, cid)) + sum(1 for f in unv if _extra_match(key, f.check_id))
    sev = Counter(f.severity for f in fs)
    parts = []
    if fs:
        parts.append(f"{len(fs)} bulgu (" + ", ".join(f"{n} {sev[s]}" for n, s in
                                                     (("Yüksek", Severity.HIGH), ("Orta", Severity.MEDIUM), ("Düşük", Severity.LOW))
                                                     if sev[s]) + ")")
    if gap:
        parts.append(f"{gap} kontrol yapılamadı / teyit bekliyor")
    if key == "library":
        if no_as_data(an):
            return (label, DIM_NO_DATA, NO_AS_TEXT)
        return (label, _dim_state(fs, gap), "; ".join(parts) or "bulgu yok")
    if key == "network":
        np_ = getattr(an, "netpro", None)
        read = np_ is not None and bool(getattr(np_, "connections", None) or getattr(np_, "pc_stations", None)
                                        or getattr(np_, "subnets", None))
        if not read:
            return (label, DIM_NO_DATA, "NetPro (S7Netze) okunamadı: bağlantı partner'ları, PROFIBUS / PN yapısı doğrulanamadı; "
                                        "fiziksel topoloji ayrıca Saha doğrulamasında.")
        kinds = Counter({"ETH": 0, "PB": 0, "MPI": 0})
        for s in getattr(np_, "subnets", None) or []:
            kinds[getattr(s, "kind", "")] += 1
        names = (("PROFIBUS", "PB"), ("Ethernet", "ETH"), ("MPI", "MPI"))
        read_txt = (f"NetPro okundu: {len(getattr(np_, 'connections', None) or [])} bağlantı"
                    + (", subnet: " + ", ".join(f"{n} {kinds[k]}" for n, k in names if kinds[k]) if any(kinds[k] for _n, k in names) else "")
                    + "; fiziksel topoloji backup'ta yok (Saha)")
        return (label, _dim_state(fs, gap), "; ".join([read_txt] + parts))
    # third_party: 3. parti author / OPC / GSD / DLL-OCX (script) bulguları + envanter sayıları
    setups = getattr(an, "required_setups", None) or []
    n_auth = sum(1 for r in setups if getattr(r, "setup_id", "") == "unknown_author")
    n_opc = sum(1 for o in (getattr(an, "os_projects", None) or []) if getattr(o, "opc", None))
    n_gsd = sum(sum((getattr(s, "gsd", None) or {}).values()) for s in (getattr(an, "stations", None) or []))
    inv = [t for n, t in ((n_auth, f"{n_auth} tanınmayan author"), (n_opc, f"OPC bağlantılı {n_opc} OS projesi"),
                          (n_gsd, f"{n_gsd} GSD cihazı")) if n]
    st = _dim_state(fs, gap)
    if st == DIM_READY and not inv:
        return (label, DIM_NO_DATA, "Backup'ta 3. parti öğesi tespit edilmedi; PC tarafı (DLL / OCX, sürücü, 3. parti yazılım) "
                                    "backup'tan okunmaz: Compatibility Tool çıktısı gerekir.")
    if inv:
        parts.append(", ".join(inv))
    return (label, st, "; ".join(parts) or "bulgu yok")


def readiness_dimensions(an: Analysis) -> list[tuple[str, str, str]]:
    """10 boyutlu hüküm (ilk 6 boyut hükmü belirler; Library / Network / Third-party / Backup confidence kesittir): [(boyut, durum, kısa not)]. Yalnız doğrulanmış bulgular durumu belirler; kontrol edilemeyen veya teyit
    bekleyen maddeler 'Koşullu' / 'Veri yetersiz' yapar. `decision()` ile çelişmez (blocking = 'Hazır değil')."""
    allf = list(getattr(an, "all_findings", None) or an.findings)
    ver = [f for f in allf if f.verified]
    unv = [f for f in allf if not f.verified]
    by_dim: dict[str, list] = defaultdict(list)
    unv_dim: Counter = Counter()
    gap_dim: Counter = Counter()
    for f in ver:
        by_dim[dimension_of(f.check_id)].append(f)
    for f in unv:
        unv_dim[dimension_of(f.check_id)] += 1
    for cid, _why in an.not_checked:
        gap_dim[dimension_of(cid)] += 1
    out = []
    for key, label in DIMENSIONS:
        if key in EXTRA_DIMENSIONS:          # kesit boyutları: hükmü etkilemez (`_VERDICT_DIMS` dışında)
            try:
                out.append(_extra_dimension(an, key, label, ver, unv))
            except Exception:  # noqa: BLE001 - eksik alanlı Analysis: boyut değerlendirilemedi
                out.append((label, DIM_NO_DATA, "Boyut bu girdiden hesaplanamadı."))
            continue
        fs = by_dim.get(key, [])
        gap = gap_dim.get(key, 0) + unv_dim.get(key, 0)
        if key == "site":
            out.append((label, DIM_NO_DATA, "PC, ağ, sanallaştırma ve online AS ↔ ES farkı backup'tan okunmaz; "
                                            "saha doğrulama planı: Excel 'Saha_Dogrulama'."))
            continue
        if key == "software":
            sw = getattr(an, "installed_software", None)
            miss = [s.name for s in (getattr(an, "required_setups", None) or []) if str(s.installed).startswith("Listede yok")]
            if sw is None:
                out.append((label, DIM_NO_DATA, "Installed Software export'u yok: kurulu SIMATIC yazılımı, OS / SQL sürümü "
                                                "ve clean install / update kararı değerlendirilemedi."))
            elif miss:
                out.append((label, DIM_ENG, f"Kurulu yazılımda olmayan gerekli setup / add-on: {_fmt_list(miss, 4)}."))
            else:
                out.append((label, DIM_READY, "Installed Software export'una göre gerekli setup / add-on kurulu."))
            continue
        if key in ("project", "hardware") and no_as_data(an):
            out.append((label, DIM_NO_DATA, NO_AS_TEXT))
            continue
        if key == "hardware" and not (an.stations or getattr(an, "hw_tree", None)):
            out.append((label, DIM_NO_DATA, "HW verisi yok, hardware kontrolü yapılmadı."))
            continue
        if key == "os" and not (an.os_projects or an.wincc):
            out.append((label, DIM_NO_DATA, "OS projesi backup'ta yok."))
            continue
        st = _dim_state(fs, gap, hardware=(key == "hardware"))
        sev = Counter(f.severity for f in fs)
        parts = []
        if fs:
            parts.append(f"{len(fs)} bulgu (" + ", ".join(f"{n} {sev[s]}" for n, s in
                                                       (("Yüksek", Severity.HIGH), ("Orta", Severity.MEDIUM), ("Düşük", Severity.LOW))
                                                       if sev[s]) + ")")
        if gap:
            parts.append(f"{gap} kontrol yapılamadı / teyit bekliyor")
        out.append((label, st, "; ".join(parts) or "bulgu yok"))
    return out


# PCS 7 Readme 4.4.1.3: V9.1 SP2 ve V10.0 doğrudan V10.0 SP2'ye güncellenebilir; V9.1 SP2'den eski kurulum güncellenemez.
DIRECT_UPDATE_RULE = ("V9.1 SP2'den eski kurulumlarda PC yazılımı yerinde güncellenemez: Windows ve PCS 7 V10.0 SP2 "
                      "sıfırdan kurulur, proje upgrade edilir; lisanslar kademeli upgrade paketleriyle yükseltilir "
                      "[PCS 7 Readme, 4.4.1.3; 1, Bölüm 4.3].")
SP_CHECK_ACTION = ("V9.1 için servis paketini SIMATIC Manager'dan kontrol et: V9.1 SP2 ise PC yazılımı yerinde güncellenir; "
                   "V9.1 ve V9.1 SP1 kurulumlarında PC yazılımı yerinde güncellenemez: Windows ve PCS 7 V10.0 SP2 sıfırdan "
                   "kurulur, proje upgrade edilir [PCS 7 Readme, 4.4.1.3; 1, Bölüm 4.3].")


def version_note(fam: str) -> str:
    """Mevcut versiyona göre [1, 4.3] ve dokümantasyon tablosundaki kurallar."""
    m = re.match(r"V(\d+)\.(\d+)", fam or "")
    if not m:
        return ""
    major, minor = int(m.group(1)), int(m.group(2))
    notes = []
    if (major, minor) < (9, 1):
        notes.append(DIRECT_UPDATE_RULE)
    elif (major, minor) == (9, 1):
        notes.append(SP_CHECK_ACTION)
    if (major, minor) >= (9, 0):
        notes.append("Proje V9.0 SP3 ve üzeriyse AS library update'siz update mümkün [1].")
    return docrefs.with_page(" ".join(notes))


def _mp_phrase(an: Analysis) -> str:
    n = len({Path(m).stem for m in an.discovery.multiprojects})
    return {0: "Proje", 1: "Multiproject", 2: "İki multiproject de"}.get(n, f"{n} multiproject de")


def _summary_rows(an: Analysis, by_group: list[tuple[str, list[Finding]]]) -> list[list[str]]:
    fam = an.pcs7_family
    path = staged_path_from(fam)
    tgt = an.target.replace("SP", " SP")
    by_id: dict[str, list[Finding]] = defaultdict(list)
    for f in an.findings:
        by_id[f.check_id].append(f)
    nc = dict(an.not_checked)
    rows = []
    if fam:
        # V7.x: manual yalnız V7.1 SP4 ve üzerini kapsar (PROJ_MIN_VERSION); SP bilinmeden 'mümkün' denmez
        direct = ("Manual doğrudan geçişi V7.1 SP4 ve üzeri projeler için tanımlar [1, Bölüm 4.3]; servis paketi SIMATIC "
                  "Manager'dan kontrol edilir."
                  if re.match(r"V[0-7]\.", fam) else "Doğrudan geçiş manual'a göre mümkün [1, Bölüm 4.3].")
        note = (f"{fam} → {' → '.join(path)} (kademeli geçiş).\n{direct}"
                # yalnız V8.x kaynakta anlamlı (V9.0 proje zaten ≥ V8.2: 'şart' cümlesi yanıltıcı)
                + (" V9.1 SP2 adımı için projenin V8.2 olması şart [4]."
                   if "V9.1 SP2" in path and re.match(r"V[0-8]\.", fam or "") else ""))
        note += "\n" + version_note(fam)
        low = an.pcs7_family_confidence != Confidence.HIGH.value
        rows.append(["Proje migration", STATUS_CONFIRM if low else STATUS_OK,
                     note])
    else:
        rows.append(["Proje migration", STATUS_CONFIRM, f"Mevcut versiyon tespit edilemedi. Hedef: PCS 7 {tgt}."])

    hw = by_id.get("HW_RELEASED", [])
    if any(f.blocking for f in hw):
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_CHANGE, next(f.detail for f in hw if f.blocking)])
    elif hw and all(f.severity is Severity.LOW for f in hw):
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_OK,
                     _released_all_ok(an, tgt) + " ".join(f.detail for f in hw) + unread_note(an)])
    elif hw:
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_ATTN,
                     next(f.detail for f in hw if f.severity is not Severity.LOW) + unread_note(an)])
    elif no_as_data(an):
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_NOT_CHECKED, NO_AS_TEXT])
    elif "HW_RELEASED" in nc:
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_NOT_CHECKED, nc["HW_RELEASED"] + unread_note(an)])
    elif not (an.stations or getattr(an, "hw_tree", None)):
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_NOT_CHECKED, "HW verisi yok, hardware kontrolü yapılmadı."])
    elif unread_hw_stations(an) and not any(not s.hw_unread for s in unique_stations(an)) and not getattr(an, "hw_tree", None):
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_NOT_CHECKED,
                     "HW verisi backup'ta okunamadı, hardware kontrolü yapılmadı." + unread_note(an)])
    else:
        rows.append(["AS hardware (CPU, CP, I/O)", STATUS_OK,
                     _released_all_ok(an, tgt)
                     + ("" if any("FW okunamadı" in (m.status or "") for m in an.hw_matches if m.kind == "modül")
                        else "Değişim gerekmiyor.") + unread_note(an)])

    if no_as_data(an):
        rows.append(["AS block / library", STATUS_NOT_CHECKED, NO_AS_TEXT])
    for label, fs in by_group:
        if label.endswith(" F-System"):
            note = "F-program ve safety."
            if any(f.check_id == "HW_F_EXPORT_MISSING" for f in fs):
                note += " HW export'ta F-I/O yok, export tekrar alınmalı."
            rows.append([label, STATUS_DETAIL, note])
    for label, fs in by_group:
        if label.endswith(" opsiyonları"):
            ids = {f.check_id for f in fs}
            if not ids - {"LIB_MIXED_VERSIONS"}:
                continue
            asl = label[: -len(" opsiyonları")]
            b = next((x for x in an.block_folders if x.as_label == asl), None)
            feats = [x for x in (b.features if b else []) if x not in ("APL", "Basis", "ELEMENTA", "F-System",
                                                                         "Logic Matrix", "SFC")]
            parts = (["En büyük AS."] if "AS_SIZE" in ids else [])
            if b and "SFC" in b.features and b.fb_instances.get(300, 0):   # AS'e ait sayı; OS chart sayısı yinelenmez
                parts.append(f"SFC: {b.fb_instances.get(300, 0)} SFC instance (FB300).")
            lm = an.lm_status.get(asl)
            if lm:
                parts.append(f"Logic Matrix {lm['status'].split(' (')[0]}.")
            if feats:
                parts.append(", ".join(feats) + ".")
            parts.append("CFC'ler kontrol edilmeli.")
            rows.append([asl, STATUS_ATTN, " ".join(parts)])
    if "LIB_STD_LIB" in by_id:
        rows.append(["Eski Standard Library", STATUS_CHANGE, "Library V7.1 paketleri veya APL'e migration gerekli [1, Bölüm 8.5]."])
    if "LIB_APL_V8" in by_id:
        rows.append(["Library (APL)", STATUS_ATTN, "APL V8.x block'ları: V10.0 SP2 faceplate'leri ile mixed operation yok, "
                                                   "library update zorunlu [1, Bölüm 9.10.4]."])
    if "BLK_CUSTOM" in by_id:
        n = len({f.scope for f in by_id["BLK_CUSTOM"]})
        n_all = len([b for b in an.as_folders if b.counts])
        who = "Tüm AS'lerde" if n == n_all and n > 1 else f"{n} AS'te"
        from .parsers.subblk import CAT_CUSTOM
        scoped = {f.scope for f in by_id["BLK_CUSTOM"]}
        has_integ = any(c.category == CAT_CUSTOM for b in an.as_folders if b.as_label in scoped for c in b.custom_blocks)
        what = "integratör block'ları" if has_integ else "tanınmayan author'lu block'lar"     # integratör author'u yoksa "integratör" denmez
        rows.append(["Custom block'lar", STATUS_ATTN, f"{who} {what} var"
                     + ". Kullanıldıkları CFC'ler kontrol edilmeli."])
    pairs = [d for d in an.os_diffs if d.kind == "os_pair"]
    if pairs or an.export_diffs:
        names = sorted({f"{d.a_label}/{d.b_label}" for d in pairs} | {f"{d.a}/{d.b}" for d in an.export_diffs})
        extra = []
        for d in an.export_diffs:
            extra.append(f"tag farkı {fmt_num(d.n_tags_only_a)}/{fmt_num(d.n_tags_only_b)}, alarm farkı {fmt_num(d.n_alarms_only_a)}/{fmt_num(d.n_alarms_only_b)}")
        rows.append([f"{', '.join(names)} OS projeleri", STATUS_ATTN,
                     "İki ayrı OS projesi (ENG, ES üzerinde çalışan tam OS; master/kopya değil) ayrışmış"
                     + (f" ({'; '.join(extra)})" if extra else "") + ". Taşınacak OS projesi (ENG, SRV veya ikisi) belirlenmeli."])
    copies = [f for f in by_id.get("CONS_ES_SERVER", []) if "OS PC kopyası" in f.detail]
    if copies:
        rows.append(["ES ↔ OS PC kopyası", STATUS_ATTN, copies[0].detail.split(";")[0] + "."])
    if not pairs and not copies and "CONS_ES_SERVER" in nc:
        rows.append(["ENG / SRV tutarlılığı", STATUS_NOT_CHECKED, nc["CONS_ES_SERVER"]])
    if "CONS_CLIENTS" in by_id:
        rows.append(["Client tutarlılığı", STATUS_ATTN,
                     f"Client'lar isim setine göre {len(an.client_groups)} gruba ayrılıyor; fark listesi Excel 'ENG_SRV1_Farklar'."])
    if "OPC_3RD_PARTY" in by_id:
        vend = sorted({cn.opc_vendor or cn.name for w in an.wincc.values() for cn in w.connections if cn.kind == "opc"})
        rows.append(["3rd party OPC", STATUS_ATTN, f"{_fmt_list(vend, 4)}; hedef versiyonda uyum ve kapsam kontrol edilmeli."])
    if "OS_CONN_REDUNDANCY" in by_id:
        rows.append(["OS bağlantısı", STATUS_ATTN, by_id["OS_CONN_REDUNDANCY"][0].detail.split(". ")[0] + "."])
    if "CAS_PH" in by_id:
        rows.append(["Arşiv (CAS / PH)", STATUS_ATTN, "CAS desteklenmiyor → Process Historian."])
    return [[r[0], r[1], docrefs.with_page(r[2])] for r in rows]


def _version_bullets(an: Analysis) -> list[str]:
    fam = an.pcs7_family
    step7 = sorted({re.sub(r" ->.*| \(.*", "", v.value) for v in an.versions
                    if v.item.startswith("STEP 7") and not v.item.endswith("(kurulu)")})
    wincc = sorted({re.sub(r" \(build.*", "", v.value) for v in an.versions
                    if v.item == "WinCC" and not v.value.startswith("build tespit edilemedi")})   # build okunamadı: yazılmaz
    inner = ", ".join([f"STEP 7 {s}" for s in step7] + wincc)
    libs = [v for v in an.versions if v.item in ("APL", "Basis Library", "S7 F Systems Failsafe Blocks")]
    lib_txt = "; ".join(f"{v.item} {v.value}" for v in libs)
    items = []
    # Tüm çıktılarda aynı kaynak: an.pcs7_family + güven. Doğrulanmamış sürüm kesin yazılmaz (teyit listesinde).
    sure = fam and an.pcs7_family_confidence == Confidence.HIGH.value
    src_txt = {"library": "AS library sürümünden", "STEP 7": "STEP 7 sürümünden",
               "WinCC": "WinCC sürümünden"}.get(getattr(an, "pcs7_family_source", ""), "proje dosyalarından")
    head = (f"PCS 7 {fam}" if sure else f"PCS 7 {fam} ({src_txt})"
            if fam else "PCS 7 sürümü belirlenemedi")
    items.append(f"**Versiyon:** {head}" + (f" ({inner})" if inner else "") + "."
                 + (f" Block klasörlerindeki library'ler: {lib_txt}." if lib_txt else ""))
    kurulu = [v for v in an.versions if v.item.endswith("(kurulu)")]
    if kurulu:
        items.append("**Kurulu yazılım (Installed Software export'u):** "
                     + "; ".join(f"{v.item.replace(' (kurulu)', '')} {v.value}" for v in kurulu) + ".")
    mps = defaultdict(set)
    solo_n: dict[str, int] = defaultdict(int)         # multiproject dışı proje -> AS sayısı
    for b in an.block_folders:
        if b.counts:
            if _is_standalone(an, b.info.project):
                solo_n.setdefault(b.info.project, 0)
                continue
            mps[an.mp_of(b.info.project)].add(b.as_label)
    st_by_mp: dict[str, int] = defaultdict(int)       # AS sayısı = HW station sayısı (block klasörü sayısı değil)
    for s in unique_stations(an):
        if _is_standalone(an, s.project):
            solo_n[s.project] += 1
            continue
        st_by_mp[an.mp_of(s.project) if s.project != "-" else "-"] += 1
    if an.discovery.multiprojects and not (solo_n and not (mps or st_by_mp)):
        items.append("**Multiproject'ler:** " + ", ".join(
            f"{tr_upper(mp) if mp != '-' else '-'} ({st_by_mp.get(mp) or len(mps[mp])} AS)"
            for mp in sorted(set(mps) | set(st_by_mp))) or
                     "**Multiproject'ler:** " + _fmt_list([Path(m).stem for m in an.discovery.multiprojects]))
    solo = _standalone_projects(an)
    if solo:                                # yalnız .s7f varken; etiket discovery.project_label
        sd = {(p.rsplit("/", 1)[0] if "/" in p else ""): Path(p).stem for p in solo}
        items.append(f"**{STANDALONE_LABEL.capitalize()}:** " + ", ".join(
            f"{tr_upper(stem)}" + (f" ({solo_n[d]} AS)" if solo_n.get(d) else "") for d, stem in sorted(sd.items())) + ".")
    pdm =[s.pdm_used for s in an.stations if s.pdm_used is not None]
    n_no_export = max(0, len(unique_stations(an)) - len(pdm)) if pdm else 0
    if pdm and not any(pdm) and n_no_export:
        items.append(f"**PDM:** export'u olan station'larda tespit edilmedi (PDM_PARAM 0); {n_no_export} station'ın HW export'u yok, "
                     "orada kontrol edilmedi.")
    elif pdm and any(pdm):
        items.append("**PDM:** PDM ile parametrelenmiş cihaz var: " + ", ".join(s.name for s in an.stations if s.pdm_used) + ".")
    elif pdm:       # yalnız HW export okundu: 'kullanılmıyor' denmez, okunan kaynak sayısı yazılır (negative.py)
        from .negative import NegativeEvidence
        items.append("**PDM:** " + NegativeEvidence("pdm").observe("hw_export", False).text()
                     + ". Okunan: tüm HW export'larında PDM_PARAM 0.")
    m = an.manual
    from . import licenses
    bk = licenses.po_from_backup(an)
    cs = licenses.clean_source
    lic = [f"AS RT PO {m.as_rt_po}" if m.as_rt_po else f"AS RT PO {cs(bk['as_rt_po']['text'])}" if "as_rt_po" in bk else "AS RT PO: eksik",
           f"OS PO {m.os_po}" if m.os_po else f"OS PO {cs(bk['os_po']['text'])}" if "os_po" in bk else "OS PO: eksik",
           f"archive tag {m.archive_tags}" if m.archive_tags else f"archive tag {cs(bk['archive_tags']['text'])}" if "archive_tags" in bk
           else "archive tag: eksik"]
    items.append("**Lisans ihtiyacı:** " + "; ".join(lic)
                 + ". V10 update'inde OS RT PO sayısı artabilir [1, Bölüm 4.3]; mevcut ALM key'leri ile karşılaştırılmalı.")
    return [_plain(docrefs.with_page(x)) for x in items]


def _slave_family(order: str, name: str) -> str:
    for pat, fam in SLAVE_FAMILY:
        if re.match(pat, order.strip(), re.I):
            return fam
    return name or describe(order)[0] or (f"{order} ({_kind_label(order)})" if order else "-")


def os_role_note(o) -> str:
    """OS rol notu: rol dosyadan (SETTINGS.OM, `role_source`) okunduysa teyit notu gösterilmez (tablo / teyit çelişmesin)."""
    return "" if getattr(o, "role_source", "") else (o.role_note or "")


def _kind_label(order: str, kind: str = "") -> str:
    """Modeli bilinmeyen MLFB için Tür etiketi (CPU / CP / IM / modül / GSD ...): satır etiketsiz kalmaz."""
    from . import hw_view
    return hw_view.kind_of(order, gsd=(kind == "GSD"))


def _mlfb_text(order: str, fw: str = "", name: str = "") -> str:
    """'<ad veya model> <FW>': HW Config adı yoksa Released Modules açıklaması, o da yoksa MLFB + Tür."""
    base = (name or "").strip() or describe(order)[0]
    if not base:
        base = f"{order} ({_kind_label(order)})" if order else _kind_label(order)
    return f"{base} {fw}".strip()


def cpu_label(cpus) -> list[str]:
    """Station CPU'ları tek ifadede: aynı tipten 2+ CPU (H-system) -> '2 × <MLFB / model> (H)'; tek CPU aynen."""
    cnt = Counter(_mlfb_text(o, fw, n) for o, fw, n in cpus)
    return [f"{v} × {k} (H)" if v > 1 else k for k, v in cnt.items()]


def _link_rows(links, an: Analysis | None = None) -> list[list[str]]:
    """S7 program ↔ CPU ↔ station satırları; aynı station + aynı program (H-system'de iki CPU) tek satırda birleşir:
    CPU = '2 × <CPU> (H)'. ``an`` verilirse CPU sütunu station'ın CPU modeli (HW Config'teki CPU tipi), HW nesne adı değil
    (nesne adı 'CPU 417-4H-BL' gerçek model 417-5H olabilir)."""
    by_station = {}
    for s in (unique_stations(an) if an is not None else []):
        if s.cpus:
            by_station.setdefault((s.name or "").strip().casefold(), s)
    groups: dict[tuple, list] = {}
    for lk in links:
        groups.setdefault((lk.station_name or f"#{id(lk)}", lk.program_name or str(lk.program_id)), []).append(lk)
    rows = []
    for (_st, prog), lks in groups.items():
        first = lks[0]
        cnt = Counter(lk.cpu_name or "-" for lk in lks)
        cpu = ", ".join(f"{n} × {k} (H)" if n > 1 else k for k, n in cnt.items())
        st = by_station.get((first.station_name or "").strip().casefold())
        if st is not None:
            cpu = ", ".join(cpu_label(st.cpus)) or cpu
        rows.append([prog, next((lk.block_folder for lk in lks if lk.block_folder), None) or "-", cpu,
                     f"{first.station_name} ({first.station_type})" if first.station_name else "-",
                     next((lk.symbol_table for lk in lks if lk.symbol_table), None) or "-"])
    return rows


def unique_stations(an: Analysis) -> list:
    """AS tablosu için station'lar, (proje, ad) başına bir kez. Aynı station birden çok kaynaktan gelebilir
    (HW export + hOmSave7 ağacı / .s7h, iki yedek export); en çok modül içereni tutulur, sıra korunur."""
    best: dict[tuple, object] = {}
    for s in an.stations:
        key = ((s.project or "-").lower(), (s.name or "").strip().lower())
        old = best.get(key)
        if old is None or (sum(s.inventory.values()), len(s.cpus)) > (sum(old.inventory.values()), len(old.cpus)):
            best[key] = s
    return list(best.values())


def unread_hw_stations(an: Analysis) -> list[str]:
    """HW verisi backup'ta okunamayan station'lar (HOBJECT1'den biliniyor, kind='hobject'); doğal sıra."""
    return sorted((s.name for s in unique_stations(an) if getattr(s, "hw_unread", False)), key=_natkey)


def unread_note(an: Analysis) -> str:
    """' N station'ın HW'si backup'ta okunamadı: X, Y.' (okunamayan yoksa boş)."""
    names = unread_hw_stations(an)
    return f" {len(names)} station'ın HW'si backup'ta okunamadı: {_fmt_list(names, 8)}." if names else ""


def display_lib(lib: str) -> str:
    """Dahili library anahtarı -> kullanıcı etiketi ('custom/unknown' İngilizce-dahili görünmez)."""
    return {"custom/unknown": "Custom / tanınmayan author"}.get(lib, lib)


def display_author(a: str) -> str:
    return "header'sız" if a == "(no header)" else a


def visible_warnings(an: Analysis) -> list[str]:
    """Ek B'de satır olarak yazılan uyarılar (unknown.log'da olanlar tekrar edilmez); log'daki uyarı sayısı da bunu kullanır."""
    unk = {(e.path, e.reason) for e in an.unknown.entries if e.path and e.path != "-"}
    return [w for w in an.warnings if not any(p in w and r in w for p, r in unk)]


def _released_all_ok(an: Analysis, tgt: str) -> str:
    """'Tüm modüller ... listesinde' cümlesi; FW'si okunamayan modül varsa 'okunan FW'li modüllerin tümü ...; N modülün FW'si okunamadı'."""
    s = _released_all_ok_base(an, tgt)
    n = sum(m.count for m in (getattr(an, "hw_matches", None) or []) if m.kind == "modül" and "FW okunamadı" in (m.status or ""))
    if not n:
        return s
    s = s.replace("Tüm modüller ", "FW'si okunan modüllerin tümü ", 1) if s.startswith("Tüm modüller ") else \
        s.replace("modüllerin tümü", "FW'si okunan modüllerin tümü", 1).replace("tüm modülleri", "FW'si okunan tüm modülleri", 1)
    return s.rstrip() + f" {n} modülün FW'si okunamadı (HW Config'ten teyit edin). "


def _released_all_ok_base(an: Analysis, tgt: str) -> str:
    """'Tüm modüller ... listesinde' cümlesi yalnız HW'si okunan station'lar için; okunamayan varsa kapsam yazılır."""
    # F-block var ama export'ta F-I/O yok (F Configuration Pack'siz export): F-I/O bu kontrole girmedi, 'tüm modüller' denmez
    # doğrulanmamış (teyit listesindeki) bulgu da kapsamı daraltır: verified_view'da all_findings
    f_io = sorted({f.scope for f in (getattr(an, "all_findings", None) or an.findings)
                   if f.check_id == "HW_F_EXPORT_MISSING" and f.scope})
    f_note = (f"F-I/O modülleri HW export'ta görünmüyor ({_fmt_list(f_io, 4)}), bu kontrole girmedi. " if f_io else "")
    if unread_hw_stations(an):
        return f"HW'si okunan station'ların tüm modülleri {tgt} Released Modules listesinde [2]. " + f_note
    if _unsure_hw_stations(an):
        # .s7h taramasından gelen / eşlenemeyen station: HW kesin değil, 'tüm modüller' denmez (yalnız kesin okunanlar)
        return f"Kesin okunan station'ların modüllerinin tümü {tgt} Released Modules listesinde [2]. " + f_note
    if f_io:
        return f"HW'de görünen modüllerin tümü {tgt} Released Modules listesinde [2]. " + f_note
    return f"Tüm modüller {tgt} Released Modules listesinde [2]. "


def _unsure_hw_stations(an: Analysis) -> list[str]:
    """HW'si okunmuş ama kesin olmayan station'lar (`quality.station_sure` false; aynı station'ın başka kaynağı kesinse kesin)."""
    from .quality import station_sure
    sure_keys, all_keys = set(), {}
    for st in an.stations:
        key = ((st.project or "-").lower(), (st.name or "").strip().lower())
        all_keys.setdefault(key, st.name)
        if not getattr(st, "hw_unread", False) and (not hasattr(st, "kind") or station_sure(an, st)):
            sure_keys.add(key)
    unread = {((s.project or "-").lower(), (s.name or "").strip().lower()) for s in unique_stations(an)
              if getattr(s, "hw_unread", False)}
    return sorted((n for k, n in all_keys.items() if k not in sure_keys and k not in unread), key=_natkey)


STANDALONE_LABEL = "multiproject dışı proje"      # discovery.project_label; yalnız backup'ta .s7f varken


def _standalone_projects(an: Analysis) -> list[str]:
    """MP'ye bağlı olmayan .s7p'ler; aynı projenin analiz dışı bırakılan eski kopyaları hariç; .s7f yoksa boş."""
    stale = an.stale_dirs or []
    return [p for p in an.discovery.standalone_projects()
            if not any(p == s or p.startswith(s + "/") or (p.rsplit("/", 1)[0] if "/" in p else "") == s for s in stale)]


def _standalone_dirs(an: Analysis) -> set[str]:
    """MP'ye bağlı olmayan projelerin klasörleri (rel)."""
    return {p.rsplit("/", 1)[0] if "/" in p else "" for p in _standalone_projects(an)}


def _is_standalone(an: Analysis, project: str) -> bool:
    return bool(project) and project != "-" and project in _standalone_dirs(an)


def _as_rows(an: Analysis) -> list[list[str]]:
    from . import hw_view
    summary = hw_view.station_summary(hw_view.analysis_rows(an))
    rows = []
    name_n = Counter((s.name or "").strip().lower() for s in unique_stations(an))
    for s in sorted(unique_stations(an), key=lambda s: _natkey(s.name)):
        cpu = Counter(_mlfb_text(o, fw, n) for o, fw, n in s.cpus)
        cp = Counter(_mlfb_text(o, fw, n) for o, fw, n in s.cps)
        comm = cpu_label(s.cpus) + [k +(f" ({v // 2} çift)" if v > 2 and v % 2 == 0 else (f" ×{v}" if v > 2 else ""))
                                  for k, v in cp.items()]
        fam = Counter()
        for k, n in s.slaves.items():
            m = re.match(r"(.*) \((.*)\)$", k)
            fam[_slave_family(m.group(2), m.group(1)) if m else k] += n
        lines = [", ".join(f"{k} ×{v}" for k, v in fam.items())] if fam else []
        gsd = Counter()
        for k, n in s.gsd.items():
            m = re.match(r"(.*) \((.*)\)$", k)
            gsd[(m.group(1), m.group(2)) if m else (k, "")] += n
        for (nm, g), n in gsd.items():
            lines.append(f"{nm} ×{n} ({'GSD' if g.upper().endswith(('.GSD', '.GSE', '.GSG')) else g})")
        if s.field_io:                       # hOmSave7 ağacı: ET 200M (IM modeli) / GSD / PN tek satırda
            lines = [s.field_io]
        b = next((x for x in an.block_folders if x.info.project == s.project and x.counts), None)
        if b and "F-System" in b.features:
            lines.append("F-System")
        label = s.name if name_n[(s.name or "").strip().lower()] < 2 else \
            f"{s.name} ({(s.project or '-').rsplit('/', 1)[-1]})"      # aynı varsayılan station adı iki projede
        rows.append([label, STANDALONE_LABEL if _is_standalone(an, s.project)
                     else tr_upper(an.mp_of(s.project)) if s.project != "-" else "-",
                     ", ".join(comm) or "-", "\n".join(l for l in lines if l) or "-",
                     summary.get(s.name, "-")])
    return rows


def _natkey(s: str):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", s)]


def _standby_of(stby: str, srv: str, servers) -> bool:
    """Standby OS projesi bu server'ın eşi mi: adı server adıyla başlıyor ve daha uzun bir server adı da önek değil
    (OS_SRV1_StBy -> OS_SRV1; OS_SRV10_StBy -> OS_SRV10, OS_SRV1 değil)."""
    s, cands = stby.casefold(), [o.info.name.casefold() for o in servers if stby.casefold().startswith(o.info.name.casefold())]
    return bool(cands) and max(cands, key=len) == srv.casefold() and s.startswith(srv.casefold())


def _os_rows(an: Analysis) -> list[list[str]]:
    from types import SimpleNamespace as N

    from .licenses import lic_role
    from .readiness import pc_station_evidence, single_pcs
    by_mp: dict[str, list] = defaultdict(list)
    es_any = any(o.in_es for o in an.os_projects)
    for o in an.os_projects:
        if o.in_es or not es_any:            # yalnız-OS girdide (.s7p yok) tüm OS projeleri listelenir
            by_mp[an.mp_of(o.info.project)].append(o)
    rows = []
    for mp, ops in sorted(by_mp.items()):
        servers = [o for o in ops if o.role == "server"]
        standby = [o for o in ops if o.role == "standby"]
        clients = [o for o in ops if o.role == "client"]
        eng = [o for o in ops if o.role == "es"]
        refs = [o for o in ops if o.role == "reference"]
        parts = []
        pcev = pc_station_evidence(N(pc_stations=[p for p in (getattr(getattr(an, "netpro", None), "pc_stations", None)
                                                              or []) if an.mp_of(p.project) == mp]))
        n_single = sum(1 for s in servers if lic_role(s) == "single")
        for s in servers:
            if lic_role(s) == "single" and not (standby or clients):
                pcs = single_pcs(pcev)            # OS nesneli server PC'si single listesinde görünmez (lisansla aynı kural)
                if n_single > 1:            # birden çok single projesi: hangi PC'nin hangi projeyi çalıştırdığı bilinmez, PC'ler bir kez
                    last = s is [x for x in servers if lic_role(x) == "single"][-1]
                    parts.append(f"OS single station ({s.info.name})"
                                 + (f"; OS PC: {_fmt_list(pcs, 6)}" if last and pcs else ""))
                    continue
                parts.append(f"OS single station ({s.info.name}" + (f"; {len(pcs)} OS PC: {_fmt_list(pcs, 4)}, "
                             "aynı proje WinCC Appl. Ref. ile)" if len(pcs) > 1 else ")"))
                continue
            srv_pcs = pcev["master"] + pcev["standby"]
            multi = len(servers) > 1            # birden çok server projesi: PC listesi her satırda tekrarlanmaz, bir kez yazılır
            # standby eşi: tek server'da hepsi; birden çok server'da adı server adıyla başlayan (OS_SRV1 -> OS_SRV1_StBy),
            # eşi bulunamayanlar ilk server'a değil ayrı yazılır (her server'a tüm standby'lar yazılmaz)
            mine = standby if not multi else [x for x in standby if _standby_of(x.info.name, s.info.name, servers)]
            red = mine or (pcev["standby"] and not multi) or (multi and not standby and pcev["standby"])
            parts.append(("Redundant OS server" if red else "OS server") + f" ({s.info.name}"
                         + (f" + {', '.join(x.info.name for x in mine)}" if mine else "")
                         + (f"; PC: {' + '.join(srv_pcs)}" if srv_pcs and not multi else "") + ")")
            if multi and s is servers[-1]:
                loose = [x.info.name for x in standby if not any(_standby_of(x.info.name, y.info.name, servers)
                                                                  for y in servers)]
                if loose:
                    parts.append(f"standby: {', '.join(loose)}")
                if srv_pcs:
                    parts.append(f"server PC'leri: {' + '.join(srv_pcs)}")
        if clients:
            groups = len(an.client_groups)
            parts.append(f"{len(clients)} OS client projesi" + (f" ({groups} içerik grubu)" if groups > 1 else
                         f" ({_fmt_list([o.info.name for o in clients], 4)})" if not es_any else "")
                         + (f", {len(pcev['client'])} client PC ({_fmt_list(pcev['client'], 4)})" if pcev["client"] else ""))
        if eng:
            parts.append(", ".join(f"{o.info.name} (ES + tam OS)" for o in eng))
        elif es_any:
            parts.append(f"ES ×{len(pcev['es'])} ({_fmt_list(pcev['es'], 4)})" if len(pcev["es"]) > 1 else "ES")
        if pcev["ph"]:
            parts.append(f"Process Historian ({_fmt_list(pcev['ph'], 4)})")
        if refs:
            parts.append(f"referans (client sayılmadı): {', '.join(o.info.name for o in refs)}")
        base = servers or ops
        pics = sum(o.pictures.get("custom", 0) for o in base)
        scripts = sorted({s.rsplit("/", 1)[-1].rsplit(".", 1)[0] for o in base for s in o.scripts})
        line2 = f"{pics} custom PDL picture" + (f", VBS global script'ler ({_fmt_list(scripts, 4)})" if scripts else "")
        rows.append([tr_upper(mp) if mp != "-" else "-", ", ".join(parts) + "\n" + line2])
    return rows


def _wincc_rows(an: Analysis) -> list[list[str]]:
    rows = []
    roles = {o.info.name: (o, an.mp_of(o.info.project)) for o in an.os_projects if o.in_es}
    for name, w in sorted(an.wincc.items()):
        mp = roles.get(name, (None, "-"))[1]
        kinds = Counter(c.kind for c in w.connections)
        conn = ", ".join(f"{k} {v}" for k, v in sorted(kinds.items()))
        opc = [f"{c.name} ({c.opc_vendor})" if c.opc_vendor else c.name for c in w.connections if c.kind == "opc"]
        rows.append([tr_upper(mp) if mp != "-" else "-", name, fmt_num(w.total_tags),
                     fmt_num(w.alarms),
                     f"{len(w.connections)} ({conn})" + (f"\nOPC: {_fmt_list(opc, 4)}" if opc else "")])
    return rows


def prep_list(an: Analysis) -> list[str]:
    """Otomatik upgrade hazırlık listesi (dry-run öncesi ES'e kurulacak/hazırlanacaklar)."""
    ids = {f.check_id for f in verified_view(an).findings}
    feats = {x for b in an.block_folders for x in b.features}
    items = []
    fam = an.pcs7_family          # kademeli yol ÖZET'te ve Excel 'Ozet'te (burada tekrar edilmez)
    if "F-System" in feats:
        items.append("S7 F Systems + F Configuration Pack (F-block'lar var): hedef versiyonla uyumlu sürüm Compatibility Tool'dan "
                     "kontrol edilmeli; HW export F Configuration Pack kurulu PC'den alınmalı.")
    if "PCS 7 Lib V7.1" in feats or "LIB_STD_LIB" in ids:
        items.append("PCS 7 Library V7.1 SP3 Upd4 (ES) + PCS 7 Faceplates V7.1 SP3 Upd1 (ES + tüm OS) [1, Bölüm 8.5] "
                     "(Siemens 'Downloadable previous versions of SIMATIC PCS 7 Libraries', ID 109480136).")
    gsd = sorted({k for s in an.stations for k in s.gsd})
    if gsd:
        items.append("GSD dosyaları: " + _fmt_list(gsd, 6) + " — HW Config → Options → Install GSD File → 'from the STEP 7 "
                     "project' ile projeden alınabilir.")
    if "SFC" in feats:
        items.append("SFC system block'ları (FB245, FB246, FB300, FC240…FC250) güncel SFC library'den offline block "
                     "klasörüne kopyalanmalı, complete compile [1, Bölüm 9.5].")
    if "LIB_MASTERDATA_DELETE" in ids:
        items.append("Master data library'den OB_DIAG, OR_M_16, OR_M_32 silinmeli [1, Bölüm 4.3].")
    if any(o.sfc.get("filled") for o in an.os_projects):
        items.append("OS compile'da 'SFC visualization' işaretlenmeli (SFC görselleştirme verisi var).")
    m = re.match(r"V(\d+)\.(\d+)", fam or "")
    _os_txt = ("Desteklenen OS: Windows 10 Enterprise LTSC 2019/2021, Windows 11 Enterprise LTSC 2024, Windows Server "
               "2019/2022/2025; SQL Server 2019 [1, Bölüm 4.3]. OS server, BATCH, Route Control, Web server, PH ve "
               "central ES için server OS.")
    if not m or (int(m.group(1)), int(m.group(2))) < (9, 1):
        items.append(f"PC'ler: {DIRECT_UPDATE_RULE} {_os_txt}")
    elif (int(m.group(1)), int(m.group(2))) == (9, 1):
        items.append(f"PC'ler: {SP_CHECK_ACTION} {_os_txt}")
    items.append("License key'ler update öncesi yedeklenmeli [1, Bölüm 4.3]. Software update konfigürasyon "
                 "değişikliğinden önce tamamlanmalı.")
    if an.os_projects:
        items.append("OS design 'WinCC 3D' olmalı (diğer design'lar PCS 7'de onaylı değil) [1, Bölüm 9.6.1]; picture object "
                     "update için @TemplateAPLVer10.PDL / @PCS7TypicalsAPLVer10.PDL + TemplateControl.cfg.")
    if "F-System" in feats:
        items.append("F program şifresi müşteriden alınmalı (Update Block Types / compile sorar); F-@ chart'lar silinmemeli "
                     "[1, Bölüm 9.5.17].")
    if "IM_DRV" in ids:
        items.append("IM_DRV block'ları update öncesi system chart'lardan geçici chart'lara taşınmalı [1, Bölüm 6.1].")
    if "LIB_LOGIC_MATRIX" in ids:
        lm_sts = [str(v.get("status", "")) for v in (an.lm_status or {}).values()]
        if lm_sts and all(s.startswith(SETUP_UNUSED) for s in lm_sts):      # durum biliniyor: koşullu cümle yok
            items.append("Logic Matrix kurulu, kullanılmıyor: kaldırma kararı müşteriyle alınmalı; kalacaksa library "
                         "update zorunlu [1, Bölüm 9.9.4].")
        elif any(s.startswith("kullanılıyor") for s in lm_sts):
            items.append("Logic Matrix kullanılıyor: library update zorunlu [1, Bölüm 9.9.4].")
        else:
            items.append("Logic Matrix: kullanılıyorsa library update zorunlu [1, Bölüm 9.9.4]; kullanılmıyorsa kaldırma kararı.")
    return [docrefs.with_page(x) for x in items]


def _existing_summary(an: Analysis) -> str:
    from . import licenses
    ex = licenses.effective_existing(an.manual)
    ex = {k: e for k, e in ex.items() if k not in licenses.PO_LABELS}       # PO / archive tag ayrı satırlarda
    return "; ".join(f"{licenses.EXISTING_KEYS[k]} {e.text}" for k, e in ex.items()) or "eksik"


LICENSE_ROWS_MAX = 15       # kademe başına tablo satırı (kalanı Excel 'Lisans_Upgrade')


def license_section(an: Analysis, doc: list, an_all: Analysis | None = None) -> None:
    """HTML / MD (full): 'Gerekli upgrade lisansları' — teklif ürün listesiyle aynı satırlar (offer.rules, fiyatsız).
    Teklif girdisi alınamazsa kademe görünümü (kaynak sürüm → V10.0 SP2 kademe zinciri, paketler)."""
    from . import licenses
    v = licenses.build_view(an)
    offer = offer_rows(an_all or an)
    doc.append(Heading(1, "Gerekli upgrade lisansları"))
    lines = licenses.section_lines(v)
    if offer is not None:
        # adetler ürün tablosunda, opsiyonlar 'Kullanılan opsiyon / add-on' tablosunda, BATCH / RC / PH müşteri sorularında
        lines = [x for x in lines if not x.startswith(("**Adetler:**", "**Opsiyon durumu:**"))]
    doc.append(Bullets(lines))
    if offer is not None:
        rows, ids = offer
        if rows:
            for grp in dict.fromkeys(r[0] for r in rows):                   # Item Group başına tablo (uzun liste bölünür)
                part = [(r, i) for r, i in zip(rows, ids) if r[0] == grp]
                doc.append(Table(OFFER_HEADERS, [r for r, _ in part[:LICENSE_ROWS_MAX]], widths=[22, 20, 6, 52],
                                 row_ids=[i for _, i in part[:LICENSE_ROWS_MAX]]))
                if len(part) > LICENSE_ROWS_MAX:
                    doc.append(Note(_more(len(part) - LICENSE_ROWS_MAX, "Lisans_Upgrade", "kalem")))
            doc.append(Note("Teklif taslağının ürün listesiyle aynı satırlar. Kademe detayı (goods / online MLFB, mevcut "
                            "lisans): Excel 'Lisans_Upgrade'."))
        else:
            doc.append(Para("Teklif ürün listesinde kalem yok."))
    elif v.rows:
        cols = ["Paket", "İstasyon tipi", "Adet", "MLFB goods", "MLFB online", "Kaynak", "Mevcut lisans", "Gereken"]
        for step in dict.fromkeys(r[0] for r in v.rows):                      # kademe başına tablo (uzun liste bölünür)
            part = [[str(c) if c != "" else "-" for c in r[1:]] for r in v.rows if r[0] == step]
            doc.append(Para(f"**Kademe {step}**"))
            doc.append(Table(cols, part[:LICENSE_ROWS_MAX], widths=[24, 11, 5, 12, 12, 14, 8, 14]))
            if len(part) > LICENSE_ROWS_MAX:
                doc.append(Note(_more(len(part) - LICENSE_ROWS_MAX, "Lisans_Upgrade", "paket")))
        doc.append(Note("Excel: 'Lisans_Upgrade'."))
    n_client = sum(1 for o in an.os_projects if o.role == "client")
    shown = (offer[0] if offer is not None else v.rows) or []
    if n_client and not any("client" in str(c).lower() for r in shown for c in r):
        doc.append(Note(f"OS Client: {n_client} proje — adet teyit"))        # tablo satırı yok: görüntü tutarlılığı
    if v.existing_rows:
        doc.append(Table(licenses.EXISTING_COLUMNS, [[str(c) if c != "" else "-" for c in r] for r in v.existing_rows],
                         widths=[24, 8, 10, 28, 30]))
    alm = an.alm_licenses
    if alm:
        fc = "; ".join(f"{h} ({c})" for h, c in alm.field_classes())
        doc.append(Note(f"ALM export'u ({alm.source_file}): {len(alm)} kayıt. Alanlar: {fc}. License key ve seri değeri okunmadı."))


def compile_option_rows(an: Analysis) -> list[list[str]]:
    """OS projesi başına son OS compile ayarları (wincproj/<OS>/TRANSFER.LOG başlığı): [OS, mod, kapsam, SFC, archive tags, area]."""
    from .checks import os_compile_options
    rows = []
    for name, o in os_compile_options(an):
        areas = o.get("areas") or []
        act = [a for a, _os, on in areas if on]
        rows.append([name, o.get("compilation_mode", "-"), o.get("scope", "-"),
                     "Yes" if o.get("sfc_visualization") else "No" if "sfc_visualization" in o else "-",
                     (("Yes" + (f" (min {o['archive_min_cycle']})" if o.get("archive_min_cycle") else ""))
                      if o.get("archive_tags") else "No" if "archive_tags" in o else "-"),
                     (f"{len(areas)} area OS'e atanmış" + (f"; compile'da aktif: {_fmt_list(act, 6)}" if act else "")) if areas else "-"])
    return rows


def _compile_summary(an: Analysis) -> str:
    """'Compile OS wizard' manuel maddesi: TRANSFER.LOG'dan okunanlar; okunamadıysa ''."""
    rows = compile_option_rows(an)
    if not rows:
        return ""
    return "; ".join(f"{r[0]}: {r[1]}, SFC Visualization {r[3]}, Archive tags {r[4]}, {r[5]}" for r in rows)


def _pc_station_backup_text(an: Analysis) -> str:
    """PC station listesi manuel girilmediyse: backup'ta (NetPro / HW Config) PC station okunduysa 'eksik' yazılmaz."""
    pcs = [p.name for p in (getattr(getattr(an, "netpro", None), "pc_stations", None) or [])]
    return f"backup'ta (NetPro): {len(pcs)} PC station" if pcs else "eksik"


def _has_redundant_io(an) -> bool:
    """Backup'ta Redundant IO library block'u (RED_IO52 vb., Siemens) okunduysa 'kullanılıyor mu' sorusu sorulmaz."""
    return any("Redundant IO library" in (b.libraries or {}) for b in an.as_folders)


def _batch_question(an) -> str:
    """BATCH / Route Control / PH / Information Server sorusu; PH PC station'ı backup'ta (NetPro) görünüyorsa PH sorulmaz."""
    from .readiness import pc_station_evidence
    ph = bool(pc_station_evidence(getattr(an, "netpro", None))["ph"])
    names = "BATCH / Route Control / Information Server" if ph else "BATCH / Route Control / Process Historian / Information Server"
    return f"{names} varlığı: her biri kendi update bölümüne tabi."


def manual_items(an: Analysis) -> list[list[str]]:
    """[konu, durum/değer] — backup'tan okunamayan, kullanıcıdan istenen bilgiler (ek prompt bölüm 11)."""
    from . import licenses
    m = an.manual
    bk = licenses.po_from_backup(an)
    alm, sw = an.alm_licenses, an.installed_software
    rows = [
        ["AS RT PO (PCS 7 License Information)", m.as_rt_po or (licenses.clean_source(bk["as_rt_po"]["text"]) if "as_rt_po" in bk else "eksik")],
        ["OS PO", m.os_po or (licenses.clean_source(bk["os_po"]["text"]) if "os_po" in bk else "eksik")],
        ["Archive tag", m.archive_tags or (licenses.clean_source(bk["archive_tags"]["text"]) if "archive_tags" in bk else "eksik")],
        ["Mevcut lisanslar (kalem, adet, sürüm)", _existing_summary(an)],
        ["Tesisteki lisans key'leri (ALM)", m.license_keys or (f"ALM export'u backup'ta ({len(alm)} kayıt)" if alm else "eksik")],
        ["PC station listesi (wincproj karşılaştırması)", ", ".join(m.pc_stations) if m.pc_stations else _pc_station_backup_text(an)],
        ["Compile OS wizard ekranları (area→OS ataması, SFC visualization işareti)", _compile_summary(an) or "eksik (backup'tan okunamıyor)"],
        ["Tesis PC'lerinin 'Installed SIMATIC software' listesi (opsiyonel)",
         f"Installed Software export'u backup'ta ({', '.join(sw.hosts)})" if sw is not None and sw.items else "eksik"],
    ]
    q = ["ENG ve SRV OS projelerinden hangisinin (veya ikisinin) taşınacağını müşteriyle belirle."
         if any(d.kind == "os_pair" for d in an.os_diffs) else "",
         "Modül arızası (diagnostic) alarmlarının operatör client'larında görünüp görünmediğini müşteriyle belirle." if any(
             d.diag_only_a or d.diag_only_b for d in an.export_diffs) else "",
         "Arşivin (runtime ALG/TLG) taşınıp taşınmayacağını müşteriyle belirle."
         if any(o.archives.get("segments") or o.archives.get("archive_manager") for o in an.os_projects) else "",
         "Logic Matrix'in kaldırılıp kaldırılmayacağına müşteriyle karar ver." if any(
             s["status"].startswith("kurulu, kullanılmıyor") for s in an.lm_status.values()) else "",
         "3rd party OPC bağlantılarından hangi server'ın hâlâ kullanıldığını müşteriden öğren." if any(
             c.kind == "opc" for w in an.wincc.values() for c in w.connections) else "",
         "TCP/IP OS bağlantısının hangi AS'e gittiğini (redundans) müşteriden öğren." if any(
             c.kind == "tcpip" for w in an.wincc.values() for c in w.connections) else "",
         "Maintenance Station kullanımı: kullanılıyorsa OS'lara 'Options/Maintenance functions for OS' paketi [1, 4.3]",
         _batch_question(an),
         "" if _has_redundant_io(an) else "Redundant IO library kullanımı ve sürümü."]
    # 'AS bazında izin verilen duruş süreleri' GENERIC_OPEN_ITEMS'ta (tek yerde)
    rows += [["Müşteri sorusu", x] for x in q if x]
    return [[k, _plain(v)] for k, v in rows]


COMM_STATION_TEXT = "haberleşme station'ı (chart yok)"


def as_kind(b) -> str:
    """Block klasörü türü (analyze `as_kind`: proses / haberleşme / boş); alan yoksa 'proses'."""
    return getattr(b, "as_kind", "proses")


def _software_rows(an: Analysis, full: bool = True) -> list[list[str]]:
    from .parsers.subblk import CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS
    rows = []
    for b in sorted((b for b in an.as_folders if b.counts), key=lambda b: _natkey(b.as_label)):   # library projesi AS değil
        kind = as_kind(b)
        if kind == "boş":                        # boş AS: satır yok
            continue
        if kind == "haberleşme":
            rows.append([b.as_label, COMM_STATION_TEXT, "—"])
            continue
        libs = []
        for lib, short in (("APL", "APL"), ("Basis Library", "Basis Library")):
            vs = sorted({author_version(a) or a for a in b.libraries.get(lib, {})})
            if vs:
                libs.append(f"{short} {'/'.join(vs)}")
        if "ELEMENTA" in b.features:
            libs.append("ELEMENTA")
        lines = [", ".join(libs)] if libs else []
        if "SFC" in b.features:
            n = b.fb_instances.get(300, 0)
            lines.append("SFC" + (f" ({n} instance)" if n else ""))
        if "Logic Matrix" in b.features:
            lines.append("Logic Matrix")
        if "Modbus TCP / Siemens add-on" in b.features:
            lines.append("Modbus TCP / Siemens add-on")
        if "PCS 7 Lib V7.1" in b.features:
            lines.append("PCS 7 Library V7.1")
        if "F-System" in b.features:
            vs = sorted({author_version(a) or a for a in b.libraries.get("S7 F Systems Failsafe Blocks", {})})
            fb = [x.split(" ", 1)[-1] for x in b.f_blocks_from_symbols]
            lines.append("S7 F Systems" + (f", Failsafe Blocks {'/'.join(vs)}" if vs else "")
                         + (f" ({_fmt_list(fb, 5)})" if fb else ""))
        if b.standard_blocks:
            lines.append("Siemens standart (isimden): " + _fmt_list(sorted({x.split(" ", 1)[-1] for x in b.standard_blocks}), 6))
        if b.protected:
            lines.append(_protected_line(b))
        custom = []
        if b.custom_blocks:
            names = [c.name.replace(" (symbol)", "") or f"FB{c.number}" for c in b.custom_blocks]
            # etkin instance (c.instances) multi-instance'ı kapsayan FB'ye de yazar: toplamda aynı DB iki kez sayılmasın diye
            # doğrudan instance DB'leri (her DB bir kez) toplanır
            n_inst = sum(b.fb_instances.get(c.number, 0) for c in b.custom_blocks)
            inst_txt = f", {n_inst} instance" if b.memo_available else ""
            if full:
                custom.append(_fmt_list(names, 8) + (f" (toplam {n_inst} instance)" if b.memo_available else ""))
            else:
                n_cfb = sum(1 for c in b.custom_blocks if c.category in (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS))
                rest_b = len(names) - n_cfb
                custom.append(f"{n_cfb} custom FB" + (f" + {rest_b} header'sız / tanınmayan author'lu block" if rest_b else "")
                              + f"{inst_txt} (liste: Excel 'Custom_Blocklar')")
            for c in b.custom_blocks:
                if c.headerless:
                    custom.append(f"FB{c.number} {c.name.replace(' (symbol)', '')} header'sız"
                                  + (" STL" if lang_name(c.lang) == "STL" else "") + " block")
            noinst = [c.name or f"FB{c.number}" for c in b.custom_blocks if c.instances == 0 and b.memo_available]
            if noinst:
                if full:
                    shown = set(names[:8])
                    extra = [x for x in noinst if x not in shown]
                    custom.append(f"{len(noinst)} block'ta instance görünmüyor" + (f": {_fmt_list(extra, 4)}" if extra else ""))
                else:
                    custom.append(f"{len(noinst)} block'ta instance görünmüyor")
        for s in b.symbol_only:
            custom.append(f"{s.split(' ', 1)[-1]} symbol table'da var, block klasöründe yok")
        if not full:
            rows.append([b.as_label, _wcap("\n".join(lines) or "-"), _wcap("\n".join(custom) or "—")])
            continue
        rows.append([b.as_label, "\n".join(lines) or "-", "\n".join(custom) or "—"])
    return rows


ARCH_MAX = 6       # "Mevcut mimari" madde üst sınırı (Word dahil)


def _is_h_station(s) -> bool:
    from .readiness import is_h_station          # H sayımının tek kaynağı
    return is_h_station(s)


def architecture_items(an: Analysis) -> list[str]:
    """Mevcut mimari özeti (≤ ARCH_MAX madde): AS sayısı / tipi (H / H olmayan), OS rolleri, ES, client, subnet, setup."""
    items: list[str] = []
    sts = unique_stations(an)
    if sts:
        h = sum(1 for s in sts if _is_h_station(s))
        items.append(f"**AS:** {len(sts)} station (H: {h}, H olmayan: {len(sts) - h}).")
    else:
        n = sum(1 for b in an.as_folders if b.counts)
        if n:
            items.append(f"**AS:** {n} dolu block klasörü (HW Config okunamadı, H / H olmayan ayrımı yok).")
    from .readiness import analysis_station_counts, station_counts_text
    from .readiness import pc_station_evidence
    has_es_pc = bool(pc_station_evidence(getattr(an, "netpro", None))["es"])      # OS projesi yok, ES PC station var
    st_txt = station_counts_text(analysis_station_counts(an)) if an.os_projects or has_es_pc else ""
    if st_txt:
        # rolü teyitte olan client: lisans tablosunda OS Client adedi '-' kalır; sayı burada kesin gibi durmasın
        es_any = any(getattr(o, "in_es", False) for o in an.os_projects)
        noted = sorted({o.info.name for o in an.os_projects if o.role == "client" and getattr(o, "role_note", "")
                        and (getattr(o, "in_es", False) or not es_any)})
        if noted:
            st_txt += f" (client rolü teyit listesinde: {_fmt_list(noted, 3)})"
        items.append(f"**İstasyonlar:** {st_txt}.")             # envanter 'Mevcut durum' ile aynı satır
    from . import netpro_view
    subnets = sum(r[2] for r in netpro_view.structure_rows(getattr(an, "net_structure", None)))   # Ağ yapısı tablosu ile aynı kaynak
    if subnets:
        items.append(f"**Ağ:** {subnets} subnet.")
    ph_txt = plant_hierarchy_text(an)
    if ph_txt:
        items.append(f"**Plant Hierarchy:** {ph_txt}.")
    from .analyze import chart_line, chart_store_line
    store = getattr(an, "chart_store_info", None) or []
    # DOTS02 chart deposu okunduysa TEK kaynak o (envanter 'Chart kayıtları (ES)' ile aynı); LOADREFS sistem chart sayısı yazılmaz
    ch_txt = chart_store_line(store) if store else chart_line(getattr(an, "chart_counts", None) or [])
    if ch_txt:                      # yoksa AS başına: hiyerarşiye atanmış chart / SFC (PH) + '@' sistem chart'ı (LOADREFS)
        items.append(f"**Chart:** {ch_txt}.")
    rs =getattr(an, "required_setups", None) or []
    named = [r for r in rs if r.setup_id != "unknown_author"]
    unused = [r.name for r in named if setup_unused(an, r)]
    if named:
        used = len(named) - len(unused)
        txt = (f"{used} kullanılıyor" if used else "") + (", " if used and unused else "") + (
            f"{len(unused)} kurulu ama kullanılmıyor ({', '.join(unused)})" if unused else "")
        items.append(f"**Opsiyon / add-on:** {txt}; liste aşağıda.")
    return items[:ARCH_MAX]


SETUP_UNUSED = "kurulu, kullanılmıyor"


def setup_unused(an: Analysis, r) -> bool:
    """Opsiyon block'ları var ama kullanılmıyor mu (Logic Matrix: LIB_LOGIC_MATRIX 'kurulu, kullanılmıyor' ile aynı durum).
    Rapor 'Mevcut mimari', 'Kullanılan opsiyon / add-on' tablosu ve Excel 'Setup_Addon' bunu kullanır (çelişki olmasın)."""
    if getattr(r, "setup_id", "") != "logic_matrix":
        return False
    sts = [str(v.get("status", "")) for v in (getattr(an, "lm_status", None) or {}).values()]
    return bool(sts) and all(s.startswith(SETUP_UNUSED) for s in sts)


def plant_hierarchy_text(an: Analysis) -> str:
    """'111 düğüm, 20 kök (R01, R02, R03, R04, R05…), derinlik 4'; birden çok projede 'Proje: …; Proje: …'. PH yoksa ''."""
    phs = getattr(an, "plant_hierarchies", None) or {}
    parts = []
    for name, s in sorted(phs.items()):
        if s.get("confidence") == "high":
            roots = list(s.get("root_names") or [])
            more = "…" if s.get("roots", 0) > len(roots) else ""
            txt = f"{s.get('nodes', 0)} düğüm, {s.get('roots', 0)} kök" + (f" ({', '.join(roots)}{more})" if roots else "") \
                  + f", derinlik {s.get('depth', 0)}"
        else:
            txt = f"{s.get('nodes', 0)} düğüm (hiyerarşi yapısı doğrulanamadı)"
        parts.append(txt if len(phs) == 1 else f"{name}: {txt}")
    return "; ".join(parts)


def project_line(an: Analysis) -> str:
    """'Proje: Standart / Standart dışı (nedenler)'; nedenler yalnız doğrulanmış ölçütlerse yazılır."""
    pc = getattr(an, "project_class", None)
    if pc is None:
        return ""
    if pc.label == "Standart":
        return "**Proje:** Standart."
    if not pc.metrics.get("confirmed"):
        # teklif / Ek aynı sınıfı yazar: ÖZET'te de sınıf görünür, nedenler yalnız doğrulanmışsa (teyit edilecekler ilgili bölümde)
        return f"**Proje:** {pc.label}."
    return f"**Proje:** {pc.label} ({'; '.join(pc.reasons)})."


OPTIONS_HEADING = "Kullanılan opsiyon / add-on"
SETUP_HEADERS = ["Ürün", "Mevcut sürüm", "Teklifte"]
OFFER_HEADERS = ["Item Group", "MLFB", "Adet", "Ürün"]
# required_setups id -> teklif kalemi açıklamasında aranan anahtar (offer.rules items[].desc); block library adı -> sürüm
_SETUP_OFFER_KEYS = {"industry": ("industry library",), "logic_matrix": ("logic matrix",), "f_systems": ("f systems",),
                     "sfc": ("sfc visualization",), "pdm": ("pdm",), "opc": ("openpcs",), "safety_matrix": ("safety matrix",)}
_SETUP_LIB = {"apl": "APL", "basis": "Basis Library", "industry": "PCS 7 Industry Library", "logic_matrix": "Logic Matrix",
              "f_systems": "S7 F Systems Failsafe Blocks"}
_OFFER_CACHE: dict = {}


def offer_inputs(an: Analysis):
    """Teklif girdileri (offer.rules.build_offer_inputs; teklif taslağı ile aynı ayar ve kalemler). Tek kaynak: rapor ve
    Excel lisans / opsiyon tabloları buradan beslenir. Import / çalışma hatasında None (eski lisans görünümü, çökme yok)."""
    key = (id(an), id(getattr(an, "manual", None)), id(getattr(an, "isterler", None)), getattr(an, "pcs7_family", None),
           len(getattr(an, "findings", None) or []))
    hit = _OFFER_CACHE.get("v")
    if hit is not None and hit[0] == key and hit[1] is an:
        return hit[2]
    try:
        from . import settings
        from .offer.rules import build_offer_inputs
        oi = build_offer_inputs(an, settings.load(), None, getattr(an, "isterler", None))
        list(oi.items)
    except Exception as e:  # noqa: BLE001 - teklif paketi hatası raporu engellemez
        oi = None
        unk = getattr(an, "unknown", None)
        if unk is not None:
            unk.add("offer", "-", f"teklif girdileri alınamadı, lisans bölümü kademe görünümünde ({type(e).__name__}: {e})")
    _OFFER_CACHE["v"] = (key, an, oi)
    return oi


def offer_rows(an: Analysis) -> tuple[list[list[str]], list[list[str]]] | None:
    """Teklif ürün listesi satırları [Item Group, MLFB, Adet, Ürün] + satır Finding ID'leri; teklif girdisi yoksa None."""
    oi = offer_inputs(an)
    if oi is None:
        return None
    rows, ids = [], []
    for p in oi.items:
        if p.kind == "HW değişimi" and not p.mlfb:          # halefsiz donanım lisans tablosuna girmez (farklı birim): 'Hardware uyumluluk'ta
            continue
        rows.append([p.item_group or "-", p.mlfb or "-", str(p.qty) if p.qty is not None else "-", p.desc])
        ids.append(list(p.finding_ids))
    return rows, ids


def _setup_version(an: Analysis, r) -> str:
    """Mevcut sürüm: block klasörlerindeki author sürümleri (V..); yoksa Installed Software'deki kurulu sürüm."""
    lib = _SETUP_LIB.get(r.setup_id)
    vs = sorted({author_version(a) or a for b in an.as_folders if b.counts for a in b.libraries.get(lib, {})} if lib else set())
    vs = sorted((v for v in vs if re.match(r"V\d", v)), key=lambda v: [int(x) for x in re.findall(r"\d+", v)])
    if vs:
        return "/".join(vs)
    m = re.match(r"Evet\s*\((.+)\)", r.installed or "")
    return m.group(1) if m else "-"


def required_setup_rows(an: Analysis, full: bool = True) -> list[list[str]]:
    """'Kullanılan opsiyon / add-on': [Ürün, Mevcut sürüm, Teklifte] (required_setups + teklif kalemleri).
    Tanınmayan author'lar tek satırda (author başına satır yok)."""
    oi = offer_inputs(an)
    items = list(oi.items) if oi is not None else []
    other = " ".join(str(x[2]) for x in getattr(oi, "other_costs", []) or []).lower() if oi is not None else ""
    rows, unknown = [], []
    for r in getattr(an, "required_setups", None) or []:
        if r.setup_id == "unknown_author":
            unknown.append(r.name.split(": ", 1)[-1])
            continue
        keys = _SETUP_OFFER_KEYS.get(r.setup_id, ())
        hit = [p for p in items if keys and not (p.item_group or "").startswith("Lisans upgrade")      # istasyon paketleri değil
               and any(k in (p.desc or "").lower() for k in keys)]
        if hit:
            need = "; ".join((f"{p.desc} ×{p.qty}" if p.qty else p.desc) + (f" ({p.mlfb})" if p.mlfb else "") for p in hit)
        elif r.setup_id == "modbus" and "modbus" in other:
            need = "Diğer Maliyetler: add-on lisans satırı"
        else:
            need = "Ayrı kalem yok" if oi is not None else "-"
        name = r.name + (f" ({SETUP_UNUSED})" if setup_unused(an, r) else "")
        rows.append([name, _setup_version(an, r), need if full else _wcap(need, 14)])
    if unknown:
        rows.append([f"Tanınmayan author'lar: {_fmt_list(sorted(unknown), 6)}", "-",
                     "Ayrı kalem yok"])
    return rows


def build_document(an: Analysis, full: bool = True) -> list:
    doc: list = []
    an_all, an = an, verified_view(an)        # ana bölümler: doğrulanmış bulgular; kalanı son bölüm (teyit)
    by_group = group_findings(an)
    fam = an.pcs7_family
    path = staged_path_from(fam)
    tgt = an.target.replace("SP", " SP")
    t = 0

    def cap(text):
        nonlocal t
        t += 1
        return f"Tablo {t}: {text}"

    # ---------------- ÖZET ----------------
    title, last = decision(an, dims_note=full)
    doc.append(Topline("ÖZET"))
    doc.append(Heading(1, title))
    if fam:
        doc.append(Para(f"{_mp_phrase(an)} **PCS 7 {fam}** ailesinde. Software Update manual'ı [1] V7.1 SP4 ve üzeri "
                        f"projelerin doğrudan {tgt}'ye taşınmasına izin veriyor; geçiş "
                        f"**{fam} → {' → '.join(path)}** olacak şekilde kademeli yapılacak. {last}"))
    elif an.stations or an.hw_tree:
        doc.append(Para(f"PCS 7 versiyonu backup'tan otomatik tespit edilemedi (WinCC projesinde build bilgisi "
                        f"bulunamadı veya tanınmadı). {last}"))
    else:
        doc.append(Para(f"PCS 7 versiyonu backup'tan otomatik tespit edilemedi (HW Config export ve WinCC projesi "
                        f"bulunamadı veya tanınmadı). {last}"))
    pline = project_line(an)
    if pline:
        doc.append(Para(pline if full else _first_sentence(pline, 40)))
    if full and pline and plant_hierarchy_text(an):      # bilgi: PH sayısal ölçüt değil (eşik tanımsız), sınıfı etkilemez
        doc.append(Para("Plant hierarchy proje sınıfı ölçütü değildir; yalnız bilgi olarak yazıldı (Mevcut mimari)."))
    arch = architecture_items(an)
    if arch:
        doc.append(Heading(2, "Mevcut mimari"))
        doc.append(Bullets(arch))
    if full:        # çalışma raporu: önce backup kapsamı (ne var / ne yok), sonra 6 boyutlu hazırlık hükmü (Word yapısı değişmez)
        from .readiness import COVERAGE_COLUMNS, coverage_user_rows
        doc.append(Heading(2, "Backup kapsamı (alt sistem bazında)"))
        doc.append(Table(list(COVERAGE_COLUMNS), coverage_user_rows(an), widths=[11, 16, 14, 12, 33, 14]))
        doc.append(Heading(2, "Hazırlık boyutları"))
        doc.append(Bullets([f"**{lab}:** {st}. {note}" for lab, st, note in readiness_dimensions(an_all)]))
    summ = _summary_rows(an, by_group)
    if not full:
        summ = [[a, b, _wcap(c)] for a, b, c in summ]
    doc.append(Table(["Konu", "Durum", "Not"], summ, cap("Genel değerlendirme"),
                     badge_cols=[1], widths=[26, 16, 58]))

    # ---------------- PROJE ENVANTERİ ----------------
    doc.append(Topline("PROJE ENVANTERİ"))
    doc.append(Heading(1, "Proje bilgileri"))
    doc.append(Bullets(_version_bullets(an)))
    if an.stations:
        doc.append(Table(["AS", "MP", "CPU / haberleşme", "Saha I/O ve cihazlar", "Released Modules V10.0 SP2"], _as_rows(an), cap("AS envanteri"),
                         widths=[9, 13, 28, 28, 22]))
    elif no_as_data(an):
        doc.append(Para(NO_AS_TEXT))
    else:
        doc.append(Para("HW Config bulunamadı (.cfg export veya .s7h yok); AS envanteri çıkarılamadı."))
    if an.os_projects:
        osr = _os_rows(an)
        if not full:
            osr = [[a, _wcap(b)] for a, b in osr]
        doc.append(Table(["MP", "OS / PC yapısı"], osr, cap("OS yapısı"), widths=[20, 80]))
    if an.wincc:
        doc.append(Table(["MP", "OS", "Tag (DmTag + struct)", "Alarm", "Connection"], _wincc_rows(an), cap("WinCC yapısı"),
                         widths=[14, 14, 16, 12, 44]))
    sw = _software_rows(an, full)
    if sw:
        doc.append(Table(["AS", "Library / opsiyon", "Custom block'lar"], sw, cap("Yazılım içeriği"), widths=[10, 45, 45]))
    srows = required_setup_rows(an_all, full) if full else []                # Word'de yok (HTML / Excel'de; teklif kalemleri teklifle aynı)
    if srows:
        doc.append(Heading(1, OPTIONS_HEADING))
        doc.append(Table(SETUP_HEADERS, srows, widths=[34, 16, 50]))    # numarasız (Tablo 1-6 numaralandırması bozulmasın)

    # ---------------- RİSKLER ----------------
    doc.append(Topline("RİSKLER"))
    doc.append(Heading(1, "Zorluklar"))
    if by_group:
        rows, row_ids = [], []
        for label, fs in by_group:
            row_ids.append([f.fid for f in fs])
            # her iki modda ilk cümle; çalışma raporunda tüm bulgular (tam metin Ek C + Excel 'Bulgular')
            if full:
                texts = [_finding_text(f, label, short=True) for f in fs]
                if label == "Custom block'lar":
                    texts.insert(0, "Recompile ve fonksiyon testi gerekli. **Bu block'ların kullanıldığı CFC'ler** kontrol edilmeli.")
                rows.append([label, _sev_range(fs), "\n".join(texts), _actions_text(fs)])
            else:
                # müşteri raporu: ilk bulgunun ilk cümlesi + "+N daha"; tam metin HTML + Excel 'Bulgular'
                fs = sorted(fs, key=lambda f: -_SEV_ORDER.index(f.severity))   # en kötü bulgu Word'de görünsün
                more = f"\n+{len(fs) - 1} bulgu daha (Excel 'Bulgular')" if len(fs) > 1 else ""
                budget = WORD_CELL_MAX - (6 if more else 0)
                if label == "Custom block'lar":
                    first = "Recompile ve fonksiyon testi gerekli; kullanıldığı CFC'ler kontrol edilmeli."
                else:
                    first = _finding_text(fs[0], label, short=True, words=budget - 1)
                rows.append([label, _sev_range(fs), _wcap(first, budget) + more, _actions_text(fs, 1, WORD_CELL_MAX)])
        doc.append(Table(["Konu", "Etki", "Açıklama", "Aksiyon (sorumlu)"], rows, cap("Zorluklar ve etkileri"),
                         badge_cols=[1], widths=[16, 10, 50, 24], row_ids=row_ids))
    else:
        doc.append(Para("Bulgu yok."))

    if full:
        doc.append(Heading(1, "Upgrade hazırlık listesi"))
        doc.append(Bullets(prep_list(an)))
        _netpro_section(an, doc)
        _comm_section(an, doc)
        _wincc_conn_section(an, doc)
        _wincc_mdf_section(an, doc)
        license_section(an, doc, an_all)
        _open_section(an, doc)
        _readiness_section(an, doc)
        if an.diag is not None:
            _diag_section(an, doc)

    if not full:
        _word_license(doc, an_all)                # müşteri raporu: kısa teklif ürün listesi (tam: HTML / Excel)
        _confirm_section(an_all, doc)
        _references(doc)                                     # Word: Referanslar en son bölüm
        return doc

    _references(doc)
    _appendix(an, doc)
    _confirm_section(an_all, doc)
    return doc


def _references(doc: list) -> None:
    doc.append(Heading(1, "Referans dokümanlar"))
    doc.append(Table(["No", "Doküman", "Doküman no.", "Tarih"], REFERENCES, widths=[6, 56, 22, 16]))


WORD_LICENSE_ROWS = 12      # Word kısa lisans tablosu: en fazla satır (kalanı HTML / Excel 'Lisans_Upgrade')


def _word_license(doc: list, an_all: Analysis) -> None:
    """Word (müşteri raporu): teklif ürün listesiyle aynı kalemler, tek kısa tablo. Teklif girdisi yoksa bölüm yazılmaz."""
    offer = offer_rows(an_all)
    if offer is None or not offer[0]:
        return
    rows, ids = offer
    doc.append(Heading(1, "Gerekli upgrade lisansları"))
    doc.append(Table(OFFER_HEADERS, rows[:WORD_LICENSE_ROWS], widths=[22, 20, 6, 52],      # numarasız (Tablo 1-6 bozulmaz)
                     row_ids=ids[:WORD_LICENSE_ROWS]))
    if len(rows) > WORD_LICENSE_ROWS:
        doc.append(Note(_more(len(rows) - WORD_LICENSE_ROWS, "Lisans_Upgrade", "kalem")))


COMM_HEADERS = ["AS", "Block", "DB", "ID", "R_ID", "Partner", "Durum", "Karşı block"]
TCON_HEADERS = ["AS", "DB", "Bağlantı ID", "Aktif", "Local port", "Remote IP", "Remote port"]


def _hex(v) -> str:
    return f"0x{v:X}" if isinstance(v, int) else "-"


def comm_rows(an: Analysis) -> list[list[str]]:
    """AS-AS haberleşme tablosu (parsers.comm_params.CommMatch): AS | Block | DB | ID | R_ID | Partner | Durum | Karşı block."""
    rows = []
    for m in sorted(getattr(an, "comm_matches", None) or [], key=lambda m: (_natkey(m.as_label), m.fb, m.db, m.id)):
        blk = f"{m.fb_name or 'FB'} (FB{m.fb})"
        rows.append([m.as_label, blk, f"DB{m.db}", _hex(m.id), _hex(m.r_id), m.partner or "-", m.status,
                     m.counterpart or m.detail or "-"])
    return rows


def tcon_rows(an: Analysis) -> list[list[str]]:
    """Modbus TCON_PAR satırları (IP:port)."""
    rows = []
    for label, lst in sorted((getattr(an, "tcon_pars", None) or {}).items(), key=lambda kv: _natkey(kv[0])):
        for t in sorted(lst, key=lambda t: (t.db, t.offset)):
            rows.append([label, f"DB{t.db}" + (f" {t.db_name}" if t.db_name else ""), _hex(t.id), "evet" if t.active else "hayır",
                         str(t.local_port) if t.local_port else "-", t.remote_ip or "-",
                         str(t.remote_port) if t.remote_port else "-"])
    return rows


def _comm_section(an: Analysis, doc: list) -> None:
    """HTML / MD (full): Haberleşme (AS-AS) tablosu + Modbus TCON_PAR (IP:port). Word'de yok (çelişkiler risk tablosunda).
    Tablolar numarasız; tamamı Excel 'Haberlesme'."""
    from .parsers.comm_params import summary_lines
    rows, trows = comm_rows(an), tcon_rows(an)
    if not rows and not trows:
        return
    doc.append(Heading(1, "Haberleşme (AS-AS)"))
    if rows:
        doc.append(Bullets(summary_lines(an.comm_matches)[:FULL_LIST_MAX]))
        doc.append(Table(COMM_HEADERS, _cap_rows(rows, "Haberlesme"), widths=[8, 20, 9, 7, 9, 14, 20, 28]))
    if trows:
        doc.append(Heading(2, "Modbus TCON_PAR (IP / port)"))
        doc.append(Table(TCON_HEADERS, _cap_rows(trows, "Haberlesme"), widths=[10, 22, 12, 8, 12, 22, 14]))


def _netpro_section(an: Analysis, doc: list) -> None:
    """HTML / MD (full): NetPro bağlantıları. Word'de yok (Tablo numaraları değişmez); tablo numarasız. Tamamı Excel 'Baglantilar'."""
    from . import netpro_view
    np_ = getattr(an, "netpro", None)
    rows = netpro_view.rows(np_, extended=True)
    ext = netpro_view.ext_headers(np_)                        # Tür / Aktif / Subnet: yalnız doğrulanmış veri varsa
    struct = getattr(an, "net_structure", None)
    netpro_view.record_unknown(struct, an.unknown)            # çözülemeyen tip kodu -> unknown.log (kullanıcı tablosunda yok)
    srows = netpro_view.structure_rows(struct)
    if srows:
        doc.append(Heading(1, "Ağ yapısı"))
        doc.append(Table(netpro_view.STRUCT_HEADERS, srows, widths=[28, 36, 16, 16]))
    if not rows:
        return
    doc.append(Heading(1, "Bağlantılar"))
    wd = {"Tür": 18, "Aktif": 6, "Subnet": 18}
    doc.append(Table(list(netpro_view.HEADERS) + ext, rows,
                     widths=[20, 26, 22, 32, 10] + [wd.get(h, 12) for h in ext]))       # eksiksiz liste (S7 connection'lar)


def _protected_line(b) -> str:
    """Know-how protected block'lar: etiket block_category ile aynı kaynaktan (envanterle aynı):
    integratör (Custom) -> 'Siemens dışı author'; diğerleri 'tanınmayan author'."""
    from .parsers.subblk import CAT_CUSTOM
    cat = {f"{c.kind}{c.number}": c.category for c in b.custom_blocks}
    integ = [x for x in b.protected if cat.get(x) == CAT_CUSTOM]
    other = [x for x in b.protected if cat.get(x) != CAT_CUSTOM]
    parts = []
    if integ:
        parts.append(f"Know-how protected (Siemens dışı author, integratör): {_fmt_list(integ, 5)}")
    if other:
        parts.append(f"Know-how protected (tanınmayan author): {_fmt_list(other, 5)}")
    return "\n".join(parts)


def wincc_conn_rows(an: Analysis) -> list[list[str]]:
    """OS projesi başına bağlantı türü dağılımı + ad listesi (IP / parametre dizesi yok). Boşsa []."""
    from .parsers.wincc_conn import summarize
    rows = []
    for osn, s in sorted(summarize(getattr(an, "wincc_conn", None) or []).items()):
        dist = " · ".join(f"{lbl} {s[k]}" for k, lbl in (("named", "Named"), ("industrial_ethernet", "Industrial Ethernet"),
                                                         ("opc", "OPC"), ("diğer", "Diğer")) if s[k])
        rows.append([osn, dist, ", ".join(sorted(s["names"]))])
    return rows


def _wincc_conn_section(an: Analysis, doc: list) -> None:
    """HTML / MD (full): WinCC Tag Management bağlantıları (.mdf). Word'de yok."""
    rows = wincc_conn_rows(an)
    if not rows:
        return
    doc.append(Heading(1, "WinCC bağlantıları"))
    doc.append(Table(["OS projesi", "Tür dağılımı", "Bağlantı adları"], rows, widths=[20, 30, 50]))
    doc.append(Note(f"{sum(1 for _ in rows)} OS projesi. IP / parametre dizesi listelenmez."))


def wincc_mdf_rows(an: Analysis) -> list[list[str]]:
    """OS projesi başına WinCC veritabanı (.mdf) sayıları: tag, alarm, text library dili, bağlantı, User Administrator.
    Yalnız doğrulanmış okumadan (parsers.wincc_mdf, canlı kayıt). Boşsa []."""
    from .parsers.wincc_mdf import summarize
    rows = []
    for osn, c in sorted(summarize(getattr(an, "wincc_mdf", None) or []).items()):
        if c:
            rows.append([osn] + [fmt_num(c[k]) if k in c else "-"
                                 for k in ("tags", "alarms", "languages", "connections", "user_admin")])
    return rows


def _wincc_mdf_section(an: Analysis, doc: list) -> None:
    """HTML / MD (full): OS projesi veritabanından okunan sayılar. Word'de yok."""
    rows = wincc_mdf_rows(an)
    if not rows:
        return
    doc.append(Heading(1, "WinCC veritabanı (OS projesi .mdf)"))
    doc.append(Table(["OS projesi", "WinCC tag", "Alarm (mesaj)", "Text library dili", "Bağlantı",
                      "User Administrator kaydı (kullanıcı + grup)"], rows))
    doc.append(Note("WinCC proje veritabanındaki kayıt sayıları (silinmiş kayıtlar sayılmaz). Archive tag sayısı lisans "
                    "bölümünde (WinCC lisans sayacı dosyası)."))


def _open_section(an: Analysis, doc: list) -> None:
    """Manuel girişler + müşteri soruları + teklif öncesi açık konular (tekrarsız, kısa)."""
    rows = manual_items(an)
    missing = [k for k, v in rows if k != "Müşteri sorusu" and str(v).startswith("eksik")]
    given = [[k, v] for k, v in rows if k != "Müşteri sorusu" and not str(v).startswith("eksik")]
    questions = [v for k, v in rows if k == "Müşteri sorusu"]
    doc.append(Heading(1, "Manuel girişler ve müşteri soruları"))
    tbl = given + ([["Eksik (müşteriden istenecek)", "; ".join(missing)]] if missing else [])
    if tbl:
        doc.append(Table(["Konu", "Değer"], tbl, widths=[30, 70]))
    if questions:
        doc.append(Bullets(questions))
    doc.append(Heading(1, "Teklif öncesi netleşmesi gerekenler"))
    asked = {q.lower() for q in questions}
    # Analizden gelen açık konular / kontrol edilemeyenler son bölümde ('Teyit edilecek noktalar'); burada sadece genel liste
    items = [x for x in generic_open_items(an) if x.lower() not in asked]
    if len(items) > FULL_LIST_MAX + 5:
        items = items[:FULL_LIST_MAX + 5] + [_more(len(items) - FULL_LIST_MAX - 5, "Acik_Konular_Kaynak", "madde")]
    doc.append(Bullets(items))


def _source_files(src) -> tuple[list, int]:
    """`an.sources` (SourceInventory / liste / SourceContainer listesi; başka ajan ekler) -> (SourceFile'lar, container sayısı)."""
    items = src if isinstance(src, (list, tuple)) else [src]
    files, n_cont = [], 0
    for it in items:
        conts = getattr(it, "containers", None)
        if conts is None:
            conts = [it] if hasattr(it, "sources") else []
        for c in conts:
            n_cont += 1
            files += list(getattr(c, "sources", None) or [])
    return files, n_cont


def source_cmt_lines(an: Analysis) -> list[str]:
    """Source-code availability + CMT / Control Modules satırları (PROMPT_V2 31 / 34; HTML / MD full). Veri alanları yoksa
    (`an.sources` / `an.chart_store`) 'incelenmedi (okuyucu yok)'; var ama boşsa 'tespit edilmedi'. Block ↔ source / CM eşlemesi
    backup'tan okunmaz, bu açıkça yazılır."""
    out = []
    src = getattr(an, "sources", None)
    if src is None:
        out.append("**Source-code availability:** incelenmedi (okuyucu yok); block ↔ source eşlemesi okunamadı.")
    else:
        files, n_cont = _source_files(src)
        stl = sum(1 for f in files if getattr(f, "kind", "") == "STL")
        scl = sum(1 for f in files if getattr(f, "kind", "") == "SCL")
        if stl + scl:                         # SCL compile control (.INP) kaynak dosyası sayılmaz
            out.append(f"**Source-code availability:** Source dosyası: {stl + scl} (STL {stl}, SCL {scl}); "
                       "block ↔ source eşlemesi okunamadı.")
        else:
            seen = f"{n_cont} container okundu" if n_cont else "source container bulunamadı"
            out.append(f"**Source-code availability:** source dosyası tespit edilmedi ({seen}); "
                       "block ↔ source eşlemesi okunamadı.")
    exp = _cfc_export_text(an)
    store = getattr(an, "chart_store", None)
    recs = []
    for st in (store if isinstance(store, (list, tuple)) else [store] if store is not None else []):
        recs += list(getattr(st, "records", None) or [])
    if store is None:
        out.append("**CMT / Control Modules:** tespit edilmedi (okuyucu yok)." if exp is None
                   else f"**CMT / Control Modules:** chart deposu okunmadı; {exp}")
    elif recs:
        # 'Chart' satırıyla (analyze.chart_store_text) aynı ayrım: '@' sistem chart'ları kullanıcı CFC'ye katılmaz
        stores = store if isinstance(store, (list, tuple)) else [store]
        cnt = [st.counts() for st in stores if hasattr(st, "counts")]
        if cnt:
            cfc, sfc, sysc = (sum(c[k] for c in cnt) for k in ("cfc", "sfc", "system"))
        else:
            sysc = sum(1 for r in recs if str(getattr(r, "name", "")).startswith("@"))
            user = [r for r in recs if not str(getattr(r, "name", "")).startswith("@")]
            cfc = sum(1 for r in user if getattr(r, "kind", "") == "CFC")
            sfc = sum(1 for r in user if getattr(r, "kind", "") == "SFC")
        # sistem chart yoksa eski biçim ('N (CFC x, SFC y)'; N = CFC + SFC), varsa '179 CFC + 10 sistem chart, SFC 0'
        head = f"{cfc} CFC + {sysc} sistem chart, SFC {sfc}" if sysc else f"{cfc + sfc} (CFC {cfc}, SFC {sfc})"
        tail = ("control module tipi (CMT) ↔ block eşlemesi okunamadı." if exp is None else exp)
        out.append(f"**CMT / Control Modules:** chart kaydı: {head}; {tail}")
    elif exp is not None:
        out.append(f"**CMT / Control Modules:** chart kaydı tespit edilmedi; {exp}")
    else:
        out.append("**CMT / Control Modules:** chart kaydı tespit edilmedi; control module tipi (CMT) eşlemesi okunamadı.")
    return out


def cfc_export_summary(an) -> tuple[int, int, list[tuple[str, int]]] | None:
    """CFC export (PS / B CSV) varsa (chart, block, block type dağılımı [(tip, sayı)] azalan) yoksa None. Envanterin 'CFC export'
    sayfasıyla aynı kaynak (`an.cfc_exports`): chart = proje başına tekil (Hierarchy, Chart)."""
    exps = [e for e in (getattr(an, "cfc_exports", None) or []) if e.get("charts") or e.get("blocks")]
    if not exps:
        return None
    types: dict[str, int] = {}
    for e in exps:
        for t, n in (e.get("block_types") or {}).items():
            types[t] = types.get(t, 0) + n
    dist = sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))
    return sum(e["charts"] for e in exps), sum(e["blocks"] for e in exps), dist


def _cfc_export_text(an) -> str | None:
    """CMT satırının export cümlesi: 'CFC export: N chart, M block (block type: A×n, … ilk 5)'. CMT tanımı (control module tipi
    ↔ block) için Siemens kaynağı yok: eşleme iddiası kurulmaz, yalnız export'taki 'Block type' sütunu dağılımı yazılır."""
    s = cfc_export_summary(an)
    if s is None:
        return None
    charts, blocks, dist = s
    txt = f"CFC export: {charts} chart, {blocks} block"
    if dist:
        txt += " (block type: " + ", ".join(f"{k}×{n}" for k, n in dist[:5]) + (f" +{len(dist) - 5} tip" if len(dist) > 5 else "") + ")"
    return txt + "."


def _readiness_section(an: Analysis, doc: list) -> None:
    cov = coverage_rows(an)[0]
    gaps = [r for r in cov if r[1] != "Var" or str(r[3]).strip() not in ("", "-")]
    ok = [r[0] for r in cov if r not in gaps]
    doc.append(Heading(1, "Backup içeriği ve yeterlilik", fold=True))
    try:
        from .forensics import completeness_label
        doc.append(Para(completeness_label(an)))
    except Exception:  # noqa: BLE001 - tamlık satırı yoksa bölüm yine yazılır
        pass
    doc.append(Para("Alt sistem bazında backup kapsamı tablosu uyumluluk sonuçlarından önce (ÖZET) verilmiştir."))
    doc.append(Heading(2, "Analize etkisi (kontrol bazında)"))
    doc.append(Para(f"**Var ({len(ok)}/{len(cov)}):** {', '.join(ok) or '-'}. Eksik / kısmi olanlar ve analize etkisi "
                    "aşağıda; ayrıntılı liste Excel 'Backup_Yeterlilik'."))
    if gaps:
        doc.append(Table(["Kontrol", "Durum", "Kaynak", "Analize etkisi"], gaps, "Backup yeterliliği",
                         badge_cols=[1], widths=[24, 10, 30, 36]))
    doc.append(Heading(2, "Source ve control module"))
    doc.append(Bullets(source_cmt_lines(an)))
    doc.append(Heading(1, "Teklif için girdiler", fold=True))
    doc.append(Para("Sayılar backup'tan; süre / fiyat üretilmez. Backup'tan okunamayan satırlar müşteriden istenmeli."))
    doc.append(Table(["Girdi", "Değer", "Kaynak"], quote_rows(an)[0], widths=[28, 46, 26]))
    reqs, site = confirm.data_requests(an), confirm.site_checks(an)
    if reqs:
        doc.append(Heading(1, confirm.DATA_HEADING, fold=True))
        doc.append(Para("Backup'ta olmayan ya da okunamayan veri; her madde için nedeni ve nereden alınacağı yazılı."))
        # müşteri girdi matrisi: 6 sütun (backup sağlar mı + sağlanmazsa etkisi dahil); Excel 'Istenecek_Veri' ile aynı satırlar
        doc.append(Table(list(confirm.DATA_COLUMNS_FULL), [r.row_full() for r in reqs], widths=[19, 21, 16, 17, 10, 17]))
    if site:
        doc.append(Heading(1, confirm.SITE_HEADING, fold=True))
        doc.append(Para("Backup online durumu göstermez; aşağıdakiler sahada (ES, OS, AS) kontrol edilir."))
        shown = site[:SITE_COMPACT_MAX]
        doc.append(Table(list(confirm.SITE_COLUMNS), [r.row() for r in shown], widths=[32, 20, 38, 10]))
        if len(site) > len(shown):
            doc.append(Para(_more(len(site) - len(shown), confirm.SHEET_SITE, "madde")))


def _diag_section(an: Analysis, doc: list) -> None:
    dg = an.diag
    doc.append(Heading(1, "Diagnostics (server fail)", fold=True))
    files = ", ".join(f"{k}: {len(v)}" for k, v in dg.files.items() if v)
    sql = dg.sql
    doc.append(Bullets([f"Dosyalar: {files or '-'}",
                        f"SQL Server: {sql.get('version') or '-'}" + (f" ({sql['bits']}-bit)" if sql.get("bits") else ""),
                        "Startup parametreleri: " + (", ".join(sql.get("startup_params") or []) or "-"),
                        "Olay sayıları: " + (", ".join(f"{k} {n}" for k, n in dg.category_counts.most_common()) or "-")]))
    sure = [f for f in dg.findings if f.confidence == "KANIT"]
    if sure:
        doc.append(Table(["Bulgu", "Önem", "Detay", "Kaynak"],
                         [[f.title, f.severity, f.detail, f.source] for f in sure],
                         badge_cols=[1], widths=[20, 8, 52, 20]))
    key = [e for e in dg.events if e.category in ("sql_error", "sql_memory", "redundancy", "eventlog")]
    if key:
        doc.append(Heading(2, f"Zaman çizelgesi (önemli olaylar, ilk {min(len(key), 20)} / {len(key)})"))
        doc.append(Table(["Zaman", "Kategori", "Olay", "Dosya"],
                         _cap_rows([[e.ts or "-", e.category, e.text, e.source] for e in key], "Diagnostics", 20),
                         widths=[16, 10, 54, 20]))
    doc.append(Note(".evtx okunmaz; Event Viewer'dan CSV export alınmalı."))


INPUT_KIND_LABELS = {"multiproject": "multiproject", "project": "STEP 7 projesi", "library": "library projesi (.s7l)",
                     "os_only": "yalnız OS (WinCC) projesi", "export_only": "yalnız export / liste dosyaları",
                     "diagnostics": "diagnostics dosyaları"}


_DRV_SRC = "Basis Library Readme V10.0 SP2, 6.2.3"


def driver_compile_lines(an: Analysis) -> list[str]:
    """Ek A (yalnız full rapor): AS başına 'Driver generator / complete compile etkisi'. Girdiler: download etkisi sınıfı
    (`roadmap.download_impact`), Basis Library driver instance sayısı (`fb_library` + `fb_instances`), IM_DRV bulgusu (Finding ID).
    Kural kaynağı: Basis Library Readme 6.2.3 ('generate module drivers' ile complete compile); sınıf kaynağı download tablosunda.
    Block klasörü okunmayan / boş AS satır üretmez; driver / IM_DRV yoksa 'gerekmez' yazılır."""
    from .roadmap import download_impact
    try:
        dl = download_impact(an)
    except Exception:  # noqa: BLE001 - eksik alanlı Analysis: satır yazılmaz
        return []
    out = []
    for r in dl:
        b = next((x for x in an.as_folders if x.as_label == r.as_label), None)
        if b is None:
            continue
        fl = getattr(b, "fb_library", {}) or {}
        inst = getattr(b, "fb_instances", {}) or {}
        drivers = {nr: v for nr, v in fl.items() if v[1] == "Basis Library"}
        n_drv = sum(inst.get(nr, 0) for nr in drivers)
        im = [f for f in an.findings if f.check_id == "IM_DRV" and f.verified and f.scope == r.as_label]
        parts = []
        if drivers:
            parts.append(f"Basis Library driver: {len(drivers)} FB tipi"
                         + (f", {n_drv} instance" if getattr(b, "memo_available", False) else ", instance sayısı okunamadı (SUBBLK.DBT yok)"))
            parts.append("Basis V10.x ara adımlarında 'generate module drivers' ile complete compile gerekir "
                         f"[{_DRV_SRC}]")
        else:
            parts.append("Basis Library driver block'u yok: 'generate module drivers' adımı bu AS için gerekmez")
        if im:
            fids = ", ".join(f.fid for f in im if f.fid)
            parts.append("IM_DRV block'u kullanılıyor: update öncesi system chart'tan taşınmalı, taşındıktan sonra AS programı generate "
                         "edilmemeli [1] Software update V10.0 SP2, 6.1" + (f" ({fids})" if fids else ""))
        parts.append(f"download sınıfı: {r.cls}")
        out.append(f"**{r.as_label}:** " + "; ".join(parts) + ".")
    return out


def es_last_download_line(an: Analysis) -> str:
    """Ek A 'ES son yükleme (log)': AS başına ES'te son yükleme tarihi (LOADPROT.LOG, `an.loadprot`); yalnız okunduysa.
    Bilgi satırıdır: online AS ile karşılaştırma yapılmadı, yargı yok."""
    rows = getattr(an, "loadprot", None) or {}
    if not rows:
        return ""
    from .analyze import loadprot_text
    txt = loadprot_text(rows)
    if not txt:
        return ""
    src = sorted({v["source"] for v in rows.values() if v.get("source")})
    return f"{txt}" + (f" — kaynak: {_fmt_list(src, 3)}" if src else "")


def _appendix(an: Analysis, doc: list) -> None:
    """Çalışma raporu ekleri: özet + ilk FULL_LIST_MAX satır; tam listeler Excel'de (HTML'de kapalı bölümler)."""
    d = an.discovery
    doc.append(Heading(1, "Ek A: Detaylar", fold=True))
    doc.append(Heading(2, "Versiyon kaynakları"))
    doc.append(Bullets([f"{v.item}: {v.value} — kaynak: {v.source}"
                        for v in an.versions if v.confidence != Confidence.LOW.value] or ["-"]))
    if an.stations:
        doc.append(Heading(2, "HW Config detayı"))
        rows = []
        for s in sorted(unique_stations(an), key=lambda s: _natkey(s.name)):
            rows.append([s.name, "; ".join(cpu_label(s.cpus)) or "-",
                         "; ".join(_mlfb_text(o, fw, n) for o, fw, n in s.cps) or "-",
                         str(s.h_sync or "-"), "-" if s.f_capable is None else ("Evet" if s.f_capable else "Hayır"),
                         "-" if s.pdm_used is None else ("Evet" if s.pdm_used else "Hayır"), (f"s7h: {len(s.source.split(', '))} dosya ({s.source.split(', ')[0].rsplit('/', 1)[0]})" if s.kind == "s7h"
                          else f"hOmSave7: {s.source}" if s.kind == "hwtree" else f"{s.kind}: {s.source}")])
        doc.append(Table(["AS", "CPU", "CP", "H-Sync", "F-capable", "PDM", "Kaynak"], rows))
        doc.append(Note("Slave / GSD cihazları: Tablo 2; MLFB bazında tam liste: Excel 'HW_Moduller'."))
    doc.append(Heading(2, "Hardware uyumluluk"))
    if not an.released_list:
        doc.append(Para("Released Modules listesi (data/released_modules_<versiyon>.csv) yok: eşleştirme yapılmadı."))
    elif an.hw_matches:
        ok = [m for m in an.hw_matches if m.status == "listede"]
        fwu = [m for m in an.hw_matches if m.kind == "modül" and "FW okunamadı" in (m.status or "")]
        bad = sorted((m for m in an.hw_matches if m.status != "listede"),
                     key=lambda m: (is_accessory(m), m.kind != "modül", "bulunamadı" not in m.status, m.order))
        acc = [m for m in bad if is_accessory(m)]
        ext = [m for m in bad if not is_accessory(m) and m.kind != "modül"]
        miss = len(bad) - len(acc) - len(ext) - len(fwu)
        extra = ", ".join(x for x in (f"{len(fwu)} MLFB'de FW okunamadı" if fwu else "",
                                      f"{len(acc)} aksesuar (listede yer almaz)" if acc else "",
                                      f"{len(ext)} GSD / 3rd party (liste kapsamı dışı)" if ext else "") if x)
        doc.append(Para(f"{Path(an.released_list).name}: {len(an.hw_matches)} MLFB / GSD, **{len(ok)} listede**, "
                        f"{miss} listede değil" + (f", {extra}" if extra else "") + ". Tam liste: Excel 'HW_Moduller'."))
        if bad:
            doc.append(Table(["MLFB", "Model", "FW", "Adet", "AS", "Durum"],
                             _cap_rows([[m.order, module_model(an, m.order) or _kind_label(m.order, m.kind), m.fw or "-", str(m.count), _fmt_list(m.stations, 4),
                                         hw_status(m)] for m in bad], "HW_Moduller", 15), badge_cols=[5]))
    else:
        doc.append(Para(f"Released Modules listesi: {Path(an.released_list).name}; eşleştirilecek modül yok."))
    fc_rows = []
    for b in an.as_folders:
        fcs = sorted(((k, v) for k, v in b.code_len.items() if k.startswith("FC")), key=lambda x: -x[1])[:5]
        if fcs:
            fc_rows.append([b.as_label, ", ".join(f"{k} {v / 1024:.1f} KB" for k, v in fcs)])
    if fc_rows:
        doc.append(Heading(2, "En büyük FC'ler (MC5LEN, 64 KB sınırı)"))
        doc.append(Table(["AS", "FC (kod boyutu, ilk 5)"], fc_rows, widths=[20, 80]))
    ld_rows = []
    for b in an.as_folders:
        obs = {k: v for k, v in b.local_data.items() if k.startswith("OB")}
        if obs:
            top = sorted(obs.items(), key=lambda x: -x[1])[:3]
            ld_rows.append([b.as_label, ", ".join(f"{k} {v} B" for k, v in top), str(max(b.local_data.values()))])
    if ld_rows:
        doc.append(Heading(2, "Local data (block'ların kendi değeri)"))
        doc.append(Table(["AS", "OB local data (en büyük 3)", "En büyük block local data (byte)"], ld_rows))
        doc.append(Note("SUBBLK LOCDATALEN: block'un kendi local data'sı; iç içe çağrılarla priority class toplamı ve CPU "
                        "ayarı backup'tan hesaplanmadı. V10'da güncellenen block'lar daha fazla local data "
                        "isteyebilir -> download öncesi CPU local data ayarı kontrol edilmeli."))
    from .roadmap import DOWNLOAD_CLASSES, DOWNLOAD_COLUMNS, download_impact, download_impact_rows
    dl = download_impact(an)
    if dl:
        doc.append(Heading(2, "Download etkisi (AS bazında)"))
        doc.append(Table(DOWNLOAD_COLUMNS, download_impact_rows(an, dl), widths=[8, 18, 12, 34, 14, 14],
                         badge_cols=[2], row_ids=[r.why for r in dl]))
        doc.append(Note("Sınıflar: " + "; ".join(f"{c} = {DOWNLOAD_CLASSES[c]}" for c in dict.fromkeys(r.cls for r in dl))
                        + ". Sınıf yalnız manual / readme kuralından atanır; MANUAL satırlarda kural yoktur, ekip belirler."))
    drv = driver_compile_lines(an)
    if drv:
        doc.append(Heading(2, "Driver generator / complete compile etkisi"))
        doc.append(Bullets(drv))
    lp = es_last_download_line(an)
    if lp:
        doc.append(Heading(2, "ES son yükleme (log)"))
        doc.append(Bullets([lp]))
    sure_links = [lk for lk in (an.blockmap.links if an.blockmap is not None else []) if lk.confidence == "KANIT"]
    if sure_links:
        doc.append(Heading(2, "S7 program ↔ CPU ↔ station"))
        doc.append(Table(["S7 program", "Block klasörü", "CPU", "Station", "Symbol table"], _link_rows(sure_links, an)))
    doc.append(Heading(2, "Block klasörleri"))
    rows, empty = [], []
    lib_projects = [b for b in an.block_folders if b.info.is_library and b.counts]
    for b in an.as_folders:
        if b.info.is_empty and not b.error:
            empty.append(b.info.path)
            continue
        if as_kind(b) == "boş":
            continue
        c = b.counts
        cnt = f"{c.get('FB', 0)}/{c.get('FC', 0)}/{c.get('DB', 0)}/{c.get('OB', 0)}" if c else "-"
        sure = b.mapping_confidence == Confidence.HIGH.value
        rows.append([b.as_label, cnt, _fmt_list(b.features), b.info.path + (f" — {b.mapping}" if sure and b.mapping != "-" else "")
                     + (f" — HATA: {b.error}" if b.error else "")])
    if rows:
        doc.append(Table(["AS", "FB/FC/DB/OB", "İçerik", "Klasör"], rows))
    if empty:
        doc.append(Para(f"Boş block klasörü (kullanılmayan program, normal): {len(empty)} — {_fmt_list(empty, 4)}"))
    if lib_projects:
        doc.append(Note("Library projesi (AS değil; custom / instance toplamlarına girmez): "
                        + _fmt_list([b.info.path for b in lib_projects], 4) + "."))
    from .parsers.subblk import CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS
    lib_rows, cust_rows, n_cust, n_cust_fb, extra = [], [], 0, 0, []
    for b in an.as_folders:            # library projesi (.s7l) custom toplamlarına / AS tablolarına girmez (tek tanım)
        if not b.counts:
            continue
        for lib, c in b.libraries.items():
            lib_rows.append([b.as_label, display_lib(lib), ", ".join(f"{display_author(a)} ({n})" for a, n in sorted(c.items()))])
        n_cust += len(b.custom_blocks)
        from .parsers.xutils import callers_text
        cust_rows += [[b.as_label, f"{x.kind}{x.number}", x.name or "(header yok)", x.family or "-", x.author or "-",
                       lang_name(x.lang), x.version,
                       (str(x.instances) + (" (multi-instance)" if b.multi_instances.get(f"{x.kind}{x.number}") else ""))
                       if b.memo_available else "-"]
                      for x in b.custom_blocks]
        inst = ", ".join(f"{k} {n}" for k, n in b.top_instances[:5])
        notes = ([f"en çok instance: {inst}"] if inst else []) \
            + ([f"symbol table: {b.symbol_source}"] if b.symbol_source else []) \
            + ([f"block'ta olup symbol'de olmayan FB: {_fmt_list(b.block_only, 6)}"] if b.block_only else []) \
            + (["SUBBLK.DBT yok: instance sayıları hesaplanamadı"] if not b.memo_available else []) \
            + ([f"çözülemeyen instance referansı: {b.unresolved_instances}"] if b.unresolved_instances else [])
        if notes:
            extra.append(f"**{b.as_label}:** " + "; ".join(notes))
    if lib_rows:
        doc.append(Heading(2, "Library dağılımı (author: FB/FC sayısı)"))
        doc.append(Table(["AS", "Library", "Author (FB/FC sayısı)"], lib_rows, widths=[14, 30, 56]))
    if cust_rows:
        from .analyze import custom_fb_count
        n_cust_fb = custom_fb_count(an)           # tek tanım (pricing.fb_sets), AS'ler arası tekil
        rest = sum(1 for b in an.as_folders if b.counts for x in b.custom_blocks
                   if x.category not in (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS))
        doc.append(Heading(2, f"Custom block'lar ({n_cust_fb} custom FB"
                              + (f" + {rest} header'sız / tanınmayan author'lu block" if rest else "") + ")"))
        doc.append(Table(["AS", "Block", "İsim", "Family", "Author", "Dil", "Versiyon", "Instance"],
                         _cap_rows(cust_rows, "Custom_Blocklar")))
    if extra:
        doc.append(Bullets(extra + ["Tüm FB instance sayıları: Excel 'Instance_Sayilari'."]))
    if an.os_projects:
        from .licenses import role_label
        doc.append(Heading(2, "OS projeleri"))
        doc.append(Table(["OS projesi", "Rol", "Yer", "WinCC", "Custom picture", "Faceplate", "Script (dosya; PDL içi action)", "OPC", "Klasör"],
                         [[o.info.name, role_label(o), "ES" if o.in_es else "OS PC kopyası",
                           "" if not o.info.wincc_build or o.info.wincc_build.endswith(".00.00") else o.info.wincc_build,
                           str(o.pictures.get("custom", 0)), str(o.pictures.get("faceplate", 0) + o.pictures.get("f_faceplate", 0)),
                           os_script_summary(an, o), _fmt_list(o.opc, 3), o.info.path]
                          for o in an.os_projects]))
    comp = compile_option_rows(an)
    if comp:
        doc.append(Heading(2, "OS compile seçenekleri (TRANSFER.LOG)"))
        doc.append(Table(["OS projesi", "Compilation mode", "Scope", "SFC Visualization", "Archive tags", "Area ataması"], comp,
                         widths=[12, 16, 10, 14, 22, 26]))
    for df in an.os_diffs:
        name = df.a.rsplit("/", 1)[-1]
        doc.append(Heading(2, f"{name}: ES ↔ {df.b_label}"))
        doc.append(Table(["Durum", "Adet", "Picture / script"], [
            [f"{df.b_label}'de daha yeni", str(len(df.relevant(df.newer_b))), _fmt_list(_b(df.relevant(df.newer_b)), FULL_LIST_MAX)],
            [f"Sadece {df.b_label}'de", str(len(df.relevant(df.only_b))), _fmt_list(_b(df.relevant(df.only_b)), FULL_LIST_MAX)],
            ["ES'te daha yeni", str(len(df.relevant(df.newer_a))), _fmt_list(_b(df.relevant(df.newer_a)), FULL_LIST_MAX)],
            ["Sadece ES'te", str(len(df.relevant(df.only_a))), _fmt_list(_b(df.relevant(df.only_a)), FULL_LIST_MAX)],
        ]))
    if an.os_diffs:
        doc.append(Note("Dosya bazında tam liste: Excel 'ENG_SRV1_Farklar'."))
    if an.client_groups:
        doc.append(Heading(2, "Client grupları"))
        doc.append(Table(["Client'lar", "Dosya", "Referansa göre", "Fazla dosyalar"],
                         [[_fmt_list(_b(g.members), 10), str(g.n_files), "referans" if g.is_reference else
                           f"+{len(g.only_in_group)} / -{len(g.missing_in_group)}", _fmt_list(_b(g.only_in_group), 6)]
                          for g in an.client_groups]))

    doc.append(Heading(1, "Ek B: Keşif ve uyarılar", fold=True))
    warns = visible_warnings(an)
    items = [f"Kaynak: {an.source} — {d.n_files} dosya, {d.total_bytes / 1e9:.2f} GB",
             f"Block klasörü: {len(d.block_folders)} ({sum(1 for b in d.block_folders if b.is_empty)} boş); "
             f".cfg: {len(d.cfg_exports)}, .s7h: {len(d.s7h_files)}, symbol table: {len(d.symbol_tables)}, "
             f"symbol export: {len(d.symbol_exports)}, OS projesi: {len(d.os_projects)}"]
    kinds = [INPUT_KIND_LABELS.get(k, k) for k in (d.input_kinds() if hasattr(d, "input_kinds") else [])]
    if kinds:                    # 0AS: backup türleri karıştırılmaz (proje / OS-only / library / export / diagnostics)
        items.insert(1, "Girdi türü: " + ", ".join(kinds))
    if an.stale_dirs:
        items.append(f"Analiz dışı bırakılan eski kopyalar: {_fmt_list(an.stale_dirs, 4)}")
    items += [f"Uyarı: {_first_sentence(w, 40)}" for w in warns[:FULL_LIST_MAX]]
    if len(warns) > FULL_LIST_MAX:
        items.append(_more(len(warns) - FULL_LIST_MAX, "Acik_Konular_Kaynak", "uyarı") + " (log.txt)")
    doc.append(Bullets(items))                  # unknown.log'daki okuma uyarıları sayaç olarak yazılmaz (Ek D / Excel 'Analiz_Edilemeyenler')

    from .readiness import findings_rows
    doc.append(Heading(1, "Ek C: Bulgular (kaynak)", fold=True))
    from .readiness import FINDINGS_COLUMNS
    keep = [i for i, c in enumerate(FINDINGS_COLUMNS) if c != "Güven"]     # güven etiketi kullanıcı çıktısında yok
    doc.append(Table([FINDINGS_COLUMNS[i] for i in keep], [[r[i] for i in keep] for r in findings_rows(an)],
                     badge_cols=[2, 3], widths=[5, 12, 8, 7, 38, 16, 14]))


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------

def _md_cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", "<br>")


def render_markdown(an: Analysis, doc: list | None = None, meta: ReportMeta | None = None) -> str:
    doc = doc if doc is not None else build_document(an)
    meta = meta or ReportMeta()
    fam = an.pcs7_family or "-"
    out = [f"# {meta.customer or title_name(an.project_name)} | SIMATIC PCS 7 — Upgrade Ön Değerlendirmesi "
           f"{fam} → {an.target.replace('SP', ' SP')}", "",
           " | ".join(x for x in (meta.author, meta.department, fmt_date(meta.date)) if x), ""]
    for b in doc:
        if isinstance(b, Topline):
            out += [f"**{b.text}**", ""]
        elif isinstance(b, Heading):
            out += [("## " if b.level == 1 else "### ") + b.text, ""]
        elif isinstance(b, Para):
            out += [b.text, ""]
        elif isinstance(b, Note):
            out += [f"> **Not:** {b.text}", ""]
        elif isinstance(b, Bullets):
            out += [f"- {i}" for i in b.items] + [""]
        elif isinstance(b, Table):
            out.append("| " + " | ".join(b.headers) + " |")
            out.append("|" + "---|" * len(b.headers))
            out += ["| " + " | ".join(_md_cell(c) for c in r) + " |" for r in b.rows]
            out.append("")
            if b.caption:
                out += [f"*{b.caption}*", ""]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# HTML (Siemens renk skalası)
# ---------------------------------------------------------------------------

# Renk token'ları TEK yerde. Kaynak: Siemens Brand / Element renk paleti (deep-blue skalası, petrol,
# bold green). Kurum içi brand portal ile farklıysa sadece burayı güncelleyin.
SIEMENS_TOKENS = {
    "deep-blue": "#000028",
    "deep-blue-800": "#23233C",
    "deep-blue-700": "#37374D",
    "deep-blue-500": "#66667E",
    "deep-blue-300": "#9999A9",
    "deep-blue-100": "#CCCCD4",
    "deep-blue-50": "#EBEBEE",
    "petrol": "#009999",
    "bold-green": "#00FFB9",
    "light-sand": "#F3F3F0",
    "white": "#FFFFFF",
    # Durum renkleri
    "status-high": "#D72339",
    "status-medium": "#E9A000",
    "status-low": "#009999",
    "status-ok": "#00A36E",
    "status-neutral": "#66667E",
}


def _tr_title(text: str) -> str:
    """Türkçe-güvenli başlık yazımı: her kelimenin ilk harfi büyük, kalanı küçük (``str.title`` 'İ' için birleşik nokta üretir)."""
    def fix(w: str) -> str:
        if not w:
            return w
        return w[0].replace("i", "İ").replace("ı", "I").upper() + w[1:].replace("İ", "i").replace("I", "ı").lower()
    return " ".join(fix(w) for w in text.split(" "))


def badge_class(v: str) -> str | None:
    v = str(v)
    if v in ("Var", "KANIT"):
        return "ok"
    if v in ("Kısmen", "Yok", "ÇIKARIM", "VARSAYIM"):
        return "medium"
    if v == "VERİ YOK":
        return "neutral"
    if v == "BLOCKER":
        return "high"
    if v == "RİSK":
        return "medium"
    if v == "BİLGİ":
        return "low"
    if v in (STATUS_OK, "listede"):
        return "ok"
    if v in (STATUS_NOT_CHECKED,):
        return "neutral"
    if v in (STATUS_CHANGE, "bulunamadı") or v.endswith(Severity.HIGH.value):
        return "high"
    if v in (STATUS_ATTN, "listede, FW listede yok") or v.endswith(Severity.MEDIUM.value):
        return "medium"
    if v.endswith(Severity.LOW.value):
        return "low"
    return None


def _css() -> str:
    t = SIEMENS_TOKENS
    root = "\n".join(f"  --{k}: {v};" for k, v in t.items())
    return f""":root {{
{root}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--light-sand); color: var(--deep-blue);
  font-family: "Siemens Sans", "Segoe UI", Arial, sans-serif; font-size: 14px; line-height: 1.5; }}
header {{ background: var(--deep-blue); color: var(--white); padding: 28px 40px 22px; border-bottom: 4px solid var(--petrol); }}
header .topline {{ color: var(--bold-green); font-size: 12px; letter-spacing: .08em; text-transform: uppercase; font-weight: 700; }}
header h1 {{ margin: 6px 0 4px; font-size: 30px; font-weight: 400; }}
header h1 b {{ font-weight: 800; }}
header .sub {{ color: var(--deep-blue-100); font-size: 13px; }}
nav {{ background: var(--deep-blue-800); padding: 8px 40px; position: sticky; top: 0; z-index: 2; }}
nav a {{ color: var(--deep-blue-100); text-decoration: none; margin-right: 18px; font-size: 13px; }}
nav a:hover {{ color: var(--bold-green); }}
main {{ max-width: 1200px; margin: 0 auto; padding: 24px 40px 60px; }}
section {{ background: var(--white); border-radius: 4px; padding: 20px 28px; margin: 0 0 20px; box-shadow: 0 1px 2px rgba(0,0,40,.08); }}
.topline {{ font-size: 12px; font-weight: 700; letter-spacing: .06em; color: var(--deep-blue); margin: 4px 0 0; }}
h2 {{ color: var(--deep-blue); font-size: 26px; font-weight: 800; margin: 4px 0 12px; }}
h3 {{ color: var(--petrol); font-size: 16px; margin: 20px 0 8px; }}
p {{ margin: 8px 0; }}
.note {{ background: var(--deep-blue-50); border-left: 4px solid var(--petrol); padding: 8px 12px; margin: 10px 0; font-size: 13px; }}
ul {{ margin: 6px 0 6px 20px; padding: 0; }}
li {{ margin: 3px 0; }}
.tw {{ overflow-x: auto; margin: 10px 0 4px; }}
table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
.caption {{ text-align: center; font-size: 12px; color: var(--deep-blue-700); margin: 4px 0 16px; }}
th {{ text-align: left; font-weight: 700; padding: 7px 10px; border-bottom: 2px solid var(--deep-blue); }}
td {{ padding: 6px 10px; border-bottom: 1px solid var(--deep-blue-300); vertical-align: top; }}
td p {{ margin: 0 0 4px; }}
tr:hover td {{ background: var(--light-sand); }}
.badge {{ display: inline-block; padding: 1px 9px; border-radius: 10px; font-size: 12px; font-weight: 700; color: var(--white); white-space: nowrap; }}
.badge.high {{ background: var(--status-high); }}
.badge.medium {{ background: var(--status-medium); color: var(--deep-blue); }}
.badge.low {{ background: var(--status-low); }}
.badge.ok {{ background: var(--status-ok); }}
.badge.neutral {{ background: var(--status-neutral); }}
.kpis {{ display: flex; gap: 12px; flex-wrap: wrap; margin: 12px 0 16px; }}
.kpi {{ flex: 1 1 140px; background: var(--deep-blue); color: var(--white); border-radius: 4px; padding: 10px 14px; }}
.kpi b {{ display: block; font-size: 24px; color: var(--bold-green); }}
.kpi span {{ font-size: 12px; color: var(--deep-blue-100); }}
section.fold {{ padding: 12px 28px; }}
section.fold summary {{ cursor: pointer; list-style: none; }}
section.fold summary::-webkit-details-marker {{ display: none; }}
section.fold summary h2 {{ display: inline; font-size: 18px; }}
section.fold summary::before {{ content: "▸ "; color: var(--petrol); }}
section.fold details[open] summary::before {{ content: "▾ "; }}
nav a.fold {{ opacity: .75; }}
footer {{ text-align: center; font-size: 12px; color: var(--deep-blue-500); padding: 20px; }}
@media print {{
  body {{ background: var(--white); }} nav {{ display: none; }}
  section {{ box-shadow: none; padding: 0; }}
  header, .badge, .kpi {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
}}
@media (max-width: 700px) {{ header, nav, main {{ padding-left: 16px; padding-right: 16px; }} }}
"""


def _inline(s: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(str(s)))


def _cell(v: str, badge: bool) -> str:
    if badge:
        cls = badge_class(v)
        if cls:
            return f'<span class="badge {cls}">{html.escape(str(v))}</span>'
    parts = str(v).split("\n")
    return parts[0] and _inline(parts[0]) if len(parts) == 1 else "".join(f"<p>{_inline(p)}</p>" for p in parts)


def render_html(an: Analysis, doc: list | None = None, meta: ReportMeta | None = None) -> str:
    doc = doc if doc is not None else build_document(an)
    meta = meta or ReportMeta()
    e = html.escape
    n_high = sum(1 for f in an.findings if f.verified and f.severity is Severity.HIGH)
    n_med = sum(1 for f in an.findings if f.verified and f.severity is Severity.MEDIUM)
    d = an.discovery
    kpis = [(an.pcs7_family or "-", "PCS 7"), (str(len(an.stations)), "AS (HW Config)"),
            (str(sum(1 for b in an.block_folders if b.counts)), "Dolu block klasörü"),
            (str(len(d.os_projects)), "OS projesi"), (str(n_high), "Yüksek etki"), (str(n_med), "Orta etki")]
    body, toc, open_, n, pending_topline = [], [], "", 0, ""
    for b in doc:
        if isinstance(b, Topline):
            pending_topline = b.text
            continue
        if isinstance(b, Heading) and b.level == 1:
            if open_:
                body.append(open_)
            n += 1
            fold = getattr(b, "fold", False)
            label = _tr_title(pending_topline) if pending_topline else b.text
            toc.append(f'<a href="#s{n}"' + (' class="fold"' if fold else "") + f">{e(label)}</a>")
            top = f'<div class="topline">{e(pending_topline)}</div>' if pending_topline else ""
            if fold:   # ekler: kapalı; ilk ekran Sonuç / envanter / riskler
                body.append(f'<section id="s{n}" class="fold">{top}<details><summary><h2>{e(b.text)}</h2></summary>')
                open_ = "</details></section>"
            else:
                body.append(f'<section id="s{n}">{top}<h2>{e(b.text)}</h2>')
                open_ = "</section>"
            if n == 1:
                body.append('<div class="kpis">' + "".join(f"<div class='kpi'><b>{e(v)}</b><span>{e(k)}</span></div>"
                                                           for v, k in kpis) + "</div>")
            pending_topline = ""
        elif isinstance(b, Heading):
            body.append(f"<h3>{e(b.text)}</h3>")
        elif isinstance(b, Para):
            body.append(f"<p>{_inline(b.text)}</p>")
        elif isinstance(b, Note):
            body.append(f'<div class="note"><b>Not:</b> {_inline(b.text)}</div>')
        elif isinstance(b, Bullets):
            body.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in b.items) + "</ul>")
        elif isinstance(b, Table):
            cols = "".join(f'<col style="width:{w}%">' for w in b.widths)
            head = "".join(f"<th>{e(h)}</th>" for h in b.headers)
            rows = "".join("<tr>" + "".join(f"<td>{_cell(c, i in b.badge_cols)}</td>" for i, c in enumerate(r)) + "</tr>"
                           for r in b.rows)
            body.append(f'<div class="tw"><table><colgroup>{cols}</colgroup><thead><tr>{head}</tr></thead>'
                        f"<tbody>{rows}</tbody></table></div>" + (f'<div class="caption">{e(b.caption)}</div>' if b.caption else ""))
    if open_:
        body.append(open_)
    fam = an.pcs7_family or "-"
    who = " | ".join(x for x in (meta.author, meta.department, fmt_date(meta.date)) if x)
    customer = meta.customer or title_name(an.project_name)
    return f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PCS 7 Upgrade – {e(customer)}</title>
<style>{_css()}</style></head>
<body>
<header><div class="topline">{e(customer)} &nbsp;|&nbsp; SIMATIC PCS 7</div>
<h1>Upgrade Ön Değerlendirmesi {e(fam)} → <b>{e(an.target.replace('SP', ' SP'))}</b></h1>
<div class="sub">Proje backup'ı üzerinden yapılan upgrade edilebilirlik analizi{' · ' + e(who) if who else ''} · Kaynak: {e(an.source)}</div></header>
<nav>{''.join(toc)}</nav>
<main>{''.join(body)}</main>
<script>/* nav'dan kapalı eke gidince aç */
function _o(){{var s=location.hash&&document.querySelector(location.hash+' details');if(s)s.open=true;}}
addEventListener('hashchange',_o);_o();
addEventListener('beforeprint',function(){{document.querySelectorAll('details').forEach(function(d){{d.open=true;}});}});</script>
<footer>{e(meta.classification)} · pcs7_analyzer {e(an.tool_version)} · Otomatik üretilmiştir.</footer>
</body></html>
"""


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------

def _jsonable(o):
    if is_dataclass(o):
        return {k: _jsonable(v) for k, v in asdict(o).items()}
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, dict):
        return {(k if isinstance(k, str) else "|".join(map(str, k)) if isinstance(k, tuple) else str(k)): _jsonable(v)
                for k, v in o.items()}
    if isinstance(o, (list, tuple, set, frozenset)):
        return [_jsonable(v) for v in o]
    return o


def _clean_json(o):
    """Kullanıcıya görünen JSON: HW eşleşme durumundaki 'teyit edilmeli' eki atılır (dahili model değişmez)."""
    if isinstance(o, dict):
        return {k: (_clean_status(v) if k == "status" and isinstance(v, str) and "teyit" in v else _clean_json(v))
                for k, v in o.items()}
    if isinstance(o, list):
        return [_clean_json(v) for v in o]
    return o


_TREE_JSON_DROP = {"confirm", "confidence", "mlfb_src", "fw_src", "ct", "obj_id", "objtyp"}


def render_json(an: Analysis) -> str:
    d = _jsonable(an)
    if isinstance(d, dict) and isinstance(d.get("netpro"), dict):   # ART / TYPE kodlarının anlamı belgelenmemiş: kullanıcı JSON'unda yok
        np_ = d["netpro"]
        for k in ("art_dist", "type_dist"):
            np_.pop(k, None)
        for c in np_.get("connections", []):
            for k in ("art_code", "type_code", "station_type_code"):
                c.pop(k, None)
    if isinstance(d, dict):                           # genel hüküm + 6 boyut (decision ile aynı kaynak)
        st, dims = verdict_state(verified_view(an))
        if dims:
            d["readiness"] = {"state": st, "dimensions": [{"dimension": lab, "state": s, "note": n} for lab, s, n in dims]}
    if isinstance(d, dict) and d.get("hw_tree"):      # dahili güven / katalog alanları kullanıcı JSON'unda yok
        d["hw_tree"] = [{k: v for k, v in n.items() if k not in _TREE_JSON_DROP} for n in d["hw_tree"]]
    return json.dumps(_clean_json(d), ensure_ascii=False, indent=2, default=str)
