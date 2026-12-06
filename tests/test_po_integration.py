"""PO bağlama: backup'tan okunan OS PO / AS RT PO analiz -> licenses -> rapor / Excel. Değer kesin yazılmaz (kaynak + tarih),
veri yoksa 'veri yok, manuel giriş'. Sentetik fixture."""
import zipfile
from pathlib import Path

from test_po_count import _log, _project

from pcs7_analyzer import licenses
from pcs7_analyzer.analyze import ManualInputs, analyze
from pcs7_analyzer.confirm import FORBIDDEN
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import build_workbook
from pcs7_analyzer.readiness import quote_inputs


def test_analysis_carries_po_with_source_and_date(tmp_path):
    root = _project(tmp_path)
    an = analyze(tmp_path)
    assert an.po is not None and an.po.os_po == 12
    bk = licenses.po_from_backup(an)
    assert bk["os_po"]["qty"] == 12 and "backup'taki son OS compile'a göre 12" in bk["os_po"]["text"]
    assert "Info.LicCount" in bk["os_po"]["text"] and "tarih yok" not in bk["os_po"]["text"]
    assert bk["as_rt_po"]["qty"] == an.po.as_po_meldom != an.po.as_po_exact and bk["as_rt_po"]["exact"]   # birincil: MELDOM
    assert "MELDOM instance sayımı, driver hariç" in bk["as_rt_po"]["text"] and "fark" not in bk["as_rt_po"]["text"]
    assert root.exists()


def test_meldom_primary_over_transferlog(tmp_path):
    """MELDOM 371, TransferLog 370 -> AS RT PO 371; fark metni kullanıcıya yok."""
    _project(tmp_path)
    an = analyze(tmp_path)
    an.po.as_po_meldom, an.po.as_po_upper, an.po.as_po_exact = 371, 371, 370
    b = licenses.po_from_backup(an)["as_rt_po"]
    assert b["qty"] == 371 and b["exact"] and b["text"].startswith("371 (")
    assert "370" not in b["text"] and "fark" not in b["text"].lower() and "üst sınır" not in b["text"]


def test_upper_bound_only_is_marked(tmp_path):
    root = _project(tmp_path, with_logs=False)
    an = analyze(tmp_path)
    b = licenses.po_from_backup(an)["as_rt_po"]
    assert b["text"].startswith(f"{an.po.as_po_meldom} (kaynak: backup MELDOM instance sayımı, driver hariç)")
    assert "üst sınır" not in b["text"] and "en çok" not in b["text"] and b["per_project"]


def test_zero_exact_is_not_used(tmp_path):
    _project(tmp_path)
    an = analyze(tmp_path)
    an.po.as_po_exact = 0
    b = licenses.po_from_backup(an)["as_rt_po"]
    assert b["qty"] == an.po.as_po_meldom
    an.po.as_po_meldom = an.po.as_po_upper = None                      # MELDOM yok + TransferLog 0 -> değer yok
    assert "as_rt_po" not in licenses.po_from_backup(an)
    an.po.as_po_exact = 5                                              # MELDOM yok + TransferLog > 0 -> TransferLog
    assert licenses.po_from_backup(an)["as_rt_po"]["qty"] == 5


def test_no_po_data_means_manual(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    assert licenses.po_from_backup(an) == {}
    assert licenses.po_text(an, "os_po") == "veri yok, manuel giriş"
    row = next(r for r in quote_inputs(an) if r[0] == "AS RT PO / OS PO / archive tag")
    assert "veri yok, manuel giriş" in row[1]


def test_license_view_backup_column_and_difference(tmp_path):
    _project(tmp_path)
    an = analyze(tmp_path)
    v = licenses.build_view(an)
    assert licenses.EXISTING_COLUMNS[-1] == "Backup'tan"
    rows = {r[0]: r for r in v.existing_rows}
    assert "backup'taki son OS compile'a göre 12" in rows["OS PO"][4] and not v.existing_given   # girilmeyen: yalnız backup sütunu
    assert all(len(r) == len(licenses.EXISTING_COLUMNS) for r in v.existing_rows)
    # girilen değer backup'tan farklı -> teyit maddesi; aynıysa yok
    an.manual = ManualInputs(os_po="20")
    diff = [c for c in licenses.build_view(an).confirm if c[0] == "OS PO farkı"]
    assert len(diff) == 1 and "20" in diff[0][1] and "12" in diff[0][1]
    an.manual = ManualInputs(os_po="12")
    assert not [c for c in licenses.build_view(an).confirm if c[0] == "OS PO farkı"]


def test_upper_bound_no_difference_when_existing_not_below(tmp_path):
    _project(tmp_path, with_logs=False)
    an = analyze(tmp_path)
    an.manual = ManualInputs(as_rt_po=str(an.po.as_po_meldom))
    assert not [c for c in licenses.build_view(an).confirm if c[0] == "AS RT PO farkı"]
    an.manual = ManualInputs(as_rt_po="0")
    assert [c for c in licenses.build_view(an).confirm if c[0] == "AS RT PO farkı"]


def test_excel_lisans_sheet_and_texts_clean(tmp_path):
    _project(tmp_path)
    an = analyze(tmp_path)
    wb = build_workbook(an)
    sh = next(s for s in wb.sheets if s["name"] == "Lisans_Upgrade")
    text = " ".join(str(getattr(c, "value", c)) for r in sh["rows"] for c in r)
    assert "Backup'tan" in text and "backup'taki son OS compile'a göre 12" in text
    for v in licenses.po_from_backup(an).values():
        assert not FORBIDDEN.search(v["text"])
    for r in quote_inputs(an):
        assert not FORBIDDEN.search(" ".join(map(str, r)))


def test_zip_equals_folder(tmp_path):
    root = _project(tmp_path / "src")
    zp = tmp_path / "b.zip"
    with zipfile.ZipFile(zp, "w") as zf:
        for p in root.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(root.parent).as_posix())
    a, b = analyze(root.parent), analyze(zp)
    key = lambda an: (an.po.os_po, an.po.as_po_exact, an.po.as_po_upper)   # noqa: E731
    assert key(a) == key(b) and key(a)[0] == 12


def test_report_lines_never_say_exact(tmp_path):
    from pcs7_analyzer.report import _version_bullets, manual_items
    _project(tmp_path)
    an = analyze(tmp_path)
    lines = " ".join(_version_bullets(an)) + " " + " ".join(str(v) for _, v in manual_items(an))
    assert "backup'taki son OS compile'a göre 12" in lines and "kesin" not in lines.lower()
