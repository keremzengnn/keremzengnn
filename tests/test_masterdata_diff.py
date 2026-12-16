"""LIB_MASTERDATA_DIFF: master data library (.s7l) ile AS block klasörlerinin FB tipi / sürüm karşılaştırması."""
from types import SimpleNamespace as N

import pytest

import mock_customer as mc
from pcs7_analyzer.analyze import analyze, author_label, masterdata_diff
from pcs7_analyzer.checks import CHECKS, action_for, get_check
from pcs7_analyzer.readiness import classify_reason, findings_json
from pcs7_analyzer.roadmap import build_roadmap


def _folder(label, fbs, names=(), is_library=False, project="P"):
    """fbs: {FB no: (ad, author)}"""
    return N(as_label=label, counts={"FB": len(fbs)}, block_names=sorted({n for n, _ in fbs.values()} | set(names)),
             fb_library={nr: (n, "x", a) for nr, (n, a) in fbs.items()},
             info=N(is_library=is_library, owner_name=label, dbf=f"{label}/SUBBLK.DBF", project=project))


def _an(master, *as_folders):
    folders = ([master] if master is not None else []) + list(as_folders)
    return N(block_folders=folders, as_folders=[b for b in folders if not b.info.is_library])


def test_check_is_one_line_with_action():
    c = get_check("LIB_MASTERDATA_DIFF")
    assert c.implemented and c in CHECKS and sum(1 for x in CHECKS if x.id == "LIB_MASTERDATA_DIFF") == 1
    assert action_for("LIB_MASTERDATA_DIFF")[0] and action_for("LIB_MASTERDATA_DIFF")[1] == "Siemens"


def test_version_diff_and_apl_only_listed():
    master = _folder("MASTER", {1: ("MotL", "AdvLib91"), 2: ("VlvL", "AdvLib91"), 3: ("PIDConL", "AdvLib91")}, is_library=True)
    a1 = _folder("AS01", {1: ("MotL", "AdvLib81"), 2: ("VlvL", "AdvLib91"), 5: ("NewApl", "AdvLib91"),
                          6: ("MyFb", "BM"), 7: ("Gen", "ES_MAP"), 8: ("DrvX", "DRIVER91")})
    a2 = _folder("AS02", {1: ("MotL", "AdvLib91"), 2: ("VlvL", "AdvLib91")})
    d = {x.as_label: x for x in masterdata_diff(_an(master, a1, a2))}
    assert d["AS01"].version_diff == [("MotL", ["AdvLib91"], "AdvLib81")]
    assert sorted(n for n, _ in d["AS01"].as_only) == ["DrvX", "NewApl"]       # custom (BM) ve ES_MAP master data'da beklenmez
    assert d["AS01"].compared == 2 and d["AS01"].differs
    assert not d["AS02"].differs and d["AS02"].compared == 2
    assert author_label("AdvLib91") == "AdvLib91 (V9.1)" and author_label("BM") == "BM"


def test_non_fb_name_in_master_is_not_as_only():
    master = _folder("MASTER", {1: ("MotL", "AdvLib91")}, names=("CPU_RT",), is_library=True)
    a = _folder("AS01", {1: ("MotL", "AdvLib91"), 9: ("CPU_RT", "AdvLib91")})
    assert not masterdata_diff(_an(master, a))[0].differs


def test_no_master_or_no_as_gives_nothing():
    a = _folder("AS01", {1: ("MotL", "AdvLib91")})
    assert masterdata_diff(_an(None, a)) == []
    master = _folder("MASTER", {1: ("MotL", "AdvLib91")}, is_library=True)
    assert masterdata_diff(_an(master)) == []


def test_multiple_master_versions_union():
    m1 = _folder("LIB1", {1: ("MotL", "AdvLib91")}, is_library=True)
    m2 = _folder("LIB2", {1: ("MotL", "AdvLib81")}, is_library=True)
    a = _folder("AS01", {1: ("MotL", "AdvLib81")})
    an = N(block_folders=[m1, m2, a], as_folders=[a])
    assert not masterdata_diff(an)[0].differs


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("md_diff")
    with_lib = mc.Spec("D01_master_data", "V9.1", note="master data APL V9.1; AS01 V8.1, AS02 V9.1",
                       as_list=(mc.AsSpec("AS01", "h410", apl="V8.1"), mc.AsSpec("AS02", "h410", apl="V9.1")),
                       os=mc.OsSpec(servers=1), es=1, library=True)
    without = mc.Spec("D02_master_data_yok", "V9.1", as_list=(mc.AsSpec("AS01", "h410", apl="V8.1"),), os=mc.OsSpec(servers=1), es=1)
    out = {}
    for s in (with_lib, without):
        bk, _ = mc.build(root / s.name, s)
        out[s.name] = analyze(bk)
    return out


def test_mock_diff_lists_only_differing_as(runs):
    an = runs["D01_master_data"]
    fs = [f for f in an.findings if f.check_id == "LIB_MASTERDATA_DIFF"]
    assert [f.scope for f in fs] == ["AS01"] and fs[0].verified
    assert "AdvLib81 (V8.1)" in fs[0].detail and "AdvLib91 (V9.1)" in fs[0].detail and "PLANT_LIB" in fs[0].detail
    assert any(s.endswith("SUBBLK.DBF") for s in fs[0].sources)
    assert not any(c == "LIB_MASTERDATA_DIFF" for c, _ in an.not_checked)
    step = next(s for p in build_roadmap(an) if p.id == "P3" for s in p.steps if "Master data ↔ AS" in s.title)
    assert step.why == [fs[0].fid] and "LIB_MASTERDATA_DIFF" in step.checks


def test_missing_library_is_not_checked_class_a(runs):
    an = runs["D02_master_data_yok"]
    nc = dict(an.not_checked)
    assert "LIB_MASTERDATA_DIFF" in nc and "yok" in nc["LIB_MASTERDATA_DIFF"]
    assert not [f for f in an.findings if f.check_id == "LIB_MASTERDATA_DIFF"]
    assert classify_reason(nc["LIB_MASTERDATA_DIFF"]) == "A"
    row = next(r for r in findings_json(an) if r["check_id"] == "LIB_MASTERDATA_DIFF")
    assert row["reason_class"] == "A" and row["status"] == "VERİ YOK"
