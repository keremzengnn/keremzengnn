"""Teklif / fiyatlama taslağı: SENTETİK şablonlar (testte üretilir); müşteri verisi / fiyat yok."""
import json
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from pcs7_analyzer import licenses, pricing
from pcs7_analyzer.offer import mlfb_lookup as catalog, eval as ev
from pcs7_analyzer.offer.xlsxread import read_cells
from pcs7_analyzer.pricing import PricingDraft, Product, EngRow, Technical

PRICE_SENTINEL = "SENTETIK_FIYAT_FORMULU"


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    """Repo / exe yanındaki gerçek şablon testleri etkilemesin (otomatik şablon testi kendi klasörünü verir)."""
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


def _col(i):
    return "ABCDEFGHIJKLMNOP"[i]


def _sheet(rows: dict[int, dict[str, object]], extra: str = "") -> str:
    """rows: {satır: {sütun: değer | ('f', formül, önbellek) | ('s', metin)}} -> sheet xml (metinler inlineStr)."""
    out = []
    for n in sorted(rows):
        cells = []
        for c in sorted(rows[n], key=lambda x: (len(x), x)):
            v = rows[n][c]
            if isinstance(v, tuple) and v[0] == "f":
                cache = v[2]
                t = ' t="str"' if isinstance(cache, str) else ""
                cells.append(f'<c r="{c}{n}" s="3"{t}><f>{v[1]}</f><v>{cache}</v></c>')
            elif isinstance(v, (int, float)):
                cells.append(f'<c r="{c}{n}" s="2"><v>{v}</v></c>')
            elif v is None:
                cells.append(f'<c r="{c}{n}" s="4"/>')
            else:
                cells.append(f'<c r="{c}{n}" s="1" t="inlineStr"><is><t>{v}</t></is></c>')
        out.append(f'<row r="{n}" spans="1:12">{"".join(cells)}</row>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/'
            'spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheetData>{"".join(out)}</sheetData>{extra}</worksheet>')


def _book(path: Path, sheets: list[tuple[str, str, bool]], calc: str = '<calcPr calcId="191028"/>') -> Path:
    """sheets: (ad, sheet xml, gizli mi)."""
    ct = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/></Types>')
    wb = ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
          + "".join(f'<sheet name="{n}" sheetId="{i + 1}"{" state=" + chr(34) + "hidden" + chr(34) if h else ""} r:id="rId{i + 1}"/>'
                    for i, (n, _x, h) in enumerate(sheets)) + f"</sheets>{calc}</workbook>")
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                      f'worksheet" Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets))) + "</Relationships>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        for i, (_n, x, _h) in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", x)
    return path


def _v11(path: Path, proj_name: str = "Proje") -> Path:
    prod = {1: {"A": "Poz.", "B": "MLFB", "C": "Adet", "D": "Ürün Açıklaması", "G": "Birim"}}
    pq = proj_name if proj_name.isidentifier() else f"'{proj_name}'"          # '3'!D5 gibi tırnaklı sayfa adı
    for r in range(2, 8):
        p = r + 3
        prod[r] = {"A": f"{(r - 1) * 10:04d}", "B": ("f", f'IF({pq}!D{p}&lt;&gt;0,{pq}!D{p},"")', ""),
                   "C": ("f", f'IF({pq}!E{p}&lt;&gt;0,{pq}!E{p},"")', ""), "D": None, "G": ("f", f"{PRICE_SENTINEL}{r}", 0)}
    eng = {1: {"A": "Position", "B": "Type", "C": "Hours", "D": "Description", "G": "Hourly Price"}}
    defaults = ["Engineering", "Commissioning", "Travel", "Other Type", "Other Type", "Other Type"]
    texts = ["Ofis Çalışması (1 Kişi)", "Saha Çalışması (1 Kişi)", "Ofis + Saha Çalışması (1 Kişi)", "Alt yüklenici.",
             "Kişi Adı destek alınacak", ""]
    for i in range(6):
        eng[i + 2] = {"A": f"{(i + 1) * 10:04d}", "B": defaults[i], "C": 0, "D": texts[i] or None}
    eng[8] = {"B": "Total Hours", "C": ("f", "SUM(C2:C7)", 0)}
    other = {1: {"A": "Position", "B": "Type", "C": "Provider", "D": "Text", "E": "Qty", "F": "Unit Cost", "G": "Cost"},
             2: {"A": "0010", "B": "Service Protect", "C": "Siemens", "D": "örnek satır", "E": 1},
             3: {"A": "0020", "B": "İşçilik", "C": "Siemens", "D": "örnek satır 2", "E": 1}}
    for r in range(4, 8):
        other[r] = {"A": f"{(r - 1) * 10:04d}", "B": None, "C": None, "D": None, "E": None, "G": ("f", f"F{r}*E{r}", 0)}
    tech = {2: {"A": "Teknik Açıklamalar:"},
            3: {"A": "Sıra No", "B": "Siemens'in Gerçekleştireceği İşlemler", "D": "Müşterinin Gerçekleştireceği İşlemler",
                "F": "Kapsam Dışı Faaliyetler"}}
    for r in range(4, 40):
        tech[r] = {"A": None, "B": None, "D": None, "F": None}
    proje = {1: {"A": "DI CS Project Team"}, 2: {"A": "Project"},
             4: {"A": "Position", "B": "Item Group Number 1", "C": "Product Description", "D": "MLFB", "E": "Qty", "F": "Unit"}}
    for r in range(5, 14):
        proje[r] = {"A": ("f", "(ROW()-4)*10", (r - 4) * 10), "B": None, "C": None, "D": None, "E": None, "F": None}
    risk = {1: {"A": "Risk Kalemi", "B": "Risk Yüzdesi"}, 2: {"A": "PCS7"}}
    hidden = {1: {"A": "Fiyat", "B": ("f", f"{PRICE_SENTINEL}", 123)}}
    return _book(path, [("Ürün Listesi - Fiyatlama", _sheet(prod), False), ("Riskler", _sheet(risk), False),
                        ("Mühendislik", _sheet(eng), False), ("Diğer Maliyetler", _sheet(other), False),
                        ("Teknik Açıklamalar", _sheet(tech), False), (proj_name, _sheet(proje), False),
                        ("Fiyatlar", _sheet(hidden), True)])


def _old(path: Path) -> Path:
    """Eski düzen: Ürün Listesi B/C düz değer, F sütunsuz 'Teklif Kapsamı', 'Text' başlığı, 'Parts List' adı."""
    prod = {1: {"A": "Poz.", "B": "MLFB", "C": "Adet", "D": "Ürün Açıklaması", "H": "Fiyat"}}
    for r in range(2, 6):
        prod[r] = {"A": f"{(r - 1) * 10:04d}", "B": None, "C": None, "D": None, "H": ("f", f"{PRICE_SENTINEL}{r}", 0)}
    eng = {1: {"A": "Position", "B": "Type", "C": "Hours", "D": "Text"}}
    for i in range(3):
        eng[i + 2] = {"A": f"{(i + 1) * 10:04d}", "B": "Other Type", "C": 0}
    eng[5] = {"B": "Total Hours", "C": ("f", "SUM(C2:C4)", 0)}
    kap = {1: {"A": "TEKLİF KAPSAMI"}}
    for r in range(2, 12):
        kap[r] = {"A": r - 1, "B": None}
    return _book(path, [("Parts List - Pricing", _sheet(prod), False), ("Mühendislik", _sheet(eng), False),
                        ("Teklif Kapsamı", _sheet(kap), False)])


def _draft(qty_unknown=True) -> PricingDraft:
    return PricingDraft(
        "Müşteri",
        [Product(" 6ES7651-5AX78-0YK5 ", 2, "Engineering upgrade paketi", "neden", ["F-001"], "Lisans upgrade V9.x→V10.0"),
         Product("6ES7652-5BX78-0YK0", None if qty_unknown else 1, "OS Server upgrade paketi", "neden", [], "Lisans upgrade V9.x→V10.0"),
         Product("", 1, "Mevcut 6ES7 000-0AA00-0AA0 yerine: halef belirlenemedi", "listede yok", [], pricing.GROUP_HW)],
        [EngRow("a", "Engineering", 100, "PCS 7 projesi upgrade (ofis çalışması)", "AS 2", [], "", "Kısa öneri notu."),
         EngRow("b", "Commissioning", None, "Upgrade devreye alma", "AS 2", []),
         EngRow("c", "Travel", None, "Yolculuk", "", [])],
        Technical(["Siemens maddesi 1.", "Siemens maddesi 2."], ["Müşteri maddesi 1."], ["Kapsam dışı 1."]),
        [("Yolculuk saati", "lokasyon")], [], [("Diğer", "Lisans Gereksinimi", "Modbus lisansı teyit edilmedi; teklif riskine eklendi", None, "neden")])


def _formulas(path: Path, sheet_file: str) -> list[str]:
    with zipfile.ZipFile(path) as z:
        return re.findall(r"<f[^>]*>.*?</f>", z.read(sheet_file).decode("utf-8"))


def test_fill_v11_proje_sheet_and_formulas_kept(tmp_path):
    tpl = _v11(tmp_path / "t.xlsx")
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    cells = read_cells(tmp_path / "o.xlsx")
    proje = cells["Proje"]
    assert proje[("D", 5)] == "6ES7651-5AX78-0YK5"          # baştaki / sondaki boşluk atılır
    assert proje[("E", 5)] == "2" and proje[("F", 5)] == pricing.UNIT
    assert proje[("D", 6)] == "6ES7652-5BX78-0YK0" and ("E", 6) not in proje      # adet bilinmiyor: boş
    assert ("D", 7) not in proje                              # halefsiz modül: MLFB yazılmaz
    assert "halef belirlenemedi" in proje[("C", 7)] and proje[("B", 7)] == pricing.GROUP_HW
    assert proje[("B", 1)] == pricing.DRAFT_NOTE
    assert res.written["ürün"] == 3
    # Ürün Listesi'nde formüller aynı, yalnız D değer yazıldı
    assert _formulas(tpl, "xl/worksheets/sheet1.xml") == _formulas(tmp_path / "o.xlsx", "xl/worksheets/sheet1.xml")
    assert cells["Ürün Listesi - Fiyatlama"][("D", 2)] == "Engineering upgrade paketi"


def _all_formulas(path: Path) -> dict[str, list[str]]:
    with zipfile.ZipFile(path) as z:
        return {n: re.findall(r"<f\b[^>]*/>|<f\b[^>]*[^/]>.*?</f>|<f>.*?</f>", z.read(n).decode("utf-8"))
                for n in sorted(z.namelist()) if n.startswith("xl/worksheets/") and n.endswith(".xml")}


@pytest.mark.parametrize("layout", ["v11", "old"])
def test_fill_keeps_every_formula_in_workbook(tmp_path, layout):
    """Kabul kriteri (FAZ 2): doldurma sonrası şablonun TÜM sayfalarındaki formüller (sayı ve metin) aynı kalır."""
    tpl = (_v11 if layout == "v11" else _old)(tmp_path / "t.xlsx")
    pricing.fill_template(_draft(qty_unknown=False), tpl, tmp_path / "o.xlsx")
    before, after = _all_formulas(tpl), _all_formulas(tmp_path / "o.xlsx")
    assert sum(map(len, before.values())) > 0
    assert before == after


def test_fill_project_sheet_name_resolved_from_formula(tmp_path):
    """Proje sayfasının adı '3' olabilir: ad Ürün Listesi B/C formülündeki sayfa referansından çözülür (sabit 'Proje' değil)."""
    tpl = _v11(tmp_path / "t3.xlsx", proj_name="3")
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o3.xlsx")
    cells = read_cells(tmp_path / "o3.xlsx")
    assert "Proje" not in cells
    s3 = cells["3"]
    assert s3[("D", 5)] == "6ES7651-5AX78-0YK5" and s3[("E", 5)] == "2" and s3[("F", 5)] == pricing.UNIT
    assert s3[("B", 1)] == pricing.DRAFT_NOTE                  # taslak notu da bu sayfada
    assert res.written["ürün"] == 3
    assert _formulas(tpl, "xl/worksheets/sheet1.xml") == _formulas(tmp_path / "o3.xlsx", "xl/worksheets/sheet1.xml")


def test_fill_never_touches_price_or_hidden(tmp_path):
    tpl = _v11(tmp_path / "t.xlsx")
    pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    with zipfile.ZipFile(tpl) as a, zipfile.ZipFile(tmp_path / "o.xlsx") as b:
        assert a.read("xl/worksheets/sheet7.xml") == b.read("xl/worksheets/sheet7.xml")     # gizli 'Fiyatlar' byte-aynı
        assert a.read("xl/worksheets/sheet2.xml") == b.read("xl/worksheets/sheet2.xml")     # Riskler: yüzde yazılmadı
        assert a.read("[Content_Types].xml") == b.read("[Content_Types].xml")
        # fiyat sütunu (G) hücreleri aynı
        for n in ("xl/worksheets/sheet1.xml", "xl/worksheets/sheet3.xml", "xl/worksheets/sheet4.xml"):
            ga = re.findall(r'<c r="G\d+"[^>]*?(?:/>|>.*?</c>)', a.read(n).decode())
            gb = re.findall(r'<c r="G\d+"[^>]*?(?:/>|>.*?</c>)', b.read(n).decode())
            assert ga == gb
        for n in b.namelist():
            if n.endswith(".xml"):
                ET.fromstring(b.read(n))                                                    # geçerli XML
        assert 'fullCalcOnLoad="1"' in b.read("xl/workbook.xml").decode()


def test_fill_engineering_other_costs_technical(tmp_path):
    tpl = _v11(tmp_path / "t.xlsx")
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    c = read_cells(tmp_path / "o.xlsx")
    eng = c["Mühendislik"]
    assert (eng[("B", 2)], eng[("C", 2)], eng[("D", 2)]) == ("Engineering", "100", "PCS 7 projesi upgrade (ofis çalışması)")
    assert eng[("E", 2)] == "Kısa öneri notu." and ("E", 3) not in eng            # E: yalnız not olan satırda
    assert eng[("B", 3)] == "Commissioning" and ("C", 3) not in eng           # saat None: şablondaki 0 temizlendi
    assert eng[("B", 4)] == "Travel"
    for r in (5, 6, 7):                                                         # kullanılmayan varsayılan satırlar
        assert eng[("B", r)] == "Other Type" and ("D", r) not in eng and ("C", r) not in eng
    assert eng[("B", 8)] == "Total Hours"
    assert _formulas(tpl, "xl/worksheets/sheet3.xml") == _formulas(tmp_path / "o.xlsx", "xl/worksheets/sheet3.xml")
    other = c["Diğer Maliyetler"]
    assert other[("D", 2)] == "örnek satır" and other[("B", 3)] == "İşçilik"        # örnek satırlara dokunulmadı
    assert (other[("B", 4)], other[("C", 4)]) == ("Diğer", "Lisans Gereksinimi")
    assert ("E", 4) not in other and ("F", 4) not in other          # F / G maliyet: boş
    assert re.findall(r'<c r="G4".*?</c>', zipfile.ZipFile(tmp_path / "o.xlsx").read("xl/worksheets/sheet4.xml").decode())[0] \
        == re.findall(r'<c r="G4".*?</c>', zipfile.ZipFile(tpl).read("xl/worksheets/sheet4.xml").decode())[0]
    tk = c["Teknik Açıklamalar"]
    assert tk[("B", 4)] == "Siemens maddesi 1." and tk[("D", 4)] == "Müşteri maddesi 1." and tk[("F", 4)] == "Kapsam dışı 1."
    assert tk[("B", 5)] == "Siemens maddesi 2." and ("D", 5) not in tk
    assert tk[("A", 4)] == "1"
    assert not res.leftover


def test_fill_old_layout(tmp_path):
    tpl = _old(tmp_path / "old.xlsx")
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    c = read_cells(tmp_path / "o.xlsx")
    prod = c["Parts List - Pricing"]
    assert prod[("B", 2)] == "6ES7651-5AX78-0YK5" and prod[("C", 2)] == "2" and prod[("D", 2)] == "Engineering upgrade paketi"
    assert ("B", 4) not in prod and "halef belirlenemedi" in prod[("D", 4)]       # düz değer düzeninde de MLFB uydurulmaz
    assert _formulas(tpl, "xl/worksheets/sheet1.xml") == _formulas(tmp_path / "o.xlsx", "xl/worksheets/sheet1.xml")   # fiyat formülleri aynı
    assert c["Mühendislik"][("D", 2)].startswith("PCS 7")                         # 'Text' başlıklı sütun
    kap = c["Teklif Kapsamı"]
    assert kap[("B", 2)] == "Siemens maddesi 1." and kap[("B", 4)] == "Müşteri: Müşteri maddesi 1."
    assert kap[("B", 5)] == "Kapsam dışı: Kapsam dışı 1."
    assert any("Mühendislik" in w or "aktivite" in w or "satır" in w for w in res.warnings) or not res.leftover


def test_fill_overflow_goes_to_leftover(tmp_path):
    tpl = _old(tmp_path / "old.xlsx")
    d = _draft()
    d.products = [Product(f"6ES7651-5AX78-0YK{i}", 1, "x", "y") for i in range(9)]
    res = pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    assert res.leftover and any("boş satır kalmadı" in w for w in res.warnings)


def test_formula_cell_never_overwritten(tmp_path):
    """Ürün Listesi B formülü Proje'ye bağlanamıyorsa (bilinmeyen biçim) hücre ezilmez, uyarı verilir."""
    prod = {1: {"A": "Poz.", "B": "MLFB", "C": "Adet", "D": "Ürün Açıklaması"}}
    for r in range(2, 4):
        prod[r] = {"A": f"{r:04d}", "B": ("f", "VLOOKUP(A2,X1:Y9,2)", "x"), "C": ("f", "1+1", 2), "D": None}
    tpl = _book(tmp_path / "t.xlsx", [("Ürün Listesi - Fiyatlama", _sheet(prod), False)])
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    assert res.written.get("ürün", 0) == 0
    assert _formulas(tpl, "xl/worksheets/sheet1.xml") == _formulas(tmp_path / "o.xlsx", "xl/worksheets/sheet1.xml")
    assert res.warnings


def test_template_error_is_clean(tmp_path):
    bad = tmp_path / "x.xlsx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(pricing.TemplateError):
        pricing.fill_template(_draft(), bad, tmp_path / "o.xlsx")


# ---------------------------------------------------------------- taslak (analizden)
@pytest.fixture(scope="module")
def demo_an(tmp_path_factory):
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.demo import build_demo_project
    from pcs7_analyzer.source import open_source
    root = build_demo_project(tmp_path_factory.mktemp("demo"))
    with open_source(root, lambda m: None) as s:
        return analyze_source(s, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


def test_draft_from_demo(demo_an):
    d = pricing.build_draft(demo_an, {})
    from pcs7_analyzer import licenses
    known = {r.mlfb for r in licenses._rows()}
    lic = [p for p in d.products if p.group.startswith("Lisans upgrade")]
    assert lic and all(p.mlfb in known for p in lic)                       # MLFB yalnız repo verisinden
    unknown_qty = [p for p in lic if p.qty is None]
    assert unknown_qty and any(p.desc in " ".join(t for t, _a in d.confirm) or p.desc in a for t, a in d.confirm
                               for p in unknown_qty)                      # adet bilinmiyor: boş + teyit
    hw = [p for p in d.products if p.group == pricing.GROUP_HW]
    assert hw and all(p.mlfb == "" and "halef belirlenemedi" in p.desc for p in hw)        # halef tahmini yok
    assert d.technical.siemens and d.technical.customer and d.technical.out_of_scope
    assert any("Müşteri" in x for x in d.technical.customer)


def test_draft_user_cells_have_no_uncertainty_or_price_words(demo_an, tmp_path):
    d = pricing.build_draft(demo_an, {})
    user = [p.desc for p in d.products] + [e.desc for e in d.engineering] + d.technical.siemens + d.technical.customer \
        + d.technical.out_of_scope + [x[2] for x in d.other_costs]
    bad = re.compile(r"çıkarım|heuristic|tahmini|teyit edilmeli|€|fiyat|price|maliyet", re.I)
    assert not [t for t in user if bad.search(t)]
    out = pricing.write_draft(d, tmp_path / "t.xlsx")
    sheets = read_cells(out)
    # yeni sayfa yok: yalnız şablondaki sayfa adları; Dayanak / Teyit ayrı dosyada
    assert set(sheets) == {"Ürün Listesi - Fiyatlama", "Mühendislik", "Diğer Maliyetler", "Teknik Açıklamalar", "Proje"}
    for name in sheets:
        assert not any(bad.search(v) for v in sheets[name].values())


def test_effort_default_and_override(demo_an):
    d = pricing.build_draft(demo_an, {})
    """Saat HESAPLANMAZ (ekip girer): Hours hep boş; analiz parametreleri Description'da, tam liste Dayanak notunda."""
    d = pricing.build_draft(demo_an, {})
    byid = {e.id: e for e in d.engineering}
    assert all(e.hours is None for e in d.engineering)
    up = byid["proje_upgrade"]
    assert "PCS 7 projesi upgrade (ofis çalışması) — " in up.desc and "AS" in up.desc and "V10.0 SP2" in up.desc
    assert "saat boş (ekip hesaplar)" in up.note and "adam-gün" not in up.note
    first = next(e for e in d.engineering if e.type == "Engineering")                  # PO sayıları ilk Engineering satırında
    assert re.search(r"AS RT PO (\d+|belirlenemedi|belirlenmedi) · OS PO", first.desc)
    assert not re.search(r"paket|PO100|×", first.desc)                                  # Description'da yalnız sayılar
    assert any(t == "Yolculuk" for t, _ in d.confirm)
    assert up.tip.startswith("Ekip referansı") and "Kişi" not in up.tip
    off = pricing.build_draft(demo_an, {"teklif_oneri_notlari": False})
    assert all(not e.tip for e in off.engineering)
    d2 = pricing.build_draft(demo_an, {"fiyatlama_efor": {"as_basina_gun": 14}, "fiyatlama_saat": {"opc_konfig": {"sabit": 8}}})
    assert all(e.hours is None for e in d2.engineering)                                 # eski efor / saat ayarları etkisiz


def test_full_license_mode_and_missing_po(demo_an, monkeypatch):
    monkeypatch.setattr(pricing, "_po_needs", lambda an: {})
    d = pricing.build_draft(demo_an, {"fiyatlama_lisans_modu": "tam"})
    assert not any("PO" in p.desc and "Runtime" in p.desc for p in d.products)          # PO bilinmiyor: satır yok
    assert any(p.group == "Lisans (tam)" for p in d.products) or any("Tam lisans" in t for t, _ in d.confirm)
    monkeypatch.setattr(pricing, "_po_needs", lambda an: {"as": [371], "os": [1000, 120]})
    # Kullanıcı kararı 2026-12-14: PO paket kalemlerine çevrilir; yalnız yeni lisans yazılan durumda (upgrade modunda yok)
    d = pricing.build_draft(demo_an, {"fiyatlama_lisans_modu": "upgrade"})
    assert not any(p.kind == "PO paketi" for p in d.products)
    assert d.po_notes == ["AS RT PO: 371", "OS PO: 1000", "OS PO: 120"]
    first = next(e for e in d.engineering if e.type == "Engineering")
    assert "AS RT PO 371 · OS PO 1120" in first.desc
    d = pricing.build_draft(demo_an, {"fiyatlama_lisans_modu": "tam"})
    po = {p.mlfb: p.qty for p in d.products if p.kind == "PO paketi"}
    assert po and all(q for q in po.values())
    assert any(t == "PO paketi rezervi" for t, _a in d.confirm)
    assert any(k == "PO paketleri" and "Rezerv %20" in v for k, v in d.ister_notes)


def test_outputs_and_cli(demo_an, tmp_path):
    tpl = _v11(tmp_path / "tpl.xlsx")
    logs = []
    out = tmp_path / "o"
    out.mkdir()
    paths = pricing.write_outputs(demo_an, out, {}, None, tpl, logs.append)
    names = {p.name for p in paths}
    assert names == {"teklif_taslak.xlsx", "teklif_dayanak.xlsx", "teklif_proje.csv"}
    filled = read_cells(out / "teklif_taslak.xlsx")
    assert filled["Proje"][("D", 5)].startswith("6ES7") and "Dayanak" not in filled     # Dayanak şablona eklenmez
    assert {"Dayanak", "Risk girdileri", "Teyit"} <= set(read_cells(out / "teklif_dayanak.xlsx"))
    out2 = tmp_path / "o2"
    out2.mkdir()
    pricing.write_outputs(demo_an, out2, {}, "Test A.Ş.", None, logs.append)           # şablonsuz taslak: aynı ad
    assert not {"Dayanak", "Teyit", "Risk girdileri"} & set(read_cells(out2 / "teklif_taslak.xlsx"))   # yeni sayfa yok
    assert {"Dayanak", "Teyit"} <= set(read_cells(out2 / "teklif_dayanak.xlsx"))
    # bozuk şablon taslağı engellemez
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"zip degil")
    out3 = tmp_path / "o3"
    out3.mkdir()
    pricing.write_outputs(demo_an, out3, {}, None, bad, logs.append)
    assert (out3 / "teklif_taslak.xlsx").exists()


def test_cli_teklif_subcommand(tmp_path):
    from pcs7_analyzer import cli
    from pcs7_analyzer.demo import build_demo_project
    root = build_demo_project(tmp_path / "d")
    tpl = _v11(tmp_path / "tpl.xlsx")
    out = tmp_path / "out"
    assert cli.main(["teklif", str(root), "--template", str(tpl), "-o", str(out), "--customer", "Test"]) == 0
    assert (out / "teklif_taslak.xlsx").exists() and (out / "teklif_dayanak.xlsx").exists()
    assert cli.main(["fiyatlama", str(root), "-o", str(tmp_path / "out2")]) == 0


def test_demo_run_writes_offer_files(tmp_path):
    from pcs7_analyzer import cli
    assert cli.main(["--demo", str(tmp_path / "demo")]) == 0
    rep = tmp_path / "demo" / "rapor"
    assert (rep / "teklif_taslak.xlsx").exists() and (rep / "teklif_dayanak.xlsx").exists()
    assert "teklif_taslak.xlsx" in (rep / "index.html").read_text(encoding="utf-8")
    assert "0 HATA" in (rep / "qa_report.md").read_text(encoding="utf-8") or "HATA" not in \
        "".join(l for l in (rep / "qa_report.md").read_text(encoding="utf-8").splitlines() if l.startswith("| HATA"))


# ---------------------------------------------------------------- ayarlar / katalog / değerlendirme
def test_settings_dict_keys(tmp_path, monkeypatch):
    from pcs7_analyzer import settings
    f = tmp_path / "team.json"
    f.write_text(json.dumps({"fiyatlama_saat": {"x": {"sabit": 1}}, "fiyatlama_efor": {"as_basina_gun": 5},
                             "teklif_oneri_notlari": False,
                             "fiyatlama_teslim": "goods", "fiyatlama_sablon": "sablon.xlsx", "author": 3}), encoding="utf-8")
    monkeypatch.setenv("PCS7_ANALYZER_TEAM_SETTINGS", str(f))
    st = settings.load()
    assert "fiyatlama_saat" not in st and "fiyatlama_efor" not in st                    # saat hesabı kaldırıldı
    assert st["teklif_oneri_notlari"] is False
    assert st["fiyatlama_teslim"] == "goods" and Path(st["fiyatlama_sablon"]).is_absolute()
    assert "author" not in st                                                           # tür uyuşmazsa atlanır


def test_delivery_setting_goods(demo_an):
    on = [p.mlfb for p in pricing.build_draft(demo_an, {}).products if p.group.startswith("Lisans upgrade")]
    gd = [p.mlfb for p in pricing.build_draft(demo_an, {"fiyatlama_teslim": "goods"}).products
          if p.group.startswith("Lisans upgrade")]
    assert on and gd and on != gd


def test_catalog_ignores_price_columns(tmp_path):
    csv_p = tmp_path / "k.csv"
    csv_p.write_text("MLFB,Description,List Price\n6ES7999-0AA00-0AA0,Sentetik modül,12345\n", encoding="utf-8")
    cat = catalog.load(csv_p)
    assert cat[catalog.key("6ES7999-0AA00-0AA0")] == "Sentetik modül"
    assert "12345" not in " ".join(cat.values())
    x = _book(tmp_path / "k.xlsx", [("Katalog", _sheet({1: {"A": "MLFB", "B": "Açıklama", "C": "Fiyat"},
                                                      2: {"A": "6ES7999-0BB00-0AA0", "B": "Sentetik 2", "C": 99}}), False)])
    assert catalog.load(x)[catalog.key("6ES7999-0BB00-0AA0")] == "Sentetik 2"
    assert catalog.describe("6ES7651-5AX78-0YK5")                                       # yerleşik veriden açıklama


def test_xlsxread_skips_hidden_and_price_sheets(tmp_path):
    p = _v11(tmp_path / "t.xlsx")
    sheets = read_cells(p)
    assert "Fiyatlar" not in sheets
    assert "Fiyatlar" in read_cells(p, include_hidden=True, include_price_sheets=True)


def test_eval_classify_and_compare(tmp_path):
    assert ev.classify("6ES7651-5AX78-0YK5") == "upgrade lisans paketi"
    assert ev.classify("6ES7653-2BA00-0XH5") == "PO paketi"
    assert ev.classify("6GK1716-0HB18-0AK1") == "REDCONNECT-CP"
    assert ev.classify("6ES7833-1CC46-0YK5") == "opsiyon yazılım"
    assert ev.classify("6GK5208-0BA00-2AC2") == "network"
    assert ev.classify("6ES7 321-1BL00-0AA0") == "HW değişimi"
    res = ev.compare([("6ES7651-5AX78-0YK5", 1), ("6ES7652-5BX78-0YK0", 1)], [("6ES7651-5AX78-0YK5", 2), ("6GK1716-0HB18-0AK1", 1)])
    assert res["upgrade lisans paketi"]["eşleşen"] and res["upgrade lisans paketi"]["adet_farkı"]
    assert res["REDCONNECT-CP"]["eksik"] and res["upgrade lisans paketi"]["fazla"]
    assert 0 < ev.coverage(res) < 100
    # gerçek teklif tek başına sınıflandırılır (Proje sayfası girişi; fiyat sayfası okunmaz)
    proje = {4: {"D": "MLFB", "E": "Qty"}, 5: {"D": "6ES7651-5AX78-0YK5", "E": 2}, 6: {"D": "0", "E": 1}}
    x = _book(tmp_path / "real.xlsx", [("Proje", _sheet(proje), False)])
    assert ev.read_offer_items(x) == [("6ES7651-5AX78-0YK5", 2)]
    assert "upgrade lisans paketi" in ev.render_md(None, ev.read_offer_items(x))


# ---------------------------------------------------------------- tek teklif dosyası, otomatik şablon, CSV, OS Server
def test_auto_template_pick_newest(demo_an, tmp_path, monkeypatch):
    import os
    from pcs7_analyzer import settings
    d = tmp_path / "exe"
    d.mkdir()
    old = _v11(d / "Fiyatlama_Teklif_v10.xlsx")
    new = _v11(d / "fiyatlama_v11.xlsx")
    _v11(d / "~$Fiyatlama_v12.xlsx")                       # Office geçici dosyası sayılmaz
    os.utime(old, (1_000_000, 1_000_000))
    os.utime(new, (2_000_000, 2_000_000))
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [d])
    logs = []
    assert settings.find_offer_template(logs.append) == new and any("en yenisi" in m for m in logs)
    out = tmp_path / "o"
    out.mkdir()
    paths = pricing.write_outputs(demo_an, out, {}, None, None, logs.append)           # şablon verilmedi: otomatik bulunur
    assert {p.name for p in paths} == {"teklif_taslak.xlsx", "teklif_dayanak.xlsx", "teklif_proje.csv"}
    assert read_cells(out / "teklif_taslak.xlsx")["Proje"][("D", 5)].startswith("6ES7")   # şablon dolduruldu (v11 düzeni)
    # ayardaki yol kayıpsa otomatik şablona düşer
    out2 = tmp_path / "o2"
    out2.mkdir()
    pricing.write_outputs(demo_an, out2, {"fiyatlama_sablon": str(tmp_path / "yok.xlsx")}, None, None, logs.append)
    assert "Proje" in read_cells(out2 / "teklif_taslak.xlsx") and any("bulunamadı" in m for m in logs)
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])
    assert settings.find_offer_template() is None


def test_project_csv_format(tmp_path):
    d = _draft()
    d.customer = "Test; \"A.Ş.\""
    d.products[0].desc = 'Paket; "özel"'
    p = pricing.write_project_csv(d, tmp_path / "teklif_proje.csv")
    raw = p.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    import csv
    import io
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), delimiter=";"))
    assert all(len(r) == 15 for r in rows)
    assert rows[0][0] == "DI CS Project Team" and rows[1][0] == "Project " and rows[1][1] == f": {d.customer}"
    assert rows[2][0] == "SD or STR "
    assert rows[3][:12] == ["Position", "Item Group Number 1", "Product Description", "MLFB", "Qty", "Unit", "Exwork",
                            "Delivery Time", "Order Code", "Status 1", "Status 2", "Status 3"]
    assert rows[4][:6] == ["0010", "Lisans upgrade V9.x→V10.0", 'Paket; "özel"', "6ES7651-5AX78-0YK5", "2", "Piece(s)"]
    assert rows[5][0] == "0020" and rows[5][4] == "" and rows[5][5] == "Piece(s)"          # adet bilinmiyor: boş
    assert len(rows) == 4 + len(d.products)


def _certain_roles(an):
    import copy
    an2 = copy.copy(an)
    an2.os_projects = [copy.copy(o) for o in an.os_projects]
    for o in an2.os_projects:
        o.role_note = ""
    return an2


def test_os_server_qty_is_server_plus_standby(demo_an):
    """Redundant çift (OS_SRV1 + OS_SRV1_StBy) = 2 server upgrade paketi. Rolü belirsiz OS (OS1000 'rolü teyit') client adedini
    boş bırakır; nedeni teyitte yazılır. Rol belirsizliği giderilirse client = 4 (OS1000 + OSC01-03)."""
    d = pricing.build_draft(demo_an, {})
    srv = [p for p in d.products if "OS Server Upgrade" in p.desc]
    assert srv and all(p.qty == 2 for p in srv)
    cli = [p for p in d.products if "OS Client/SFC" in p.desc]
    assert cli and all(p.qty is None for p in cli)
    assert any("OS Client" in a and "Neden:" in a and "OS1000" in a for t, a in d.confirm)
    d2 = pricing.build_draft(_certain_roles(demo_an), {})
    srv2 = [p for p in d2.products if "OS Server Upgrade" in p.desc]
    assert srv2 and all(p.qty == 2 for p in srv2)                                      # OS_SRV1 + OS_SRV1_StBy
    assert all(p.qty == 4 for p in d2.products if "OS Client/SFC" in p.desc)
    # Upgrade modu: redundant çift = 2 OS Server upgrade paketi; ayrı Server Redundancy lisansı yazılmaz (çift sayım; katalog s. 16/5)
    assert not [p for p in d2.products if "Redundancy" in p.desc]
    assert any(t == "OS Server Redundancy" for t, _a in d2.confirm)
    assert any("Redundant OS server: 1 standby" in n for n in d2.info_notes)
    d3 = pricing.build_draft(_certain_roles(demo_an), {"fiyatlama_lisans_modu": "tam"})
    red = [p for p in d3.products if "Redundancy" in p.desc]
    assert red and red[0].qty == 1                                                      # tam modda: standby (çift) sayısı


def _no_standby(an):
    """Standby rolünü server yap: redundant olmayan 2 server (OS Server tam lisansı satırı için)."""
    an2 = _certain_roles(an)
    for o in an2.os_projects:
        if o.role == "standby":
            o.role = "server"
    return an2


def test_full_mode_os_server_from_item_table(demo_an):
    """Tam lisans modu: OS Server MLFB'si katalog tablosundan (artık 'katalog gerekli' yok); teslim ayarına uyar."""
    an2 = _no_standby(demo_an)
    d = pricing.build_draft(an2, {"fiyatlama_lisans_modu": "tam"})
    row = next(p for p in d.products if p.mlfb == "6ES7658-2BA78-0YH0")
    assert row.qty == 2 and row.group == "Lisans (tam)" and row.kind == "tam lisans" and "s. 5/9" in row.reason
    assert not any("katalog gerekli" in t for t, _a in d.confirm)
    assert any(a.startswith("Mevcut lisanslar geçerli değilse (lisans seri numarası doğrulanamazsa) tam lisans modu seçilmeli")
               for _t, a in d.confirm)
    d = pricing.build_draft(an2, {"fiyatlama_lisans_modu": "tam", "fiyatlama_teslim": "goods"})
    assert any(p.mlfb == "6ES7658-2BA78-0YA0" for p in d.products)
    assert all(p.mlfb for p in d.products if p.group == "Lisans (tam)")


def test_full_mode_redundant_pair_uses_server_redundancy(demo_an):
    """Redundant çift: Server Redundancy tam lisansı (2 kurulum) x standby sayısı; OS Server satırı çift sayılmaz."""
    an2 = _certain_roles(demo_an)
    d = pricing.build_draft(an2, {"fiyatlama_lisans_modu": "tam"})
    red = [p for p in d.products if p.mlfb == "6ES7652-3BA78-2YH0"]
    assert len(red) == 1 and red[0].qty == 1
    assert not any(p.mlfb == "6ES7658-2BA78-0YH0" for p in d.products)
    assert any(t == "OS Server Redundancy: upgrade paketi yok" for t, _a in d.confirm)


def test_upgrade_mode_redundancy_not_written_full_mode_writes_it(demo_an):
    """Katalogda V9.x -> V10.0 Redundancy upgrade paketi yok. Upgrade modunda redundant çift server + standby adedinde OS Server
    upgrade paketiyle karşılanır (katalog s. 16/5; gerçek 'yalnız upgrade' teklif kalıbı), ayrı Redundancy satırı yazılmaz.
    Tam lisans modunda tam Server Redundancy lisansı yazılır."""
    assert not any("redundan" in r.package.lower() for r in licenses._rows())
    d = pricing.build_draft(_certain_roles(demo_an), {})
    assert not [p for p in d.products if "Redundancy" in p.desc]
    d = pricing.build_draft(_certain_roles(demo_an), {"fiyatlama_lisans_modu": "tam"})
    assert [p.mlfb for p in d.products if "Redundancy" in p.desc] == ["6ES7652-3BA78-2YH0"]


def test_pre_v8_project_gets_note_not_old_packages(demo_an):
    """V8 öncesi proje: 2024 katalogda kademe paketi yok -> Teyit; eski (2023 örneği) paket MLFB'leri ürün listesine yazılmaz."""
    import copy
    import csv
    an2 = copy.copy(demo_an)
    an2.pcs7_family = "V7.1"
    d = pricing.build_draft(an2, {})
    assert any(t == "Proje V8 öncesi" and "upgrade paketi yok" in a for t, a in d.confirm)
    with pricing.ITEMS.open(encoding="utf-8", newline="") as f:
        old = {r["mlfb"] for r in csv.DictReader(f) if r["from_version"] in ("V6.x", "V7.1")}
    assert old and not any(p.mlfb in old for p in d.products)


def test_redconnect_not_added_only_info_in_basis(demo_an):
    """REDCONNECT / CP 1623 ürün listesine otomatik eklenmez; H-AS varsa yalnız Dayanak bilgi satırı."""
    d = pricing.build_draft(_certain_roles(demo_an), {"fiyatlama_lisans_modu": "tam"})
    assert not any(p.mlfb.startswith(("6GK1716", "6GK1162")) or "REDCONNECT" in p.desc or "CP 1623" in p.desc for p in d.products)
    assert not any("CP 1623" in t for t, _a in d.confirm)
    rows = pricing._basis_rows(d)
    info = [r for r in rows if r[0] == "Bilgi"]
    assert d.info_notes == [r[1] for r in info]
    for n in d.info_notes:
        assert n.startswith("H-system AS'e bağlanan OS PC sayısı: ") and "IPC spec'ine göre" in n


def test_f_system_signature_only_on_customer_side():
    from pcs7_analyzer.pricing import _texts
    sie = [x["text"] for x in _texts()["technical"]["siemens"]]
    cus = [x["text"] for x in _texts()["technical"]["customer"]]
    assert not any("safety imzası" in t for t in sie) and any("safety imza" in t for t in cus)


# ---------------------------------------------------------------- gerçek teklif karşılaştırması düzeltmeleri
def _single_an(an, copies=0, opc_os=1, confidence="low", f_system=False):
    """Tek OS projesi (SETTINGS.OM ProjectType=1: role 'server', license_role 'single'), ES OS projesi adında ES / ENG yok."""
    import copy
    import dataclasses
    base = next(o for o in an.os_projects if o.role == "server" and o.in_es)
    ss = copy.copy(base)
    ss.license_role, ss.role_note, ss.opc, ss.sfc = "single", "", ["opc/dataaccess"], {"filled": True}
    oss = [ss]
    for _ in range(copies):
        c = copy.copy(ss)
        c.in_es = False
        oss.append(c)
    for i in range(1, opc_os):
        o2 = copy.copy(ss)
        o2.info = dataclasses.replace(ss.info, path=f"MP/SS{i + 1}")
        oss.append(o2)
    an2 = copy.copy(an)
    an2.os_projects, an2.pcs7_family, an2.pcs7_family_confidence = oss, "V8.1", confidence
    if f_system:
        f0 = copy.copy(an.block_folders[0])
        f0.features = list(f0.features) + ["F-System"]
        an2.block_folders = [f0] + list(an.block_folders[1:])
    return an2


def test_single_station_role_kept_for_license_and_server_for_structure(demo_an):
    an2 = _single_an(demo_an)
    assert an2.os_projects[0].role == "server"                                   # OS yapısı: server
    d = pricing.build_draft(an2, {})
    assert not any("OS Server Upgrade" in p.desc for p in d.products)
    single = [p for p in d.products if "OS Single Station Upgrade" in p.desc]
    assert single and all(p.qty == 1 for p in single)
    assert {"6ES7652-5AX78-0YK0", "6ES7652-5AX68-0YK0"} <= {p.mlfb for p in single}
    assert any(t == "OS Single Station adedi" and "redundant çift ise adet 2 (Single Station Redundancy)" in a for t, a in d.confirm)


def test_single_station_pair_evidence_gives_two(demo_an):
    d = pricing.build_draft(_single_an(demo_an, copies=2), {})
    single = [p for p in d.products if "OS Single Station Upgrade" in p.desc]
    assert single and all(p.qty == 2 for p in single)
    assert not any(t == "OS Single Station adedi" for t, _a in d.confirm)


def test_single_station_netpro_evidence(demo_an):
    from types import SimpleNamespace
    an2 = _single_an(demo_an)
    name = an2.os_projects[0].info.name
    an2.netpro = SimpleNamespace(pc_stations=[SimpleNamespace(name=name), SimpleNamespace(name=name.lower()), SimpleNamespace(name="X")])
    assert licenses.counts_from_analysis(an2).counts["os_single"] == 2


def test_engineering_qty_one_without_es_named_os(demo_an):
    an2 = _single_an(demo_an)
    assert not any(o.role == "es" for o in an2.os_projects)
    assert licenses.counts_from_analysis(an2).counts["es"] == 1
    eng = [p for p in pricing.build_draft(an2, {}).products if "Engineering Upgrade" in p.desc]
    assert eng and all(p.qty == 1 for p in eng)


def test_no_client_row_without_clients_but_kept_when_role_unknown(demo_an):
    import copy
    d = pricing.build_draft(_single_an(demo_an), {})
    assert not any("OS Client" in p.desc for p in d.products)
    unk = _single_an(demo_an)
    c = copy.copy(unk.os_projects[0])
    c.license_role, c.role, c.role_note = "", "client", "rol proje adından belirlenemedi, client olarak sınıflandırıldı"
    unk.os_projects = unk.os_projects + [c]
    cli = [p for p in pricing.build_draft(unk, {}).products if "OS Client/SFC" in p.desc]
    assert cli and all(p.qty is None for p in cli)                                # satır kalır, adet boş + Teyit


def test_sfc_visu_full_license_only_in_full_mode(demo_an):
    an2 = _single_an(demo_an)
    d = pricing.build_draft(an2, {})
    assert not any(p.mlfb in ("6ES7652-0XD78-2YB5", "6ES7652-0XD78-2YH5") for p in d.products)
    assert any(t == "SFC Visualization lisansı" and "upgrade paketiyle yükseltilir; adet License Information'dan" in a
               for t, a in d.confirm)
    # Tam mod (kullanıcı kararı 2026-12-14): adet backup'tan çıkmaz ([7] 6.3, client başına) -> ürün satırı yok, teyit + üst sınır
    full = pricing.build_draft(an2, {"fiyatlama_lisans_modu": "tam"})
    assert not any(p.mlfb == "6ES7652-0XD78-2YH5" for p in full.products)
    assert any(t == "SFC Visualization adedi" and "üst sınır" in a for t, a in full.confirm)


def test_f_systems_not_in_product_list_only_confirm(demo_an):
    d = pricing.build_draft(_single_an(demo_an, f_system=True), {})
    assert not any("F Systems" in p.desc for p in d.products)
    assert any(t == "S7 F Systems" and "katalogda V6.3→V6.4 paketi yok" in a for t, a in d.confirm)


def test_opc_qty_one_single_os_else_blank(demo_an):
    d1 = pricing.build_draft(_single_an(demo_an), {})
    opc = [p for p in d1.products if p.mlfb.startswith("6ES7658-0HX78")]
    assert opc and opc[0].qty == 1
    assert "OPC lisansı tek istasyon için seçilmiştir." in d1.technical.siemens
    d2 = pricing.build_draft(_single_an(demo_an, opc_os=2), {})
    opc2 = [p for p in d2.products if p.mlfb.startswith("6ES7658-0HX78")]
    assert opc2 and opc2[0].qty is None
    assert "OPC lisansı tek istasyon için seçilmiştir." not in d2.technical.siemens
    assert any(t == "OpenPCS 7 adedi" for t, _a in d2.confirm)


def test_uncertain_family_written_as_v8x(demo_an):
    d = pricing.build_draft(_single_an(demo_an, confidence="low"), {})
    assert any("PCS 7 V8.x projesi" in t for t in d.technical.siemens) and not any("V8.1" in t for t in d.technical.siemens)
    up = next(e for e in d.engineering if e.id == "proje_upgrade")
    assert "V8.x → V10.0 SP2" in up.desc and "Single 1" in up.desc
    d2 = pricing.build_draft(_single_an(demo_an, confidence="high"), {})
    assert any("PCS 7 V8.1 projesi" in t for t in d2.technical.siemens)


def test_template_found_in_sablon_subfolder(tmp_path, monkeypatch):
    from pcs7_analyzer import settings
    (tmp_path / "sablon").mkdir()
    _v11(tmp_path / "sablon" / "Fiyatlama_v11.xlsx")
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [tmp_path, tmp_path / "sablon"])
    assert settings.find_offer_template().name == "Fiyatlama_v11.xlsx"
    assert "katalog_yolu" not in settings.KEYS
