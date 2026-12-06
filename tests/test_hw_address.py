import json
import re
import zipfile
from dataclasses import asdict
from pathlib import Path

from _netze_fixture import write_netze
from pcs7_analyzer import hw_view
from pcs7_analyzer._dbfwriter import write_hw_tree_project
from pcs7_analyzer.collect import collect, needed
from pcs7_analyzer.parsers.hwtree import build_hw_tree
from pcs7_analyzer.source import FolderSource, open_source
from pcs7_analyzer.unknown import UnknownRecorder

IM_HEAD, IM_IF, DI = (2365085, 1), (2365086, 1), (1314826, 1)
GSD_HEAD, GSD_IF = (1314988, 5), (1315030, 6)
IP = "0A0B0C0D"
FORBIDDEN = re.compile(r"\bKANIT\b|ÇIKARIM|heuristic|belirsiz|varsayım", re.I)


def _hw(head, iface):
    return (head[0], head[1], iface[0], iface[1], 65, 0)


def _project(root: Path, *, gsd_node: bool = True, bad_gsd: bool = False) -> Path:
    proj = root / "Proj"
    write_hw_tree_project(proj)
    nodes = [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}, {"kind": "DP", "id": 11, "ref": 4, "ts": 1},
             {"kind": "ETH", "id": 30, "ref": 8, "ip": IP}]
    pages = {2: [(0, 0, 1331458, 500, 9, 0), _hw(IM_HEAD, IM_IF)],
             4: [_hw(IM_HEAD, DI)],                                  # DI32 (MODULN 4) = ikinci arayüz stand-in: adresi 1, seçilmez
             8: [(0, 0, 1331459, 600, 9, 0)]}
    if gsd_node:
        nodes.append({"kind": "DP", "id": 12, "ref": 6, "ts": 9})
        pages[6] = [_hw(GSD_HEAD, GSD_IF)]
    write_netze(proj, nodes, pages, bad_first={6} if bad_gsd else None)
    return proj


def _tree(root: Path):
    unk = UnknownRecorder()
    with FolderSource(root) as src:
        return build_hw_tree(src, unk), unk


def test_head_and_modules_get_slave_address(tmp_path):
    _project(tmp_path)
    nodes, _ = _tree(tmp_path)
    im = [n for n in nodes if n.subsys == "DP" and n.slave == 1]
    gsd = [n for n in nodes if n.subsys == "DP" and n.slave == 2]
    assert im and gsd
    assert {n.address for n in im} == {"7"} and {n.address for n in gsd} == {"9"}      # MODULN 4 arayüzünün adresi (1) seçilmedi
    assert all(n.address_conf == "high" and "S7NONFGX.tab" in n.address_src for n in im + gsd)
    assert all(n.address == "" for n in nodes if n.subsys == "central")


def test_unread_slave_stays_empty_and_confirm_item_follows(tmp_path):
    _project(tmp_path, bad_gsd=True)
    nodes, unk = _tree(tmp_path)
    assert {n.address for n in nodes if n.slave == 2} == {""}
    assert {n.address for n in nodes if n.slave == 1} == {"7"}
    ts = hw_view.tree_stations(nodes)
    assert hw_view.unread_dp_slaves(ts) == 1
    assert any("DP adreslerini HW Config" in c for c in hw_view.confirm_lines(ts))
    assert any(e.module == "netze" for e in unk.entries)


def test_all_read_drops_confirm_item(tmp_path):
    _project(tmp_path)
    nodes, _ = _tree(tmp_path)
    ts = hw_view.tree_stations(nodes)
    assert hw_view.unread_dp_slaves(ts) == 0
    assert not any("DP adreslerini" in c for c in hw_view.confirm_lines(ts))


def test_no_netze_keeps_old_behaviour(tmp_path):
    write_hw_tree_project(tmp_path / "Proj")
    nodes, _ = _tree(tmp_path)
    assert all(n.address == "" and n.address_conf == "" for n in nodes)
    assert any("DP adreslerini" in c for c in hw_view.confirm_lines(hw_view.tree_stations(nodes)))


def test_rows_have_dp_address_column_only_when_high(tmp_path):
    _project(tmp_path, bad_gsd=True)
    nodes, _ = _tree(tmp_path)
    rows = hw_view.hw_tree_rows(nodes)
    col = hw_view.HW_TREE_HEADERS.index("DP adresi")
    assert all(len(r) == len(hw_view.HW_TREE_HEADERS) for r in rows)
    assert {r[col] for r in rows if "slave 1" in str(r[6])} == {"7"}
    assert {r[col] for r in rows if "slave 2" in str(r[6])} == {"-"}
    assert {r[col] for r in rows if r[6] == "Merkezi"} == {"-"}


def test_no_ip_and_no_forbidden_in_outputs(tmp_path):
    _project(tmp_path)
    nodes, unk = _tree(tmp_path)
    text = json.dumps([asdict(n) for n in nodes], default=str) + json.dumps(hw_view.hw_tree_rows(nodes), default=str) \
        + "\n".join(hw_view.confirm_lines(hw_view.tree_stations(nodes))) + repr(unk.entries)
    assert IP not in text and "10.11.12.13" not in text
    assert not FORBIDDEN.search(text)


def test_zip_equals_folder(tmp_path):
    _project(tmp_path / "src")
    n1, _ = _tree(tmp_path / "src")
    z = tmp_path / "b.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in sorted((tmp_path / "src").rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(tmp_path / "src").as_posix())
    with open_source(z) as b:
        n2 = build_hw_tree(b, UnknownRecorder())
    assert [vars(n) for n in n1] == [vars(n) for n in n2]
    assert any(n.address == "7" for n in n2)


def test_package_equals_original(tmp_path):
    _project(tmp_path / "src")
    assert needed("P/S7Netze/S7NONFGX.tab", 1000) and needed("P/S7Netze/S7NONFGX.lnk", 1000) and needed("P/S7Netze/S7NONFGX.id", 8)
    assert not needed("P/S7Netze/S7NONFGX.tab", 90_000_000)
    assert not needed("P/Other/S7NONFGX.tab", 100)
    z = tmp_path / "paket.zip"
    st = collect(tmp_path / "src", z, log=lambda m: None)
    assert not st["errors"]
    n1, _ = _tree(tmp_path / "src")
    with open_source(z) as b:
        n2 = build_hw_tree(b, UnknownRecorder())
    assert [vars(n) for n in n1] == [vars(n) for n in n2]
    assert any(n.address == "9" for n in n2)
