"""Kompakt envanter: boş sayfa yok, tek Hardware tablosu, symbol table ayrı dosyada, Mevcut durum kısa."""
import shutil
import zipfile

import pytest

from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import Inventory, Sheet, build_inventory, render_html, write_outputs


@pytest.fixture(scope="module")
def inv_out(tmp_path_factory):
    root = tmp_path_factory.mktemp("invc")
    inv = build_inventory(build_demo_project(root))
    write_outputs(inv, root / "out")
    return inv, root / "out"


def test_no_empty_sheets(inv_out):
    inv, out = inv_out
    assert all(s.rows for s in inv.sheets)
    html = (out / "envanter.html").read_text(encoding="utf-8")
    assert "Kayıt yok" not in html


def test_removed_sheets(inv_out):
    inv, _ = inv_out
    names = {s.name for s in inv.sheets}
    for gone in ("Özet", "HW station (export)", "HW modüller (export)", "HW (backup içi)", "Semboller",
                 "Sembol kontrolleri", "OS dosyaları", "Dosya türleri"):
        assert gone not in names


def test_hardware_single_table(inv_out):
    inv, _ = inv_out
    hw = inv.sheet("Hardware")
    assert hw.headers == ["Station", "Tür", "MLFB", "Model", "FW", "Adet", "V10.0 SP2"]
    assert hw.note == ""                                           # Hardware: sheet notu yok
    as01 = [r for r in hw.rows if r[0] == "AS01"]
    kinds = [r[1] for r in as01]
    assert kinds == sorted(kinds, key=lambda k: ("Rack", "PS", "CPU", "CP", "IM", "modül", "GSD", "Aksesuar", "diğer").index(k))
    assert any(r[1] == "CPU" for r in as01)
    assert any(r[1] == "GSD" and r[5] == 2 for r in as01)       # aynı GSD cihaz -> Adet
    assert all(r[6] for r in hw.rows)                           # V10.0 SP2 sütunu dolu
    h_sync = [r for r in hw.rows if r[1] == "Aksesuar"]
    assert all(r[6] == "Aksesuar, uyumluluk sorunu değildir" for r in h_sync)
    assert not any(r[6] == "Released listesinde" and r[2].startswith("6ES7 960-1AA") for r in hw.rows)
    assert not any("çıkarım" in str(r[3]) for r in hw.rows)     # MLFB ailesinden türetilen açıklama yok


def test_symbols_separate_file(inv_out):
    inv, out = inv_out
    with zipfile.ZipFile(out / "semboller.xlsx") as z:
        wb = z.read("xl/workbook.xml").decode("utf-8")
    assert 'name="Semboller"' in wb and 'name="Sembol kontrolleri"' in wb
    rows = [r for r in inv.sheet("Mevcut durum").rows if r[0] == "Symbol table"]
    assert len(rows) == 1 and "semboller.xlsx" in rows[0][2]


def test_current_state_compact(inv_out):
    inv, _ = inv_out
    rows = inv.sheet("Mevcut durum").rows
    assert len(rows) <= 40
    assert sum(1 for r in rows if r[0] == "Yazılım") == 2
    assert [r[1] for r in rows if r[0] == "Hardware"] == ["AS01", "AS02"]      # station başına tek satır
    assert all(r[0] != "OS" or r[1] for r in rows)
    st = [r[2] for r in rows if r[1] == "İstasyon sayıları"]                   # rapor 'Mevcut mimari' ile aynı biçim
    assert len(st) == 1 and st[0].startswith("ES 1 · ") and " 0" not in st[0]
    opt = [r[2] for r in rows if r[1] == "Kullanılan opsiyon / add-on"]
    assert len(opt) == 1 and "Advanced Process Library (APL)" in opt[0] and "analiz raporu" in opt[0]


def test_hardware_without_export_comes_from_s7h_scan_same_as_analysis(tmp_path):
    bk = build_demo_project(tmp_path)
    shutil.rmtree(bk / "exports")
    inv = build_inventory(bk)
    assert inv.hw_scan
    assert inv.has("Hardware")                                  # .s7h station'ı analizdeki gibi Hardware'de (CPU satırı)
    assert any(r[0] == "AS01" and r[1] == "CPU" for r in inv.sheet("Hardware").rows)
    cur = {(r[0], r[1]): r[2] for r in inv.sheet("Mevcut durum").rows}
    assert "CPU 414-5H" in cur[("Hardware", "AS01")]
    assert ("Yazılım", "STEP 7") not in cur


def test_render_html_skips_empty():
    inv = Inventory(source="x", created="t", discovery=None,
                    sheets=[Sheet("Dolu", ["A"], [[1]]), Sheet("Boş", ["A"], [])])
    html = render_html(inv)
    assert "Dolu" in html and "Boş" not in html and "Kayıt yok" not in html
