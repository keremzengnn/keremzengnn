"""P2-1: dahili bulgu modeli (evidence_class A-F, 4 seviyeli güven, risk, neden sınıfı K / L, NC-id) yalnız findings.json /
forensic_coverage.json / backup_map.json / unknown.log'da; kullanıcı çıktılarında etiket yok. Tamamen sentetik."""
import json
import re
import zipfile
from pathlib import Path

import pytest

from pcs7_analyzer import cli
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.model import (CONFIDENCE_LEVELS, EVIDENCE_CLASSES, RISK_LEVELS, Confidence, Finding, Severity)
from pcs7_analyzer.readiness import (REASON_CLASSES, REASON_PLAIN, _METHODS, classify_reason, confidence_level_of, coverage_json,
                                     evidence_class_of, finding_model, findings_json, risk_of, subsystem_of)

INTERNAL_FILES = {"findings.json", "forensic_coverage.json", "backup_map.json", "unknown.log"}
FORBIDDEN_TOKENS = re.compile(r"evidence_class|VERIFIED PROJECT FACT|ENGINEERING INTERPRETATION|NOT VERIFIABLE|MISSING_REASON"
                              r"|\bKANIT\b|ÇIKARIM|heuristic|(?-i:\bMEDIUM\b)", re.I)       # 'medium' küçük harf = CSS
INTERNAL_KEYS = {"evidence_class", "confidence_level", "risk", "finding_id", "parser_method", "customer_input_required",
                 "site_verification_required", "subsystem", "category"}


def _f(conf=Confidence.HIGH, sev=Severity.HIGH, sources=None, confirm="", check="HW_RELEASED", blocking=False):
    return Finding(check, "t", sev, "d", list(sources or []), conf, "AS01", blocking, "F-001", confirm)


def _text_of(p: Path) -> str:
    if p.suffix.lower() in (".docx", ".xlsx", ".dotx", ".zip"):
        try:
            with zipfile.ZipFile(p) as z:
                return "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist()
                                 if n.endswith((".xml", ".rels", ".txt", ".md", ".json", ".csv")))
        except zipfile.BadZipFile:
            return ""
    if p.suffix.lower() in (".md", ".html", ".txt", ".csv", ".json", ".log"):
        return p.read_text(encoding="utf-8", errors="ignore")
    return ""


@pytest.fixture(scope="module")
def demo_out(tmp_path_factory):
    root = tmp_path_factory.mktemp("fm")
    proj = build_demo_project(root / "demo")
    out = root / "out"
    cli.run(proj, out, log=lambda m: None)
    return out


def test_enums_and_reason_classes():
    assert tuple(EVIDENCE_CLASSES) == tuple("ABCDEF")
    assert set(CONFIDENCE_LEVELS) == {"HIGH", "MEDIUM", "LOW", "NOT VERIFIABLE"}
    assert "BLOCKER" in RISK_LEVELS and "NOT VERIFIED" in RISK_LEVELS
    assert {"K", "L"} <= set(REASON_CLASSES) and set(REASON_PLAIN) == set(REASON_CLASSES)
    assert "SIMATIC Manager" in REASON_PLAIN["K"] and "eksik veya bozuk" in REASON_PLAIN["L"]
    assert Confidence.HIGH.value == "high" and Confidence.LOW.value == "low" and len(Confidence) == 2
    assert classify_reason("Kesik SUBBLK.DBF: kayıtların bir kısmı okunamadı") == "L"
    assert classify_reason("CPU parametreleri okunmadı") == "K"
    assert classify_reason("online PLC gerekir") == "E"          # eski sınıflar aynı


def test_low_never_verified_class_and_high_never_interpretation():
    for sev in Severity:
        for confirm in ("", "teyit et"):
            for src in ([], ["a/SUBBLK.DBF"], ["a/b.cfg", "x/y.s7h"], ["[1] 4.3"]):
                low = _f(Confidence.LOW, sev, src, confirm)
                assert evidence_class_of(low) in ("D", "E")
                assert evidence_class_of(low) == ("E" if confirm else "D")
                assert evidence_class_of(_f(Confidence.HIGH, sev, src, confirm)) in ("A", "B", "C")


def test_evidence_and_levels():
    assert evidence_class_of(_f(sources=["p/ombstx/offline/0001/SUBBLK.DBF"])) == "A"
    assert evidence_class_of(_f(check="LICENSES")) == "C" and evidence_class_of(_f(check="ARCHIVES")) == "B"
    assert evidence_class_of(_f(sources=["[1] 4.3"])) == "C"
    assert confidence_level_of(_f()) == "HIGH"
    assert confidence_level_of(_f(Confidence.LOW, sources=["a/b.cfg"])) == "LOW"
    assert confidence_level_of(_f(Confidence.LOW, sources=["a/b.cfg", "a/HOBJECT1.DBF"])) == "MEDIUM"
    assert risk_of(_f(blocking=True)) == "BLOCKER" and risk_of(_f(sev=Severity.MEDIUM)) == "MEDIUM"
    assert risk_of(_f(sev=Severity.LOW)) == "LOW" and risk_of(_f(Confidence.LOW, Severity.LOW)) == "INFORMATION"
    # Finding.verified ve to_dict değişmedi
    assert _f().verified and not _f(Confidence.LOW).verified and _f().to_dict()["confidence"] == "high"


def test_findings_json_model(demo_out):
    js = json.loads((demo_out / "findings.json").read_text(encoding="utf-8"))
    assert js
    ids = [d["finding_id"] for d in js]
    assert len(ids) == len(set(ids)) and all(i for i in ids)
    for d in js:
        assert {"evidence_class", "confidence_level", "risk", "category", "subsystem", "parser_method",
                "customer_input_required", "site_verification_required"} <= set(d)
        assert d["evidence_class"] in EVIDENCE_CLASSES and d["confidence_level"] in CONFIDENCE_LEVELS and d["risk"] in RISK_LEVELS
        assert d["subsystem"] in _METHODS or d["subsystem"] == "project", d["check_id"]
        if d["status"] == "VERİ YOK":
            assert d["finding_id"].startswith("NC-") and d["evidence_class"] == "F"
            assert d["confidence_level"] == "NOT VERIFIABLE" and d["risk"] == "NOT VERIFIED"
            assert d["reason_class"] in REASON_CLASSES
            assert "fid" not in d
        else:
            assert d["finding_id"] == d["fid"] and d["finding_id"].startswith("F-")
            if d["confidence"] == "low":
                assert d["evidence_class"] in ("D", "E") and d["confidence_level"] in ("LOW", "MEDIUM")
            else:
                assert d["evidence_class"] in ("A", "B", "C") and d["confidence_level"] == "HIGH"


def test_finding_model_fields_and_subsystems(demo_out):
    an = analyze(build_demo_project(demo_out.parent / "d2"))
    for f in an.findings:
        m = finding_model(f)
        assert m["finding_id"] == f.fid and isinstance(m["backup_source_path"], list) and isinstance(m["siemens_source"], list)
    assert subsystem_of("HW_CPU_PROPS") == "cpu_param" and subsystem_of("LIB_SFC") == "sfc" and subsystem_of("COMM_ID_CONFLICT") == "netpro"
    assert finding_model(_f(check="HW_CPU_PROPS"))["site_verification_required"] is True
    assert {"customer_input_required", "site_verification_required", "parser_method", "confidence_level"} <= set(coverage_json(an)[0])


def test_internal_files_only_hold_labels(demo_out):
    fc = json.loads((demo_out / "forensic_coverage.json").read_text(encoding="utf-8"))
    assert set(fc["evidence_classes"]) == set("ABCDEF") and "K" in fc["reason_classes"] and "L" in fc["reason_classes"]
    assert json.loads((demo_out / "backup_map.json").read_text(encoding="utf-8"))["reason_classes"]
    ri = (demo_out / "report_ir.json").read_text(encoding="utf-8")
    assert not any(f'"{k}"' in ri for k in ("evidence_class", "confidence_level", "parser_method", "customer_input_required",
                                            "site_verification_required"))        # IR değişmez


def test_forbidden_tokens_not_in_user_outputs(demo_out):
    seen = 0
    for p in sorted(demo_out.rglob("*")):
        if not p.is_file() or p.name in INTERNAL_FILES or p.name.endswith("_tanisi.txt") or p.name == "rapor.json":
            continue          # *_tanisi.txt: geliştirici tanı dosyası (kullanıcı çıktısı değil)
        txt = _text_of(p)
        seen += bool(txt)
        m = FORBIDDEN_TOKENS.search(txt)
        assert not m, f"{p.name}: yasak etiket {m.group(0)!r}"
    assert seen >= 5
    names = {p.name for p in demo_out.iterdir()}
    assert {"rapor.md", "rapor.html", "index.html"} <= names


def test_pdm_negative_wording(tmp_path):
    from pcs7_analyzer.readiness import coverage_table
    an = analyze(build_demo_project(tmp_path))
    rows = {r.key: r for r in coverage_table(an)}
    assert "parametrelenmiş cihaz yok" not in rows["pdm"].read
    for s in an.stations:
        s.pdm_used = False
    an.discovery.markers = dict(an.discovery.markers)
    rows = {r.key: r for r in coverage_table(an)}
    assert "cihaz yok" not in rows["pdm"].read
    if rows["pdm"].read.startswith("Evet"):
        assert "tespit edilmedi" in rows["pdm"].read


def test_finding_model_project_object_notes_trace():
    """131 / 143: project / object / notes + OBJID / SUBBLK kayıt no trace yalnız dahili modelde (sentetik değerler)."""
    f = _f()
    f.project, f.object, f.notes = "PRJ_SYN", "FB100", "sentetik not"
    f.trace = [{"kind": "objid", "value": 4711, "path": "hOmSave7/s7hstatx/HOBJECT1.DBF"},
               {"kind": "subblk_record", "value": 17, "path": "ombstx/offline/00000001/SUBBLK.DBF"}]
    m = finding_model(f)
    assert (m["project"], m["object"], m["notes"]) == ("PRJ_SYN", "FB100", "sentetik not")
    assert m["trace_objid"] == [4711] and m["trace_record_no"] == [17] and len(m["trace"]) == 2
    d = f.to_dict()
    assert d["trace"][0]["value"] == 4711


def test_finding_model_defaults_empty():
    m = finding_model(_f())
    assert m["project"] == "" and m["object"] == "" and m["notes"] == ""
    assert m["trace"] == [] and m["trace_objid"] == [] and m["trace_record_no"] == []
