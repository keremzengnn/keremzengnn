"""WinCC bağlantıları: analyze_source + envanter sayfası + yapı prob'u + OS rolü (sentetik .mdf, müşteri verisi yok)."""
from pathlib import Path

from pcs7_analyzer.analyze import analyze_source
from pcs7_analyzer.inventory import build_inventory_source, write_outputs
from pcs7_analyzer.source import open_source
from test_wincc_conn import _conn, _mdf, _unit

IP = "192.0.2.77"


def _tree(root: Path, project_type: int | None = None) -> Path:
    d = root / "wincproj" / "OS1000"
    d.mkdir(parents=True)
    (d / "OS1000.mcp").write_bytes(b"V07.03.20.04")
    (d / "GraCS").mkdir()
    (d / "GraCS" / "a.pdl").write_bytes(b"x")
    units = [_unit(0, "Internal Tag"), _unit(2, "Industrial Ethernet"), _unit(9, "Named Connections")]
    conns = [_conn(1, 2, "A1", f"IP,{IP}"), _conn(2, 9, "A2", "NC,")]
    (d / "OS1000.mdf").write_bytes(_mdf(units, conns))
    if project_type is not None:
        (d / "winccom").mkdir()
        (d / "winccom" / "SETTINGS.OM").write_bytes(
            f"[Properties]\r\nProjectType={project_type}\r\n[SymbolicName]\r\nName=X\r\n".encode("latin1"))
    return root


def test_analyze_source_has_connections(tmp_path):
    _tree(tmp_path)
    with open_source(tmp_path) as src:
        an = analyze_source(src)
    got = {(c.os_project, c.name, c.kind) for c in an.wincc_conn}
    assert got == {("OS1000", "A1", "industrial_ethernet"), ("OS1000", "A2", "named")}
    assert IP not in repr(an.wincc_conn)


def test_inventory_sheet_and_probe(tmp_path):
    _tree(tmp_path)
    with open_source(tmp_path) as src:
        inv = build_inventory_source(src)
    sh = inv.sheet("WinCC bağlantıları")
    assert sh.headers == ["OS projesi", "Bağlantı", "Tür/Kanal"]
    assert sh.rows == [["OS1000", "A1", "Industrial Ethernet"], ["OS1000", "A2", "Named Connections"]]
    assert not sh.note
    assert "WinCC bağlantıları (.mdf)" in inv.diagnostics and "14 sütun" not in inv.diagnostics
    assert IP not in inv.diagnostics and "OS1000" not in inv.diagnostics and "A1" not in inv.diagnostics
    names = [s.name for s in inv.sheets]
    assert names.index("OS projeleri") < names.index("WinCC bağlantıları")
    out = tmp_path / "out"
    write_outputs(inv, out)
    assert (out / "yapi_tanisi.txt").exists()


def test_inventory_no_connections_no_sheet(tmp_path):
    d = tmp_path / "wincproj" / "OS1000"
    d.mkdir(parents=True)
    (d / "OS1000.mcp").write_bytes(b"V07.03.20.04")
    with open_source(tmp_path) as src:
        inv = build_inventory_source(src)
    assert not inv.has("WinCC bağlantıları")


def _role_of(inv, name):
    return next(role for o, role, _y in inv.os_rows if o.name == name)


def test_inventory_role_from_settings_om(tmp_path):
    _tree(tmp_path, project_type=3)                  # adı tanınmıyor ('?'), dosya client
    with open_source(tmp_path) as src:
        inv = build_inventory_source(src)
    assert _role_of(inv, "OS1000") == "client"
    assert not any(i.topic == "OS projeleri" and "OS1000" in i.action for i in inv.confirm)


def test_inventory_role_file_beats_name_and_no_file_keeps_name(tmp_path):
    root = _tree(tmp_path / "a", project_type=2)
    (root / "wincproj" / "OS1000").rename(root / "wincproj" / "OSC01")
    (root / "wincproj" / "OSC01" / "OS1000.mcp").rename(root / "wincproj" / "OSC01" / "OSC01.mcp")
    with open_source(root) as src:
        inv = build_inventory_source(src)
    assert _role_of(inv, "OSC01") == "server"        # adı client, dosya server
    # dosya yok: ad kuralı kalır (OS<n> -> client)
    _tree(tmp_path / "b")
    with open_source(tmp_path / "b") as src:
        inv2 = build_inventory_source(src)
    assert _role_of(inv2, "OS1000") == "client"
