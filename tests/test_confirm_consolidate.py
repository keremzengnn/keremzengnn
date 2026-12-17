"""Teyit listesi birleştirme (confirm.consolidate) + gerçek proje turunda yapılan genel düzeltmeler (sentetik; müşteri verisi yok).

Kurallar: aynı konunun maddeleri tek madde (AS listesi sonda), aksiyon sahibine göre gruplu (Müşteri / Siemens / Ekip),
hiçbir madde bilgisini kaybetmez; rapor / envanter / teklif aynı birleştirmeyi kullanır.
"""
from types import SimpleNamespace as NS

from pcs7_analyzer import confirm
from pcs7_analyzer.confirm import ConfirmItem as C, consolidate


def _one(items, key):
    got = [i for i in consolidate(items) if i.key == key]
    assert len(got) == 1, [i.key for i in consolidate(items)]
    return got[0]


def test_per_as_items_with_same_action_merge_into_one_with_as_list():
    items = [C("Block klasörü bakımı · AS02", "AS02: kontrol et."), C("Block klasörü bakımı · AS10", "AS10: kontrol et."),
             C("Block klasörü bakımı · AS01", "AS01: kontrol et.")]
    out = consolidate(items)
    assert len(out) == 1 and out[0].topic == "Block klasörü bakımı"
    assert out[0].action.count("kontrol et") == 1
    assert out[0].action.startswith("AS01, AS02, AS10")                  # doğal sıra, AS'ler tek yerde


def test_software_and_license_requests_collapse_and_keep_every_data_request():
    items = [C("Açık konu", "Installed Software export'u verilmedi / ALM export'u verilmedi: kurulu STEP 7 / CFC / SFC / WinCC / "
                            "PCS 7 sürümü ve mevcut lisanslar müşteriden istenmeli (SIMATIC Installed Software Information, ALM License keys)"),
             C("Mevcut lisanslar", "Mevcut lisans listesi girilmedi: ALM / PCS 7 License Information çıktısı manuel girişe eklenmeli."),
             C("OS PO", "OS PO sayısı Info.LicCount dosyasındaki WinCC sayımıdır: PCS 7 License Information ile karşılaştır."),
             C("PCS 7 sürümü", "PCS 7 sürümünü (V8.1) SIMATIC Manager proje özelliklerinden veya Installed Software export'undan teyit et.")]
    it = _one(items, "sw_license")
    assert len(consolidate(items)) == 1 and it.owner == "Müşteri"
    for need in ("Installed Software", "ALM License keys", "PCS 7 License Information", "V8.1", "mevcut lisanslar", "OS PO"):
        assert need in it.action, (need, it.action)


def test_only_alm_missing_does_not_ask_for_installed_software():
    it = _one([C("Açık konu", "ALM License keys export'u verilmedi: mevcut lisanslar müşteriden istenmeli (ALM License keys)")], "sw_license")
    assert "ALM License keys" in it.action and "Installed Software" not in it.action


def test_partial_v10_items_become_one_and_keep_libraries_and_as():
    items = [C("Karışık library versiyonları · AS01", "AS01: Basis Library V10.0 block'larının neden projede olduğunu (kısmi V10 geçişi) müşteriden teyit et."),
             C("Açık konu", "AS block klasöründe V10 library block'ları var (AdvLb100, DRIVR100) ama proje sürümü V8.1 görünüyor: "
                            "projenin kısmen V10'a taşınıp taşınmadığını müşteriden öğren"),
             C("PCS 7 versiyonu", "AS'te APL V10 block'ları var, WinCC / STEP 7 V8.1 gösteriyor: projenin kısmen V10'a taşınıp taşınmadığını müşteriden öğrenin")]
    out = consolidate(items)
    assert len(out) == 1 and out[0].key == "partial_v10" and out[0].owner == "Müşteri"
    assert "AdvLb100" in out[0].action and "AS01" in out[0].action


def test_same_topic_hardware_sentences_are_kept():
    items = [C("Açık konu", "HW ağacında doğrulanamayan düğümler (HW Config'ten MLFB / firmware kontrol et): AS01 (1 düğüm)."),
             C("Hardware", "Bazı modüllerin firmware sürümü backup'tan okunamadı; firmware online ile kontrol edilmeli")]
    it = _one(items, "hardware")
    assert "AS01 (1 düğüm)" in it.action and "firmware online" in it.action and it.owner == "Ekip"


def test_generic_open_items_are_not_merged_by_topic():
    items = [C("Açık konu", "Birinci ayrı konu."), C("Açık konu", "İkinci ayrı konu."), C("Açık konu", "Birinci ayrı konu.")]
    assert [i.action for i in consolidate(items)] == ["Birinci ayrı konu.", "İkinci ayrı konu."]


def test_authors_union_and_halef_list_all_codes():
    out = consolidate([C("Block author'ları", "Author kodlarının (ZZA, ZZB) integratör mi Siemens add-on mu olduğunu müşteriden doğrula. AS: AS01."),
                       C("Block author'ları", "Tanınmayan author kodları (ZZB, ZZC): Siemens library mi integratör kodu mu, proje sahibinden teyit alın")])
    assert len(out) == 1
    for code in ("ZZA", "ZZB", "ZZC", "AS01"):
        assert code in out[0].action
    h = consolidate([C("Halef: 6ES7 158-0AD01-0XA0", "x"), C("Halef: 6GK7 342-5DA03-0XE0", "y")])
    assert len(h) == 1 and h[0].owner == "Siemens" and "6ES7 158-0AD01-0XA0" in h[0].action and "6GK7 342-5DA03-0XE0" in h[0].action


def test_owner_grouping_and_order():
    items = [C("NetPro bağlantı sayacı", "Bağlantı sayısını NetPro'da karşılaştır."),
             C("OS / PC dili", "PC işletim sistemi dilini müşteriden teyit et."),
             C("S7 F Systems", "F Systems sürümünü teyit et (katalogda yok)."),
             C("Başka konu", "Siemens'ten teyit al.")]
    out = consolidate(items)
    assert [i.owner for i in out] == ["Müşteri", "Siemens", "Siemens", "Ekip"]
    groups = confirm.group_by_owner(out)
    assert [g for g, _ in groups] == ["Müşteri", "Siemens", "Ekip"]


def test_tuples_are_accepted_and_nothing_is_lost():
    items = [("Yolculuk", "Yolculuk satırı lokasyona bağlı."), ("PO paketleri", "PO paket satırı yazılmadı."),
             ("Konu A", "Aksiyon A."), ("Konu B", "Aksiyon B.")]
    out = consolidate(items)
    text = " ".join(i.topic + " " + i.action for i in out)
    assert "Aksiyon A" in text and "Aksiyon B" in text and "PO paket" in text and "yolculuk" in text
    assert len(out) == 3                                    # Yolculuk + PO paketleri tek 'ekip' maddesi


def test_library_os_role_note_is_not_a_question():
    from pcs7_analyzer.analyze import Analysis
    from pcs7_analyzer.discovery import DiscoveryResult
    an = Analysis(source="s", target="V10.0SP2", tool_version="x", created="", discovery=DiscoveryResult(root="x"))
    lib = NS(info=NS(name="OS_LIB"), role="library", role_note="library projesindeki (.s7l) OS: master data")
    srv = NS(info=NS(name="OS_X"), role="server", role_note="rol proje adından belirlenemedi")
    an.os_projects = [lib, srv]
    items = confirm.collect(an)
    txt = " ".join(i.action for i in items if i.topic == "OS rolleri")
    assert "OS_X" in txt and "OS_LIB" not in txt


# --- Released Modules: bulunamayan kalemler türüne göre ----------------------------------------------------------------

def test_hw_class_by_type():
    from pcs7_analyzer.mlfb_info import AS_SIDE_CLASSES, describe, hw_class
    assert hw_class("6ES7 655-5PX11-0XX0")[0] == "field"             # CFU PA: saha cihazı arayüzü, CPU / ET 200M değil
    assert hw_class("6ES7 315-2EH14-0AB0")[0] == "cpu" and hw_class("6ES7 417-4HL04-0AB0")[0] == "cpu"
    assert hw_class("6GK7 342-5DA03-0XE0")[0] == "cp" and hw_class("6GK5 208-0BA10-2AA3")[0] == "net"
    assert hw_class("6ES7 158-0AD01-0XA0")[0] == "im" and hw_class("6ES7 321-1BL00-0AA0")[0] == "io"
    assert hw_class("9XX9 000-0AA00")[0] == "other"
    assert "field" not in AS_SIDE_CLASSES and {"cpu", "cp", "im", "io"} <= AS_SIDE_CLASSES
    assert describe("6ES7 655-5PX11-0XX0")[0].startswith("CFU PA") and describe("6ES7 655-5PX31-0XX0")[0].startswith("CFU DIQ")


def _hw_an(*matches):
    from pcs7_analyzer.analyze import HwMatch
    ms = [HwMatch(o, fw, n, st, "bulunamadı, teyit edilmeli") for o, fw, n, st in matches]
    return NS(stations=[NS(name="AS01")], released_list="released.csv", hw_matches=ms)


def test_hw_released_groups_missing_by_type_and_severity():
    from pcs7_analyzer.checks import get_check, hw_released
    from pcs7_analyzer.model import Severity
    c = get_check("HW_RELEASED")
    (f,) = hw_released(c, _hw_an(("6ES7 315-2EH14-0AB0", "V3.2", 1, ["AS_S3"]), ("6GK7 342-5DA03-0XE0", "", 3, ["AS_S3"])))
    assert "CPU:" in f.detail and "CP (haberleşme):" in f.detail and f.severity is Severity.HIGH
    assert "(bulunamadı;" not in f.detail                              # her satırda tekrarlanmaz
    # yalnız saha cihazı arayüzü (CFU PA) bulunamadıysa: AS'in kendi donanımı değil -> Orta; listedeki varyant yazılır
    (g,) = hw_released(c, _hw_an(("6ES7 655-5PX11-0XX0", "", 2, ["AS01"])))
    assert "Saha cihazı arayüzü:" in g.detail and g.severity is Severity.LOW
    assert "Halef: 6ES7 655-5PX11-1XX0 (Released listesinde aynı ürün)" in g.detail


def test_station_summary_breaks_missing_down_by_type():
    from pcs7_analyzer.hw_view import NOT_FOUND_STATUS, station_summary
    rows = [["AS_S3", "CPU", "6ES7 315-2EH14-0AB0", "CPU 315", "V3.2", 1, NOT_FOUND_STATUS],
            ["AS_S3", "CP", "6GK7 342-5DA03-0XE0", "CP 342-5", "-", 3, NOT_FOUND_STATUS]]
    txt = station_summary(rows)["AS_S3"]
    assert "4 modül listede yok" in txt and "CP ×3" in txt and "CPU ×1" in txt


# --- tutarlılık düzeltmeleri ------------------------------------------------------------------------------------------

def test_os_volume_excludes_library_os_and_reports_it_separately():
    from collections import Counter
    from pcs7_analyzer.checks import get_check, os_volume
    srv = NS(in_es=True, role="server", pictures=Counter({"custom": 47}), scripts=[])
    lib = NS(in_es=True, role="library", pictures=Counter({"custom": 25}), scripts=["a.bmo"])
    (f,) = os_volume(get_check("OS_MIGRATION_VOLUME"), NS(os_projects=[srv, lib]))
    assert "1 OS projesinde 47 custom picture, VBS script tespit edilmedi" in f.detail
    assert "0 VBS" not in f.detail
    assert "Library projesindeki OS" in f.detail and "25 custom picture" in f.detail and "1 VBS script" in f.detail
    lib0 = NS(in_es=True, role="library", pictures=Counter({"custom": 25}), scripts=[])
    (g,) = os_volume(get_check("OS_MIGRATION_VOLUME"), NS(os_projects=[srv, lib0]))
    assert "0 VBS" not in g.detail and g.detail.count("VBS script tespit edilmedi") == 2
    from pcs7_analyzer.negative import absolute_claims
    assert absolute_claims(f.detail) == [] and absolute_claims(g.detail) == []


def test_pc_station_manual_row_uses_backup_when_available():
    from pcs7_analyzer.report import _pc_station_backup_text
    assert _pc_station_backup_text(NS(netpro=NS(pc_stations=[NS(name="A"), NS(name="B")]))) == "backup'ta (NetPro): 2 PC station"
    assert _pc_station_backup_text(NS(netpro=None)) == "eksik"


def test_inventory_unknown_authors_include_encrypted_blocks():
    from pcs7_analyzer.inventory import _special_rows
    from pcs7_analyzer.parsers import subblk

    def blk(nr, author):
        return NS(kind="FB", number=nr, name=f"B{nr}", author=author, library="", family="", language="STL", version="",
                  lang="STL", is_f=False)
    bf = NS(blocks=[blk(1, "ZZZ"), blk(2, "QQQ")], protected={("FB", 2)}, instances_per_fb={}, memo_available=False)
    _rows, cats, unk = _special_rows(bf, "P", "AS01", {})
    assert cats.get(subblk.CAT_UNKNOWN_AUTHOR) == 1 and cats.get(subblk.CAT_PROTECTED_NON_SIEMENS) == 1
    assert unk == {"ZZZ", "QQQ"}                                       # şifreli block'un author'u da sorulur (rapor ile aynı küme)
