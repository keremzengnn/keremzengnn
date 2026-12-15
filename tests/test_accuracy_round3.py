"""Doğruluk turu 3: 'bilinmiyor' 'uyumlu / yok / kullanılmıyor' sayılmaz (FW, kapsam, multi-instance, PDM, Logic Matrix)."""
from types import SimpleNamespace as NS

from pcs7_analyzer import checks
from pcs7_analyzer.analyze import HwMatch, _lm_status
from pcs7_analyzer.model import Confidence, Severity
from pcs7_analyzer.readiness import folder_read_gaps
from pcs7_analyzer.released_modules import MatchStatus, ReleasedEntry, ReleasedModules
from pcs7_analyzer.report import _released_all_ok


def _rm():
    return ReleasedModules([
        ReleasedEntry("6ES7 153-2BA02-0XB0", "V6.x", "released", ""),
        ReleasedEntry("6ES7 321-1BL00-0AA0", "", "released", ""),
    ])


def test_match_fw_unknown_not_listed():
    rm = _rm()
    assert rm.match("6ES7 153-2BA02-0XB0", "").status is MatchStatus.LISTED_FW_UNKNOWN
    assert rm.match("6ES7 153-2BA02-0XB0", "V6.0").status is MatchStatus.LISTED
    assert rm.match("6ES7 153-2BA02-0XB0", "V3.0").status is MatchStatus.LISTED_FW_DIFFERS
    # listede FW kısıtsız satır varsa FW'siz de listede
    assert rm.match("6ES7 321-1BL00-0AA0", "").status is MatchStatus.LISTED
    assert rm.match("6ES7 999-0AA00-0AA0", "").status is MatchStatus.NOT_FOUND


def _an_hw(matches):
    st = NS(name="AS01", project="P", inventory={"x": 1}, cpus=[1], hw_unread=False)
    return NS(stations=[st], hw_matches=matches, released_list="x.csv", findings=[])


def test_hw_released_fw_unknown_separate_low_finding():
    m = HwMatch("6ES7 153-2BA02-0XB0", "", 3, ["AS01"], MatchStatus.LISTED_FW_UNKNOWN.value, fw_status="FW okunamadı")
    an = _an_hw([m])
    fs = checks.hw_released(checks.get_check("HW_RELEASED"), an)
    assert len(fs) == 1
    f = fs[0]
    assert f.severity is Severity.LOW and f.confidence is Confidence.LOW
    assert "firmware'i okunamadı" in f.detail and "bulunamadı" not in f.detail
    assert "HW Config'ten teyit" in f.confirm_action


def test_released_all_ok_not_claimed_with_fw_unknown():
    m = HwMatch("6ES7 153-2BA02-0XB0", "", 3, ["AS01"], MatchStatus.LISTED_FW_UNKNOWN.value)
    txt = _released_all_ok(_an_hw([m]), "V10.0 SP2")
    assert not txt.startswith("Tüm modüller")
    assert "FW'si okunan" in txt and "3 modülün FW'si okunamadı" in txt
    ok = HwMatch("6ES7 321-1BL00-0AA0", "", 1, ["AS01"], MatchStatus.LISTED.value)
    assert _released_all_ok(_an_hw([ok]), "V10.0 SP2").startswith("Tüm modüller")


def _folder(**kw):
    d = dict(info=NS(is_empty=False), error="", memo_available=True, truncated_records=0, dbt_missing_in_package=False)
    d.update(kw)
    return NS(**d)


def test_folder_read_gaps():
    ok, nodbt, trunc, empty = _folder(), _folder(memo_available=False), _folder(truncated_records=2), _folder(info=NS(is_empty=True), memo_available=False)
    assert folder_read_gaps(NS(as_folders=[ok, empty])) == (0, 1)
    assert folder_read_gaps(NS(as_folders=[ok, nodbt, trunc])) == (2, 3)


def _blk(noif):
    return NS(memo_available=True, truncated_records=0, custom_blocks=[NS(number=5, name="X", instances=0)],
              unused_library_fbs=[], as_label="AS01", info=NS(dbf="a/SUBBLK.DBF"), fb_no_interface=noif)


def test_blk_unused_soft_when_interface_missing():
    c = checks.get_check("BLK_UNUSED")
    assert "Kullanılmayan" not in c.topic
    strong = checks.blk_unused(c, NS(as_folders=[_blk(0)]))
    assert len(strong) == 1 and strong[0].confidence is Confidence.HIGH
    soft = checks.blk_unused(c, NS(as_folders=[_blk(4)]))
    assert len(soft) == 1 and soft[0].confidence is Confidence.LOW
    assert "kullanılmıyor" not in soft[0].detail and "doğrulanamadı" in soft[0].detail
    assert soft[0].confirm_action


def _os(name, role):
    return NS(role=role, info=NS(name=name, is_library=False))


def test_lm_status_needs_full_export_coverage():
    b = NS(fb_by_name={"LM_Matrix": 1}, features=["Logic Matrix"], fb_instances_eff={}, fb_instances={},
           libraries={}, as_label="AS01")
    an = NS(wincc={"OS_SRV1": NS(lm_refs=0)}, block_folders=[b], lm_status={},
            os_projects=[_os("OS_SRV1", "server"), _os("OS_SRV2", "server"), _os("OSC1", "client")])
    _lm_status(an)
    assert not an.lm_status["AS01"]["status"].startswith("kurulu, kullanılmıyor")
    an2 = NS(wincc={"OS_SRV1": NS(lm_refs=0), "OS_SRV2": NS(lm_refs=0)}, block_folders=[b], lm_status={},
             os_projects=an.os_projects)
    _lm_status(an2)
    assert an2.lm_status["AS01"]["status"].startswith("kurulu, kullanılmıyor")


def test_fb_without_interface_counts_only_non_siemens():
    from pcs7_analyzer.analyze import fb_without_interface
    from pcs7_analyzer.parsers.subblk import BlockHeader
    apl = BlockHeader("FB", 100, "OPAN", "OpAnL", "1.0", "AdvLib91", "00003")
    cus = BlockHeader("FB", 200, "BM", "MY_FB", "1.0", "BM", "00003")
    bf = NS(blocks=[apl], interface_fbs=set(), protected=set())
    assert fb_without_interface(bf) == 0                      # Siemens library FB interface'siz: eski güvenli davranış
    bf = NS(blocks=[apl, cus], interface_fbs=set(), protected=set())
    assert fb_without_interface(bf) == 1                      # custom FB interface'siz -> yumuşak mod
    bf = NS(blocks=[apl, cus], interface_fbs={200}, protected=set())
    assert fb_without_interface(bf) == 0
