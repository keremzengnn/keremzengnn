"""Uçtan uca mock müşteri akışı (tamamen sentetik, tests/mock_customer.py): müşteri backup'ı -> paketleme (--collect) ->
paket ve orijinal analiz (çıktılar aynı) -> analiz + envanter + teklif + yol haritası + Word / Excel -> QA 0 hata ->
çıktılar GROUND TRUTH ile aynı (station / H / CPU / istasyon sayıları / PO / custom-SIS FB / APL / Released / haberleşme /
upgrade paketleri). Ayrıca teklif varyantları (ister formu) ve alt komutlar; bu turda düzeltilen genel kuralların regresyonları."""
import json
import re
from pathlib import Path
from types import SimpleNamespace as N

import pytest

import mock_customer as mc
import offer_scenarios as osc
from pcs7_analyzer import cli, pricing
from pcs7_analyzer.outdiff import compare_outputs

QUIET = dict(log=lambda m: None)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """Her senaryo: backup üret, paketle, orijinal + paket analizi. {ad: (gt, backup, orig çıktı, paket çıktı, paket zip)}."""
    root = tmp_path_factory.mktemp("e2e")
    out = {}
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("APPDATA", str(root / "appdata"))
        from pcs7_analyzer import settings
        mp.setattr(settings, "offer_template_dirs", lambda: [])
        for s in mc.SCENARIOS:
            d = root / s.name
            bk, gt = mc.build(d / "src", s)
            pkt = cli.run(bk, d / "paket", collect=True, **QUIET)
            cli.run(bk, d / "orig", **QUIET)
            cli.run(pkt, d / "pkt", **QUIET)
            out[s.name] = (gt, bk, d / "orig", d / "pkt", pkt)
    return out


def _qa_errors(folder: Path) -> list[str]:
    txt = (folder / "qa_report.md").read_text(encoding="utf-8")
    return [ln for ln in txt.splitlines() if ln.startswith("| HATA")]


def test_catalog_has_12_plus_varied_scenarios():
    assert len(mc.SCENARIOS) >= 12
    cpus = {a.cpu for s in mc.SCENARIOS for a in s.as_list}
    assert cpus >= {"h410", "h414", "s410", "s414", "s300", "et200s"}
    assert {s.version for s in mc.SCENARIOS} >= {"V8.1", "V8.2", "V9.0", "V9.1"}
    md = mc.catalog_md()
    assert md.count("\n") >= len(mc.SCENARIOS) + 2 and "M14" in md


@pytest.mark.parametrize("name", [s.name for s in mc.SCENARIOS])
def test_customer_flow(runs, name):
    gt, _bk, orig, pkt, pkt_zip = runs[name]
    assert pkt_zip.suffix == ".zip" and pkt_zip.stat().st_size > 0
    for f in ("rapor.json", "rapor.html", "rapor.md", "rapor.xlsx", "rapor.docx", "envanter.xlsx", "envanter_ozet.json",
              "findings.json", "report_ir.json", "teklif_taslak.xlsx", "teklif_dayanak.xlsx", "yol_haritasi.html",
              "index.html", "qa_report.md"):
        assert (orig / f).is_file(), f
    rows, _ = compare_outputs(orig, pkt)              # paket (yalnız okunan dosyalar + manifest) = orijinal backup
    assert not rows, [(r.section, r.key, r.a, r.b) for r in rows]
    assert not _qa_errors(orig), _qa_errors(orig)
    bad = mc.check_outputs(orig, gt)
    assert not bad, bad
    log = (orig / "log.txt").read_text(encoding="utf-8")
    assert "üretilemedi" not in log and "Traceback" not in log


OFFER_SCENARIOS = ("M01_cok_as_karma", "M02_red_srv_20_client", "M03_ph_arsiv_cas", "M04_karisik_library", "M13_es_srv_farki",
                   "M14_cok_istasyon_tek_proje")


def _shape(s: mc.Spec) -> osc.Shape:
    o = s.os
    return osc.Shape(s.name, s.version, n_as=len(s.as_list), servers=o.servers, redundant=o.redundant, clients=o.clients,
                     singles=o.singles, es=s.es, ph=bool(s.ph), as_po=sum(a.as_po for a in s.as_list), os_po=o.os_po)


@pytest.mark.parametrize("name", OFFER_SCENARIOS)
def test_offer_variants_match_rule(tmp_path, monkeypatch, name):
    """Formsuz / tam lisans / hedef konfigürasyon / opsiyon varyantları: teklif kalemleri kuralla beklenenle aynı."""
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])
    s = mc.by_name(name)
    bk, _ = mc.build(tmp_path, s)
    an = osc.analyze(bk)
    sh = _shape(s)
    for v in osc.variants(sh):
        r = osc.compare(osc.tool_items(an, v), osc.expected(sh, v))
        assert not r["farklar"], (v.name, r["farklar"])


def test_subcommands_on_customer_zip(tmp_path, monkeypatch):
    """Müşteri zip'i üzerinde: isterler-formu, analiz, qa, ikinci sürüm + --compare-to (revizyon + çıktı farkı), fark,
    compare, envanter, keşif, teklif (dolu ister formuyla)."""
    from pcs7_analyzer import settings
    from pcs7_analyzer.isterler import write_form
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])
    s = mc.by_name("M13")
    bk, _ = mc.build(tmp_path / "a", s)
    z = mc.zip_backup(bk, tmp_path / "musteri.zip")
    assert cli.main(["isterler-formu", "-o", str(tmp_path / "form.xlsx")]) == 0
    r1 = tmp_path / "r1"
    assert cli.main([str(z), "-o", str(r1)]) == 0
    assert cli.main(["qa", str(r1)]) == 0
    bk2, _ = mc.build(tmp_path / "b", mc.replace(s, os=mc.replace(s.os, clients=6)))
    r2 = tmp_path / "r2"
    assert cli.main([str(bk2), "-o", str(r2), "--compare-to", str(r1)]) == 0
    assert (r2 / "revizyon.md").is_file() and (r2 / "cikti_farki.md").is_file()
    assert "Client 6" in (r2 / "cikti_farki.md").read_text(encoding="utf-8")
    assert cli.main(["fark", str(r1), str(r2), "-o", str(tmp_path / "fark")]) == 0
    assert cli.main(["compare", str(z), str(bk2), "-o", str(tmp_path / "cmp")]) == 0
    assert cli.main([str(z), "--inventory", "-o", str(tmp_path / "inv")]) == 0
    assert cli.main([str(z), "--discover", "-o", str(tmp_path / "disc")]) == 0
    form = write_form(tmp_path / "dolu.xlsx", {"lisans_modu": "tam"})
    assert cli.main(["teklif", str(z), "-o", str(tmp_path / "tk"), "--isterler", str(form)]) == 0
    csv_txt = (tmp_path / "tk" / "teklif_proje.csv").read_text(encoding="utf-8-sig")
    assert "6ES7658-2CX78-0YH5" in csv_txt and "Upgrade Package" not in csv_txt       # tam lisans: client tam, upgrade yok


# ---------------------------------------------------------------------------------------------------------------------
# Bu turda düzeltilen genel kurallar (sentetik regresyon)
# ---------------------------------------------------------------------------------------------------------------------
def test_cfg_station_type_decides_h(runs):
    """HW Config export'u 'STATION S7400 , ...' satırlı tek CPU 410-5H station H sayılmaz (export yazımı S7400 / S7400H)."""
    from pcs7_analyzer.readiness import is_h_station, station_type_token
    assert station_type_token('STATION S7400 , "AS03"') == "S7-400"
    assert station_type_token('STATION S7400H , "AS01"') == "S7-400H"
    assert station_type_token("S7-400H CPU 410-5H") == "S7-400H"
    cpu = [("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H")]
    assert not is_h_station(N(h_sync=0, station_text='STATION S7400 , "AS03" CPU 410-5H', kind="cfg", cpus=cpu))
    assert is_h_station(N(h_sync=0, station_text='STATION S7400H , "AS01" CPU 410-5H', kind="cfg", cpus=cpu))
    assert "H: 2, H olmayan: 3" in (runs["M01_cok_as_karma"][2] / "rapor.md").read_text(encoding="utf-8")


def test_block_folder_labels_follow_station_chain(runs):
    """CPU -> rack ilişkisi (TOBJTYP 1315656, TUNITID 0) station bağını kapatmaz: block klasörü etiketi station adı."""
    rep = json.loads((runs["M06_integrator_karmasi"][2] / "rapor.json").read_text(encoding="utf-8"))
    assert sorted(b["as_label"] for b in rep["block_folders"]) == ["AS01", "AS02"]


def test_custom_fb_identity_is_number_and_name(tmp_path):
    """Farklı AS'lerde aynı numaralı FARKLI block'lar ayrı custom FB; aynı block'un AS kopyaları bir kez."""
    def cb(nr, name, cat="Custom"):
        return N(kind="FB", number=nr, name=name, category=cat)
    an = N(as_folders=[N(custom_blocks=[cb(2000, "USR_A"), cb(2001, "USR_B"), cb(3000, "F_X", "F-System")]),
                       N(custom_blocks=[cb(2000, "OTHER"), cb(2001, "USR_B")])])
    sis, pcs = pricing.fb_sets(an)
    assert sis == ["FB3000"] and len(pcs) == 3
    assert "FB2000 USR_A" in pcs and "FB2000 OTHER" in pcs and "FB2001" in pcs


def test_sis_fb_survives_symbol_table(runs):
    """Symbol table'da F_ adlı, header'ında Siemens dışı author'u olan FB: F-System kategorili SIS FB olarak kalır."""
    rep = json.loads((runs["M05_fsys_modbus_sfc_lm"][2] / "rapor.json").read_text(encoding="utf-8"))
    cats = {(c["number"], c["category"]) for b in rep["block_folders"] for c in b["custom_blocks"]}
    assert {(3000, "F-System"), (3001, "F-System")} <= cats


def test_collect_keeps_wincc_only_contents(runs):
    """WinCC-only girdi (wincproj yok): Info.LicCount / script / SETTINGS.OM pakete girer (paket analizi OS PO'yu okur)."""
    from pcs7_analyzer.collect import needed, wincc_roots
    roots = wincc_roots(["OS_SRV1/OS_SRV1.mcp", "OS_SRV1/GraCS/a.pdl"])
    assert roots == ("os_srv1/",)
    assert needed("OS_SRV1/Info.LicCount", 100, roots) and not needed("OS_SRV1/Info.LicCount", 100)
    assert needed("OS_SRV1/ScriptLib/M.bmo", 100, roots)
    pkt = json.loads((runs["M10_wincc_only"][3] / "rapor.json").read_text(encoding="utf-8"))
    assert pkt["po"]["os_po"] == 800


def test_unknown_role_os_counted_same_in_report_and_inventory(runs):
    """Rolü addan belirlenemeyen OS: rapor ve envanter aynı kuralla client sayar (QA CONTRA_STATION_COUNTS yok)."""
    orig = runs["M11_kismi_bozuk"][2]
    inv = json.loads((orig / "envanter_ozet.json").read_text(encoding="utf-8"))
    line = next(r[2] for r in inv["current_state"] if r[1] == "İstasyon sayıları")
    assert "Client 4" in line and "Client 4" in (orig / "rapor.md").read_text(encoding="utf-8")


def test_tam_mode_keeps_client_row_when_count_unknown(tmp_path, monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])
    bk, _ = mc.build(tmp_path, mc.by_name("M11"))
    items = dict(osc.tool_items(osc.analyze(bk), osc.Variant("tam", {"lisans_modu": "tam"})))
    assert "6ES7658-2CX78-0YH5" in items and items["6ES7658-2CX78-0YH5"] is None


def test_os_structure_text(runs):
    """Birden çok single projesi: PC'ler her projeye yazılmaz; birden çok redundant çift: standby adla eşleşir."""
    m08 = (runs["M08_hw_eksik_orphan"][2] / "rapor.md").read_text(encoding="utf-8")
    assert "aynı proje WinCC Appl. Ref. ile" not in m08 and "OS single station (OS_SS1)" in m08
    m14 = (runs["M14_cok_istasyon_tek_proje"][2] / "rapor.md").read_text(encoding="utf-8")
    assert "(OS_SRV1 + OS_SRV1_StBy)" in m14 and "(OS_SRV2 + OS_SRV2_StBy)" in m14


def test_cfg_station_project_from_hobject(runs):
    """Bir projede birden çok station: .cfg station'ının projesi HOBJECT1 station listesinden (MP sütunu '-' değil)."""
    rep = json.loads((runs["M14_cok_istasyon_tek_proje"][2] / "rapor.json").read_text(encoding="utf-8"))
    assert {s["project"].rsplit("/", 1)[-1] for s in rep["stations"]} == {"AS_PROJ"}
    assert "- (3 AS)" not in (runs["M14_cok_istasyon_tek_proje"][2] / "rapor.md").read_text(encoding="utf-8")


def test_project_dir_is_project_folder():
    from pcs7_analyzer.analyze import _project_dir
    assert _project_dir(N(project="MP/P1", path="MP/P1/ombstx/offline/00000001")) == "MP/P1"
    assert _project_dir(N(project="-", path="X/P2/ombstx/offline/00000001")) == "X/P2"


def test_comm_as_as_ignores_uninstantiated_block(runs):
    """Tüm instance'lı AS-AS block'ları NetPro ile eşleşen AS için COMM_AS_AS teyit maddesi yok (0 instance'lı REC_R tipi şart değil)."""
    f = json.loads((runs["M07_as_as_haberlesme"][2] / "findings.json").read_text(encoding="utf-8"))
    assert not [x for x in f if x["check_id"] == "COMM_AS_AS"]


def test_mock_musteri_tool(tmp_path, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("mock_musteri", Path(__file__).parents[1] / "tools" / "mock_musteri.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.main(["--list"]) == 0 and "M01" in capsys.readouterr().out
    assert m.main(["-o", str(tmp_path), "--zip", "M16"]) == 0
    assert (tmp_path / "M16_yalniz_es.zip").is_file() and (tmp_path / "M16_yalniz_es_ground_truth.json").is_file()


def test_no_private_or_real_names_in_generator():
    src = (Path(__file__).parent / "mock_customer.py").read_text(encoding="utf-8")
    assert not re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", src)          # IP yok
