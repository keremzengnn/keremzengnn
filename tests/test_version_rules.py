"""Kaynaklı sürüm kuralları: veri bütünlüğü, kurulu yazılım karşılaştırma, STEP 7/WinCC eşleme, güncelleme planı. Sentetik girdi."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

from pcs7_analyzer import version_rules as vr
from pcs7_analyzer.parsers import installed_sw

ROOT = Path(__file__).resolve().parent.parent
# Veri dosyası repoda yok (Siemens tabloları, .gitignore); yerelde tools/extract_version_rules.py ile üretilir.
needs_data = pytest.mark.skipif(not (ROOT / "pcs7_analyzer" / "data" / "pcs7_version_rules.json").is_file(),
                                reason="pcs7_version_rules.json yerelde üretilmemiş (tools/extract_version_rules.py)")


@needs_data
def test_data_loaded_and_has_no_secrets():
    d = vr.rules()
    assert d["target"] == "V10.0 SP2"
    assert len(d["version_reference"]["products"]) > 100 and len(d["compatibility"]["software"]) > 200
    text = (ROOT / "pcs7_analyzer" / "data" / "pcs7_version_rules.json").read_text(encoding="utf-8")
    assert not re.search(r"https?://|@siemens|license key", text, re.I)


@pytest.mark.parametrize("text,want", [
    ("V10.0 + SP2 + Upd1", (10, 0, 2, 1)), ("V10.0 SP1", (10, 0, 1, 0)), ("V8.0 SP1 + Upd2", (8, 0, 1, 2)),
    ("10.00.02.01", (10, 0, 2, 1)), ("V10.0 Upd1", (10, 0, 0, 1)), ("2024 SP1 Upd3", (2024, 0, 1, 3)),
    ("", None), ("abc", None), (None, None)])
def test_parse_version(text, want):
    assert vr.parse_version(text) == want


def _sw(rows: list[str]):
    csv = "SIMATIC products,,,,\nName, Version, Release, Release number,\n" + "\n".join(rows) + "\n"
    return installed_sw.parse(csv.encode(), "synthetic.csv")


@needs_data
def test_compare_installed_statuses():
    sw = _sw(["CFC, V10.0 SP1, r, k,", "SIMATIC PCS 7 Basis Library, V10.0 + SP2 + Upd1, r, k,",
              "SIMATIC PCS 7 Basis Library, V10.0 + SP3, r, k,", "Unknown Tool, V1.0, r, k,"])
    res = vr.compare_installed(sw)
    by = {(c.name, c.installed): c.status for c in res}
    assert by[("CFC", "V10.0 SP1")] == "older"
    assert by[("SIMATIC PCS 7 Basis Library", "V10.0 SP2 Upd1")] == "at_ref"
    assert by[("SIMATIC PCS 7 Basis Library", "V10.0 SP3")] == "newer"
    assert not any(c.name == "Unknown Tool" for c in res)          # referansta yok -> sonuçta yok (tahmin yok)


@needs_data
def test_name_match_is_normalized():
    assert vr.reference_for("simatic_pcs_7  basis library") is not None
    assert vr.reference_for("no such product") is None


@needs_data
def test_delivery_versions_target():
    d = vr.delivery_versions("V10.0 SP2")
    assert d["STEP 7"] == ["V5.7 SP4 Upd1"] and d["WinCC"] == ["V8.0 Upd10"] and d["CFC"] == ["V10.0 SP2"]
    assert vr.delivery_versions("V10.0 SP1")["STEP 7"] == ["V5.7 SP3 Upd1"]
    assert vr.delivery_versions("V99") == {}


@needs_data
def test_step7_wincc_family_mapping():
    fams = {f["family"]: f["delivery"] for f in vr.families_for("STEP 7", "V5.7 SP3 Upd4")}
    assert fams == {"V10.0 SP2": False, "V10.0 SP1": False}
    assert vr.pcs7_families_for_step7("V5.7 SP4 Upd1") == ["V10.0 SP2"]
    assert "V10.0 SP2" in vr.pcs7_families_for_wincc("V8.0 Upd10")
    assert vr.pcs7_families_for_step7("V5.5 SP4") == []             # kaynakta yok -> boş


@needs_data
def test_upgrade_plan_v91():
    p = vr.upgrade_plan("V9.1")
    assert [s["to"] for s in p["steps"]] == ["V9.1 SP1", "V9.1 SP2", "V10.0 SP2"] and not p["gaps"]
    assert [s["to"] for s in vr.upgrade_plan("V9.1 SP2")["steps"]] == ["V10.0 SP2"]
    assert all("39980937" in s["doc"] or "A5E52547272" in s["doc"] for s in p["steps"])


@needs_data
def test_upgrade_plan_v10_has_uc01_gap():
    p = vr.upgrade_plan("V10.0")
    assert [s["to"] for s in p["steps"]] == ["V10.0 SP1", "V10.0 SP2"]
    assert any("UC01" in g and vr.DOC_NEEDED in g for g in p["gaps"])
    assert not vr.upgrade_plan("V10.0 SP1 UC01")["gaps"]


@needs_data
def test_upgrade_plan_below_v91_and_target():
    p = vr.upgrade_plan("V8.2 SP1")
    assert p["direct"] is False and "yeni kurulum" in p["steps"][0]["action"] and p["gaps"]
    assert vr.upgrade_plan("V10.0 SP2")["steps"] == [] and vr.upgrade_plan("V10.0 SP2")["direct"] is True
    assert vr.upgrade_plan(None)["gaps"] and vr.upgrade_plan("garbage")["direct"] is None


@needs_data
def test_extractor_roundtrip(tmp_path):
    spec = importlib.util.spec_from_file_location("evr", ROOT / "tools" / "extract_version_rules.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    xml = tmp_path / "ref.xml"
    xml.write_text("""<InventoryDataProfile Name="X" ProfileVersion="V1"><Content><Condition ID="1"><Subcondition ID="0">
<Value1>Foo_Bar</Value1><Value2>10.00.02.00</Value2><DisplayValue2>V10.0 + SP2</DisplayValue2></Subcondition></Condition>
<IgnoreProducts><ProductName>Ign</ProductName></IgnoreProducts><Aliases><Alias><ProductName>Foo Bar</ProductName>
<Components><Component><Version>10.00.02.01</Version><DisplayVersion>V10.0 + SP2 + Upd1</DisplayVersion></Component></Components>
<AltNames><Name>Foo_Bar</Name></AltNames></Alias></Aliases></Content></InventoryDataProfile>""", encoding="utf-8")
    ref = mod.parse_xml(xml)
    assert ref["products"] == [{"installed_name": "Foo_Bar", "product": "Foo Bar", "ref": "10.00.02.00",
                                "ref_display": "V10.0 + SP2", "operator": "<=", "target": "10.00.02.01",
                                "target_display": "V10.0 + SP2 + Upd1"}]
    assert ref["ignored_products"] == ["Ign"]
    assert mod._split_fn("V10.0 SP1 7), 8)") == ("V10.0 SP1", [7, 8])
    out = json.loads((ROOT / "pcs7_analyzer" / "data" / "pcs7_version_rules.json").read_text(encoding="utf-8"))
    assert mod.delivery_map(out["compatibility"]["software"]) == out["delivery_versions"]
