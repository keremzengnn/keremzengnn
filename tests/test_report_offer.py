"""Rapor / Excel lisans ve opsiyon tabloları teklif girdilerinden (offer.rules) beslenir; teklif hatasında eski görünüm.
İstasyon sayıları satırı rapor ve envanterde aynı biçimde."""
from __future__ import annotations

from collections import Counter

import pytest

from pcs7_analyzer import report
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import build_workbook
from pcs7_analyzer.readiness import is_h_cpu, station_counts, station_counts_text
from pcs7_analyzer.report import Heading, Table, build_document


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("offer_demo")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def _section(doc, title):
    i = next(i for i, b in enumerate(doc) if isinstance(b, Heading) and b.text == title)
    j = next((k for k in range(i + 1, len(doc)) if isinstance(doc[k], Heading) and doc[k].level == 1), len(doc))
    return doc[i:j]


def test_license_table_rows_equal_offer_items(an):
    oi = report.offer_inputs(an)
    if oi is None:
        pytest.skip("teklif paketi bu çalışmada yüklenemedi (fallback testi ayrı)")
    sec = _section(build_document(an, full=True), "Gerekli upgrade lisansları")
    rows = [r for b in sec if isinstance(b, Table) and b.headers == report.OFFER_HEADERS for r in b.rows]
    want = [[p.item_group or "-", p.mlfb or "-", str(p.qty) if p.qty is not None else "-", p.desc]
            for p in oi.items if not (p.kind == "HW değişimi" and not p.mlfb)]
    assert rows[:len(want)] == want
    assert not any(isinstance(b, Table) and b.headers and b.headers[0] == "Paket" for b in sec)   # kademe tablosu Excel'de
    wb = build_workbook(an)
    sh = next(s for s in wb.sheets if s["name"] == "Lisans_Upgrade")
    flat = [[getattr(c, "value", c) for c in r] for r in sh["rows"]]
    assert ["Item Group", "Ürün", "MLFB", "Adet", "Finding ID"] in flat
    assert any(r[:3] == [oi.items[0].item_group, oi.items[0].desc, oi.items[0].mlfb] for r in flat)


def test_fallback_when_offer_fails(an, monkeypatch):
    import pcs7_analyzer.offer.rules as rules

    def boom(*a, **k):
        raise RuntimeError("yarım")
    monkeypatch.setattr(rules, "build_offer_inputs", boom)
    report._OFFER_CACHE.clear()
    try:
        assert report.offer_inputs(an) is None
        sec = _section(build_document(an, full=True), "Gerekli upgrade lisansları")
        assert any(isinstance(b, Table) and b.headers[0] == "Paket" for b in sec)          # eski kademe görünümü
        rows = report.required_setup_rows(an)
        assert rows and all(r[2] == "-" for r in rows if not r[0].startswith("Tanınmayan"))
        build_workbook(an)                                                               # çökme yok
    finally:
        report._OFFER_CACHE.clear()


def test_options_table_in_html_and_excel_not_in_word(an):
    word = build_document(an, full=False)
    assert not any(isinstance(b, Table) and b.headers == report.SETUP_HEADERS for b in word)   # Word kısa: setup detayı yok
    full = build_document(an, full=True)
    t = next(b for b in full if isinstance(b, Table) and b.headers == report.SETUP_HEADERS)
    assert t.caption == ""                                                               # numarasız (Tablo 1-6 bozulmaz)
    sh = next(s for s in build_workbook(an).sheets if s["name"] == "Setup_Addon")
    assert sh["rows"][0][:3] == report.SETUP_HEADERS
    assert [r[0] for r in sh["rows"][1:]] == [r[0] for r in t.rows]
    assert "Gerekli setup ve add-on'lar" not in [getattr(b, "text", "") for b in word]


def test_station_counts_text():
    c = station_counts(Counter({"server (arşiv var)": 1, "server": 1, "standby": 1, "single": 2, "client": 5}), True, True)
    assert station_counts_text(c) == "ES 1 · Server 2 (redundant) · Standby 1 · Single 2 · Client 5"
    assert c["h_os_pc"] == 5                       # sayı teklif Dayanak bilgisi için tutulur, satırda yazılmaz
    assert station_counts_text(station_counts(Counter({"client": 2}), False)) == "Client 2"
    assert is_h_cpu("6ES7 417-4HT14-0AB0") and is_h_cpu("6ES7 410-5HX08-0AB0") and not is_h_cpu("6ES7 416-3ES07-0AB0")


def test_prep_list_has_no_staged_path_repeat(an):
    assert not any(x.startswith("İç prosedür yolu") for x in report.prep_list(an))
