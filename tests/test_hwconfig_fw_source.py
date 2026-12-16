"""s7h komşu dize FW çapraz kontrolü (dahili işaret; n.fw / n.fw_src / eşleşme değişmez)."""
from dataclasses import asdict

from pcs7_analyzer._dbfwriter import write_hw_tree_project
from pcs7_analyzer.parsers.hwtree import HwNode, build_hw_tree, mark_fw_source
from pcs7_analyzer.source import FolderSource


def _s7h(root, info, fw_cpu, fw_im=""):
    d = root / "Proj" / "hOmSave7" / "s7hstatx"
    d.mkdir(parents=True, exist_ok=True)
    blob = b"\x00" + info["cpu_mlfb"].encode() + b"\x00" + fw_cpu.encode() + b"\x00"
    if fw_im:
        blob += info["im_mlfb"].encode() + b"\x00" + fw_im.encode() + b"\x00"
    (d / "7.s7h").write_bytes(blob)


def _nodes(root):
    with FolderSource(root) as src:
        return build_hw_tree(src)


def test_fw_confirmed_conflict_and_s7h_only(tmp_path):
    info = write_hw_tree_project(tmp_path / "Proj")
    base = {(n.rack, n.slot, n.mlfb): (n.fw, n.fw_src) for n in _nodes(tmp_path)}
    _s7h(tmp_path, info, info["cpu_fw"], "V7.7")           # CPU FW tutuyor; IM'in hwtree FW'si yok -> yalnız s7h
    nodes = _nodes(tmp_path)
    cpu = [n for n in nodes if n.mlfb == info["cpu_mlfb"]]
    assert cpu and all(n.fw_confirmed and n.fw_source == "hwtree+s7h" and not n.fw_conflict for n in cpu)
    im = [n for n in nodes if n.mlfb == info["im_mlfb"] and not n.fw]
    assert im and all(n.fw_source == "s7h komşu dize" and n.fw_s7h == "V7.7" and not n.fw_confirmed for n in im)
    assert {(n.rack, n.slot, n.mlfb): (n.fw, n.fw_src) for n in nodes} == base      # eşleşme girdisi değişmedi

    _s7h(tmp_path, info, "V1.0")                            # çelişki
    cpu = [n for n in _nodes(tmp_path) if n.mlfb == info["cpu_mlfb"]]
    assert all(not n.fw_confirmed and "V1.0" in n.fw_conflict and n.fw_source == "hwtree" for n in cpu)


def test_fw_extra_s7h_value_still_confirmed(tmp_path):
    n = HwNode(project="p", station="s", station_type="", subsys="central", address="", rack=0, slot=1, subslot=None, objtyp=1,
               family="", mlfb="6ES7 1", mlfb_src="", fw="V6.0", fw_src="catalog", gsd="", confidence="high", source="")
    mark_fw_source(n, {"V6.0", "V5.0"})                     # fazla değer: hwtree FW'si kümede -> doğrulandı
    assert n.fw_confirmed and n.fw_source == "hwtree+s7h" and n.fw == "V6.0"
    mark_fw_source(n, {"V5.0", "V7.0"})
    assert not n.fw_confirmed and n.fw_conflict == "hwtree V6.0 / s7h V5.0/V7.0"
    mark_fw_source(n, set())
    assert n.fw_source == "hwtree" and not n.fw_conflict


def test_fw_markers_not_in_asdict(tmp_path):
    info = write_hw_tree_project(tmp_path / "Proj")
    _s7h(tmp_path, info, info["cpu_fw"])
    n = _nodes(tmp_path)[0]
    assert not {"fw_source", "fw_confirmed", "fw_conflict", "fw_s7h"} & set(asdict(n))
