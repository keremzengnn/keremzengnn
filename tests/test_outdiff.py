"""Çıktı karşılaştırması (`fark` alt komutu): iki çıktı klasörü / zip'i -> cikti_farki.md."""
import json
import zipfile

from pcs7_analyzer import cli
from pcs7_analyzer.outdiff import compare_outputs, render


def _out(d, stations=1, single=9, qty="9"):
    d.mkdir(parents=True)
    (d / "rapor.json").write_text(json.dumps({
        "pcs7_family": "V8.1", "target": "V10.0SP2",
        "stations": [{"name": f"AS0{i}", "project": "P", "cpus": [["6ES7 410-5HX08-0AB0", "V8.1", "CPU 410-5H"]], "cps": []}
                     for i in range(1, stations + 1)],
        "os_projects": [], "block_folders": [], "po": {"os_po": 100}}), encoding="utf-8")
    (d / "envanter_ozet.json").write_text(json.dumps({"current_state": [
        ["Genel", "Kaynak", f"{d.name}.zip — 10 dosya"], ["Genel", "İstasyon sayıları", f"ES 2 · Single {single}"]]}),
        encoding="utf-8")
    (d / "findings.json").write_text(json.dumps([{"check_id": "LIB_APL_V8", "scope": "", "status": "RİSK",
                                                  "severity": "Düşük", "detail": "APL V8.1"}]), encoding="utf-8")
    (d / "teklif_proje.csv").write_text(
        "DI CS Project Team;;\nPosition;Item Group Number 1;Product Description;MLFB;Qty;Unit\n"
        f"0010;Lisans upgrade;OS Single Station Upgrade;6ES7652-5AX78-0YK0;{qty};Piece(s)\n", encoding="utf-8")
    (d / "qa_report.md").write_text("Sonuç: **GEÇTİ** — 0 hata, 0 uyarı\n", encoding="utf-8")
    return d


def test_same_outputs_no_diff(tmp_path):
    rows, meta = compare_outputs(_out(tmp_path / "a"), _out(tmp_path / "b"))
    assert rows == []                                       # kaynak adı (Genel / Kaynak) karşılaştırılmaz
    assert "Fark yok" in render(rows, meta)


def test_diff_sections_and_zip_input(tmp_path):
    a = _out(tmp_path / "a", single=1, qty="1")
    b = _out(tmp_path / "b", stations=2)
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as zf:                     # kullanıcı çıktıyı zip olarak verir (iç klasörlü)
        for f in a.iterdir():
            zf.write(f, f"Soda_rapor/{f.name}")
    rows, _ = compare_outputs(z, b)
    got = {(r.section, r.key, r.kind) for r in rows}
    assert ("Mevcut durum", "Genel / İstasyon sayıları", "farklı") in got
    assert ("Station", "AS02 [P]", "sadece B") in got
    assert ("Teklif", "Lisans upgrade · 6ES7652-5AX78-0YK0", "farklı") in got


def test_cli_fark_writes_md(tmp_path, capsys):
    a, b = _out(tmp_path / "a", single=1), _out(tmp_path / "b")
    assert cli.main(["fark", str(a), str(b), "-o", str(tmp_path / "o")]) == 0
    md = (tmp_path / "o" / "cikti_farki.md").read_text(encoding="utf-8")
    assert "İstasyon sayıları" in md and (tmp_path / "o" / "cikti_farki.json").is_file()
