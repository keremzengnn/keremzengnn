"""Çelişki kontrolleri (qa_contra_*) + çelişkiyi kaynağında gideren tek-kaynak fonksiyonlar: bozuk + temiz fixture."""
from collections import Counter
from types import SimpleNamespace as NS

from test_qa import _ir, checks, write_json, write_xlsx

from pcs7_analyzer import report
from pcs7_analyzer.qa import HATA
from pcs7_analyzer.readiness import is_h_station


# ---------------- QA: bozuk fixture (her kontrol en az bir kez ateşlenir) ----------------
def test_contra_as_count_fires_and_clean(tmp_path):
    (tmp_path / "rapor.md").write_text("- **AS:** 2 station (H: 1, H olmayan: 1).\n", encoding="utf-8")
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Mühendislik": [["Position", "Description"], ["0020", "upgrade — 2 AS (2 H)"]]})
    c = checks(tmp_path)
    assert c["CONTRA_AS_COUNT"][0].level == HATA and "1 H" in c["CONTRA_AS_COUNT"][0].message
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Mühendislik": [["Position", "Description"], ["0020", "upgrade — 2 AS (1 H)"]]})
    assert "CONTRA_AS_COUNT" not in checks(tmp_path)


def test_contra_as_total_without_h_part(tmp_path):
    """H'siz '3 AS' satırı da karşılaştırılır (rapor ↔ index.html ↔ teklif Mühendislik)."""
    (tmp_path / "rapor.md").write_text("- **AS:** 3 station (H: 0, H olmayan: 3).\n", encoding="utf-8")
    (tmp_path / "index.html").write_text("<p>AS: 3 station — CPU 416-2 DP V5.3</p>", encoding="utf-8")
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Mühendislik": [["Position", "Description"], ["0020", "upgrade — 2 AS, 19 PC"]]})
    c = checks(tmp_path)
    assert c["CONTRA_AS_TOTAL"][0].level == HATA and "2 AS" in c["CONTRA_AS_TOTAL"][0].message
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Mühendislik": [["Position", "Description"], ["0020", "upgrade — 3 AS, 19 PC"]]})
    assert "CONTRA_AS_TOTAL" not in checks(tmp_path)
    (tmp_path / "index.html").write_text("<p>AS: 4 station — x</p>", encoding="utf-8")
    assert "index.html" in checks(tmp_path)["CONTRA_AS_TOTAL"][0].message


def test_contra_blocker(tmp_path):
    write_json(tmp_path / "findings.json", [{"fid": "F-001", "status": "BLOCKER", "guven": "KANIT", "action": "x"}])
    (tmp_path / "rapor.md").write_text("Upgrade'i engelleyen bir blok, library veya hardware bulunmadı.\n", encoding="utf-8")
    assert checks(tmp_path)["CONTRA_BLOCKER"][0].level == HATA
    write_json(tmp_path / "findings.json", [{"fid": "F-001", "status": "RİSK", "guven": "KANIT", "action": "x"}])
    assert "CONTRA_BLOCKER" not in checks(tmp_path)


def test_contra_fsystem(tmp_path):
    write_json(tmp_path / "rapor.json", {"block_folders": [{"features": ["APL"]}], "global_features": []})
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Teknik Açıklamalar": [["Sıra No", "Müşteri"],
                                                                        ["8", "Safety programı upgrade edileceği için safety imza kodu değişecektir"]]})
    assert checks(tmp_path)["CONTRA_FSYSTEM"][0].level == HATA
    write_json(tmp_path / "rapor.json", {"block_folders": [{"features": ["F-System"]}], "global_features": []})
    assert "CONTRA_FSYSTEM" not in checks(tmp_path)


def test_contra_confirm_count(tmp_path):
    write_json(tmp_path / "report_ir.json", _ir(stats={"by_status": {}, "not_checked": 0, "confirm_count": 3},
                                                quality={"confirm": 2}))
    (tmp_path / "rapor.md").write_text("## Teyit edilecek noktalar\n\n- a\n- b\n- c\n", encoding="utf-8")
    assert "quality 2" in checks(tmp_path)["CONTRA_CONFIRM_COUNT"][0].message
    write_json(tmp_path / "report_ir.json", _ir(stats={"by_status": {}, "not_checked": 0, "confirm_count": 3},
                                                quality={"confirm": 3}))
    assert "CONTRA_CONFIRM_COUNT" not in checks(tmp_path)


def test_contra_index_counts(tmp_path):
    write_json(tmp_path / "report_ir.json", _ir(stats={"by_status": {"RİSK": 24, "BİLGİ": 7}, "not_checked": 0}))
    (tmp_path / "index.html").write_text("<li>Bulgular: BLOCKER 0 · RİSK 30 · BİLGİ 14 · VERİ YOK 0</li>", encoding="utf-8")
    assert checks(tmp_path)["CONTRA_INDEX_COUNTS"][0].level == HATA
    (tmp_path / "index.html").write_text("<li>Bulgular: BLOCKER 0 · RİSK 24 · BİLGİ 7 · VERİ YOK 0</li>", encoding="utf-8")
    assert "CONTRA_INDEX_COUNTS" not in checks(tmp_path)


def test_contra_logic_matrix(tmp_path):
    write_json(tmp_path / "rapor.json", {"lm_status": {"AS01": {"status": "kurulu, kullanılmıyor"}}})
    write_xlsx(tmp_path / "rapor.xlsx", {"Setup_Addon": [["Ürün", "Tür"], ["Logic Matrix", "Kullanılan"]]})
    assert checks(tmp_path)["CONTRA_LOGIC_MATRIX"][0].level == HATA
    write_xlsx(tmp_path / "rapor.xlsx", {"Setup_Addon": [["Ürün", "Tür"], ["Logic Matrix (kurulu, kullanılmıyor)", "Kurulu, kullanılmıyor"]]})
    (tmp_path / "rapor.md").write_text("- Logic Matrix: kullanılıyorsa library update zorunlu.\n", encoding="utf-8")   # koşullu cümle
    assert "CONTRA_LOGIC_MATRIX" not in checks(tmp_path)


def test_contra_accessory(tmp_path):
    (tmp_path / "rapor.md").write_text("| 6ES7 960-1AA06-0XA0 | H-Sync | - | 4 | AS01 | bulunamadı |\n", encoding="utf-8")
    assert checks(tmp_path)["CONTRA_ACCESSORY"][0].level == HATA
    (tmp_path / "rapor.md").write_text("| 6ES7 960-1AA06-0XA0 | H-Sync | - | 4 | AS01 | Aksesuar, uyumluluk sorunu değildir |\n",
                                       encoding="utf-8")
    assert "CONTRA_ACCESSORY" not in checks(tmp_path)


def test_contra_clients(tmp_path):
    write_json(tmp_path / "rapor.json", {"client_groups": [
        {"members": ["MP/OS/wincproj/OSC01", "MP/OS/wincproj/OSC02", "MP/OS/wincproj/OSC03"], "is_reference": True},
        {"members": ["MP/OS/wincproj/OS1000"], "is_reference": False}]})
    bad = "4 proje (OS1000, OSC01, OSC02, OSC03) – yapıları farklı: 2 proje aynı yapıda; ayrı: OS1000 (referansa göre +3 / -0 dosya), " \
          "OSC03 (referansa göre +1 / -0 dosya)"
    write_xlsx(tmp_path / "envanter.xlsx", {"Mevcut durum": [["Bölüm", "Konu", "Değer"], ["OS", "OS client", bad]]})
    assert checks(tmp_path)["CONTRA_CLIENTS"][0].level == HATA
    ok = "4 proje (OS1000, OSC01, OSC02, OSC03) – yapıları farklı: 3 proje aynı yapıda; ayrı: OS1000 (referansa göre +2 / -0 dosya)"
    write_xlsx(tmp_path / "envanter.xlsx", {"Mevcut durum": [["Bölüm", "Konu", "Değer"], ["OS", "OS client", ok]]})
    assert "CONTRA_CLIENTS" not in checks(tmp_path)


# ---------------- tek kaynak: çelişkinin kaynağı ----------------
def test_contra_offer_opc(tmp_path):
    sent = ["1", "OPC lisansı tek istasyon için seçilmiştir."]
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Teknik Açıklamalar": [["Sıra No", "Müşteri"], sent],
                                                 "Ürün Listesi": [["MLFB", "Adet", "Ürün"], ["6ES7652-0XX", "-", "OpenPCS 7 V10.0"]]})
    assert checks(tmp_path)["CONTRA_OFFER_OPC"][0].level == HATA
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Teknik Açıklamalar": [["Sıra No", "Müşteri"], sent],
                                                 "Ürün Listesi": [["MLFB", "Adet", "Ürün"], ["6ES7652-0XX", "1", "OpenPCS 7 V10.0"]]})
    assert "CONTRA_OFFER_OPC" not in checks(tmp_path)
    # gerçek çıktı: adet Proje sayfasında 1; Ürün Listesi'ndeki '-' fiyat formüllerinin boş sonucu -> HATA değil
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {
        "Teknik Açıklamalar": [["Sıra No", "Müşteri"], sent],
        "Proje": [["Position", "Item Group Number 1", "Product Description", "MLFB", "Qty", "Unit"],
                  ["", "Yazılım", "PCS 7 OpenPCS 7 V10.0", "6ES7658-0HX78-2YH0", "1", "Piece(s)"]],
        "Ürün Listesi - Fiyatlama": [["Poz.", "MLFB", "Adet", "Ürün Açıklaması", "GCK", "Teslim", "GA"],
                                     ["0050", "", "", "PCS 7 OpenPCS 7 V10.0", "", "", "-", "1", "-"]]})
    assert "CONTRA_OFFER_OPC" not in checks(tmp_path)
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {
        "Teknik Açıklamalar": [["Sıra No", "Müşteri"], sent],
        "Proje": [["Position", "Item Group Number 1", "Product Description", "MLFB", "Qty", "Unit"],
                  ["", "Yazılım", "PCS 7 OpenPCS 7 V10.0", "6ES7658-0HX78-2YH0", "", "Piece(s)"]]})
    assert checks(tmp_path)["CONTRA_OFFER_OPC"][0].level == HATA


def test_contra_offer_model(tmp_path):
    write_xlsx(tmp_path / "rapor.xlsx", {"HW_Moduller": [["MLFB", "Model"], ["6ES7 153-2BA02-0XB0", "IM 153-2"]]})
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Ürün Listesi": [["MLFB", "Ürün"],
                                                                 ["", "Mevcut 6ES7 153-2BA02-0XB0 ET 200M yerine: halef belirlenemedi"]]})
    assert checks(tmp_path)["CONTRA_OFFER_MODEL"][0].level == HATA
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Ürün Listesi": [["MLFB", "Ürün"],
                                                                 ["", "Mevcut 6ES7 153-2BA02-0XB0 IM 153-2 yerine: halef belirlenemedi"]]})
    assert "CONTRA_OFFER_MODEL" not in checks(tmp_path)


def test_contra_station_counts(tmp_path):
    """Gerçek çıktı: envanter 'ES 2 · Single 9' iken teklif açıklaması 'ES 1 · Single 1' yazıyordu."""
    write_xlsx(tmp_path / "envanter.xlsx", {"Mevcut durum": [["Bölüm", "Konu", "Değer"],
                                                             ["Genel", "İstasyon sayıları", "ES 2 · Single 9 · Process Historian 1"]]})
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Mühendislik": [["Position", "Type", "Hours", "Description"],
                                                                ["0010", "Engineering", "", "PC — 2 OS istasyonu (ES 1 · Single 1)"]]})
    assert checks(tmp_path)["CONTRA_STATION_COUNTS"][0].level == HATA
    write_xlsx(tmp_path / "teklif_taslak.xlsx", {"Mühendislik": [["Position", "Type", "Hours", "Description"],
                                                                ["0010", "Engineering", "", "PC — 11 OS istasyonu (ES 2 · Single 9)"]]})
    assert "CONTRA_STATION_COUNTS" not in checks(tmp_path)


def test_h_station_single_source():
    """417-4H / 414-4H da H (eski '5H' kalıbı saymıyordu: rapor 'H: 1', teklif '2 H' çelişkisi)."""
    st = lambda o, n, hs=0: NS(cpus=[(o, "V6.0", n)], h_sync=hs, inventory=Counter(), name=n, project="P")   # noqa: E731
    assert is_h_station(st("6ES7 417-4HT14-0AB0", "CPU 417-4H"))
    assert is_h_station(st("6ES7 410-5HX08-0AB0", "CPU 410-5H"))
    assert is_h_station(st("6ES7 416-3ES07-0AB0", "CPU 416-3", hs=2))          # H-Sync modülü
    assert not is_h_station(st("6ES7 416-3ES07-0AB0", "CPU 416-3"))
    assert report._is_h_station(st("6ES7 417-4HT14-0AB0", "CPU 417-4H"))


def test_first_sentence_keeps_page_reference():
    """'[1, Bölüm 4.3, s. 19]' içinde bölünmez (Word hücresi '[1, Bölüm 4.3, s.' diye kesilmesin)."""
    d = "Lisans upgrade paketleri kademeli: V8.x → V9.1 → V10.0 [1, Bölüm 4.3, s. 19]. F-System ayrıca kontrol edilmeli."
    assert report._first_sentence(d) == "Lisans upgrade paketleri kademeli: V8.x → V9.1 → V10.0 [1, Bölüm 4.3, s. 19]."


def test_setup_unused_logic_matrix():
    an = NS(lm_status={"AS01": {"status": "kurulu, kullanılmıyor"}})
    assert report.setup_unused(an, NS(setup_id="logic_matrix"))
    assert not report.setup_unused(an, NS(setup_id="apl"))
    assert not report.setup_unused(NS(lm_status={"AS01": {"status": "kullanılıyor"}}), NS(setup_id="logic_matrix"))


def test_lib_mixed_v10_part_goes_to_confirm():
    """≤V9.x karışımı kesin (ana tablo), V10 kısmı teyit listesinde (envanter 'karışık versiyon' etiketiyle aynı)."""
    from pcs7_analyzer.checks import get_check, lib_mixed
    from pcs7_analyzer.model import Confidence
    b = NS(as_label="AS01", info=NS(dbf="x/SUBBLK.DBF"),
           mixed_versions={"APL": ["V8.1 (2)", "V9.1 (1)", "V10.0 (1)"], "Basis Library": ["V8.1 (1)", "V10.0 (1)"]})
    fs = lib_mixed(get_check("LIB_MIXED_VERSIONS"), NS(block_folders=[b]))
    high = [f.detail for f in fs if f.confidence == Confidence.HIGH]
    low = [f.detail for f in fs if f.confidence == Confidence.LOW]
    assert high == ["AS01: karışık APL versiyonları: V8.1 (2), V9.1 (1)"]
    assert len(low) == 2 and all("V10.0" in x for x in low)


def test_client_signature_ignores_at_files():
    from pcs7_analyzer.inventory import client_signature
    assert client_signature({"GraCS/a.pdl": 1, "GraCS/@PG_x.pdl": 1, "<pc>/PAS/x.pas": 1}) == frozenset({"GraCS/a.pdl"})
