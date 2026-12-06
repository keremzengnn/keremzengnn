"""HW ağacı (hOmSave7) entegrasyonu: çifte sayım yok, .cfg > hwtree > .s7h önceliği, ET 200M gruplama, zip = klasör,
envanter Hardware / Mevcut durum, collect parity. Sentetik fixture (müşteri verisi yok)."""
import re
import shutil
import zipfile
from pathlib import Path

from pcs7_analyzer import hw_view
from pcs7_analyzer._dbfwriter import write_hw_tree_project
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.collect import collect, needed
from pcs7_analyzer.confirm import FORBIDDEN, collect as confirm_collect
from pcs7_analyzer.demo import _cfg, _s7h
from pcs7_analyzer.excel_report import build_workbook
from pcs7_analyzer.inventory import build_inventory
from pcs7_analyzer.parsers.hwtree import build_hw_tree
from pcs7_analyzer.report import _as_rows, render_json
from pcs7_analyzer.source import FolderSource, open_source

# station'ın .s7h taraması: ağaçtaki MLFB'lerle çelişmemeli (rack hariç hepsi bulunur)
CPU_S7H = [("6ES7 410-5HX08-0AB0", "V8.3"), ("6ES7 410-5HX08-0AB0", "V8.3"), ("6ES7 960-1AA06-0XA0", ""),
           ("6ES7 960-1AA06-0XA0", ""), ("6ES7 407-0DA02-0AA0", ""), ("6ES7 407-0DA02-0AA0", ""),
           ("6ES7 153-2BA10-0XB0", ""), ("6ES7 153-2BA10-0XB0", ""), ("6ES7 321-1BL00-0AA0", "")]


def _proj(root: Path, name="Proj", **kw) -> Path:
    p = root / name
    info = write_hw_tree_project(p, **kw)
    (p / f"{name}.s7p").write_bytes(b"x")
    return p


def _zip_dir(root: Path, zpath: Path) -> Path:
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(root).as_posix())
    return zpath


def test_tree_only_counts_station_once(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    assert [s.kind for s in an.stations] == ["hwtree"]
    st = an.stations[0]
    assert len(an.stations) == 1 and len(st.cpus) == 2 and st.h_sync == 2
    assert st.cpus[0][0] == "6ES7 410-5HX08-0AB0" and st.cpus[0][1] == "V8.3"
    assert st.tree_sure and an.hw_tree and st.source.endswith("hOmSave7/s7hstatx/HOBJECT1.DBF")


def test_s7h_copies_do_not_double_count_with_tree(tmp_path):
    p = _proj(tmp_path)
    d = p / "hOmSave7" / "s7hstatx"
    (d / "7.s7h").write_bytes(_s7h(CPU_S7H))                 # station 7'nin .s7h'si
    (d / "63.s7h").write_bytes(_s7h(CPU_S7H))                # eşlenemeyen özdeş kopya
    an = analyze(tmp_path)
    assert [s.kind for s in an.stations] == ["hwtree"]
    assert len(an.stations[0].cpus) == 2 and an.stations[0].h_sync == 2
    assert sum(m.count for m in an.hw_matches if m.order.startswith("6ES7 960")) == 2


def test_s7h_fallback_orphan_duplicate_not_counted_twice(tmp_path):
    from test_blockmap import _project
    proj = _project(tmp_path)
    st = proj / "hOmSave7" / "s7hstatx"
    st.mkdir(parents=True, exist_ok=True)
    (st / "21.s7h").write_bytes(_s7h([("6ES7 417-4HT14-0AB0", "V4.5"), ("6ES7 960-1AA04-0XA0", "")]))
    (st / "22.s7h").write_bytes(_s7h([("6ES7 410-5HX08-0AB0", "V8.1")]))
    (st / "99.s7h").write_bytes(_s7h([("6ES7 417-4HT14-0AB0", "V4.5"), ("6ES7 960-1AA04-0XA0", "")]))   # 21'in kopyası
    an = analyze(tmp_path)
    by = {s.name: s for s in an.stations}
    assert set(by) == {"ST_NORTH", "ST_SOUTH"}                # proje bazlı ikinci grup yok
    assert len(by["ST_NORTH"].cpus) == 1 and by["ST_NORTH"].h_sync == 1
    assert any("kopyası" in u.reason for u in an.unknown.entries)


def test_same_station_identical_s7h_counted_once(tmp_path):
    proj = tmp_path / "P"
    d = proj / "hOmSave7" / "s7hstatx"
    d.mkdir(parents=True)
    (proj / "P.s7p").write_bytes(b"x")
    (d / "A.s7h").write_bytes(_s7h(CPU_S7H))
    (d / "B.s7h").write_bytes(_s7h(CPU_S7H))
    an = analyze(tmp_path)
    assert len(an.stations) == 1 and len(an.stations[0].cpus) == 2 and an.stations[0].h_sync == 2


def test_cfg_beats_tree(tmp_path):
    _proj(tmp_path, "Proj")
    (tmp_path / "exports").mkdir()
    (tmp_path / "exports" / "Proj.cfg").write_bytes(_cfg("Proj", f_capable=False, extra=[]))
    an = analyze(tmp_path)
    assert [s.kind for s in an.stations] == ["cfg"] and not an.hw_tree


def test_low_confidence_tree_falls_back_to_s7h(tmp_path):
    p = _proj(tmp_path, catalog_mlfb_ambiguous=True, with_catalog=False)       # katalog yok: MLFB çözülemez
    (p / "hOmSave7" / "s7hstatx" / "7.s7h").write_bytes(_s7h(CPU_S7H))
    an = analyze(tmp_path)
    assert [s.kind for s in an.stations] == ["s7h"] and not an.hw_tree
    assert len(an.stations[0].cpus) == 2


def test_et200m_distributed_grouping(tmp_path):
    _proj(tmp_path)
    with FolderSource(tmp_path) as src:
        nodes = build_hw_tree(src)
    ts = hw_view.tree_stations(nodes)[0]
    assert ts.et200m == {"ET 200M (IM 153-2)": 1} and sum(ts.gsd.values()) == 1
    assert ts.distributed_text == "ET 200M ×1 (IM 153-2) · GSD ×1"
    assert ts.line.startswith("CPU 410-5H V8.3 ×2 · ET 200M ×1 (IM 153-2)")
    rows = hw_view.hw_tree_rows(nodes)
    dist = [r for r in rows if str(r[6]).startswith("Dağıtık I/O: ET 200M (IM 153-2)")]
    assert len(dist) >= 2 and all("DP 1 / slave 1" in r[6] for r in dist)       # head + altındaki modüller aynı grupta
    assert {r[1] for r in rows if r[6] == "Merkezi"} == {0, 1}
    assert all(len(r) == len(hw_view.HW_TREE_HEADERS) for r in rows)


def test_word_field_io_column_not_dash(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    rows = _as_rows(an)
    assert rows and rows[0][3] != "-" and "ET 200M ×1 (IM 153-2)" in rows[0][3] and "GSD ×1" in rows[0][3]


def test_zip_equals_folder(tmp_path):
    src_dir = tmp_path / "src"
    _proj(src_dir)
    z = _zip_dir(src_dir, tmp_path / "b.zip")
    a, b = analyze(src_dir), analyze(z)
    assert [(s.name, s.kind, s.cpus, s.h_sync, s.field_io) for s in a.stations] == \
           [(s.name, s.kind, s.cpus, s.h_sync, s.field_io) for s in b.stations]
    assert len(a.hw_tree) == len(b.hw_tree) > 0


def test_released_check_uses_tree_mlfbs_including_rack(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    orders = {m.order for m in an.hw_matches}
    assert "6ES7 400-2JA00-0AA0" in orders and "6ES7 410-5HX08-0AB0" in orders      # rack MLFB'si de karşılaştırılır
    assert any(m.order == "6ES7 960-1AA06-0XA0" and m.status.startswith("bulunamadı") for m in an.hw_matches)


def test_excel_hw_agaci_sheet_and_json_no_internal_fields(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    wb = build_workbook(an)
    assert "HW_Agaci" in wb.names
    js = render_json(an)
    assert '"hw_tree"' in js and "aday" not in js and '"mlfb_src"' not in js


def test_confirm_items_dp_address_single_and_no_forbidden(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    items = confirm_collect(an)
    dp = [i for i in items if "DP adreslerini HW Config" in i.action]
    assert len(dp) == 1
    for r in hw_view.hw_tree_rows(an.hw_tree):
        assert not FORBIDDEN.search(" ".join(map(str, r)))


def test_quality_counts_tree_station_as_sure(tmp_path):
    from pcs7_analyzer.quality import compute
    _proj(tmp_path)
    q = compute(analyze(tmp_path))
    assert (q["hw_sure"], q["hw_total"]) == (1, 1)


def test_multiproject_as_count_uses_stations(tmp_path):
    from pcs7_analyzer.report import _version_bullets
    mp = tmp_path / "MP"
    mp.mkdir()
    (mp / "MP.s7f").write_bytes(b"x")
    _proj(mp)
    an = analyze(tmp_path)
    line = next(x for x in _version_bullets(an) if x.startswith("**Multiproject"))
    assert "(1 AS)" in line


def test_inventory_hardware_from_tree(tmp_path):
    _proj(tmp_path)
    inv = build_inventory(tmp_path)
    hw = inv.sheet("Hardware")
    assert hw.headers[:4] == ["Station", "Rack", "Slot", "Modül"] and len(hw.rows) >= 10
    assert any("hOmSave7" in hw.note for _ in [0])
    cur = {(r[0], r[1]): r for r in inv.sheet("Mevcut durum").rows}
    row = cur[("Hardware", "STATION_A")]
    assert row[2].startswith("CPU 410-5H V8.3 ×2") and "ET 200M ×1 (IM 153-2)" in row[2]
    assert not any(r[:3] == ["Hardware", "-", "HW Config export yok"] for r in inv.sheet("Mevcut durum").rows)
    conf = " ".join(c.action for c in inv.confirm)
    assert "HW Config export'u (.cfg) yok" not in conf and "DP adreslerini HW Config" in conf


def test_inventory_tree_not_double_counted_with_s7h(tmp_path):
    p = _proj(tmp_path)
    (p / "hOmSave7" / "s7hstatx" / "7.s7h").write_bytes(_s7h(CPU_S7H))
    inv = build_inventory(tmp_path)
    assert not inv.hw_scan
    cpu_rows = [r for r in inv.sheet("Hardware").rows if r[4] == "6ES7 410-5HX08-0AB0"]
    assert len(cpu_rows) == 2                                  # rack 0 + rack 1


def test_inventory_zip_equals_folder(tmp_path):
    src_dir = tmp_path / "src"
    _proj(src_dir)
    z = _zip_dir(src_dir, tmp_path / "b.zip")
    a, b = build_inventory(src_dir), build_inventory(z)
    assert a.sheet("Hardware").rows == b.sheet("Hardware").rows


def test_collect_includes_umf_and_parity(tmp_path):
    assert needed("MP/P/Global/S7hMetaData.umf", 5_000_000)
    assert not needed("MP/P/Global/S7hMetaData.umf", 20_000_000)
    assert not needed("MP/P/Other/S7hMetaData.umf", 100)
    bk = tmp_path / "bk"
    _proj(bk)
    z = tmp_path / "paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert not st["errors"]
    with zipfile.ZipFile(z) as zf:
        assert "Proj/Global/S7hMetaData.umf" in zf.namelist()
    a, b = analyze(bk), analyze(z)
    assert [(s.name, s.kind, s.cpus, s.field_io) for s in a.stations] == [(s.name, s.kind, s.cpus, s.field_io) for s in b.stations]
    assert len(a.hw_tree) == len(b.hw_tree)
    assert build_inventory(bk).sheet("Hardware").rows == build_inventory(z).sheet("Hardware").rows


def test_probe_umf_section_masks_names(tmp_path):
    from pcs7_analyzer.probes import hw_probe
    _proj(tmp_path, station_name="GIZLI_STATION")
    with FolderSource(tmp_path) as src:
        text = "\n".join(hw_probe(src))
    assert "S7hMetaData.umf: var" in text and "ObjType -> MLFB çözülme oranı" in text
    assert "GIZLI_STATION" not in text and "410-5HX08" not in text
