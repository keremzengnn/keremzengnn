"""Envanter: kompakt 'Block klasörleri' hücreleri, toplu 'Blok detayı', V7.1 / V6.x author kalıbı, Bağlantılar HTML bağı."""
import sys
import types
from collections import Counter

import pytest

from pcs7_analyzer import inventory as I
from pcs7_analyzer.parsers import subblk
from pcs7_analyzer.parsers.subblk import BlockHeader


@pytest.mark.parametrize("author,lib", [
    ("BASIS71", "PCS 7 Library V7.1"), ("TECHN71", "PCS 7 Library V7.1"), ("CHN71", "PCS 7 Library V7.1"),
    ("COMM71", "PCS 7 Library V7.1"), ("BASIS60", "PCS 7 Library V6.x"), ("TECHN60", "PCS 7 Library V6.x"),
    ("CHN60", "PCS 7 Library V6.x"), ("COMM60", "PCS 7 Library V6.x"), ("CHN50", "custom"), ("BM", "custom"),
])
def test_pcs7_library_author_patterns(author, lib):
    assert subblk.classify_author(author) == lib


def test_chn71_channel_blocks_not_custom():
    for name in ("CH_AI", "CH_AO", "CH_DI", "CH_DO"):
        h = BlockHeader("FB", 1, "", name, "1.0", "CHN71", "00001")
        assert I.special_category(h, True) == "PCS 7 Library V7.1"       # şifreli olsa da Custom değil
        assert I.special_category(h, True) not in subblk.CUSTOM_LIKE


def test_attention_cell_only_nonzero():
    assert I._attention_cell(Counter()) == "-"
    assert I._attention_cell(Counter({"Custom": 13, "PCS 7 Library V7.1": 13, "Tanınmayan author": 0})) == "Custom 13 · V7.1 13"


def test_count_cell_no_zero():
    assert I._count_cell({"FB": 42, "FC": 1916, "DB": 3285, "OB": 18}) == "FB 42 · FC 1916 · DB 3285 · OB 18"
    assert I._count_cell({"FB": 3, "FC": 0}) == "FB 3"


def test_as_short():
    lk = types.SimpleNamespace(label="AS01", cpu_name="CPU 417-4H-AL")
    assert I._as_short(lk, True) == "AS01 · CPU 417-4H-AL"
    assert I._as_short(types.SimpleNamespace(label="AS02", cpu_name=""), True) == "AS02"
    assert I._as_short(lk, False) == "-" and I._as_short(None, True) == "-"


def _inv_with_connections():
    inv = I.Inventory(source="s", created="c", discovery=None)
    inv.sheets.append(I.Sheet("Bağlantılar", ["Station", "Bağlantı", "Partner", "Not"], [["AS01", "C1", "AS02", ""]]))
    return inv


def test_html_uses_netpro_diagram_when_present(monkeypatch):
    mod = types.ModuleType("pcs7_analyzer.netpro_diagram")
    mod.render = lambda inv: "<div id='np-diagram'>X</div>"
    monkeypatch.setitem(sys.modules, "pcs7_analyzer.netpro_diagram", mod)
    monkeypatch.setattr("pcs7_analyzer.netpro_diagram", mod, raising=False)
    html = I.render_html(_inv_with_connections())
    assert "np-diagram" in html and "<td>C1</td>" not in html


def test_html_falls_back_to_table_on_error(monkeypatch):
    mod = types.ModuleType("pcs7_analyzer.netpro_diagram")

    def boom(inv):
        raise RuntimeError("x")
    mod.render = boom
    monkeypatch.setitem(sys.modules, "pcs7_analyzer.netpro_diagram", mod)
    monkeypatch.setattr("pcs7_analyzer.netpro_diagram", mod, raising=False)
    assert "<td>C1</td>" in I.render_html(_inv_with_connections())
