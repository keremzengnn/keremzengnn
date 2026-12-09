"""yapi_tanisi: proje dosyalarındaki sürüm yazıları (PCS 7 sürümü için WinCC dışı kaynak arama)."""
from pcs7_analyzer.probes import version_probe
from pcs7_analyzer.source import open_source


def test_version_probe_finds_strings_and_skips_wincc(tmp_path):
    p = tmp_path / "MP" / "Proj"
    (p / "global").mkdir(parents=True)
    (p / "global" / "x.dat").write_bytes(b"\x00PCS 7 V9.0 SP3\x00 STEP 7 V5.6 SP2 Upd1\x00")
    (p / "s7cfc").mkdir()
    (p / "s7cfc" / "y.dbf").write_bytes("C\x00F\x00C\x00 \x00V\x009\x00.\x000\x00".encode("latin1"))   # UTF-16 benzeri
    w = p / "OS" / "wincproj" / "OS"
    w.mkdir(parents=True)
    (w / "OS.mcp").write_bytes(b"WinCC PCS 7 V9.1 SP2")                                   # WinCC projesi taranmaz
    with open_source(tmp_path) as src:
        lines = version_probe(src)
    text = "\n".join(lines)
    assert "PCS 7 V9.0 SP3: 1 dosya" in text and "STEP 7 V5.6 SP2 Upd1" in text and "CFC V9.0" in text
    assert "V9.1" not in text and "Proj" not in text                                     # yol maskeli
