"""PK-6: compile sırası, dry-run test planı, rol bazında update / temiz kurulum (roadmap.py). Sentetik Analysis görünümü."""
from types import SimpleNamespace as N

from pcs7_analyzer import roadmap
from pcs7_analyzer.model import Confidence, Finding, Severity
from pcs7_analyzer.roadmap import (COMPILE_COLUMNS, DRY_RUN_COLUMNS, INSTALL_COLUMNS, INTERNAL, build_roadmap, compile_sequence,
                                   dry_run_plan, extra_tables, install_mode_rows, render_html, render_markdown)


def _f(cid, scope, fid):
    return Finding(cid, cid, Severity.MEDIUM, "x", scope=scope, fid=fid, confidence=Confidence.HIGH)


def _an(fam="V8.1", findings=(), os_projects=(), features=("APL",), stations=()):
    b = N(as_label="AS01", counts={"FB": 3}, as_kind="proses", libraries={"APL": {"AdvLib91": 5}}, fb_instances={},
          features=list(features), info=N(project="P1", dbf="P1/SUBBLK.DBF"), block_names=[])
    return N(as_folders=[b], stations=list(stations), findings=list(findings), not_checked=[], os_projects=list(os_projects),
             pcs7_family=fam, warnings=[], target="V10.0SP2", project_name="P", source="x", tool_version="t")


def test_compile_sequence_has_twelve_steps_with_sources():
    rows = compile_sequence(_an(os_projects=[N(role="server")]))
    assert len(rows) == 12 and all(len(r) == len(COMPILE_COLUMNS) for r in rows)
    assert [r[0] for r in rows] == [str(i) for i in range(1, 13)]
    titles = " | ".join(r[1] for r in rows)
    for needed in ("NetPro: save and compile", "Picture object generation", "OS Project Editor", "Save and reorganize"):
        assert needed in titles
    assert all(r[4] for r in rows)                                   # her adımın kaynağı var
    assert not any(w in " ".join(" ".join(r) for r in rows) for w in ("KANIT", "ÇIKARIM", "FAT", "SAT "))


def test_compile_sequence_marks_inapplicable_steps():
    rows = compile_sequence(_an(os_projects=[], features=()))
    by = {r[1]: r[3] for r in rows}
    assert by["Picture object generation"].startswith("Bu projede gerekmez")
    assert by["Update Block Types"].startswith("Bu projede gerekmez")
    assert by["NetPro: save and compile"] == "Tüm AS"


def test_roadmap_has_netpro_picture_object_and_reorganize_steps():
    phases = build_roadmap(_an(os_projects=[N(role="server")]))
    titles = {p.id: [s.title for s in p.steps] for p in phases}
    assert any("NetPro" in t for t in titles["P3"])
    assert any("picture object generation" in t for t in titles["P4"])
    assert any("reorganize" in t for t in titles["P5"])
    for p in phases:
        for s in p.steps:
            if "NetPro" in s.title or "reorganize" in s.title:
                assert INTERNAL in s.sources


def test_dry_run_plan_only_from_findings_or_internal():
    an = _an(findings=[_f("LIB_F_SYSTEM", "AS01", "F-001"), _f("COMM_AS_AS", "AS01", "F-002")])
    rows = dry_run_plan(an)
    assert rows and all(len(r) == len(DRY_RUN_COLUMNS) for r in rows)
    areas = {r[0] for r in rows}
    assert {"AS", "F", "Haberleşme"} <= areas and "OS" not in areas           # OS projesi yok
    f_row = next(r for r in rows if r[0] == "F")
    assert f_row[2] == "F-001" and "LIB_F_SYSTEM" in f_row[4]
    comm = next(r for r in rows if r[0] == "Haberleşme")
    assert comm[2] == "F-002"
    assert not any("Modbus" in r[1] for r in rows)                               # bulgu yok -> case yok
    assert all(r[4] for r in rows)
    assert not any(w in " ".join(" ".join(r) for r in rows) for w in ("KANIT", "ÇIKARIM", "FAT", "SAT "))


def test_dry_run_plan_without_findings_has_only_generic_rows():
    rows = dry_run_plan(_an())
    assert rows and all(r[2] == "-" and INTERNAL in r[4] for r in rows)


def test_install_mode_rule_by_version():
    from pcs7_analyzer.report import DIRECT_UPDATE_RULE
    old = install_mode_rows(_an("V8.1"))
    assert [r[0] for r in old] == ["ES", "OS server", "OS client", "PH (Process Historian)"]
    assert all(len(r) == len(INSTALL_COLUMNS) for r in old)
    assert all(DIRECT_UPDATE_RULE in r[2] and r[2].startswith("Temiz kurulum") for r in old)
    assert all("4.4.1.3" in r[4] for r in old)
    v91 = install_mode_rows(_an("V9.1"))
    assert "V9.1 SP2 ise yerinde" in v91[0][2] and "temiz kurulum" in v91[0][2]
    v10 = install_mode_rows(_an("V10.0"))
    assert v10[0][2].startswith("Yerinde update")
    unk = install_mode_rows(_an(None))
    assert "okunamadı" in unk[0][1] and "Kurulu sürümü müşteriden al" in unk[0][2]


def test_render_includes_extra_tables_and_no_extra_section():
    an = _an(os_projects=[N(role="server")])
    assert [t for t, _, _ in extra_tables(an)][0] == "Compile sırası (dry-run)"
    md = render_markdown(an)
    assert "## Compile sırası (dry-run)" in md and "## Dry-run test planı" in md and "update / temiz kurulum" in md
    html = render_html(an)
    assert html.count("<section") == len(build_roadmap(an)) + 1
    assert "Compile sırası (dry-run)" in html and "KANIT" not in html and "ÇIKARIM" not in html


def test_extra_table_failure_is_isolated(monkeypatch):
    an = _an()
    monkeypatch.setattr(roadmap, "dry_run_plan", lambda a: 1 / 0)
    titles = [t for t, _, _ in extra_tables(an)]
    assert "Dry-run test planı" not in titles and "Compile sırası (dry-run)" in titles
    assert any("Dry-run test planı" in w for w in an.warnings)
