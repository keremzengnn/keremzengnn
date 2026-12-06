"""Kullanıcı çıktısında backup / çıktı klasörünün mutlak yolu geçmez; Installed Software kaynağı yalnız dosya adı."""
import json

from pcs7_analyzer import index_page
from pcs7_analyzer.cli import leaf_name, run
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.parsers import installed_sw as isw

_FILES = ("index.html", "rapor.json", "envanter_ozet.json", "yol_haritasi.html", "yol_haritasi.md", "rapor.md", "rapor.html",
          "envanter.html")


def test_no_absolute_path_in_outputs(tmp_path):
    out = tmp_path / "o"
    src = build_demo_project(tmp_path / "d")
    run(src, out, log=lambda m: None)
    roots = {str(tmp_path), str(tmp_path).replace("\\", "/"), str(tmp_path).replace("/", "\\\\")}
    checked = 0
    for name in _FILES:
        p = out / name
        if not p.exists():
            continue
        checked += 1
        text = p.read_text(encoding="utf-8")
        assert not any(r in text for r in roots), name
    assert checked >= 4
    assert json.loads((out / "rapor.json").read_text(encoding="utf-8"))["source"] == src.name
    assert src.name in (out / "index.html").read_text(encoding="utf-8")


def test_inventory_mode_no_absolute_path(tmp_path):
    out = tmp_path / "o"
    run(build_demo_project(tmp_path / "d"), out, inventory=True, log=lambda m: None)
    for name in ("index.html", "envanter_ozet.json", "envanter.html"):
        p = out / name
        if p.exists():
            assert str(tmp_path) not in p.read_text(encoding="utf-8"), name


def test_index_source_leaf_only(tmp_path):
    (tmp_path / "rapor.json").write_text(json.dumps({"source": "C:\\Musteri\\PC1\\Backup_X", "created": "2026-01-01T10:00"}),
                                         encoding="utf-8")
    html = index_page.write_index(tmp_path).read_text(encoding="utf-8")
    assert "Backup_X" in html and "Musteri" not in html and "C:" not in html
    html = index_page.write_index(tmp_path, "/a/b/X.zip ↔ /c/d/Y.zip").read_text(encoding="utf-8")
    assert "X.zip ↔ Y.zip" in html and "/a/b" not in html


def test_leaf_name():
    assert leaf_name("C:\\a\\b\\Proj") == "Proj" and leaf_name("/x/y/z.zip") == "z.zip" and leaf_name("/x/y/") == "y"


def test_installed_sw_source_is_file_name_only():
    body = "Name;Version\nSIMATIC WinCC;V8.0\n".encode()
    sw = isw.parse_many([("MUSTERI_PC1/Backup/installedsftwexport.csv", body)])
    assert sw.source_file == "installedsftwexport.csv"
    assert list(sw.host_sources.values()) == ["installedsftwexport.csv"]
    assert "MUSTERI" not in json.dumps(sw.to_dict() if hasattr(sw, "to_dict") else sw.__dict__, default=str)
