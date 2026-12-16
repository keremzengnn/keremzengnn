"""PK-4: os_detail sonuçlarından OS_ önekli check'ler (sentetik OsDetail)."""
from __future__ import annotations

from collections import Counter
from types import SimpleNamespace as NS

from pcs7_analyzer import checks
from pcs7_analyzer.checks import NotChecked, get_check
from pcs7_analyzer.parsers.os_detail import FOUND, PARTIAL, FieldStatus, OsDetail

NEW = ["OS_PICTURE_TREE_PH", "OS_TIME_SYNC", "OS_CUSTOM_PDL_SCRIPT", "OS_LANG_MISMATCH", "OS_CONN_TYPES"]


def _os(name="OS1"):
    return NS(info=NS(name=name, path=f"P/wincproj/{name}", is_library=False), in_es=True, role="server")


def _an(*pairs):
    oss = [o for o, _d in pairs]
    return NS(os_projects=oss, os_details={o.info.path: d for o, d in pairs if d is not None})


def _run(cid, an):
    return get_check(cid).func(get_check(cid), an)


def test_new_checks_registered_last_with_actions():
    ids = [c.id for c in checks.CHECKS]
    assert ids[-len(NEW):] == NEW
    for cid in NEW:
        a, who = checks.action_for(cid)
        assert a and who
        assert get_check(cid).severity.value in ("Düşük", "Orta")


def test_no_os_projects_no_finding():
    for cid in NEW:
        assert _run(cid, NS(os_projects=[], os_details={})) == []


def test_unreadable_is_not_checked():
    o = _os()
    an = _an((o, OsDetail("OS1")))
    for cid in NEW:
        try:
            _run(cid, an)
        except NotChecked:
            continue
        raise AssertionError(cid)


def test_picture_tree_ph_difference():
    o = _os()
    d = OsDetail("OS1", picture_tree={"pictures": 10, "ph_picture_links": 7})
    d.sources["picture_tree"] = "P/wincproj/OS1/OS1.mdf"
    f = _run("OS_PICTURE_TREE_PH", _an((o, d)))
    assert len(f) == 1 and "10" in f[0].detail and "7" in f[0].detail and "P/wincproj/OS1/OS1.mdf" in f[0].sources
    d.picture_tree["ph_picture_links"] = 10
    assert _run("OS_PICTURE_TREE_PH", _an((o, d))) == []
    d.picture_tree["ph_picture_links"] = None
    try:
        _run("OS_PICTURE_TREE_PH", _an((o, d)))
        raise AssertionError
    except NotChecked:
        pass


def test_time_sync_states():
    o = _os()
    assert _run("OS_TIME_SYNC", _an((o, OsDetail("OS1", time_sync={"configured": True, "active": True}))) ) == []
    f = _run("OS_TIME_SYNC", _an((o, OsDetail("OS1", time_sync={"configured": False}))))
    assert len(f) == 1 and "kaydı yok" in f[0].detail
    f = _run("OS_TIME_SYNC", _an((o, OsDetail("OS1", time_sync={"configured": True, "active": False}))))
    assert len(f) == 1 and "devre dışı" in f[0].detail


def test_custom_pdl_script_requires_found_status():
    o = _os()
    d = OsDetail("OS1", embedded={"any": 3, "c": 2, "vbs": 1, "examined": 3})
    d.status["embedded"] = FieldStatus(PARTIAL, "C", "kısmen")
    try:
        _run("OS_CUSTOM_PDL_SCRIPT", _an((o, d)))
        raise AssertionError
    except NotChecked:
        pass
    d.status["embedded"] = FieldStatus(FOUND)
    f = _run("OS_CUSTOM_PDL_SCRIPT", _an((o, d)))
    assert len(f) == 1 and "3 picture" in f[0].detail
    d.embedded["any"] = 0
    assert _run("OS_CUSTOM_PDL_SCRIPT", _an((o, d))) == []


def test_lang_mismatch_and_conn_types():
    o = _os()
    d = OsDetail("OS1", languages=["de-DE", "en-US"], alarm_languages=["ENU"],
                 connections=Counter({"tcpip": 2, "named": 1}))
    f = _run("OS_LANG_MISMATCH", _an((o, d)))
    assert len(f) == 1 and "2 dil" in f[0].detail
    d.alarm_languages = ["DEU", "ENU"]
    assert _run("OS_LANG_MISMATCH", _an((o, d))) == []
    f = _run("OS_CONN_TYPES", _an((o, d)))
    assert len(f) == 1 and "2 TCP/IP" in f[0].detail
    d.connections = Counter({"named": 3})
    assert _run("OS_CONN_TYPES", _an((o, d))) == []


def test_no_uncertainty_language():
    o = _os()
    d = OsDetail("OS1", time_sync={"configured": False}, languages=["a", "b"], alarm_languages=["X"],
                 connections=Counter({"tcpip": 1}), picture_tree={"pictures": 2, "ph_picture_links": 1},
                 embedded={"any": 1, "c": 1, "vbs": 0})
    d.status["embedded"] = FieldStatus(FOUND)
    for cid in NEW:
        for f in _run(cid, _an((o, d))):
            low = f.detail.lower()
            assert not any(w in low for w in ("kanıt", "çıkarım", "heuristic", "belirsiz"))
