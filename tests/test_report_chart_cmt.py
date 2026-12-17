"""CMT / Control Modules satırı: '@' sistem chart'ları kullanıcı CFC'den ayrılır ve 'Chart' satırıyla aynı sayıyı verir."""
from types import SimpleNamespace as NS

from test_qa import checks

from pcs7_analyzer import report
from pcs7_analyzer.analyze import chart_store_text
from pcs7_analyzer.parsers.cfc_charts import ChartRecord, ChartStore
from pcs7_analyzer.qa import HATA


def _store(n_user=179, n_sys=10, n_sfc=0):
    recs = [ChartRecord(f"CH{i}", i + 2) for i in range(n_user)]
    recs += [ChartRecord(f"SF{i}", n_user + i + 2, kind="SFC") for i in range(n_sfc)]
    recs += [ChartRecord(f"@S{i}", n_user + n_sfc + i + 2) for i in range(n_sys)]
    return ChartStore(records=recs)


def _cmt_line(store):
    an = NS(sources=None, chart_store=[store])
    return [x for x in report.source_cmt_lines(an) if "CMT / Control Modules" in x][0]


def test_cmt_line_separates_system_charts():
    st = _store()
    line = _cmt_line(st)
    assert "chart kaydı: 179 CFC + 10 sistem chart, SFC 0" in line
    assert "189" not in line


def test_cmt_line_equals_chart_line():
    st = _store(n_user=7, n_sys=2, n_sfc=3)
    c = st.counts()
    chart = chart_store_text([{"cfc": c["cfc"], "sfc": c["sfc"], "system": c["system"], "ph_linked": 0, "ph_links": 0}])
    assert chart.startswith("7 chart CFC")
    assert "chart kaydı: 7 CFC + 2 sistem chart, SFC 3" in _cmt_line(st)


def test_cmt_line_no_system_part_when_zero():
    assert "chart kaydı: 4 (CFC 4, SFC 0)" in _cmt_line(_store(4, 0))


def test_qa_old_format_compared_too(tmp_path):
    (tmp_path / "rapor.md").write_text("Chart: 4 chart CFC · 0 SFC · 0 sistem\nchart kaydı: 5 (CFC 5, SFC 0)\n", encoding="utf-8")
    assert "CONTRA_CHART_COUNTS" in checks(tmp_path)


def test_qa_catches_contradicting_cfc_counts(tmp_path):
    (tmp_path / "rapor.md").write_text(
        "- **Chart:** 179 chart CFC · 0 SFC · 10 sistem\n"
        "- **CMT / Control Modules:** chart kaydı: 189 CFC, SFC 0\n", encoding="utf-8")
    c = checks(tmp_path)
    assert c["CONTRA_CHART_COUNTS"][0].level == HATA and "189" in c["CONTRA_CHART_COUNTS"][0].message
    (tmp_path / "rapor.md").write_text(
        "- **Chart:** 179 chart CFC · 0 SFC · 10 sistem\n"
        "- **CMT / Control Modules:** chart kaydı: 179 CFC + 10 sistem chart, SFC 0\n", encoding="utf-8")
    assert "CONTRA_CHART_COUNTS" not in checks(tmp_path)
