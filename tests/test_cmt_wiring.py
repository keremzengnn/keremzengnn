"""CFC export verisinin rapora (CMT satırı), kapsam tablosuna, teyit listesine ve QA'ya bağlanması. Tamamen UYDURMA sentetik veri."""
from types import SimpleNamespace as NS

from test_cfc_export import _tree
from test_qa import checks, write_xlsx

from pcs7_analyzer import cli, confirm, report
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.parsers.cfc_charts import ChartRecord, ChartStore
from pcs7_analyzer.qa import HATA


def _exp(charts=2, blocks=3, types=None):
    return {"project_dir": "Prj", "charts": charts, "blocks": blocks,
            "block_types": types if types is not None else {"TypeX": 2, "TypeY": 1}}


def _cmt(an):
    return [x for x in report.source_cmt_lines(an) if "CMT / Control Modules" in x][0]


def _store():
    return ChartStore(records=[ChartRecord(f"CH{i}", i + 2) for i in range(4)] + [ChartRecord("@S0", 9)])


# ---------------- CMT satırı ----------------
def test_cmt_line_without_export_unchanged():
    assert _cmt(NS(sources=None, chart_store=[_store()])) == (
        "**CMT / Control Modules:** chart kaydı: 4 CFC + 1 sistem chart, SFC 0; "
        "control module tipi (CMT) ↔ block eşlemesi okunamadı.")
    # boş export listesi = export yok: aynı metin
    assert _cmt(NS(sources=None, chart_store=[_store()], cfc_exports=[])) == _cmt(NS(sources=None, chart_store=[_store()]))


def test_cmt_line_with_export():
    line = _cmt(NS(sources=None, chart_store=[_store()], cfc_exports=[_exp()]))
    assert "chart kaydı: 4 CFC + 1 sistem chart, SFC 0" in line
    assert "CFC export: 2 chart, 3 block (block type: TypeX×2, TypeY×1)." in line
    assert "CMT) ↔ block" not in line                          # CMT eşlemesi iddiası kurulmaz (Siemens kaynağı yok)


def test_cmt_line_export_top5_and_two_projects():
    types = {f"T{i}": 10 - i for i in range(7)}
    line = _cmt(NS(sources=None, chart_store=[_store()], cfc_exports=[_exp(5, 20, types), _exp(1, 2, {"T0": 1, "T9": 1})]))
    assert "CFC export: 6 chart, 22 block" in line
    assert "T0×11, T1×9, T2×8, T3×7, T4×6 +3 tip)" in line


def test_cmt_line_export_without_store():
    line = _cmt(NS(sources=None, chart_store=None, cfc_exports=[_exp()]))
    assert "CFC export: 2 chart, 3 block" in line and "okuyucu yok" not in line


# ---------------- gerçek analiz: kapsam tablosu, teyit ----------------
def test_coverage_row_and_confirm_on_real_analysis(tmp_path):
    from pcs7_analyzer.readiness import coverage_table
    an = analyze(_tree(tmp_path / "bk"))
    row = next(r for r in coverage_table(an) if r.key == "chart")
    assert "Kısmen · CFC export" in row.read and row.status == "Kısmen"
    assert not [i for i in report.confirm_items(an) if i.topic == "Chart sayısı"]          # fark yok / PH yok: teyit yok
    an.cfc_chart_cross = [{"project_dir": "Prj", "export_charts": 2, "ph_charts": 5, "match": False}]
    items = [i for i in report.confirm_items(an) if i.topic == "Chart sayısı"]
    assert len(items) == 1 and items[0].owner == "Ekip"
    assert "export 2, proje 5" in items[0].action and "export tarihi güncel mi?" in items[0].action
    an.cfc_chart_cross = [{"project_dir": "Prj", "export_charts": 2, "ph_charts": 2, "match": True}]
    assert not [i for i in report.confirm_items(an) if i.topic == "Chart sayısı"]


def test_coverage_row_without_export_is_old(tmp_path):
    from pcs7_analyzer.readiness import coverage_table
    an = analyze(_tree(tmp_path / "bk"))
    an.cfc_exports = []
    an.discovery.cfc_ps_files, an.discovery.cfc_b_files = [], []
    row = next(r for r in coverage_table(an) if r.key == "chart")
    assert "CFC export" not in row.read and "CFC export" not in row.found


def test_confirm_two_projects_merge_to_one_item():
    a = confirm.ConfirmItem("Chart sayısı", "P1: Chart sayısı: export 1, proje 2; export tarihi güncel mi?")
    b = confirm.ConfirmItem("Chart sayısı", "P2: Chart sayısı: export 3, proje 4; export tarihi güncel mi?")
    out = [i for i in confirm.consolidate([a, b]) if i.topic == "Chart sayısı"]
    assert len(out) == 1 and "export 1, proje 2" in out[0].action and "export 3, proje 4" in out[0].action and out[0].owner == "Ekip"


# ---------------- QA ----------------
_SHEET = [["Proje", "Hiyerarşi", "Chart", "Block sayısı", "Block type dağılımı", "I/O", "Interconnection"],
          ["P", "H", "C1", "2", "TypeX×2", "3", "1"], ["P", "H", "C2", "1", "TypeY×1", "2", "1"]]
_CMT_MD = "- **CMT / Control Modules:** chart kaydı: 4 CFC; CFC export: {n} chart, {b} block (block type: TypeX×2).\n"


def test_qa_cmt_vs_inventory_sheet(tmp_path):
    write_xlsx(tmp_path / "envanter.xlsx", {"CFC export": _SHEET})
    (tmp_path / "rapor.md").write_text(_CMT_MD.format(n=2, b=3), encoding="utf-8")
    assert "CONTRA_CHART_COUNTS" not in checks(tmp_path)
    (tmp_path / "rapor.md").write_text(_CMT_MD.format(n=3, b=3), encoding="utf-8")
    c = checks(tmp_path)
    assert c["CONTRA_CHART_COUNTS"][0].level == HATA and "3 chart" in c["CONTRA_CHART_COUNTS"][0].message
    (tmp_path / "rapor.md").write_text(_CMT_MD.format(n=2, b=9), encoding="utf-8")
    assert "CONTRA_CHART_COUNTS" in checks(tmp_path)


def test_qa_no_export_no_check(tmp_path):
    (tmp_path / "rapor.md").write_text("- **CMT / Control Modules:** chart kaydı: 4 CFC; control module tipi (CMT) ↔ block eşlemesi okunamadı.\n",
                                       encoding="utf-8")
    write_xlsx(tmp_path / "envanter.xlsx", {"Diğer": [["a"]]})
    assert "CONTRA_CHART_COUNTS" not in checks(tmp_path)


def test_end_to_end_with_and_without_export(tmp_path):
    out = tmp_path / "out"
    cli.run(_tree(tmp_path / "bk"), out, log=lambda m: None)
    md = (out / "rapor.md").read_text(encoding="utf-8")
    assert "CFC export: 2 chart, 3 block (block type: TypeX×2, TypeY×1)" in md
    qa = (out / "qa_report.md").read_text(encoding="utf-8")
    assert not [ln for ln in qa.splitlines() if ln.startswith("| HATA")], qa
    # IP / müşteri verisi: sentetik chart adı rapora girmez
    assert "CH_A" not in md and "BLK1" not in md
