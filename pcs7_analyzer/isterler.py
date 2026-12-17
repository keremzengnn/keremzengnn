"""Standart 'Müşteri isterleri' Excel formu: tanım (`FIELDS`), boş form üretimi (`write_form`), okuma (`read_form`).

İlke: araç yalnız bildiğine (backup + katalog) göre karar verir; varsayılan = mevcut sistemin aynen upgrade'i. Hedef
konfigürasyon değişikliği (single -> server, yeni istasyon adetleri, yeni opsiyon) YALNIZ bu formdan gelir; cevap boşsa
araç tahmin etmez, davranış formsuz çalışmayla aynıdır. Fiyat, FAT / SAT / eğitim bu formda yoktur (kapsam dışı kararı).

- `Isterler.get(id)`: tipli cevap (evet_hayir -> bool, sayi -> int, secim / metin -> str); cevap yoksa None.
- `Isterler.to_manual()`: 'Mevcut lisanslar' sayfası -> `analyze.ManualInputs` (existing_licenses, per_mp, pc_stations).
- `diff_items(an, ist)`: ister <-> backup farkları (rapor 'Teyit edilecek noktalar' maddeleri).
- `drop_answered(ist, items)`: ister formunda cevaplanan konuları teyit listesinden düşer.
"""
from __future__ import annotations

import re
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

FILE_NAME = "musteri_isterleri.xlsx"
USED_NAME = "musteri_isterleri_kullanilan.xlsx"
SHEET_FORM, SHEET_LIC, SHEET_HELP = "Isterler", "Mevcut lisanslar", "Nasil"
YES, NO = "Evet", "Hayır"
OPT = "Opsiyon olarak"          # 'Opsiyonlar' bölümü evet_hayir alanlarında üçüncü cevap: ürün 'Opsiyon-n' grubunda teklif edilir
_OPT_WORDS = {"opsiyon olarak", "opsiyon", "opsiyonel", "opsiyonel olarak", "option"}
KEEP, CHANGE = "mevcut korunur", "değişecek"
ES_SINGLE, ES_ASOS = "ES Single Station", "AS/OS Engineering"


@dataclass(frozen=True)
class Field:
    id: str
    section: str
    short: str                  # rapor / özet için kısa ad
    question: str
    type: str                   # secim | sayi | metin | evet_hayir
    options: tuple = ()
    default: str = ""           # cevap boşken araç davranışı (bilgi; formda açıklamaya yazılır)
    help: str = ""


def _f(id, section, short, question, type, options=(), default="", help=""):
    return Field(id, section, short, question, type, tuple(options), default, help)


_G, _L, _P, _T, _O, _E, _S, _M = ("Genel", "Lisans", "PC / donanım", "Hedef konfigürasyon", "Opsiyonlar",
                                  "Mühendislik kapsamı", "Saha", "Müşteri sorumlulukları")
_YN = ("evet_hayir", (YES, NO))
_YNO = ("evet_hayir", (YES, NO, OPT))      # yalnız 'Opsiyonlar' bölümü

FIELDS: tuple[Field, ...] = (
    _f("musteri_adi", _G, "Müşteri", "Müşteri adı", "metin", help="Teknik açıklamalarda 'Müşteri' yer tutucusunun yerine yazılır."),
    _f("proje_adi", _G, "Proje", "Proje adı", "metin"),
    _f("lokasyon", _G, "Lokasyon", "Lokasyon (şehir)", "metin", help="Yolculuk satırı için."),
    _f("backup_guncel", _G, "Backup güncel", "Backup kullanımdaki son hal mi?", "evet_hayir", _YN[1],
       help="Hayır ise güncel backup istenir ve analiz tekrarlanır."),
    _f("devreye_alma_penceresi_gun", _G, "Devreye alma penceresi (gün)", "Devreye alma penceresi (gün)", "sayi"),
    _f("durus_suresi_gun", _G, "İzin verilen duruş (gün)", "İzin verilen duruş süresi (gün)", "sayi"),
    _f("lisans_modu", _L, "Lisans modu", "Lisans modu", "secim", ("upgrade", "tam"), "upgrade",
       "Mevcut lisanslar geçersizse veya doğrulanamıyorsa 'tam' seçin."),
    _f("lisans_seri_no_var", _L, "Lisans seri no var", "Mevcut lisans seri numaraları var mı?", "evet_hayir", _YN[1]),
    _f("lisans_teslim", _L, "Lisans teslimi", "Lisans teslim şekli", "secim", ("online", "goods"), "online"),
    _f("es_lisans_tipi", _L, "ES lisans tipi", "Tam lisansta / yeni ES için Engineering lisansı", "secim",
       (ES_SINGLE, ES_ASOS), ES_SINGLE, "Yalnız tam lisans modunda ve yeni eklenen ES için kullanılır. ES Single Station: "
       "250 AS/OS RT PO dahil; AS/OS Engineering: floating, PO içermez."),
    _f("pc_yenileme", _P, "PC yenileme", "PC'ler yenilenecek mi?", "evet_hayir", _YN[1],
       help="Evet ise PC adedi 'Hedef konfigürasyon' bölümündeki istasyon adetlerinden hesaplanır."),
    _f("sanallastirma", _P, "Sanallaştırma", "Sanallaştırma isteniyor mu?", "evet_hayir", _YN[1]),
    _f("monitor_klavye_siemens", _P, "Monitör / klavye Siemens", "Monitör ve klavyeyi Siemens mi tedarik edecek?", "evet_hayir", _YN[1]),
    _f("ipc_baglanti", _P, "IPC bağlantı", "H-AS'e bağlı OS PC bağlantı yöntemi", "secim",
       ("HARDNET-REDCONNECT", "IE General", "karar verilmedi"), help="IPC spesifikasyonu ekipte kalır; MLFB yazılmaz."),
    _f("os_mimarisi", _T, "OS mimarisi", "OS mimarisi değişecek mi?", "secim", (KEEP, CHANGE), KEEP,
       "'mevcut korunur': backup'taki rol ve adetler aynen upgrade edilir (aşağıdaki hedef adetler kullanılmaz). "
       "'değişecek': hedef adetlerden lisans farkı hesaplanır (yeni istasyon tam lisans, kaldırılan için paket yok)."),
    _f("hedef_es_adet", _T, "Hedef ES", "Hedef ES adedi", "sayi", help="Yalnız 'değişecek' ise; boş = mevcut adet korunur."),
    _f("hedef_os_server_adet", _T, "Hedef OS Server", "Hedef OS Server adedi (standby dahil)", "sayi",
       help="Yalnız 'değişecek' ise; boş = mevcut adet korunur."),
    _f("hedef_server_redundant", _T, "Hedef server redundant", "Hedef OS Server'lar redundant çift mi?", "evet_hayir", _YN[1]),
    _f("hedef_os_single_adet", _T, "Hedef OS Single", "Hedef OS Single Station adedi", "sayi",
       help="Yalnız 'değişecek' ise; boş = mevcut adet korunur."),
    _f("hedef_os_client_adet", _T, "Hedef OS Client", "Hedef OS Client adedi", "sayi",
       help="Yalnız 'değişecek' ise; boş = mevcut adet korunur."),
    _f("hedef_web_client_adet", _T, "Hedef Web client", "Hedef Web client adedi", "sayi", help="Yalnız 'değişecek' ise."),
    _f("opc", _O, "OPC", "OPC kullanımı", "secim", ("yok", "OpenPCS 7", "OPC UA")),
    _f("opc_adet", _O, "OPC adedi", "OPC (OpenPCS 7) adedi", "sayi"),
    _f("web_server", _O, "Web server", "Web server isteniyor mu?", "evet_hayir", _YNO[1]),
    _f("ph_is", _O, "PH / IS", "Process Historian / Information Server var mı?", "evet_hayir", _YNO[1]),
    _f("ntp", _O, "NTP", "NTP (zaman senkronizasyonu)", "secim", ("yok", "Siemens tedarik", "müşteri tedarik")),
    _f("maintenance_station", _O, "Maintenance Station", "Maintenance Station isteniyor mu?", "evet_hayir", _YNO[1]),
    _f("sidsi_yedekleme", _O, "SIDSI yedekleme", "SIDSI yedekleme isteniyor mu?", "evet_hayir", _YNO[1]),
    _f("remote_service", _O, "Remote service", "Remote service isteniyor mu?", "evet_hayir", _YNO[1]),
    _f("service_protect_yil", _O, "Service Protect (yıl)", "Service Protect süresi (yıl)", "sayi"),
    _f("apl_gecisi", _E, "APL geçişi", "Standart / eski block'lar APL'e geçirilsin mi?", "evet_hayir", _YN[1]),
    _f("ekran_revizyon_adet", _E, "Ekran revizyonu", "Revize edilecek ekran adedi", "sayi"),
    _f("yeni_haberlesme", _E, "Yeni haberleşme", "Yeni haberleşme eklenecek mi?", "evet_hayir", _YN[1]),
    _f("yeni_haberlesme_not", _E, "Yeni haberleşme notu", "Yeni haberleşme notu", "metin"),
    _f("safety_degisikligi", _E, "Safety değişikliği", "Safety programında değişiklik var mı?", "evet_hayir", _YN[1]),
    _f("standart_disi_duzeltme", _E, "Standart dışı düzeltme", "Standart dışı kısımların düzeltmesi istenir mi?", "evet_hayir", _YN[1]),
    _f("sinyal_testi", _S, "Sinyal testi", "Sinyal testi kapsamı", "secim", ("yalnız değişen IO/block", "tümü", "yok")),
    _f("refakat", _S, "Saha refakat", "Saha refakat isteniyor mu?", "evet_hayir", _YN[1]),
    _f("saha_adam_gun", _S, "Saha adam-gün", "Saha adam-gün (biliniyorsa)", "sayi", help="Opsiyonel; saat hesabı ekipte kalır."),
    _f("montaj_musteri", _M, "PC montajı müşteri", "PC montajını müşteri mi yapacak?", "evet_hayir", _YN[1]),
    _f("kablolama_musteri", _M, "Kablolama müşteri", "Kablolama ve saha montajını müşteri mi yapacak?", "evet_hayir", _YN[1]),
    _f("ip_degisikligi_musteri", _M, "IP değişikliği müşteri", "IP adresi değişikliklerini müşteri mi yapacak?", "evet_hayir", _YN[1]),
    _f("pc_altyapi_musteri", _M, "PC altyapısı müşteri", "PC altyapısını (UPS vb.) müşteri mi sağlayacak?", "evet_hayir", _YN[1]),
)
BY_ID = {f.id: f for f in FIELDS}

# hedef konfigürasyon alanı -> lisans sayım anahtarı (licenses.COUNT_KEYS değerleri)
TARGET_KEYS = {"es": "hedef_es_adet", "os_server": "hedef_os_server_adet", "os_single": "hedef_os_single_adet",
               "os_client": "hedef_os_client_adet"}
TARGET_LABELS = {"es": "ES", "os_server": "OS Server", "os_single": "OS Single Station", "os_client": "OS Client"}
# cevaplanan alan -> teyit listesinden düşen konu başlıkları (önek)
ANSWERED_DROPS = {"lisans_modu": ("Lisans: upgrade paketi / tam lisans", "Tam lisans modu"), "opc_adet": ("OpenPCS 7 adedi",),
                  "lokasyon": ("Yolculuk",), "hedef_os_single_adet": ("OS Single Station adedi",),
                  "pc_yenileme": ("PC yenileme",)}


# ---------------------------------------------------------------------------
# Değer çözümleme
# ---------------------------------------------------------------------------
_TR = str.maketrans("ıışğüöç", "iisguoc")


def fold(s) -> str:
    s = str(s or "").replace("İ", "i").replace("I", "ı").casefold().translate(_TR)
    return " ".join(s.split())


def _key(s) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(s))


_TRUE = {"evet", "e", "yes", "y", "true", "1", "var", "x"}
_FALSE = {"hayir", "h", "no", "n", "false", "0", "yok"}


def parse_value(f: Field, raw) -> tuple[object, str]:
    """(değer | None, uyarı). Boş cevap = (None, '')."""
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None, ""
    if f.type == "metin":
        return text, ""
    if f.type == "evet_hayir":
        k = fold(text)
        if OPT in f.options and k in _OPT_WORDS:
            return True, ""            # 'Opsiyon olarak' = evet; opsiyon işareti Isterler.option_ids'te (_read_answers)
        if k in _TRUE:
            return True, ""
        if k in _FALSE:
            return False, ""
        return None, f"İster formu: '{f.short}' için '{text}' Evet / Hayır değil; cevap yok sayıldı."
    if f.type == "sayi":
        s = text.replace(" ", "")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
            return int(s.replace(".", "")), ""
        if re.fullmatch(r"\d+([.,]0+)?", s):
            return int(re.split(r"[.,]", s)[0]), ""
        return None, f"İster formu: '{f.short}' için '{text}' sayı (0 veya üzeri tam sayı) değil; cevap yok sayıldı."
    if f.type == "secim":
        k = _key(text)
        for o in f.options:
            if _key(o) == k:
                return o, ""
        return None, f"İster formu: '{f.short}' için '{text}' geçerli seçenek değil ({' / '.join(f.options)}); cevap yok sayıldı."
    return None, ""


def display(f: Field, v) -> str:
    return (YES if v else NO) if isinstance(v, bool) else str(v)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
@dataclass
class Isterler:
    values: dict = field(default_factory=dict)          # alan id -> tipli cevap (cevapsızlar yok)
    existing: dict = field(default_factory=dict)        # 'Mevcut lisanslar': {anahtar: {"qty": .., "version": ..}}
    per_mp: dict = field(default_factory=dict)          # {MP: {"as_rt_po": .., "os_po": .., "archive_tags": ..}}
    pc_stations: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    source: str = ""
    option_ids: set = field(default_factory=set)        # 'Opsiyon olarak' cevaplanan alanlar (değer True: yes() de doğru)

    def get(self, id: str):
        return self.values.get(id)

    def yes(self, id: str) -> bool:
        """Evet ya da 'Opsiyon olarak' (ürün listeye girer; opsiyon mu olduğu `as_option`)."""
        return self.values.get(id) is True

    def as_option(self, id: str) -> bool:
        """'Opsiyon olarak' cevabı: ürün 'Opsiyon-n' grubunda, Teknik maddesi 'opsiyonel olarak teklif edilmiştir'."""
        return id in self.option_ids and self.values.get(id) is True

    def no(self, id: str) -> bool:
        return self.values.get(id) is False

    def answered(self, id: str) -> bool:
        return id in self.values

    @property
    def is_empty(self) -> bool:
        return not (self.values or self.existing or self.per_mp or self.pc_stations)

    @property
    def architecture_changes(self) -> bool:
        return self.get("os_mimarisi") == CHANGE

    def target_counts(self) -> dict[str, int]:
        """{es|os_server|os_single|os_client: hedef adet}: yalnız os_mimarisi 'değişecek' ve adet girilmişse."""
        if not self.architecture_changes:
            return {}
        return {k: self.values[fid] for k, fid in TARGET_KEYS.items() if fid in self.values}

    def target_web_clients(self) -> int | None:
        return self.get("hedef_web_client_adet") if self.architecture_changes else None

    def summary_rows(self) -> list[list[str]]:
        """Rapor 'Müşteri isterleri': cevaplanan alanlar [Konu, Cevap]."""
        return [[f.short, OPT if self.as_option(f.id) else display(f, self.values[f.id])] for f in FIELDS if f.id in self.values]

    def to_manual(self):
        """'Mevcut lisanslar' sayfası -> ManualInputs (JSON ile aynı yapı; uyarılar load_warnings'e)."""
        from .analyze import ManualInputs
        from .licenses import parse_existing
        ex = {k: {"qty": v.get("qty", ""), "version": v.get("version", "")} for k, v in self.existing.items()}
        _, w = parse_existing(ex)
        return ManualInputs(pc_stations=list(self.pc_stations), per_mp={k: dict(v) for k, v in self.per_mp.items()},
                            existing_licenses=ex, load_warnings=list(self.warnings) + w)


# ---------------------------------------------------------------------------
# Form yazma
# ---------------------------------------------------------------------------
VERSIONS = ("V7.1", "V8.0", "V8.1", "V8.2", "V9.0", "V9.1", "V10.0")
HELP_LINES = (
    "Müşteri isterleri formu: PCS 7 V10.0 SP2 upgrade teklifi ve raporu için standart girdi.",
    "1. 'Isterler' sayfasında yalnız 'Cevap' sütununu doldurun (seçimli alanlarda liste açılır).",
    "2. Boş bıraktığınız soru için araç backup'taki mevcut sistemi aynen upgrade eder; tahmin yapmaz.",
    "3. OS mimarisi veya istasyon adetleri değişecekse 'Hedef konfigürasyon' bölümünde 'OS mimarisi = değişecek' seçin ve hedef adetleri girin.",
    "4. 'Mevcut lisanslar' sayfasına PCS 7 License Information / ALM çıktısındaki adet ve sürümleri yazın (JSON yerine kullanılır).",
    "5. Formu araca verin: python -m pcs7_analyzer <backup> --isterler musteri_isterleri.xlsx (veya pencerede 'Müşteri isterleri…').",
    "6. Soru sırası ve 'Alan kodu' sütunu değiştirilmemelidir; satır eklemeyin.",
    "7. 'Opsiyonlar' bölümünde 'Opsiyon olarak' seçilirse ürün teklifte ayrı bir 'Opsiyon-n' grubunda, opsiyonel kalem olarak yazılır.",
)


def write_form(path: Path, answers: dict | None = None, existing: dict | None = None) -> Path:
    """Boş standart form: 'Isterler', 'Mevcut lisanslar', 'Nasil' sayfaları (seçimli alanlarda veri doğrulama listesi).
    answers / existing: örnek (sentetik) doldurma için {alan id: değer} / {lisans anahtarı: (adet, sürüm)}; boş form = None."""
    answers, existing = answers or {}, existing or {}
    from .licenses import EXISTING_KEYS
    from .xlsx import Cell, Workbook
    wb = Workbook()
    rows: list[list] = [[Cell("Müşteri isterleri", "bold")],
                        ["Yalnız 'Cevap' sütununu doldurun; boş soru = mevcut sistem aynen upgrade edilir."], [],
                        ["Bölüm", "Soru", "Cevap", "Açıklama", "Alan kodu"]]
    vals: list[tuple[str, list[str] | None, bool]] = []
    for f in FIELDS:
        r = len(rows) + 1
        hint = " ".join(x for x in (f.help, f"Boşsa: {f.default}." if f.default else "") if x)
        v = answers.get(f.id)
        v = (YES if v else NO) if isinstance(v, bool) else v
        rows.append([Cell(f.section, "bold"), f.question, v, Cell(hint, "wrap"), Cell(f.id, "gray")])
        if f.type == "evet_hayir":
            vals.append((f"C{r}", list(f.options) or [YES, NO], True))
        elif f.type == "secim":
            vals.append((f"C{r}", list(f.options), True))
        elif f.type == "sayi":
            vals.append((f"C{r}", None, True))
    wb.add_sheet(SHEET_FORM, rows, header_rows={3}, freeze=4, widths=[22, 52, 26, 70, 24], validations=vals)

    lic: list[list] = [[Cell("Mevcut lisanslar", "bold")],
                       ["PCS 7 License Information / ALM çıktısından: adet ve sürüm (ör. V9.1). Boş kalem yok sayılır."], [],
                       ["Kalem", "Adet", "Sürüm", "Açıklama", "Alan kodu"]]
    lvals: list[tuple[str, list[str] | None, bool]] = []
    for key, label in EXISTING_KEYS.items():
        r = len(lic) + 1
        q, ver = existing.get(key, (None, None))
        lic.append([label, q, ver, None, Cell(key, "gray")])
        lvals.append((f"B{r}", None, True))
        lvals.append((f"C{r}", list(VERSIONS), False))
    heads = {3}
    lic.append([])
    heads.add(len(lic))
    lic.append(["Multiproject", "AS RT PO", "OS PO", "Archive tag"])
    lic += [[None] for _ in range(6)]
    lic.append([])
    heads.add(len(lic))
    lic.append(["PC station adı"])
    lic += [[None] for _ in range(10)]
    wb.add_sheet(SHEET_LIC, lic, header_rows=heads, freeze=0, widths=[34, 14, 14, 40, 22], validations=lvals)
    wb.add_sheet(SHEET_HELP, [[Cell("Nasıl kullanılır", "bold")]] + [[x] for x in HELP_LINES], widths=[130])
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return wb.save(path)


# ---------------------------------------------------------------------------
# Form okuma
# ---------------------------------------------------------------------------
def read_form(path: Path) -> Isterler:
    """Formu okur. Boş / bilinmeyen cevap = None; tip hatası uyarı (çökme yok). Dosya okunamazsa ValueError."""
    import xml.etree.ElementTree as ET
    from .offer.xlsxread import col_index, read_cells
    path = Path(path)
    try:
        sheets = read_cells(path)
    except (OSError, zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise ValueError(f"İster formu okunamadı: {path.name} ({type(e).__name__})") from e
    ist = Isterler(source=path.name)
    by_name = {fold(n): c for n, c in sheets.items()}
    form = by_name.get(fold(SHEET_FORM))
    if form is None:
        ist.warnings.append(f"İster formu: '{SHEET_FORM}' sayfası bulunamadı; cevaplar okunamadı.")
    else:
        _read_answers(ist, form, col_index)
    lic = by_name.get(fold(SHEET_LIC))
    if lic is not None:
        _read_licenses(ist, lic, col_index)
    gated = [f.short for k, fid in TARGET_KEYS.items() if (f := BY_ID[fid]).id in ist.values]
    if (gated or "hedef_web_client_adet" in ist.values) and not ist.architecture_changes:
        ist.warnings.append("İster formu: hedef adetler girilmiş ama 'OS mimarisi' = değişecek değil; hedef adetler yok sayıldı "
                            "(mevcut sistem aynen upgrade edilir).")
    return ist


def _rows(cells) -> dict[int, dict[str, str]]:
    out: dict[int, dict[str, str]] = {}
    for (col, r), v in cells.items():
        out.setdefault(r, {})[col] = v
    return dict(sorted(out.items()))


def _read_answers(ist: Isterler, cells, col_index) -> None:
    rows = _rows(cells)
    cols: dict[str, str] = {}
    start = 0
    for r, row in rows.items():
        names = {fold(v): c for c, v in row.items()}
        if "soru" in names and "cevap" in names:
            cols, start = names, r
            break
    if not cols:
        ist.warnings.append("İster formu: başlık satırı (Soru / Cevap) bulunamadı; cevaplar okunamadı.")
        return
    by_q = {fold(f.question): f for f in FIELDS}
    c_ans, c_id, c_q = cols["cevap"], cols.get("alan kodu"), cols["soru"]
    for r, row in rows.items():
        if r <= start:
            continue
        code = row.get(c_id, "").strip() if c_id else ""
        f = BY_ID.get(code) or by_q.get(fold(row.get(c_q, "")))
        ans = row.get(c_ans, "")
        if f is None:
            if code and ans.strip():
                ist.warnings.append(f"İster formu: tanınmayan alan kodu '{code}' yok sayıldı.")
            continue
        v, w = parse_value(f, ans)
        if w:
            ist.warnings.append(w)
        if v is not None:
            ist.values[f.id] = v
            if f.type == "evet_hayir" and OPT in f.options and fold(ans) in _OPT_WORDS:
                ist.option_ids.add(f.id)


def _read_licenses(ist: Isterler, cells, col_index) -> None:
    from .licenses import EXISTING_KEYS
    by_label = {fold(v): k for k, v in EXISTING_KEYS.items()}
    block = ""
    for r, row in _rows(cells).items():
        a, b, c, d, e = (row.get(x, "").strip() for x in "ABCDE")
        fa = fold(a)
        if fa in ("kalem", "multiproject", "pc station adi"):
            block = fa
            continue
        if not a and not e:
            continue
        if block == "kalem":
            key = e or by_label.get(fa, "")
            if key and (b or c):
                ist.existing[key] = {"qty": b, "version": c}
        elif block == "multiproject" and a:
            ist.per_mp[a] = {"as_rt_po": b, "os_po": c, "archive_tags": d}
        elif block == "pc station adi" and a:
            ist.pc_stations.append(a)


def copy_used(form: Path | None, out_dir: Path, log=print) -> Path | None:
    """İzlenebilirlik: kullanılan formun kopyası çıktı klasörüne (backup'ın parçası değildir)."""
    if not form:
        return None
    try:
        dest = Path(out_dir) / USED_NAME
        shutil.copyfile(form, dest)
        return dest
    except OSError as e:
        log(f"UYARI: kullanılan ister formu kopyalanamadı ({type(e).__name__}: {e})")
        return None


def load_optional(path) -> Isterler | None:
    """None -> None; okunamayan dosya ValueError (çağıran kullanıcıya bildirir)."""
    if not path:
        return None
    if isinstance(path, Isterler):
        return path
    return read_form(Path(path))


def merge_manual(form_manual, other):
    """Form 'Mevcut lisanslar' + ayrı JSON / pencere girdisi: JSON'daki dolu değer formu ezer."""
    if form_manual is None:
        return other
    if other is None:
        return form_manual
    from dataclasses import replace
    ex = {**form_manual.existing_licenses, **{k: v for k, v in (other.existing_licenses or {}).items()
                                              if isinstance(v, dict) and any(str(x).strip() for x in v.values())
                                              or (not isinstance(v, dict) and str(v).strip())}}
    per = {**form_manual.per_mp, **(other.per_mp or {})}
    return replace(other, existing_licenses=ex, per_mp=per,
                   pc_stations=other.pc_stations or form_manual.pc_stations,
                   load_warnings=list(form_manual.load_warnings) + list(other.load_warnings))


# ---------------------------------------------------------------------------
# Hedef konfigürasyon (mevcut -> hedef)
# ---------------------------------------------------------------------------
OS_KEYS = ("os_server", "os_single", "os_client")


def backup_has_no_os(an) -> bool:
    """Backup'ta (library / referans hariç) OS projesi hiç yok (yalnız AS / ES backup'ı)."""
    return not [o for o in (getattr(an, "os_projects", None) or []) if o.role not in ("library", "reference")]


def existing_counts(an) -> dict[str, int | None]:
    """Mevcut (backup + manuel giriş) istasyon sayıları; bilinmeyen = None. Backup'ta OS projesi hiç yoksa OS adetleri 0 kabul edilir
    (hedef adetlerin tamamı yeni kurulum; `diff_items` 'OS yapısı' teyidi ve Dayanak notu yazılır); manuel girilen mevcut lisans önceliklidir."""
    from . import licenses
    base = licenses.counts_from_analysis(an).counts
    ex = licenses.effective_existing(an.manual)
    no_os = backup_has_no_os(an)
    out = {}
    for k in TARGET_KEYS:
        e = ex.get(k)
        out[k] = e.qty if e is not None and e.qty is not None else base.get(k)
        if out[k] is None and no_os and k in OS_KEYS:
            out[k] = 0
    return out


def target_plan(an, ist: Isterler) -> list[tuple[str, str, int | None, int]]:
    """[(anahtar, etiket, mevcut|None, hedef)] yalnız hedefi girilen türler."""
    cur = existing_counts(an)
    return [(k, TARGET_LABELS[k], cur.get(k), t) for k, t in ist.target_counts().items()]


def plan_text(plan) -> str:
    return "; ".join(f"{lab} {cur if cur is not None else 'bilinmiyor'} → {t}" for _k, lab, cur, t in plan)


def station_total(an, ist: Isterler) -> int | None:
    """Hedef (girilmişse) yoksa mevcut sayılarla toplam PC / istasyon sayısı; hiç bilinmiyorsa None."""
    cur = existing_counts(an)
    tgt = ist.target_counts()
    vals = [tgt.get(k, cur.get(k)) for k in TARGET_KEYS]
    known = [v for v in vals if v is not None]
    return sum(known) if known else None


# ---------------------------------------------------------------------------
# Teyit düşmesi ve ister <-> backup farkları
# ---------------------------------------------------------------------------
def drop_answered(ist: Isterler | None, items, topic=lambda x: x[0]):
    """Cevaplanan konuların teyit maddelerini ayıklar (`topic(item)` = konu başlığı)."""
    if ist is None or not ist.values:
        return list(items)
    prefixes = tuple(p for fid, ps in ANSWERED_DROPS.items() if fid in ist.values for p in ps)
    if "pc_yenileme" in ist.values and ist.yes("pc_yenileme") and not ist.target_counts():
        prefixes = tuple(p for p in prefixes if p != "PC yenileme")        # evet ama adet yok: soru kalır
    return [i for i in items if not (prefixes and str(topic(i)).startswith(prefixes))]


def _fids(an, *ids) -> list[str]:
    return sorted({f.fid for f in an.findings if f.check_id in ids and f.fid})


def diff_items(an, ist: Isterler | None) -> list[tuple[str, str]]:
    """Ister <-> backup farkları: bulgu değil, 'Teyit edilecek noktalar' maddeleri [(konu, aksiyon)]."""
    if ist is None or ist.is_empty:
        return []
    from . import licenses
    out: list[tuple[str, str]] = []

    def add(topic, action):
        out.append((f"İster farkı: {topic}", action))
    comm = _fids(an, "COMM_STD", "LIB_MODBUS_TCP", "OPC_3RD_PARTY")
    if ist.no("yeni_haberlesme") and comm:
        add("Haberleşme", f"İsterde yeni haberleşme yok; backup'ta PUT/GET / 3rd party haberleşme var ({', '.join(comm[:4])}): "
                          "mevcut haberleşmenin upgrade kapsamında korunduğunu müşteriyle doğrula.")
    from .analyze import opc_in_use
    has_opc = opc_in_use(an)
    if ist.get("opc") == "yok" and has_opc:
        add("OPC", "İsterde OPC yok; backup'ta OPC konfigürasyonu var: OpenPCS 7 satırı yazılmadı, OPC'nin kaldırılıp "
                   "kaldırılmayacağını müşteriyle doğrula.")
    std = _fids(an, "LIB_STD_LIB", "LIB_LEGACY_AUTHOR")
    if ist.no("apl_gecisi") and std:
        add("APL geçişi", f"İsterde APL geçişi yok; backup'ta eski standart library / channel driver block'ları var ({', '.join(std[:4])}): "
                          "bu block'ların V10.0 SP2'de nasıl ele alınacağını müşteriyle karara bağla.")
    fam = licenses._parse(getattr(an, "pcs7_family", None))
    if ist.get("lisans_modu") == "upgrade" and fam is not None and fam[0] < 8:
        add("Lisans modu", f"İsterde lisans modu upgrade; mevcut sürüm {an.pcs7_family} ve 2024 katalogda bu kademe için upgrade "
                           "paketi yok: tam lisans veya eski paketin sipariş edilebilirliğini doğrula.")
    if ist.no("lisans_seri_no_var") and ist.get("lisans_modu") != "tam":
        add("Lisans seri no", "İsterde lisans seri numarası yok; upgrade paketi için seri numarası gerekir: tam lisans modunu değerlendir.")
    if ist.yes("sanallastirma"):
        add("Sanallaştırma", "Sanallaştırma isteniyor: sanal ortam kapsamını (hypervisor, lisans, haberleşme kartı) ekip ayrıca netleştir.")
    if ist.no("safety_degisikligi") and any("F-System" in b.features for b in an.as_folders):
        add("Safety", "İsterde safety değişikliği yok; backup'ta F-System var: upgrade sonrası safety imza kodu değişir, "
                      "sertifikasyon sürecini müşteriyle planla.")
    if ist.get("sinyal_testi") == "yok" and _fids(an, "LIB_STD_LIB", "LIB_APL_V8", "LIB_INTERFACE"):
        add("Sinyal testi", "İsterde sinyal testi yok; backup'ta block değişimi gerektiren bulgular var: test kapsamını müşteriyle doğrula.")
    if ist.no("backup_guncel"):
        add("Backup", "Backup kullanımdaki son hal değil: güncel backup'ı iste ve analizi tekrarla.")
    if ist.get("ipc_baglanti") == "karar verilmedi":
        add("IPC bağlantı", "H-AS'e bağlı OS PC için bağlantı yöntemi (HARDNET-REDCONNECT / IE General) karar bekliyor.")
    if ist.architecture_changes:
        plan = target_plan(an, ist)
        if not plan:
            add("Hedef konfigürasyon", "OS mimarisi 'değişecek' seçilmiş ama hedef adet girilmemiş: hedef adetleri iste.")
        if backup_has_no_os(an) and any(k in OS_KEYS for k, _l, _c, _t in plan):
            add("OS yapısı", "OS yapısı müşteri isterinden alındı, backup'ta OS projesi yok: mevcut OS adedi 0 kabul edildi, hedef adetlerin "
                             "tamamı yeni kurulum (tam lisans) olarak yazıldı; OS mimarisini ve adetleri müşteriyle doğrula.")
        unk = [lab for _k, lab, cur, _t in plan if cur is None]
        if unk:
            add("Hedef konfigürasyon", f"Mevcut adet bilinmiyor ({', '.join(unk)}): lisans farkı hesaplanamadı; mevcut lisansları forma gir.")
    return out
