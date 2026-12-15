"""chart_probe log şekli + ph_probe s7extref / AMDBase.dbn: sentetik fixture, müşteri adı / yol sızıntı testi."""
from pcs7_analyzer.probes import chart_probe, ph_probe, shape_of
from pcs7_analyzer.source import FolderSource

SECRET = ["GIZLIMUSTERI", "SecretPlant", "KazanDairesi", "Hat77Pompa", "ACME_Corp"]


def test_shape_of_masks_names():
    s = shape_of(r"@SecretPlant\KazanDairesi\Hat77Pompa : FB1990 = 12.5; (x)")
    assert s == r"@A\A\A9A : A9 = 9.9; (A)"
    assert len(shape_of("a" * 10 + "/" + ("b1" * 200))) <= 121


def _gen(tmp_path):
    g = tmp_path / "Proj" / "ES_LOC" / "1" / "GEN"
    g.mkdir(parents=True)
    lines = [r"@SecretPlant\KazanDairesi\Hat77Pompa  FB100 loaded", "", "-----",
             r"@GIZLIMUSTERI\ACME_Corp  FC12 ok", "Load reference 12 of 99"] * 4
    (g / "LOADREFS.LOG").write_bytes("\r\n".join(lines).encode("latin1"))
    (g / "LOADPROT.LOG").write_bytes(b"GIZLIMUSTERI started 2020-01-01\n" * 10)
    (g / "S7RDBACK.OUT").write_bytes(b"")
    return g


def test_chart_probe_log_shapes(tmp_path):
    _gen(tmp_path)
    with FolderSource(tmp_path) as src:
        text = "\n".join(chart_probe(src))
    assert "LOADREFS.LOG" in text and "satır 1:" in text and "satır başı kalıpları" in text
    assert "ayraç sayısı dağılımı" in text and "2×4" in text and "1×4" in text
    assert "@A\\A\\A9A A9 A" in text
    for s in SECRET:
        assert s not in text


def test_chart_probe_log_big_file_and_errors(tmp_path):
    g = _gen(tmp_path)
    (g / "LOADREFS.LOG").write_bytes((b"Secret abc 123\n" * 500_000))   # > 5 MB
    with FolderSource(tmp_path) as src:
        text = "\n".join(chart_probe(src))
    assert "ilk 5 MB ile sınırlı 1 dosya" in text and "Secret" not in text


def test_ph_probe_xml_and_dbn(tmp_path):
    a = tmp_path / "Proj" / "s7extref"
    a.mkdir(parents=True)
    (a / "MusteriAdi.xml").write_text(
        '<?xml version="1.0"?><Root id="GIZLIMUSTERI"><Item name="SecretPlant" n="42"/>'
        '<Item name="KazanDairesi" n="7"/><Other/></Root>')
    (a / "bad.xml").write_bytes(b"\xff\x00<<<")
    m = tmp_path / "Proj" / "AMObjs"
    m.mkdir()
    (m / "AMDBase.dbn").write_bytes(b"\x01\x02\x03\x04" + b"ACME_Corp" + b"\x00" * 31)
    with FolderSource(tmp_path) as src:
        text = "\n".join(ph_probe(src))
    assert "Item×2" in text and "name×2" in text and "n×2" in text and "<Item> öznitelikleri" in text
    assert "yazdırılabilir ASCII var" in text and "9" in text and "xx" in text
    for s in SECRET + ["MusteriAdi", "ACME"]:
        assert s not in text
    assert "41434d45" not in text
