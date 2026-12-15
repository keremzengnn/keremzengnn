"""Archive tag paketi (teklif kuralı, 2026-12-15) ve envanter 'Modbus' sayfası (sentetik; IP'ler 192.0.2.x belgeleme aralığı)."""
import struct

import pytest
from _comm_fixture import FIELDS, rec, ts

import offer_scenarios as sc
from pcs7_analyzer import inventory as I
from pcs7_analyzer import pricing
from pcs7_analyzer._dbfwriter import write_dbf
from pcs7_analyzer.discovery import discover_source
from pcs7_analyzer.source import open_source


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


# ---------------------------------------------------------------------------------------------------------------- Archive
SHAPE = next(s for s in sc.SHAPES if s.archive)


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    return sc.analyze(sc.build(tmp_path_factory.mktemp("arc"), SHAPE))


def _archive(an, answers, st=None):
    d = pricing.build_draft(an, st or {}, isterler=sc.isterler(answers))
    rows = [p for p in d.products if p.mlfb.replace(" ", "") == sc.ARCHIVE_1500]
    return d, rows


def test_archive_read_from_backup(an):
    from pcs7_analyzer import licenses
    assert licenses.po_from_backup(an)["archive_tags"]["values"] == [SHAPE.archive] * SHAPE.singles


def test_tam_mode_archive_row_per_installation(an):
    d, rows = _archive(an, {"lisans_modu": "tam"})
    # 2596 tag -> 2 × 1500 / kurulum; 2 Single Station kurulumu -> 4 paket (rezerv yok)
    assert [(p.qty, p.kind) for p in rows] == [(4, "tam lisans")]
    assert "Katalog ST PCS 7 (2024), s. 5/9" in rows[0].reason and "2596" in rows[0].reason
    assert any(t == "Archive tag paketi" and "Kaynak" in x for t, x in d.ister_notes)        # Dayanak: kaynak + açıklama
    assert any(c[0] == "Archive tag paketi" and "teyit" in c[1] for c in d.confirm)


def test_upgrade_mode_has_no_archive_row_but_confirm(an):
    d, rows = _archive(an, {})
    assert rows == []                                            # katalogda Archive upgrade paketi yok, MLFB sürümsüz
    assert any(c[0] == "Archive tag paketi" and "2596" in c[1] and "mevcut archive lisans adedi" in c[1] for c in d.confirm)


def test_target_new_installs_get_archive(an):
    ans = {"os_mimarisi": "değişecek", "hedef_os_single_adet": 0, "hedef_os_server_adet": 2, "hedef_server_redundant": True}
    _d, rows = _archive(an, ans)
    assert [p.qty for p in rows] == [4]                          # 2 yeni server kurulumu × 2 paket


def test_no_archive_in_backup_no_row(tmp_path):
    s = next(x for x in sc.SHAPES if x.name.startswith("S01"))                # archive yok
    a = sc.analyze(sc.build(tmp_path, s))
    d, rows = _archive(a, {"lisans_modu": "tam"})
    assert rows == [] and not any(c[0] == "Archive tag paketi" for c in d.confirm)


# ------------------------------------------------------------------------------------------------------------------ Modbus
def _tcon_db(ip: bytes, port: int) -> bytes:
    blk = bytearray(64)
    blk[0:2] = b"\x00\x40"
    blk[2:4] = struct.pack(">H", 0x71)
    blk[4], blk[5], blk[6] = 0x11, 1, 5
    blk[7], blk[8], blk[9], blk[10] = 0, 0, 4, 2
    blk[34:38] = ip
    blk[40:42] = struct.pack(">H", port)
    return b"\x00\x00" + bytes(blk) + b"\x01" * 10


def _modbus_project(root):
    proj = root / "MP" / "P1"
    d = proj / "ombstx" / "offline" / "00000011"
    d.mkdir(parents=True)
    (proj / "P1.s7p").write_bytes(b"x")
    rows = [rec("00014", 100, "MB_CPCLI", "SIEMENS", mc5len=3000, stamp=ts(9000)),
            rec("00010", 11, "MBPARAM", mc5=_tcon_db(bytes([192, 0, 2, 10]), 502), stamp=ts(9000)),
            rec("00010", 12, "MB_INST", ssb=bytes([0x0A, 100, 0, 0, 5]), mc5=b"\x00" * 8, stamp=ts(9100)),
            rec("00010", 13, "MB_INST2", ssb=bytes([0x0A, 100, 0, 0, 5]), mc5=b"\x00" * 8, stamp=ts(9100))]
    write_dbf(d / "SUBBLK.DBF", FIELDS, rows, memo="db4")
    return root


def _blocks(root):
    src = open_source(root)
    dd = discover_source(src)
    inv = I.Inventory(source="t", created="", discovery=dd)
    I._blocks(src, dd, inv, lambda m: None)
    return inv


def test_modbus_sheet(tmp_path):
    inv = _blocks(_modbus_project(tmp_path))
    sh = inv.sheet("Modbus")
    assert sh.headers == ["AS", "Block", "Bağlantı", "Instance sayısı"]
    blocks = [r for r in sh.rows if r[1]]
    conns = [r for r in sh.rows if r[2]]
    assert len(blocks) == 1 and blocks[0][1].startswith("FB100") and blocks[0][3] == 2
    assert [r[2] for r in conns] == ["DB11 → 192.0.2.10:502"]
    assert I.SHEET_ORDER.index("Modbus") == I.SHEET_ORDER.index("Blok detayı") + 1
    assert "Bloklar" in [s.name for s in inv.sheets]            # özet sayfası çakışmaz


def test_no_modbus_no_sheet():
    from pcs7_analyzer.demo import build_demo_project
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as t:
        src = open_source(build_demo_project(Path(t)))
        dd = discover_source(src)
        inv = I.Inventory(source="t", created="", discovery=dd)
        I._blocks(src, dd, inv, lambda m: None)
        assert "Modbus" not in [s.name for s in inv.sheets]
