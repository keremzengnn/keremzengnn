"""offer/extra_sheets: SIDSI / Lisans kullanıcı sayfaları (SENTETİK şablon); fiyat sayfalarına dokunulmaz."""
import zipfile
from types import SimpleNamespace

from pcs7_analyzer import pricing
from pcs7_analyzer.isterler import Isterler
from pcs7_analyzer.offer import extra_sheets as xs
from tests.test_pricing import PRICE_SENTINEL, _book, _sheet

SIDSI_HDR = {1: {"A": "Poz.", "B": "Ürün Açıklaması", "C": "Adet"}, 2: {"A": "0010", "B": None, "C": None}}
LIC_HDR = {1: {"A": "Kalem / Ürün", "B": "Mevcut", "C": "Hedef"}, 2: {"A": None, "B": None, "C": None}}
PRICE = {1: {"A": "Fiyat", "B": ("f", PRICE_SENTINEL, 123)}}


def _open(tmp_path, sheets):
    p = _book(tmp_path / "t.xlsx", sheets)
    z = zipfile.ZipFile(p)
    return z, pricing._Book(z), pricing.FillResult(out=tmp_path / "o.xlsx")


def _raw(z):
    return {n: z.read(n) for n in z.namelist()}


def _ist(**v):
    return Isterler(values=v)


def _data(*, sidsi=True, lic=True):
    d = xs.collect(SimpleNamespace(), None, _ist(sidsi_yedekleme=True) if sidsi else _ist())
    if lic:
        d.licenses = [("ES", "2", "mevcut korunur")]
    return d


def test_sidsi_written_qty_blank(tmp_path):
    z, b, res = _open(tmp_path, [("SIDSI", _sheet(SIDSI_HDR), False)])
    xs.fill(b, _data(lic=False), res)
    sh = b.sheet(b.sheets[0])
    assert sh.text(sh.cell("B", 2)) == "SIDSI Backup & Restore"
    assert sh.is_empty("C", 2) and sh.text(sh.cell("A", 2)) == "0010"
    assert res.written.get("sidsi") == 1


def test_empty_ister_leaves_sheet_untouched(tmp_path):
    z, b, res = _open(tmp_path, [("SIDSI", _sheet(SIDSI_HDR), False), ("Lisans", _sheet(LIC_HDR), False)])
    d = xs.collect(SimpleNamespace(), None, _ist())
    assert d.sidsi == [] and d.empty
    xs.fill(b, d, res)
    assert b.loaded == {} and res.warnings == [] and res.written == {}


def test_lisans_without_header_not_written(tmp_path):
    body = {1: {"A": "foo", "B": "bar"}, 2: {"A": None, "B": None}}
    z, b, res = _open(tmp_path, [("Lisans", _sheet(body), False)])
    xs.fill(b, _data(sidsi=False), res)
    sh = b.sheet(b.sheets[0])
    assert not sh.dirty and any("Lisans" in w for w in res.warnings)


def test_lisans_written_and_not_lisanslar(tmp_path):
    z, b, res = _open(tmp_path, [("Lisanslar", _sheet(LIC_HDR), False), ("Lisans", _sheet(LIC_HDR), False)])
    xs.fill(b, _data(sidsi=False), res)
    other, lic = (b.sheet(e) for e in b.sheets)
    assert not other.dirty
    assert lic.text(lic.cell("A", 2)) == "ES" and lic.text(lic.cell("B", 2)) == "2"
    assert lic.text(lic.cell("C", 2)) == "mevcut korunur"


def test_formula_and_filled_rows_skipped(tmp_path):
    body = {1: SIDSI_HDR[1], 2: {"A": "0010", "B": "dolu", "C": 1},
            3: {"A": "0020", "B": ("f", "A3&amp;\"x\"", "x"), "C": None}, 4: {"A": "0030", "B": None, "C": None}}
    z, b, res = _open(tmp_path, [("SIDSI", _sheet(body), False)])
    xs.fill(b, _data(lic=False), res)
    sh = b.sheet(b.sheets[0])
    assert sh.text(sh.cell("B", 2)) == "dolu" and sh.has_formula(sh.cell("B", 3))
    assert sh.text(sh.cell("B", 4)) == "SIDSI Backup & Restore"


def test_forbidden_sheets_byte_identical(tmp_path):
    sheets = [("PMD Profili", _sheet(PRICE), True), ("Teklif", _sheet(SIDSI_HDR), False),
              ("Sipariş", _sheet(LIC_HDR), False), ("Fiyatlar", _sheet(PRICE), True),
              ("SIDSI", _sheet(SIDSI_HDR), False)]
    z, b, res = _open(tmp_path, sheets)
    before = _raw(z)
    xs.fill(b, _data(), res)
    changed = {p: sh.xml() for p, sh in b.loaded.items() if sh.dirty}
    assert set(changed) == {"xl/worksheets/sheet5.xml"}
    assert set(b.loaded) == {"xl/worksheets/sheet5.xml"}          # diğer sayfalar hiç okunmadı
    for n in ("xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml", "xl/worksheets/sheet3.xml",
              "xl/worksheets/sheet4.xml"):
        assert _raw(z)[n] == before[n]


def test_hidden_named_sheet_rejected(tmp_path):
    z, b, res = _open(tmp_path, [("SIDSI", _sheet(SIDSI_HDR), True), ("Lisans", _sheet(LIC_HDR), True)])
    xs.fill(b, _data(), res)
    assert b.loaded == {}


def test_no_extra_sheets_changes_nothing(tmp_path):
    z, b, res = _open(tmp_path, [("Mühendislik", _sheet({1: {"A": "x"}}), False), ("PMD Profili", _sheet(PRICE), True)])
    before = _raw(z)
    xs.fill(b, _data(), res)
    assert b.loaded == {} and res.warnings == [] and _raw(z) == before


def test_collect_lisans_target_from_ister(monkeypatch):
    from pcs7_analyzer import isterler
    monkeypatch.setattr(isterler, "existing_counts", lambda an: {"es": 1, "os_server": 2, "os_single": None, "os_client": 0})
    ist = _ist(os_mimarisi="değişecek", hedef_os_server_adet=3)
    d = xs.collect(SimpleNamespace(), None, ist)
    names = {a: (b, c) for a, b, c in d.licenses}
    assert names["ES"] == ("1", "mevcut korunur")
    assert names["OS Server"][0] == "2"
    assert "OS Client" not in names and "OS Single Station" not in names


def test_no_forbidden_words_in_notes():
    d = _data()
    txt = " ".join(d.notes + [x for t in d.licenses for x in t]).lower()
    assert "%" not in txt and "€" not in txt and "güven" not in txt
