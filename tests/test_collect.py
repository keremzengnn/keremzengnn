"""Paketle (--collect): paket orijinal backup ile aynı analiz sonucunu vermeli, büyük dosyalar pakete girmemeli."""
import json
import shutil
import zipfile

from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.cli import main
from pcs7_analyzer.collect import MANIFEST, collect, needed
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import build_inventory
from pcs7_analyzer.report import render_json


def _comparable(an):
    d = json.loads(render_json(an))
    for k in ("source", "created", "warnings"):
        d.pop(k, None)
    d.get("discovery", {}).pop("root", None)
    d.get("discovery", {}).pop("warnings", None)
    return d


def test_needed_rules():
    assert needed("MP/AS01/ombstx/offline/00000001/SUBBLK.DBT", 400_000_000)
    assert needed("MP/AS01/hOmSave7/s7hstatx/x.s7h", 10)
    assert needed("MP/OS/wincproj/SRV1/SRV1.mcp", 10)
    assert needed("MP/OS/wincproj/SRV1/ScriptLib/Module1.bmo", 10)
    assert needed("MP/OS/wincproj/SRV1/SRV1.mdf", 10)                   # Tag Management bağlantıları (wincc_conn)
    assert needed("MP/OS/wincproj/SRV1/SRV1.mdf", 400 * 1024 * 1024)               # ana proje .mdf ≤ 512 MB (gerçek projede 367 MB)
    assert not needed("MP/OS/wincproj/SRV1/SRV1.mdf", 600 * 1024 * 1024)
    assert not needed("MP/OS/wincproj/SRV1/ArchiveManager/AlarmLogging/X_ALG_1.mdf", 30 * 1024 * 1024)  # segment
    assert not needed("MP/OS/wincproj/SRV1/GraCS/Tank.pdl", 10)
    assert not needed("MP/OS/wincproj/SRV1/TemplateControl.cfg", 10)
    assert needed("exports/AS01.cfg", 10)


def test_needed_netze_inputs():
    # NetPro nesne deposu (DP adresi): yalnız S7Netze altındaki S7NONFGX.tab / .lnk / .id, makul boyut
    for ext in ("tab", "lnk", "id"):
        assert needed(f"MP/Proj/S7Netze/S7NONFGX.{ext}", 2_000_000)
    assert not needed("MP/Proj/S7Netze/S7NONFGX.tab", 100_000_000)
    assert not needed("MP/Proj/Other/S7NONFGX.tab", 1000)


def test_needed_po_inputs():
    # PO okuma girdileri: Info.LicCount, WinCC TRANSFER.LOG (büyük/küçük harf duyarsız)
    assert needed("MP/OS/wincproj/SRV1/Info.LicCount", 100)
    assert needed("MP/OS/WINCPROJ/SRV1/info.liccount", 100)
    assert needed("MP/OS/wincproj/SRV1/TRANSFER.LOG", 100)
    assert not needed("MP/OS/wincproj/SRV1/Info.LicCount", 60_000_000_000)
    assert not needed("MP/Info.LicCount", 100)            # wincproj dışı: kural yok
    # OS compile TransferLog zip'i (≤ 50 MB) ve içindeki üyeler
    tl = "MP/OS/protocols/OS_Compiling/SRV1_TransferLog.zip"
    assert needed(tl, 10_000_000)
    assert needed(tl.replace("OS_Compiling", "os_compiling").upper(), 10_000_000)
    assert not needed(tl, 60_000_000)
    assert needed(f"{tl}!/TRANSFER.LOG", 1000)
    assert needed(f"{tl}!/Info.LicCount", 100)
    assert not needed("MP/OS/protocols/OS_Compiling/SRV1.log", 100)  # başka protokol dosyası: kural yok
    # MELDOM.DBF: genel DBF kuralı (≤ 50 MB) ile girer
    assert needed("MP/OS/MELDOM.DBF", 10_000)
    assert not needed("MP/OS/MELDOM.DBF", 60_000_000)


def test_package_gives_same_analysis(tmp_path):
    bk = build_demo_project(tmp_path / "d")
    # iç içe zip de olsun
    inner = tmp_path / "inner"
    shutil.copytree(bk / "DEMO_MP" / "AS02", inner / "AS02")
    shutil.make_archive(str(bk / "ESKI_AS02"), "zip", inner)
    z = tmp_path / "paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert 0 < st["included"] < st["files"] and not st["errors"]
    with zipfile.ZipFile(z) as zf:
        names = set(zf.namelist())
    assert MANIFEST in names
    assert not any(n.lower().endswith(".ldf") for n in names)
    with zipfile.ZipFile(z) as zf:       # PDL: sadece yapı prob'u için ilk 3 custom, ilk N KB (kesik)
        pdl = [i for i in zf.infolist() if i.filename.lower().endswith(".pdl")]
    assert len(pdl) <= 3 and all(i.file_size <= 256 * 1024 and not i.filename.rsplit("/", 1)[-1].startswith("@") for i in pdl)
    assert _comparable(analyze(bk)) == _comparable(analyze(z))
    inv_a, inv_b = build_inventory(bk), build_inventory(z)
    def rows(s):   # Mevcut durum 'Genel' (kaynak adı / dosya sayısı) ve uyarı sayısı paket ile farklı olabilir
        return [r for r in s.rows if r[0] != "Genel" and r[:2] != ["Not", "Uyarı"]] if s.name == "Mevcut durum" else s.rows
    sa = {s.name: rows(s) for s in inv_a.sheets if s.name not in ("Özet", "Uyarılar")}
    sb = {s.name: rows(s) for s in inv_b.sheets if s.name not in ("Özet", "Uyarılar")}
    assert sa == sb


def test_package_po_inputs_parity(tmp_path):
    """PO girdileri (LicCount, TRANSFER.LOG, TransferLog zip) pakete içerikle girer; analiz parity bozulmaz."""
    bk = build_demo_project(tmp_path / "d")
    wc = bk / "DEMO_MP" / "OS" / "wincproj" / "OS_SRV1"
    (wc / "Info.LicCount").write_bytes(b"LicCount=1\r\n")
    (wc / "TRANSFER.LOG").write_bytes(b"transfer ok\r\n" * 10)
    (wc / "Huge.bin").write_bytes(b"\0" * 200_000)                 # ilgisiz: pakete içerik girmez
    po = bk / "DEMO_MP" / "OS" / "protocols" / "OS_Compiling"
    po.mkdir(parents=True)
    inner = tmp_path / "po_inner"
    inner.mkdir()
    (inner / "TRANSFER.LOG").write_bytes(b"compile transfer\r\n")
    (inner / "Info.LicCount").write_bytes(b"LicCount=2\r\n")
    shutil.make_archive(str(po / "OS_SRV1_TransferLog"), "zip", inner)
    z = tmp_path / "po_paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert not st["errors"]
    with zipfile.ZipFile(z) as zf:
        names = set(zf.namelist())
        manifest = zf.read(MANIFEST).decode("utf-8")
    assert "DEMO_MP/OS/wincproj/OS_SRV1/Info.LicCount" in names
    assert "DEMO_MP/OS/wincproj/OS_SRV1/TRANSFER.LOG" in names
    assert "DEMO_MP/OS/protocols/OS_Compiling/OS_SRV1_TransferLog.zip" in names
    assert "DEMO_MP/OS/protocols/OS_Compiling/OS_SRV1_TransferLog.zip!/TRANSFER.LOG" in names
    assert "DEMO_MP/OS/wincproj/OS_SRV1/Huge.bin" not in names
    assert "Huge.bin,200000" in manifest.replace("\r", "")
    assert _comparable(analyze(bk)) == _comparable(analyze(z))


def test_cli_collect(tmp_path, capsys):
    bk = build_demo_project(tmp_path / "d")
    out = tmp_path / "o"
    assert main([str(bk), "--collect", "-o", str(out)]) == 0
    assert (out / f"{bk.name}_paket.zip").exists()


def test_needed_settings_om():
    assert needed("MP/OS/wincproj/SRV1/winccom/SETTINGS.OM", 300)
    assert not needed("MP/OS/wincproj/SRV1/winccom/SETTINGS.OM", 200_000)
    assert not needed("MP/OS/wincproj/SRV1/other/SETTINGS.OM", 300)


def test_needed_discovery_files():
    assert needed("MP/P1/s7extref/s7pltref.xml", 300)
    assert not needed("MP/P1/s7extref/s7pltref.xml", 20_000)
    assert needed("MP/P1/S7PPLOMX/layout", 130)
    assert needed("MP/P1/AMOBJS/AMDBase.dbn", 44)
    assert needed("MP/P1/AMOBJS/AMDBase.db", 14_000_000)           # PH veritabanı (≤ 64 MB)
    assert not needed("MP/P1/AMOBJS/AMDBase.db", 80_000_000)
    assert needed("MP/P1/XDBs/pcst_1.xdb", 500)
    assert not needed("MP/P1/XDBs/pcst_1.xdb", 9_000)
    assert needed("MP/P1/ES_GLOB/1/ENV/DOTS00.DAT", 20_000)
    assert needed("MP/P1/ES_LOC/2/ENV/DOTS01.IDX", 30_000)
    assert not needed("MP/P1/ES_GLOB/1/ENV/DOTS00.DAT", 300_000)
    assert not needed("MP/P1/ES_LOC/2/UNIT/DOTS00.DAT", 20_000)
    assert needed("MP/P1/ES_LOC/2/GEN/LOADPROT.LOG", 500_000)
    assert needed("MP/P1/ES_LOC/2/GEN/S7MODLOG.OUT", 1000)
    assert needed("MP/P1/ES_LOC/2/GEN/LOADREFS.LOG", 7_000_000)    # chart referans listesi ≤ 16 MB
    assert not needed("MP/P1/ES_LOC/2/GEN/LOADREFS.LOG", 20_000_000)
    assert not needed("MP/P1/ES_LOC/2/GEN/S7RDBACK.OUT", 2_000_000)
    assert not needed("MP/P1/ES_LOC/2/GEN/FB100.XML", 1000)


def test_deep_needed_off_by_default():
    assert not needed("MP/P1/ES_LOC/2/UNIT/DOTS00.DAT", 80_000_000)
    assert needed("MP/P1/hOmSave7/s7hstatx/HATTRME1.DBF", 120_000_000)       # HW tabloları boyut sınırsız
    assert needed("MP/P1/hOmSave7/x/HATTRME1.DBT", 120_000_000)


def test_deep_candidate():
    from pcs7_analyzer.collect import deep_candidate
    assert deep_candidate("MP/P1/ES_LOC/2/UNIT/DOTS00.DAT", 1)
    assert deep_candidate("MP/P1/ES_LOC/2/UNIT/X.RC2", 1)
    assert deep_candidate("MP/P1/ES_LOC/2/GEN/a.xml", 1000)
    assert not deep_candidate("MP/P1/ES_LOC/2/GEN/a.xml", 20_000_000)
    assert deep_candidate("MP/P1/ES_GLOB/1/x.bin", 1000)
    assert deep_candidate("MP/P1/s7cfc/a.bin", 5)
    assert not deep_candidate("MP/OS/wincproj/S/x.chf", 5)


def test_deep_collect(tmp_path):
    import csv
    import io
    import pcs7_analyzer.collect as c
    bk = build_demo_project(tmp_path / "d")
    proj = next(bk.rglob("*.s7p")).parent
    unit = proj / "ES_LOC" / "2" / "UNIT"
    unit.mkdir(parents=True)
    (unit / "DOTS00.DAT").write_bytes(b"x" * 1000)
    (unit / "DOTS01.DAT").write_bytes(b"y" * 3000)
    plain = tmp_path / "plain.zip"
    deepz = tmp_path / "deep.zip"
    collect(bk, plain)
    old = c.DEEP_BUDGET
    c.DEEP_BUDGET = 1500
    try:
        st = collect(bk, deepz, deep=True)
    finally:
        c.DEEP_BUDGET = old
    with zipfile.ZipFile(plain) as z:
        assert not any(n.endswith("DOTS00.DAT") for n in z.namelist())
    with zipfile.ZipFile(deepz) as z:
        names = z.namelist()
        assert any(n.endswith("DOTS00.DAT") for n in names)
        assert not any(n.endswith("DOTS01.DAT") for n in names)
        rows = list(csv.reader(io.StringIO(z.read(MANIFEST).decode())))
    notes = {r[0].rsplit("/", 1)[-1]: r[4] for r in rows[2:] if len(r) > 4 and r[4]}
    assert notes["DOTS00.DAT"] == "derin" and "bütçe" in notes["DOTS01.DAT"]
    assert st["deep_files"] == 1
