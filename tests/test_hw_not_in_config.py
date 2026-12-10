"""Katalog bölümünde FW_VERSION olmayan modül (ör. IM 153-2): 'okunamadı' değil 'HW Config FW tutmaz'."""
from test_hwtree import _tree
from test_released_modules import _load

from pcs7_analyzer import hw_view


def test_fw_src_not_in_config(tmp_path):
    info, nodes, _ = _tree(tmp_path)
    cpu = next(n for n in nodes if n.mlfb == info["cpu_mlfb"])
    im = next(n for n in nodes if n.mlfb == info["im_mlfb"] and n.role == "head")
    assert cpu.fw and cpu.fw_src == "catalog"
    assert not im.fw and im.fw_src == "not_in_config"
    hw_view.NO_FW_IN_CONFIG.discard(info["im_mlfb"])
    hw_view.tree_items(nodes)
    assert info["im_mlfb"] in hw_view.NO_FW_IN_CONFIG


def test_status_and_summary_wording(tmp_path):
    rm = _load(tmp_path)
    mlfb = "6ES7414-5HM06-0AB0"                       # Released listesinde, FW'li giriş var
    hw_view.NO_FW_IN_CONFIG.discard(mlfb)
    assert hw_view.v10_status("CPU", mlfb, "", rm) == "Released listesinde (FW okunamadı)"
    hw_view.NO_FW_IN_CONFIG.add(mlfb)
    try:
        s = hw_view.v10_status("CPU", mlfb, "", rm)
        assert s == "Released listesinde (HW Config bu modül için FW tutmaz)"
        txt = hw_view.station_summary([["AS01", "CPU", mlfb, "CPU 414-5H", "-", 1, s]])["AS01"]
        assert "FW backup'tan okunamadı" not in txt and "firmware online kontrol edilmeli" in txt
        assert txt.startswith("Tüm modüller listede")
    finally:
        hw_view.NO_FW_IN_CONFIG.discard(mlfb)
