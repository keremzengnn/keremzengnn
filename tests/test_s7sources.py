"""S7 source container'ları (s7asrcom): S7CNTREF / S7CONTAI / S7LINKS. Tamamen UYDURMA sentetik DBF'ler."""
import datetime
from pathlib import Path

from pcs7_analyzer._dbfwriter import write_dbf
from pcs7_analyzer.parsers import s7sources as ss

CNTREF = [("ID", "N", 10), ("LASTID", "N", 10), ("NAME", "C", 24), ("CREATOR", "C", 8), ("CRDATE1", "N", 11), ("CRDATE2", "N", 11),
          ("COMMENT", "C", 16), ("PACKCNT", "N", 10), ("VERSION", "N", 5)]
CONTAI = [("ID", "N", 10), ("TYPE", "N", 10), ("NAME", "C", 24), ("CREATOR", "C", 8), ("CRDATE1", "N", 12), ("CRDATE2", "N", 12),
          ("COMMENT", "C", 16), ("FILENAME", "C", 16), ("VERSION", "N", 5)]
LINKS = [("SOT", "N", 10), ("SOI", "N", 10), ("TUT", "N", 10), ("TUI", "N", 10), ("TOT", "N", 10), ("TOI", "N", 10), ("RID", "N", 5)]

_BASE84 = datetime.datetime(1984, 1, 1)
_BASE1601 = datetime.datetime(1601, 1, 1)


def _ft(dt: datetime.datetime) -> tuple[int, int]:
    """FILETIME -> (CRDATE1 işaretli düşük 32 bit, CRDATE2 yüksek 32 bit) (gerçek dosyada düşük kısım negatif görülür)."""
    v = int((dt - _BASE1601).total_seconds() * 10_000_000)
    lo, hi = v & 0xFFFFFFFF, v >> 32
    return (lo - (1 << 32) if lo >= (1 << 31) else lo), hi


def _day_ms(dt: datetime.datetime) -> tuple[int, int]:
    d = dt - _BASE84
    return d.days, d.seconds * 1000


def _mk(proj: Path, containers, sources, *, break_links=False):
    """containers: [(id, ad)]; sources: {container id: [(src id, type, ad, dt)]}"""
    root = proj / "s7asrcom"
    root.mkdir(parents=True)
    t0 = datetime.datetime(2022, 6, 1, 8, 30, 0)
    rows = []
    for cid, nm in containers:
        d, ms = _day_ms(t0)
        rows.append({"ID": cid, "LASTID": 40, "NAME": nm, "CRDATE1": d, "CRDATE2": ms, "PACKCNT": 3, "VERSION": 1})
    write_dbf(root / "S7CNTREF.DBF", CNTREF, rows, memo=None)
    ext = {ss.TYPE_STL: "AWL", ss.TYPE_SCL: "SCL", ss.TYPE_INP: "INP"}
    for cid, _ in containers:
        d = root / f"{cid:08x}"
        d.mkdir()
        srcs, links = sources.get(cid, []), [{"SOT": 1122308, "SOI": cid, "TUT": 0, "TUI": 0, "TOT": 1327361, "TOI": cid, "RID": 99}]
        crow = []
        for sid, ty, nm, dt in srcs:
            lo, hi = _ft(dt)
            crow.append({"ID": sid, "TYPE": ty, "NAME": nm, "CRDATE1": lo, "CRDATE2": hi, "FILENAME": f"{sid:08x}.{ext[ty]}", "VERSION": 1})
            links += [{"SOT": 1122308, "SOI": cid, "TUT": 1122308, "TUI": cid, "TOT": ty, "TOI": sid, "RID": 80},
                      {"SOT": ty, "SOI": sid, "TUT": 0, "TUI": 0, "TOT": 1122308, "TOI": cid, "RID": 81}]
        if break_links and srcs:
            links = [x for x in links if x["RID"] != 81]
        write_dbf(d / "S7CONTAI.DBF", CONTAI, crow, memo=None)
        write_dbf(d / "S7LINKS.DBF", LINKS, links, memo=None)


T = datetime.datetime(2023, 11, 24, 14, 5, 9)


def test_parse_sources(tmp_path):
    _mk(tmp_path, [(1, "Sources"), (2, "Quellen")],
        {1: [(5, ss.TYPE_SCL, "SRC_A", T), (6, ss.TYPE_STL, "SRC_B", T), (7, ss.TYPE_INP, "CTRL", T)]})
    inv = ss.parse_sources(tmp_path)
    assert inv.error == "" and inv.problems == []
    assert inv.counts() == {"containers": 2, "sources": 3, "by_kind": {"SCL": 1, "STL": 1, "SCL compile control": 1}}
    c1, c2 = inv.containers
    assert (c1.folder, c1.name, c1.program_id, c1.created) == ("00000001", "Sources", 1, "2022-06-01 08:30:00")
    assert c2.name == "Quellen" and c2.sources == [] and c2.problems == []
    s = {x.name: x for x in c1.sources}
    assert s["SRC_A"].filename == "00000005.SCL" and s["SRC_A"].extension == ".SCL" and s["SRC_A"].kind == "SCL"
    assert s["SRC_A"].created.startswith("2023-11-24 14:05:0")
    assert s["SRC_B"].kind == "STL" and s["CTRL"].kind == "SCL compile control"
    assert c1.problems == []


def test_block_folder_hint(tmp_path):
    _mk(tmp_path, [(1, "Sources"), (0x0B, "Sources")], {})
    inv = ss.parse_sources(tmp_path)
    assert [inv.block_folder_hint(c, ["00000001", "00000002", "0000000A"]) for c in inv.containers] == ["00000001", None]


def test_link_count_mismatch_is_reported(tmp_path):
    _mk(tmp_path, [(1, "Sources")], {1: [(5, ss.TYPE_SCL, "A", T), (6, ss.TYPE_SCL, "B", T)]}, break_links=True)
    c = ss.parse_sources(tmp_path).containers[0]
    assert len(c.sources) == 2 and any("örtüşmüyor" in p for p in c.problems)


def test_missing_or_damaged_never_raises(tmp_path):
    assert ss.parse_sources(tmp_path / "yok").containers == []
    (tmp_path / "s7asrcom").mkdir()
    (tmp_path / "s7asrcom" / "S7CNTREF.DBF").write_bytes(b"\x00" * 10)
    inv = ss.parse_sources(tmp_path)
    assert inv.containers == [] and inv.error


def test_header_text_and_dates(tmp_path):
    t2 = datetime.datetime(2021, 3, 4, 9, 0, 0)
    _mk(tmp_path, [(1, "Sources"), (2, "Quellen")],
        {1: [(5, ss.TYPE_SCL, "SRC_A", T), (6, ss.TYPE_STL, "SRC_B", t2)]})
    inv = ss.parse_sources(tmp_path)
    c1, c2 = inv.containers
    assert c1.source_dates() == ("2021-03-04", "2023-11-24")
    assert c1.header_text == "Sources: 2 source (SCL 1 · STL 1), 2021-03-04 – 2023-11-24"
    assert c2.header_text == "Quellen: 0 source" and c2.source_dates() == ("", "")
    assert inv.newest_created() == "2023-11-24"
    s = {x.name: x for x in c1.sources}
    assert s["SRC_B"].header_text == "SRC_B (STL, .AWL, 2021-03-04)"
    assert ss.SourceInventory().newest_created() == ""


def test_container_folder_missing_in_package(tmp_path):
    _mk(tmp_path, [(1, "Sources")], {1: [(5, ss.TYPE_SCL, "A", T)]})
    import shutil
    shutil.rmtree(tmp_path / "s7asrcom" / "00000001")            # paket küçük dosyaları almamış olabilir
    inv = ss.parse_sources(tmp_path)
    assert inv.containers[0].sources == [] and inv.containers[0].problems == []
