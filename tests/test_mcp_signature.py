"""Gerçek projede STEP 7 projesinin 'u7' klasöründe Access (Jet) ve SQLite '.mcp' dosyaları vardı: WinCC projesi değil."""
from pcs7_analyzer.discovery import discover


def test_jet_and_sqlite_mcp_are_not_os_projects(tmp_path):
    p = tmp_path / "MP" / "P1"
    (p / "u7").mkdir(parents=True)
    (p / "P1.s7p").write_bytes(b"x")
    (p / "u7" / "project.mcp").write_bytes(b"\x00\x01\x00\x00Standard Jet DB" + b"\x00" * 64)
    q = tmp_path / "MP" / "P2"
    (q / "u7").mkdir(parents=True)
    (q / "P2.s7p").write_bytes(b"x")
    (q / "u7" / "Project.mcp").write_bytes(b"SQLite format 3\x00" + b"\x00" * 64)
    w = tmp_path / "MP" / "OSP" / "wincproj" / "OS"
    w.mkdir(parents=True)
    (w / "OS.mcp").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64)
    d = discover(tmp_path)
    assert [o.path.rsplit("/", 1)[-1] for o in d.os_projects] == ["OS"]
