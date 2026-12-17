"""WP-T2: ürün grupları (Item Group yalnız grup başında), 'Opsiyon olarak' (Opsiyon-n), R13 tipi Proje düzeni, extra_sheets bağlantısı.
SENTETİK şablonlar (testte üretilir); müşteri verisi / fiyat yok."""
import csv
import re
import zipfile
from pathlib import Path

import pytest

from pcs7_analyzer import isterler, pricing
from pcs7_analyzer.isterler import Isterler
from pcs7_analyzer.offer.xlsxread import read_cells
from pcs7_analyzer.pricing import EngRow, PricingDraft, Product, Technical
from tests.test_pricing import PRICE_SENTINEL, _book, _sheet, demo_an  # noqa: F401  (demo_an: fixture)


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


def _prods(groups: list[str]) -> list[Product]:
    return [Product(f"6ES7000-0AA00-{i:04d}", i + 1, f"Ürün {i}", "neden", [], g) for i, g in enumerate(groups)]


GROUPS7 = ["G1", "G1", "G2", "G2", "G2", "G3", "G3"]


def _draft(groups=GROUPS7, extra=None) -> PricingDraft:
    return PricingDraft("Müşteri", _prods(groups), [EngRow("a", "Engineering", None, "iş", "")], Technical(["s"], ["m"], ["k"]),
                        [], [], [], extra=extra)


def _template(path: Path, cols: dict[str, str], n: int = 9, team_cols: bool = False, extra_sheets=()) -> Path:
    """Parts List (formüller Proje'yi gösterir) + Proje (başlık sütunları cols ile) + fiyat sentinelli Sheet1 / düz Sheet2."""
    prod = {1: {"A": "Poz.", "B": "MLFB", "C": "Adet", "D": "Ürün Açıklaması", "H": "Price"}}
    for r in range(2, n + 2):
        p = r + 3
        prod[r] = {"A": f"{(r - 1) * 10:04d}", "B": ("f", f'IF(Proje!{cols["mlfb"]}{p}&lt;&gt;0,Proje!{cols["mlfb"]}{p},"")', ""),
                   "C": ("f", f'IF(Proje!{cols["qty"]}{p}&lt;&gt;0,Proje!{cols["qty"]}{p},"")', ""), "D": None,
                   "H": ("f", f"{PRICE_SENTINEL}{r}", 0)}
    head = {cols["pos"]: "Position", cols["group"]: "Item Group Number 1", cols["desc"]: "Product Description",
            cols["mlfb"]: "MLFB", cols["qty"]: "Qty", cols["unit"]: "Unit"}
    if team_cols:
        head.update({"B": "Faz", "C": "Sevk Durumu", "L": "Status 1", "M": "Status 2", "N": "Status 3"})
    proje = {1: {"A": "DI CS Project Team"}, 2: {"A": "Project"}, 4: head}
    for r in range(5, n + 5):
        row = {c: None for c in head if c != cols["pos"]}
        row[cols["pos"]] = ("f", "(ROW()-4)*10", (r - 4) * 10)
        proje[r] = row
    sheets = [("Parts List - Pricing", _sheet(prod), False), ("Proje", _sheet(proje), False),
              ("Sheet1", _sheet({1: {"A": "Fiyat", "B": ("f", PRICE_SENTINEL, 99)}}), False),
              ("Sheet2", _sheet({1: {"A": "x", "B": 1}}), False)]
    sheets += list(extra_sheets)
    return _book(path, sheets)


STD = {"pos": "A", "group": "B", "desc": "C", "mlfb": "D", "qty": "E", "unit": "F"}
R13 = {"pos": "A", "group": "D", "desc": "E", "mlfb": "F", "qty": "G", "unit": "H"}


def _group_cells(cells, col: str, n: int):
    return [cells.get((col, r)) for r in range(5, 5 + n)]


def test_group_only_on_first_row_of_group_template(tmp_path):
    tpl = _template(tmp_path / "t.xlsx", STD)
    pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    proje = read_cells(tmp_path / "o.xlsx")["Proje"]
    g = _group_cells(proje, "B", 7)
    assert g == ["G1", None, "G2", None, None, "G3", None]
    assert sum(1 for v in g if v) == 3
    assert proje[("D", 11)].startswith("6ES7000") and proje[("E", 11)] == "7"     # tüm ürünler yazıldı


def test_group_only_on_first_row_in_csv_and_plain_draft(tmp_path):
    d = _draft()
    p = pricing.write_project_csv(d, tmp_path / "p.csv")
    with p.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, delimiter=";"))[4:]
    assert [r[1] for r in rows] == ["G1", "", "G2", "", "", "G3", ""]
    pricing.write_draft(d, tmp_path / "w.xlsx")
    proje = read_cells(tmp_path / "w.xlsx")["Proje"]
    assert [proje.get(("B", r)) for r in range(5, 12)] == ["G1", None, "G2", None, None, "G3", None]
    assert [r[0] for r in pricing._project_rows(d)[4:]] == [10, 20, 30, 40, 50, 60, 70]


def test_non_adjacent_groups_become_adjacent(tmp_path):
    items = _prods(["A", "B", "A", "C", "B"])
    out = pricing._order_groups(items)
    assert [p.group for p in out] == ["A", "A", "B", "B", "C"]
    assert [p.mlfb[-4:] for p in out] == ["0000", "0002", "0001", "0004", "0003"]       # grup içi sıra kararlı


def test_r13_layout_writes_only_target_columns(tmp_path):
    tpl = _template(tmp_path / "t.xlsx", R13, team_cols=True)
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    cells = read_cells(tmp_path / "o.xlsx")["Proje"]
    assert [cells.get(("D", r)) for r in range(5, 12)] == ["G1", None, "G2", None, None, "G3", None]     # grup -> D, grup başında
    assert cells[("F", 5)].startswith("6ES7000") and cells[("G", 5)] == "1" and cells[("E", 5)] == "Ürün 0"
    for col in "BCLMN":                                                  # Faz / Sevk / Status: ekip doldurur
        assert all((col, r) not in cells for r in range(5, 14)), col
    assert any("Faz / Sevk Durumu / Status" in w for w in res.warnings)
    assert res.written["ürün"] == 7
    with zipfile.ZipFile(tpl) as a, zipfile.ZipFile(tmp_path / "o.xlsx") as b:
        assert a.read("xl/worksheets/sheet3.xml") == b.read("xl/worksheets/sheet3.xml")     # Sheet1 (fiyat formülü)
        assert a.read("xl/worksheets/sheet4.xml") == b.read("xl/worksheets/sheet4.xml")     # Sheet2
        fa = re.findall(r"<f\b[^>]*>.*?</f>", a.read("xl/worksheets/sheet1.xml").decode())
        fb = re.findall(r"<f\b[^>]*>.*?</f>", b.read("xl/worksheets/sheet1.xml").decode())
        assert fa and fa == fb                                           # Parts List formülleri korunur
        pa = re.findall(r"<f\b[^>]*>.*?</f>", a.read("xl/worksheets/sheet2.xml").decode())
        pb = re.findall(r"<f\b[^>]*>.*?</f>", b.read("xl/worksheets/sheet2.xml").decode())
        assert pa == pb
    # uyarı Dayanak'ta ('Şablon' satırı)
    from pcs7_analyzer import confirm as _cf  # noqa: F401
    pricing.write_basis(_draft(), tmp_path / "b.xlsx", [("Şablon", w) for w in res.warnings])
    dayanak = read_cells(tmp_path / "b.xlsx")["Teyit"]
    assert any("Faz / Sevk Durumu / Status" in v for v in dayanak.values())


def test_standard_layout_has_no_team_warning(tmp_path):
    res = pricing.fill_template(_draft(), _template(tmp_path / "t.xlsx", STD), tmp_path / "o.xlsx")
    assert not any("Faz / Sevk" in w for w in res.warnings)


def test_forbidden_sheets_include_offer_and_order():
    assert {"teklif", "sipariş", "siparis", "pmd profili"} <= pricing.FORBIDDEN_SHEETS


# ---------------------------------------------------------------- Opsiyon olarak
def _opt_ist(**kw):
    return Isterler(values={"web_server": True, **kw}, option_ids={"web_server"})


def test_ister_option_parse_and_form_roundtrip(tmp_path):
    f = isterler.BY_ID["web_server"]
    assert isterler.OPT in f.options
    assert isterler.parse_value(f, "Opsiyon olarak") == (True, "")
    assert isterler.parse_value(isterler.BY_ID["backup_guncel"], "Opsiyon olarak")[0] is None      # yalnız Opsiyonlar bölümü
    p = isterler.write_form(tmp_path / "f.xlsx", {"web_server": isterler.OPT, "ph_is": True, "remote_service": False})
    ist = isterler.read_form(p)
    assert ist.yes("web_server") and ist.as_option("web_server")
    assert ist.yes("ph_is") and not ist.as_option("ph_is")
    assert ist.no("remote_service") and not ist.as_option("remote_service")
    assert not ist.warnings
    assert ["Web server", isterler.OPT] in ist.summary_rows()
    assert not Isterler(values={"web_server": True}).as_option("web_server")


def test_option_group_at_end_and_technical(demo_an):                         # noqa: F811
    d = pricing.build_draft(demo_an, {}, None, _opt_ist())
    opt = [p for p in d.products if p.option]
    assert opt and all(p.group == "Opsiyon-1 (Web server)" for p in opt)
    assert [p.group for p in d.products][-len(opt):] == ["Opsiyon-1 (Web server)"] * len(opt)     # listenin sonunda
    assert any("Web server opsiyonel olarak teklif edilmiştir" in t for t in d.technical.siemens)
    assert not any(t == "Web server kurulumu ve konfigürasyonu teklif kapsamındadır." for t in d.technical.siemens)
    heads = [g for g in pricing._group_heads(d.products) if g]
    assert len(heads) == len(set(heads))                                       # her grup tek kez başlıkta


def test_two_options_numbered_in_order(demo_an):                             # noqa: F811
    ist = Isterler(values={"web_server": True, "maintenance_station": True}, option_ids={"web_server", "maintenance_station"})
    d = pricing.build_draft(demo_an, {}, None, ist)
    names = [p.group for p in d.products if p.option]
    assert "Opsiyon-1 (Web server)" in names
    assert all(re.fullmatch(r"Opsiyon-\d+ \(.+\)", g) for g in names)


def test_plain_yes_is_not_option_and_no_form_has_no_option_group(demo_an):    # noqa: F811
    d = pricing.build_draft(demo_an, {}, None, Isterler(values={"web_server": True}))
    assert not any(p.option or p.group.startswith("Opsiyon") for p in d.products)
    base = pricing.build_draft(demo_an, {}, None, None)
    assert not any(p.group.startswith("Opsiyon") for p in base.products)
    same = pricing.build_draft(demo_an, {}, None, Isterler())
    assert [(p.mlfb, p.qty, p.group) for p in same.products] == [(p.mlfb, p.qty, p.group) for p in base.products]


# ---------------------------------------------------------------- extra_sheets bağlantısı
SIDSI_SHEET = ("SIDSI", _sheet({1: {"A": "Poz.", "B": "Ürün Açıklaması", "C": "Adet"}, 2: {"A": "0010", "B": None, "C": None}}), False)
LIC_SHEET = ("Lisans", _sheet({1: {"A": "Kalem / Ürün", "B": "Mevcut", "C": "Hedef"}, 2: {"A": None, "B": None, "C": None}}), False)


def test_sidsi_filled_through_fill_template(demo_an, tmp_path):             # noqa: F811
    from pcs7_analyzer.offer.extra_sheets import SIDSI_ITEM
    tpl = _template(tmp_path / "t.xlsx", STD, extra_sheets=[SIDSI_SHEET, LIC_SHEET])
    d = pricing.build_draft(demo_an, {}, None, Isterler(values={"sidsi_yedekleme": True}))
    assert d.extra is not None and d.extra.sidsi
    res = pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    sheets = read_cells(tmp_path / "o.xlsx")
    assert sheets["SIDSI"][("B", 2)] == SIDSI_ITEM
    assert res.written.get("sidsi") == 1
    assert any("SIDSI" in t for t, _a in d.confirm)                          # MLFB / adet ekip notu Teyit'te


def test_no_ister_leaves_extra_sheets_untouched(demo_an, tmp_path):          # noqa: F811
    tpl = _template(tmp_path / "t.xlsx", STD, extra_sheets=[SIDSI_SHEET])
    d = pricing.build_draft(demo_an, {}, None, None)
    pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    with zipfile.ZipFile(tpl) as a, zipfile.ZipFile(tmp_path / "o.xlsx") as b:
        assert a.read("xl/worksheets/sheet5.xml") == b.read("xl/worksheets/sheet5.xml")


def test_extra_none_step_skipped(tmp_path):
    tpl = _template(tmp_path / "t.xlsx", STD)
    d = _draft()
    assert d.extra is None
    res = pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    assert res.written["ürün"] == 7


def test_offer_and_order_sheets_not_filled(tmp_path):
    from pcs7_analyzer.offer import extra_sheets as xs
    t = ("Teklif", _sheet({1: {"A": "Kalem / Ürün", "B": "Mevcut", "C": "Hedef"}, 2: {"A": None, "B": None, "C": None}}), False)
    tpl = _template(tmp_path / "t.xlsx", STD, extra_sheets=[t])
    d = _draft(extra=xs.ExtraData(licenses=[("ES", "2", "mevcut korunur")]))
    pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    with zipfile.ZipFile(tpl) as a, zipfile.ZipFile(tmp_path / "o.xlsx") as b:
        assert a.read("xl/worksheets/sheet5.xml") == b.read("xl/worksheets/sheet5.xml")


def test_teklif_sheet_ref_error_still_warned(tmp_path):
    bad = ("Teklif", _sheet({1: {"A": ("f", "#REF!+1", 0)}}), False)
    tpl = _template(tmp_path / "t.xlsx", STD, extra_sheets=[bad])
    res = pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    assert any("#REF!" in w for w in res.warnings)
