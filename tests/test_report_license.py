"""Lisans upgrade bölümü: mevcut lisans girişi (manuel JSON), girdi sayıları, Excel / HTML-MD çıktısı, V9.1 SP2 kuralı."""
from __future__ import annotations

import dataclasses
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from pcs7_analyzer import confirm, licenses
from pcs7_analyzer.analyze import ManualInputs, analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import SHEETS, write_excel
from pcs7_analyzer.report import (Heading, Table, build_document, confirm_items, prep_list, render_html, render_markdown,
                                  version_note)

DATA = Path(licenses.__file__).parent / "data"


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("lic_demo")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def _with(an, fam, manual=None):
    return dataclasses.replace(an, pcs7_family=fam, manual=manual or ManualInputs())


def _os(name, role, in_es=True, note=""):
    return SimpleNamespace(role=role, in_es=in_es, role_note=note, sfc={}, info=SimpleNamespace(name=name, path="", project="-"))


def _fake(os_projects, manual=None):
    return SimpleNamespace(os_projects=os_projects, manual=manual or ManualInputs(), lm_status={}, as_folders=[])


# ---------------- manuel giriş şeması ----------------

def test_parse_existing_valid_and_scalar():
    ex, w = licenses.parse_existing({"os_server": {"qty": "2", "version": "v9.1"}, "engineering": 1, "pdm_tags": "1.500"})
    assert w == []
    assert ex["os_server"].qty == 2 and ex["os_server"].version == "V9.1"
    assert ex["es"].qty == 1                                  # engineering = es takma adı
    assert ex["pdm_tags"].qty == 1500


def test_parse_existing_warns_not_silent():
    ex, w = licenses.parse_existing({"os_serverr": 2, "os_client": {"qty": "iki", "version": "9x", "renk": 1}})
    assert "os_serverr" not in ex
    text = " ".join(w)
    assert "os_serverr" in text and "iki" in text and "9X" in text and "renk" in text


def test_load_template_has_no_warnings_and_unknown_top_level_warns(tmp_path):
    m = ManualInputs.load(DATA / "manuel_giris_ornek.json")
    assert m.load_warnings == [] and licenses.effective_existing(m) == {}
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"as_rt_po": "500", "mevcut_lisans": {}, "existing_licenses": {"os_client": 3, "bilinmeyen": 1}}),
                 encoding="utf-8")
    m = ManualInputs.load(p)
    assert m.as_rt_po == "500"                                # eski alan korunur
    assert any("mevcut_lisans" in w for w in m.load_warnings) and any("bilinmeyen" in w for w in m.load_warnings)
    ex = licenses.effective_existing(m)
    assert ex["os_client"].qty == 3 and ex["as_rt_po"].qty == 500


def test_load_warnings_reach_analysis_warnings(tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    bk = build_demo_project(root)
    p = tmp_path / "m.json"
    p.write_text(json.dumps({"existing_licenses": {"xyz": 1}}), encoding="utf-8")
    a = analyze(bk, released_csv=root / "released_demo.csv", manual=ManualInputs.load(p))
    assert any("xyz" in w for w in a.warnings)


# ---------------- girdi sayıları ----------------

def test_counts_redundant_server_and_clients():
    inp = licenses.counts_from_analysis(_fake([_os("PRJ_SRV1", "server"), _os("PRJ_SRV1_StBy", "standby"),
                                               _os("OSC01", "client"), _os("OSC02", "client"), _os("ENG", "es"),
                                               _os("PRJ_Ref", "reference")]))
    assert inp.counts["os_server"] == 2 and inp.counts["os_client"] == 2 and inp.counts["es"] == 1
    assert inp.counts["os_single"] == 0 and inp.counts["batch_server"] is None   # roller belli: single yok = 0
    assert any("redundant" in n for n in inp.notes)
    assert ("BATCH", licenses.MANUAL_ONLY, "-") in inp.flags


def test_counts_blank_when_role_uncertain():
    note = "rol proje adından belirlenemedi, client olarak sınıflandırıldı"
    inp = licenses.counts_from_analysis(_fake([_os("PRJ_SRV1", "server"), _os("XYZ", "client", note=note)]))
    assert inp.counts["os_server"] == 1 and inp.counts["os_client"] is None     # server rolü belli: adet yazılır; client tahmin yok
    assert any("manuel" in n for n in inp.notes)
    inp = licenses.counts_from_analysis(_fake([_os("PRJ_SRV1", "server", note=note), _os("X", "client")]))
    assert inp.counts["os_server"] is None and inp.counts["os_client"] == 1


# ---------------- zincir / görünüm ----------------

def test_chain_rules(an):
    assert [(s.from_v, s.to_v) for s in licenses.build_view(_with(an, "V8.1")).steps] == [("V8.x", "V9.1"), ("V9.x", "V10.0")]
    assert [(s.from_v, s.to_v) for s in licenses.build_view(_with(an, "V9.1")).steps] == [("V9.x", "V10.0")]
    assert licenses.build_view(_with(an, "V8.1")).chain_text == "V8.x → V9.1 → V10.0"


@pytest.mark.parametrize("fam", ["V7.1", "V6.5", None])
def test_empty_chain_note_and_confirm(an, fam):
    v = licenses.build_view(_with(an, fam))
    assert v.steps == [] and v.rows == []
    assert "Katalogda bu paket yok" in v.note and "belgelenmiş geçiş yolu yok" in v.note
    assert any(t == "Lisans upgrade yolu" for t, _ in v.confirm)
    assert not any("V9.x" in str(r) for r in v.rows)                     # ara adım uydurulmaz


def test_v10_no_step_no_confirm_about_chain(an):
    v = licenses.build_view(_with(an, "V10.0"))
    assert v.steps == [] and not any(t == "Lisans upgrade yolu" for t, _ in v.confirm)


def test_no_existing_license_says_so_and_confirm(an):
    v = licenses.build_view(_with(an, "V8.1"))
    assert not v.existing_given and v.rows
    assert all(r[7] == "girilmedi" for r in v.rows)
    assert any(t == "Mevcut lisanslar" for t, _ in v.confirm)
    assert any("Mevcut lisans girilmedi" in x for x in licenses.section_lines(v))
    assert all(r[8] == "belirlenmedi" or r[8].isdigit() for r in v.rows)


def test_existing_license_drives_required_qty(an):
    m = ManualInputs(existing_licenses={"os_server": {"qty": 3, "version": "V8.1"}, "es": 2})
    v = licenses.build_view(_with(an, "V8.1", m))
    assert v.existing_given and not any(t == "Mevcut lisanslar" for t, _ in v.confirm)
    srv = [r for r in v.rows if r[2] == "OS Server"]
    assert srv and all(r[3] == 3 and r[7] == "3 (V8.1)" and r[8] == "3 (mevcut lisans kadar)" for r in srv)
    assert {r[0] for r in srv} == {"V8.x → V9.1", "V9.x → V10.0"}
    es = [r for r in v.rows if r[2] == "Engineering AS/OS"]
    assert es and all(r[3] == 2 for r in es)
    row = next(r for r in srv if r[0] == "V9.x → V10.0")
    assert row[4] and row[5] and row[4] != row[5]                       # goods / online ayrı MLFB
    assert any(r[0] == "OS Server" and r[3] == "Kademe tablosunda" for r in v.existing_rows)


def test_po_existing_license_listed_with_note(an):
    v = licenses.build_view(_with(an, "V9.1", ManualInputs(as_rt_po="500", os_po="1.200")))
    got = {r[0]: r for r in v.existing_rows}
    assert got["OS PO"][1] == 1200 and "artabilir" in got["OS PO"][3]


# ---------------- çıktılar ----------------

def test_excel_sheet_present(an, tmp_path):
    m = ManualInputs(existing_licenses={"os_server": 2})
    p = write_excel(_with(an, "V8.1", m), tmp_path / "r.xlsx")
    with zipfile.ZipFile(p) as z:
        wb = z.read("xl/workbook.xml").decode("utf-8")
        s = z.read(f"xl/worksheets/sheet{SHEETS.index('Lisans_Upgrade') + 1}.xml").decode("utf-8")
    assert 'name="Lisans_Upgrade"' in wb
    # paylaşılan string tablosu varsa hücre metni orada
    with zipfile.ZipFile(p) as z:
        blob = s + (z.read("xl/sharedStrings.xml").decode("utf-8") if "xl/sharedStrings.xml" in z.namelist() else "")
    for needle in ("MLFB (goods)", "MLFB (online)", "Kaynak", "Katalog ST PCS 7 (2024), Update/upgrade packages",
                   "Mevcut lisans", "Gereken", "V8.x"):
        assert needle in blob
    assert "Katalog sayfası" not in blob and "Bölüm 16" not in blob and "Bolum 16" not in blob


def test_unused_packages_not_listed_and_lm_viewer_only_when_used(an):
    v = licenses.build_view(_with(an, "V8.1"))
    types = {r[2] for r in v.rows}
    assert "Logic Matrix Viewer" not in types               # demo: LM kurulu ama kullanılmıyor
    assert not types & {"BATCH Server", "Route Control", "Web Server", "Maintenance Station", "OS Single Station"}
    assert all(r[6] == licenses.CATALOG_SOURCE for r in v.rows)
    assert "Sayfa" not in licenses.COLUMNS and "Kaynak" in licenses.COLUMNS
    a = _with(an, "V8.1")
    a.lm_status = {"AS01": {"status": "kullanılıyor (instance)", "blocks": 1, "instances": 2, "wincc": 1}}
    lm = [r for r in licenses.build_view(a).rows if r[2] == "Logic Matrix Viewer"]
    assert lm and all(r[8] == "belirlenmedi" for r in lm)


def test_os_po_per_project_not_largest(an):
    from types import SimpleNamespace as NS
    a = _with(an, "V9.1")
    ops = [o for o in a.os_projects if o.info.path][:2]
    assert len(ops) == 2
    a.po = NS(os_po=1060, os_po_date=1.7e9, os_po_by_project={
        ops[0].info.path + "/Info.LicCount": (749, 1.7e9), ops[1].info.path + "/Info.LicCount": (1060, 1.7e9),
        "bilinmeyen/dizin/OS9/Info.LicCount": (0, 1.7e9)},
        as_po_exact=None, as_po_upper=None)
    bk = licenses.po_from_backup(a)["os_po"]
    assert bk["qty"] == 749 + 1060 and bk["values"] == [749, 1060]       # toplam ayrı; 0 değerli kopya yazılmaz
    assert f"{ops[0].info.name}: 749" in bk["text"] and f"{ops[1].info.name}: 1060" in bk["text"]
    assert "Info.LicCount:" in bk["text"] and "son OS compile" not in bk["text"] and "toplam 1809" in bk["text"]
    v = licenses.build_view(a)
    assert any("OS PO (OS projesi başına)" in x for x in licenses.section_lines(v))
    assert any(t == "OS PO" and "License Information" in act for t, act in v.confirm)


def test_full_report_has_license_section_word_does_not(an):
    full = build_document(_with(an, "V8.1"), full=True)
    assert "Gerekli upgrade lisansları" in [b.text for b in full if isinstance(b, Heading)]
    word = build_document(_with(an, "V8.1"), full=False)       # Word: tek kısa teklif ürün tablosu (kademe tabloları / bullet'lar yok)
    heads = [b.text for b in word if isinstance(b, Heading)]
    assert heads.count("Gerekli upgrade lisansları") == 1 and heads[-2:] == ["Teyit edilecek noktalar", "Referans dokümanlar"]
    assert not any(isinstance(b, Table) and b.headers[0] == "Paket" for b in word)
    for render in (render_html, render_markdown):
        assert "Gerekli upgrade lisansları" in render(_with(an, "V8.1"))


def test_license_section_has_no_forbidden_words(an):
    for fam in ("V8.1", "V9.1", "V7.1", None):
        for m in (ManualInputs(), ManualInputs(existing_licenses={"os_server": 2, "os_po": "100"})):
            doc = build_document(_with(an, fam, m), full=True)
            idx = next(i for i, b in enumerate(doc) if isinstance(b, Heading) and b.text == "Gerekli upgrade lisansları")
            nxt = next(i for i in range(idx + 1, len(doc)) if isinstance(doc[i], Heading))
            for b in doc[idx:nxt]:
                items = getattr(b, "items", None) or [getattr(b, "text", "")] + [str(c) for r in getattr(b, "rows", []) for c in r]
                assert all(confirm.is_clean(str(t)) for t in items), (fam, items)


def test_missing_existing_is_in_confirm_section(an):
    from pcs7_analyzer.report import _extra_confirm
    # ham madde: 'Mevcut lisanslar'; kullanıcı listesinde 'Kurulu yazılım ve lisans bilgisi' maddesine birleşir (mevcut lisanslar dahil)
    assert any(i.topic == "Mevcut lisanslar" for i in _extra_confirm(_with(an, "V8.1")))
    assert not any(i.topic == "Mevcut lisanslar" for i in _extra_confirm(_with(an, "V8.1", ManualInputs(existing_licenses={"es": 1}))))
    merged = [i for i in confirm_items(_with(an, "V8.1")) if i.key == "sw_license"]
    assert len(merged) == 1 and "mevcut lisanslar" in merged[0].action and merged[0].owner == "Müşteri"


# ---------------- V9.1 SP2 kuralı (Readme 4.4.1.3) ----------------

def test_v91_sp2_rule_texts():
    old = version_note("V8.2")
    assert "V9.1 SP2'den eski" in old and "sıfırdan kurulur" in old
    v91 = version_note("V9.1")
    assert "servis paketini SIMATIC Manager'dan kontrol et" in v91 and "V9.1 SP1" in v91
    assert "V9.1'den eski" not in old + v91
    assert confirm.is_clean(old) and confirm.is_clean(v91)
    assert "sıfırdan" not in version_note("V10.0")


def test_v91_prep_list_asks_sp_check(an):
    items91 = prep_list(_with(an, "V9.1"))
    assert any("servis paketini SIMATIC Manager'dan kontrol et" in x for x in items91)
    items81 = prep_list(_with(an, "V8.1"))
    assert any("V9.1 SP2'den eski" in x for x in items81) and not any("V9.1'den eski" in x for x in items81)


# ---------------- OS Server / Client her zaman listelenir ----------------

def _view_with_roles(an, roles, fam="V8.1"):
    a = _with(an, fam)
    a.os_projects = [_os(f"P{i}", r) for i, r in enumerate(roles)]
    return licenses.build_view(a)


def test_os_packages_listed_with_belirlenmedi_when_roles_unknown(an):
    v = _view_with_roles(an, ["client"])            # rol belirsiz -> sayı yok
    for step in ("V8.x → V9.1", "V9.x → V10.0"):
        types = {r[2]: r for r in v.rows if r[0] == step}
        assert "OS Server" in types and "OS Client / SFC Visualization" in types
        assert types["OS Server"][8] == "belirlenmedi" and types["OS Server"][4]       # MLFB dolu
    assert sum(1 for t, _ in v.confirm if t == "Lisans adetleri") == 1
    assert "OS Server" in dict(v.confirm)["Lisans adetleri"]
    assert not any(r[2] == "OS Single Station" for r in v.rows)


def test_os_counts_known_and_single(an):
    v = _view_with_roles(an, ["server", "standby", "client", "client", "client", "single"])
    got = {r[2]: r[8] for r in v.rows if r[0] == "V9.x → V10.0"}
    assert got["OS Server"] == "2" and got["OS Client / SFC Visualization"] == "3" and got["OS Single Station"] == "1"


def test_no_method_or_sp2_text_in_section(an):
    v = _view_with_roles(an, ["server"])
    blob = " ".join(licenses.section_lines(v))
    assert "ayrı SP2" not in blob and "aynı lisansları" not in blob and "girdi sayımı" not in blob.lower()
    assert not any(r[2] == "Logic Matrix Viewer" for r in v.rows)           # LM kullanılmıyor


def test_clean_source():
    assert licenses.clean_source("749 (kaynak: Info.LicCount, 2025-01-02)") == "749 (2025-01-02)"
    assert licenses.clean_source("12 (kaynak: backup MELDOM instance sayımı, driver hariç)") == "12"
    assert "kaynak" not in licenses.clean_source("5 (kaynak: x)")
