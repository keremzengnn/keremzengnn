"""Geliştirici B düzeltmeleri: author kalıpları, LIB_STD_LIB author tabanlı, os_limits single, library projesi toplamları,
teyit maddesi birleştirme, araç içi ifadelerin temizlenmesi (sentetik; müşteri verisi yok)."""
from collections import Counter
from types import SimpleNamespace as NS

from pcs7_analyzer import report
from pcs7_analyzer.checks import get_check, std_lib_name_hits
from pcs7_analyzer.confirm import ConfirmItem
from pcs7_analyzer.parsers.subblk import classify_author


def run(cid, an):
    c = get_check(cid)
    return c.func(c, an)


def test_driver6x_is_v6_library_not_basis():
    assert classify_author("DRIVER60") == "PCS 7 Library V6.x"
    assert classify_author("DRIVER81") == "Basis Library"
    assert classify_author("DRIVR100") == "Basis Library"
    assert classify_author("COMM60") == "PCS 7 Library V6.x"


def _bf(**kw):
    d = dict(unused_library_fbs=[], custom_blocks=[], block_names=[], fb_library={})
    d.update(kw)
    return NS(**d)


def test_std_lib_is_author_based():
    # TECHN71 (PCS 7 Library V7.1) -> std-lib sayılmaz; author'suz / SIMATIC author'lu sayılır; integratör MOTOR sayılmaz
    b = _bf(block_names=["DIG_MON", "MOTOR", "VALVE", "RATIO_P"],
            fb_library={1: ("DIG_MON", "PCS 7 Library V7.1", "TECHN71"), 2: ("MOTOR", "custom", "BM"),
                        3: ("VALVE", "SIMATIC", "SIMATIC"), 4: ("RATIO_P", "custom/unknown", "")})
    assert std_lib_name_hits(b) == ["RATIO_P", "VALVE"]
    only_v71 = _bf(block_names=["DIG_MON"], fb_library={1: ("DIG_MON", "PCS 7 Library V7.1", "TECHN71")})
    assert std_lib_name_hits(only_v71) == []


def test_unused_library_fb_format_matches():
    b = _bf(unused_library_fbs=["FB12 MOTOR (SIMATIC)"], fb_library={12: ("MOTOR", "SIMATIC", "SIMATIC")})
    assert std_lib_name_hits(b) == ["MOTOR"]


def _osp(name, role, license_role=""):
    return NS(role=role, role_note="", in_es=True, license_role=license_role,
              info=NS(name=name, path=f"{name}/wincproj/{name}", is_library=False, project="P1"))


def test_os_limits_single_uses_lic_role():
    po = NS(os_po_by_project={"SS/wincproj/SS": (8501, 0), "S2/wincproj/S2": (8501, 0)}, as_po_by_project={})
    an = NS(os_projects=[_osp("SS", "server", "single"), _osp("S2", "server")], po=po)
    txt = " ".join(f.detail for f in run("OS_LIMITS", an))
    assert "SS" in txt and "single station" in txt          # single 8.500 limiti
    assert "S2" not in txt                                   # server limiti 12.000


def test_single_projects_not_counted_as_servers():
    oss = [_osp(f"S{i}", "server", "single") for i in range(19)]
    assert run("OS_LIMITS", NS(os_projects=oss, po=None)) == []


def test_user_text_drops_tool_internals():
    t = report._user_text("Mevcut lisans listesi manuel girişe (--manual, existing_licenses) eklenmeli.")
    assert "--manual" not in t and "existing_licenses" not in t and t.endswith("eklenmeli.")
    t = report._user_text("FAQ tablosundan (data/min_po_by_memory.csv) bul; LIB_STD_LIB için")
    assert "data/" not in t and "LIB_STD_LIB" not in t


def test_user_text_keeps_author_and_station_names():
    t = report._user_text("Author kodlarının (IS_ITPSK, NL_MHM) doğrula. AS: AS01, AS_315.")
    assert "IS_ITPSK" in t and "NL_MHM" in t and "AS_315" in t


def _an_for_merge(pool=()):
    return NS(os_projects=list(pool), po=None)


def test_merge_confirm_collapses_per_as_items():
    items = [ConfirmItem("Know-how protection · AS01", "Know-how protected block'lar (FB1) ... iste."),
             ConfirmItem("Know-how protection · AS02", "Know-how protected block'lar (FB2) ... iste."),
             ConfirmItem("AS-AS haberleşme · AS01", "AS01: AS-AS haberleşme block'larının (x) karşı tarafını kontrol et."),
             ConfirmItem("AS-AS haberleşme · AS02", "AS02: AS-AS haberleşme block'larının (y) karşı tarafını kontrol et."),
             ConfirmItem("Başka", "bir şey")]
    out = report._merge_confirm(_an_for_merge(), items)
    assert [i.topic for i in out] == ["Know-how protection", "AS-AS haberleşme", "Başka"]
    assert "AS01, AS02" in out[0].action and "AS01, AS02" in out[1].action


def test_single_os_drops_eng_srv_not_checked():
    items = [ConfirmItem("Kontrol edilemedi: ENG / SRV / client tutarlılığı", "x", "CONS_ES_SERVER"),
             ConfirmItem("Kontrol edilemedi: WinCC tag / alarm farkları", "y", "WINCC_DIFF"),
             ConfirmItem("Kontrol edilemedi: başka", "z", "OTHER")]
    single = _an_for_merge([_osp("SS", "server", "single")])
    assert [i.where for i in report._merge_confirm(single, items)] == ["OTHER"]
    two = _an_for_merge([_osp("SS", "server"), _osp("C1", "client")])
    assert len(report._merge_confirm(two, items)) == 3


def test_link_rows_uses_station_cpu_model():
    lk = NS(station_name="AS02", station_type="H", program_name="P", program_id=1, cpu_name="CPU 417-4H-BL",
            block_folder="f", symbol_table="s")
    st = NS(name="AS02", project="P1", cpus=[("6ES7 517-3HP00-0AB0", "V8.2", "CPU 517-3H")], inventory=Counter({"a": 1}))
    an = NS(stations=[st])
    row = report._link_rows([lk], an)[0]
    assert "417-4H-BL" not in row[2] and "517" in row[2]
    assert report._link_rows([lk])[0][2] == "CPU 417-4H-BL"          # station yoksa eski davranış
