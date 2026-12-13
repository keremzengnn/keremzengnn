"""Station varlığı HOBJECT1'den: HW verisi (.s7h / export) okunamasa da AS sayılır (sentetik: iki station, yalnız birinde .s7h)."""
from test_blockmap import _project

from pcs7_analyzer import confirm, hw_view, quality
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import _s7h
from pcs7_analyzer.inventory import build_inventory
from pcs7_analyzer.report import build_document, confirm_items, render_markdown, unique_stations


def _two_stations_one_s7h(tmp_path):
    proj = _project(tmp_path)                                     # ST_NORTH (0x21) + ST_SOUTH (0x22), ikisi de HOBJECT1'de
    st = proj / "hOmSave7" / "s7hstatx"
    (st / "21.s7h").write_bytes(_s7h([("6ES7 417-4HT14-0AB0", "V4.5"), ("6ES7 960-1AA04-0XA0", "")]))
    (st / "99.s7h").write_bytes(_s7h([("6ES7 315-2EH14-0AB0", "V3.2")]))      # silinmiş station kaydı: sayılmaz
    return proj


def test_unread_station_is_counted_without_double_count(tmp_path):
    _two_stations_one_s7h(tmp_path)
    an = analyze(tmp_path)
    by = {s.name: s for s in an.stations}
    assert set(by) == {"ST_NORTH", "ST_SOUTH"} and len(an.stations) == 2          # AS sayısı 2, orphan 99.s7h yok
    assert by["ST_NORTH"].kind == "s7h" and not by["ST_NORTH"].hw_unread
    south = by["ST_SOUTH"]
    assert south.kind == "hobject" and south.hw_unread and not south.cpus and not south.inventory
    assert south.station_text == "S7-400H" and south.project == "MP/P1"
    assert any("99.s7h" in e.path and "silinmiş station" in e.reason for e in an.unknown.entries)
    assert len(unique_stations(an)) == 2
    q = quality.compute(an)
    # .s7h station'ı HOBJECT1 station kaydına eşleniyor + CPU okundu -> kesin; HW'si okunamayan (hobject) kesin değil
    assert q["hw_total"] == 2 and q["hw_sure"] == 1


def test_readable_station_not_duplicated(tmp_path):
    """İki station'ın da .s7h'si varsa hobject station eklenmez."""
    proj = _two_stations_one_s7h(tmp_path)
    (proj / "hOmSave7" / "s7hstatx" / "22.s7h").write_bytes(_s7h([("6ES7 410-5HX08-0AB0", "V8.1")]))
    an = analyze(tmp_path)
    assert sorted(s.kind for s in an.stations) == ["s7h", "s7h"]


def test_report_released_sentence_conditional_and_confirm_item(tmp_path):
    _two_stations_one_s7h(tmp_path)
    an = analyze(tmp_path)
    md = render_markdown(an, build_document(an))
    assert "HW'si okunan station'ların tüm modülleri" in md
    assert "1 station'ın HW'si backup'ta okunamadı (.s7h yok): ST_SOUTH" in md
    assert "| Tüm modüller V10.0 SP2" not in md
    items = confirm.consolidate(confirm_items(an))
    hw = [i for i in items if i.topic == "Hardware"]
    assert len(hw) == 1 and "ST_SOUTH" in hw[0].action and "s7hstatx" in hw[0].action
    assert confirm.is_clean(hw[0].action)
    rows = hw_view.analysis_rows(an)
    assert ["ST_SOUTH", "-", "-", "-", "-", "-", hw_view.HW_UNREAD] in rows
    assert hw_view.station_summary(rows)["ST_SOUTH"].startswith("HW backup'ta okunamadı")
    assert not any(f.check_id == "HW_CPU410_FW_TCIR" for f in an.findings)


def test_all_read_keeps_original_sentence(tmp_path):
    proj = _two_stations_one_s7h(tmp_path)
    (proj / "hOmSave7" / "s7hstatx" / "22.s7h").write_bytes(_s7h([("6ES7 410-5HX08-0AB0", "V8.1")]))
    an = analyze(tmp_path)
    md = render_markdown(an, build_document(an))
    assert "okunamadı (.s7h yok)" not in md and "HW'si okunan station" not in md


def test_released_sentence_excludes_missing_f_io():
    """F-block var ama export'ta F-I/O yok (HW_F_EXPORT_MISSING): 'Tüm modüller listede' denmez, F-I/O kapsam dışı yazılır."""
    from types import SimpleNamespace as NS
    from pcs7_analyzer.report import _released_all_ok
    st = NS(name="AS01", project="P", inventory={"x": 1}, cpus=[1], hw_unread=False)
    f = NS(check_id="HW_F_EXPORT_MISSING", scope="AS01")
    txt = _released_all_ok(NS(stations=[st], findings=[f]), "V10.0 SP2")
    assert not txt.startswith("Tüm modüller") and "F-I/O modülleri HW export'ta görünmüyor (AS01)" in txt
    assert _released_all_ok(NS(stations=[st], findings=[]), "V10.0 SP2").startswith("Tüm modüller V10.0 SP2")
    # doğrulanmamış (teyit listesindeki) bulgu ana tablo görünümünde yok ama kapsamı yine daraltır (report.verified_view)
    from pcs7_analyzer.report import verified_view
    low = NS(check_id="HW_F_EXPORT_MISSING", scope="AS01", verified=False)
    v = verified_view(NS(stations=[st], findings=[low]))
    assert v.findings == [] and "F-I/O" in _released_all_ok(v, "V10.0 SP2")


def test_inventory_lists_unread_station(tmp_path):
    _two_stations_one_s7h(tmp_path)
    inv = build_inventory(tmp_path)
    cur = {(r[0], r[1]): r[2] for r in inv.sheet("Mevcut durum").rows}
    assert cur[("Hardware", "ST_SOUTH")] == hw_view.HW_UNREAD and ("Hardware", "ST_NORTH") in cur
    hw = [c for c in inv.confirm if c.topic == "Hardware"]
    assert len(hw) == 1 and "ST_SOUTH" in hw[0].action
    from pcs7_analyzer.index_page import _inventory_quality
    iq = _inventory_quality(inv, {})
    assert iq["hw_total"] == 2 and iq["hw_sure"] == 1


def test_pc_station_type_is_not_counted_as_as():
    """HOBJECT1'de PC station (RTX) tipli kayıt, program zinciri olsa da AS sayılmaz."""
    from types import SimpleNamespace as NS
    from pcs7_analyzer.blockmap import STATION_TYPES, mapped_stations
    bm = NS(links=[NS(project="P", station_id=1, project_lib=False), NS(project="P", station_id=2)],
            stations={("P", 1): ("AS_X", STATION_TYPES[1314970]), ("P", 2): ("PC_X", STATION_TYPES[1315651])})
    assert [m[2] for m in mapped_stations(bm)] == ["AS_X"]
