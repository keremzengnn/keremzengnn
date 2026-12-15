"""Plant Hierarchy (AMObjs/AMDBase.db) bağlantısı: analiz + envanter + rapor + paket. Sentetik fixture (test_plant_hierarchy)."""
import json
import shutil

import pytest

import pcs7_analyzer.inventory as invm
from pcs7_analyzer import report
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.collect import collect
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import build_inventory
from test_plant_hierarchy import TREE, _db


def _put(bk, tmp_path, tree=TREE, links=None, rel="DEMO_MP/AS01/AMOBJS/AMDBase.db"):
    kw = {} if links is None else {"links": links}
    (tmp_path / "phsrc").mkdir(exist_ok=True)
    src = _db(tmp_path / "phsrc", tree=tree, **kw)
    dst = bk / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(src, dst)
    return dst


@pytest.fixture()
def bk(tmp_path):
    root = build_demo_project(tmp_path / "d")
    _put(root, tmp_path)
    return root


def test_analysis_summary(bk):
    an = analyze(bk)
    assert list(an.plant_hierarchies) == ["AS01"]
    s = an.plant_hierarchies["AS01"]
    assert (s["nodes"], s["roots"], s["depth"], s["confidence"]) == (6, 2, 3, "high")
    assert s["charts"] == 3 and s["sfc"] == 1 and s["root_names"] == ["Tesis A", "Tesis B"]
    assert an.project_class is None or an.project_class.metrics["plant_hierarchy_nodes"] == 6
    assert not any(e.module == "plant_hierarchy" for e in an.unknown.entries)


def test_report_lines(bk):
    an = analyze(bk)
    assert report.plant_hierarchy_text(an) == "6 düğüm, 2 kök (Tesis A, Tesis B), derinlik 3"
    full = report.render_markdown(an, report.build_document(an, full=True))
    assert "**Plant Hierarchy:** 6 düğüm, 2 kök (Tesis A, Tesis B), derinlik 3." in full
    assert "Plant hierarchy proje sınıfı ölçütü değildir" in full
    word = report.build_document(an, full=False)
    arch = next(b for b in word if getattr(b, "items", None) and any("**AS:**" in i for i in b.items))
    assert any("Plant Hierarchy" in i for i in arch.items) and len(arch.items) <= report.ARCH_MAX
    assert not any("Plant hierarchy proje sınıfı" in getattr(b, "text", "") for b in word)
    assert "ÇIKARIM" not in report.plant_hierarchy_text(an)


def test_no_amdbase_no_output(tmp_path):
    root = build_demo_project(tmp_path / "d")
    an = analyze(root)
    assert an.plant_hierarchies == {} and report.plant_hierarchy_text(an) == ""
    inv = build_inventory(root)
    assert not inv.has("Plant hierarchy")
    assert not any(r[0] == "Plant hierarchy" for r in inv.sheet("Mevcut durum").rows)


def test_inventory_tree_sheet(bk):
    inv = build_inventory(bk)
    sh = inv.sheet("Plant hierarchy")
    assert sh.headers == ["Proje", "Seviye / yol", "Ad", "Yorum", "Chart", "SFC"]
    assert len(sh.rows) == 6
    r = {row[2].strip(): row for row in sh.rows}
    assert r["Tesis A"][1] == "1 · Tesis A" and r["Tesis A"][2] == "Tesis A"
    assert r["Alt 1"][1] == "3 · Tesis A\\Bolum 1\\Alt 1" and r["Alt 1"][2] == "    Alt 1"          # girinti
    assert r["Bolum 1"][3] == "uydurma aciklama" and r["Bolum 1"][4] == 1 and r["Bolum 1"][5] == 1
    assert r["Bolum 3"][3] == "" and r["Bolum 3"][4] == ""
    # ağaç sırası: ebeveyn çocuklarından önce, kardeşler sırayla
    assert [row[2].strip() for row in sh.rows] == ["Tesis A", "Bolum 1", "Alt 1", "Bolum 2", "Tesis B", "Bolum 3"]
    cur = [row for row in inv.sheet("Mevcut durum").rows if row[0] == "Plant hierarchy"]
    assert len(cur) == 1 and "6 düğüm, kök 2, derinlik 3 (AS01)" in cur[0][2]
    names = [s.name for s in inv.sheets]
    assert names.index("Plant hierarchy") > names.index("Block klasörleri")


def test_inventory_flat_when_low_confidence(tmp_path):
    root = build_demo_project(tmp_path / "d")
    bad = [dict(t) for t in TREE]
    bad[1]["parent"] = 99                                   # ebeveyn yok -> ağaç doğrulanamaz
    _put(root, tmp_path, tree=bad)
    inv = build_inventory(root)
    sh = inv.sheet("Plant hierarchy")
    assert len(sh.rows) == 6 and all(row[1] == "" and row[2] == row[2].lstrip() for row in sh.rows)
    assert "hiyerarşi yapısı doğrulanamadı" in sh.note
    cur = next(row for row in inv.sheet("Mevcut durum").rows if row[0] == "Plant hierarchy")
    assert "doğrulanamadı" in cur[2] and "kök" not in cur[2]
    an = analyze(root)
    assert an.plant_hierarchies["AS01"]["confidence"] == "low" and an.plant_hierarchies["AS01"]["root_names"] == []
    assert any(e.module == "plant_hierarchy" for e in an.unknown.entries)


def test_inventory_truncated(bk, monkeypatch):
    monkeypatch.setattr(invm, "PH_MAX_NODES", 4)
    sh = build_inventory(bk).sheet("Plant hierarchy")
    assert len(sh.rows) == 4 and "sonuç kırpıldı, ilk 4 / 6 düğüm" in sh.note


def test_unreadable_amdbase_is_warning_not_crash(tmp_path):
    root = build_demo_project(tmp_path / "d")
    p = root / "DEMO_MP" / "AS01" / "AMOBJS" / "AMDBase.db"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"\x00" * 10_000)
    an = analyze(root)
    assert an.plant_hierarchies == {}
    assert any(e.module == "plant_hierarchy" for e in an.unknown.entries) and any("Plant Hierarchy" in w for w in an.warnings)
    inv = build_inventory(root)
    assert not inv.has("Plant hierarchy") and any("Plant Hierarchy" in w for w in inv.warnings)


def test_library_not_read(tmp_path):
    root = build_demo_project(tmp_path / "d")
    lib = root / "DEMO_MP" / "LIB1"
    lib.mkdir()
    (lib / "LIB1.s7l").write_bytes(b"s7l")
    _put(root, tmp_path, rel="DEMO_MP/LIB1/AMOBJS/AMDBase.db")
    an = analyze(root)
    assert an.plant_hierarchies == {} and an.plant_hier_libraries == ["LIB1"]
    assert not build_inventory(root).has("Plant hierarchy")


def test_package_equals_original(bk, tmp_path):
    z = tmp_path / "paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert not st["errors"]
    a, b = analyze(bk), analyze(z)
    assert a.plant_hierarchies == b.plant_hierarchies and a.plant_hierarchies
    ia, ib = build_inventory(bk), build_inventory(z)
    assert ia.sheet("Plant hierarchy").rows == ib.sheet("Plant hierarchy").rows
    assert json.dumps(a.plant_hierarchies, sort_keys=True) == json.dumps(b.plant_hierarchies, sort_keys=True)


def test_probe_summary_has_no_names(bk):
    from pcs7_analyzer.probes import ph_probe
    from pcs7_analyzer.source import open_source
    with open_source(bk) as src:
        text = "\n".join(ph_probe(src))
    assert "6 düğüm, 2 kök, derinlik 3" in text and "güven high" in text
    assert "Tesis" not in text and "Bolum" not in text
