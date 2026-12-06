"""NetPro entegrasyonu: analyze stage -> rapor (HTML/MD/Excel; Word yok), envanter 'Bağlantılar' sayfası, teyit maddeleri."""
from pathlib import Path

from test_netpro import STATIONS

from pcs7_analyzer import netpro_view
from pcs7_analyzer._dbfwriter import write_netpro_project
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.confirm import FORBIDDEN
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import SHEETS, build_workbook
from pcs7_analyzer.inventory import SHEET_ORDER, build_inventory
from pcs7_analyzer.report import build_document, generic_open_items, render_json, render_markdown


def _fixture(tmp_path: Path, **kw) -> Path:
    root = tmp_path / "mp"
    write_netpro_project(root / "ProjDir", STATIONS, project_name="PROJ_A", **kw)
    return root


def test_analysis_reads_netpro(tmp_path):
    an = analyze(_fixture(tmp_path))
    assert an.netpro is not None and len(an.netpro.connections) == 6
    rows = netpro_view.rows(an.netpro)
    assert len(rows) == 4                                         # H station'ın iki özdeş tablosu tek satır
    assert ["AS_TWO", "Conn_C", "AS_ONE / PROJ_A", "Evet"] in rows
    assert ["AS_ONE", "Conn_A", "AS_FAR / OTHER_PRJ", "Hayır"] in rows
    assert not any("7" == c for r in rows for c in r)             # ART kodu sütunu yok
    assert netpro_view.HEADERS == ["Station", "Bağlantı adı", "Partner (station / proje)", "Aynı proje"]


def test_open_item_only_when_not_read(tmp_path):
    an = analyze(_fixture(tmp_path))
    assert not any("NetPro" in x for x in generic_open_items(an))
    (tmp_path / "e").mkdir()
    (tmp_path / "e" / "a.txt").write_text("x")
    empty = analyze(tmp_path / "e")
    assert empty.netpro is None and any("NetPro" in x for x in generic_open_items(empty))


def test_report_tables_html_md_not_word(tmp_path):
    an = analyze(_fixture(tmp_path))
    full = render_markdown(an, build_document(an, full=True))
    assert "Bağlantılar" in full and "Conn_C" in full
    word = " ".join(str(getattr(b, "rows", "")) for b in build_document(an, full=False))
    assert "Conn_C" not in word
    caps = [b.caption for b in build_document(an, full=True) if getattr(b, "caption", "").startswith("Tablo ")]
    assert [c.split(":")[0] for c in caps] == [f"Tablo {i}" for i in range(1, len(caps) + 1)]   # numaralandırma bozulmaz
    js = render_json(an)
    assert "art_dist" not in js and "art_code" not in js


def test_excel_sheet_and_confirm(tmp_path):
    an = analyze(_fixture(tmp_path))
    wb = build_workbook(an)
    names = [s["name"] for s in wb.sheets]
    assert "Baglantilar" in names and names[:len(SHEETS)] == SHEETS
    sh = next(s for s in wb.sheets if s["name"] == "Baglantilar")
    text = " ".join(str(getattr(c, "value", c)) for r in sh["rows"] for c in r)
    assert "Conn_A" in text and "Aynı proje" in text
    items = netpro_view.confirm_items(an.netpro)
    assert [i for i in items if i[0] == "PC station" and "PC_ONE" in i[1]]          # PC station listesi yalnız teyit maddesinde
    assert not [r for r in netpro_view.rows(an.netpro) if r[0] == "PC_EMPTY"]       # bağlantısız PC station tabloda yok


def test_counter_mismatch_is_plain_confirm_item(tmp_path):
    an = analyze(_fixture(tmp_path, anz_override={3: 0}))
    items = netpro_view.confirm_items(an.netpro)
    msg = [i for i in items if i[0] == "NetPro bağlantı sayacı"]
    assert msg and "sayaç 0 görünüyor, kayıtlar listelendi" in msg[0][1]
    assert not FORBIDDEN.search(msg[0][1])


def test_inventory_sheet(tmp_path):
    inv = build_inventory(_fixture(tmp_path))
    assert inv.has("Bağlantılar") and "Bağlantılar" in SHEET_ORDER
    sh = inv.sheet("Bağlantılar")
    assert sh.headers == netpro_view.HEADERS[:3] and len(sh.rows) == 4 and not sh.note     # 'Aynı proje' sütunu yok
    assert any(r[2].endswith(" (başka proje)") for r in sh.rows)
    assert [c for c in inv.confirm if c.topic == "PC station"]


def test_demo_has_connections(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    rows = netpro_view.rows(an.netpro)
    assert ["AS02", "AS02_PARTNER", "AS_FAR / PARTNER_PRJ", "Hayır"] in rows
