"""P2-2: forensics.py (tamlık, parser kapsamı, kullanılmayan dosya, coverage %). Sentetik."""
import json

from pcs7_analyzer import cli, forensics
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.readiness import coverage_pct, coverage_table, confidence_level
from pcs7_analyzer.report import backup_confidence


def test_completeness_levels_and_label(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    c = forensics.completeness(an)
    assert c["level"] in forensics.LEVELS and c["level"] != forensics.UNKNOWN
    lab = forensics.completeness_label(an)
    assert lab.startswith("Backup tamlığı:") and "%" not in lab and "COMPLETE" not in lab
    an.discovery.projects, an.discovery.multiprojects, an.discovery.libraries = [], [], []
    an.discovery.os_projects, an.discovery.block_folders, an.discovery.s7h_files = [], [], []
    an.discovery.cfg_exports = an.discovery.symbol_exports = an.discovery.wincc_exports = []
    an.discovery.installed_sw_files = an.discovery.alm_key_files = []
    assert forensics.completeness(an)["level"] == forensics.UNKNOWN


def test_parser_coverage_derived_from_coverage_table(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    pc = forensics.parser_coverage(an)
    assert len(pc["rows"]) == len(coverage_table(an))
    assert set(pc["counts"]) == set(forensics.PARSER_STATUSES) and sum(pc["counts"].values()) == len(pc["rows"])
    assert all(r["parser_status"] in forensics.PARSER_STATUSES for r in pc["rows"])


def test_forensic_extras_dbf_catalog_and_generations(tmp_path):
    from pcs7_analyzer.source import FolderSource
    root = build_demo_project(tmp_path)
    an = analyze(root)
    with FolderSource(root) as src:
        ex = forensics.forensic_extras(an, src)
    assert {"dbf_catalog", "parser_generations"} <= set(ex)
    cat = ex["dbf_catalog"]
    assert cat.get("note") == "pakette yok" or cat["tables"] == len(cat["entries"]) > 0
    no_src = forensics.forensic_extras(an)
    assert "dbf_catalog" not in no_src and "parser_generations" in no_src


def test_coverage_pct_matches_report_thresholds(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    lab, pct, unread = backup_confidence(an)
    cp = coverage_pct(an)
    assert cp["pct"] == pct and cp["unread"] == unread
    assert confidence_level(100) == "full" and confidence_level(75) == "most" and confidence_level(40) == "partial"
    assert confidence_level(39.9) == "low"


def test_unused_files_masked_and_not_in_rapor_json(tmp_path):
    proj = build_demo_project(tmp_path / "demo")
    out = tmp_path / "out"
    cli.run(proj, out)
    js = json.loads((out / "forensic_coverage.json").read_text(encoding="utf-8"))
    assert {"completeness", "parser_coverage", "coverage_pct", "unused_files"} <= set(js)
    text = json.dumps(js["unused_files"], ensure_ascii=False)
    assert str(tmp_path) not in text and "\\" not in text
    for e in js["unused_files"]["entries"]:
        assert {"path", "extension", "probable_subsystem", "reason", "source"} <= set(e)
    assert "unused_count" not in (out / "rapor.json").read_text(encoding="utf-8")
