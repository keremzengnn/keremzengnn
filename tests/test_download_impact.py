"""Download etkisi (roadmap.download_impact) ve 6 boyutlu hazırlık hükmü (report.readiness_dimensions).

Kural kaynakları roadmap.py başındaki yorumda; kaynaksız kombinasyon MANUAL. Birim testleri sentetik Analysis görünümüyle,
bütünleşme testleri tests/mock_customer.py senaryolarıyla (müşteri verisi yok)."""
import re
from types import SimpleNamespace as N

import pytest

import mock_customer as mc
from pcs7_analyzer import roadmap
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import SHEETS, build_workbook
from pcs7_analyzer.model import Confidence, Finding, Severity
from pcs7_analyzer.report import (DIM_COND, DIM_ENG, DIM_HW, DIM_NO_DATA, DIM_NOT_READY, DIM_READY, DIMENSIONS, build_document,
                                  dimension_of, readiness_dimensions, render_markdown)
from pcs7_analyzer.roadmap import (DL_CHANGES, DL_COMPLETE, DL_MANUAL, DL_NO, DL_STOP, DL_TCIR, DOWNLOAD_COLUMNS, INTERNAL,
                                   build_roadmap, download_impact, download_impact_rows)

H410 = ("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H")


def _as(label="AS01", libs=None, sfc=False, fsys=False, n300=0):
    return N(as_label=label, counts={"FB": 3}, as_kind="proses", libraries=libs or {}, fb_instances={300: n300},
             features=[], info=N(project=f"P_{label}", dbf=f"{label}/SUBBLK.DBF"))


def _station(label, cpu=H410, station_text="STATION S7400H , \"x\"", h_sync=0):
    return N(name=label, project=f"P_{label}", cpus=[cpu] if cpu else [], kind="cfg", station_text=station_text, h_sync=h_sync)


def _f(cid, scope, fid, sev=Severity.MEDIUM, blocking=False, conf=Confidence.HIGH):
    return Finding(cid, cid, sev, "x", scope=scope, fid=fid, blocking=blocking, confidence=conf)


def _an(b, st, findings=()):
    return N(as_folders=[b], stations=[st] if st else [], findings=list(findings), not_checked=[])


APL91 = {"APL": {"AdvLib91": 5}}
APL10 = {"APL": {"AdvLb100": 5}, "Basis Library": {"DRIVR100": 2}}


def _one(an):
    rows = download_impact(an)
    assert len(rows) == 1
    return rows[0]


def test_sfc_is_complete_with_manual_source():
    b = _as(libs=APL91, n300=4)
    r = _one(_an(b, _station("AS01", cpu=("6ES7 414-3EM07-0AB0", "V7.0", "CPU 414-3")), [_f("LIB_SFC", "AS01", "F-001")]))
    assert r.cls == DL_COMPLETE and "LIB_SFC" in r.fired and r.why == ["F-001"]
    assert any("9.5" in s for s in r.sources) and "4 SFC instance" in r.reason


def test_410_h_fw_ok_is_tcir_with_sources():
    r = _one(_an(_as(libs=APL91), _station("AS01")))
    assert r.cls == DL_TCIR and "HW_CPU410_FW_TCIR" in r.checks
    assert any("Basis Library Readme" in s and "5.2" in s for s in r.sources) and any("APL Readme" in s and "4.4" in s for s in r.sources)


def test_410_fw_below_threshold_is_complete():
    r = _one(_an(_as(libs=APL91), _station("AS01", cpu=("6ES7 410-5HX08-0AB0", "V8.0", "CPU 410-5H"))))
    assert r.cls == DL_COMPLETE and "FW < V8.1" in r.reason
    assert any("5.1.3" in s for s in r.sources)


def test_non_410_cpu_is_complete():
    r = _one(_an(_as(libs=APL91), _station("AS01", cpu=("6ES7 414-5HM06-0AB0", "V6.0", "CPU 414-5H"))))
    assert r.cls == DL_COMPLETE and "TCiR yok" in r.reason


@pytest.mark.parametrize("cpu,text,why", [
    (("6ES7 410-5HX08-0AB0", "", "CPU 410-5H"), "STATION S7400H , \"x\"", "FW okunamadı"),     # FW okunamadı
    (H410, "STATION S7400 , \"x\"", "H-system değil"),                                          # tek CPU 410-5H: kaynakta H şartı yok
    (None, "STATION S7400H , \"x\"", "CPU okunamadı"),                                          # HW okunamadı
])
def test_unsourced_cpu_combinations_are_manual(cpu, text, why):
    r = _one(_an(_as(libs=APL91), _station("AS01", cpu=cpu, station_text=text)))
    assert r.cls == DL_MANUAL and why in r.reason and r.sources == [INTERNAL]


def test_v10_libraries_changes_only():
    r = _one(_an(_as(libs=APL10), _station("AS01")))
    assert r.cls == DL_CHANGES
    assert any("5.2.3" in s for s in r.sources) and any("6.2.3" in s for s in r.sources)


def test_mixed_v10_and_old_follows_old_path():
    r = _one(_an(_as(libs={"APL": {"AdvLib91": 2, "AdvLb100": 3}}), _station("AS01", cpu=("6ES7 414-5HM06-0AB0", "V6.0", "CPU 414-5H"))))
    assert r.cls == DL_COMPLETE


def test_no_library_is_no_with_internal_source():
    r = _one(_an(_as(libs={}), _station("AS01", cpu=("6ES7 315-2EH14-0AB0", "V3.2", "CPU 315"), station_text="STATION S7300")))
    assert r.cls == DL_NO and r.sources == [INTERNAL] and r.checks


def test_sfc_with_tcir_candidate_is_manual():
    r = _one(_an(_as(libs=APL91), _station("AS01"), [_f("LIB_SFC", "AS01", "F-002")]))
    assert r.cls == DL_MANUAL and "SFC" in r.reason


def test_f_system_blocks_tcir_but_not_complete():
    r = _one(_an(_as(libs=APL91), _station("AS01"), [_f("LIB_F_SYSTEM", "AS01", "F-003", Severity.HIGH)]))
    assert r.cls == DL_MANUAL and "LIB_F_SYSTEM" in r.checks and "F-System" in r.reason
    r = _one(_an(_as(libs=APL91), _station("AS01", cpu=("6ES7 414-5HM06-0AB0", "V6.0", "CPU 414-5H")),
                 [_f("LIB_F_SYSTEM", "AS01", "F-003", Severity.HIGH)]))
    assert r.cls == DL_COMPLETE and "LIB_F_SYSTEM" in r.checks
    r = _one(_an(_as(libs={}), _station("AS01", cpu=("6ES7 315-2EH14-0AB0", "V3.2", "CPU 315"), station_text="STATION S7300"),
                 [_f("LIB_F_SYSTEM", "AS01", "F-003", Severity.HIGH)]))
    assert r.cls == DL_MANUAL


def test_other_library_features_prevent_no():
    r = _one(_an(_as(libs={}), _station("AS01", cpu=("6ES7 315-2EH14-0AB0", "V3.2", "CPU 315"), station_text="STATION S7300"),
                 [_f("LIB_LOGIC_MATRIX", "AS01", "F-004", Severity.HIGH)]))
    assert r.cls == DL_MANUAL


def test_unverified_findings_do_not_decide():
    r = _one(_an(_as(libs=APL91), _station("AS01"), [_f("LIB_SFC", "AS01", "F-005", conf=Confidence.LOW)]))
    assert r.cls == DL_TCIR


def test_unknown_library_version_is_manual():
    r = _one(_an(_as(libs={"APL": {"AdvLibXX": 2}}), _station("AS01")))
    assert r.cls == DL_MANUAL


def test_empty_or_unread_folder_gives_no_row():
    b = _as()
    b.counts = {}
    assert download_impact(_an(b, _station("AS01"))) == []


def test_no_class_requires_no_hw_change_finding():
    """PK-6 / R13: library'siz AS'te HW değişimi / CPU FW bulgusu varsa 'NO' verilmez (MANUAL); bulgu yoksa NO kalır."""
    st = _station("AS01", cpu=("6ES7 414-3EM07-0AB0", "V7.0", "CPU 414-3"), station_text='STATION S7400 , "x"')
    assert _one(_an(_as(), st)).cls == DL_NO
    for cid, scope in (("HW_RELEASED", "AS01"), ("HW_CPU410_FW_TCIR", "AS01 Station"), ("HW_CPU_PRE_0499", ""),
                       ("HW_DISCONTINUED", "AS01")):
        r = _one(_an(_as(), st, [_f(cid, scope, "F-009")]))
        assert r.cls == DL_MANUAL and r.sources == [INTERNAL] and r.why == ["F-009"], cid
        assert cid in r.checks and cid in r.fired and "NO" not in r.cls.split()
    # başka AS'in HW bulgusu bu AS'i etkilemez
    assert _one(_an(_as(), st, [_f("HW_RELEASED", "AS09", "F-010")])).cls == DL_NO
    # HW ile ilgisiz check NO'yu bozmaz
    assert _one(_an(_as(), st, [_f("BLK_CUSTOM", "AS01", "F-011")])).cls == DL_NO


# ---------------- sentetik müşteri (mock_customer) ----------------

@pytest.fixture(scope="module")
def mock_runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("dl_mock")
    out = {}
    for s in mc.SCENARIOS:
        if s.name.split("_")[0] not in ("M01", "M05", "M08", "M16"):
            continue
        bk, gt = mc.build(root / s.name, s)
        out[s.name.split("_")[0]] = (analyze(bk), gt)
    return out


def test_mock_rows_complete_sourced_and_no_stop(mock_runs):
    for an, _gt in mock_runs.values():
        rows = download_impact(an)
        assert rows
        for r in rows:
            assert r.cls != DL_STOP                                     # STOP: kaynaklı kural yok, hiçbir kural atamaz
            assert r.checks and r.sources                               # her satır dayanak check_id + kaynak taşır
            assert r.cls in roadmap.DOWNLOAD_CLASSES
        text = " ".join(" ".join(x) for x in download_impact_rows(an, rows))
        assert "AS STOP" not in text and "KANIT" not in text and "ÇIKARIM" not in text and "güven" not in text.lower()


def test_mock_classes_follow_inputs(mock_runs):
    an, _ = mock_runs["M01"]                    # AS01 410-5H H V8.2, AS02 414-5H, AS03 410-5H tek CPU, AS04 S7-300 (APL yok)
    cls = {r.as_label: r.cls for r in download_impact(an)}
    assert cls["AS01"] == DL_TCIR and cls["AS02"] == DL_COMPLETE and cls["AS03"] == DL_MANUAL
    assert cls["AS04"] == DL_MANUAL          # APL yok ama HW_RELEASED AS04'ü (CPU 315-2 PN/DP) anıyor: 'NO' verilmez (PK-6)
    an, _ = mock_runs["M05"]                    # AS01: SFC + F-System + 410-5H, AS02: Logic Matrix
    cls = {r.as_label: r.cls for r in download_impact(an)}
    assert cls["AS01"] == DL_MANUAL and cls["AS02"] == DL_TCIR
    an, _ = mock_runs["M08"]                    # AS02: HW okunamadı
    assert {r.as_label: r.cls for r in download_impact(an)}["AS02"] == DL_MANUAL


def test_roadmap_step_in_phase5(mock_runs):
    an, _ = mock_runs["M01"]
    p5 = next(p for p in build_roadmap(an) if p.id == "P5")
    step = next(s for s in p5.steps if s.title == "Download etkisi (AS bazında)")
    assert "TCiR: AS01" in step.detail and "COMPLETE: AS02, AS05" in step.detail and "MANUAL: AS03" in step.detail
    assert step.scope == ["AS01", "AS02", "AS03", "AS04", "AS05"] and step.sources
    assert not any(w in step.detail for w in ("KANIT", "ÇIKARIM", "AS STOP"))


def test_report_excel_have_download_table(mock_runs):
    an, _ = mock_runs["M01"]
    md = render_markdown(an)
    assert "Download etkisi (AS bazında)" in md and "| AS01 | CPU 410-5H V8.2 · H | TCiR |" in md
    assert "Hazırlık boyutları" in md
    names = build_workbook(an).names
    assert names[:len(SHEETS)] == SHEETS and "Download_Etkisi" in names
    sheet = next(s for s in build_workbook(an).sheets if s["name"] == "Download_Etkisi")
    assert [str(c.v if hasattr(c, "v") else c) for c in sheet["rows"][0]] == DOWNLOAD_COLUMNS and len(sheet["rows"]) == 6


def test_word_report_unchanged_structure(mock_runs):
    """Word (müşteri raporu, full=False): ek tablo / boyut satırı yok; Tablo numaralandırması bozulmaz."""
    an, _ = mock_runs["M01"]
    md = render_markdown(an, build_document(an, full=False))
    assert "Download etkisi" not in md and "Hazırlık boyutları" not in md
    assert re.findall(r"Tablo (\d+):", md) == [str(i) for i in range(1, len(re.findall(r"Tablo (\d+):", md)) + 1)]


# ---------------- 6 boyutlu hüküm ----------------

def test_dimension_mapping():
    assert dimension_of("HW_RELEASED") == "hardware" and dimension_of("LIB_SFC") == "project" and dimension_of("BLK_CUSTOM") == "project"
    assert dimension_of("OS_OPC") == "os" and dimension_of("CAS_PH") == "os" and dimension_of("OS_PO_INCREASE") == "license"
    assert dimension_of("LICENSES") == "license" and dimension_of("LIC_PDM_TAGS") == "license" and dimension_of("AS_MIN_PO_MEMORY") == "license"


def _dim_an(findings, not_checked=()):
    st = _station("AS01")
    return N(findings=list(findings), not_checked=list(not_checked), stations=[st], hw_tree=[], os_projects=[N()], wincc={},
             block_folders=[_as()], installed_software=None, required_setups=[], discovery=N(block_folders=[]))


def _dims(an):
    return {lab: (st, note) for lab, st, note in readiness_dimensions(an)}


def test_dimensions_states(monkeypatch):
    from pcs7_analyzer import report
    monkeypatch.setattr(report, "no_as_data", lambda an: False)
    labels = [lab for _, lab in DIMENSIONS]
    d = _dims(_dim_an([]))
    assert list(d) == labels and len(d) == 10
    assert d["Proje (library / block)"][0] == DIM_READY and d["Hardware"][0] == DIM_READY
    assert d["Software"][0] == DIM_NO_DATA and d["Saha"][0] == DIM_NO_DATA
    d = _dims(_dim_an([_f("LIB_SFC", "AS01", "F-001", Severity.MEDIUM), _f("HW_RELEASED", "", "F-002", Severity.HIGH)]))
    assert d["Proje (library / block)"][0] == DIM_ENG and d["Hardware"][0] == DIM_HW
    d = _dims(_dim_an([_f("HW_BOX_RTX", "", "F-003", Severity.HIGH, blocking=True)]))
    assert d["Hardware"][0] == DIM_NOT_READY
    d = _dims(_dim_an([_f("LIB_F_SYSTEM", "AS01", "F-004", Severity.HIGH)], [("LIB_INTERFACE", "data/block_changes yok")]))
    assert d["Proje (library / block)"][0] == DIM_COND
    d = _dims(_dim_an([], [("HW_RELEASED", "HW Config yok")]))
    assert d["Hardware"][0] == DIM_NO_DATA
    d = _dims(_dim_an([_f("LIB_F_SYSTEM", "AS01", "F-005", Severity.HIGH, conf=Confidence.LOW)]))      # teyit bekleyen: kesin sayılmaz
    assert d["Proje (library / block)"][0] == DIM_NO_DATA


def test_dimensions_in_demo_report_without_uncertainty_labels(tmp_path):
    bk = build_demo_project(tmp_path)
    an = analyze(bk, released_csv=tmp_path / "released_demo.csv")
    rows = readiness_dimensions(an)
    assert len(rows) == 10
    md = render_markdown(an)
    block = md.split("## Hazırlık boyutları", 1)[1].split("\n\n", 2)[1]
    assert block.count("\n") == 9 and not re.search(r"KANIT|ÇIKARIM|heuristic|belirsiz", block, re.I)
    assert any(st == DIM_NO_DATA for _, st, _ in rows)            # Saha her zaman
