"""İstasyon sayıları: lisans / readiness / teklif aynı PC kanıtını aynı yorumlar (tek kaynak) + teklif metin tutarlılığı."""
import re
from types import SimpleNamespace as N

import pytest

from pcs7_analyzer import pricing
from pcs7_analyzer.licenses import counts_from_analysis, po_note
from pcs7_analyzer.parsers import netpro
from pcs7_analyzer.readiness import analysis_station_counts, is_es_name, pc_station_evidence, station_counts


def _np(*items):
    return N(pc_stations=[N(name=n, apps=a, project=(p[0] if p else "")) for n, a, *p in items])


def _os(name, role, lr=""):
    return N(info=N(name=name, project="P"), role=role, license_role=lr, in_es=True, role_note="", sfc={}, opc=[])


def _an(os_projects, np_):
    return N(os_projects=os_projects, netpro=np_, as_folders=[1], discovery=None, manual=None, lm_status={}, stations=[])


def test_server_and_standby_projects_not_double_counted():
    an = _an([_os("OS_SRV", "server"), _os("OS_STBY", "standby")], _np(("SRV1", ["wincc"]), ("SRV2", ["wincc"])))
    c = analysis_station_counts(an)
    assert (c["server"], c["standby"]) == (1, 1)
    assert counts_from_analysis(an).counts["os_server"] == 2
    assert pricing._backup_standby(an) == 1


def test_standby_pc_without_standby_project_single_source():
    an = _an([_os("SRV", "server")], _np(("SRV1", ["wincc"]), ("SRV2", ["standby"])))
    c = analysis_station_counts(an)
    assert (c["server"], c["standby"]) == (1, 1)
    assert counts_from_analysis(an).counts["os_server"] == 2
    assert pricing._backup_standby(an) == 1


def test_client_pcs_without_client_project_counted_in_license():
    an = _an([_os("OS_SRV", "server")], _np(("SRV1", ["wincc"]), ("CL1", ["client"]), ("CL2", ["client"])))
    assert analysis_station_counts(an)["client"] == 2
    assert counts_from_analysis(an).counts["os_client"] == 2


def test_es_role_with_two_es_pcs():
    an = _an([_os("ENG", "es"), _os("SRV", "server")], _np(("ES01", ["wincc"]), ("ES02", ["wincc"]), ("SRV1", ["wincc"])))
    assert analysis_station_counts(an)["es"] == 2
    assert counts_from_analysis(an).counts["es"] == 2


def test_same_pc_name_in_different_projects_counted_separately():
    ev = pc_station_evidence(_np(("SRV1", ["wincc"], "PlantA"), ("SRV1", ["wincc"], "PlantB"),
                                 ("ES01", [], "PlantA"), ("ES01", ["wincc"], "PlantB"), ("ES01", ["wincc"], "PlantB")))
    assert ev["master"] == ["SRV1", "SRV1"] and ev["es"] == ["ES01", "ES01"]      # aynı projede tekrar yok
    c = station_counts({"server": 1}, False, True, ev)
    assert c["server"] == 2 and c["es"] == 2


@pytest.mark.parametrize("name,expected", [
    ("ES01", True), ("ES", True), ("ENG", True), ("PCS7_ES", True), ("ESPC", True), ("Engineering", True), ("OSCLNTES", True),
    ("ES_SRV", False), ("ENG_SRV1", False), ("TESTPC", False), ("PROCESS", False), ("ESS", False), ("SRV1", False)])
def test_is_es_name(name, expected):
    assert is_es_name(name) is expected


def test_app_kind_standby_spellings():
    for nm in ("WinCC Appl. Standby", "WinCC Application (Standby)", "WinCC Appl. (stby)"):
        assert netpro._app_kind({"NAME": nm, "OBJTYP": 17895435}) == "standby"
    assert netpro._app_kind({"NAME": "WinCC Appl.", "OBJTYP": 17895435}) == "wincc"


def test_po_note_only_os_po_gets_increase_text():
    assert "artabilir" in po_note("os_po")
    assert "artabilir" not in po_note("as_rt_po") and "artabilir" not in po_note("archive_tags")


# ---------------------------------------------------------------- teklif metni
@pytest.fixture(scope="module")
def demo_an(tmp_path_factory):
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.demo import build_demo_project
    from pcs7_analyzer.source import open_source
    root = build_demo_project(tmp_path_factory.mktemp("demo"))
    with open_source(root, lambda m: None) as s:
        return analyze_source(s, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


def test_halef_rows_not_in_out_of_scope(demo_an):
    d = pricing.build_draft(demo_an, {})
    if any(p.group == pricing.GROUP_HW for p in d.products):
        assert not any("halef" in t or "teklife alınmamıştır" in t for t in d.technical.out_of_scope)


def test_technical_text_no_contradiction():
    from pcs7_analyzer.pricing import _texts
    txt = " ".join(x["text"] for x in _texts()["technical"]["siemens"])
    assert "proses yazılımında değişiklik yapılmayacaktır" not in txt


def test_dayanak_note_no_internal_keys_and_class_text_once(demo_an):
    d = pricing.build_draft(demo_an, {})
    notes = [e.note for e in d.engineering]
    assert not any(re.search(r"(^|; )(as|os|ver|sinif|custom|klasor|etk_as|os_n|po|opc_os): ", n) for n in notes)
    reasons = [n for n in notes if "Proje sınıfı nedeni" in n]
    assert len(reasons) <= 1


def test_params_os_text_and_custom_list_dedupe(demo_an):
    p = pricing._params(demo_an, pricing._facts(demo_an, False))
    assert "OS istasyonu" not in p["os"]
    f = pricing._facts(demo_an, False)
    assert "PCS " not in f["custom_list"]
    nums = [x.strip().split(" ")[-1] for x in re.split(r"[,-]", f["custom_all"]) if x.strip()]
    assert len(nums) == len(set(nums))
