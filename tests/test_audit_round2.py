"""Denetim turu 2: kontrol / rapor / teklif düzeltmeleri (sentetik; müşteri verisi yok)."""
import copy
import dataclasses
from types import SimpleNamespace as NS

import pytest

from pcs7_analyzer import pricing, report
from pcs7_analyzer.checks import get_check
from pcs7_analyzer.parsers.subblk import CAT_CUSTOM, CAT_FSYS, CAT_HEADERLESS, CAT_PROTECTED_NON_SIEMENS, CAT_UNKNOWN_AUTHOR


def _cb(num, cat, name="", author="XY"):
    return NS(kind="FB", number=num, name=name or f"BLK{num}", family="", author=author, lang=3, version="1.0", instances=1,
              headerless=False, category=cat)


def _folder(label, blocks):
    return NS(as_label=label, info=NS(project="P1", dbf="P1/SUBBLK.DBF", path="P1"), custom_blocks=blocks, unknown_authors=[],
              memo_available=True, counts={"FB": 10})


# ------------------------------------------------------------------ BLK_CUSTOM sayısı = tek tanım
def test_blk_custom_counts_by_category_and_total_unique():
    shared = [_cb(1000, CAT_CUSTOM), _cb(1001, CAT_PROTECTED_NON_SIEMENS)]
    f1 = _folder("AS01", shared + [_cb(2000, CAT_FSYS), _cb(3000, CAT_HEADERLESS, name=""), _cb(3001, CAT_UNKNOWN_AUTHOR)])
    f2 = _folder("AS02", [copy.copy(x) for x in shared])
    an = NS(as_folders=[f1, f2])
    c = get_check("BLK_CUSTOM")
    fs = c.func(c, an)
    assert "AS01: 2 custom FB + 1 SIS FB (F-System) + 2 header'sız / tanınmayan author'lu block" in fs[0].detail
    assert "AS02: 2 custom FB:" in fs[1].detail
    # toplam AS'ler arası tekil (pricing.fb_sets / custom_fb_count): 2, AS başına toplamı (4) değil
    assert "Toplam custom FB (AS'ler arası tekil): 2." in fs[0].detail
    from pcs7_analyzer.analyze import custom_fb_count
    assert custom_fb_count(an) == 2


def test_lib_apl_v8_helper_error_goes_to_warnings(monkeypatch):
    from pcs7_analyzer import checks
    an = NS(block_folders=[NS(as_label="AS01", libraries={"APL": {"AdvLib81": 3}})], warnings=[])
    monkeypatch.setattr(checks, "lib_apl_multi_as", lambda c, a: (_ for _ in ()).throw(RuntimeError("boom")))
    c = get_check("LIB_APL_V8")
    fs = c.func(c, an)
    assert len(fs) == 1 and any("LIB_APL_V8" in w and "boom" in w for w in an.warnings)


# ------------------------------------------------------------------ rapor
def test_first_sentence_never_ends_with_label():
    d = ("APL: 22 tip (MOD_PAL0 ×380, MOD_PAL1 ×12, MOD_PAL2 ×10 …(+14)); Basis: 10 tip (MOD_PAL0 ×380 MOD_PAL1 ×12 MOD_PAL2 ×10 "
         "MOD_PAL3 ×9 MOD_PAL4 ×8 MOD_PAL5 ×7 MOD_PAL6 ×6)")
    for n in range(8, 24):
        out = report._first_sentence(d, n)
        assert not out.replace(" …", "").rstrip().endswith(":"), (n, out)


def test_project_line_shows_class_even_when_reasons_unconfirmed():
    pc = NS(label="Standart dışı", reasons=["x"], metrics={"confirmed": False})
    assert report.project_line(NS(project_class=pc)) == "**Proje:** Standart dışı."
    pc2 = NS(label="Standart dışı", reasons=["a", "b"], metrics={"confirmed": True})
    assert report.project_line(NS(project_class=pc2)) == "**Proje:** Standart dışı (a; b)."


def test_display_labels_and_title_name():
    assert report.display_lib("custom/unknown") == "Custom / tanınmayan author"
    assert report.display_author("(no header)") == "header'sız" and report.display_author("BM") == "BM"
    assert report.title_name("tesis_") == "TESİS" and report.title_name("_ab_cd__") == "AB_CD"
    assert report.title_name("ışık") == "IŞIK"


def _st(name, kind, cpus=(), unread=False):
    return NS(project="P1", name=name, kind=kind, cpus=list(cpus), inventory={}, hw_unread=unread, source="x/1.s7h")


def test_released_all_ok_not_claimed_for_unsure_hw():
    an = NS(stations=[_st("AS01", "cfg"), _st("AS02", "s7h")], findings=[], blockmap=None)
    txt = report._released_all_ok(an, "V10.0 SP2")
    assert txt.startswith("Kesin okunan station'ların modüllerinin tümü") and "Tüm modüller" not in txt
    sure = NS(stations=[_st("AS01", "cfg")], findings=[], blockmap=None)
    assert report._released_all_ok(sure, "V10.0 SP2").startswith("Tüm modüller")


def test_visible_warnings_matches_appendix_filter():
    an = NS(warnings=["a/b.dbf: okunamadı", "başka uyarı"], unknown=NS(entries=[NS(path="a/b.dbf", reason="okunamadı")]))
    assert report.visible_warnings(an) == ["başka uyarı"]


def test_unread_note_without_internal_file_name():
    an = NS(stations=[_st("AS01", "hobject", unread=True)])
    assert ".s7h" not in report.unread_note(an)


def test_near_released_direction():
    from pcs7_analyzer.mlfb_info import near_released
    assert near_released("6ES7 655-5PX11-0XX0") == ["6ES76555PX111XX0"]     # daha yeni varyant: halef olabilir
    assert near_released("6ES7 655-5PX11-2XX0") == []                       # Released'taki -1XX0 daha eski: halef değil


# ------------------------------------------------------------------ teklif
@pytest.fixture(scope="module")
def demo_an(tmp_path_factory):
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.demo import build_demo_project
    from pcs7_analyzer.source import open_source
    root = build_demo_project(tmp_path_factory.mktemp("demo"))
    with open_source(root, lambda m: None) as s:
        return analyze_source(s, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


def _with_lm(monkeypatch):
    real = pricing.licenses.counts_from_analysis

    def fake(an):
        r = real(an)
        flags = [f for f in r.flags if f[0] != "Logic Matrix"] + [("Logic Matrix", "var (kullanılıyor)", "test")]
        return dataclasses.replace(r, flags=flags)
    monkeypatch.setattr(pricing.licenses, "counts_from_analysis", fake)


def test_logic_matrix_viewer_written_in_full_mode(demo_an, monkeypatch):
    _with_lm(monkeypatch)
    d = pricing.build_draft(demo_an, {"fiyatlama_lisans_modu": "tam"})
    assert any(p.mlfb.startswith("6ES7658-1JB78") for p in d.products)
    assert any("Logic Matrix Viewer" in t for t, _a in d.confirm)


def test_safety_matrix_from_installed_software_only(demo_an):
    base = pricing.build_draft(demo_an, {})
    assert not any(p.mlfb.startswith("6ES7833-1SM63") for p in base.products)
    an2 = copy.copy(demo_an)
    an2.global_features = ["Safety Matrix"]
    d = pricing.build_draft(an2, {})
    row = [p for p in d.products if p.mlfb.startswith("6ES7833-1SM63")]
    assert row and row[0].qty is None and any("Safety Matrix" in t for t, _a in d.confirm)
    # block klasörü özelliği artık kanıt değil
    an3 = copy.copy(demo_an)
    an3.block_folders = [copy.copy(b) for b in demo_an.block_folders]
    for b in an3.block_folders:
        b.features = list(b.features) + ["Safety Matrix"]
    assert not any(p.mlfb.startswith("6ES7833-1SM63") for p in pricing.build_draft(an3, {}).products)


def test_redconnect_info_counts_es(demo_an, monkeypatch):
    real = pricing.licenses.counts_from_analysis

    def fake(an):
        r = real(an)
        return dataclasses.replace(r, counts={**r.counts, "os_server": 1, "os_single": 1, "es": 1})
    monkeypatch.setattr(pricing.licenses, "counts_from_analysis", fake)
    monkeypatch.setattr("pcs7_analyzer.readiness.is_h_station", lambda s: True)
    txt = pricing._redconnect_info(demo_an)
    if txt:                       # demo'da proses station varsa
        assert "OS PC sayısı: 3 (OS server / single + ES)" in txt


def test_po_rows_use_existing_counts_source(demo_an, monkeypatch):
    """Hedef farkı: PO kurulum sayısı tam lisans satırıyla aynı 'mevcut' kaynağından (manuel giriş > backup)."""
    from pcs7_analyzer import isterler
    monkeypatch.setattr(pricing, "_po_needs", lambda an: {"os": [300]})
    monkeypatch.setattr(isterler, "existing_counts", lambda an: {"os_server": 0, "os_single": 5, "os_client": 0, "es": 1})
    ist = NS(target_counts=lambda: {"os_single": 7})
    inotes = []
    pricing._po_rows(demo_an, {}, ist, "upgrade", [], inotes, [])
    txt = " ".join(t for _a, t in inotes)
    assert "2 yeni OS kurulumu (hedef)" in txt            # 7 - 5 (formdaki mevcut), backup sayısı değil
