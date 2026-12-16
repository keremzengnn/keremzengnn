"""PK-1: forensic kapsam (>= 24 alt sistem), dahili neden sınıfı / girdi türü, forensic_coverage.json, discovery işaretleri."""
import json
import re

from pcs7_analyzer import cli, confirm
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.discovery import _markers
from pcs7_analyzer.readiness import (INPUT_KINDS, MIN_FORENSIC_SUBSYSTEMS, REASON_CLASSES, VAR, coverage_table, forensic_coverage)
from pcs7_analyzer.unknown import UnknownRecorder


def test_markers_gsdml_batch_rc_loadprot():
    assert "gsdml" in _markers("x/GSDML-V2.3-Vendor-Dev-20200101.xml")
    assert "gsdml" not in _markers("x/other.xml")
    assert "batch" in _markers("p/B/plant.sbb") and "batch" in _markers("p/B/plant.SBX")
    assert "routecontrol" in _markers("p/RouteControl/a.bin")
    assert "loadprot" in _markers("p/S7Prog/LOADPROT.LOG")
    assert "gsd" in _markers("GSD/SIEM8047.GSD")


def test_at_least_24_subsystems_with_internal_class(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    tab = coverage_table(an)
    assert len(tab) >= MIN_FORENSIC_SUBSYSTEMS
    assert len({r.key for r in tab}) == len(tab)
    for r in tab:
        assert r.found.startswith(("Evet", "Kısmen", "Hayır")) and r.read.startswith(("Evet", "Kısmen", "Hayır")), r.key
        if r.status != VAR:
            assert r.reason in REASON_CLASSES and r.missing != "-", r.key
        if r.read.startswith("Evet"):
            assert not r.found.startswith("Hayır"), r.key          # QA: Okundu Evet iken Bulundu Hayır olamaz
        assert (r.input_kind or "backup") in INPUT_KINDS


def test_forensic_json_shape_and_privacy(tmp_path):
    proj = build_demo_project(tmp_path / "demo")
    an = analyze(proj)
    js = forensic_coverage(an)
    assert js["schema_version"] == 1 and js["subsystem_count"] == len(js["rows"]) >= MIN_FORENSIC_SUBSYSTEMS
    for r in js["rows"]:
        assert {"key", "subsystem", "found", "read", "status", "reason_class", "input_kind", "found_path", "extraction_method"} <= set(r)
        assert r["input_kind"] in INPUT_KINDS
        if r["status"] != VAR:
            assert r["reason_class"] in REASON_CLASSES
    text = json.dumps(js, ensure_ascii=False)
    assert str(tmp_path) not in text and "\\" not in "".join(p for r in js["rows"] for p in r["found_path"])
    assert set(js["reason_counts"]) == {"coverage", "unknown", "not_checked"}
    assert "project" in js["backup_input_kinds"] or "multiproject" in js["backup_input_kinds"]


def test_missing_source_and_batch_rows(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    st = {r.key: r for r in coverage_table(an)}
    # Dosya yoksa 'kullanılmıyor' denmez; beklenen yokluk (arşiv) = backup'ta saklanmayan sınıf
    assert st["runtime_archive"].reason == "D" and "beklenen" in st["runtime_archive"].missing
    assert st["batch"].found == "Hayır" and "kullanılmadığı anlamına gelmez" in st["batch"].missing
    assert st["route_control"].found == "Hayır"
    assert st["cpu_param"].read == "Hayır"
    assert st["profibus"].read != "Evet" and st["profinet"].read != "Evet"      # adres / topoloji uydurulmaz


def test_found_vs_read_split_with_markers(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    d = an.discovery
    d.markers = dict(d.markers, gsdml=2, batch=1, routecontrol=1, awl=3, loadprot=1)
    d.marker_examples = {"gsdml": ["<klasör>/<klasör>/<dosya>"]}
    st = {r.key: r for r in coverage_table(an)}
    assert st["gsdml"].found.startswith("Evet · 2") and st["gsdml"].read == "Hayır" and st["gsdml"].status != VAR
    assert st["gsdml"].found_path == ("<klasör>/<klasör>/<dosya>",)
    assert st["batch"].found.startswith("Evet") and st["batch"].read == "Hayır"
    assert st["route_control"].found.startswith("Evet")
    assert st["source"].found.startswith("Evet · 3") and st["source"].read == "Hayır"
    assert st["compile_log"].found.startswith("Evet") and st["compile_log"].read == "Hayır"
    an.loadprot = {"AS01": {"first": "2020-01-01", "last": "2020-02-01", "errors": 0}}      # PK-3 sözleşmesi
    assert {r.key: r for r in coverage_table(an)}["compile_log"].read == "Evet"


def test_input_kinds_by_reason():
    from pcs7_analyzer.readiness import CoverageRow, input_kind_of
    mk = lambda st, rc: CoverageRow("k", "s", "e", "Hayır", "Hayır", "x", "Hayır", st, rc)      # noqa: E731
    assert input_kind_of(mk(VAR, "")) == "backup"
    assert input_kind_of(mk("Yok", "E")) == "online" and input_kind_of(mk("Yok", "F")) == "online"
    assert input_kind_of(mk("Yok", "G")) == "export" and input_kind_of(mk("Yok", "H")) == "export"
    assert input_kind_of(mk("Yok", "I")) == "customer" and input_kind_of(mk("Yok", "D")) == "customer"
    assert input_kind_of(mk("Yok", "A")) == "backup"


def test_unknown_log_has_class():
    rec = UnknownRecorder()
    rec.add("hwconfig", "a/b.cfg", "dosya okunamadı")
    rec.add("blocks", "a/SUBBLK.DBF", "garip durum", reason_class="C")
    lines = rec.to_log().splitlines()[1:]
    assert lines[0].endswith("[sınıf: A]") and lines[1].endswith("[sınıf: C]")
    assert rec.class_counts() == {"A": 1, "C": 1}
    assert [e["reason_class"] for e in rec.to_list()] == ["A", "C"]


def test_user_output_has_no_internal_labels(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    from pcs7_analyzer.readiness import coverage_user_rows
    txt = "\n".join(" | ".join(r) for r in coverage_user_rows(an))
    assert not re.search(r"\b(high|medium|low|HIGH|MEDIUM|LOW)\b|sınıf|reason|input_kind|güven|kanıt", txt)


def test_data_requests_new_rows(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    keys = [r.key for r in confirm.data_requests(an)]
    assert "hardening" in keys and len(keys) == len(set(keys))
    an.discovery.markers = dict(an.discovery.markers, gsd=1)
    assert "gsd" in [r.key for r in confirm.data_requests(an)] or not any(  # GSD cihazı yoksa istenmez
        sum((getattr(s, "gsd", None) or {}).values()) for s in an.stations)


def test_cli_writes_forensic_json(tmp_path):
    proj = build_demo_project(tmp_path / "demo")
    out = tmp_path / "out"
    cli.run(proj, out)
    p = out / "forensic_coverage.json"
    assert p.exists()
    js = json.loads(p.read_text(encoding="utf-8"))
    assert js["subsystem_count"] >= MIN_FORENSIC_SUBSYSTEMS
    assert "forensic" not in (out / "rapor.json").read_text(encoding="utf-8").lower()      # rapor.json'a girmez
    assert str(tmp_path) not in p.read_text(encoding="utf-8")
