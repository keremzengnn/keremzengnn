"""OS detayının analiz + envanter bağlantısı: an.os_details, 'OS projeleri' yeni sütunlar, 'OS detayı' sayfası, 'Lisans / PO' satırı,
MCPTCONNECTION 11 / 13 sütun, paket PDL özeti (paket = orijinal). Tamamen sentetik (test_os_detail fixture'ları); müşteri verisi yok."""
import re
import struct
import zipfile
from pathlib import Path

import pytest

from pcs7_analyzer import inventory as I
from pcs7_analyzer.analyze import analyze_source
from pcs7_analyzer.collect import collect, needed
from pcs7_analyzer.confirm import FORBIDDEN
from pcs7_analyzer.parsers import os_detail as od
from pcs7_analyzer.parsers.wincc_conn import parse_mdf, parse_mdf_raw
from pcs7_analyzer.source import open_source
from test_os_detail import _Src, _os, _pdl
from test_wincc_alg import _db
from test_wincc_conn import _conn, _unit
from test_wincc_conn import _mdf as _raw_mdf
from test_wincc_mdf import _row

LICCOUNT = b"ProcessObjects: 500\r\nArchiveTags: 100\r\nArchiveLongTimeTags: 20\r\n"


def _write_tree(root: Path, files: dict[str, bytes]) -> Path:
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return root


def _tree(tmp_path: Path) -> Path:
    files = _os()
    files["P/wincproj/OSX/Info.LicCount"] = LICCOUNT
    return _write_tree(tmp_path / "bk", files)


# --------------------------------------------------------------------------- (4) MCPTCONNECTION 11 / 13 sütun
def _tables(nc: int) -> bytes:
    return _db({
        "MCPTCHANNELUNIT": [_row(8, struct.pack("<hh", 0, 0) + bytes(14), ["Internal Tag"]),
                            _row(8, struct.pack("<hh", 5, 0) + bytes(14), ["Named Connections"]),
                            _row(8, struct.pack("<hh", 6, 0) + bytes(14), ["TCP/IP"])],
        "MCPTCONNECTION": [_row(nc, struct.pack("<hhhh", 1, 0, 2, 0) + bytes(24), ["intern", "p"]),
                           _row(nc, struct.pack("<hhhh", 2, 0, 2, 5) + bytes(24), ["c1", "p"]),
                           _row(nc, struct.pack("<hhhh", 3, 0, 2, 6) + bytes(24), ["c2", "p"])]})


@pytest.mark.parametrize("nc", [11, 12, 13, 14])
def test_parse_mdf_any_column_count_by_table_name(nc):
    rows, ok = parse_mdf(_tables(nc))
    assert ok and sorted(rows) == [("c1", "Named Connections"), ("c2", "TCP/IP")]


@pytest.mark.parametrize("nc", [11, 13])
def test_parse_mdf_raw_sees_11_and_13_columns(nc):
    data = _raw_mdf([_unit(0, "Internal Tag"), _unit(5, "Named Connections")], [_conn(2, 5, "C1", "x", nc=nc)])
    assert parse_mdf_raw(data) == ([("C1", "Named Connections")], True)
    assert parse_mdf(data) == ([("C1", "Named Connections")], True)         # tablo zinciri yok: ham eşlemeye düşer


def test_os_detail_and_wincc_conn_agree_on_connection_count():
    from pcs7_analyzer.parsers.wincc_conn import read_wincc_connections
    from pcs7_analyzer.unknown import UnknownRecorder
    src = _Src(_os())
    det = od.os_detail(src, "P/wincproj/OSX")
    res = read_wincc_connections(src, UnknownRecorder(), ["P/wincproj/OSX"])
    assert len(res) == sum(det.connections.values())


# --------------------------------------------------------------------------- (1) analiz
def test_analysis_has_os_details_and_does_not_reread_ph(tmp_path, monkeypatch):
    import pcs7_analyzer.parsers.plant_hierarchy as phmod
    monkeypatch.setattr(phmod, "parse_amdbase", lambda *a, **k: (_ for _ in ()).throw(AssertionError("PH tekrar okundu")))
    with open_source(_tree(tmp_path)) as src:
        an = analyze_source(src)
    assert list(an.os_details) == ["P/wincproj/OSX"]
    det = an.os_details["P/wincproj/OSX"]
    assert det.os_project == "OSX" and det.pdl["custom"] == 3
    assert det.status["picture_tree_ph"].reason_class == "C"        # PH yok: okunmadı, yeniden de aranmadı
    assert not any("OS detayı" in w for w in an.warnings)
    assert "os_details" not in an.__dataclass_fields__             # rapor.json'a girmez


def test_analysis_ph_summary_feeds_picture_tree():
    from pcs7_analyzer.parsers.plant_hierarchy import PhNode, PlantHierarchy
    ph = PlantHierarchy(tree_ok=True)
    ph.nodes = {1: PhNode(1, "n", is_root=True, objects=[(0x1111002, 5, 0, 0)] * 3)}
    s = ph.summary()
    d = od.os_detail(_Src(_os()), "P/wincproj/OSX", ph=[s], read_ph=False)
    assert d.picture_tree["ph_picture_links"] == 3 and d.status["picture_tree_ph"].status == od.FOUND


def test_analysis_stage_isolated(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(od, "os_detail", boom)
    with open_source(_tree(tmp_path)) as src:
        an = analyze_source(src)
    assert an.os_details == {} and any("OS detayı" in w for w in an.warnings)
    assert any(e for e in an.unknown.entries if "os_detail" in str(e))


# --------------------------------------------------------------------------- (2) envanter
def _inv(tmp_path, analysis=None):
    with open_source(_tree(tmp_path)) as src:
        return I.build_inventory_source(src, analysis=analysis)


def test_os_sheet_new_columns_appended_after_existing(tmp_path):
    inv = _inv(tmp_path)
    sh = inv.sheet("OS projeleri")
    assert sh.headers == ["OS", "Rol", "Yer", "Multiproject", "WinCC build", "Custom picture", "Son değişiklik"] + I.OS_EXTRA_HEADERS
    row = sh.rows[0]
    assert len(row) == len(sh.headers) == len(sh.widths)
    cells = dict(zip(sh.headers, row))
    assert cells["Picture boyutu"] == "1920x1000 · 2, 1280x900 · 1"
    assert cells["Diller"] == "de-DE, en-US, tr-TR"
    assert cells["Bağlantı"] == "named 2 · TCP/IP 1 · OPC 1 · kanalı çözülemedi 1"
    assert cells["Time sync"] == "aktif · IE 1 · LAN 1"
    assert cells["Picture tree"] == "3 picture; custom 2/3"
    assert cells["Custom script"] == "Pas 1 · fct 1 · bmo 1 · bac 1 · PDL içi 2"


def test_os_detail_sheet_plain_status_and_no_internal_labels(tmp_path):
    inv = _inv(tmp_path)
    sh = inv.sheet("OS detayı")
    assert sh.headers == ["OS", "Konu", "Değer", "Durum", "Not"]
    assert sh.rows[0][0] == "OSX" and sh.rows[0][2] == ""            # proje adı başlık satırı
    by = {r[1]: r for r in sh.rows[1:]}
    assert by["Picture boyutu (custom picture)"][2] == "1920x1000 · 2, 1280x900 · 1" and by["Picture boyutu (custom picture)"][3] == "Okundu"
    assert by["Ekran / monitör düzeni (OS Project Editor)"][3] == "Okunamadı"
    assert by["Ekran / monitör düzeni (OS Project Editor)"][4] == "Dış girdi gerekli: backup'ta bulunamadı"      # Ssm.cfg yok
    assert by["Başlangıç picture / runtime pencere ayarı"][4] == "Dış girdi gerekli: biçim çözülemedi"
    assert by["AS saat senkronizasyonu (CPU / CP)"][4].startswith("Dış girdi gerekli")
    assert by["Faceplate PDL"][2].startswith("APL 1 · F 1 · Logic Matrix 0 · SFC 0 · diğer 1 · custom faceplate 0")
    assert by["Picture tree ↔ Plant Hierarchy"][3] == "Okunamadı"
    assert by["OS RT PO (Info.LicCount)"][2] == "500" and by["Archive tag (Info.LicCount)"][2] == "120 (100 + 20 long time)"
    text = "\n".join(" | ".join(map(str, r)) for r in sh.rows)
    assert not FORBIDDEN.search(text)
    assert not re.search(r"KANIT|ÇIKARIM|\bHIGH\b|\bMEDIUM\b|\b[A-J]:|FOUND|PARTIAL|NOT_PARSABLE|NOT_IN_BACKUP", text, re.I)
    for secret in ("a1.pdl", "ozel", "Bild"):
        assert secret not in text
    assert [s.name for s in inv.sheets].index("OS detayı") == [s.name for s in inv.sheets].index("OS projeleri") + 1


def test_custom_faceplate_exact_match():
    files = _os()
    o = "P/wincproj/OSX/GraCS/"
    files[o + "@PG_MOT_SC_Std.pdl"] = b"z"
    files[o + "@PG_MOT_SCX_Std.pdl"] = b"z"            # 'MOT_SC' ile tam eşleşmez (ad sınırı '_' / uzantı)
    d = od.os_detail(_Src(files), "P/wincproj/OSX", custom_fb_names={"MOT_SC", "ZZZ"})
    assert d.faceplates["custom"] == 1 and d.faceplates["custom_types"] == 1
    assert "custom" not in od.os_detail(_Src(files), "P/wincproj/OSX").faceplates


def test_custom_fb_header_names_filters_categories():
    from pcs7_analyzer.analyze import custom_fb_header_names
    from pcs7_analyzer.parsers.subblk import CAT_CUSTOM, CAT_FSYS, CAT_PROTECTED_NON_SIEMENS, CAT_HEADERLESS
    got = custom_fb_header_names([("FB", 1, "mot_sc", CAT_CUSTOM), ("FB", 2, "Prot", CAT_PROTECTED_NON_SIEMENS),
                                  ("FB", 3, "F_X", CAT_FSYS), ("FB", 4, "hl", CAT_HEADERLESS), ("FC", 5, "fc", CAT_CUSTOM),
                                  ("FB", 6, "sym (symbol)", CAT_CUSTOM)])
    assert got == {"MOT_SC", "PROT"}


def test_inventory_reuses_analysis_details_and_po(tmp_path, monkeypatch):
    with open_source(_tree(tmp_path)) as src:
        an = analyze_source(src)
        monkeypatch.setattr(od, "os_detail", lambda *a, **k: (_ for _ in ()).throw(AssertionError("OS detayı tekrar okundu")))
        import pcs7_analyzer.parsers.po_count as pc
        monkeypatch.setattr(pc, "po_estimate", lambda *a, **k: (_ for _ in ()).throw(AssertionError("PO tekrar okundu")))
        inv = I.build_inventory_source(src, analysis=an)
    assert inv.os_details["P/wincproj/OSX"] is an.os_details["P/wincproj/OSX"] and inv.po is an.po
    assert dict(zip(inv.sheet("OS projeleri").headers, inv.sheet("OS projeleri").rows[0]))["Time sync"] == "aktif · IE 1 · LAN 1"


# --------------------------------------------------------------------------- (3) Mevcut durum: Lisans / PO
def test_current_state_license_po_single_source(tmp_path):
    from pcs7_analyzer import licenses
    with open_source(_tree(tmp_path)) as src:
        an = analyze_source(src)
        inv = I.build_inventory_source(src, analysis=an)
    row = next(r for r in inv.sheet("Mevcut durum").rows if r[1] == "Lisans / PO")
    assert row[0] == "Lisans" and row[2] == "AS RT PO: - · OS RT PO: 500 · Archive tag: 120"
    bk = licenses.po_from_backup(an)                                  # raporun 'Lisans ihtiyacı' satırıyla aynı hesap
    assert bk["os_po"]["qty"] == 500 and bk["archive_tags"]["qty"] == 120 and "as_rt_po" not in bk
    inv2 = _inv(tmp_path / "b")                                       # analizsiz envanter aynı değeri üretir
    assert next(r for r in inv2.sheet("Mevcut durum").rows if r[1] == "Lisans / PO")[2] == row[2]


def test_po_summary_line_unread_and_per_project():
    from types import SimpleNamespace
    from pcs7_analyzer.parsers.po_count import PoEstimate
    assert I.po_summary_line(PoEstimate(), []) == "AS RT PO: - · OS RT PO: - · Archive tag: -"
    po = PoEstimate(as_po_meldom=30, as_po_by_project={"MP/A1/MELDEOM/MELDOM.DBF": 10, "MP/A2/MELDEOM/MELDOM.DBF": 20})
    line = I.po_summary_line(po, [])
    assert line.startswith("AS RT PO: 30 (A1: 10 · A2: 20) · OS RT PO: -")
    assert SimpleNamespace  # noqa


# --------------------------------------------------------------------------- (5) collect: küçük dosyalar + PDL özeti
def test_needed_small_os_config_files():
    assert needed("MP/OS/wincproj/SRV/SSM/Ssm.cfg", 100_000)
    assert not needed("MP/OS/wincproj/SRV/SSM/Ssm.cfg", 900_000)
    assert needed("MP/OS/wincproj/SRV/WScripts/PCS7BlockIconMigration.cfg", 60_000)
    assert not needed("MP/OS/wincproj/SRV/WScripts/PCS7BlockIconMigration.cfg", 100_000)
    assert needed("MP/OS/wincproj/SRV/WebNavigator/ProjectData.xml", 1000)
    assert not needed("MP/OS/wincproj/SRV/Other/ProjectData.xml", 1000)


def test_pdl_info_row_roundtrip():
    i = od.pdl_info(_pdl(1680, 839, c_action=True))
    r = od.pdl_info_row("a/GraCS/x.pdl", "ok", i)
    rel, kind, back = od.pdl_info_from_row(r)
    assert (rel, kind) == ("a/GraCS/x.pdl", "ok") and back.size == (1680, 839) and back.c_action is True
    assert back.vbs_action is False and back.saved_with == i.saved_with
    assert od.pdl_info_from_row(["x", "bogus", "", "", "", "", ""]) is None
    assert od.pdl_info_from_row(od.pdl_info_row("b", "budget", None))[1] == "budget"


def _pkg_tree(tmp_path: Path) -> Path:
    files = _os()
    files["P/wincproj/OSX/Info.LicCount"] = LICCOUNT
    for i in range(5):                                                 # yapı prob'unun aldığı ilk 3 dışında da custom PDL
        files[f"P/wincproj/OSX/GraCS/z{i}.pdl"] = _pdl(1920, 847, c_action=bool(i % 2), vbs=(i == 4))
    return _write_tree(tmp_path / "bk", files)


def test_package_gives_same_os_detail_as_original(tmp_path):
    bk = _pkg_tree(tmp_path)
    z = tmp_path / "paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert not st["errors"] and st["pdl_info"] == 8
    with zipfile.ZipFile(z) as zf:
        assert od.PDL_INFO_FILE in zf.namelist()
        assert od.PDL_INFO_FILE not in zf.read("_pcs7_manifest.csv").decode("utf-8")
    with open_source(bk) as a, open_source(z) as b:
        assert len(b.pdl_infos) == 8
        da = od.os_detail(a, "P/wincproj/OSX")
        db = od.os_detail(b, "P/wincproj/OSX")
        assert db.embedded["not_read"] == 0 and db.embedded["examined"] == 8
        for k in ("pdl", "resolution", "saved_with", "embedded", "scripts", "connections", "languages", "time_sync",
                  "picture_tree", "faceplates", "alarm", "archive", "users", "options", "startup_apps"):
            assert getattr(da, k) == getattr(db, k), k
        assert {k: (v.status, v.reason_class) for k, v in da.status.items()} == {k: (v.status, v.reason_class) for k, v in db.status.items()}
        assert da.summary_rows() == db.summary_rows()
        ia = I.build_inventory_source(a)
        ib = I.build_inventory_source(b)
    for name in ("OS projeleri", "OS detayı"):
        assert ia.sheet(name).rows == ib.sheet(name).rows, name
    assert next(r for r in ia.sheet("Mevcut durum").rows if r[1] == "Lisans / PO") == \
        next(r for r in ib.sheet("Mevcut durum").rows if r[1] == "Lisans / PO")


def test_package_without_pdl_info_falls_back_to_listed_only(tmp_path):
    """Eski paket (özet dosyası yok): PDL içeriği yok -> doğrulanamadı; çökme yok."""
    bk = _pkg_tree(tmp_path)
    z = tmp_path / "paket.zip"
    collect(bk, z, log=lambda m: None)
    z2 = tmp_path / "eski.zip"
    with zipfile.ZipFile(z) as zin, zipfile.ZipFile(z2, "w") as zout:
        for i in zin.infolist():
            if i.filename != od.PDL_INFO_FILE:
                zout.writestr(i, zin.read(i.filename))
    with open_source(z2) as s:
        assert s.pdl_infos == {}
        d = od.os_detail(s, "P/wincproj/OSX")
    assert d.embedded["not_read"] >= 1 and d.status["embedded"].status in (od.PARTIAL, od.NOT_PARSABLE)
