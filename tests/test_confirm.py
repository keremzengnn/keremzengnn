"""FAZ 1A: teyit listesi (confirm.collect), yasak kalıplar, verified / unverified bulgu ayrımı."""
from pcs7_analyzer import confirm
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.model import Confidence, Finding, Severity
from pcs7_analyzer.readiness import (findings_json, findings_rows, unverified_findings, verified_findings)


def _an(tmp_path):
    return analyze(build_demo_project(tmp_path / "demo"))


def test_forbidden_patterns():
    for bad in ("Eşleme çıkarım", "aday sürüm", "teyit edilmeli", "heuristic eşleme", "ham tarama", "tahmini süre",
                "Sürüm 8.1?", "Güven: low"):
        assert not confirm.is_clean(bad), bad
    assert confirm.is_clean(confirm.HEADING)
    assert confirm.is_clean("Teyit edilecek noktalar")
    assert confirm.is_clean("AS1: HW Config export'unu iste ve F-I/O modüllerini kontrol et.")
    assert confirm.is_clean("")


def test_finding_verified_property_and_dict():
    hi = Finding("X", "t", Severity.LOW, "d")
    lo = Finding("Y", "t", Severity.LOW, "d", confidence=Confidence.LOW, confirm_action="Şunu kontrol et")
    assert hi.verified and not lo.verified
    d = lo.to_dict()
    assert d["confidence"] == "low" and d["confirm_action"] == "Şunu kontrol et"      # dahili alanlar korunur


def test_low_findings_not_in_main_lists_but_in_confirm(tmp_path):
    an = _an(tmp_path)
    lows = unverified_findings(an)
    highs = verified_findings(an)
    assert lows and highs and len(lows) + len(highs) == len(an.findings)
    assert all(f.verified for f in highs) and not any(f.verified for f in lows)
    ids_main = {r[0] for r in findings_rows(an)}
    assert not ({f.fid for f in lows} & ids_main)
    assert {f.fid for f in lows} <= {r[0] for r in findings_rows(an, include_unverified=True)}
    # findings.json tüm bulguları dahili alanlarla yazar
    fj = [d for d in findings_json(an) if "fid" in d]
    assert len(fj) == len(an.findings) and all("confidence" in d for d in fj)
    items = confirm.collect(an)
    assert items
    topics = " ".join(i.topic for i in items)
    for f in lows:
        assert f.title in topics


def test_collect_deterministic_unique_and_clean(tmp_path):
    an = _an(tmp_path)
    a, b = confirm.collect(an), confirm.collect(an)
    assert a == b
    assert len({(i.topic, i.action) for i in a}) == len(a)
    for i in a:
        assert i.action and confirm.is_clean(i.topic) and confirm.is_clean(i.action), (i.topic, i.action)


def test_verified_texts_clean(tmp_path):
    an = _an(tmp_path)
    for f in verified_findings(an):
        assert confirm.is_clean(f.detail), (f.check_id, f.detail)
    for row in findings_rows(an):
        assert confirm.is_clean(" ".join(row)), row


def test_not_checked_and_unmatched_copy_items():
    from pcs7_analyzer.analyze import Analysis
    from pcs7_analyzer.discovery import DiscoveryResult
    an = Analysis(source="s", target="V10.0SP2", tool_version="x", created="", discovery=DiscoveryResult(root="x"))
    an.not_checked = [("WINCC_DIFF", "WinCC Configuration Studio export'u yok"), ("HW_RELEASED", "hata: boom")]
    an.unmatched_os_copies = ["OS_X"]
    items = confirm.collect(an)
    assert any("WinCC Configuration Studio export'u yok" in i.action for i in items)
    assert not any("OS_X" in i.action for i in items)           # OS PC kopyası maddesi teyit listesinden çıktı
    assert not any("boom" in i.action for i in items)           # dahili hata kullanıcıya gitmez


# --- teyit listesini küçültme: kaynaktan çözülebilen / düz aksiyon olanlar teyit değil -------------------------

def test_prune_plain_actions_and_resolved(tmp_path):
    from types import SimpleNamespace as NS
    an = _an(tmp_path)
    folder = an.block_folders[0].info.path
    linked = next(lk for lk in an.blockmap.links if lk.station_id is not None)
    its = [confirm.ConfirmItem("AS01 FB1990 X", "Çağıran FC/OB'leri (OB1) kaynak kodda kontrol et; recompile sonrası fonksiyon testi yap.", folder),
           confirm.ConfirmItem("STEP 7 (AS01) sürümü", "V5.5 SP4 değerini kaynak dosyada doğrula.", "exports/AS01.cfg"),
           confirm.ConfirmItem("STEP 7 (AS02) sürümü", "V5.5 SP4 değerini kaynak dosyada doğrula.", "MP/AS02/x.s7h"),
           confirm.ConfirmItem("S7 program P", "CPU / station eşlemesini (a / b) HW Config'te doğrula.", linked.block_folder),
           confirm.ConfirmItem("Karışık library versiyonları · AS01", "Müşteriden teyit et.", "")]
    kept = [i.topic for i in confirm.prune(an, its)]
    assert kept == ["STEP 7 (AS02) sürümü", "Karışık library versiyonları · AS01"]


def test_demo_step7_from_cfg_is_verified_and_no_generic_os_role_item(tmp_path):
    an = _an(tmp_path)
    assert all(v.confidence != "low" for v in an.versions if v.item.startswith("STEP 7") and "cfg" in v.source.lower())
    topics = {i.topic: i.action for i in confirm.collect(an)}
    assert not any(t.startswith("STEP 7") for t in topics)
    assert "Symbol ↔ block · AS01" not in topics and "Kullanılmayan block'lar · AS01" not in topics
    if "OS rolleri" in topics:            # yalnız rolü belirlenemeyen OS (role_note) sorulur, genel soru yok
        assert "rollerini (server / standby" not in topics["OS rolleri"]


def test_masterdata_resolved_from_library_project():
    from types import SimpleNamespace as NS
    from pcs7_analyzer.checks import get_check, lib_masterdata
    lib = NS(info=NS(is_library=True, dbf="Lib/ombstx/offline/00000001/SUBBLK.DBF"), counts={"FB": 3}, block_names=["FB_X"],
             libraries={}, as_label="Lib")
    asf = NS(info=NS(is_library=False, dbf="P/x.dbf"), counts={"FB": 3}, block_names=["FB_Y"], libraries={"APL": 5}, as_label="AS1")
    an = NS(block_folders=[asf, lib])
    (f,) = lib_masterdata(get_check("LIB_MASTERDATA_DELETE"), an)
    assert f.verified and not f.confirm_action and "silinecek block yok" in f.detail
    lib.block_names = ["OB_DIAG"]
    (f,) = lib_masterdata(get_check("LIB_MASTERDATA_DELETE"), an)
    assert f.verified and "OB_DIAG" in f.detail and "Lib" in f.detail
    an = NS(block_folders=[asf])                       # library projesi yok: sorulur
    (f,) = lib_masterdata(get_check("LIB_MASTERDATA_DELETE"), an)
    assert not f.verified and f.confirm_action


def test_os_connection_target_known_from_hw():
    from types import SimpleNamespace as NS
    from pcs7_analyzer.checks import get_check, os_conn_redundancy
    cn = NS(name="TANK", kind="tcpip", ip="10.0.0.1", tags=3, struct_tags=0)
    h = NS(cpus=[("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H")])
    non_h = NS(cpus=[("6ES7 416-3ES07-0AB0", "V7.0", "CPU 416-3")])
    c = get_check("OS_CONN_REDUNDANCY")

    def run(stations):
        return os_conn_redundancy(c, NS(stations=stations, wincc={"x": NS(name="SRV1", connections=[cn])}))
    (f,) = run([h])
    assert f.verified and "tüm AS'ler H-system" in f.detail and not f.confirm_action
    (f,) = run([non_h])
    assert f.verified
    (f,) = run([h, non_h])                              # karışık: hedef bilinmiyor
    assert not f.verified and "H-system olup olmadığını" in f.confirm_action
    (f,) = run([])
    assert not f.verified
