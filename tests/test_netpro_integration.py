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
    assert ["AS_TWO", "Conn_C", "W#16#0001", "AS_ONE / PROJ_A", "Evet"] in rows
    assert ["AS_ONE", "Conn_A", "W#16#0001", "AS_FAR / OTHER_PRJ", "Hayır"] in rows
    assert not any("7" == c for r in rows for c in r)             # ART kodu sütunu yok
    assert netpro_view.HEADERS == ["Station", "Bağlantı adı", "ID", "Partner (station / proje)", "Partner backup'ta"]
    assert all(c.local_id is not None and c.partner_id is None for c in an.netpro.connections)   # partner ID alanı yok: üretilmez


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
    assert "Conn_A" in text and "Partner backup'ta" in text
    items = netpro_view.confirm_items(an.netpro)
    pcs = [i for i in items if i[0] == "PC station"]         # yalnız uygulaması okunamayan PC teyit edilir
    assert pcs and "PC_EMPTY" in pcs[0][1] and "PC_ONE" not in pcs[0][1]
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
    assert sh.headers == netpro_view.HEADERS[:4] + netpro_view.ext_headers(inv.netpro) and len(sh.rows) == 4 and not sh.note     # 'Partner backup'ta' sütunu yok; Tür / Aktif / Subnet yalnız veri varsa
    assert any(r[3].endswith(" (backup dışı)") for r in sh.rows) and all(r[2].startswith("W#16#") for r in sh.rows)
    assert [c for c in inv.confirm if c.topic == "PC station"]


def test_demo_has_connections(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    rows = netpro_view.rows(an.netpro)
    assert any(r[:2] == ["AS02", "AS02_PARTNER"] and r[3:] == ["AS_FAR / PARTNER_PRJ", "Hayır"] for r in rows)


def test_id_text_hex_local_and_partner():
    from types import SimpleNamespace as NS
    assert netpro_view.id_text(NS(local_id=1, partner_id=None)) == "W#16#0001"
    assert netpro_view.id_text(NS(local_id=0x10, partner_id=0x2A)) == "W#16#0010 → W#16#002A"
    assert netpro_view.id_text(NS(local_id=None, partner_id=None)) == ""        # alan yok: değer uydurulmaz


def test_partner_id_read_only_from_named_field():
    from pcs7_analyzer.parsers.netpro import PARTNER_ID_FIELDS, _first_int
    assert _first_int(({"LOCALID": 3}, {"REMID": "7"}, {}), PARTNER_ID_FIELDS) == 7
    assert _first_int(({"LOCALID": 3}, {}), PARTNER_ID_FIELDS) is None


def test_partner_in_backup_column():
    """Multiproject içinde başka projedeki partner 'Evet' (backup'ta), backup dışındaki partner 'Hayır'."""
    from types import SimpleNamespace as N
    c = lambda pp, same: N(project="P1", station="AS1", name="c", partner_station="X", partner_project=pp,
                           local_id=1, partner_id=None, local_project_same=same)
    np_ = N(connections=[c("OS", False), c("FAR", False)], project_names=["P1", "Os"])
    rows = netpro_view.rows(np_)
    assert sorted(r[4] for r in rows) == ["Evet", "Hayır"]
