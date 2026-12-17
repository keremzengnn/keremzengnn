"""Fiyatlama taslağı: analizden teklif girdileri (MLFB / adet / açıklama, mühendislik aktiviteleri, teknik açıklamalar).

FİYAT YOK: fiyat, maliyet, kur, marj okunmaz, yazılmaz, hesaplanmaz. Fiyat / saat ücreti sütunları ve gizli sayfalar
(Fiyatlar, Configurator_EM, Data, PMD Profili ...) şablonda olduğu gibi kalır. Halef tahmini yok: Released listesinde olmayan
donanım için halef YALNIZ kaynaklı bilgiyle yazılır (`mlfb_info.successors`: Released'ta aynı ürünün başka MLFB'si veya
data/hw_successors.csv); yoksa "halef belirlenemedi". MLFB yalnız repodaki veriden (licenses / data/license_upgrades_V10.0.csv).

- `build_draft(an, settings, customer)` -> `PricingDraft`
- `write_draft(draft, out)`  : şablonsuz taslak (Proje, Mühendislik, Teknik Açıklamalar, Proje Teknik Çalışma, Dayanak, Teyit)
- `write_basis(draft, out, extra)` : yalnız Dayanak + Teyit (şablon doldurulurken ayrı dosya)
- `fill_template(draft, template, out)` : kullanıcının kendi boş şablonunu doldurur (yalnız hedef hücreler; diğer zip girdileri
  byte-byte aynı; mevcut formül asla ezilmez)
"""
from __future__ import annotations

import copy
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from html import unescape
from pathlib import Path
from xml.sax.saxutils import escape

from . import licenses

TEXTS = Path(__file__).parent / "data" / "pricing_texts.json"
UNIT = "Piece(s)"
FORBIDDEN_SHEETS = {"fiyatlar", "configurator_em", "data", "pmd profili",
                    "teklif", "sipariş", "siparis"}   # asla okunmaz / yazılmaz (find / named bulmaz; yalnız check_ref_errors #REF için ham XML tarar)
DRAFT_NOTE = "TASLAK – araç tarafından doldurulmuştur, kontrol ediniz"
GROUP_SW = "Yazılım"
GROUP_HW = "Donanım (halef belirlenemedi)"
GROUP_HW_SUCC = "Donanım (halef)"          # halef MLFB'si kaynaklı biliniyor (mlfb_info.successors)


# ---------------------------------------------------------------------------
# Taslak modeli
# ---------------------------------------------------------------------------
@dataclass
class Product:
    mlfb: str
    qty: int | None
    desc: str
    reason: str
    finding_ids: list[str] = field(default_factory=list)
    group: str = ""
    kind: str = ""            # kalem tipi (offer.eval.TYPES): upgrade lisans paketi / tam lisans / opsiyon yazılım / ...
    option: str = ""          # ister formunda 'Opsiyon olarak' seçilen kalemin adı; boş = opsiyon değil (group: 'Opsiyon-n (ad)')

    def __post_init__(self):
        self.mlfb = (self.mlfb or "").strip()
        if not self.kind:
            if self.mlfb:
                from .offer.eval import classify
                self.kind = classify(self.mlfb)
            else:
                self.kind = "HW değişimi" if self.group in (GROUP_HW, GROUP_HW_SUCC) else "opsiyon yazılım"

    @property
    def item_group(self) -> str:
        return self.group


@dataclass
class EngRow:
    id: str
    type: str
    hours: float | int | None
    desc: str
    basis: str
    finding_ids: list[str] = field(default_factory=list)
    note: str = ""            # Dayanak: analiz parametrelerinin tam listesi (saat hesaplanmaz)
    tip: str = ""             # Mühendislik not sütunu (başlıktan bulunur): kısa öneri notu (ayar teklif_oneri_notlari ile kapatılır)
    location: str = ""        # hat / lokasyon adı (çok hat teklifi); Location sütunu varsa oraya, yoksa Description başına
    ister: str = ""           # Proje Teknik Çalışma 'Müşteri İsteri': ister formundan (formsuz koşuda boş)


@dataclass
class Technical:
    siemens: list[str] = field(default_factory=list)
    customer: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)


@dataclass
class PricingDraft:
    customer: str
    products: list[Product] = field(default_factory=list)
    engineering: list[EngRow] = field(default_factory=list)
    technical: Technical = field(default_factory=Technical)
    confirm: list[tuple[str, str]] = field(default_factory=list)
    # PCS7 risk kalemine girdi olabilecek bulgular: (Finding ID, konu, durum, kapsam, açıklama). Yüzde yazılmaz.
    risk_inputs: list[tuple[str, str, str, str, str]] = field(default_factory=list)
    # 'Diğer Maliyetler': (Type, Provider, Text, Qty|None, neden). Maliyet / fiyat yok.
    other_costs: list[tuple[str, str, str, int | None, str]] = field(default_factory=list)
    po_notes: list[str] = field(default_factory=list)       # Dayanak: backup PO sayıları (paket satırları: _po_rows)
    info_notes: list[str] = field(default_factory=list)     # Dayanak: yalnız bilgi satırları (ör. H-AS'e bağlı OS PC / REDCONNECT)
    ister_notes: list[tuple[str, str]] = field(default_factory=list)   # Dayanak: müşteri isteri (ister formu) satırları (kalem, açıklama)
    downtime: list[EngRow] = field(default_factory=list)    # Mühendislik sayfası 'Downtime' tablosu (saat yok; Hours boş)
    extra: object = None        # offer.extra_sheets.ExtraData: kullanıcı sayfaları (SIDSI, Lisans); None = yok

    @property
    def items(self) -> list[Product]:
        """Kalem listesi (tek kaynak): her öğe mlfb, qty (None = bilinmiyor), desc, item_group, kind, reason, finding_ids."""
        return self.products

    @property
    def work_steps(self) -> list[tuple[str, str, str, str]]:
        """'Proje Teknik Çalışma': (iş adımı, müşteri isteri, yapılacak işler, sorumlu). Saat yok."""
        return [(e.desc, e.ister, f"{e.type}: {e.basis}" if e.basis else e.type, "Siemens") for e in self.engineering]


_TYPE_DEFAULTS = {
    "muhendislik_tipleri": ["Engineering", "Commissioning", "Travel", "Other Type"],
    "downtime_tipleri": ["Saha çalışması", "Pano Montajı", "Mekanik Montaj"],
    "diger_maliyet_tipleri": ["Diğer Maliyetler", "Non-Siemens Product", "İşçilik", "External Proje Yönetimi", "Diğer", "Service Protect"],
}


@lru_cache(maxsize=1)
def _texts() -> dict:
    try:
        return json.loads(TEXTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"activities": [], "technical": {}}


def _types(key: str) -> list[str]:
    """Tip sözlüğü (pricing_texts.json); anahtar yoksa / bozuksa gömülü varsayılan."""
    v = _texts().get(key)
    return list(v) if isinstance(v, list) and v and all(isinstance(x, str) for x in v) else list(_TYPE_DEFAULTS[key])


# ---------------------------------------------------------------------------
# Analizden olgular
# ---------------------------------------------------------------------------
def _fids(an, *check_ids: str) -> list[str]:
    return sorted({f.fid for f in an.findings if f.check_id in check_ids and f.fid})


def _opc_qty(an, ist=None) -> int | None:
    """OpenPCS 7 adedi: OPC yalnız TEK OS projesinde varsa 1 (lisans OPC'nin kullanıldığı istasyon içindir); birden fazla OS'ta
    OPC varsa lisans adedi bilinmez -> None (Teyit). Ürün satırı adedi ve Teknik Açıklamalar cümlesi bu tek fonksiyondan beslenir."""
    if ist is not None and ist.get("opc_adet") is not None:       # müşteri isteri (ister formu) kazanır
        return ist.get("opc_adet")
    n = sum(1 for o in an.os_projects if o.opc and o.role not in ("library", "reference"))
    return 1 if n == 1 else None


def _family_label(an) -> str:
    """Mevcut sürüm etiketi: kesin değilse (WinCC build / block library'den çıkarım) sadece ana sürüm ailesi ('V8.x');
    V8.1 ve V8.2 aynı STEP 7 5.5 SP4'ü kullanır, WinCC 7.3 / 7.4 .mcp build'inden ayırt edilemeyebilir."""
    fam = getattr(an, "pcs7_family", None) or ""
    if fam and getattr(an, "pcs7_family_confidence", "high") != "high":
        m = re.match(r"V(\d+)", fam)
        return f"V{m.group(1)}.x" if m else fam
    return fam


def _facts(an, has_pkgs: bool, ist=None) -> dict:
    from .analyze import author_version
    from .isterler import Isterler
    ist = ist or Isterler()
    os_n = sum(1 for o in an.os_projects if o.role not in ("library", "reference"))
    from .report import unique_stations
    from .analyze import opc_in_use, proses_stations     # yalnız proses AS sayılır (haberleşme için konmuş station'lar ayrı)
    as_n = len(proses_stations(an, unique_stations(an))) or len(
        [b for b in an.as_folders if b.counts and getattr(b, "as_kind", "proses") == "proses"])
    chg_ids = ("LIB_INTERFACE",) if ist.no("apl_gecisi") else ("LIB_STD_LIB", "LIB_INTERFACE", "LIB_LEGACY_AUTHOR")
    change = {f.scope for f in an.findings if f.check_id in chg_ids and f.scope}
    apl_old = bool(_fids(an, "LIB_APL_V8"))
    for b in an.as_folders:
        for a in b.libraries.get("APL", {}):
            if (author_version(a) or a).startswith("V8"):
                change.add(b.as_label)
    apl_dirs = {b.as_label for b in an.as_folders if b.libraries.get("APL")}
    apl_n = len(change & apl_dirs)                  # 'Block değişimi (APL)' yalnız APL block'u olan klasörler; kalan = Basis / eski library
    diger_n = len(change - apl_dirs)
    old_std = bool(_fids(an, "LIB_STD_LIB", "LIB_LEGACY_AUTHOR"))
    if ist.no("apl_gecisi"):
        old_std = False
    elif ist.yes("apl_gecisi"):
        old_std = True
    sfc = any(o.sfc.get("filled") for o in an.os_projects if o.sfc)
    conn_txt = (" ".join(" ".join(o.opc) for o in an.os_projects) + " " + repr(getattr(an, "wincc_conn", ""))).lower()
    sis, pcs = fb_sets(an)                                  # SIS FB / custom FB: tek tanım (fb_sets), tekil
    cust = sis + pcs
    custom_n = len(pcs)

    def _lst(lst):
        return ", ".join(lst[:5]) + (f" +{len(lst) - 5}" if len(lst) > 5 else "")
    custom_list = " - ".join(x for x in ((f"SIS {_lst(sis)}" if sis else ""), (_lst(pcs) if pcs else "")) if x)
    logon = "logon" in repr(getattr(an, "installed_software", "")).lower() or "logon" in licenses.effective_existing(an.manual)
    has_f = any("F-System" in b.features for b in an.as_folders) or bool(_fids(an, "LIB_F_SYSTEM"))
    facts = {
        "has_custom_check": bool(cust), "custom_list": custom_list, "has_logon": logon and bool(an.os_projects),
        "custom_all": ", ".join(cust[:40]) + (f" +{len(cust) - 40}" if len(cust) > 40 else ""),
        "no_f": not has_f, "backup_date": _backup_date(an), "has_backup_date": bool(_backup_date(an)),
        "always": True, "as_n": as_n, "os_n": os_n, "custom_n": custom_n, "sis_n": len(sis), "klasor_n": len(change), "apl_n": apl_n, "diger_n": diger_n,
        "apl_update": apl_old, "has_old_std_lib": old_std, "block_change": bool(change) or apl_old or old_std,
        "has_opc": opc_in_use(an),
        "has_f": any("F-System" in b.features for b in an.as_folders) or bool(_fids(an, "LIB_F_SYSTEM")),
        "has_sfc_visu": sfc,
        "opc_qty_known": _opc_qty(an) is not None,       # 'tek istasyon' cümlesi yalnız adet belliyse (ürün satırı adedi ile aynı kaynak)
        "has_pdm": any(s.pdm_used for s in an.stations),
        "has_ind_lib": any("PCS 7 Industry Library" in b.libraries for b in an.as_folders),
        "has_redconnect": "redconnect" in conn_txt,
        "has_upgrade_pkgs": has_pkgs,
    }
    _ister_facts(an, facts, ist)
    return facts


def fb_sets(an) -> tuple[list[str], list[str]]:
    """(SIS FB, custom FB): AS'ler arası tekil block adları ('FB2001'). Tanım (kullanıcı kararı 2026-12-13), çakışmasız:
    - SIS FB  = Siemens dışı (custom) FB'lerden kategorisi F-System olanlar (F-library author'ı / F block adı);
    - custom FB = yalnız integratör (Custom) ve şifreli Siemens dışı (Şifreli, tanınmayan author) FB'ler, F-System'li AS'te olsa da
      (kullanıcı kararı 2026-12-14). Header'sız ve tanınmayan author'lu FB'ler bu sayıya girmez (block listesi / envanterde ayrı kategori).
    Mühendislik Description'ı (proje upgrade + block değişimi), custom block kontrol listesi ve Dayanak bu tek kaynaktan sayılır."""
    from .parsers.subblk import CAT_CUSTOM, CAT_FSYS, CAT_PROTECTED_NON_SIEMENS
    # Tekil block = (tür, numara, header adı): aynı block'un AS kopyaları bir kez; farklı AS'lerde AYNI numarayla farklı
    # block (farklı ad) ayrı sayılır (yalnız numarayla tekilleştirmek iki farklı custom FB'yi bir sayıyordu).
    sis_k: dict[tuple, None] = {}
    pcs_k: dict[tuple, None] = {}
    for b in an.as_folders:
        for x in b.custom_blocks:
            key = (x.kind, x.number, re.sub(r"\s*\(symbol\)$", "", x.name or "").strip().upper())
            if x.category == CAT_FSYS:
                sis_k.setdefault(key)
            elif x.category in (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS):
                pcs_k.setdefault(key)
    pcs_k = {k: None for k in pcs_k if k not in sis_k}
    nums: dict[tuple, int] = {}
    for k in list(sis_k) + list(pcs_k):
        nums[k[:2]] = nums.get(k[:2], 0) + 1

    def label(k):          # numara tekse 'FB2001'; aynı numarada birden çok farklı block varsa adıyla
        return f"{k[0]}{k[1]}" + (f" {k[2]}" if nums[k[:2]] > 1 and k[2] else "")
    return [label(k) for k in sis_k], [label(k) for k in pcs_k]


def _ister_facts(an, facts: dict, ist) -> None:
    """Ister formu cevapları -> koşul anahtarları. Cevap yoksa anahtarlar formsuz davranışı verir (metinler aynen)."""
    # varsayılanlar (formsuz çalışma)
    facts.update({"ekran_revizyon": False, "ekran_n": 0, "ntp_siemens": False, "ntp_musteri": False, "refakat": False,
                  "safety_degisiklik": False, "std_fix": False, "not_std_fix": True, "yeni_haberlesme": False,
                  "not_new_comm": True, "opc_qty_n": False, "opc_adet": "", "sinyal_testi_on": facts["block_change"],
                  "sinyal_kapsam": "block değişimi sonrası", "montaj_musteri": True, "montaj_siemens": False,
                  "kablolama_musteri": False, "kablolama_siemens": False, "not_kablolama_siemens": True,
                  "ip_musteri": False, "ip_siemens": False, "pc_alt_full": True, "pc_alt_no_mk": False,
                  "pc_alt_siemens": False, "siemens_mk": False, "pc_yenileme_n": False, "yeni_haberlesme_not": ""})
    if ist is None or ist.is_empty:
        return
    opc = ist.get("opc")
    if opc == "yok":
        facts["has_opc"] = False
    elif opc in ("OpenPCS 7", "OPC UA"):
        facts["has_opc"] = True
    n_opc = ist.get("opc_adet")
    if n_opc is not None and opc != "yok":
        facts["opc_qty_known"] = n_opc == 1
        facts["opc_qty_n"] = n_opc != 1
        facts["opc_adet"] = n_opc
    n = ist.get("ekran_revizyon_adet")
    if n:
        facts.update({"ekran_revizyon": True, "ekran_n": n})
    ntp = ist.get("ntp")
    facts["ntp_siemens"], facts["ntp_musteri"] = ntp == "Siemens tedarik", ntp == "müşteri tedarik"
    facts["refakat"] = ist.yes("refakat")
    if ist.yes("safety_degisikligi"):
        facts.update({"safety_degisiklik": True, "no_f": False})
    if ist.yes("standart_disi_duzeltme"):
        facts.update({"std_fix": True, "not_std_fix": False})
    if ist.yes("yeni_haberlesme"):
        facts.update({"yeni_haberlesme": True, "not_new_comm": False, "yeni_haberlesme_not": ist.get("yeni_haberlesme_not") or ""})
    sig = ist.get("sinyal_testi")
    if sig == "yok":
        facts["sinyal_testi_on"] = False
    elif sig == "tümü":
        facts.update({"sinyal_testi_on": True, "sinyal_kapsam": "tüm IO"})
    elif sig:
        facts.update({"sinyal_testi_on": facts["block_change"], "sinyal_kapsam": "yalnız değişen IO / block"})
    if ist.no("montaj_musteri"):
        facts.update({"montaj_musteri": False, "montaj_siemens": True})
    if ist.yes("kablolama_musteri"):
        facts["kablolama_musteri"] = True
    elif ist.no("kablolama_musteri"):
        facts.update({"kablolama_siemens": True, "not_kablolama_siemens": False})
    facts["ip_musteri"], facts["ip_siemens"] = ist.yes("ip_degisikligi_musteri"), ist.no("ip_degisikligi_musteri")
    mk = ist.yes("monitor_klavye_siemens")
    if ist.no("pc_altyapi_musteri"):
        facts.update({"pc_alt_full": False, "pc_alt_siemens": True})
    elif mk:
        facts.update({"pc_alt_full": False, "pc_alt_no_mk": True})
    facts["siemens_mk"] = mk and not ist.no("pc_altyapi_musteri")


def _backup_date(an) -> str:
    """Analiz edilen projelerin en yeni dosya tarihi (gg/aa/yyyy); yoksa ''. Yalnız dosya tarihi: 'yedek alındı' iddiası değil."""
    d = an.discovery
    cands = [b.dbf_mtime for b in getattr(d, "block_folders", [])] + [o.newest_mtime for o in getattr(d, "os_projects", [])]
    best = max((c for c in cands if c and re.match(r"\d{4}-\d{2}-\d{2}", c)), default="")
    return f"{best[8:10]}/{best[5:7]}/{best[:4]}" if best else ""


def _qty_of(row: list) -> int | None:
    m = re.match(r"\s*(\d+)", str(row[8]))
    if m:
        return int(m.group(1))
    return row[3] if isinstance(row[3], int) else None


ITEMS = Path(__file__).parent / "data" / "license_items_V10.0.csv"
FULL_CONFIRM = ("Mevcut lisanslar geçerli değilse (lisans seri numarası doğrulanamazsa) tam lisans modu seçilmeli; "
                "tam lisans satırları katalogdaki ürünlerdir, adet ve sürüm teyit edilmeli.")


@lru_cache(maxsize=1)
def _item_rows() -> dict[str, dict[str, dict]]:
    """{anahtar: {teslim: satır}} `data/license_items_V10.0.csv` (Katalog ST PCS 7 2024; tek kaynak). Fiyat sütunu yok."""
    import csv
    out: dict[str, dict[str, dict]] = {}
    try:
        with ITEMS.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("anahtar"):
                    out.setdefault(r["anahtar"], {})[r["teslim"]] = r
    except (OSError, KeyError):
        return {}
    return out


def _want(st: dict | None) -> str:
    w = ((st or {}).get("fiyatlama_teslim") or "online").strip().lower()
    return w if w in ("online", "goods") else "online"


def item(key: str, want: str = "online") -> dict | None:
    """Katalog satırı (anahtar + teslim); istenen teslim yoksa diğeri (online <-> goods). Yoksa None (MLFB uydurulmaz)."""
    by = _item_rows().get(key) or {}
    for t in (want, "goods" if want == "online" else "online"):
        if t in by:
            return by[t]
    return None


def _item_source(row: dict) -> str:
    return row.get("kaynak") or "katalog"


def _redundancy_row(want: str) -> tuple[dict | None, bool]:
    """OS Server Redundancy kalemi: katalogda V9.x -> V10.0 Redundancy UPGRADE paketi varsa o (license_upgrades), yoksa tam
    Redundancy lisansı. Dönüş: (katalog satırı | None, upgrade_paketi_mi). Katalog 2024'te Redundancy upgrade paketi yok."""
    for r in licenses._rows():
        if "redundan" in r.package.lower() and r.to_version == "V10.0":
            return {"urun": r.package, "mlfb": r.mlfb, "kaynak": r.source, "katalog_sayfa": r.catalog_page}, True
    return item("os_server_redundancy", "online"), False


def _extra_items(an, facts: dict, existing: list[Product], confirm: list, st: dict | None = None, ist=None) -> list[Product]:
    """Teklif pratiğinden koşullu kalemler (ayar lisans modundan bağımsız; upgrade tercihli, tam ancak upgrade yoksa).
    MLFB'ler `data/license_items_V10.0.csv` (Katalog ST PCS 7 2024); katalogda bulunmayan satır Teyit'e yazılır.
    REDCONNECT / CP 1623 / IE General OTOMATİK EKLENMEZ (IPC spec'ine göre ekip doldurur; Dayanak'ta bilgi satırı)."""
    out = []
    want = _want(st)
    c = licenses.counts_from_analysis(an)
    cnt, roles = c.counts, c.roles

    def add(key: str, qty, why: str, group: str = GROUP_SW, cids: tuple = (), row: dict | None = None):
        row = row or item(key, want)
        if not row:
            return
        mlfb = row["mlfb"].strip()
        listed = bool(row.get("katalog_sayfa"))
        src = _item_source(row) if listed else "katalogda bulunamadı (teklif örneği)"
        out.append(Product(mlfb, qty, row["urun"], f"{why}; MLFB: {src}", _fids(an, *cids), group))
        confirm.append((f"Katalog / adet teyidi: {row['urun']}",
                        f"{row['urun']} ({mlfb}): " + ("katalogda yer alıyor (" + row["katalog_sayfa"] + "); " if listed
                                                      else "katalogda bulunamadı, teklif örneğinden alındı; ")
                        + ("adedi müşteriyle teyit et." if qty is None else "adedi teyit et.")))
    if facts["has_ind_lib"]:
        add("industry_library_upgrade", None, "Block klasöründe Industry Library block'ları var (ES + RT)")
    if facts["has_f"]:         # F Systems upgrade paketi katalogda yok (V6.3 -> V6.4 paketi bulunamadı): ürün listesine yazılmaz
        confirm.append(("S7 F Systems", "S7 F Systems: V10.0 SP2 için gereken F Systems sürümü ve upgrade paketi teyit edilmeli "
                                        "(katalogda V6.3→V6.4 paketi yok)."))
    tam = str((st or {}).get("fiyatlama_lisans_modu") or "").strip().lower() == "tam"
    standby = _tam_standby(an, ist) if tam else _backup_standby(an)
    if standby and not tam:
        # Upgrade modu: redundant çiftin her PC'si için OS Server upgrade paketi yazılır (server + standby; katalog s. 16/5);
        # ek Server Redundancy lisansı yazılmaz (çift sayım). Gerçek 'yalnız upgrade' teklif kalıbı da budur.
        confirm.append(("OS Server Redundancy", f"{standby} redundant server çifti: upgrade modunda her server PC için OS Server "
                                                "upgrade paketi yazıldı (katalog s. 16/5); ayrı Server Redundancy lisansı yazılmadı. "
                                                "Mevcut redundancy lisansını License Information ile doğrula."))
        standby = 0
    if standby:
        row, is_upg = _redundancy_row(want)
        add("os_server_redundancy", standby, f"{standby} standby server var" + (" (Redundancy upgrade paketi)" if is_upg
                                                                                else " (katalogda Redundancy upgrade paketi yok: tam Redundancy lisansı)"), row=row)
        if not is_upg:
            confirm.append(("OS Server Redundancy: upgrade paketi yok",
                            "Katalog ST PCS 7 (2024) V9.x -> V10.0 için OS Server Redundancy upgrade paketi listelemez; tam Redundancy "
                            "lisansı yazıldı. Katalog s. 16/5: redundant operatör istasyonları için iki OS Server / Single Station upgrade "
                            "paketi gerekir; OS Server upgrade satırlarıyla çift sayım olmaması için ekip karar vermeli."))
    # Logic Matrix Viewer: upgrade modunda paket satırı (view.rows) varsa orada; tam modda view.rows yazılmaz, kalem burada tam lisans olur
    lm_in_rows = (not tam) and any(r[2] == "Logic Matrix Viewer" for r in licenses.build_view(an).rows)
    if not lm_in_rows and any(a == "Logic Matrix" and b.startswith("var") for a, b, _ in c.flags):
        tg = ist.target_counts() if ist is not None else {}
        n_lm = sum((tg.get(k, cnt.get(k)) or 0) for k in ("os_server", "os_single"))
        add("logic_matrix_viewer", n_lm or None, "Logic Matrix kullanılıyor (OS istasyonu başına)", cids=("LIB_LOGIC_MATRIX",))
    if "Safety Matrix" in (getattr(an, "global_features", None) or []):          # kaynak: Installed Software (analyze._software)
        add("safety_matrix_viewer", None, "Safety Matrix kurulu (Installed Software); Tool / Viewer ayrımı ve adet ekip tarafından seçilir")
    if facts["has_pdm"]:
        add("pdm_pcs7_100", None, "PDM ile parametrelenmiş cihaz var (TAG adedi teyit)", cids=("LIC_PDM_TAGS",))
    return out


def _redconnect_info(an) -> str:
    """H-system AS'e bağlı OS PC için Dayanak bilgi satırı (REDCONNECT / CP 1623 / IE General ürün listesine eklenmez)."""
    cnt = licenses.counts_from_analysis(an).counts
    from .readiness import is_h_station
    from .analyze import proses_stations
    from .report import unique_stations
    h_sys = any(is_h_station(s) for s in proses_stations(an, unique_stations(an)))     # readiness / _params ile aynı proses filtresi
    n_pc = (cnt.get("os_server") or 0) + (cnt.get("os_single") or 0) + (cnt.get("es") or 0)     # ES de H-AS'e bağlanır (gerçek tekliflerde dahil)
    if h_sys and n_pc:
        return (f"H-system AS'e bağlanan OS PC sayısı: {n_pc} (OS server / single + ES) — her biri için H-AS bağlantı yöntemi (HARDNET-IE / "
                "REDCONNECT ya da IE General) IPC spec'ine göre seçilir")
    return ""


def _po_needs(an) -> dict[str, list[int]]:
    """{'as': [n], 'os': [n proje başına]}: PO sayımı (po_from_backup); bilinmiyorsa anahtar yok."""
    bk = licenses.po_from_backup(an)
    out: dict[str, list[int]] = {}
    if "as_rt_po" in bk:
        out["as"] = [int(bk["as_rt_po"]["qty"])]
    if "os_po" in bk:
        out["os"] = [int(v) for v in (bk["os_po"].get("values") or [bk["os_po"]["qty"]]) if v]
    return out


def _es_key(ist) -> str:
    """Tam lisans / yeni ES katalog anahtarı: ister 'ES lisans tipi' (boş = ES Single Station; gerçek tekliflerde ikisi de var)."""
    from .isterler import ES_ASOS
    return "as_os_engineering" if ist is not None and ist.get("es_lisans_tipi") == ES_ASOS else "es_single"


def _ph_pcs(an) -> int:
    """Backup'taki Process Historian PC station sayısı (HW Config 'Process Historian' uygulaması; istasyon sayılarıyla tek kaynak)."""
    from .readiness import analysis_station_counts
    return analysis_station_counts(an).get("ph") or 0


def _backup_standby(an) -> int:
    """Backup'taki standby server sayısı: istasyon sayılarıyla (rapor / lisans) tek kaynak (OS projesi rolü + HW Config PC station)."""
    from .readiness import analysis_station_counts
    return analysis_station_counts(an).get("standby") or 0


def _tam_standby(an, ist) -> int:
    """Tam lisans modunda redundant çift sayısı: hedef server adedi girilmiş ve redundant ise hedef / 2, aksi halde backup'taki standby."""
    t = ist.target_counts().get("os_server") if ist is not None else None
    if t is not None:
        return t // 2 if ist.yes("hedef_server_redundant") else 0
    return _backup_standby(an)


def _full_license_rows(an, lic_fids: list[str], confirm: list, st: dict | None = None, ist=None) -> list[Product]:
    """Tam lisans alternatifi (ayar fiyatlama_lisans_modu = 'tam'): ES / OS Single / OS Server / OS Client satırları
    `data/license_items_V10.0.csv` (Katalog ST PCS 7 2024) MLFB'leriyle; PO paketleri `_po_rows`'ta.
    Redundant çiftler (standby sayısı n) `_extra_items` içinde n adet Server Redundancy (2 kurulumluk) olarak yazılır; burada
    OS Server adedi 2n azaltılır (çift sayım olmasın)."""
    rows: list[Product] = []
    want = _want(st)
    lic = licenses.counts_from_analysis(an)
    c = lic.counts
    tgt = ist.target_counts() if ist is not None else {}
    cur = c
    if tgt:                                   # ister: hedef konfigürasyon (mevcut -> hedef); tam lisans hedef adetlerle
        c = {**c, **tgt}
    po = _po_needs(an)

    def add(key: str, qty: int | None, why: str):
        row = item(key, want)
        if row:
            ck = {"es_single": "es", "as_os_engineering": "es", "os_single": "os_single", "os_client": "os_client",
                  "os_server": "os_server"}.get(key)
            if ck in tgt:
                why += f" (mevcut (backup) {cur.get(ck) if cur.get(ck) is not None else 'bilinmiyor'} → hedef (ister) {tgt[ck]})"
            rows.append(Product(row["mlfb"].strip(), qty, row["urun"], f"Tam lisans: {why}; MLFB: {_item_source(row)}", lic_fids,
                                "Lisans (tam)", "tam lisans"))
    for key, ck, why in ((_es_key(ist), "es", "ES"), ("os_single", "os_single", "OS Single Station"),
                         ("os_client", "os_client", "OS Client")):
        if c.get(ck):
            add(key, c[ck], why)
        elif ck == "os_client" and c.get(ck) is None and "client" in lic.roles:
            # client projesi var, adet belirlenemedi (rolü addan kesinleşmeyen OS): upgrade modundaki gibi satır adetsiz
            # yazılır + teyit (satır düşerse tam modda client lisansı hiç görünmüyordu)
            add(key, None, why)
            confirm.append(("Adet: OS Client (tam lisans)", "OS Client adedi belirlenemedi (rolü proje adından kesinleşmeyen "
                                                            "OS projesi var); rol teyidi veya manuel giriş gerekli."))
    if c.get("os_server") or {"server", "standby"} & set(lic.roles):
        qty = c.get("os_server")                    # server + standby; rol belirsizse None
        n_stby = _tam_standby(an, ist)
        if qty is not None and n_stby:
            qty = max(qty - 2 * n_stby, 0)          # redundant çiftler Server Redundancy lisansıyla (2 kurulum) karşılanır
        if qty != 0:
            add("os_server", qty, "OS Server" + (" (redundant olmayan server)" if n_stby else ""))
        if qty is None:
            confirm.append(("Adet: OS Server (tam lisans)", "OS Server adedi (server + standby) belirlenemedi; rol teyidi "
                                                            "veya manuel giriş gerekli."))
    n_ph = _ph_pcs(an)
    if n_ph:                                        # backup'ta Process Historian PC station'ı: PH Basic Package (tam)
        add("ph_basic", 1 if n_ph == 1 else None, f"Process Historian ({n_ph} PC station)")
        if n_ph > 1:
            confirm.append(("Adet: Process Historian (tam lisans)",
                            f"Backup'ta {n_ph} Process Historian PC station'ı var; PH Basic Package adedi (redundant PH çifti / ayrı PH) "
                            "belirlenemedi, müşteriden teyit et."))
    if rows:
        confirm.append(("Tam lisans modu", FULL_CONFIRM))
    return rows


# ---------------------------------------------------------------------------
# PO paketleri (kullanıcı kararı 2026-12-14: ihtiyaç paket kalemlerine çevrilir)
# ---------------------------------------------------------------------------
PO_RESERVE = 0.20             # varsayılan rezerv (ayar 'teklif_po_rezerv'; kullanıcı kararı 2026-12-14): V10'da PO artabilir
PO_SOURCE = "[1] Software update V10.0 SP2, 4.3 (OS RT PO artabilir); FAQ 38855207 (CPU belleğine göre minimum PO)"
PO_INCLUDED_OS = 100          # OS Server / Single Station / Server Redundancy lisansı kurulum başına 100 OS RT PO içerir (katalog)
PO_INCLUDED_ES_SINGLE = 250   # ES Single Station 250 AS/OS RT PO içerir (katalog s. 3/13)


SFC_LIC_SOURCE = "[7] Licenses V10.0, 6.3 (OS client: SFC Visualization isteğe bağlı lisans, SFC'yi görüntüleyen OS client başına)"


def _sfc_visu_new(an, ist, facts: dict, sfc_os: int, confirm: list, inotes: list) -> None:
    """Tam lisans / hedef konfigürasyon: SFC Visualization adedi ürün listesine YAZILMAZ. Lisans SFC'yi görüntüleyen OS client
    başınadır; backup'ta SfcRtBase yalnız server projesinde olur, hangi client'ın SFC gösterdiği çıkmaz (gerçek tekliflerde adet
    client sayısının alt kümesi). SFC kullanım kanıtı (SfcRtBase dolu veya AS'te FB300 instance) varsa teyit + üst sınır bilgisi."""
    fb300 = sum(int((getattr(b, "fb_instances", None) or {}).get(300, 0) or 0) for b in an.as_folders)
    if not (facts.get("has_sfc_visu") or fb300):
        return
    c = licenses.counts_from_analysis(an).counts
    tgt = ist.target_counts() if ist is not None else {}
    n = sum((tgt.get(k, c.get(k)) or 0) for k in ("os_client", "os_single"))
    ev = ", ".join(x for x in ((f"SfcRtBase {sfc_os} OS projesinde" if sfc_os else ""),
                               (f"AS'te {fb300} SFC instance (FB300)" if fb300 else "")) if x)
    inotes.append(("SFC Visualization", f"SFC kullanılıyor ({ev}); üst sınır: OS client + single station sayısı = {n} (adet ekip "
                                        f"belirler); ürün listesine yazılmadı. Kaynak: {SFC_LIC_SOURCE}"))
    confirm.append(("SFC Visualization adedi", "SFC Visualization lisansı: SFC'yi görüntüleyen OS client / single station adedini "
                                                 f"belirle (üst sınır {n}); {SFC_LIC_SOURCE}."))


def _po_reserve(st: dict | None) -> float:
    raw = str((st or {}).get("teklif_po_rezerv") or "").strip().replace(",", ".").strip("%").strip()
    try:
        v = float(raw)
    except ValueError:
        return PO_RESERVE
    v = v / 100 if v > 1 else v
    return v if 0 <= v <= 1 else PO_RESERVE


def po_packs(need: int) -> tuple[int, int]:
    """İhtiyaç (PO) -> (1000'lik paket, 100'lük paket): 100'e yukarı yuvarla, 1000'likler tam bölüm, kalan 100'lük."""
    if need <= 0:
        return 0, 0
    n100 = -(-need // 100)
    return n100 // 10, n100 % 10


def po_need(count: int, reserve: float, included: int) -> int:
    """count × (1 + rezerv) − pakete dahil PO, 100'e yukarı; negatifse 0."""
    import math
    v = count * (1 + reserve) - included
    return max(0, int(math.ceil(v / 100.0 - 1e-9)) * 100)


def _po_rows(an, st: dict, ist, mode: str, confirm: list, inotes: list, lic_fids: list[str]) -> list[Product]:
    """PO paketi satırları. Yalnız yeni lisans yazılan durumda: tam lisans modu (AS + OS) veya hedef konfigürasyonda yeni OS
    kurulumu (server / single; yalnız yeni kurulumların OS PO'su). Upgrade modunda mevcut kurulumlar için PO satırı yazılmaz
    (PO lisansları sürümsüzdür — MLFB'de sürüm yok; 'yalnız upgrade' tekliflerinde PO satırı yok).
    Kural: ihtiyaç = backup PO × (1 + rezerv) − pakete dahil PO, 100'e yukarı; 1000'lik + 100'lük paketler.
    OS PO kurulum başınadır (server, standby ve single PC'lerinin her biri); AS RT PO floating (toplam)."""
    po = _po_needs(an)
    if not po:
        return []
    want = _want(st)
    r = _po_reserve(st)
    out: list[Product] = []
    lines: list[str] = []
    tam = mode == "tam"
    from .isterler import existing_counts
    c = existing_counts(an)          # tam lisans satırlarıyla (`_target_full_rows`) aynı 'mevcut' kaynağı: manuel giriş > backup
    tgt = ist.target_counts() if ist is not None else {}
    if tam:
        n_inst = sum((tgt.get(k, c.get(k)) or 0) for k in ("os_server", "os_single"))
    else:
        n_inst = sum(max((tgt[k] - (c.get(k) or 0)), 0) for k in ("os_server", "os_single") if k in tgt and c.get(k) is not None)

    def add(key, n, why):
        row = item(key, want)
        if row and n:
            out.append(Product(row["mlfb"].strip(), n, row["urun"], f"{why}; MLFB: {_item_source(row)}", lic_fids,
                               "Lisans (PO)", "PO paketi"))
    if tam and "as" in po:
        es = (tgt.get("es", c.get("es")) or 0)
        inc = PO_INCLUDED_ES_SINGLE * es if _es_key(ist) == "es_single" else 0
        need = po_need(po["as"][0], r, inc)
        k1000, k100 = po_packs(need)
        why = (f"AS RT PO {po['as'][0]} × {1 + r:.2f}" + (f" − {inc} (ES Single Station dahil)" if inc else "")
               + f" → {need}")
        add("rt_as_po1000", k1000, why)
        add("rt_as_po100", k100, why)
        lines.append(f"{why} → {k1000} × 1000 + {k100} × 100 PO")
    if n_inst and po.get("os"):
        per = max(po["os"])
        need = po_need(per, r, PO_INCLUDED_OS)
        k1000, k100 = po_packs(need)
        why = (f"OS PO {per} (OS projesi başına en büyük) × {1 + r:.2f} − {PO_INCLUDED_OS} (lisansa dahil) → {need} / kurulum; "
               f"{n_inst} {'OS kurulumu (server + standby + single)' if tam else 'yeni OS kurulumu (hedef)'}")
        add("rt_os_po1000", k1000 * n_inst, why)
        add("rt_os_po100", k100 * n_inst, why)
        lines.append(f"{why} → kurulum başına {k1000} × 1000 + {k100} × 100 PO")
    if lines:
        inotes.append(("PO paketleri", "; ".join(lines) + f". Rezerv %{r * 100:.0f} (ayar teklif_po_rezerv): V10'a çıkınca PO artabilir. "
                       f"İhtiyaç = max(PO × {1 + r:.2f}, CPU belleğine göre minimum PO); bellek backup'tan okunmadığı için minimum PO "
                       f"teyitte. Kaynak: {PO_SOURCE}"))
        confirm.append(("PO paketi rezervi", f"PO paketleri backup PO sayısı + %{r * 100:.0f} rezerv ile yazıldı; CPU belleğine göre "
                                             f"minimum AS PO'yu ve PCS 7 License Information'ı kontrol et ({PO_SOURCE})."))
    return out


ARCHIVE_PACK = 1500           # katalog: 'PCS 7 OS Archive 1 500 tag' (s. 5/9; anahtar archive_1500); en küçük paket
ARCHIVE_SOURCE = "Katalog ST PCS 7 (2024), s. 5/9 (OS Archive tag paketleri); [7] Licenses V10.0, 5.5 (archive tag OS başına, ≤ 80.000)"


def _archive_rows(an, st: dict, ist, mode: str, confirm: list, inotes: list, lic_fids: list[str]) -> list[Product]:
    """OS Archive tag paketi (kullanıcı kararı 2026-12-15). Backup'tan okunan archive tag (OS projesi başına Info.LicCount
    ArchiveTags + ArchiveLongTimeTags) varsa:
    - Yeni lisans yazılırken (tam mod / hedefte yeni OS kurulumu): kurulum başına ceil(tag / 1500) × 'OS Archive 1 500 tag' paketi
      (rezerv yok; kurulum sayısı PO ile aynı). Gözlem: tek gerçek çift (backup 2596 tag, 4 kurulum -> 8 × 1500) bu formülle birebir.
    - Upgrade modunda ürün satırı yok: katalogda Archive için upgrade paketi yok, MLFB'de sürüm yok ('00', PO gibi sürümsüz
      runtime lisans; ÇIKARIM) -> mevcut lisanslar geçerli kalır; yalnız Dayanak bilgi + teyit (mevcut paket adedi bilinmiyor).
    Paket boyutu 1500'lük (5 000 / 10 000 / 30 000 paketleriyle birleştirmeyi ekip seçer)."""
    arc = licenses.po_from_backup(an).get("archive_tags")
    vals = [int(v) for v in ((arc or {}).get("values") or []) if v]
    if not vals:
        return []
    per = max(vals)
    tam = mode == "tam"
    from .isterler import existing_counts
    c = existing_counts(an)
    tgt = ist.target_counts() if ist is not None else {}
    if tam:
        n_inst = sum((tgt.get(k, c.get(k)) or 0) for k in ("os_server", "os_single"))
    else:
        n_inst = sum(max((tgt[k] - (c.get(k) or 0)), 0) for k in ("os_server", "os_single") if k in tgt and c.get(k) is not None)
    packs = -(-per // ARCHIVE_PACK)
    row = item("archive_1500", _want(st))
    out: list[Product] = []
    base = f"OS başına {per} tag (backup, Info.LicCount; OS projesi başına en büyük) → {packs} × {ARCHIVE_PACK}"
    if n_inst and row:
        why = f"{base}; {n_inst} {'OS kurulumu (server + standby + single)' if tam else 'yeni OS kurulumu (hedef)'}"
        out.append(Product(row["mlfb"].strip(), packs * n_inst, row["urun"], f"{why}; MLFB: {_item_source(row)}", lic_fids,
                           "Lisans (tam)", "tam lisans"))
        inotes.append(("Archive tag paketi", f"{why} = {packs * n_inst} paket. Rezerv yok; hedefte tag artışı varsa paket adedi ve boyutu "
                                              f"(1 500 / 5 000 / 10 000 / 30 000) ekip seçer. Kaynak: {ARCHIVE_SOURCE}"))
        confirm.append(("Archive tag paketi", f"Archive tag paketi backup'taki OS başına {per} tag'e göre yazıldı ({packs * n_inst} × {ARCHIVE_PACK} tag); "
                                              "hedef tag sayısı ve mevcut archive lisans adedi (PCS 7 License Information) teyit edilmeli."))
    else:
        inotes.append(("Archive tag paketi", f"{base}; ürün satırı yazılmadı: upgrade modunda mevcut archive lisansı geçerli kalır (katalogda "
                                             f"Archive upgrade paketi yok, MLFB sürümsüz; çıkarım). Kaynak: {ARCHIVE_SOURCE}"))
        confirm.append(("Archive tag paketi", f"Archive tag paketi: OS başına {per} tag için paket seçilecek / mevcut archive lisans adedi "
                                              "bilinmiyor (PCS 7 License Information'dan teyit et); upgrade paketi yazılmadı."))
    return out


def _target_full_rows(an, ist, st, confirm: list, inotes: list, lic_fids: list[str]) -> list[Product]:
    """Upgrade modunda hedef konfigürasyon farkı: hedef adet mevcuttan fazlaysa fark kadar tam lisans (yeni eklenen istasyon).
    Mevcut (backup) → hedef (ister) ayrımı Dayanak'a yazılır; kaldırılan istasyon için paket yazılmaz (upgrade satırında azaltıldı)."""
    from .isterler import target_plan, plan_text
    plan = target_plan(an, ist) if ist is not None else []
    if not plan:
        return []
    want = _want(st)
    rows: list[Product] = []
    inotes.append(("Hedef konfigürasyon", "mevcut (backup) → hedef (ister): " + plan_text(plan)
                   + ". Upgrade paketi mevcut adet kadar (azalan istasyon için paket yok); artan istasyon tam lisans."))
    from .isterler import OS_KEYS, backup_has_no_os
    if backup_has_no_os(an) and any(k in OS_KEYS for k, _l, _c, _t in plan):
        inotes.append(("Hedef konfigürasyon (OS)", "backup'ta OS projesi yok; hedef adetler yeni kurulum (mevcut OS adedi 0 kabul edildi)"))
    catalog = {"es": _es_key(ist), "os_server": "os_server", "os_single": "os_single", "os_client": "os_client"}
    for key, label, cur, t in plan:
        if cur is None:
            confirm.append((f"Hedef konfigürasyon: {label}", f"Mevcut {label} adedi bilinmiyor; fark hesaplanamadı. Mevcut lisansı "
                                                              "forma gir veya müşteriden al."))
            continue
        diff = t - cur
        if diff <= 0:
            continue
        pairs = 0
        if key == "os_server" and ist.yes("hedef_server_redundant"):
            have = _backup_standby(an)
            pairs = min(max(t // 2 - have, 0) , diff // 2)
            if pairs:
                row, is_upg = _redundancy_row(want)
                if row:
                    rows.append(Product(str(row["mlfb"]).strip(), pairs, row["urun"],
                                        f"Hedef konfigürasyon: {pairs} yeni redundant server çifti (mevcut (backup) {cur} → hedef (ister) {t}); "
                                        f"MLFB: {_item_source(row)}", lic_fids, "Lisans (tam)", "tam lisans"))
        qty = diff - 2 * pairs
        row = item(catalog[key], want)
        if qty > 0 and row:
            rows.append(Product(row["mlfb"].strip(), qty, row["urun"],
                                f"Hedef konfigürasyon: yeni {label} (mevcut (backup) {cur} → hedef (ister) {t}); tam lisans; "
                                f"MLFB: {_item_source(row)}", lic_fids, "Lisans (tam)", "tam lisans"))
    if rows:
        confirm.append(("Hedef konfigürasyon lisansı", "Hedef konfigürasyon farkı tam lisans olarak yazıldı; mevcut lisansların "
                                                       "yeni role (ör. single → server) dönüşümü için ConversionPack uygunluğunu ekip değerlendirsin."))
    return rows


_OPTION_ITEMS = (
    # (ister id, katalog anahtarı, ad, Teknik Siemens maddesi)
    ("web_server", "web_server", "Web server", "Web server kurulumu ve konfigürasyonu teklif kapsamındadır."),
    ("ph_is", "ph_basic", "Process Historian / Information Server", "Process Historian / Information Server teklif kapsamındadır."),
    ("maintenance_station", "maintenance_station", "Maintenance Station", "Maintenance Station teklif kapsamındadır."),
    ("sidsi_yedekleme", "sidsi_yedekleme", "SIDSI yedekleme", "SIDSI yedekleme teklif kapsamındadır."),
    ("remote_service", "remote_service", "Remote service", "Remote service teklif kapsamındadır."),
)


def _ister_items(an, ist, want: str, confirm: list, inotes: list) -> list[Product]:
    """İster opsiyonları: katalogda anahtar varsa ürün satırı, yoksa yalnız Dayanak notu + Teknik madde (MLFB uydurulmaz)."""
    out: list[Product] = []
    if ist is None or ist.is_empty:
        return out
    wc = ist.target_web_clients()
    ph_backup = bool(licenses.counts_from_analysis(an).counts.get("ph_is")) or _ph_pcs(an)
    for fid, key, name, _txt in _OPTION_ITEMS:
        if not ist.yes(fid):
            continue
        if fid == "ph_is" and ph_backup:
            # backup'ta Process Historian var: PH/IS upgrade paketi (veya tam modda PH Basic) zaten yazılır; ikinci satır yok
            inotes.append((name, "müşteri isteri; backup'ta Process Historian PC'si var: lisans satırı mevcut PH için yazıldı"))
            continue
        row = item(key, want)
        opt = name if ist.as_option(fid) else ""
        # Web Server Basic: sunucu başına 1; Web client lisansı kümülatif paketlerdir (1 / 5 / 10 client): paket seçimini ekip yapar
        qty = 1 if fid in ("web_server", "ph_is") else None
        if fid == "web_server" and wc:
            inotes.append(("Web client", f"müşteri isteri: {wc} Web client; Web Server client lisans paketi (1 / 5 / 10 client, "
                                         "kümülatif) ürün listesine yazılmadı, ekip seçer"))
            confirm.append(("Ürün seçimi: Web client lisansı", f"{wc} Web client için Web Server client lisans paketlerini "
                                                                "(1 / 5 / 10 client) ekip seçsin."))
        if row:
            out.append(Product(row["mlfb"].strip(), qty, row["urun"],
                               f"Müşteri isteri: {name}{' (opsiyon olarak)' if opt else ''}; MLFB: {_item_source(row)}", [], GROUP_SW,
                               option=opt))
        else:
            inotes.append((name, "müşteri isteri; ürün satırı yazılmadı (katalog verisinde kalem yok)"
                           + (f"; Web client {wc}" if fid == "web_server" and wc else "")))
            confirm.append((f"Ürün seçimi: {name}", f"{name} isteniyor: katalog verisinde kalem yok; ürünü ve adedi ekip seçsin."))
    n = ist.get("service_protect_yil")
    if n:
        inotes.append(("Service Protect", f"müşteri isteri: {n} yıl; ürün satırı yazılmadı (katalog verisinde kalem yok)"))
    if ist.get("ntp") == "Siemens tedarik":
        inotes.append(("NTP", "müşteri isteri: NTP Siemens tarafından tedarik edilecek; ürün satırı yazılmadı"))
    if ist.yes("sanallastirma"):
        inotes.append(("Sanallaştırma", "müşteri isteri: sanallaştırma isteniyor; kapsam ekip tarafından netleştirilir"))
    for fid, lab in (("devreye_alma_penceresi_gun", "Devreye alma penceresi (gün)"), ("durus_suresi_gun", "İzin verilen duruş (gün)"),
                     ("saha_adam_gun", "Saha adam-gün (müşteri)")):
        if ist.get(fid) is not None:
            inotes.append((lab, f"müşteri isteri: {ist.get(fid)}"))
    return out


def _products(an, st: dict, confirm: list, ist=None, inotes: list | None = None) -> list[Product]:
    from .isterler import Isterler
    ist = ist or Isterler()
    inotes = inotes if inotes is not None else []
    tgt = ist.target_counts()
    out: list[Product] = []
    view = licenses.build_view(an)
    want = (st.get("fiyatlama_teslim") or "online").strip().lower()
    want = want if want in ("online", "goods") else "online"
    other = "goods" if want == "online" else "online"
    lic_fids = _fids(an, "LICENSES")
    mode = (st.get("fiyatlama_lisans_modu") or "upgrade").strip().lower()
    mode = mode if mode in ("upgrade", "tam") else "upgrade"
    fam = licenses._parse(getattr(an, "pcs7_family", None))
    if fam is not None and fam[0] < 8:
        # V8.x öncesi kademe: 2024 katalogda paket yok; eski paket MLFB'leri veri dosyasında (anahtarsız), ürün listesine yazılmaz
        confirm.append(("Proje V8 öncesi", "Proje V8 öncesi: 2024 katalogda bu kademe için upgrade paketi yok; tam lisans veya eski "
                                           "paketin sipariş edilebilirliği teyit edilmeli."))
    if mode == "tam":
        out.extend(_full_license_rows(an, lic_fids, confirm, st, ist))
        if tgt:
            from .isterler import plan_text, target_plan
            inotes.append(("Hedef konfigürasyon", "mevcut (backup) → hedef (ister): " + plan_text(target_plan(an, ist))
                           + ". Tam lisans modu: lisanslar hedef adetlerle yazıldı."))
    lic_in = licenses.counts_from_analysis(an)
    confirm.extend(lic_in.confirms)                 # Single Station: redundant çift teyidi vb.
    unsure = next((n for n in lic_in.notes if re.match(r"OS (server / client|client|server) sayısı boş", n, re.I)), "")
    for r in (view.rows if mode == "upgrade" else []):
        mlfb = r[5] if want == "online" else r[4]
        note = ""
        if not mlfb:
            mlfb = r[4] if want == "online" else r[5]
            note = f" (katalogda {want} teslim kodu yok, {other} kodu)" if mlfb else ""
        qty = _qty_of(r)
        ckey = licenses._key_for(r[1], r[2])
        if ckey in tgt and qty is not None:          # ister: hedef adet mevcuttan az ise paket hedef kadar; 0 ise paket yok
            note += f"; mevcut (backup) {qty} → hedef (ister) {tgt[ckey]}"
            qty = min(qty, tgt[ckey])
            if qty == 0:
                continue
        kademe = str(r[0]).replace(" ", "")
        out.append(Product(mlfb, qty, str(r[1]), f"Lisans kademesi {r[0]}: {r[2]}{note}", lic_fids, f"Lisans upgrade {kademe}"))
        if qty is None:
            confirm.append((f"Adet: {r[1]}", f"{r[2]} adedi belirlenemedi; müşteriden veya manuel girişten (existing_licenses) al."
                            + (f" Neden: {unsure}" if unsure and str(r[2]).startswith("OS ") else "")))
        if not mlfb:
            confirm.append((f"MLFB: {r[1]}", "Katalog verisinde bu paket için MLFB yok; elle seç."))
    out.extend(_target_full_rows(an, ist, st, confirm, inotes, lic_fids) if mode == "upgrade" else [])
    out.extend(_po_rows(an, st, ist, mode, confirm, inotes, lic_fids))
    out.extend(_archive_rows(an, st, ist, mode, confirm, inotes, lic_fids))
    facts = _facts(an, bool(out), ist)
    opts = [("OpenPCS 7", "has_opc", ("OS_OPC", "OPC_3RD_PARTY"), "OS projesinde OPC konfigürasyonu var"),
            ("SFC Visualization", "has_sfc_visu", ("SFC_VISU",), "OS projesinde SFC görselleştirme verisi var")]
    sfc_os = sum(1 for o in an.os_projects if o.sfc.get("filled") and o.role not in ("library", "reference"))
    new_lic = mode == "tam" or ist.architecture_changes
    if new_lic:
        _sfc_visu_new(an, ist, facts, sfc_os, confirm, inotes)
    for name, key, cids, why in opts:
        if not facts.get(key):
            continue
        if key == "has_sfc_visu" and new_lic:
            continue                    # tam / hedef konfigürasyon: adet ürün listesine yazılmaz (_sfc_visu_new)
        if key == "has_sfc_visu" and mode != "tam":
            # Mevcut SFC Visualization lisansı 'OS Client/SFC Visualization Upgrade Package' (katalog s. 16/5-16/6) ile yükselir;
            # V10 tam SFC Visu lisansı yalnız 'tam' modda yazılır.
            confirm.append(("SFC Visualization lisansı", "SFC Visualization lisansı: mevcut lisans OS Client/SFC Visualization "
                                                         "upgrade paketiyle yükseltilir; adet License Information'dan."))
            continue
        if key == "has_opc" and ist.get("opc") == "OPC UA":
            confirm.append(("OPC UA", "İsterde OPC UA var: OpenPCS 7 satırı yazılmadı; OPC UA kapsamı ve lisans gereksinimi "
                                      "Siemens'ten teyit et."))
            inotes.append(("OPC", "OPC UA isteniyor; ürün satırı yazılmadı (katalogda OPC UA kalemi yok)"))
            continue
        if key == "has_opc" and _opc_qty(an, ist) is None and sum(1 for o in an.os_projects if o.opc) > 1:
            confirm.append(("OpenPCS 7 adedi", "OPC birden fazla OS projesinde var; OpenPCS 7 lisans adedi License Information'dan "
                                               "teyit edilmeli."))
        if key == "has_opc" and ist.get("opc") == "OpenPCS 7":
            why = "Müşteri isteri: OpenPCS 7"
        fk = {"has_opc": "openpcs", "has_sfc_visu": "sfc_visu"}.get(key)
        qty = _opc_qty(an, ist)
        crow = item(fk, want) if fk else None
        if crow:
            out.append(Product(crow["mlfb"].strip(), qty, crow["urun"], f"{why}; MLFB: {_item_source(crow)}", _fids(an, *cids), GROUP_SW))
            confirm.append((f"Katalog teyidi: {name}", f"{name} MLFB'si (data/license_items_V10.0.csv, {crow['katalog_sayfa']}) "
                            "katalogdan; sürümü teyit et" + ("; adet belirlenemedi, müşteriden / manuel girişten al." if qty is None else ".")))
        else:
            out.append(Product("", None, f"{name} V10.0 (MLFB seçilecek)", why, _fids(an, *cids), GROUP_SW))
            confirm.append((f"MLFB / adet: {name}", f"{name}: repoda MLFB verisi yok; V10.0 ürününü ve adedini seç, "
                                                    "mevcut lisansla karşılaştır."))
    out.extend(_extra_items(an, facts, out, confirm, st, ist))
    out.extend(_ister_items(an, ist, want, confirm, inotes))
    from .report import module_model
    from .mlfb_info import AS_SIDE_CLASSES, hw_class, successors
    for m in an.hw_matches:
        if m.kind != "modül" or "bulunamadı" not in str(m.status) or "aksesuar" in (m.note or "").lower():
            continue
        sx = successors(m.order)       # kaynaklı halef: data/hw_successors.csv veya Released listesinde aynı ürünün başka MLFB'si
        model = module_model(an, m.order)
        cls = hw_class(m.order)
        if sx and cls[0] not in AS_SIDE_CLASSES:
            # Saha cihazı arayüzü (CFU PA vb.) / ağ bileşeni: halef bulunsa da ürün listesine adetli satır yazılmaz
            # (kullanıcı kararı 2026-12-13); yalnız Dayanak bilgi satırı + teyit (ekip seçer).
            cand = ", ".join(f"{x[0]} ({x[1]})" for x in sx[:4])
            inotes.append((f"Halef ({cls[1]}): {m.order}",
                           f"Released Modules V10.0 SP2 listesinde bulunamadı ({', '.join(m.stations)}; {m.count} adet); "
                           f"Halef: {cand}; ürün listesine yazılmadı, ekip seçer"))
            confirm.append((f"Halef ({cls[1]}): {m.order}",
                            f"{m.order}{' ' + model if model else ''}: Halef: {cand}; ekip seçer (ürün listesine yazılmadı)."))
            continue
        if len(sx) == 1:               # tek halef: MLFB'li satır, kaynağı Dayanak'ta
            out.append(Product(sx[0][0], m.count, f"Mevcut {m.order}{' ' + model if model else ''} yerine halef modül",
                               f"Released Modules V10.0 SP2 listesinde bulunamadı ({', '.join(m.stations)}); halef kaynağı: {sx[0][1]}",
                               _fids(an, "HW_RELEASED"), GROUP_HW_SUCC))
            continue
        if sx:                         # birden çok aday: hangisi olduğu kaynaktan seçilemez -> MLFB'siz satır, adaylar yazılır
            cand = ", ".join(f"{x[0]} ({x[1]})" for x in sx[:4])
            out.append(Product("", m.count, f"Mevcut {m.order}{' ' + model if model else ''} yerine: halef seçilecek ({cand})",
                               f"Released Modules V10.0 SP2 listesinde bulunamadı ({', '.join(m.stations)})",
                               _fids(an, "HW_RELEASED"), GROUP_HW))
            confirm.append((f"Halef seçimi: {m.order}", f"{m.order} için birden çok halef adayı var ({cand}); uygun olanı "
                                                        "Compatibility Tool / SIOS'tan seç."))
            continue
        out.append(Product("", m.count, f"Mevcut {m.order}{' ' + model if model else ''} yerine: halef belirlenemedi",
                           f"Released Modules V10.0 SP2 listesinde bulunamadı ({', '.join(m.stations)})",
                           _fids(an, "HW_RELEASED"), GROUP_HW))
        confirm.append((f"Halef: {m.order}", f"{m.order} Released Modules listesinde yok; halef belirlenemedi. Siemens'ten "
                                             "teyit al (yeni MLFB eklenmedi)."))
    return _order_groups(out)


def _order_groups(items: list[Product]) -> list[Product]:
    """Opsiyon kalemlerine 'Opsiyon-i (ad)' grubu verir (i opsiyon sırasıyla artar); sonra kararlı sıralama: gruplar ilk görünüş
    sırasıyla ardışık, opsiyon grupları en sonda. Grubu olmayan kalem kendi sırasını korur (boş grup ayrı grup sayılır)."""
    names: list[str] = []
    for p in items:
        if p.option:
            if p.option not in names:
                names.append(p.option)
            p.group = f"Opsiyon-{names.index(p.option) + 1} ({p.option})"
    first: dict[str, int] = {}
    for p in items:
        first.setdefault(p.group, len(first))
    opt_groups = {p.group for p in items if p.option}
    return sorted(items, key=lambda p: (p.group in opt_groups, first[p.group]))


def _ister_text(aid: str, ist, facts: dict, p: dict) -> str:
    """Proje Teknik Çalışma 'Müşteri İsteri' hücresi: yalnız ister formunda cevap varsa (formsuz koşuda boş). Saat / adam-gün yok."""
    if ist is None or ist.is_empty:
        return ""
    if aid == "sinyal_testi" and ist.get("sinyal_testi") and ist.get("sinyal_testi") != "yok":
        return f"Sinyal testi kapsamı: {facts.get('sinyal_kapsam', '')}".strip()
    if aid == "ekran_revizyon" and ist.get("ekran_revizyon_adet"):
        return f"{ist.get('ekran_revizyon_adet')} ekran"
    if aid == "devreye_alma":
        return p.get("pencere", "")
    if aid == "yolculuk" and ist.get("lokasyon"):
        return f"Lokasyon: {ist.get('lokasyon')}"
    if aid == "pc_kurulum":
        return ", ".join(x for x, on in (("PC yenileme", ist.yes("pc_yenileme")), ("Sanallaştırma", ist.yes("sanallastirma"))) if on)
    return ""


def _downtime(an, ist) -> list[EngRow]:
    """Downtime tablosu satırları (Hours boş): yalnız CPU STOP / complete download gerektiren AS'ler (adet; AS adı yazılmaz)
    ve ister formundaki izin verilen duruş süresi. Kaynak yoksa boş liste."""
    from . import roadmap
    typ = _types("downtime_tipleri")[0]
    rows: list[EngRow] = []
    dl = roadmap.download_impact(an)
    for cls, label in ((roadmap.DL_COMPLETE, "complete download"), (roadmap.DL_STOP, "CPU STOP")):
        hit = [r for r in dl if r.cls == cls]
        if hit:
            fids = sorted({f for r in hit for f in r.why})
            rows.append(EngRow(f"downtime_{cls.lower()}", typ, None, f"{len(hit)} AS {label}",
                               "download etkisi (roadmap.download_impact)", fids, "saat boş (ekip hesaplar)"))
    if ist is not None and not ist.is_empty and ist.get("durus_suresi_gun") is not None:
        rows.append(EngRow("downtime_ister", typ, None, f"İzin verilen duruş {ist.get('durus_suresi_gun')} gün",
                           "müşteri isteri", [], "saat boş (ekip hesaplar)"))
    return rows


def _third_party(an) -> list[tuple[str, str, str, int | None, str]]:
    """'Diğer Maliyetler' 3rd party satırları: yalnız bulgu kanıtından (HW_GSD_3RD_PARTY: station GSD cihazları;
    OPC_3RD_PARTY: OPC server üreticisi). Aynı ürün tek satır; Qty boş. Installed Software'de Siemens dışı ürün kaynağı yok
    (parser üretici alanını doldurmuyor): satır üretilmez."""
    seen: set[str] = set()
    out: list[tuple[str, str, str, int | None, str]] = []

    def add(kind: str, name: str, fids: list[str]) -> None:
        key = f"{kind}|{name}".casefold()
        if not name or key in seen:
            return
        seen.add(key)
        out.append(("Non-Siemens Product", "3rd Party", f"{kind}: {name}: V10.0 SP2 uyumluluğu / güncel sürüm üreticiden teyit",
                    None, "3rd party bulgusu: " + (", ".join(fids) or "-")))
    gsd_f = _fids(an, "HW_GSD_3RD_PARTY")
    if gsd_f:
        for s in an.stations:
            for k in s.gsd:
                add("GSD cihazı", re.sub(r"\s*×\d+$", "", str(k)).strip(), gsd_f)
    opc_f = _fids(an, "OPC_3RD_PARTY")
    if opc_f:
        for w in an.wincc.values():
            for cn in w.connections:
                if cn.kind == "opc":
                    add("OPC server", (cn.opc_vendor or cn.name or "").strip(), opc_f)
    return out


def _engineering(an, facts: dict, st: dict, confirm: list, ist=None) -> list[EngRow]:
    """Mühendislik satırları. SAAT HESAPLANMAZ (Hours boş; ekip girer): analiz parametreleri Description'a kısa eklenir
    ('PCS 7 projesi upgrade (ofis çalışması) — 3 AS (1 H), 4 OS istasyonu (ES 1, Single 2, Client 1), V8.2 → V10.0 SP2, ...');
    tam parametre listesi Dayanak dosyasında (EngRow.note)."""
    p = _params(an, facts)
    rows: list[EngRow] = []
    po = _po_needs(an)
    po_txt = (f"AS RT PO {po['as'][0] if 'as' in po else 'belirlenmedi'} · "
              f"OS PO {sum(po['os']) if po.get('os') else 'belirlenmedi'}")
    p["po"] = po_txt
    if ist is not None and not ist.is_empty:
        from .isterler import station_total
        if ist.yes("pc_yenileme"):
            n_pc = station_total(an, ist)
            if n_pc:
                p["pc_ister"] = f"PC kurulumu — {n_pc} PC"
        win = [f"{lab} {ist.get(fid)} gün" for fid, lab in (("devreye_alma_penceresi_gun", "devreye alma penceresi"),
                                                            ("durus_suresi_gun", "duruş süresi")) if ist.get(fid) is not None]
        if win:
            p["pencere"] = ", ".join(win)
        if ist.get("saha_adam_gun") is not None:
            p["saha"] = f"saha {ist.get('saha_adam_gun')} adam-gün (müşteri isteri)"
    class_noted = False        # proje sınıfı tam metni Dayanak'ta bir kez (ilk ilgili satırda)
    tips = _texts().get("muhendislik_oneri", {}) if str(st.get("teklif_oneri_notlari", True)).lower() not in ("false", "0", "hayır") else {}
    for a in _texts().get("activities", []):
        if not facts.get(a.get("when", "always")):
            continue
        desc = a["desc"].format(**facts)
        keys = list(_ROW_PARAMS.get(a["id"], ()))
        if not rows and a["type"] == "Engineering":        # ilk Engineering satırı: PO sayıları (yalnız sayı; paket adedi yok)
            keys.append("po")
        extra = ", ".join(p[k] for k in keys if p.get(k))
        if extra:
            desc += " — " + extra
        if a["id"] == "yolculuk" and ist is not None and ist.get("lokasyon"):
            desc = f"Yolculuk — {ist.get('lokasyon')}"
        fids = _fids(an, "LIB_STD_LIB", "LIB_APL_V8", "LIB_INTERFACE") if a["id"] in ("blok_degisim", "sinyal_testi") else (
            _fids(an, "OS_OPC", "OPC_3RD_PARTY") if a["id"] == "opc_konfig" else [])
        if a["id"] == "custom_kontrol":
            fids = _fids(an, "BLK_CUSTOM", "BLK_KNOW_HOW")
        nkeys = [k for k in keys if k != "pencere"] + (["sinif_neden"] if "sinif" in keys and not class_noted else [])
        if "sinif" in keys:
            class_noted = True
        full = "; ".join((f"{PARAM_LABELS[k]}: " if k in PARAM_LABELS else "") + p[k] for k in dict.fromkeys(nkeys) if p.get(k))
        note = "saat boş (ekip hesaplar)" + (f"; analiz parametreleri: {full}" if full else "") + (
            f"; block listesi: {facts['custom_all']}" if a["id"] == "custom_kontrol" else "")
        tip = tips.get(a["id"], "")
        if a["id"] == "sinyal_testi" and facts.get("sinyal_kapsam") == "tüm IO":
            tip = ""
        rows.append(EngRow(a["id"], a["type"], None, desc, "", fids, note, tip, ister=_ister_text(a["id"], ist, facts, p)))
    if not p["sinif"]:
        confirm.append(("Proje sınıfı", "Proje standart / standart dışı sınıfı belirlenemedi; mühendislik satırında yazılmadı."))
    if any(r.type == "Travel" for r in rows) and not (ist is not None and ist.get("lokasyon")):
        confirm.append(("Yolculuk", "Yolculuk satırı lokasyona bağlı: müşteri lokasyonu ve kişi sayısı ile ekip doldurur."))
    return rows


def _project_class(an) -> tuple[bool, list[str], bool]:
    """(standart dışı mı, nedenler, bilgi var mı). `an.project_class` biçimi esnek okunur (str / (etiket, nedenler) / nesne / dict)."""
    pc = getattr(an, "project_class", None)
    if pc is None:
        return False, [], False
    label, reasons = "", []
    if isinstance(pc, str):
        label = pc
    elif isinstance(pc, dict):
        label = str(pc.get("class") or pc.get("sinif") or pc.get("label") or "")
        reasons = list(pc.get("reasons") or pc.get("nedenler") or [])
    elif isinstance(pc, (tuple, list)) and pc:
        label = str(pc[0])
        reasons = list(pc[1]) if len(pc) > 1 and isinstance(pc[1], (list, tuple)) else []
    else:
        label = str(getattr(pc, "label", "") or getattr(pc, "sinif", "") or getattr(pc, "klass", "") or pc)
        reasons = list(getattr(pc, "reasons", None) or getattr(pc, "nedenler", None) or [])
    return "dışı" in label.casefold(), [str(r) for r in reasons], True


def _params(an, facts: dict) -> dict:
    """Analiz parametreleri (mühendislik satırı Description'ına kısa, Dayanak'a tam liste). Saat HESAPLANMAZ: ekip girer."""
    c = licenses.counts_from_analysis(an).counts
    from .readiness import is_h_station, station_counts_text
    from .report import unique_stations
    from .analyze import comm_stations, proses_stations
    h = sum(1 for s in proses_stations(an, unique_stations(an)) if is_h_station(s))
    n_comm = len(comm_stations(an, unique_stations(an)))
    from .readiness import analysis_station_counts
    sc = analysis_station_counts(an)                 # rapor 'Mevcut mimari' / envanter 'İstasyon sayıları' ile TEK kaynak
    os_total = sum(sc.get(k) or 0 for k in ("es", "server", "standby", "single", "client"))
    sc_txt = station_counts_text({k: v for k, v in sc.items() if k not in ("h_os_pc", "ph")})
    ph_txt = f" + Process Historian {sc['ph']}" if sc.get("ph") else ""
    nonstd, reasons, known = _project_class(an)
    sis, n_fb = facts.get("sis_n", 0), facts["custom_n"]   # fb_sets: tekil, çakışmasız (custom FB + SIS FB = listedeki toplam)
    return {
        "as": (f"{facts['as_n']} AS" + (f" ({h} H)" if h else "")
               + (f"; haberleşme için {n_comm} station" if n_comm else "")) if facts["as_n"] else "",
        "os": (f"{os_total} PC ({sc_txt}){ph_txt}") if os_total else "",
        "ver": f"{_family_label(an)} → V10.0 SP2" if an.pcs7_family else "",
        "sinif": ("proje sınıfı: " + ("Standart dışı" if nonstd else "Standart")) if known else "",
        "sinif_neden": f"{'; '.join(reasons[:3])}" if known and nonstd and reasons else "",
        "custom": ", ".join(x for x in ((f"custom FB {n_fb}" if n_fb > 0 else ""), (f"SIS FB {sis}" if sis else "")) if x),
        "klasor": "; ".join(x for x in (
            f"değişecek klasör {facts['apl_n']}" if facts.get("apl_n") else "",
            (f"Basis / diğer library (APL dışı) {facts['diger_n']} klasör" if facts.get("diger_n") else "")) if x)
        if "apl_n" in facts else (f"değişecek klasör {facts['klasor_n']}" if facts["klasor_n"] else ""),
        "etk_as": f"etkilenen AS {facts['klasor_n']}" if facts["klasor_n"] else "",
        "opc_os": f"OPC: {sum(1 for o in an.os_projects if o.opc)} OS" if any(o.opc for o in an.os_projects) else "",
        "os_n": f"{facts['os_n']} OS" if facts["os_n"] else "",
    }


# satır bazında Description'a eklenecek parametre anahtarları (kısa tut: tek hücre)
# Dayanak notunda yalnız kendi başına açıklayıcı olmayan parametreler etiketlenir (diğerleri '3 AS', 'custom FB 5' gibi zaten okunur)
PARAM_LABELS = {"ver": "Sürüm", "sinif_neden": "Proje sınıfı nedeni"}
_ROW_PARAMS = {"pc_kurulum": ("os", "pc_ister"), "proje_upgrade": ("as", "os", "ver", "sinif", "custom"),
               "blok_degisim": ("klasor", "custom"), "opc_konfig": ("opc_os",), "sinyal_testi": ("etk_as",),
               "devreye_alma": ("as", "os", "pencere"), "user_management": ("os_n",), "refakat": ("saha",)}


def _technical(an, facts: dict, customer: str) -> Technical:
    fam = _family_label(an)
    sub = {"musteri": customer, "mevcut": f"PCS 7 {fam}" if fam else "PCS 7", "yedek_tarihi": facts.get("backup_date", ""),
           "opc_adet": facts.get("opc_adet", ""), "haberlesme_not": facts.get("yeni_haberlesme_not", "")}
    t = _texts().get("technical", {})

    def pick(key):
        return [x["text"].format(**sub) for x in t.get(key, []) if facts.get(x.get("when", "always"))]
    return Technical(pick("siemens"), pick("customer"), pick("out_of_scope"))


def build_draft(an, settings: dict | None = None, customer: str | None = None, isterler=None) -> PricingDraft:
    """isterler: `isterler.Isterler` (yoksa `an.isterler`); cevap boşsa davranış formsuz çalışmayla aynıdır."""
    from .isterler import Isterler, diff_items, drop_answered
    from .readiness import finding_status
    ist = isterler if isterler is not None else getattr(an, "isterler", None)
    ist = ist if isinstance(ist, Isterler) else Isterler()
    st = dict(settings or {})
    if ist.get("lisans_modu"):
        st["fiyatlama_lisans_modu"] = ist.get("lisans_modu")
    if ist.get("lisans_teslim"):
        st["fiyatlama_teslim"] = ist.get("lisans_teslim")
    cust = (customer or ist.get("musteri_adi") or st.get("customer") or "").strip() or "Müşteri"
    confirm: list[tuple[str, str]] = []
    inotes: list[tuple[str, str]] = []
    products = _products(an, st, confirm, ist, inotes)
    facts = _facts(an, any(p.group.startswith("Lisans upgrade") for p in products), ist)
    facts["no_hw_change"] = not (any(p.group in (GROUP_HW, GROUP_HW_SUCC) for p in products)
                                 or any(k.startswith("Halef (") for k, _v in inotes))     # saha / ağ halefi Dayanak'ta
    po_notes = []
    po = _po_needs(an)
    if "as" in po:
        po_notes.append(f"AS RT PO: {po['as'][0]}")
    for n in po.get("os", []):
        po_notes.append(f"OS PO: {n}")
    if po_notes and not any(p.kind == "PO paketi" for p in products):
        confirm.append(("PO paketleri", "PO sayıları Dayanak'ta (bilgi). Upgrade modunda mevcut PO lisansları sürümsüzdür, PO paketi "
                                        "satırı yazılmadı; PO artışı / ek kurulum varsa paket seçimini ekip yapar."))
    eng = _engineering(an, facts, st, confirm, ist)
    tech = _technical(an, facts, cust)
    if not ist.is_empty:
        for fid, _key, _name, txt in _OPTION_ITEMS:
            if ist.as_option(fid):          # 'Opsiyon olarak': Teknik maddesi opsiyonel
                tech.siemens.append(f"{_name} opsiyonel olarak teklif edilmiştir.")
            elif ist.yes(fid):
                tech.siemens.append(txt)
        if ist.yes("web_server") and ist.target_web_clients():
            tech.siemens.append(f"Web client adedi: {ist.target_web_clients()}.")
        if ist.get("service_protect_yil"):
            tech.siemens.append(f"Service Protect {ist.get('service_protect_yil')} yıl süreyle teklif kapsamındadır.")
    # 'halef belirlenemedi' donanım satırları ürün listesinde (MLFB'siz) kalır; aynı kalem Kapsam Dışı'na yazılmaz (çelişki)
    if facts["os_n"] or facts["as_n"]:
        confirm.append(("PC yenileme", "Yenilenecek PC sayısı ve kapsamı (OS / ES) müşteriden teyit edilmeli; PC satırı eklenmedi."))
    if any(p.group.startswith("Lisans upgrade") for p in products):
        confirm.append(("Lisans: upgrade paketi / tam lisans", "Upgrade paketleri yazıldı. Mevcut lisans seri numaraları teyit "
                        "edilemezse tam lisans gerekir (Engineering, OS RT PO, Client, Server Redundancy, F-Systems, Safety "
                        "Matrix vb.); sipariş öncesi License Information / ALM ile doğrula."))
    other: list[tuple[str, str, str, int | None, str]] = []
    if any("Modbus TCP / Siemens add-on" in b.features for b in an.as_folders):
        other.append(("Diğer", "Siemens", "Modbus TCP / Siemens add-on lisans kalemi: ekip seçer",
                      None, "Block klasöründe Modbus TCP / Siemens add-on block'ları var; lisans durumu backup'tan okunamaz "
                            + ", ".join(_fids(an, "LIB_MODBUS_TCP"))))
        confirm.append(("Add-on lisansı", "Modbus TCP / Siemens add-on lisans durumunu müşteriden teyit et."))
    third = _third_party(an)
    if third:
        other.extend(third)
        confirm.append(("3rd party ürünler", "3rd party ürünlerin (GSD cihazı / OPC server) V10.0 SP2 uyumluluğunu ve güncel "
                                             "sürümünü müşteri, ürün üreticisinden teyit etsin."))
    try:
        downtime = _downtime(an, ist)
    except Exception as e:      # noqa: BLE001 - yardımcı hesap taslağı düşürmez; Dayanak'a not
        downtime = []
        info_dt = f"Downtime tablosu hesaplanamadı ({type(e).__name__}); satır yazılmadı"
    else:
        info_dt = ""
    risks = []
    for f in an.findings:
        s = finding_status(f)
        if s in ("BLOCKER", "RİSK") and f.verified and f.fid:
            first = re.split(r"(?<=[.!?])\s", f.detail.strip(), maxsplit=1)[0]
            risks.append((f.fid, f.title, s, f.scope, first[:240]))
    info = [t for t in (_redconnect_info(an), info_dt) if t]
    n_stby = _backup_standby(an)
    if n_stby and str(st.get("fiyatlama_lisans_modu") or "upgrade").strip().lower() != "tam":
        info.append(f"Redundant OS server: {n_stby} standby — OS Server upgrade paketi adedi server + standby PC sayısıdır "
                    "(katalog s. 16/5); Server Redundancy lisansı upgrade modunda ayrıca yazılmaz")
    if not ist.is_empty:
        confirm = drop_answered(ist, confirm)                    # ister formunda cevaplanan konular teyitten düşer
        confirm += [x for x in diff_items(an, ist) if x not in confirm]
    d = PricingDraft(cust, products, eng, tech, confirm, risks, other, po_notes, info, inotes, downtime=downtime)
    try:
        from .offer import extra_sheets
        d.extra = extra_sheets.collect(an, d, ist)
        d.confirm += [("SIDSI / Lisans sayfası", n) for n in getattr(d.extra, "notes", []) if ("SIDSI / Lisans sayfası", n) not in d.confirm]
    except Exception as e:      # noqa: BLE001 - kullanıcı sayfası verisi taslağı düşürmez; Dayanak'a not
        d.info_notes.append(f"SIDSI / Lisans sayfası verisi hazırlanamadı ({type(e).__name__}); sayfalar doldurulmadı")
    return d


# ---------------------------------------------------------------------------
# Şablonsuz taslak (xlsx.py)
# ---------------------------------------------------------------------------
def _basis_rows(d: PricingDraft) -> list[list]:
    rows = [["Ürün", f"{p.mlfb or '-'} · {p.desc}", p.reason, ", ".join(p.finding_ids)] for p in d.products]
    rows += [["Mühendislik", f"{e.type}: {e.desc}", "; ".join(x for x in (e.basis, e.note) if x) or "-",
              ", ".join(e.finding_ids)] for e in d.engineering]
    rows += [["Downtime", f"{e.type}: {e.desc}", "; ".join(x for x in (e.basis, e.note) if x) or "-",
              ", ".join(e.finding_ids)] for e in d.downtime]
    rows += [["Diğer Maliyetler", f"{t} / {p}: {x}", why, ""] for t, p, x, _q, why in d.other_costs]
    has_po = any(p.kind == "PO paketi" for p in d.products)
    rows += [["PO sayısı", n, "backup'tan okunan sayı; PO paketi satırları bu sayıdan (bkz. 'PO paketleri')" if has_po
              else "backup'tan okunan sayı (bilgi; upgrade modunda PO paketi yazılmaz)", ""] for n in d.po_notes]
    rows += [["Bilgi", n, "ürün listesine eklenmedi; ekip IPC spec'ine göre doldurur" if "IPC spec" in n
              else "ürün listesine eklenmedi (bilgi)", ""] for n in d.info_notes]
    rows += [["Müşteri isteri", k, v, ""] for k, v in d.ister_notes]
    return rows


def _basis_sheets(wb, d: PricingDraft, extra: list[tuple[str, str]] | None = None) -> None:
    wb.add("Dayanak", ["Bölüm", "Kalem", "Neden / dayanak", "Finding ID"], _basis_rows(d), widths=[14, 60, 70, 18])
    risk = [[fid, title, status, scope, detail] for fid, title, status, scope, detail in d.risk_inputs]
    wb.add("Risk girdileri", ["Finding ID", "Konu", "Durum", "Kapsam", "Bulgu"], risk, widths=[10, 34, 10, 20, 90])
    from . import confirm as _cf                      # rapor / envanter ile aynı birleştirme + aksiyon sahibi (Müşteri / Siemens / Ekip)
    items = _cf.consolidate(list(d.confirm) + list(extra or []))
    wb.add("Teyit", ["Sorumlu", "Konu", "Aksiyon"], [[i.owner or _cf.owner_of(i), i.topic, i.action] for i in items], widths=[12, 40, 100])


def _group_heads(products: list[Product]) -> list[str]:
    """'Item Group' hücre değerleri: grup yalnız grubun ilk satırında, devam satırlarında boş."""
    out, prev = [], None
    for p in products:
        out.append(p.group if p.group != prev else "")
        prev = p.group
    return out


def _project_rows(d: PricingDraft) -> list[list]:
    rows = [["DI CS Project Team", DRAFT_NOTE], ["Project", f": {d.customer}"], ["SD or STR", ": "],
            ["Position", "Item Group Number 1", "Product Description", "MLFB", "Qty", "Unit", "Exwork", "Delivery Time",
             "Order Code", "Status 1", "Status 2", "Status 3"]]
    for i, (p, g) in enumerate(zip(d.products, _group_heads(d.products))):
        rows.append([(i + 1) * 10, g, p.desc, p.mlfb, p.qty if p.qty is not None else "", UNIT if p.qty is not None else ""])
    return rows


CSV_COLS = 15
CSV_HEADER = ["Position", "Item Group Number 1", "Product Description", "MLFB", "Qty", "Unit", "Exwork", "Delivery Time",
              "Order Code", "Status 1", "Status 2", "Status 3"]


def write_project_csv(d: PricingDraft, out_path: Path) -> Path:
    """`teklif_proje.csv`: Proje sayfasının CSV dışa aktarımı biçimi (Excel CSV kuralları): ';' ayraç, UTF-8 BOM, CRLF, 15 sütun.
    Satır 1 'DI CS Project Team', 2 'Project', 3 'SD or STR', 4 başlık, sonra ürün kalemleri (Position 0010, 0020 ...;
    Unit boşsa 'Piece(s)'). Fiyat / Exwork / Delivery Time boş."""
    import csv

    def pad(cells: list) -> list:
        return (list(cells) + [""] * CSV_COLS)[:CSV_COLS]
    rows = [pad(["DI CS Project Team"]), pad(["Project ", f": {d.customer}"]), pad(["SD or STR ", ": "]), pad(CSV_HEADER)]
    for i, (p, g) in enumerate(zip(d.products, _group_heads(d.products))):
        rows.append(pad([f"{(i + 1) * 10:04d}", g, p.desc, p.mlfb, p.qty if p.qty is not None else "", UNIT]))
    out_path = Path(out_path)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f, delimiter=";", lineterminator="\r\n").writerows(rows)
    return out_path


def _write_workbook(wb, path: Path) -> Path:
    return wb.save(path)


def write_draft(d: PricingDraft, out_path: Path, extra_confirm: list[tuple[str, str]] | None = None) -> Path:
    """Şablonsuz taslak: YALNIZ şablondaki sayfa adları / başlıklarıyla (Ürün Listesi - Fiyatlama, Mühendislik, Diğer Maliyetler,
    Teknik Açıklamalar, Proje). Dayanak / Teyit sayfası YOK: `write_basis` ile ayrı dosya (teklif_dayanak.xlsx).
    `extra_confirm` yalnız imza uyumu için; taslağa yazılmaz."""
    from .xlsx import Workbook
    wb = Workbook()
    wb.add("Ürün Listesi - Fiyatlama", ["Poz.", "MLFB", "Adet", "Ürün Açıklaması"],
           [[f"{(i + 1) * 10:04d}", p.mlfb, p.qty if p.qty is not None else "", p.desc] for i, p in enumerate(d.products)],
           widths=[8, 24, 8, 80])
    eng_rows = [[f"{(i + 1) * 10:04d}", e.type, e.hours if e.hours is not None else "", e.desc] for i, e in enumerate(d.engineering)]
    if d.downtime:          # 'Downtime' tablosu aynı sayfada, ana tablodan sonra (saat yok; Hours boş)
        eng_rows += [[], ["Downtime"], ["Position", "Type", "Hours", "Description"]]
        eng_rows += [[f"{(i + 1) * 10:04d}", e.type, e.hours if e.hours is not None else "", e.desc] for i, e in enumerate(d.downtime)]
    wb.add("Mühendislik", ["Position", "Type", "Hours", "Description"], eng_rows, widths=[10, 16, 8, 60])
    n = max(len(d.technical.siemens), len(d.technical.customer), len(d.technical.out_of_scope))

    def g(lst, i):
        return lst[i] if i < len(lst) else ""
    wb.add("Teknik Açıklamalar", ["Sıra No", "Siemens'in Gerçekleştireceği İşlemler", "Müşterinin Gerçekleştireceği İşlemler",
                                 "Kapsam Dışı Faaliyetler"],
           [[i + 1, g(d.technical.siemens, i), g(d.technical.customer, i), g(d.technical.out_of_scope, i)] for i in range(n)],
           widths=[8, 70, 70, 70])
    wb.add("Diğer Maliyetler", ["Position", "Type", "Provider", "Text", "Qty", "Unit Cost", "Cost"],
           [[f"{(i + 1) * 10:04d}", t, p, x, q if q is not None else "", "", ""] for i, (t, p, x, q, _w) in enumerate(d.other_costs)],
           widths=[10, 10, 20, 70, 6, 10, 10])
    wb.add_sheet("Proje", _project_rows(d), header_rows={3}, freeze=4, widths=[10, 28, 70, 22, 8, 10, 10, 14, 12, 10, 10, 10])
    return _write_workbook(wb, Path(out_path))


def write_basis(d: PricingDraft, out_path: Path, extra: list[tuple[str, str]] | None = None) -> Path:
    from .xlsx import Workbook
    wb = Workbook()
    _basis_sheets(wb, d, extra)
    return _write_workbook(wb, Path(out_path))


# ---------------------------------------------------------------------------
# Şablon doldurma: sheet XML üzerinde yalnız hedef hücreler (ElementTree yok: ad alanı önekleri bozulmasın)
# ---------------------------------------------------------------------------
class TemplateError(ValueError):
    pass


_ROW_RE = re.compile(r"<row\b([^>]*?)(?:/>|>(.*?)</row>)", re.S)
_CELL_RE = re.compile(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", re.S)
_ATTR_RE = re.compile(r"([\w:]+)=\"([^\"]*)\"")
_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _ci(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _cl(n: int) -> str:
    """Sütun numarası (1 = A) -> harf."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", unescape(s or "")).casefold().strip()


class _Cell:
    __slots__ = ("col", "n", "attrs", "inner", "raw")

    def __init__(self, attrs: str, inner: str, raw: str):
        a = dict(_ATTR_RE.findall(attrs))
        m = re.fullmatch(r"([A-Z]+)(\d+)", a.get("r", ""))
        if not m:
            raise TemplateError("hücre adresi okunamadı")
        self.col, self.n = m.group(1), int(m.group(2))
        self.attrs, self.inner, self.raw = attrs, inner, raw


class _Row:
    def __init__(self, raw: str, attrs: str, body: str):
        self.raw, self.attrs, self.body = raw, attrs, body
        m = re.search(r"\br=\"(\d+)\"", attrs)
        if not m:
            raise TemplateError("satır numarası okunamadı")
        self.n = int(m.group(1))
        self._cells: list[_Cell] | None = None
        self.dirty = False

    @property
    def cells(self) -> list[_Cell]:
        if self._cells is None:
            cells, pos = [], 0
            for m in _CELL_RE.finditer(self.body):
                if m.start() != pos:
                    raise TemplateError("hücre yapısı okunamadı")
                cells.append(_Cell(m.group(1), m.group(2) or "", m.group(0)))
                pos = m.end()
            if pos != len(self.body):
                raise TemplateError("hücre yapısı okunamadı")
            self._cells = cells
        return self._cells

    def render(self) -> str:
        if not self.dirty:
            return self.raw
        attrs = re.sub(r"\sspans=\"[^\"]*\"", "", self.attrs)
        return f"<row{attrs}>" + "".join(c.raw for c in self.cells) + "</row>"


class _Sheet:
    def __init__(self, xml: str, sst: list[str]):
        self.sst = sst
        m = re.search(r"<sheetData\s*/>", xml)
        if m:
            self.pre, self.post, inner = xml[:m.start()] + "<sheetData>", "</sheetData>" + xml[m.end():], ""
        else:
            m = re.search(r"<sheetData>(.*)</sheetData>", xml, re.S)
            if not m:
                raise TemplateError("sheetData bulunamadı")
            self.pre, self.post, inner = xml[:m.start(1)], xml[m.end(1):], m.group(1)
        rows, pos = [], 0
        for r in _ROW_RE.finditer(inner):
            if r.start() != pos:
                raise TemplateError("satır yapısı okunamadı")
            rows.append(_Row(r.group(0), r.group(1), r.group(2) or ""))
            pos = r.end()
        if pos != len(inner):
            raise TemplateError("satır yapısı okunamadı")
        self.rows = rows
        self.dirty = False

    # -- okuma
    def row(self, n: int) -> _Row | None:
        return next((r for r in self.rows if r.n == n), None)

    @property
    def last_row(self) -> int:
        return max([r.n for r in self.rows] + [0])

    def cell(self, col: str, n: int) -> _Cell | None:
        r = self.row(n)
        return next((c for c in r.cells if c.col == col), None) if r else None

    def text(self, c: _Cell | None) -> str:
        if c is None:
            return ""
        t = dict(_ATTR_RE.findall(c.attrs)).get("t", "")
        if t == "inlineStr":
            return unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", c.inner)))
        v = re.search(r"<v>([^<]*)</v>", c.inner)
        if not v:
            return ""
        if t == "s":
            try:
                return self.sst[int(v.group(1))]
            except (ValueError, IndexError):
                return ""
        return unescape(v.group(1))

    @staticmethod
    def has_formula(c: _Cell | None) -> bool:
        return c is not None and "<f" in c.inner

    def is_empty(self, col: str, n: int) -> bool:
        c = self.cell(col, n)
        return c is None or (not self.has_formula(c) and not self.text(c).strip())

    def row_texts(self, n: int) -> dict[str, str]:
        r = self.row(n)
        return {c.col: self.text(c) for c in r.cells} if r else {}

    # -- yazma (formül hücresi asla ezilmez)
    def put(self, col: str, n: int, value) -> bool:
        """value: str / int / float / None (None = hücreyi boşalt, stil kalır). Formül varsa yazmaz (False)."""
        old = self.cell(col, n)
        if self.has_formula(old):
            return False
        r = self.row(n)
        if r is None:
            r = _Row(f'<row r="{n}"></row>', f' r="{n}"', "")
            r._cells = []
            pos = next((i for i, x in enumerate(self.rows) if x.n > n), len(self.rows))
            self.rows.insert(pos, r)
        s = ""
        if old is not None:
            sm = re.search(r"\bs=\"(\d+)\"", old.attrs)
            s = f' s="{sm.group(1)}"' if sm else ""
        ref = f"{col}{n}"
        if value is None or value == "":
            raw = f'<c r="{ref}"{s}/>'
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            raw = f'<c r="{ref}"{s}><v>{value}</v></c>'
        else:
            raw = (f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">'
                   f'{escape(_BAD_XML.sub("", str(value))[:32000])}</t></is></c>')
        m = _CELL_RE.fullmatch(raw)
        new = _Cell(m.group(1), m.group(2) or "", raw)
        cells = r.cells
        if old is not None:
            cells[cells.index(old)] = new
        else:
            pos = next((i for i, c in enumerate(cells) if _ci(c.col) > _ci(col)), len(cells))
            cells.insert(pos, new)
        r.dirty = True
        self.dirty = True
        return True

    def xml(self) -> str:
        return self.pre + "".join(r.render() for r in self.rows) + self.post


class _Book:
    def __init__(self, z: zipfile.ZipFile):
        self.z = z
        try:
            self.wb = z.read("xl/workbook.xml").decode("utf-8")
            rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        except KeyError as e:
            raise TemplateError(f"xlsx yapısı okunamadı ({e})") from e
        targets = {}
        for m in re.finditer(r"<Relationship\b([^>]*?)/?>", rels):
            a = dict(_ATTR_RE.findall(m.group(1)))
            if "Id" in a and "Target" in a:
                targets[a["Id"]] = a["Target"]
        self.sheets: list[dict] = []
        for m in re.finditer(r"<sheet\b([^>]*?)/?>", self.wb):
            a = dict(_ATTR_RE.findall(m.group(1)))
            t = targets.get(a.get("r:id", ""), "")
            if not t:
                continue
            path = t.lstrip("/") if t.startswith("/") else "xl/" + t
            self.sheets.append({"name": unescape(a.get("name", "")), "path": path,
                                "hidden": a.get("state", "") in ("hidden", "veryHidden")})
        self.sst: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            x = z.read("xl/sharedStrings.xml").decode("utf-8")
            for si in re.findall(r"<si\b[^>]*>(.*?)</si>", x, re.S):
                si = re.sub(r"<rPh\b.*?</rPh>", "", si, flags=re.S)
                self.sst.append(unescape("".join(re.findall(r"<t[^>]*>([^<]*)</t>", si))))
        self.loaded: dict[str, _Sheet] = {}

    def find(self, *needles: str, hidden_ok: bool = False) -> dict | None:
        for s in self.sheets:
            if _norm(s["name"]) in FORBIDDEN_SHEETS or (s["hidden"] and not hidden_ok):
                continue
            if any(n in _norm(s["name"]) for n in needles):
                return s
        return None

    def named(self, name: str) -> dict | None:
        for s in self.sheets:
            if _norm(s["name"]) == _norm(name) and _norm(s["name"]) not in FORBIDDEN_SHEETS and not s["hidden"]:
                return s
        return None

    def sheet(self, entry: dict) -> _Sheet:
        if entry["path"] not in self.loaded:
            self.loaded[entry["path"]] = _Sheet(self.z.read(entry["path"]).decode("utf-8"), self.sst)
        return self.loaded[entry["path"]]


@dataclass
class FillResult:
    out: Path
    warnings: list[str] = field(default_factory=list)
    written: dict = field(default_factory=dict)
    leftover: list[str] = field(default_factory=list)


_FREF = re.compile(r"(?:'([^']+)'|([^\W\d][\w ]*))!\$?([A-Z]{1,3})\$?(\d+)")


def _formula_ref(sh: _Sheet, c: _Cell | None) -> tuple[str, str, int] | None:
    """`=IF(Proje!D5<>0,Proje!D5,"")` veya `=Proje!G5` -> ('Proje', 'D', 5); başka biçim / paylaşımlı formül -> None."""
    if c is None:
        return None
    f = re.search(r"<f(?:\s[^>]*)?>(.*?)</f>", c.inner, re.S)
    if not f:
        return None
    text = unescape(f.group(1)).replace(" ", "")
    refs = {(m.group(1) or m.group(2), m.group(3), int(m.group(4))) for m in _FREF.finditer(text)}
    if len(refs) != 1:
        return None
    pat = _FREF.sub("R", text).lstrip("=")
    if pat not in ("R", 'IF(R<>0,R,"")'):
        return None
    return next(iter(refs))


def _header(sh: _Sheet, wanted: dict[str, tuple[str, ...]], max_row: int = 12, min_row: int = 1) -> tuple[int, dict[str, str]] | None:
    """Başlık satırını metinden bul: wanted = {anahtar: (tam eşleşme / ön ek ...)}. İlk 'anahtar' zorunlu sayılır.
    Arama aralığı min_row..max_row (varsayılan: sayfa başı)."""
    for r in sh.rows:
        if r.n > max_row:
            break
        if r.n < min_row:
            continue
        cols: dict[str, str] = {}
        for c in r.cells:
            t = _norm(sh.text(c))
            if not t:
                continue
            for key, pats in wanted.items():
                if key not in cols and any(t == p or t.startswith(p) for p in pats):
                    cols[key] = c.col
        first = next(iter(wanted))
        if first in cols and len(cols) >= 2:
            return r.n, cols
    return None


_TOTAL_COLS = frozenset("ABCDE")        # 'Total' / 'Downtime' etiketinin arandığı sütunlar


class _Fill:
    def __init__(self, d: PricingDraft, book: _Book, res: FillResult):
        self.d, self.b, self.res = d, book, res

    def warn(self, msg: str) -> None:
        self.res.warnings.append(msg)

    # ---- ürünler
    def products(self) -> None:
        ent = self.b.find("ürün listesi", "urun listesi", "parts list")
        if not ent:
            self.warn("Şablonda 'Ürün Listesi' sayfası bulunamadı: ürünler yazılmadı.")
            self.res.leftover += [f"{p.mlfb or '-'} · {p.desc}" for p in self.d.products]
            return
        ps = self.b.sheet(ent)
        cand = [r.n for r in ps.rows if r.n >= 2 and (not ps.is_empty("A", r.n) or ps.has_formula(ps.cell("A", r.n)))]
        proj, pcols, hdr_row = None, {}, 0
        probe = next((n for n in cand if ps.has_formula(ps.cell("B", n))), None)
        mode = "direct"
        if probe is not None:
            ref = _formula_ref(ps, ps.cell("B", probe))
            tgt = self.b.named(ref[0]) if ref else None
            if not tgt:
                self.warn("Ürün Listesi B sütunu formül ama başka sayfaya bağlantısı çözülemedi: ürünler yazılmadı.")
                self.res.leftover += [f"{p.mlfb or '-'} · {p.desc}" for p in self.d.products]
                return
            proj = self.b.sheet(tgt)
            self.proj_entry = tgt            # sayfa adı formülden çözülür ('Proje' / '3' ...); sabit varsayılmaz
            h = _header(proj, {"mlfb": ("mlfb",), "qty": ("qty", "adet", "miktar"),
                               "desc": ("product description", "description", "ürün açıklaması", "açıklama"),
                               "group": ("item group",), "unit": ("unit", "birim")})
            if not h:
                self.warn(f"'{tgt['name']}' sayfasında başlık satırı (MLFB / Qty) bulunamadı: ürünler yazılmadı.")
                self.res.leftover += [f"{p.mlfb or '-'} · {p.desc}" for p in self.d.products]
                return
            hdr_row, pcols = h
            mode = "proje"
        todo = list(self.d.products)
        written = 0
        prev_group = None
        if mode == "proje":
            self._warn_team_cols(proj, hdr_row)
        for n in cand:
            if not todo:
                break
            if not ps.is_empty("D", n) and not ps.has_formula(ps.cell("D", n)):
                continue
            if ps.has_formula(ps.cell("D", n)):
                d_ok = False
            else:
                d_ok = True
            p = todo[0]
            if mode == "direct":
                if not (ps.is_empty("B", n) and ps.is_empty("C", n) and d_ok):
                    continue
                ps.put("B", n, p.mlfb or None)
                if p.qty is not None:
                    ps.put("C", n, p.qty)
                ps.put("D", n, p.desc)
            else:
                rb, rc = _formula_ref(ps, ps.cell("B", n)), _formula_ref(ps, ps.cell("C", n))
                if not rb or not rc or rb[2] != rc[2] or rb[0] != rc[0] or rb[1] != pcols["mlfb"] or rc[1] != pcols["qty"] \
                        or rb[2] <= hdr_row:
                    continue
                pn = rb[2]
                if not (proj.is_empty(pcols["mlfb"], pn) and proj.is_empty(pcols["qty"], pn)
                        and (("desc" not in pcols) or proj.is_empty(pcols["desc"], pn))) or not d_ok:
                    continue
                if p.mlfb:
                    proj.put(pcols["mlfb"], pn, p.mlfb)
                if p.qty is not None:
                    proj.put(pcols["qty"], pn, p.qty)
                    if "unit" in pcols and proj.is_empty(pcols["unit"], pn):     # şablondaki dolu birim korunur
                        proj.put(pcols["unit"], pn, UNIT)
                if "desc" in pcols:
                    proj.put(pcols["desc"], pn, p.desc)
                if "group" in pcols and p.group and p.group != prev_group:       # grup yalnız grubun ilk satırında
                    proj.put(pcols["group"], pn, p.group)
                ps.put("D", n, p.desc)
            prev_group = p.group
            todo.pop(0)
            written += 1
        self.res.written["ürün"] = written
        if todo:
            self.warn(f"Ürün Listesi'nde {len(todo)} ürün için boş satır kalmadı: Dayanak dosyasında listelendi.")
            self.res.leftover += [f"{p.mlfb or '-'} · {p.desc}" for p in todo]
        if mode == "proje":
            self.warn_ref(ps)

    def warn_ref(self, _ps) -> None:
        pass

    _TEAM_COLS = {"faz": "Faz", "sevk durumu": "Sevk Durumu", "status 1": "Status 1", "status 2": "Status 2", "status 3": "Status 3"}

    def _warn_team_cols(self, proj: _Sheet, hdr_row: int) -> None:
        """R13 tipi Proje başlığı (Faz / Sevk Durumu / Status 1..3): bu sütunlara asla yazılmaz (yalnız MLFB / Qty / Description /
        Item Group / Unit sütunları yazılır); Faz / Sevk sütunu varsa bir kez uyarı."""
        found = {self._TEAM_COLS[_norm(t)] for t in proj.row_texts(hdr_row).values() if _norm(t) in self._TEAM_COLS}
        if found & {"Faz", "Sevk Durumu"}:
            self.warn("Faz / Sevk Durumu / Status sütunları ekip doldurur: bu sütunlara yazılmadı.")

    # ---- mühendislik
    def engineering(self) -> None:
        ent = self.b.find("mühendislik", "muhendislik")
        if not ent:
            self.warn("Şablonda 'Mühendislik' sayfası bulunamadı: aktiviteler yazılmadı.")
            self.res.leftover += [f"{e.type}: {e.desc}" for e in self.d.engineering]
            return
        sh = self.b.sheet(ent)
        h = _header(sh, {"type": ("type",), "hours": ("hours",), "desc": ("description", "text", "açıklama"),
                         "loc": ("location", "lokasyon"), "rate": ("hourly price",)}, 3)
        cols = h[1] if h else {}
        ct, ch, cd = cols.get("type", "B"), cols.get("hours", "C"), cols.get("desc", "D")
        limit = 11
        total_row = 0
        for r in sh.rows:
            if r.n >= 2 and any(_norm(t).startswith("total") for col, t in sh.row_texts(r.n).items() if col in _TOTAL_COLS):
                limit = r.n - 1
                total_row = r.n
                break

        def num0(s: str) -> bool:
            try:
                return float(s) == 0
            except ValueError:
                return not s.strip()

        def free_in(c3: tuple[str, str, str], n: int) -> bool:
            if any(sh.has_formula(sh.cell(c, n)) for c in c3):
                return False
            return num0(sh.text(sh.cell(c3[1], n)))

        def clear_unused(c3, rows_left) -> None:     # kullanılmayan varsayılan satırlar: örnek metin / kişi adı temizlenir
            for n in rows_left:
                if not sh.is_empty(c3[2], n) or not sh.is_empty(c3[0], n) or sh.text(sh.cell(c3[1], n)).strip():
                    sh.put(c3[2], n, None)
                    sh.put(c3[0], n, "Other Type")
                    sh.put(c3[1], n, None)
        # not sütunu: açıklama sütunundan sağda, başlığı boş, formülsüz, 'Hourly Price' etiketinden solda ilk sütun.
        # Etiket yoksa yalnız hemen yandaki sütun (eski düzen: E). Başlıklı sütuna (Location, Not ...) not yazılmaz.
        note_col = None
        dci, rate = _ci(cd), (_ci(cols["rate"]) if "rate" in cols else 0)
        hdr_texts = sh.row_texts(h[0]) if h else {}
        for ci in range(dci + 1, rate if rate > dci else dci + 2):
            col = _cl(ci)
            if hdr_texts.get(col, "").strip() or any(sh.has_formula(sh.cell(col, n)) for n in range(1, limit + 1)):
                continue
            note_col = col
            break
        loc_col = cols.get("loc")
        rows = [n for n in range(2, limit + 1) if free_in((ct, ch, cd), n)]
        todo = list(self.d.engineering)
        used = 0
        warned_note = False
        for n in rows:
            if not todo:
                break
            e = todo.pop(0)
            desc = e.desc
            if e.location:
                if loc_col and sh.is_empty(loc_col, n):
                    sh.put(loc_col, n, e.location)
                else:
                    desc = f"{e.location} — {desc}"
            sh.put(ct, n, e.type)
            sh.put(ch, n, e.hours)           # None = boş (şablon varsayılanı 0 temizlenir)
            sh.put(cd, n, desc)
            if e.tip:
                if note_col is None:
                    if not warned_note:
                        self.warn("Mühendislik sayfasında öneri notu sütunu (başlığı boş sütun) bulunamadı: öneri notları yazılmadı.")
                        warned_note = True
                elif sh.is_empty(note_col, n):               # serbest not sütunu: yalnız boş / formülsüz ise
                    sh.put(note_col, n, e.tip)
            used += 1
        clear_unused((ct, ch, cd), rows[used:])
        self.res.written["mühendislik"] = used
        if todo:
            self.warn(f"Mühendislik tablosunda {len(todo)} aktivite için satır kalmadı: Dayanak dosyasında listelendi.")
            self.res.leftover += [f"{e.type}: {e.desc}" for e in todo]
        if self.d.downtime:
            self._downtime_block(sh, cols, total_row, free_in, clear_unused)

    def _downtime_block(self, sh: _Sheet, main_cols: dict, total_row: int, free_in, clear_unused) -> None:
        """Mühendislik sayfasındaki 'Downtime' tablosu: ana tablonun 'Total' satırından sonra 'Downtime' başlıklı satır, ardından
        Type / Hours başlığı; ikinci 'Total' satırına kadar boş / formülsüz satırlara yazılır. Blok yoksa uyarı + Dayanak."""
        todo = list(self.d.downtime)
        left = [f"Downtime: {e.desc}" for e in todo]
        start = next((r.n for r in sh.rows if r.n > (total_row or 11) and any(
            "downtime" in _norm(t) and not _norm(t).startswith("total")
            for col, t in sh.row_texts(r.n).items() if col in _TOTAL_COLS)), None)
        h = _header(sh, {"type": ("type",), "hours": ("hours",), "desc": ("description", "text", "açıklama")},
                    start + 4, start + 1) if start else None
        if not h:
            self.warn("Mühendislik sayfasında 'Downtime' tablosu bulunamadı: downtime satırları yazılmadı.")
            self.res.leftover += left
            return
        hdr, cols = h
        c3 = (cols.get("type", main_cols.get("type", "B")), cols.get("hours", main_cols.get("hours", "C")),
              cols.get("desc", main_cols.get("desc", "D")))
        end = sh.last_row
        for r in sh.rows:
            if r.n > hdr and any(_norm(t).startswith("total") for col, t in sh.row_texts(r.n).items() if col in _TOTAL_COLS):
                end = r.n - 1
                break
        rows = [n for n in range(hdr + 1, end + 1) if free_in(c3, n)]
        used = 0
        for n in rows:
            if not todo:
                break
            e = todo.pop(0)
            sh.put(c3[0], n, e.type)
            sh.put(c3[1], n, e.hours)
            sh.put(c3[2], n, e.desc)
            used += 1
        clear_unused(c3, rows[used:])
        self.res.written["downtime"] = used
        if todo:
            self.warn(f"Downtime tablosunda {len(todo)} satır için yer kalmadı: Dayanak dosyasında listelendi.")
            self.res.leftover += [f"Downtime: {e.desc}" for e in todo]

    # ---- teknik açıklamalar / teklif kapsamı
    def technical(self) -> None:
        t = self.d.technical
        ent = self.b.find("teknik açıklamalar", "teknik aciklamalar")
        if ent:
            self._technical_cols(ent, t)
            return
        ent = self.b.find("teklif kapsamı", "teklif kapsami")
        if ent:
            items = list(t.siemens) + [f"Müşteri: {x}" for x in t.customer] + [f"Kapsam dışı: {x}" for x in t.out_of_scope]
            sh = self.b.sheet(ent)
            numbered = [r.n for r in sh.rows if r.n >= 2 and not sh.is_empty("A", r.n)]
            rows = [n for n in (numbered or range(2, sh.last_row + 1)) if sh.is_empty("B", n)]
            k = 0
            for n in rows:
                if k >= len(items):
                    break
                sh.put("B", n, items[k])
                if sh.is_empty("A", n):
                    sh.put("A", n, k + 1)
                k += 1
            self.res.written["teknik"] = k
            if k < len(items):
                self.warn(f"'Teklif Kapsamı' sayfasında {len(items) - k} madde için satır kalmadı: Dayanak dosyasında listelendi.")
                self.res.leftover += items[k:]
            return
        self.warn("Şablonda 'Teknik Açıklamalar' / 'Teklif Kapsamı' sayfası bulunamadı: teknik açıklamalar yazılmadı.")
        self.res.leftover += t.siemens + t.customer + t.out_of_scope

    def _technical_cols(self, ent: dict, t: Technical) -> None:
        sh = self.b.sheet(ent)
        h = _header(sh, {"no": ("sıra no", "sira no"), "siemens": ("siemens",), "customer": ("müşteri", "musteri"),
                         "oos": ("kapsam dışı", "kapsam disi")}, 10)
        hdr, cols = h if h else (3, {})
        # müşteri sütunu başlığı firma adıyla da başlayabilir: 'Gerçekleştireceği' içeren ve Siemens olmayan ilk başlık
        if "customer" not in cols:
            for c in sh.row(hdr).cells if sh.row(hdr) else []:
                if "gerçekleştireceği" in _norm(sh.text(c)) and c.col != cols.get("siemens"):
                    cols["customer"] = c.col
                    break
        cs, cc, co = cols.get("siemens", "B"), cols.get("customer", "D"), cols.get("oos")
        lists = [(cs, t.siemens), (cc, t.customer)] + ([(co, t.out_of_scope)] if co else [])
        n_items = max(len(x) for _, x in lists)
        i = 0
        used_cols = [c for c, _ in lists]
        for r in range(hdr + 1, sh.last_row + 1):
            if i >= n_items:
                break
            if not all(sh.is_empty(c, r) for c in used_cols):
                continue
            for c, lst in lists:
                if i < len(lst):
                    sh.put(c, r, lst[i])
            if sh.is_empty(cols.get("no", "A"), r):
                sh.put(cols.get("no", "A"), r, i + 1)
            i += 1
        self.res.written["teknik"] = i
        if i < n_items:
            rest = [x for _, lst in lists for x in lst[i:]]
            self.warn(f"'Teknik Açıklamalar' sayfasında {n_items - i} satır için yer kalmadı: Dayanak dosyasında listelendi.")
            self.res.leftover += rest
        if not co and t.out_of_scope:
            self.warn("Şablonda 'Kapsam Dışı Faaliyetler' sütunu yok: kapsam dışı maddeler Dayanak dosyasında.")
            self.res.leftover += [f"Kapsam dışı: {x}" for x in t.out_of_scope]

    # ---- taslak notu: 'Proje' sayfası üst satırında boş, formülsüz hücre (yoksa Dayanak'a yazılır)
    def draft_note(self) -> None:
        ent = getattr(self, "proj_entry", None) or self.b.named("Proje")
        if ent:
            sh = self.b.sheet(ent)
            if sh.is_empty("B", 1) and sh.put("B", 1, DRAFT_NOTE):
                return
        self.res.warnings.append("Şablonda not hücresi bulunamadı: " + DRAFT_NOTE)

    # ---- Diğer Maliyetler: yalnız B/C/D/E; örnek satırlara ve F/G (maliyet) sütunlarına dokunulmaz
    def other_costs(self) -> None:
        if not self.d.other_costs:
            return
        ent = self.b.find("diğer maliyetler", "diger maliyetler")
        if not ent:
            self.warn("Şablonda 'Diğer Maliyetler' sayfası bulunamadı: lisans teyit satırı yazılmadı.")
            self.res.leftover += [f"{t} / {p}: {x}" for t, p, x, _q, _w in self.d.other_costs]
            return
        sh = self.b.sheet(ent)
        h = _header(sh, {"type": ("type",), "prov": ("provider",), "text": ("text", "açıklama"), "qty": ("qty", "adet")}, 6)
        hdr, cols = h if h else (1, {})
        ct, cp, cx, cq = cols.get("type", "B"), cols.get("prov", "C"), cols.get("text", "D"), cols.get("qty", "E")
        valid = {_norm(x) for x in _types("diger_maliyet_tipleri")}      # Type sütununda veri doğrulaması var
        todo = []
        for oc in self.d.other_costs:
            if _norm(oc[0]) in valid:
                todo.append(oc)
            else:
                self.warn(f"'Diğer Maliyetler' Type değeri listede yok ({oc[0]}): satır yazılmadı.")
                self.res.leftover.append(f"{oc[0]} / {oc[1]}: {oc[2]}")
        k = 0
        for r in range(hdr + 1, sh.last_row + 1):
            if not todo:
                break
            a = _norm(sh.text(sh.cell("A", r)))
            if a.startswith(("total", "toplam")):
                break
            if not all(sh.is_empty(c, r) for c in (ct, cp, cx, cq)):
                continue
            t, p, x, q, _w = todo.pop(0)
            sh.put(ct, r, t)
            sh.put(cp, r, p)
            sh.put(cx, r, x)
            if q is not None:
                sh.put(cq, r, q)
            k += 1
        self.res.written["diğer maliyet"] = k
        if todo:
            self.warn(f"'Diğer Maliyetler' sayfasında {len(todo)} satır için yer kalmadı.")
            self.res.leftover += [f"{t} / {p}: {x}" for t, p, x, _q, _w in todo]

    # ---- Proje Teknik Çalışma (gizli olabilir; gizli kalır)
    def work_steps(self) -> None:
        ent = self.b.find("proje teknik çalışma", "proje teknik calisma", hidden_ok=True)
        if not ent:
            return
        sh = self.b.sheet(ent)
        # 'work' başlığı tam metinle: 'Proje Ekibi Planlanan Saat' ve 'EES ...' sütunları (saat / EES) asla yazılmaz
        # _norm('İş') = 'i̇ş' (casefold birleşik nokta üretir): iki yazım da aranır
        h = _header(sh, {"step": ("iş adımları", "i̇ş adımları", "is adimlari"),
                         "work": ("proje ekibi - yapılacak", "proje ekibi – yapılacak", "proje ekibi-yapılacak"),
                         "who": ("sorumlu",), "ister": ("müşteri isteri", "müşteri i̇steri", "musteri isteri")}, 12)
        if not h:
            return
        hdr, cols = h
        if "work" not in cols or "who" not in cols:
            return
        keys = [x for x in ("step", "ister", "work", "who") if x in cols]
        steps = self.d.work_steps
        k = 0
        for r in range(hdr + 1, sh.last_row + 1):
            if k >= len(steps):
                break
            if not all(sh.is_empty(cols[x], r) for x in keys):
                continue
            a, i, c, d = steps[k]
            sh.put(cols["step"], r, a)
            if "ister" in cols and i:
                sh.put(cols["ister"], r, i)
            sh.put(cols["work"], r, c)
            sh.put(cols["who"], r, d)
            k += 1
        self.res.written["iş adımı"] = k
        if k < len(steps):
            self.warn(f"'Proje Teknik Çalışma' sayfasında {len(steps) - k} iş adımı için satır kalmadı.")

    def check_ref_errors(self) -> None:
        ent = next((s for s in self.b.sheets if _norm(s["name"]) == "teklif" and not s["hidden"]), None)
        if not ent:
            return
        x = self.b.z.read(ent["path"]).decode("utf-8", "replace")
        if re.search(r"<f[^>]*>[^<]*#REF![^<]*</f>", x):
            self.warn("Şablonda #REF! formül var (Teklif sayfası): şablon hatası, düzeltilmedi.")


def _set_full_calc(wb: str) -> str:
    m = re.search(r"<calcPr\b([^>]*?)(/?)>", wb)
    if m:
        attrs = re.sub(r"\sfullCalcOnLoad=\"[^\"]*\"", "", m.group(1))
        return wb[:m.start()] + f'<calcPr{attrs} fullCalcOnLoad="1"{m.group(2)}>' + wb[m.end():]
    tag = '<calcPr fullCalcOnLoad="1"/>'
    for anchor in ("<extLst", "</workbook>"):
        i = wb.find(anchor)
        if i >= 0:
            return wb[:i] + tag + wb[i:]
    return wb


def fill_template(d: PricingDraft, template: Path, out_path: Path) -> FillResult:
    """Boş fiyatlama şablonunu doldurur. Yazılanlar: ürünler (Proje sayfası ya da Ürün Listesi B/C/D; Item Group yalnız grubun
    ilk satırına, Faz / Sevk / Status sütunlarına yazılmaz), Mühendislik B/C/D (Location varsa; sayfadaki 'Downtime' tablosu),
    Teknik Açıklamalar B/D/F (yoksa Teklif Kapsamı B), Diğer Maliyetler B/C/D/E, Proje Teknik Çalışma (iş adımı / müşteri
    isteri / yapılacak işler / sorumlu) ve şablonda VARSA 'SIDSI' ile 'Lisans' sayfaları (`offer.extra_sheets`; `d.extra` None
    ise atlanır). Fiyat sütunlarına, formüllere, gizli sayfalara, FORBIDDEN_SHEETS'e (Fiyatlar, Configurator_EM, Data, PMD Profili,
    Teklif, Sipariş) ve başka sayfalara (ör. 'Sheet1' / 'Sheet2') dokunulmaz; geri kalan tüm zip girdileri byte-byte aynı kalır."""
    template, out_path = Path(template), Path(out_path)
    res = FillResult(out_path)
    try:
        zin = zipfile.ZipFile(template)
    except (OSError, zipfile.BadZipFile) as e:
        raise TemplateError(f"Şablon açılamadı: {e}") from e
    with zin:
        book = _Book(zin)
        f = _Fill(d, book, res)
        steps = [f.products, f.engineering, f.technical, f.other_costs, f.work_steps]
        if d.extra is not None:
            from .offer import extra_sheets
            steps.append(lambda: extra_sheets.fill(book, d.extra, res))
        steps += [f.draft_note, f.check_ref_errors]
        for step in steps:
            step()
        changed = {s_path: sh.xml() for s_path, sh in book.loaded.items() if sh.dirty}
        changed["xl/workbook.xml"] = _set_full_calc(book.wb)
        tmp = out_path.with_name(out_path.name + ".tmp")
        with zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                data = changed[info.filename].encode("utf-8") if info.filename in changed else zin.read(info.filename)
                ni = copy.copy(info)
                zout.writestr(ni, data, compress_type=info.compress_type)
        tmp.replace(out_path)
    return res


# ---------------------------------------------------------------------------
# Çıktılar (cli.run ve `fiyatlama` alt komutu)
# ---------------------------------------------------------------------------
def write_outputs(an, out_dir: Path, settings: dict | None = None, customer: str | None = None,
                  template: Path | None = None, log=print, isterler=None) -> list[Path]:
    """Her zaman TEK teklif dosyası `teklif_taslak.xlsx`: şablon sırası = parametre > ayar `fiyatlama_sablon` > exe / repo
    yanında `Fiyatlama*_v*.xlsx` (en yeni mtime) > şablonsuz taslak. Yanında `teklif_dayanak.xlsx` (Dayanak, Risk girdileri,
    Teyit) ve `teklif_proje.csv` (Proje sayfası biçimi). Şablon hatası taslağı engellemez."""
    st = settings or {}
    out_dir = Path(out_dir)
    d = build_draft(an, st, customer, isterler)
    paths: list[Path] = []
    tpl = Path(template) if template else (Path(st["fiyatlama_sablon"]) if st.get("fiyatlama_sablon") else None)
    extra: list[tuple[str, str]] = []
    filled = False
    if tpl is not None and not tpl.is_file():
        log(f"UYARI: teklif şablonu bulunamadı: {tpl.name}")
        tpl = None
        if not template:                              # ayardaki yol kayıp: exe / repo yanındaki şablona düş
            from . import settings as _settings
            tpl = _settings.find_offer_template(log)
    elif tpl is None:
        from . import settings as _settings
        tpl = _settings.find_offer_template(log)
    if tpl is not None:
        try:
            res = fill_template(d, tpl, out_dir / "teklif_taslak.xlsx")
            filled = True
            paths.append(res.out)
            extra = [("Şablon", w) for w in res.warnings] + [("Şablonda yer bulunamadı", x) for x in res.leftover]
            log(f"Teklif taslağı (şablon doldurulmuş, fiyat yok; şablon: {tpl.name}): {res.out}")
        except (TemplateError, OSError, zipfile.BadZipFile) as e:
            log(f"UYARI: teklif şablonu doldurulamadı ({type(e).__name__}: {e}); taslak şablonsuz yazıldı.")
            extra = [("Şablon", f"doldurulamadı: {e}")]
    if not filled:                                   # şablonsuz taslak: aynı ad
        p = write_draft(d, out_dir / "teklif_taslak.xlsx", extra)
        paths.append(p)
        log(f"Teklif taslağı (şablonsuz, fiyat yok): {p}")
    paths.append(write_basis(d, out_dir / "teklif_dayanak.xlsx", extra))
    try:
        paths.append(write_project_csv(d, out_dir / "teklif_proje.csv"))
    except OSError as e:
        log(f"UYARI: teklif_proje.csv yazılamadı ({type(e).__name__}: {e})")
    return paths


def run_pricing(source: Path, out_dir: Path, template: Path | None, customer: str | None, log=print,
                isterler=None) -> list[Path]:
    """`python -m pcs7_analyzer fiyatlama <backup|zip> --template <xlsx>`: yalnız analiz + fiyatlama çıktıları.
    isterler: müşteri isterleri formu (yol) veya `Isterler`; 'Mevcut lisanslar' sayfası manuel girişe dönüşür."""
    from . import isterler as ister_mod
    from . import settings
    from .analyze import ManualInputs, analyze_source
    from .source import open_source
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ist = ister_mod.load_optional(isterler)
    manual = ister_mod.merge_manual(ist.to_manual(), None) if ist is not None else ManualInputs()
    with open_source(Path(source), log) as src:
        src.label = str(src.label).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
        an = analyze_source(src, "V10.0SP2", None, log, manual, None)
    an.isterler = ist
    files = write_outputs(an, out_dir, settings.load(), customer, template, log, ist)
    if isterler is not None and not isinstance(isterler, ister_mod.Isterler):
        ister_mod.copy_used(Path(isterler), out_dir, log)
    return files
