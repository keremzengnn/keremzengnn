"""HW kesin tanımı (.s7h + HOBJECT1 station kaydı), cihaz teşhisi (model adı / tür) ve halef kaynakları. Hepsi sentetik."""
from collections import Counter
from types import SimpleNamespace as NS

import pytest

from pcs7_analyzer import hw_view, mlfb_info, quality
from pcs7_analyzer.hw_view import NOT_FOUND_STATUS, kind_of, model_of, station_summary, v10_status
from pcs7_analyzer.mlfb_info import hw_class, successor_text, successors


# --- HW kesin -----------------------------------------------------------------------------------------------------------

class _BM:
    """station_for_s7h: yalnız '<hex>.s7h' adı bilinen ID'lere eşlenir."""
    def __init__(self, ids):
        self.ids = ids

    def station_for_s7h(self, project, rel):
        stem = rel.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return ("ST", "S7-400H") if stem in self.ids else None


def _s7h_station(rel, cpus=(("6ES7 417-4HL04-0AB0", "V4.0", ""),), kind="s7h"):
    return NS(kind=kind, source=rel, project="MP/P1", cpus=list(cpus), tree_sure=False)


def test_s7h_station_sure_only_when_mapped_and_cpu_read():
    an = NS(blockmap=_BM({"21"}))
    assert quality.station_sure(an, _s7h_station("MP/P1/hOmSave7/s7hstatx/21.s7h"))
    assert not quality.station_sure(an, _s7h_station("MP/P1/hOmSave7/s7hstatx/55.s7h"))              # HOBJECT1'de karşılığı yok
    assert not quality.station_sure(an, _s7h_station("MP/P1/hOmSave7/s7hstatx/21.s7h", cpus=()))       # CPU okunmadı
    assert not quality.station_sure(NS(blockmap=None), _s7h_station("MP/P1/hOmSave7/s7hstatx/21.s7h"))   # station listesi yok
    assert not quality.station_sure(an, _s7h_station("x/21.s7h", kind="hobject"))                       # HW'si okunamayan station
    assert quality.station_sure(an, _s7h_station("x", kind="cfg", cpus=()))
    # birden çok .s7h: hepsi eşlenmeli
    assert not quality.station_sure(an, _s7h_station("a/21.s7h, a/77.s7h"))
    assert quality.station_sure(NS(blockmap=_BM({"21", "77"})), _s7h_station("a/21.s7h, a/77.s7h"))


# --- Cihaz teşhisi ----------------------------------------------------------------------------------------------------

def test_cp_340_341_are_cp_not_io():
    assert kind_of("6ES7 341-1CH01-0AE0") == "CP" and kind_of("6ES7 340-1AH02-0AE0") == "CP"
    assert kind_of("6ES7 321-1BL00-0AA0") == "modül"
    assert hw_class("6ES7 341-1CH01-0AE0")[0] == "cp" and hw_class("6ES7 321-1BL00-0AA0")[0] == "io"


@pytest.mark.parametrize("mlfb,expect", [
    ("6ES7 414-3FM06-0AB0", "CPU 414F-3 PN/DP"),
    ("6ES7 414-3EM06-0AB0", "CPU 414-3 PN/DP"),
    ("6ES7 414-3XM05-0AB0", "CPU 414-3 DP"),
    ("6ES7 414-4HM14-0AB0", "CPU 414-4H"),
    ("6ES7 151-3AA23-0AB0", "IM 151-3 PN"),
    ("6ES7 151-1CA00-3BL0", "IM 151-1"),
    ("6ES7 134-4GD00-0AB0", "ET 200S AI modül"),
    ("6ES7 131-4XX00-0AA0", "ET 200S DI modül"),
    ("6ES7 134-6XX00-0AA1", "ET 200SP AI modül"),
])
def test_family_names_from_mlfb_structure(mlfb, expect):
    import re
    n = mlfb_info.norm(mlfb)
    name = next((f(m) if callable(f) else f for pat, f in mlfb_info._FAMILY if (m := re.match(pat, n))), "")   # Released'tan bağımsız
    assert name.startswith(expect), name


def test_unknown_mlfb_stays_empty():
    assert mlfb_info.describe("6ES7 999-9ZZ99-0AA0") == ("", "")


# --- Halef ------------------------------------------------------------------------------------------------------------

def test_successor_same_product_variant():
    # Released'ta aynı ürünün başka MLFB'si (…-0XX0 yok, …-1XX0 var)
    assert successors("6ES7 655-5PX11-0XX0") == [("6ES7 655-5PX11-1XX0", mlfb_info.SRC_SAME_PRODUCT)]
    assert successor_text("6ES7 655-5PX11-0XX0") == "Halef: 6ES7 655-5PX11-1XX0 (Released listesinde aynı ürün)"
    assert v10_status("modül", "6ES7 655-5PX11-0XX0", "", hw_view.load_released()).startswith("Released listesinde yok, Halef: 6ES7 655-5PX11-1XX0")


def test_successor_none_keeps_belirlenemedi():
    assert successors("6ES7 999-9ZZ99-0AA0") == [] and successor_text("6ES7 999-9ZZ99-0AA0") == ""
    assert v10_status("modül", "6ES7 999-9ZZ99-0AA0", "V1.0", hw_view.load_released()) == NOT_FOUND_STATUS


def test_successor_csv_requires_source(monkeypatch, tmp_path):
    f = tmp_path / "hw_successors.csv"
    f.write_text("mlfb,successor,kaynak\n6ES7 999-9ZZ99-0AA0,6ES7 888-8YY88-0BB0,Test doküman s. 1\n"
                 "6ES7 999-9ZZ98-0AA0,6ES7 888-8YY88-0BB0,\n", encoding="utf-8")
    monkeypatch.setattr(mlfb_info, "DATA_DIR", tmp_path)
    mlfb_info._successors.cache_clear()
    try:
        assert successors("6ES7 999-9ZZ99-0AA0") == [("6ES7 888-8YY88-0BB0", "kaynak: Test doküman s. 1")]
        assert successors("6ES7 999-9ZZ98-0AA0") == []                    # kaynaksız satır yok sayılır
        assert successor_text("6ES7 999-9ZZ99-0AA0") == "Halef: 6ES7 888-8YY88-0BB0 (kaynak: Test doküman s. 1)"
    finally:
        mlfb_info._successors.cache_clear()


def test_shipped_successor_file_rows_have_sources():
    import csv
    with open(mlfb_info.DATA_DIR / "hw_successors.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert all((r["kaynak"] or "").strip() and r["mlfb"] and r["successor"] for r in rows)


def test_station_summary_counts_missing_with_successor():
    rows = [["AS1", "modül", "6ES7 655-5PX11-0XX0", "CFU PA", "V1.2", 4, "Released listesinde yok, Halef: 6ES7 655-5PX11-1XX0 (Released listesinde aynı ürün)"],
            ["AS1", "CPU", "6ES7 315-2EH14-0AB0", "CPU 315", "V3.2", 1, NOT_FOUND_STATUS]]
    txt = station_summary(rows)["AS1"]
    assert "5 modül listede yok" in txt


def test_pricing_row_with_successor_and_without(monkeypatch):
    from pcs7_analyzer import pricing
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.demo import build_demo_project
    from pcs7_analyzer.source import open_source
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        root = build_demo_project(Path(td))
        with open_source(root, lambda m: None) as s:
            an = analyze_source(s, "V10.0SP2", None, lambda m: None, ManualInputs(), None)
        base = pricing.build_draft(an, {})
        nohalef = [p for p in base.products if p.group == pricing.GROUP_HW]
        assert nohalef and all(p.mlfb == "" for p in nohalef)
        assert any(t.startswith("Halef: ") for t, _a in base.confirm)
        order = nohalef[0].desc.split("Mevcut ", 1)[1][:19]          # '6ES7 xxx-xxxxx-xxxx'
        monkeypatch.setattr(mlfb_info, "_successors", lambda: {mlfb_info.norm(order): [("6ES7 888-8YY88-0BB0", "Test doküman")]})
        d = pricing.build_draft(an, {})
        sx = [p for p in d.products if p.group == pricing.GROUP_HW_SUCC]
        assert len(sx) == 1 and sx[0].mlfb == "6ES7 888-8YY88-0BB0" and "Test doküman" in sx[0].reason
        assert not any(t == f"Halef: {order}" for t, _a in d.confirm)       # halefi olan 'Halef modül' teyidine girmez


def test_cp_340_341_counted_as_cp_in_station_list():
    """CP 340 / 341 (6ES7 34x) hem Hardware tablosunda hem Station.cps listesinde CP (yalnız 6GK7 değil)."""
    from pcs7_analyzer.analyze import _CP_S7
    assert _CP_S7.match("6ES7 341-1CH01-0AE0") and _CP_S7.match("6ES7 340-1AH02-0AE0")
    assert not _CP_S7.match("6ES7 331-7KF02-0AB0") and not _CP_S7.match("6ES7 417-4HT14-0AB0")
