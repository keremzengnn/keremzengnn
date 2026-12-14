"""Senaryo tabanlı teklif testi (tamamen sentetik): 14 proje şekli × müşteri isteri varyantları; aracın teklif kalemleri
kuralla tanımlı beklenen teklifle karşılaştırılır (tests/offer_scenarios.py). Ayrıca Q1 (SIS FB tanımı) ve Q3 (saha arayüzü /
ağ bileşeni halefi ürün listesine girmez) kullanıcı kararları."""
import re

import pytest

import offer_scenarios as sc
from pcs7_analyzer import pricing


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    return sc.evaluate(tmp_path_factory.mktemp("scn"))


@pytest.fixture(scope="module")
def analyses(tmp_path_factory):
    root = tmp_path_factory.mktemp("scn_an")
    return {s.name: sc.analyze(sc.build(root, s)) for s in sc.SHAPES}


def test_at_least_12_shapes_and_variants():
    assert len(sc.SHAPES) >= 12
    assert {s.version for s in sc.SHAPES} >= {"V7.1", "V8.0", "V8.1", "V9.0", "V9.1"}
    assert all(sc.variants(s)[0].answers == {} for s in sc.SHAPES)          # her şekil: önce formsuz (aynen upgrade)
    assert all(len(sc.variants(s)) >= 3 for s in sc.SHAPES)


def test_every_scenario_matches_expected_offer(results):
    """Kapsama %100, adet tuttu, fazla kalem yok (kural yok / adet yanlış / fazla / veri yok farkı yok)."""
    bad = [(r["senaryo"], r["varyant"], r["farklar"]) for r in results if r["farklar"]]
    assert not bad, sc.summary_md([r for r in results if r["farklar"]])


def test_scenario_station_counts_read_back(analyses):
    """Üretecin şekli analizden aynen geri okunur (beklenen teklifin girdisi doğru)."""
    from pcs7_analyzer.licenses import counts_from_analysis
    for s in sc.SHAPES:
        c = counts_from_analysis(analyses[s.name]).counts
        exp = sc.counts(s)
        assert c["es"] == exp["es"], s.name
        assert (c["os_server"] or 0) == exp["os_server"], s.name
        assert (c["os_client"] or 0) == exp["os_client"], s.name
        assert (c["os_single"] or 0) == exp["os_single"], s.name


def test_empty_form_equals_formless(analyses):
    from pcs7_analyzer.isterler import Isterler
    an = analyses["S04_red_srv_client_ph_v81"]
    a = pricing.build_draft(an, {})
    b = pricing.build_draft(an, {}, isterler=Isterler())
    assert [(p.mlfb, p.qty) for p in a.products] == [(p.mlfb, p.qty) for p in b.products]
    assert [e.desc for e in a.engineering] == [e.desc for e in b.engineering]


# --- Q1: SIS FB tanımı -------------------------------------------------------------------------------------------------
def _num(desc: str, label: str) -> int:
    m = re.search(rf"{label} (\d+)", desc)
    return int(m.group(1)) if m else 0


def test_sis_fb_only_f_category_custom_blocks(analyses):
    """SIS FB = yalnız F-System kategorili Siemens dışı FB'ler; F-System'li AS'teki integratör FB'leri custom FB sayılır.
    Proje upgrade ve block değişimi satırlarındaki sayılar ile custom block kontrol listesi tutarlı ve çakışmasız."""
    s = next(x for x in sc.SHAPES if x.name == "S10_f_system_custom_v81")
    d = pricing.build_draft(analyses[s.name], {})
    rows = {e.id: e for e in d.engineering}
    for rid in ("proje_upgrade", "blok_degisim"):
        assert _num(rows[rid].desc, "custom FB") == s.custom, rows[rid].desc
        assert _num(rows[rid].desc, "SIS FB") == s.sis, rows[rid].desc
    ck = rows["custom_kontrol"].desc
    sis_part = re.search(r"SIS ([^-)]*)", ck).group(1)
    assert sorted(re.findall(r"FB\d+", sis_part)) == sorted(f"FB{3000 + k}" for k in range(s.sis))
    assert not set(re.findall(r"FB\d+", sis_part)) & {f"FB{2000 + k}" for k in range(s.custom)}
    sis, pcs = pricing.fb_sets(analyses[s.name])
    assert len(sis) == s.sis and len(pcs) == s.custom and not set(sis) & set(pcs)
    # Header'sız ve tanınmayan author'lu FB'ler custom FB sayısına / listesine girmez (kullanıcı kararı 2026-12-14)
    assert s.others and not {f"FB{4000 + k}" for k in range(2 * s.others)} & set(re.findall(r"FB\d+", ck + rows["custom_kontrol"].note))
    cats = {x.category for b in analyses[s.name].as_folders for x in b.custom_blocks}
    assert {"Header'sız", "Tanınmayan author"} <= cats                    # analizde ayrı kategori olarak duruyor


def test_custom_fb_in_f_system_as_is_not_sis(analyses):
    """F-System'li AS'te F kategorisi olmayan custom FB SIS sayılmaz (eski kural: AS'te F-System varsa tümü SIS)."""
    s = next(x for x in sc.SHAPES if x.name == "S02_tek_as_2single_v82_sis")
    d = pricing.build_draft(analyses[s.name], {})
    up = next(e for e in d.engineering if e.id == "proje_upgrade").desc
    assert _num(up, "SIS FB") == s.sis and _num(up, "custom FB") == s.custom


# --- Q3: saha arayüzü / ağ bileşeni halefi ------------------------------------------------------------------------------
def test_field_interface_successor_not_product_line(analyses):
    an = analyses["S11_cfu_halef_v91"]
    d = pricing.build_draft(an, {})
    assert not [p for p in d.products if p.mlfb.replace(" ", "").startswith("6ES76555")]
    assert not [p for p in d.products if p.group in (pricing.GROUP_HW, pricing.GROUP_HW_SUCC)]
    notes = [(k, v) for k, v in d.ister_notes if k.startswith("Halef (")]
    assert notes and "6ES7 655-5PX11-1XX0" in notes[0][1] and "ekip seçer" in notes[0][1]
    conf = [a for t, a in d.confirm if t.startswith("Halef (")]
    assert conf and "Halef: 6ES7 655-5PX11-1XX0" in conf[0] and "ekip seçer" in conf[0]
    assert not any(t.startswith("Halef:") for t, _a in d.confirm)          # 'halef belirlenemedi' teyidine girmez
    assert any(r[0] == "Müşteri isteri" and r[1].startswith("Halef (") for r in pricing._basis_rows(d))
    assert "Uzak I/O istasyonlarında güncelleme." not in d.technical.out_of_scope


def test_as_side_successor_still_product_line(analyses, monkeypatch):
    """AS-yan donanımı (CPU / CP / IM / I/O) halefi: mevcut davranış (MLFB'li satır, kaynak Dayanak'ta)."""
    from pcs7_analyzer import mlfb_info
    an = analyses["S11_cfu_halef_v91"]
    m = next(x for x in an.hw_matches if x.kind == "modül" and "6ES7 655" in x.order)
    monkeypatch.setattr(m, "order", "6ES7 321-1BH01-0AA0", raising=False)
    monkeypatch.setattr(mlfb_info, "_successors", lambda: {mlfb_info.norm("6ES7 321-1BH01-0AA0"):
                                                             [("6ES7 321-1BH02-0AA0", "Test doküman")]})
    d = pricing.build_draft(an, {})
    sx = [p for p in d.products if p.group == pricing.GROUP_HW_SUCC]
    assert len(sx) == 1 and sx[0].mlfb == "6ES7 321-1BH02-0AA0" and "Test doküman" in sx[0].reason


# --- Yeni kurallar ------------------------------------------------------------------------------------------------------
def test_redundant_pair_upgrade_mode_no_redundancy_line(analyses):
    d = pricing.build_draft(analyses["S03_red_srv_client_v91"], {})
    assert not [p for p in d.products if "Redundancy" in p.desc]
    assert [p.qty for p in d.products if "OS Server Upgrade" in p.desc] == [2]
    assert any(n.startswith("Redundant OS server: 1 standby") for n in d.info_notes)


def test_ph_pc_station_gets_ph_is_upgrade_and_full_ph_basic(analyses):
    an = analyses["S04_red_srv_client_ph_v81"]
    d = pricing.build_draft(an, {})
    ph = {p.mlfb: p.qty for p in d.products if "PH/IS" in p.desc}
    assert ph == {"6ES7652-7AX58-2YK0": 1, "6ES7652-7AX78-2YK0": 1}        # V8.x kademesi: katalogdaki V8.x→V9.0 paketi
    d = pricing.build_draft(an, {"fiyatlama_lisans_modu": "tam"})
    assert [(p.mlfb, p.qty) for p in d.products if "Process Historian" in p.desc] == [("6ES7652-7BX78-2YH0", 1)]


def test_web_server_basic_one_and_client_packs_left_to_team(analyses):
    from pcs7_analyzer.isterler import Isterler
    an = analyses["S05_srv_client_tekcpu_v90"]
    ist = Isterler(values={"web_server": True, "os_mimarisi": "değişecek", "hedef_web_client_adet": 7})
    d = pricing.build_draft(an, {}, isterler=ist)
    assert [(p.mlfb, p.qty) for p in d.products if "Web Server" in p.desc] == [("6ES7658-2GX78-2YH0", 1)]
    assert any(t == "Ürün seçimi: Web client lisansı" for t, _a in d.confirm)
    assert any(k == "Web client" and "7 Web client" in v for k, v in d.ister_notes)


def test_po_pack_rule():
    """İhtiyaç = PO × (1 + rezerv) − pakete dahil PO, 100'e yukarı; 1000'lik + 100'lük (gerçek tekliflerden; bkz. DECISIONS)."""
    assert pricing.po_need(932, 0.2, 0) == 1200 and pricing.po_packs(1200) == (1, 2)        # AS
    assert pricing.po_need(931, 0.2, 100) == 1100 and pricing.po_packs(1100) == (1, 1)      # OS kurulum başına
    assert pricing.po_need(3358, 0.2, 100) == 4000 and pricing.po_packs(4000) == (4, 0)
    assert pricing.po_need(541, 0.2, 250) == 400 and pricing.po_packs(400) == (0, 4)        # ES Single Station 250 dahil
    assert pricing.po_need(50, 0.2, 100) == 0 and pricing.po_packs(0) == (0, 0)
    assert pricing._po_reserve({}) == 0.2 and pricing._po_reserve({"teklif_po_rezerv": "%10"}) == 0.1
    assert pricing._po_reserve({"teklif_po_rezerv": "0,3"}) == 0.3 and pricing._po_reserve({"teklif_po_rezerv": "x"}) == 0.2


def test_po_lines_only_when_new_licenses(analyses):
    from pcs7_analyzer.isterler import Isterler
    an = analyses["S03_red_srv_client_v91"]
    up = pricing.build_draft(an, {})
    assert not [p for p in up.products if p.kind == "PO paketi"]                 # yalnız upgrade: PO satırı yok
    assert any(t == "PO paketleri" for t, _a in up.confirm)
    tam = pricing.build_draft(an, {}, isterler=Isterler(values={"lisans_modu": "tam", "es_lisans_tipi": "AS/OS Engineering"}))
    po = {p.mlfb: p.qty for p in tam.products if p.kind == "PO paketi"}
    assert po == {"6ES7653-2BB00-0XH5": 1, "6ES7653-2BA00-0XH5": 2, "6ES7658-2XB00-0XH0": 2, "6ES7658-2XA00-0XH0": 2}
    assert any(r[0] == "Müşteri isteri" and r[1] == "PO paketleri" and "Rezerv %20" in r[2] for r in pricing._basis_rows(tam))
    tam10 = pricing.build_draft(an, {"teklif_po_rezerv": "10"}, isterler=Isterler(values={"lisans_modu": "tam"}))
    assert {p.mlfb: p.qty for p in tam10.products if p.kind == "PO paketi"}.get("6ES7653-2BB00-0XH5") is None   # 932×1.1−250=776


@pytest.mark.parametrize("shape,ev", [("S03_red_srv_client_v91", "SfcRtBase"), ("S12_buyuk_h_v82", "FB300"),
                                      ("S05_srv_client_tekcpu_v90", None)])
def test_sfc_visualization_new_licenses_no_qty(analyses, shape, ev):
    """Tam / hedef konfig: SFC Visualization ürün satırı yok; kanıt (SfcRtBase veya FB300 instance) varsa teyit + üst sınır
    (client + single) Dayanak'ta, kaynak [7] 6.3; kanıt yoksa madde yok. Upgrade modu değişmez."""
    from pcs7_analyzer.isterler import Isterler
    an = analyses[shape]
    s = next(x for x in sc.SHAPES if x.name == shape)
    for ist in (Isterler(values={"lisans_modu": "tam"}),
                Isterler(values={"os_mimarisi": "değişecek", "hedef_os_client_adet": s.clients + 1})):
        d = pricing.build_draft(an, {}, isterler=ist)
        assert not [p for p in d.products if "SFC Visualization V10" in p.desc]       # Client/SFC upgrade paketi değil
        notes = [v for k, v in d.ister_notes if k == "SFC Visualization"]
        conf = [a for t, a in d.confirm if t == "SFC Visualization adedi"]
        if ev is None:
            assert not notes and not conf
            continue
        n = ist.target_counts().get("os_client", s.clients) + s.singles
        assert notes and ev in notes[0] and f"= {n} (adet ekip belirler)" in notes[0] and "[7] Licenses V10.0, 6.3" in notes[0]
        assert conf and f"üst sınır {n}" in conf[0]
    up = pricing.build_draft(an, {})                                       # upgrade modu: eski kural
    assert not [v for k, v in up.ister_notes if k == "SFC Visualization"]
    assert not [p for p in up.products if "SFC Visualization V10" in p.desc]
    if ev == "SfcRtBase":
        assert any(t == "SFC Visualization lisansı" and "upgrade paketiyle" in a for t, a in up.confirm)


def test_po_note_carries_sources(analyses):
    from pcs7_analyzer.isterler import Isterler
    d = pricing.build_draft(analyses["S03_red_srv_client_v91"], {}, isterler=Isterler(values={"lisans_modu": "tam"}))
    note = next(v for k, v in d.ister_notes if k == "PO paketleri")
    assert "[1] Software update V10.0 SP2, 4.3" in note and "FAQ 38855207" in note and "minimum PO" in note
    assert any(t == "PO paketi rezervi" and "FAQ 38855207" in a for t, a in d.confirm)


def test_es_license_type_from_form(analyses):
    from pcs7_analyzer.isterler import Isterler
    an = analyses["S03_red_srv_client_v91"]
    d = pricing.build_draft(an, {}, isterler=Isterler(values={"lisans_modu": "tam", "es_lisans_tipi": "AS/OS Engineering"}))
    assert any(p.mlfb == "6ES7658-5AX78-0YH5" for p in d.products)
    assert not any(p.mlfb == "6ES7651-5AA78-0YH0" for p in d.products)
    d = pricing.build_draft(an, {}, isterler=Isterler(values={"lisans_modu": "tam"}))
    assert any(p.mlfb == "6ES7651-5AA78-0YH0" for p in d.products)
