"""IM_DRV kontrolü instance'a bağlı (sentetik, müşteri verisi yok)."""
from types import SimpleNamespace as NS

from pcs7_analyzer.checks import get_check, im_drv


def _an(names, fb_by_name, inst, memo=True):
    b = NS(as_label="AS01", block_names=names, fb_by_name=fb_by_name, fb_instances=inst, fb_instances_eff=inst,
           memo_available=memo, info=NS(dbf="x/SUBBLK.DBF"))
    return NS(as_folders=[b])


def _run(an):
    return im_drv(get_check("IM_DRV"), an)


def test_fb_without_instance_no_finding():
    assert _run(_an(["IM_DRV"], {"IM_DRV": 1234}, {})) == []


def test_fb_with_instance_finding_and_confirm():
    out = _run(_an(["IM_DRV"], {"IM_DRV": 1234}, {1234: 3}))
    assert len(out) == 1
    assert "3 instance" in out[0].detail
    assert "system chart" in out[0].confirm_action
    assert "?" not in out[0].confirm_action


def test_memo_unavailable_keeps_finding():
    assert len(_run(_an(["IM_DRV"], {"IM_DRV": 1234}, {}, memo=False))) == 1


def test_no_im_drv_no_finding():
    assert _run(_an(["FB10"], {}, {})) == []
