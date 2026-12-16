"""PROMPT_V2 P2-4 / P2-8: 10 boyutlu hazırlık (Library / Network / Third-party / Backup confidence kesit boyutları, hükmü etkilemez),
müşteri girdi matrisi 6 sütun (rapor + Excel 'Istenecek_Veri'), saha planı kompakt, PDM negatif ifadesi, Source / CMT satırları.
Sentetik veri; müşteri verisi yok."""
import copy
import re
import zipfile
from types import SimpleNamespace as NS

import pytest

from pcs7_analyzer import confirm
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import SHEETS, write_excel
from pcs7_analyzer.model import Finding, Severity
from pcs7_analyzer.report import (_VERDICT_DIMS, CONF_FULL, CONF_LOW, CONF_MOST, CONF_PARTIAL, DIMENSIONS, EXTRA_DIMENSIONS,
                                  SITE_COMPACT_MAX, backup_confidence, conf_label, decision, readiness_dimensions,
                                  render_markdown, source_cmt_lines, verdict_state)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    root = tmp_path_factory.mktemp("dims_demo")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def _bare(demo, findings, not_checked=()):
    a = copy.deepcopy(demo)
    a.findings = list(findings)
    a.all_findings = list(findings)
    a.not_checked = list(not_checked)
    return a


def test_ten_dimensions_first_six_unchanged(demo):
    labels = [lab for _k, lab in DIMENSIONS]
    assert len(labels) == 10
    assert labels[:6] == ["Proje (library / block)", "Hardware", "Software", "OS / WinCC", "Lisans", "Saha"]
    assert labels[6:] == ["Library", "Network", "Third-party", "Backup confidence"]
    assert [lab for lab, _s, _n in readiness_dimensions(demo)] == labels
    assert set(EXTRA_DIMENSIONS) == {"library", "network", "third_party", "backup_conf"}


def test_extra_dimensions_never_enter_verdict(demo):
    assert not set(_VERDICT_DIMS) & {lab for k, lab in DIMENSIONS if k in EXTRA_DIMENSIONS}
    a = _bare(demo, [Finding("COMM_ID_CONFLICT", "t", Severity.HIGH, "d"), Finding("OPC_3RD_PARTY", "t", Severity.HIGH, "d")],
              [("COMM_PEER_UNREAD", "x"), ("WINCC_SCRIPT_RISK", "x")])
    state, dims = verdict_state(a)
    rated = [st for lab, st, _n in dims if lab in _VERDICT_DIMS and st != "Veri yetersiz"]
    ranks = {"Hazır": 0, "Mühendislik aksiyonuyla hazır": 1, "Donanım değişimiyle hazır": 2, "Koşullu": 3, "Hazır değil": 4}
    assert state == max(rated, key=lambda s: ranks[s])
    # kesit boyutu 'Koşullu' olsa da hüküm cümlesi yalnız hüküm boyutlarını sayar
    cond_extra = [lab for lab, st, _n in dims if st == "Koşullu" and lab not in _VERDICT_DIMS]
    last = decision(a, dims_note=True)[1]
    assert all(lab not in last for lab in cond_extra)


def test_network_dimension_reads_netpro(demo):
    a = _bare(demo, [Finding("COMM_ID_CONFLICT", "t", Severity.HIGH, "d")])
    d = {lab: (st, n) for lab, st, n in readiness_dimensions(a)}
    assert d["Network"][0] != "Veri yetersiz" or not getattr(a, "netpro", None)
    b = copy.deepcopy(a)
    b.netpro = None
    st, note = {lab: (s, n) for lab, s, n in readiness_dimensions(b)}["Network"]
    assert st == "Veri yetersiz" and "NetPro" in note and "okunamadı" in note


def test_third_party_dimension_counts_findings(demo):
    a = _bare(demo, [Finding("OPC_3RD_PARTY", "t", Severity.MEDIUM, "d")])
    st, note = {lab: (s, n) for lab, s, n in readiness_dimensions(a)}["Third-party"]
    assert st == "Mühendislik aksiyonuyla hazır" and "1 bulgu" in note
    b = _bare(demo, [])
    b.required_setups, b.os_projects, b.stations = [], [], []
    st, note = {lab: (s, n) for lab, s, n in readiness_dimensions(b)}["Third-party"]
    assert st == "Veri yetersiz" and "tespit edilmedi" in note and "Compatibility Tool" in note


def test_library_dimension_from_lib_checks(demo):
    a = _bare(demo, [Finding("LIB_SFC", "t", Severity.MEDIUM, "d")])
    st, note = {lab: (s, n) for lab, s, n in readiness_dimensions(a)}["Library"]
    assert st == "Mühendislik aksiyonuyla hazır" and "1 bulgu" in note


def test_backup_confidence_plain_label_no_percent(demo):
    assert conf_label(100) == CONF_FULL and conf_label(80) == CONF_MOST
    assert conf_label(50) == CONF_PARTIAL and conf_label(10) == CONF_LOW
    label, pct, unread = backup_confidence(demo)
    assert label in (CONF_FULL, CONF_MOST, CONF_PARTIAL, CONF_LOW) and 0 <= pct <= 100 and isinstance(unread, list)
    st, note = {lab: (s, n) for lab, s, n in readiness_dimensions(demo)}["Backup confidence"]
    assert st == label and "%" not in note and not re.search(r"\d+\s*/\s*\d+", note)
    assert "etkilemez" in note


def test_backup_confidence_does_not_change_verdict(demo, monkeypatch):
    from pcs7_analyzer import report
    before = (verdict_state(demo)[0], decision(demo))
    monkeypatch.setattr(report, "backup_confidence", lambda an: (CONF_LOW, 0.0, ["x"]))
    assert (verdict_state(demo)[0], decision(demo)) == before


def test_word_has_no_new_dimension_names(demo):
    from pcs7_analyzer.report import build_document
    from pcs7_analyzer.report import Bullets, Heading, Para, Table
    txt = []
    for b in build_document(demo, full=False):
        txt.append(str(getattr(b, "text", "")) + " " + " ".join(getattr(b, "items", []) or [])
                   + " " + " ".join(" ".join(map(str, r)) for r in getattr(b, "rows", []) or []))
    joined = "\n".join(txt)
    assert "Hazırlık boyutları" not in joined and "Backup confidence" not in joined and "Third-party" not in joined


def test_full_report_has_matrix_and_compact_site(demo):
    md = render_markdown(demo)
    assert "Hazırlık boyutları" in md and "**Backup confidence:**" in md and "**Third-party:**" in md
    head = " | ".join(confirm.DATA_COLUMNS_FULL)
    assert head in md
    site = confirm.site_checks(demo)
    if len(site) > SITE_COMPACT_MAX:
        assert f"… +{len(site) - SITE_COMPACT_MAX} madde daha: Excel '{confirm.SHEET_SITE}' sayfası" in md
    assert "**Source-code availability:**" in md and "**CMT / Control Modules:**" in md


def test_excel_istenecek_veri_has_six_columns(tmp_path, demo):
    p = write_excel(demo, tmp_path / "r.xlsx")
    with zipfile.ZipFile(p) as z:
        sheet = z.read(f"xl/worksheets/sheet{SHEETS.index(confirm.SHEET_DATA) + 1}.xml").decode("utf-8")
        shared = z.read("xl/sharedStrings.xml").decode("utf-8") if "xl/sharedStrings.xml" in z.namelist() else ""
    text = sheet + shared
    for c in confirm.DATA_COLUMNS_FULL:
        assert c in text, c


def test_source_cmt_lines_states():
    none = source_cmt_lines(NS())
    assert "incelenmedi (okuyucu yok)" in none[0] and "tespit edilmedi (okuyucu yok)" in none[1]
    files = [NS(kind="STL"), NS(kind="STL"), NS(kind="SCL"), NS(kind="SCL compile control")]
    inv = NS(containers=[NS(sources=files)])
    store = NS(records=[NS(kind="CFC"), NS(kind="SFC"), NS(kind="CFC")])
    lines = source_cmt_lines(NS(sources=inv, chart_store=store))
    assert "Source dosyası: 3 (STL 2, SCL 1); block ↔ source eşlemesi okunamadı" in lines[0]
    assert "chart kaydı: 3 (CFC 2, SFC 1)" in lines[1] and "eşlemesi okunamadı" in lines[1]
    empty = source_cmt_lines(NS(sources=NS(containers=[NS(sources=[])]), chart_store=NS(records=[])))
    assert "tespit edilmedi (1 container okundu)" in empty[0] and "tespit edilmedi" in empty[1]
    assert "source container bulunamadı" in source_cmt_lines(NS(sources=[], chart_store=None))[0]


def test_pdm_line_uses_negative_evidence(demo):
    from pcs7_analyzer.report import _version_bullets
    a = copy.deepcopy(demo)
    for s in a.stations:
        s.pdm_used = False
    line = next(x for x in _version_bullets(a) if x.startswith("**PDM:**"))
    assert "tespit edilmedi (1/3 kaynak okundu" in line and "kullanılmadığı anlamına gelmez" in line
    assert "kullanılmıyor" not in line
