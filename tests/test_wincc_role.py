from pcs7_analyzer.parsers.wincc_role import read_role

OS = "Proj/OS1/wincproj/OS1"
SET = OS + "/winccom/SETTINGS.OM"


def run(files, os_path=OS):
    entries = [(k, len(v)) for k, v in files.items()]
    return read_role(entries, os_path, lambda r: files[r])


def settings(pt=None, sym="", extra=""):
    s = "[Properties]\r\n"
    if pt is not None:
        s += f"ProjectType={pt}\r\n"
    s += "[SymbolicName]\r\n" + sym + extra
    return s.encode("latin1")


def test_types():
    for pt, role in ((1, "single"), (2, "server"), (3, "client")):
        r = run({SET: settings(pt, "Name=XYZ\r\n")})
        assert r.role == role and r.project_type == pt and r.confidence == "high"
        assert r.symbolic_name_present


def test_server_not_compiled():
    r = run({SET: settings(2, "Permanent=VOLATILE\r\n")})
    assert r.role == "server" and not r.configured
    r = run({SET: settings(2)})
    assert not r.configured and not r.symbolic_name_present


def test_server_compiled_with_own_package():
    r = run({SET: settings(2), OS + "/PC1/Packages/a.pck": b"x"})
    assert r.configured and r.own_packages == 1


def test_no_type_own_package():
    r = run({OS + "/PC1/Packages/x.pck": b"x"})
    assert (r.role, r.confidence, r.project_type) == ("server", "low", None)


def test_no_type_import_only():
    r = run({OS + "/Packages/x.pck": b"x"})
    assert (r.role, r.confidence, r.imported_packages) == ("client", "low", 1)


def test_nothing():
    assert run({OS + "/foo.txt": b"x"}).role == "?"


def test_import_does_not_make_client():
    r = run({SET: settings(2, "N=1\r\n"), OS + "/Packages/x.pck": b"x"})
    assert r.role == "server" and r.imported_packages == 1 and r.configured


def test_garbage_and_case():
    assert run({SET: b"\xff\x00\xfe garbage \x80"}).role == "?"
    assert run({SET: b""}).role == "?"
    big = b"[Properties]\r\nProjectType=3\r\n" + b"a" * (70 * 1024)
    assert run({SET: big}).role == "?"
    low = OS.lower() + "/winccom/settings.om"
    r = run({low: b"[PROPERTIES]\r\nprojecttype=3\r\n"})
    assert r.role == "client"
    assert run({SET: settings("x")}).project_type is None


def test_reader_exception():
    def boom(rel):
        raise OSError("x")
    r = read_role([(SET, 10)], OS, boom)
    assert r.role == "?"
