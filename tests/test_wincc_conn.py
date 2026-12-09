"""WinCC bağlantıları (.mdf Tag Management): sentetik sayfa yapısı; gerçek müşteri verisi yok."""
import struct
from types import SimpleNamespace

from pcs7_analyzer.parsers.wincc_conn import parse_mdf, read_wincc_connections, summarize
from pcs7_analyzer.unknown import UnknownRecorder


def _row(nc: int, fixed: bytes, vars_: list[str]) -> bytes:
    nb = (nc + 7) // 8
    fe = 4 + len(fixed)
    vdata = [v.encode("utf-16-le") for v in vars_]
    head = struct.pack("<BBH", 0x30, 0, fe) + fixed + struct.pack("<H", nc) + bytes(nb) + struct.pack("<H", len(vars_))
    start = len(head) + 2 * len(vars_)
    ends, pos = [], start
    for v in vdata:
        pos += len(v)
        ends.append(pos)
    return head + struct.pack("<%dH" % len(ends), *ends) + b"".join(vdata)


def _page(rows: list[bytes]) -> bytes:
    pg = bytearray(8192)
    pg[1] = 1
    struct.pack_into("<H", pg, 22, len(rows))
    off = 96
    for i, r in enumerate(rows):
        pg[off:off + len(r)] = r
        struct.pack_into("<H", pg, 8190 - 2 * i, off)
        off += len(r)
    return bytes(pg)


def _unit(uid: int, name: str) -> bytes:
    return _row(8, struct.pack("<hh", uid, 0) + bytes(14), [name])


def _conn(cid: int, fk: int, name: str, param: str, nc: int = 12) -> bytes:
    return _row(nc, struct.pack("<hhhh", cid, 0, 2, fk) + bytes(24), [name, param])


def _mdf(units, conns) -> bytes:
    return bytes(8192 * 2) + _page(units) + _page(conns)


def test_parse_mapping_and_unresolved():
    units = [_unit(0, "Internal Tag"), _unit(120, "PROFIBUS"), _unit(121, "Industrial Ethernet"),
             _unit(123, "TCP/IP"), _unit(126, "Named Connections")]
    conns = [_conn(0, 0, "Internal tags", ""), _conn(5, 126, "AS1_SRV", "NC,x"), _conn(6, 123, "S7$AS2", "IP,10.0.0.1"),
             _conn(7, 128, "Zzz", "q")]
    rows, ok = parse_mdf(_mdf(units, conns))
    assert ok
    assert dict(rows) == {"AS1_SRV": "Named Connections", "S7$AS2": "TCP/IP", "Zzz": "kanal birimi çözülemedi"}


def test_parse_14_columns_and_no_tables():
    rows, ok = parse_mdf(_mdf([_unit(0, "Internal Tag"), _unit(6, "TCP/IP")], [_conn(2, 6, "C1", "IP,1", nc=14)]))
    assert ok and rows == [("C1", "TCP/IP")]
    assert parse_mdf(bytes(8192 * 3)) == ([], False)


def _src(files: dict[str, bytes]):
    ents = [SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d)) for r, d in files.items()]
    return SimpleNamespace(entries=ents, read_bytes=lambda rel: files[rel])


def test_read_connections_summary_no_params(tmp_path):
    data = _mdf([_unit(0, "Internal Tag"), _unit(2, "Industrial Ethernet"), _unit(9, "Named Connections"), _unit(11, "OPC Groups")],
                [_conn(1, 2, "A1", "IP,192.0.2.1"), _conn(2, 9, "A2", "NC,"), _conn(3, 9, "A3", "NC,"), _conn(4, 11, "O1", "x")])
    src = _src({"OS1/wincproj/P/P.mdf": data, "OS1/wincproj/P/P.mcp": b"x", "OS2/wincproj/Q/Q.mdf": bytes(8192 * 4)})
    unk = UnknownRecorder()
    res = read_wincc_connections(src, unk, ["OS1", "OS2"])
    assert {(c.os_project, c.name, c.kind) for c in res} == {
        ("OS1", "A1", "industrial_ethernet"), ("OS1", "A2", "named"), ("OS1", "A3", "named"), ("OS1", "O1", "opc")}
    s = summarize(res)["OS1"]
    assert (s["named"], s["industrial_ethernet"], s["opc"]) == (2, 1, 1)
    assert all("192.0.2" not in str(c) for c in res)
    big = read_wincc_connections(src, unk, ["OS1"], max_mdf=100)
    assert big == [] and unk.entries


def test_archive_manager_segments_skipped_silently():
    big = bytes(8192 * 4)
    src = _src({"OS1/wincproj/P/ArchiveManager/TagLogging1/seg.mdf": big, "OS1/wincproj/P/ArchiveManager/ALG/a.mdf": big})
    unk = UnknownRecorder()
    assert read_wincc_connections(src, unk, ["OS1"], max_mdf=100) == [] and not unk.entries


def test_report_rows_and_stage_isolation():
    from pcs7_analyzer.analyze import Analysis, _analyze_wincc_conn
    from pcs7_analyzer.parsers.wincc_conn import WinccConn
    from pcs7_analyzer.report import wincc_conn_rows
    an = SimpleNamespace(wincc_conn=[WinccConn("OS1", "A2", "named", "Named Connections", "x.mdf"),
                                     WinccConn("OS1", "A1", "industrial_ethernet", "TCP/IP", "x.mdf")])
    rows = wincc_conn_rows(an)
    assert rows == [["OS1", "Named 1 · Industrial Ethernet 1", "A1, A2"]]
    assert wincc_conn_rows(SimpleNamespace(wincc_conn=[])) == []
    an2 = Analysis(source="s", target="t", tool_version="0", created="", discovery=None, manual=None)
    assert an2.wincc_conn == []


def test_collect_needs_mdf():
    from pcs7_analyzer.collect import needed
    assert needed("OS/wincproj/P/P.mdf", 1000)
    assert not needed("OS/wincproj/P/P.mdf", 300 * 1024 * 1024)
