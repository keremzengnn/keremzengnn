"""Yeni QA kontrolleri (yinelenen AS, yalnız-OS güvence, çıplak MLFB, Word hücre kesmesi, durum etiketi): bozuk + temiz fixture."""
from test_qa import _ir, _p, _tbl, checks, write_docx, write_json, write_xlsx

from pcs7_analyzer.qa import HATA


def test_duplicate_as_word(tmp_path):
    write_docx(tmp_path / "rapor.docx", _tbl([["AS", "MP"], ["AS01", "X"], ["as01", "X"], ["AS02", "X"]]))
    c = checks(tmp_path)
    assert c["DUPLICATE_AS"][0].level == HATA and "as01" in c["DUPLICATE_AS"][0].message


def test_duplicate_as_clean(tmp_path):
    write_docx(tmp_path / "rapor.docx", _tbl([["AS", "MP"], ["AS01", "X"], ["AS02", "X"]]))
    assert "DUPLICATE_AS" not in checks(tmp_path)


def test_os_only_assurance_fires(tmp_path):
    write_json(tmp_path / "report_ir.json", _ir(stats={"by_status": {}, "not_checked": 0, "stations": 0, "block_folders": 0}))
    (tmp_path / "rapor.md").write_text("Upgrade'i engelleyen bir blok, library veya hardware bulunmadı.\n", encoding="utf-8")
    msgs = [i.message for i in checks(tmp_path)["OS_ONLY_ASSURANCE"]]
    assert any("güvence" in m for m in msgs) and any("AS verisi yok" in m for m in msgs)


def test_os_only_assurance_clean_and_not_applicable(tmp_path):
    write_json(tmp_path / "report_ir.json", _ir(stats={"by_status": {}, "not_checked": 0, "stations": 0, "block_folders": 0}))
    (tmp_path / "rapor.md").write_text("AS verisi yok, AS kontrolleri yapılmadı.\n", encoding="utf-8")
    assert "OS_ONLY_ASSURANCE" not in checks(tmp_path)
    write_json(tmp_path / "report_ir.json", _ir(stats={"by_status": {}, "not_checked": 0, "stations": 2, "block_folders": 3}))
    (tmp_path / "rapor.md").write_text("Upgrade'i engelleyen bir blok, library veya hardware bulunmadı.\n", encoding="utf-8")
    assert "OS_ONLY_ASSURANCE" not in checks(tmp_path)


def test_bare_mlfb_word_and_excel(tmp_path):
    write_docx(tmp_path / "rapor.docx", _tbl([["AS", "CPU"], ["AS01", "6ES7 414-5HM06-0AB0"]]))
    write_xlsx(tmp_path / "rapor.xlsx", {"HW": [["Station", "Tür", "MLFB", "Model"], ["AS01", "", "6ES7 414-5HM06-0AB0", ""],
                                                 ["AS01", "CPU", "6ES7 414-5HM06-0AB0", ""]]})
    msgs = [i.where for i in checks(tmp_path)["BARE_MLFB"]]
    assert "rapor.docx" in msgs and "rapor.xlsx/HW" in msgs
    assert len(msgs) == 2          # Tür dolu satır etiketli sayılır


def test_bare_mlfb_allowed_in_mlfb_column(tmp_path):
    write_docx(tmp_path / "rapor.docx", _tbl([["MLFB", "Model"], ["6ES7 414-5HM06-0AB0", "CPU 414-5H"]]))
    assert "BARE_MLFB" not in checks(tmp_path)


def test_word_cell_cut(tmp_path):
    head = ["Konu", "Etki", "Açıklama", "Aksiyon (sorumlu)"]
    write_docx(tmp_path / "rapor.docx", _tbl([head, ["A", "Yüksek", "x", "Listede olmayan MLFB için (Siemens"],
                                              ["B", "Orta", "y", "Kontrol et. (Müşteri) [F-002]"]]))
    msgs = [i.message for i in checks(tmp_path)["WORD_CELL_CUT"]]
    assert any("Finding ID yok" in m for m in msgs) and any("cümle ortasında" in m for m in msgs)
    assert not any("'B'" in m for m in msgs)


def test_status_label_unknown_and_mismatch(tmp_path):
    write_json(tmp_path / "findings.json", [{"fid": "F-001", "status": "RİSK", "action": "a"},
                                            {"fid": "F-002", "status": "KRİTİK", "action": "a"}])
    write_xlsx(tmp_path / "rapor.xlsx", {"Bulgular": [["ID", "Durum"], ["F-001", "BİLGİ"]]})
    msgs = [i.message for i in checks(tmp_path)["STATUS_LABEL"]]
    assert any("KRİTİK" in m for m in msgs) and any("≠ Excel" in m for m in msgs)


def test_status_label_clean(tmp_path):
    write_json(tmp_path / "findings.json", [{"fid": "F-001", "status": "RİSK", "action": "a"}])
    write_xlsx(tmp_path / "rapor.xlsx", {"Bulgular": [["ID", "Durum"], ["F-001", "RİSK"]]})
    assert "STATUS_LABEL" not in checks(tmp_path)
