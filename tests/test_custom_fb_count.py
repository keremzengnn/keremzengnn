"""Tek 'custom FB' tanımı (CAT_CUSTOM + CAT_PROTECTED_NON_SIEMENS, tekil) ve instance toplamında multi-instance çift sayımı yok
(sentetik; müşteri verisi yok)."""
from types import SimpleNamespace as NS

from pcs7_analyzer import analyze as A
from pcs7_analyzer import report
from pcs7_analyzer.analyze import CustomBlock
from pcs7_analyzer.parsers.subblk import (CAT_CUSTOM, CAT_HEADERLESS, CAT_PROTECTED_NON_SIEMENS, CAT_UNKNOWN_AUTHOR)


def cb(nr, cat, inst=0, name=None):
    return CustomBlock("FB", nr, name if name is not None else f"BLK{nr}", "F", "BM", "SCL", "1.0", inst,
                       headerless=cat == CAT_HEADERLESS, category=cat)


def folder(label, blocks, fb_instances=None):
    return NS(as_label=label, counts={"FB": 20}, custom_blocks=blocks, protected=[], features=[], libraries={},
              fb_instances=fb_instances or {}, memo_available=True, standard_blocks=[], info=NS(project="P", path="P/x", dbf="x"))


def an_(*folders):
    return NS(as_folders=list(folders))


BLOCKS = [cb(1, CAT_CUSTOM), cb(2, CAT_PROTECTED_NON_SIEMENS), cb(3, CAT_HEADERLESS, name=""), cb(4, CAT_UNKNOWN_AUTHOR)]


def test_only_custom_and_protected_count():
    assert A.custom_fb_count(an_(folder("AS01", BLOCKS))) == 2


def test_same_block_in_two_as_counted_once():
    assert A.custom_fb_count(an_(folder("AS01", BLOCKS), folder("AS02", BLOCKS))) == 2


def test_project_class_uses_same_count():
    an = an_(folder("AS01", BLOCKS), folder("AS02", BLOCKS))
    an.project_class = None
    an.as_folders[0].libraries = {}
    for f in an.as_folders:
        f.unknown_authors = []
        f.unused_library_fbs = []
        f.block_names = []
    A._analyze_project_class(an)
    assert an.project_class.metrics["custom_fb"] == 2


def test_software_rows_instance_total_not_double_counted():
    # FB680 (DB instance 5) FB1680 içinde multi-instance: FB1680 etkin = 2 + 5; DB'ler toplamda bir kez = 7
    blocks = [cb(680, CAT_CUSTOM, inst=5), cb(1680, CAT_CUSTOM, inst=7)]
    b = NS(as_label="AS01", counts={"FB": 2}, custom_blocks=blocks, protected=[], features=[], libraries={},
           fb_instances={680: 5, 1680: 2}, memo_available=True, standard_blocks=[], symbol_only=[], f_blocks_from_symbols=[],
           fb_instances_eff={})
    an = NS(as_folders=[b])
    rows = report._software_rows(an, full=True)
    txt = " ".join(" ".join(map(str, r)) for r in rows)
    assert "toplam 7 instance" in txt and "toplam 12 instance" not in txt
    rows = report._software_rows(an, full=False)
    txt = " ".join(" ".join(map(str, r)) for r in rows)
    assert "2 custom FB, 7 instance" in txt
