"""Veri kalitesi (quality.py), report_ir entegrasyonu, index satırı, bozuk zip (BadArchive)."""
import json
from types import SimpleNamespace

import pytest

from pcs7_analyzer import __version__, confirm, index_page, quality
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.report import build_document
from pcs7_analyzer.report_ir import build_ir
from pcs7_analyzer.source import BadArchive, open_source


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("q_demo")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def test_compute_counts(an):
    q = quality.compute(an)
    assert q["hw_total"] == len(an.stations) and q["hw_sure"] == sum(1 for s in an.stations if s.kind == "cfg")
    n = len(an.as_folders)
    assert q["folders_total"] + q["folders_empty"] + q["folders_ob_only"] == n and q["folders_sure"] <= q["folders_total"]
    from pcs7_analyzer.report import confirm_items      # raporun teyit bölümüyle aynı sayı (report_ir stats.confirm_count)
    assert q["confirm"] == len(confirm_items(an)) <= len(confirm.collect(an))      # birleştirme maddeleri azaltır, artırmaz
    assert q["warnings"] == len(an.warnings)


def test_line_format_and_clean():
    q = {"hw_sure": 3, "hw_total": 5, "folders_sure": 12, "folders_total": 15, "confirm": 17, "warnings": 0}
    s = quality.line(q)
    assert s == "Veri kalitesi: HW kesin 3/5 · Block klasörü eşleşmesi 12/15 · Teyit edilecek noktalar 17"
    assert confirm.is_clean(s)
    assert quality.line({"confirm": 2}) == "Veri kalitesi: Teyit edilecek noktalar 2"


def _folder(label, counts, conf="high"):
    return SimpleNamespace(as_label=label, counts=counts, mapping_confidence=conf)


def _stub(folders):
    return SimpleNamespace(stations=[], as_folders=folders, warnings=[], pcs7_family="V8.1", pcs7_family_confidence="high",
                           discovery=SimpleNamespace(projects=[], cfg_exports=[]), os_projects=[], unmatched_os_copies=[],
                           not_checked=[], open_items=[], findings=[])


def test_empty_folders_not_in_denominator():
    an_ = _stub([_folder(f"E{i}", {}) for i in range(3)] + [_folder("AS1", {"FB": 2, "OB": 1})])
    q = quality.compute(an_)
    assert (q["folders_sure"], q["folders_total"], q["folders_empty"], q["folders_ob_only"]) == (1, 1, 3, 0)
    assert quality.line(q) == "Veri kalitesi: Block klasörü eşleşmesi 1/1 (boş 3 hariç) · Teyit edilecek noktalar 0"


def test_ob_only_folder_visible_but_not_counted():
    an_ = _stub([_folder("AS1", {"FB": 2}), _folder("AS2", {"OB": 1}, "low"), _folder("AS3", {"OB": 2, "FB": 0}, "low")])
    q = quality.compute(an_)
    assert (q["folders_total"], q["folders_ob_only"], q["folders_empty"]) == (1, 2, 0)
    assert "yalnız OB 2 hariç" in quality.line(q)
    items = confirm._situation_items(an_)
    ob = [i for i in items if "OB" in i.topic]
    assert len(ob) == 1 and "AS2" in ob[0].action and "AS3" in ob[0].action and "HW Config / NetPro" in ob[0].action
    assert not any("Block klasörü ↔ AS" in i.topic for i in items)


def test_line_ob_and_empty_example():
    q = {"folders_sure": 5, "folders_total": 5, "folders_ob_only": 4, "folders_empty": 133, "confirm": 2}
    assert quality.line(q) == "Veri kalitesi: Block klasörü eşleşmesi 5/5 (yalnız OB 4, boş 133 hariç) · Teyit edilecek noktalar 2"
    assert confirm.is_clean(quality.line(q))


def test_ir_has_quality_and_version(an):
    ir = build_ir(an, build_document(an, full=False))
    assert ir["tool_version"] == __version__
    assert ir["quality"] == quality.compute(an)


def test_index_shows_quality(tmp_path):
    q = {"hw_sure": 1, "hw_total": 2, "folders_sure": 0, "folders_total": 0, "confirm": 4, "warnings": 0}
    (tmp_path / "report_ir.json").write_text(json.dumps({"stats": {}, "quality": q}), encoding="utf-8")
    assert any(x.startswith("Veri kalitesi: HW kesin 1/2") for x in index_page.summary_lines(tmp_path))


def test_inventory_summary_has_quality(tmp_path):
    inv = SimpleNamespace(source="s", created="c", discovery=None, folder_as={"a": "AS1 (x)", "b": "AS2 (ÇIKARIM)"},
                          confirm=[1], warnings=[])
    index_page.write_inventory_summary(inv, tmp_path)
    q = json.loads((tmp_path / "envanter_ozet.json").read_text(encoding="utf-8"))["quality"]
    assert (q["folders_sure"], q["folders_total"], q["confirm"]) == (1, 2, 1)


def test_bad_zip_raises_badarchive(tmp_path):
    p = tmp_path / "bozuk.zip"
    p.write_bytes(b"PK\x03\x04 bu bir zip degil")
    with pytest.raises(BadArchive) as ei:
        open_source(p)
    assert "bozuk" in str(ei.value)
    t = tmp_path / "kesik.zip"
    t.write_bytes(b"PK\x05\x06" + b"\x00" * 10)    # eksik end-of-central-directory
    with pytest.raises(BadArchive):
        open_source(t)
