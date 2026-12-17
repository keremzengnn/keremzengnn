"""WP-T1: Mühendislik not / Location sütunu, Downtime tablosu, Diğer Maliyetler tipleri, Proje Teknik Çalışma (SENTETİK şablonlar)."""
import copy
import re
import zipfile
from collections import Counter
from pathlib import Path

import pytest

from pcs7_analyzer import pricing
from pcs7_analyzer.isterler import Isterler
from pcs7_analyzer.model import Finding, Severity
from pcs7_analyzer.offer.xlsxread import read_cells
from pcs7_analyzer.pricing import EngRow, PricingDraft, Product, Technical
from tests.test_pricing import PRICE_SENTINEL, _all_formulas, _book, _sheet, _v11


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


@pytest.fixture(scope="module")
def demo_an(tmp_path_factory):
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.demo import build_demo_project
    from pcs7_analyzer.source import open_source
    root = build_demo_project(tmp_path_factory.mktemp("demo_t1"))
    with open_source(root, lambda m: None) as s:
        return analyze_source(s, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


def _eng_rows(hdr: dict, n_data: int = 6, extra_cols: dict | None = None) -> dict:
    eng = {1: hdr}
    defaults = ["Engineering", "Commissioning", "Travel", "Other Type", "Other Type", "Other Type"]
    for i in range(n_data):
        eng[i + 2] = {"A": f"{(i + 1) * 10:04d}", "B": defaults[i], "C": 0, **(extra_cols or {})}
    eng[n_data + 2] = {"B": "Total Hours", "C": ("f", f"SUM(C2:C{n_data + 1})", 0)}
    return eng


def _draft(location: str = "") -> PricingDraft:
    return PricingDraft(
        "Müşteri", [Product("6ES7651-5AX78-0YK5", 1, "Paket", "n", [], "Lisans upgrade V9.x→V10.0")],
        [EngRow("a", "Engineering", None, "PCS 7 projesi upgrade (ofis çalışması)", "", [], "", "Kısa öneri notu.", location=location),
         EngRow("b", "Commissioning", None, "Upgrade devreye alma", "", [], "", "", location=location),
         EngRow("c", "Travel", None, "Yolculuk", "", [])],
        Technical(["S1"], ["M1"], ["K1"]), [], [], [])


def _fill(tmp_path, tpl, d):
    res = pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    return res, read_cells(tmp_path / "o.xlsx")


def _raw(path: Path, n: int) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read(f"xl/worksheets/sheet{n}.xml").decode("utf-8")


def _hidden_cells(path: Path, name: str) -> dict:
    """Gizli sayfa dahil {(sütun, satır): metin} (read_cells gizli sayfaları atlar)."""
    with zipfile.ZipFile(path) as z:
        book = pricing._Book(z)
        sh = book.sheet(next(s for s in book.sheets if s["name"] == name))
        return {(col, r.n): t for r in sh.rows for col, t in sh.row_texts(r.n).items() if t.strip()}


def _loc_layout(path: Path, f_header: str | None = None, loc_hdr: str = "Location") -> Path:
    hdr = {"A": "Position", "B": "Type", "C": "Hours", "D": "Description", "E": loc_hdr, "H": "Hourly Price"}
    if f_header:
        hdr["F"] = f_header
        hdr["G"] = "Not 2"
    return _book(path, [("Mühendislik", _sheet(_eng_rows(hdr, extra_cols={"E": None, "F": None})), False)])


# ---------------------------------------------------------------- a / b / c: not sütunu, Location
def test_note_goes_to_untitled_column_not_location(tmp_path):
    """a) E='Location', F boş, H='Hourly Price': öneri notu F'de, E boş. v11'de E'de."""
    _res, c = _fill(tmp_path, _loc_layout(tmp_path / "t.xlsx"), _draft())
    eng = c["Mühendislik"]
    assert eng[("F", 2)] == "Kısa öneri notu." and ("E", 2) not in eng
    _res, c = _fill(tmp_path, _v11(tmp_path / "v.xlsx"), _draft())
    assert c["Mühendislik"][("E", 2)] == "Kısa öneri notu."


def test_note_not_written_when_all_right_columns_titled(tmp_path):
    """b) E='Location', F='Not' (dolu başlık): tip hiçbir hücreye yazılmaz, uyarı bir kez."""
    hdr = {"A": "Position", "B": "Type", "C": "Hours", "D": "Description", "E": "Location", "F": "Not", "G": "Hourly Price"}
    tpl = _book(tmp_path / "t.xlsx", [("Mühendislik", _sheet(_eng_rows(hdr, extra_cols={"E": None, "F": None})), False)])
    d = _draft()
    d.engineering[1].tip = "İkinci not."
    res, c = _fill(tmp_path, tpl, d)
    eng = c["Mühendislik"]
    assert not any(v in ("Kısa öneri notu.", "İkinci not.") for v in eng.values())
    assert sum("öneri notu sütunu" in w for w in res.warnings) == 1
    assert not any(x.startswith(("Engineering:", "Commissioning:", "Travel:")) for x in res.leftover)


def test_location_column_or_description_prefix(tmp_path):
    """c) location='L1': Location sütunu varsa E='L1'; yoksa Description 'L1 — ...' ile başlar."""
    _res, c = _fill(tmp_path, _loc_layout(tmp_path / "t.xlsx"), _draft("L1"))
    eng = c["Mühendislik"]
    assert eng[("E", 2)] == "L1" and eng[("E", 3)] == "L1" and ("E", 4) not in eng        # location boş satırda Location boş
    assert eng[("D", 2)] == "PCS 7 projesi upgrade (ofis çalışması)"
    _res, c = _fill(tmp_path, _v11(tmp_path / "v.xlsx"), _draft("L1"))
    eng = c["Mühendislik"]
    assert eng[("D", 2)].startswith("L1 — ") and eng[("D", 3)].startswith("L1 — ") and eng[("D", 4)] == "Yolculuk"
    assert eng[("E", 2)] == "Kısa öneri notu."                                              # not hâlâ E


# ---------------------------------------------------------------- d: Downtime
def _downtime_book(path: Path) -> Path:
    eng = _eng_rows({"A": "Position", "B": "Type", "C": "Hours", "D": "Description", "G": "Hourly Price"})
    eng[14] = {"A": "Downtime"}
    eng[15] = {"A": "Position", "B": "Type", "C": "Hours", "D": "Description", "G": "T.Downtime Hours"}
    ex = ["Saha çalışması", "Pano Montajı", "Mekanik Montaj"]
    for r in range(16, 25):
        eng[r] = {"A": f"{(r - 15) * 10:04d}", "B": ex[(r - 16) % 3], "C": 0, "D": "örnek" if r < 19 else None,
                  "G": ("f", f"C{r}*2", 0)}
    eng[25] = {"B": "Total Downtime Hours", "C": ("f", "SUM(C16:C24)", 0), "G": ("f", "SUM(G16:G24)", 0)}
    return _book(path, [("Mühendislik", _sheet(eng), False)])


def _dt_draft() -> PricingDraft:
    d = _draft()
    d.downtime = [EngRow("downtime_complete", "Saha çalışması", None, "3 AS complete download", "", []),
                  EngRow("downtime_ister", "Saha çalışması", None, "İzin verilen duruş 2 gün", "", [])]
    return d


def test_downtime_rows_only_in_downtime_block(tmp_path):
    tpl = _downtime_book(tmp_path / "t.xlsx")
    res, c = _fill(tmp_path, tpl, _dt_draft())
    eng, out = c["Mühendislik"], tmp_path / "o.xlsx"
    assert eng[("D", 16)] == "3 AS complete download" and eng[("D", 17)] == "İzin verilen duruş 2 gün"
    assert eng[("B", 16)] == "Saha çalışması"
    assert not any(("C", r) in eng for r in range(16, 25))                    # Hours boş
    assert [r for r in range(9, 26) if r != 15 and ("D", r) in eng] == [16, 17]          # yalnız 16-24 arası, 3 satır ana tablo dışı
    assert eng[("A", 14)] == "Downtime" and eng[("B", 25)] == "Total Downtime Hours"
    for r in range(18, 25):                                                   # kullanılmayan örnekler temizlendi
        assert ("D", r) not in eng and eng[("B", r)] == "Other Type"
    assert sum(("D", r) in eng for r in range(2, 8)) == 3                     # ana tablo satır sayısı değişmedi
    assert res.written["downtime"] == 2 and not any(x.startswith(("Downtime:", "Engineering:", "Travel:")) for x in res.leftover)
    assert _all_formulas(tpl) == _all_formulas(out)                           # G / total formülleri sağlam
    assert re.findall(r'<c r="G\d+"[^>]*?(?:/>|>.*?</c>)', _raw(tpl, 1)) == re.findall(r'<c r="G\d+"[^>]*?(?:/>|>.*?</c>)', _raw(out, 1))


def test_downtime_without_block_warns_and_empty_draft_is_noop(tmp_path):
    tpl = _v11(tmp_path / "v.xlsx")
    res, _c = _fill(tmp_path, tpl, _dt_draft())
    assert any("Downtime" in w for w in res.warnings) and any(x.startswith("Downtime:") for x in res.leftover)
    tpl2 = _downtime_book(tmp_path / "t2.xlsx")
    res2 = pricing.fill_template(_draft(), tpl2, tmp_path / "o2.xlsx")          # downtime boş: blok dokunulmaz
    c2 = read_cells(tmp_path / "o2.xlsx")["Mühendislik"]
    assert c2[("D", 16)] == "örnek" and "downtime" not in res2.written


def test_downtime_from_demo_has_no_hours_or_names(demo_an):
    d = pricing.build_draft(demo_an, {})
    assert all(e.hours is None and e.type in pricing._types("downtime_tipleri") for e in d.downtime)
    for e in d.downtime:
        assert re.fullmatch(r"\d+ AS (complete download|CPU STOP)", e.desc)
    d2 = pricing.build_draft(demo_an, {}, isterler=Isterler(values={"durus_suresi_gun": 3}))
    assert any(e.desc == "İzin verilen duruş 3 gün" for e in d2.downtime)


# ---------------------------------------------------------------- e: sözlükler
def test_all_written_types_in_dictionaries(demo_an, tmp_path):
    d = pricing.build_draft(demo_an, {})
    d.downtime = d.downtime or [EngRow("downtime_ister", "Saha çalışması", None, "İzin verilen duruş 1 gün", "", [])]
    muh, dt, oc = set(pricing._types("muhendislik_tipleri")), set(pricing._types("downtime_tipleri")), set(pricing._types("diger_maliyet_tipleri"))
    assert {e.type for e in d.engineering} <= muh and {e.type for e in d.downtime} <= dt
    assert {t for t, *_ in d.other_costs} <= oc and all(p != "Lisans Gereksinimi" for _t, p, *_ in d.other_costs)
    res, c = _fill(tmp_path, _downtime_book(tmp_path / "t.xlsx"), d)
    eng = c["Mühendislik"]
    assert {eng[("B", r)] for r in range(2, 8)} <= muh
    assert {eng[("B", r)] for r in range(16, 25)} <= (dt | muh)
    assert pricing._texts().get("muhendislik_tipleri") and pricing._texts().get("downtime_tipleri")


def test_types_fallback_without_dictionary_keys(monkeypatch):
    monkeypatch.setattr(pricing, "_texts", lambda: {"activities": [], "technical": {}})
    assert pricing._types("downtime_tipleri")[0] == "Saha çalışması"
    assert "Non-Siemens Product" in pricing._types("diger_maliyet_tipleri")


def test_invalid_other_cost_type_not_written(tmp_path):
    d = _draft()
    d.other_costs = [("Uydurma Tip", "Siemens", "x", None, "n"), ("Diğer", "Siemens", "Modbus kalemi", None, "n")]
    tpl = _v11(tmp_path / "v.xlsx")
    res, c = _fill(tmp_path, tpl, d)
    other = c["Diğer Maliyetler"]
    assert other[("B", 4)] == "Diğer" and other[("D", 4)] == "Modbus kalemi" and ("B", 5) not in other
    assert any("Uydurma Tip" in w for w in res.warnings) and any("Uydurma Tip" in x for x in res.leftover)


# ---------------------------------------------------------------- f: 3rd party
def _an_with_gsd(demo_an):
    an = copy.deepcopy(demo_an)
    an.findings = [f for f in an.findings if f.check_id not in ("HW_GSD_3RD_PARTY", "OPC_3RD_PARTY")]
    an.findings.append(Finding("HW_GSD_3RD_PARTY", "3rd party GSD", Severity.MEDIUM, "d", fid="F-900"))
    an.stations[0].gsd = Counter({"Cihaz X (GSD1)": 3})
    for s in an.stations[1:]:
        s.gsd = Counter({"Cihaz X (GSD1)": 1})
    return an


def test_third_party_gsd_one_row_and_confirm(demo_an):
    d = pricing.build_draft(_an_with_gsd(demo_an), {})
    rows = [r for r in d.other_costs if r[0] == "Non-Siemens Product"]
    assert len(rows) == 1                                                    # aynı ürün tek satır
    t, p, x, q, why = rows[0]
    assert (p, q) == ("3rd Party", None) and x == "GSD cihazı: Cihaz X (GSD1): V10.0 SP2 uyumluluğu / güncel sürüm üreticiden teyit"
    assert "F-900" in why
    assert any(k == "3rd party ürünler" for k, _a in d.confirm)
    clean = copy.deepcopy(demo_an)
    clean.findings = [f for f in clean.findings if f.check_id not in ("HW_GSD_3RD_PARTY", "OPC_3RD_PARTY")]
    assert not [r for r in pricing.build_draft(clean, {}).other_costs if r[0] == "Non-Siemens Product"]   # bulgu yok: satır yok


def test_other_costs_shifted_cost_area_layout(tmp_path):
    other = {1: {"A": "Position", "B": "Type", "C": "Provider", "D": "Cost Alanı", "E": "Text", "F": "Qty",
                 "G": "Unit Cost", "H": "Cost"}}
    for r in range(2, 6):
        other[r] = {"A": f"{r - 1:04d}", "B": None, "C": None, "D": None, "E": None, "F": None, "H": ("f", f"G{r}*F{r}", 0)}
    tpl = _book(tmp_path / "t.xlsx", [("Diğer Maliyetler", _sheet(other), False)])
    d = _draft()
    d.other_costs = [("Non-Siemens Product", "3rd Party", "GSD cihazı: Y: V10.0 SP2 uyumluluğu / güncel sürüm üreticiden teyit", None, "n"),
                     ("Diğer", "Siemens", "Başka kalem", 2, "n")]
    _res, c = _fill(tmp_path, tpl, d)
    o = c["Diğer Maliyetler"]
    assert o[("E", 2)].startswith("GSD cihazı: Y") and o[("B", 2)] == "Non-Siemens Product" and o[("C", 2)] == "3rd Party"
    assert ("F", 2) not in o and o[("E", 3)] == "Başka kalem" and o[("F", 3)] == "2" and ("D", 2) not in o
    assert _all_formulas(tpl) == _all_formulas(tmp_path / "o.xlsx")


# ---------------------------------------------------------------- g: Proje Teknik Çalışma
def _work_book(path: Path) -> Path:
    wk = {6: {"A": "İş Adımları", "B": "Müşteri İsteri", "C": "Proje Ekibi - Yapılacak İşler", "D": "Sorumlu Ekipler",
              "E": "Proje Ekibi Planlanan Saat", "F": "EES Yapılacak İşler", "G": "EES Ekibi Saat"}}
    for r in range(7, 30):
        wk[r] = {"A": None, "B": None, "C": None, "D": None, "E": 0, "F": None, "G": ("f", f"E{r}*2", 0)}
    return _book(path, [("Proje Teknik Çalışma", _sheet(wk), True)])


def test_work_steps_ister_filled_and_hours_untouched(demo_an, tmp_path):
    tpl = _work_book(tmp_path / "t.xlsx")
    ist = Isterler(values={"ekran_revizyon_adet": 12, "lokasyon": "L1", "sinyal_testi": "tümü", "devreye_alma_penceresi_gun": 5})
    d = pricing.build_draft(demo_an, {}, isterler=ist)
    res = pricing.fill_template(d, tpl, tmp_path / "o.xlsx")
    c = _hidden_cells(tmp_path / "o.xlsx", "Proje Teknik Çalışma")
    isters = [c[("B", r)] for r in range(7, 30) if ("B", r) in c]
    assert "12 ekran" in isters and "Lokasyon: L1" in isters and any(x.startswith("Sinyal testi kapsamı: tüm IO") for x in isters)
    assert any("devreye alma penceresi 5 gün" in x for x in isters)
    assert res.written["iş adımı"] == len(d.engineering)
    for col in "EFG":                                                         # saat / EES sütunları aynı
        pat = rf'<c r="{col}\d+"[^>]*?(?:/>|>.*?</c>)'
        assert re.findall(pat, _raw(tpl, 1)) == re.findall(pat, _raw(tmp_path / "o.xlsx", 1))
    assert _all_formulas(tpl) == _all_formulas(tmp_path / "o.xlsx")
    d0 = pricing.build_draft(demo_an, {})                                     # formsuz: B boş
    assert all(not e.ister for e in d0.engineering)
    pricing.fill_template(d0, tpl, tmp_path / "o0.xlsx")
    c0 = _hidden_cells(tmp_path / "o0.xlsx", "Proje Teknik Çalışma")
    assert not any(k[0] == "B" and k[1] >= 7 for k in c0) and c0[("A", 7)]


def test_work_steps_planned_hours_header_not_taken_as_work(tmp_path):
    """'Proje Ekibi Planlanan Saat' başlığı 'yapılacak işler' sütunu sayılmaz: yalnız bu sütun varsa hiçbir şey yazılmaz."""
    wk = {1: {"A": "İş Adımları", "B": "Müşteri İsteri", "C": "Proje Ekibi Planlanan Saat", "D": "Sorumlu Ekipler"},
          2: {"A": None, "B": None, "C": None, "D": None}}
    tpl = _book(tmp_path / "t.xlsx", [("Proje Teknik Çalışma", _sheet(wk), True)])
    pricing.fill_template(_draft(), tpl, tmp_path / "o.xlsx")
    assert _raw(tpl, 1) == _raw(tmp_path / "o.xlsx", 1)


# ---------------------------------------------------------------- h: yasak kelime / saat
def test_no_forbidden_words_hours_or_percent_in_user_cells(demo_an, tmp_path):
    d = pricing.build_draft(demo_an, {"teklif_oneri_notlari": False}, isterler=Isterler(values={"durus_suresi_gun": 2, "lokasyon": "L1"}))
    d.other_costs += [("Non-Siemens Product", "3rd Party", "GSD cihazı: Z: V10.0 SP2 uyumluluğu / güncel sürüm üreticiden teyit", None, "n")]
    d.downtime = d.downtime or [EngRow("downtime_ister", "Saha çalışması", None, "İzin verilen duruş 2 gün", "", [])]
    book = _downtime_book(tmp_path / "t.xlsx")
    _res, c = _fill(tmp_path, book, d)
    bad = re.compile(r"çıkarım|heuristic|tahmini|teyit edilmeli|€|%|fiyat|price|maliyet|güven|kanıt|belirsiz|adam-gün|\bsaat\b|\bhours?\b", re.I)
    for r in range(2, 26):
        for col in "BD":
            v = c["Mühendislik"].get((col, r), "")
            if v.startswith("Total"):
                continue
            assert not bad.search(v), (col, r, v)
    for e in d.engineering + d.downtime:
        assert e.hours is None and not bad.search(e.desc)
    assert all(not bad.search(x[2]) for x in d.other_costs)
    assert PRICE_SENTINEL not in " ".join(c["Mühendislik"].values())
