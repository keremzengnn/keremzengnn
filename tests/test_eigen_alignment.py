"""Eigen 'Project understanding' hizalaması: Projeler rolü, AS başına chart sayımı (PH + LOADREFS), rack / PS satırı.
Tamamen sentetik (tests/test_plant_hierarchy_wiring + test_loadrefs yardımcıları); gerçek ad / sayı yok."""
from collections import Counter

import pytest

from pcs7_analyzer import report
from pcs7_analyzer.analyze import analyze, chart_count_rows, chart_line, chart_text, ph_chart_map
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import _rack_ps_parts, build_inventory
from pcs7_analyzer.parsers.loadrefs import parse_loadrefs
from test_plant_hierarchy_wiring import _put

LR_HDR = " ***** LoadRefs of <PRJ\\AS01\\CPU 1\\PRG1\\Charts> on 02/03/21 10:00:00"
LR_BODY = [
    "@CPU_RT(1) [FC700] (LD ) -> (LD ) -> OB_END [FC280]       (LD )  ",
    "@PA_CPU(1) [FC701] (LD ) -> (LD ) -> CPU_X [FB128]        (LD )  ",
    "Alpha(1) [FC800]    (LD ) -> (LD ) -> Alpha.Blk1 [DB10]  (LD )  ",
    "Beta(1) [FC801]     (LD ) -> (LD ) -> Beta.Blk2 [DB11]   (LD )  ",
    "Gamma(1) [FC802]    (LD ) -> (LD ) -> Gamma.Blk3 [DB12]  (LD )  ",
]


def _put_loadrefs(root, header=LR_HDR, rel="DEMO_MP/AS01/ES_LOC/1/GEN/LOADREFS.LOG"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(("\r\n".join(["", header, ""] + LR_BODY) + "\r\n").encode("latin1"))
    return p


def _chart_row(inv):
    return next((r for r in inv.sheet("Mevcut durum").rows if r[0] == "Chart"), None)


def test_ph_and_loadrefs_both(tmp_path):
    root = build_demo_project(tmp_path / "d")
    _put(root, tmp_path)
    lr = _put_loadrefs(root)
    parsed = parse_loadrefs(lr)
    assert parsed.system_chart_count == 2 and parsed.user_chart_count == 3     # kullanıcı adayı sayısı chart diye yazılmaz
    an = analyze(root)
    row = next(r for r in an.chart_counts if r["label"] == "AS01")
    assert (row["charts"], row["sfc"], row["system"], row["scope"]) == (3, 1, 2, "as")
    assert chart_text(row) == "3 chart (hiyerarşide) · 2 sistem chart'ı · 1 SFC"
    arch = report.architecture_items(an)
    assert any(i.startswith("**Chart:** AS01: 3 chart (hiyerarşide) · 2 sistem chart'ı · 1 SFC") for i in arch)
    assert len(arch) <= report.ARCH_MAX
    inv = build_inventory(root)
    assert _chart_row(inv)[2].startswith("AS01: 3 chart (hiyerarşide) · 2 sistem chart'ı · 1 SFC")
    sh = inv.sheet("Block klasörleri")
    assert sh.headers[-1] == "Chart"
    assert any(r[-1] == "3 chart (hiyerarşide) · 2 sistem chart'ı · 1 SFC" for r in sh.rows)


def test_loadrefs_only_no_user_chart_count(tmp_path):
    root = build_demo_project(tmp_path / "d")
    _put_loadrefs(root)
    an = analyze(root)
    row = next(r for r in an.chart_counts if r["label"] == "AS01")
    assert row["charts"] is None and row["system"] == 2
    assert chart_text(row) == "2 sistem chart'ı"            # PH yok: chart sayısı yazılmaz
    inv = build_inventory(root)
    assert "hiyerarşide" not in _chart_row(inv)[2] and "3 chart" not in _chart_row(inv)[2]


def test_ph_only_no_system(tmp_path):
    root = build_demo_project(tmp_path / "d")
    _put(root, tmp_path)
    an = analyze(root)
    assert chart_line(an.chart_counts) == "AS01: 3 chart (hiyerarşide) · 1 SFC"


def test_no_data_nothing_written(tmp_path):
    root = build_demo_project(tmp_path / "d")
    an = analyze(root)
    assert an.chart_counts == [] and not any(i.startswith("**Chart:**") for i in report.architecture_items(an))
    inv = build_inventory(root)
    assert _chart_row(inv) is None and "Chart" not in inv.sheet("Block klasörleri").headers


def test_unmatched_loadrefs_station_ignored(tmp_path):
    root = build_demo_project(tmp_path / "d")
    _put_loadrefs(root, header=" ***** LoadRefs of <PRJ\\BASKA\\CPU 1\\PRG1\\Charts> on 02/03/21 10:00:00")
    assert analyze(root).chart_counts == []


def test_multi_as_project_level_row():
    folders = [("P", "AS01", "AS01", "PRG1"), ("P", "AS02", "AS02", "PRG2")]
    items = [{"project_dir": "P", "rel": "x", "station": "AS02", "cpu": "C", "program": "PRG2", "system": 8}]
    rows = chart_count_rows(folders, ph_chart_map([("P", {"confidence": "high", "objects": {"chart": 40, "sfc": 2}})]), items)
    by = {r["label"]: r for r in rows}
    assert by["AS02"]["system"] == 8 and by["AS02"]["charts"] is None          # PH AS'e bölünmez
    assert "AS01" not in by
    assert by["P"]["scope"] == "project" and (by["P"]["charts"], by["P"]["sfc"]) == (40, 2)
    assert "P (proje, birden çok AS): 40 chart (hiyerarşide) · 2 SFC" in chart_line(rows)
    # yapısı doğrulanamayan hiyerarşi sayıya girmez
    assert ph_chart_map([("P", {"confidence": "low", "objects": {"chart": 5}})]) == {}


def test_projects_role_and_path(tmp_path):
    root = build_demo_project(tmp_path / "d")
    sh = build_inventory(root).sheet("Projeler")
    assert sh.headers[:4] == ["Tür", "Ad", "Multiproject", "En yeni tarih"] and sh.headers[4:] == ["Rol", "Yol"]
    proj = [r for r in sh.rows if r[0] == "Proje"]
    assert proj and all(r[4] in ("Automation system", "Engineering-OS", "Automation system + Engineering-OS", "") for r in proj)
    assert any("Automation system" in r[4] for r in proj)
    assert all(r[5] for r in sh.rows if r[0] == "Proje")


def test_rack_ps_parts():
    items = Counter({("Rack", "6ES7 400-1JA01-0AA0", "UR2", ""): 2, ("PS", "6ES7 405-0KA02-0AA0", "PS 405 10A", ""): 2,
                     ("CPU", "6ES7 410-5HX08-0AB0", "CPU 410-5H", "V8.2"): 2})
    assert _rack_ps_parts(items) == ["Rack UR2 ×2", "PS 405 10A ×2"]
    assert _rack_ps_parts({}) == []


def test_s22_note_decision_recorded():
    from mock_customer import SCENARIOS as SPECS
    s22 = next(s for s in SPECS if s.name.startswith("S22"))
    assert "Karar verildi: OS nesnesi olan PC server" in s22.note and "bekliyor" not in s22.note
