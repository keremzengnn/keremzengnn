"""Paket G: backup_map.json 34 bölüm + sahiplik grafiği (backup_graph), forensic_coverage online satırları, findings alan adları.
Sentetik veri (demo + mock_customer); gerçek müşteri verisi yok."""
import json
import re
import zipfile
from types import SimpleNamespace as N

import pytest

import mock_customer as mc
from pcs7_analyzer import backup_graph as bg
from pcs7_analyzer import cli
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.discovery import DiscoveryResult
from pcs7_analyzer.readiness import backup_map, findings_json, forensic_coverage

PROMPT_KEYS = (
    "archive", "multiprojects", "projects", "libraries", "master_data_libraries", "stations", "automation_systems", "pc_stations",
    "s7_programs", "block_folders", "source_folders", "chart_folders", "hw_config_sources", "network_sources", "netpro_sources",
    "profibus_sources", "profinet_sources", "cfc_sources", "sfc_sources", "block_sources", "wincc_projects", "mcp_files",
    "graphics", "template_pictures", "scripts", "wincc_databases", "archive_configuration", "pdm_data", "batch_data",
    "route_control_data", "exported_artifacts", "unknown_files", "parser_failures")


@pytest.fixture(scope="module")
def demo_an(tmp_path_factory):
    return analyze(build_demo_project(tmp_path_factory.mktemp("g_demo")))


def test_all_prompt_keys_present(demo_an):
    m = backup_map(demo_an)
    assert len(PROMPT_KEYS) == 33
    for k in PROMPT_KEYS:
        assert k in m and m[k]["status"] in bg.STATUSES and isinstance(m[k]["items"], list), k
        assert all("rel" in i and "id" in i for i in m[k]["items"]), k
    assert "ownership" in m and len(bg.SECTION_KEYS) == 33
    assert {"schema_version", "backup_kinds", "batch_rc", "reason_classes"} <= set(m)        # eski anahtarlar korunur


def test_zero_result_is_not_a_negative_claim():
    """Boş girdi: hiçbir bölüm 'yok' demez; bulunan ama çözülmeyen dosya NOT PARSED."""
    d = DiscoveryResult(root="x", markers={"mdf": 2, "batch": 1}, marker_examples={"mdf": ["<klasör>/<dosya>"]})
    m = bg.build_backup_map(N(discovery=d))
    for k in PROMPT_KEYS:
        assert m[k]["status"] in (bg.NOT_DETECTED, bg.NOT_PARSED), k
        assert "yok" not in json.dumps(m[k]).lower()
    assert m["projects"]["status"] == bg.NOT_DETECTED and m["projects"]["items"] == []
    assert m["wincc_databases"]["status"] == bg.NOT_PARSED and m["batch_data"]["status"] == bg.NOT_PARSED
    assert m["route_control_data"]["status"] == bg.NOT_DETECTED
    assert m["ownership"]["multiprojects"] == []


def test_ownership_nested_and_unassigned(demo_an):
    own = backup_map(demo_an)["ownership"]
    assert own["multiprojects"] and "unassigned" in own and set(own["unassigned"]) >= {"projects", "stations", "block_folders"}
    mp = own["multiprojects"][0]
    assert mp["projects"] and {"master_data_libraries", "libraries"} <= set(mp)
    st = [s for p in mp["projects"] for s in p["stations"]]
    assert st and all({"cpus", "pc_station"} <= set(s) for s in st)
    assert all({"networks", "pdm_data", "plant_hierarchy", "os_assignments"} <= set(p) for p in mp["projects"])
    chain = [pr for s in st for c in s["cpus"] for pr in c["s7_programs"]]
    assert chain and all({"block_folder", "source_folder", "chart_folder"} <= set(pr) for pr in chain)
    assert own["summary"]["programs_in_chain"] == len(chain)
    # sahibi bilinmeyen nesne global sayıma girmez: zincirdekiler unassigned'da tekrar edilmez
    ids = {pr["id"] for pr in chain}
    assert not ids & {x["id"] for x in own["unassigned"]["s7_programs"]}


def test_deterministic_and_masked(demo_an, tmp_path):
    a = json.dumps(backup_map(demo_an), sort_keys=True, ensure_ascii=False)
    b = json.dumps(backup_map(demo_an), sort_keys=True, ensure_ascii=False)
    assert a == b
    an2 = analyze(build_demo_project(tmp_path / "again"))
    assert json.dumps(backup_map(an2), sort_keys=True, ensure_ascii=False) == a        # ayrı çalıştırma: aynı JSON
    assert "DEMO_MP" not in a and "Musteri_Proje" not in a and "\\" not in a and str(tmp_path) not in a


def test_mock_customer_scenario(tmp_path):
    spec = next(s for s in mc.SCENARIOS if s.name.startswith("M05"))
    bk, _ = mc.build(tmp_path / "m", spec)
    m = backup_map(analyze(bk))
    assert all(m[k]["status"] in bg.STATUSES for k in PROMPT_KEYS)
    assert m["ownership"]["summary"]["projects"] >= 1


def test_forensic_online_rows(demo_an):
    rows = forensic_coverage(demo_an)["online_required"]
    assert [r["id"] for r in rows] == ["offline_online_equality", "readback"]
    for r in rows:
        assert r["status"] == "NOT VERIFIED" and r["missing_reason"] == "E" and r["reason"] == "REQUIRES ONLINE PLC"
        assert isinstance(r["evidence"], list)
    assert rows[1]["evidence"] == []


def test_findings_new_fields(demo_an):
    fj = findings_json(demo_an)
    assert fj and all("backup_source_type" in f and "required_action" in f for f in fj)
    real = [f for f in fj if f.get("action")]
    assert real and all(f["required_action"] == f["action"] for f in real)
    assert any(f["backup_source_type"] for f in fj) and all(re.fullmatch(r"[a-z0-9]{0,5}", f["backup_source_type"]) for f in fj)


def test_site_checks_have_readback(demo_an):
    from pcs7_analyzer import confirm
    ids = [s.key for s in confirm.site_checks(demo_an)]
    assert "online_as" in ids and "readback" in ids and ids.count("readback") == 1


def test_internal_labels_not_in_user_outputs(tmp_path):
    out = tmp_path / "out"
    cli.run(build_demo_project(tmp_path / "demo"), out)
    for name in ("rapor.md", "rapor.html"):
        p = out / name
        if p.exists():
            t = p.read_text(encoding="utf-8", errors="replace")
            for w in ("NOT VERIFIED", "MISSING_REASON", "NOT DETECTED BY CURRENT PARSER", "REQUIRES ONLINE PLC", "readback"):
                assert w not in t, (name, w)
    for p in out.glob("*.docx"):
        with zipfile.ZipFile(p) as z:
            t = z.read("word/document.xml").decode("utf-8", "replace")
        assert "NOT VERIFIED" not in t and "MISSING_REASON" not in t
    mj = json.loads((out / "backup_map.json").read_text(encoding="utf-8"))
    assert all(k in mj for k in PROMPT_KEYS) and "ownership" in mj
    assert "ownership" not in (out / "rapor.json").read_text(encoding="utf-8")
