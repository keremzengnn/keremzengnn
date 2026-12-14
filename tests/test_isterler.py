"""Müşteri isterleri formu: üretim / okuma / veri doğrulama, teklif (pricing) entegrasyonu, teyit düşmesi, ister <-> backup farkları.
Yalnız SENTETİK demo backup ve testte üretilen formlar."""
from __future__ import annotations

import dataclasses
import re
import zipfile
from pathlib import Path

import pytest

from pcs7_analyzer import confirm, isterler, pricing
from pcs7_analyzer.analyze import ManualInputs, analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.isterler import FIELDS, Isterler, read_form, write_form
from pcs7_analyzer.report import build_document, confirm_items, render_markdown


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("ister_demo")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def _form(tmp_path, answers=None, existing=None, name="f.xlsx"):
    return write_form(tmp_path / name, answers, existing)


def _draft(an, ist, st=None, customer=None):
    return pricing.build_draft(an, st or {}, customer, ist)


def _dump(d) -> str:
    return repr(([(p.mlfb, p.qty, p.desc, p.reason, p.group) for p in d.products],
                 [(e.id, e.desc, e.hours, e.tip) for e in d.engineering],
                 (d.technical.siemens, d.technical.customer, d.technical.out_of_scope), d.confirm, d.other_costs))


# ---------------- alan tanımı ----------------

def test_fields_scope():
    text = " ".join(f"{f.id} {f.section} {f.short} {f.question} {f.help}" for f in FIELDS)
    assert not re.search(r"\b(FAT|SAT)\b|eğitim|egitim|fiyat|price|ücret", text, re.I)
    ids = [f.id for f in FIELDS]
    assert len(ids) == len(set(ids))
    for must in ("musteri_adi", "lisans_modu", "lokasyon", "opc_adet", "ntp", "os_mimarisi", "hedef_os_server_adet",
                 "hedef_server_redundant", "hedef_os_single_adet", "hedef_web_client_adet", "apl_gecisi", "sinyal_testi",
                 "montaj_musteri", "pc_altyapi_musteri"):
        assert must in ids
    assert not any(i.startswith("yeni_") and i.endswith("_adet") for i in ids)       # tek set: hedef_*
    assert "web_client_adet" not in ids
    for f in FIELDS:
        assert f.type in ("secim", "sayi", "metin", "evet_hayir")
        assert f.type != "secim" or f.options


# ---------------- form üretim / okuma ----------------

def test_blank_form_reads_as_empty(tmp_path):
    p = _form(tmp_path)
    ist = read_form(p)
    assert ist.values == {} and ist.is_empty and not ist.warnings
    assert all(ist.get(f.id) is None for f in FIELDS)


def test_data_validation_xml_valid(tmp_path):
    import xml.etree.ElementTree as ET
    p = _form(tmp_path)
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        assert "xl/worksheets/sheet1.xml" in names
        root = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
        lic = ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
    dvs = root.find(f"{ns}dataValidations")
    assert dvs is not None and int(dvs.get("count")) == len(dvs)
    lists = [d for d in dvs if d.get("type") == "list"]
    assert lists and all(len(d.find(f"{ns}formula1").text) <= 257 for d in lists)
    assert any("Siemens tedarik" in d.find(f"{ns}formula1").text for d in lists)
    assert any(d.get("type") == "whole" for d in dvs)
    # sheetData'dan sonra, autoFilter / hyperlinks öncesi sırada: ElementTree sırası
    tags = [c.tag.replace(ns, "") for c in root]
    assert tags.index("sheetData") < tags.index("dataValidations")
    ldv = lic.find(f"{ns}dataValidations")
    assert any(d.get("errorStyle") == "warning" for d in ldv)       # sürüm listesi katı değil


def test_filled_form_roundtrip(tmp_path):
    ans = {"musteri_adi": "Örnek A.Ş.", "lokasyon": "Kocaeli", "lisans_modu": "tam", "opc": "OpenPCS 7", "opc_adet": 3,
           "pc_yenileme": True, "ntp": "Siemens tedarik", "sinyal_testi": "yalnız değişen IO/block",
           "os_mimarisi": "değişecek", "hedef_os_server_adet": 4, "hedef_server_redundant": False,
           "montaj_musteri": False, "yeni_haberlesme_not": "Modbus"}
    p = _form(tmp_path, ans, {"es": (1, "V8.1"), "os_server": (2, "V8.1")})
    ist = read_form(p)
    assert not ist.warnings
    for k, v in ans.items():
        assert ist.get(k) == v, k
    assert ist.no("hedef_server_redundant") and ist.target_counts() == {"os_server": 4}
    m = ist.to_manual()
    assert m.existing_licenses["os_server"] == {"qty": "2", "version": "V8.1"} and m.existing_licenses["es"]["qty"] == "1"
    assert ist.summary_rows()[0] == ["Müşteri", "Örnek A.Ş."]


def test_type_errors_are_warnings(tmp_path):
    p = _form(tmp_path, {"opc_adet": "çok", "lisans_modu": "belki", "refakat": "olabilir", "lokasyon": "Bursa"})
    ist = read_form(p)
    assert ist.get("opc_adet") is None and ist.get("lisans_modu") is None and ist.get("refakat") is None
    assert ist.get("lokasyon") == "Bursa"
    assert len(ist.warnings) == 3 and all(w.startswith("İster formu") for w in ist.warnings)
    assert ist.to_manual().load_warnings[:3] == ist.warnings


def test_loose_answers_and_bad_file(tmp_path):
    p = _form(tmp_path, {"refakat": "hayir", "lisans_modu": "TAM", "opc_adet": "2.0", "ntp": "musteri tedarik"})
    ist = read_form(p)
    assert ist.no("refakat") and ist.get("lisans_modu") == "tam" and ist.get("opc_adet") == 2
    assert ist.get("ntp") == "müşteri tedarik"
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"degil")
    with pytest.raises(ValueError):
        read_form(bad)


def test_target_ignored_without_change_flag(tmp_path):
    ist = read_form(_form(tmp_path, {"hedef_os_server_adet": 5}))
    assert ist.target_counts() == {} and any("hedef adetler" in w for w in ist.warnings)


# ---------------- pricing entegrasyonu ----------------

def test_empty_isterler_same_as_none(an):
    base = _dump(pricing.build_draft(an, {}, None))
    assert _dump(_draft(an, Isterler())) == base
    assert _dump(_draft(an, Isterler(values={"os_mimarisi": isterler.KEEP, "hedef_os_server_adet": 9}))) == base   # korunur: hedef yok sayılır


def test_license_mode_full_and_delivery(an):
    d = _draft(an, Isterler(values={"lisans_modu": "tam", "lisans_teslim": "goods"}))
    assert any(p.group == "Lisans (tam)" for p in d.products)
    assert not any(p.group.startswith("Lisans upgrade") for p in d.products)
    assert not any(t == "Tam lisans modu" for t, _a in d.confirm)       # cevaplanan konu teyitten düşer


def test_location_travel_and_customer_name(an):
    d = _draft(an, Isterler(values={"lokasyon": "Kocaeli", "musteri_adi": "Örnek A.Ş."}))
    assert d.customer == "Örnek A.Ş."
    assert [e.desc for e in d.engineering if e.type == "Travel"] == ["Yolculuk — Kocaeli"]
    assert not any(t == "Yolculuk" for t, _a in d.confirm)
    assert any("Örnek A.Ş." in x for x in d.technical.customer)
    assert pricing.build_draft(an, {}, "Cli A.Ş.", Isterler(values={"musteri_adi": "Örnek"})).customer == "Cli A.Ş."


def test_opc_qty_sentence(an):
    d = _draft(an, Isterler(values={"opc": "OpenPCS 7", "opc_adet": 3}))
    p = next(p for p in d.products if "OpenPCS 7" in p.desc)
    assert p.qty == 3
    assert any("OpenPCS 7 lisansı 3 istasyon" in x for x in d.technical.siemens)
    assert not any("tek istasyon" in x for x in d.technical.siemens)
    assert not any(t == "OpenPCS 7 adedi" for t, _a in d.confirm)
    d1 = _draft(an, Isterler(values={"opc": "OpenPCS 7", "opc_adet": 1}))
    assert any("tek istasyon" in x for x in d1.technical.siemens)
    none = _draft(an, Isterler(values={"opc": "yok"}))
    assert not any("OpenPCS 7" in p.desc for p in none.products)
    uaa = _draft(an, Isterler(values={"opc": "OPC UA"}))
    assert not any("OpenPCS 7" in p.desc for p in uaa.products) and any(t == "OPC UA" for t, _a in uaa.confirm)


def test_ntp_siemens_and_customer(an):
    d = _draft(an, Isterler(values={"ntp": "Siemens tedarik"}))
    assert any(e.desc == "NTP konfigürasyonu" for e in d.engineering)
    assert any("NTP" in x for x in d.technical.siemens)
    c = _draft(an, Isterler(values={"ntp": "müşteri tedarik"}))
    assert any("NTP" in x for x in c.technical.customer) and not any(e.id == "ntp_konfig" for e in c.engineering)


def test_customer_responsibilities(an):
    d = _draft(an, Isterler(values={"montaj_musteri": False, "kablolama_musteri": True, "ip_degisikligi_musteri": True,
                                    "monitor_klavye_siemens": True}))
    cus = " ".join(d.technical.customer)
    assert "PC montajı" not in cus and "Kablolama ve saha montajı" in cus and "IP adresi değişiklikleri" in cus
    assert "PC altyapısı (UPS vb.)" in cus and "klavye" not in cus
    assert any("PC montajı Siemens" in x for x in d.technical.siemens)
    assert any("Klavye ve monitör Siemens" in x for x in d.technical.siemens)
    d2 = _draft(an, Isterler(values={"kablolama_musteri": False}))
    assert "Yeni network ve kablolama." not in d2.technical.out_of_scope
    assert any("Kablolama ve saha montajı Siemens" in x for x in d2.technical.siemens)


def test_engineering_rows_from_isterler(an):
    d = _draft(an, Isterler(values={"ekran_revizyon_adet": 12, "refakat": True, "sinyal_testi": "tümü", "apl_gecisi": True,
                                    "safety_degisikligi": True, "pc_yenileme": True, "devreye_alma_penceresi_gun": 5,
                                    "saha_adam_gun": 8}))
    by = {e.id: e for e in d.engineering}
    assert by["ekran_revizyon"].desc == "Ekran revizyonu — 12 ekran"
    assert by["refakat"].desc.startswith("Saha refakat") and "saha 8 adam-gün" in by["refakat"].desc
    assert "tüm IO" in by["sinyal_testi"].desc and by["sinyal_testi"].tip == ""
    assert "blok_degisim" in by and "safety_degisiklik" in by
    assert "PC kurulumu — " in by["pc_kurulum"].desc and "devreye alma penceresi 5 gün" in by["devreye_alma"].desc
    assert all(e.hours is None for e in d.engineering)                  # saat yine boş
    assert any("standart library" in x for x in d.technical.siemens)
    no_sig = _draft(an, Isterler(values={"sinyal_testi": "yok"}))
    assert not any(e.id == "sinyal_testi" for e in no_sig.engineering)


def test_no_mlfb_for_option_without_catalog(an):
    d = _draft(an, Isterler(values={"web_server": True, "sidsi_yedekleme": True, "remote_service": True, "service_protect_yil": 3,
                                    "sanallastirma": True}))
    assert any("Web server" in x for x in d.technical.siemens) and any("Service Protect 3 yıl" in x for x in d.technical.siemens)
    kinds = {k for k, _v in d.ister_notes}
    assert {"SIDSI yedekleme", "Remote service", "Service Protect", "Sanallaştırma"} <= kinds
    assert not any(p.mlfb == "" and "Web" in p.desc for p in d.products)
    # Web Server Basic artık katalog verisinde anahtarlı (Katalog ST PCS 7 2024, s. 5/20): sunucu başına 1 satır
    assert [(p.mlfb, p.qty) for p in d.products if "Web Server Basic" in p.desc] == [("6ES7658-2GX78-2YH0", 1)]


def test_target_architecture_change(an):
    base = pricing.build_draft(an, {}, None)
    srv = next(p for p in base.products if "OS Server Upgrade" in p.desc and "V9.x to V1" in p.desc)
    cur = srv.qty
    assert cur == 2
    ist = Isterler(values={"os_mimarisi": isterler.CHANGE, "hedef_os_server_adet": cur + 2})
    d = _draft(an, ist)
    up = [p for p in d.products if "OS Server Upgrade" in p.desc]
    assert up and all(p.qty == cur for p in up)                         # mevcut kadar upgrade paketi
    full = [p for p in d.products if p.group == "Lisans (tam)" and "Server" in p.desc]
    assert full and sum(p.qty for p in full) == 2                       # fark = tam lisans
    assert any("mevcut (backup)" in p.reason and "hedef (ister)" in p.reason for p in full)
    note = dict(d.ister_notes)["Hedef konfigürasyon"]
    assert "mevcut (backup) → hedef (ister)" in note and f"OS Server {cur} → {cur + 2}" in note
    # hedef mevcuttan az: paket hedef kadar, tam lisans yok
    d2 = _draft(an, Isterler(values={"os_mimarisi": isterler.CHANGE, "hedef_os_server_adet": 1}))
    assert [p.qty for p in d2.products if "OS Server Upgrade" in p.desc] == [1, 1]
    assert not any(p.group == "Lisans (tam)" and "Server" in p.desc and "Redundancy" not in p.desc for p in d2.products)
    # hedef 0: paket yok
    d3 = _draft(an, Isterler(values={"os_mimarisi": isterler.CHANGE, "hedef_os_server_adet": 0}))
    assert not any("OS Server Upgrade" in p.desc for p in d3.products)


def test_target_redundant_pairs(an):
    d = _draft(an, Isterler(values={"os_mimarisi": isterler.CHANGE, "hedef_os_server_adet": 6, "hedef_server_redundant": True}))
    red = [p for p in d.products if p.group == "Lisans (tam)" and "Redundancy" in p.desc]
    assert red and sum(p.qty for p in red) >= 1


def test_target_in_full_mode(an):
    d = _draft(an, Isterler(values={"lisans_modu": "tam", "os_mimarisi": isterler.CHANGE, "hedef_os_server_adet": 5}))
    srv = [p for p in d.products if p.group == "Lisans (tam)" and "OS software Server" in p.desc]
    assert srv and srv[0].qty == 5          # hedef redundant değil: 5 tekil server
    red = _draft(an, Isterler(values={"lisans_modu": "tam", "os_mimarisi": isterler.CHANGE, "hedef_os_server_adet": 5,
                                      "hedef_server_redundant": True}))
    assert [p.qty for p in red.products if "OS software Server" in p.desc] == [1]       # 5 - 2 çift
    assert [p.qty for p in red.products if "Server Redundancy" in p.desc] == [2]
    assert "Tam lisans modu: lisanslar hedef adetlerle" in dict(d.ister_notes)["Hedef konfigürasyon"]


def test_pc_renewal_counts(an):
    d = _draft(an, Isterler(values={"pc_yenileme": True, "os_mimarisi": isterler.CHANGE, "hedef_os_client_adet": 3}))
    pc = next(e for e in d.engineering if e.id == "pc_kurulum")
    assert re.search(r"PC kurulumu — \d+ PC", pc.desc)
    assert not any(t == "PC yenileme" for t, _a in d.confirm)
    only_yes = _draft(an, Isterler(values={"pc_yenileme": True}))          # adet yok -> soru kalır
    assert any(t == "PC yenileme" for t, _a in only_yes.confirm) or not only_yes.confirm
    assert not any(t == "PC yenileme" for t, _a in _draft(an, Isterler(values={"pc_yenileme": False})).confirm)


# ---------------- teyit / ister <-> backup farkları / rapor ----------------

def _with_ister(an, **vals):
    a = dataclasses.replace(an)
    a.isterler = Isterler(values=vals)
    return a


def test_diff_items_and_report(an):
    a = _with_ister(an, lisans_modu="upgrade", sanallastirma=True, backup_guncel=False, opc="yok")
    a = dataclasses.replace(a, pcs7_family="V7.1")
    a.isterler = Isterler(values={"lisans_modu": "upgrade", "sanallastirma": True, "backup_guncel": False})
    items = isterler.diff_items(a, a.isterler)
    topics = [t for t, _x in items]
    assert "İster farkı: Sanallaştırma" in topics and "İster farkı: Backup" in topics and "İster farkı: Lisans modu" in topics
    ci = confirm_items(a)
    assert any(i.topic == "İster farkı: Sanallaştırma" for i in ci)
    md = render_markdown(a, build_document(a))
    assert "## Müşteri isterleri" not in md and "İster farkı: Sanallaştırma" in md     # ayrı bölüm yok, fark teyit maddesi
    plain = render_markdown(an, build_document(an))
    assert "## Müşteri isterleri" not in plain and "İster farkı" not in plain


def test_diff_opc_and_apl(an):
    a = dataclasses.replace(an)
    a.isterler = Isterler(values={"opc": "yok", "apl_gecisi": False, "yeni_haberlesme": False})
    topics = [t for t, _x in isterler.diff_items(a, a.isterler)]
    has_opc = any(o.opc for o in an.os_projects)
    assert ("İster farkı: OPC" in topics) == has_opc
    std = any(f.check_id in ("LIB_STD_LIB", "LIB_LEGACY_AUTHOR") for f in an.findings)
    assert ("İster farkı: APL geçişi" in topics) == std


def test_architecture_diff_without_counts(an):
    a = dataclasses.replace(an)
    a.isterler = Isterler(values={"os_mimarisi": isterler.CHANGE})
    assert any("hedef adet girilmemiş" in x for _t, x in isterler.diff_items(a, a.isterler))


def test_drop_answered_helper():
    ist = Isterler(values={"lisans_modu": "tam", "lokasyon": "X"})
    items = [("Lisans: upgrade paketi / tam lisans", "a"), ("Yolculuk", "b"), ("Diğer", "c")]
    assert isterler.drop_answered(ist, items) == [("Diğer", "c")]
    assert isterler.drop_answered(None, items) == items


def test_excel_has_no_ister_sheet(an, tmp_path):
    from pcs7_analyzer.excel_report import build_workbook
    assert "Musteri_Isterleri" not in build_workbook(an).names
    a = dataclasses.replace(an)
    a.isterler = Isterler(values={"lokasyon": "Bursa"})
    assert "Musteri_Isterleri" not in build_workbook(a).names


# ---------------- cli ----------------

def test_cli_form_and_teklif(an, tmp_path, monkeypatch):
    from pcs7_analyzer import cli
    out = tmp_path / "bos.xlsx"
    assert cli._main(["isterler-formu", "-o", str(out)]) == 0 and out.is_file()
    assert not re.search(r"catalog|katalog|price|fiyat", out.name, re.I)
    filled = _form(tmp_path, {"lokasyon": "Bursa", "musteri_adi": "Örnek"}, {"es": (1, "V8.1")}, "dolu.xlsx")
    src = build_demo_project(tmp_path / "d")
    res = tmp_path / "teklif"
    files = pricing.run_pricing(src, res, None, None, lambda m: None, filled)
    assert (res / "musteri_isterleri_kullanilan.xlsx").is_file()
    from pcs7_analyzer.offer.xlsxread import read_cells
    names = {f.name for f in files}
    assert "teklif_dayanak.xlsx" in names
    cells = read_cells(res / "teklif_dayanak.xlsx")
    assert any("Yolculuk — Bursa" in v for c in cells.values() for v in c.values())


def test_cli_run_copies_form(tmp_path):
    from pcs7_analyzer import cli
    src = build_demo_project(tmp_path / "d")
    filled = _form(tmp_path, {"lokasyon": "Bursa", "musteri_adi": "Örnek", "opc": "yok"}, {"es": (1, "V8.1")}, "dolu.xlsx")
    out = tmp_path / "rapor"
    cli.run(src, out, log=lambda m: None, isterler=filled, with_inventory=False)
    assert (out / "musteri_isterleri_kullanilan.xlsx").is_file()
    assert "## Müşteri isterleri" not in (out / "rapor.md").read_text(encoding="utf-8")
    assert "0 hata" in (out / "qa_report.md").read_text(encoding="utf-8")
    with pytest.raises(cli.UsageError):
        bad = tmp_path / "bad.xlsx"
        bad.write_bytes(b"x")
        cli.run(src, tmp_path / "r2", log=lambda m: None, isterler=bad, with_inventory=False)


def test_merge_manual_json_wins():
    form = Isterler(existing={"es": {"qty": "1", "version": "V8.1"}, "os_server": {"qty": "2", "version": ""}},
                    pc_stations=["A"]).to_manual()
    js = ManualInputs(existing_licenses={"es": {"qty": "3", "version": ""}, "os_client": {"qty": "", "version": ""}})
    m = isterler.merge_manual(form, js)
    assert m.existing_licenses["es"]["qty"] == "3" and m.existing_licenses["os_server"]["qty"] == "2"
    assert "os_client" not in m.existing_licenses and m.pc_stations == ["A"]
