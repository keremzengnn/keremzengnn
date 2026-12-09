"""Hardware satırları: model adı (Released listesi / proje HW Config adı / MLFB ailesi) ve FW'siz yinelenen satır."""
from collections import Counter

from pcs7_analyzer.hw_view import model_of, rows_from_items


def test_model_falls_back_to_project_name_then_family():
    assert model_of("6GK5 206-2BS00-2AC2", "XC206-2SFP") == "XC206-2SFP"          # HW Config'teki ad
    assert model_of("6GK5 206-2BS00-2AC2").startswith("SCALANCE X")               # ad yoksa MLFB ailesi
    assert model_of("6GK5 991-1AD00-8AA0").startswith("SFP")
    assert model_of("6ES7 655-5PX11-0XX0").startswith("CFU PA")


def test_same_device_with_and_without_fw_is_one_row():
    """Gerçek proje: aynı MLFB hem FW'siz (cihaz) hem FW'li (arayüz) satır, ikisi de 54 adet -> tek satır."""
    items = {"AS1": Counter({("modül", "6ES7 655-5PX11-0XX0", "CFU PA", ""): 54,
                             ("modül", "6ES7 655-5PX11-0XX0", "CFU PA", "V1.2"): 54,
                             ("modül", "6ES7 134-6GF00-0AA1", "AI", ""): 3,                    # adet farklı: ikisi de kalır
                             ("modül", "6ES7 134-6GF00-0AA1", "AI", "V1.0"): 4,
                             ("modül", "6GK5 208-0BA00-2AC2", "XC208", "V4.0"): 4})}             # SCALANCE: yazılmaz
    rows = rows_from_items(items)
    cfu = [r for r in rows if r[2] == "6ES7 655-5PX11-0XX0"]
    assert len(cfu) == 1 and cfu[0][4] == "V1.2" and cfu[0][5] == 54
    assert len([r for r in rows if r[2] == "6ES7 134-6GF00-0AA1"]) == 2
    assert not [r for r in rows if r[2].startswith("6GK5")]                       # network bileşeni kapsam dışı


def test_near_released_variant():
    from pcs7_analyzer.mlfb_info import near_released
    assert near_released("6ES7 655-5PX11-0XX0") == ["6ES76555PX111XX0"]       # listede …-1XX0 var
    assert near_released("6ES7 655-5PX11-1XX0") == [] and near_released("6ES7 999-9ZZ99-0AA0") == []
