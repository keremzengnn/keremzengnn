import zipfile

import pytest

from pcs7_analyzer.cli import main
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import build_inventory, mask_path, write_outputs


@pytest.fixture(scope="module")
def inv_out(tmp_path_factory):
    root = tmp_path_factory.mktemp("inv")
    bk = build_demo_project(root)
    inv = build_inventory(bk)
    write_outputs(inv, root / "out")
    return inv, root / "out"


def test_sheets(inv_out):
    inv, _ = inv_out
    names = [s.name for s in inv.sheets]
    assert names[:2] == ["Mevcut durum", "Hardware"] and names[-1] == "Teyit edilecekler"
    for n in ("Projeler", "Block klasörleri", "Bloklar", "Blok detayı", "OS projeleri"):
        assert n in names
    assert names.index("Bloklar") + 1 == names.index("Blok detayı")   # özet önce, detay altında
    for gone in ("Özel bloklar", "Instance sayıları", "Library özeti", "DB family", "S7 program ↔ AS"):
        assert gone not in names


def test_current_state(inv_out):
    inv, _ = inv_out
    rows = {(r[0], r[1]): r[2] for r in inv.sheet("Mevcut durum").rows}
    assert rows[("Yazılım", "PCS 7")] == "V8.1 (AS'teki APL sürümünden)"     # library > STEP 7 > WinCC
    assert ("Yazılım", "STEP 7") not in rows                    # STEP 7 satırı yok (yalnız PCS 7 / WinCC)
    # eski kopya (ESKI_BACKUP) özete katılmaz: APL sayıları çift sayılmaz
    # 3 haneli author (AdvLb100): APL V10.0 (kullanıcı teyitli, 2026-12-10); ayrı "Library versiyonu" teyit maddesi yok
    assert rows[("Library", "APL")].startswith("V8.0: 1 block (AS01)") and "V9.1" in rows[("Library", "APL")] and "ESKI_BACKUP" not in rows[("Library", "APL")]
    assert "V10.0" in rows[("Library", "APL")] and "karışık versiyon" in rows[("Library", "APL")]   # AdvLb100 = APL V10.0 (teyitli)
    assert not any(c.topic == "Library versiyonu" for c in inv.confirm)
    # header'sız F-block'lar (AS02, symbol adıyla F_CH_DI…) 'Bloklar' sayfasındaki gibi F-System: header'sız custom değil
    assert rows[("Library", "Custom FB")].startswith("4 FB integratör") and "1 FB header'sız (AS01 1)" in rows[("Library", "Custom FB")]
    assert "1 FB tanınmayan author'lu, custom sayılmaz (AS01 1)" in rows[("Library", "Custom FB")]
    assert rows[("Hardware", "AS01")].startswith("CPU 414-5H PN/DP V6.0, CP 443-1 V3.0")
    assert "F-capable" in rows[("Hardware", "AS02")] and "F-capable" not in rows[("Hardware", "AS01")]
    assert any(k[0] == "Not" and "ESKI_BACKUP" in v for k, v in rows.items())


def test_current_state_has_no_source_column(inv_out):
    inv, _ = inv_out
    sh = inv.sheet("Mevcut durum")
    assert sh.headers == ["Bölüm", "Konu", "Değer"]
    assert all(len(r) == 3 for r in sh.rows)


def test_unchanged_sheets_headers(inv_out):
    """A5: OS projeleri / Projeler / Uyarılar / Teyit edilecek noktalar başlıkları ve satır yapısı değişmez."""
    inv, _ = inv_out
    assert inv.sheet("OS projeleri").headers[:7] == ["OS", "Rol", "Yer", "Multiproject", "WinCC build", "Custom picture",
                                                      "Son değişiklik"]       # mevcut 7 sütun aynı; yenileri sonda (OS_EXTRA_HEADERS)
    assert inv.sheet("Projeler").headers[:1] == ["Tür"]
    assert inv.sheet("Teyit edilecekler").headers == ["Sorumlu", "Konu", "Yapılacak", "Nerede"]
    if inv.has("Uyarılar"):
        assert inv.sheet("Uyarılar").headers == ["Uyarı"]
        assert all(len(r) == 1 for r in inv.sheet("Uyarılar").rows)


def test_diagnostics_field_type_and_length(tmp_path):
    import struct
    from pcs7_analyzer.inventory import diagnostics
    from pcs7_analyzer.source import open_source
    d = tmp_path / "p"
    d.mkdir()
    def fld(name, typ, ln):
        return name.encode().ljust(11, b"\0") + bytes([typ]) + b"\0" * 4 + struct.pack("<H", ln) + b"\0" * 14
    hdr = bytes([3, 24, 1, 1]) + struct.pack("<I", 0) + struct.pack("<HH", 32 + 64 + 1, 10) + b"\0" * 20
    (d / "T.DBF").write_bytes(hdr + fld("LONG", ord("C"), 300) + fld("ODD", 0x01, 5) + b"\x0d" + b"\0" * 300)
    with open_source(d) as src:
        txt = diagnostics(src)
    assert "LONG:C300" in txt and "ODD:?5" in txt


def test_blocks_and_instances(inv_out):
    inv, _ = inv_out
    rows = inv.sheet("Blok detayı").rows
    txt = " · ".join(r[2] for r in rows)
    assert "FB1827" not in txt                            # APL (Intlk16) tek tek listelenmez
    assert "FB1990 SINAMICS_G120" in txt and "inst." not in txt
    assert next(r for r in rows if "FB1990" in r[2])[0] == "BM"


def test_symbols_full_list_from_backup(inv_out):
    """SYMLIST.DBF backup içinden: block sembolleri + I/O sembolleri, doğru block klasörüne eşlenmiş."""
    inv, _ = inv_out
    sym = next(s for s in inv.symbol_sheets if s.name == "Semboller")      # semboller.xlsx (envanterde değil)
    assert sym.headers == ["Proje", "Sembol", "Operand", "Veri tipi", "Yorum"]    # Kaynak / eşlenen block klasörü sütunu yok
    rows = [r for r in sym.rows if r[0] == "AS01"]
    ops = {r[1]: r for r in rows}
    assert ops["Intlk16"][2] == "FB 1827"
    assert ops["Motor_Run"][2] == "I 0.0" and ops["Motor_Run"][3] == "BOOL"


def test_hw_from_backup_and_export(inv_out):
    inv, _ = inv_out
    # .s7h taraması okunur ama export'u olan station için Hardware sayfasına girmez
    assert any(r[3] == "6ES7 414-5HM06-0AB0" and r[4] == "V6.0" for r in inv.hw_scan)
    hw = inv.sheet("Hardware").rows
    assert any(r[0] == "AS01" and r[1] == "CPU" and r[2] == "6ES7 414-5HM06-0AB0" and r[3] == "CPU 414-5H PN/DP"
               and r[4] == "V6.0" and r[5] == 1 for r in hw)
    assert inv.sheet("Hardware").note == ""                              # Hardware: not yok
    assert "ham tarama" not in inv.sheet("Hardware").note                # export'u olmayan proje yok


def test_os_projects_one_row(inv_out):
    inv, _ = inv_out
    sh = inv.sheet("OS projeleri")
    assert sh.headers[:7] == ["OS", "Rol", "Yer", "Multiproject", "WinCC build", "Custom picture", "Son değişiklik"]
    rows = {(r[0], r[2]): r for r in sh.rows}
    assert rows[("OS_SRV1", "ES")][1] == "server" and rows[("OS_SRV1", "OS PC kopyası")][5] == 5
    assert rows[("OS_SRV1_StBy", "ES")][1] == "standby"
    assert rows[("OS_SRV1", "ES")][4] == "V07.03.20.04"


def test_outputs_and_xlsx(inv_out):
    inv, out = inv_out
    for n in ("envanter.xlsx", "envanter.html", "yapi_tanisi.txt"):
        assert (out / n).stat().st_size > 0
    with zipfile.ZipFile(out / "envanter.xlsx") as z:
        wb = z.read("xl/workbook.xml").decode("utf-8")
        assert 'name="Semboller"' not in wb and len([n for n in z.namelist() if n.startswith("xl/worksheets/")]) == len(inv.sheets)
    with zipfile.ZipFile(out / "semboller.xlsx") as z:
        assert 'name="Semboller"' in z.read("xl/workbook.xml").decode("utf-8")
        assert "Motor_Run" in z.read("xl/worksheets/sheet1.xml").decode()


def test_diagnostics_contain_no_customer_data(inv_out):
    _, out = inv_out
    diag = (out / "yapi_tanisi.txt").read_text(encoding="utf-8")
    assert "SYMLIST.DBF" in diag and "_SKZ:C24" in diag and "SUBBLK.DBF" in diag
    for secret in ("DEMO_MP", "AS01", "Intlk16", "Motor_Run", "ESKI_BACKUP", "Tank"):
        assert secret not in diag


def test_mask_path():
    assert mask_path("Musteri/Proje1/ombstx/offline/0000000A/SUBBLK.DBF") == "offline/<hex>/SUBBLK.DBF"
    assert mask_path("Musteri/Proje1/S7RESOFF.DBF") == "<klasör>/<klasör>/S7RESOFF.DBF"
    assert mask_path("Proje/hOmSave7/s7hstatx/HOBJECT1.DBF") == "hOmSave7/s7hstatx/HOBJECT1.DBF"


def test_cli_inventory(tmp_path):
    bk = build_demo_project(tmp_path)
    assert main([str(bk), "--inventory", "-o", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o" / "envanter.xlsx").exists() and not (tmp_path / "o" / "rapor.docx").exists()
