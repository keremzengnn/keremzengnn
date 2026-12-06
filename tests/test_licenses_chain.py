"""LICENSES check metni licenses.chain_text ile tek kaynak; redundant server sayımı; PH / IS V8.x -> V9.1 MLFB boşluğu."""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from pcs7_analyzer import checks, licenses
from pcs7_analyzer.analyze import ManualInputs, analyze
from pcs7_analyzer.demo import build_demo_project


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("lic_chain")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def _os(name, role, in_es=True):
    return SimpleNamespace(role=role, in_es=in_es, role_note="", sfc={}, info=SimpleNamespace(name=name, path="", project="-"))


def _fake(oss):
    return SimpleNamespace(os_projects=oss, manual=ManualInputs(), lm_status={}, as_folders=[])


def _check_text(an, fam):
    c = next(x for x in checks.CHECKS if x.id == "LICENSES")
    fs = c.func(c, dataclasses.replace(an, pcs7_family=fam))
    return " ".join(f.detail for f in fs)


@pytest.mark.parametrize("fam", ["V8.1", "V8.2", "V9.0", "V9.1"])
def test_check_text_uses_chain_text(an, fam):
    text = _check_text(an, fam)
    if text:
        assert licenses.chain_text(fam) in text
        assert "V7.1 → V8.2" not in text                      # eski sabit metin kalmadı


def test_chain_text_matches_view(an):
    a = dataclasses.replace(an, pcs7_family="V8.1", manual=ManualInputs())
    assert licenses.chain_text("V8.1") == licenses.build_view(a).chain_text == "V8.x → V9.1 → V10.0"
    assert licenses.chain_text("V7.1") == "-"


def test_redundant_pair_counts_both_pcs_and_skips_non_servers():
    inp = licenses.counts_from_analysis(_fake([
        _os("P_SRV1", "server"), _os("P_SRV1_StBy", "standby"), _os("P_SRV2", "server"), _os("P_SRV2_StBy", "standby"),
        _os("P_ES", "es"), _os("P_Ref", "reference"), _os("LIB", "library"), _os("C1", "client")]))
    assert inp.counts["os_server"] == 4                       # her PC bir OS Server lisansı
    assert inp.counts["os_client"] == 1 and inp.counts["es"] == 1


def test_non_redundant_server_counts_one():
    inp = licenses.counts_from_analysis(_fake([_os("P_SRV1", "server")]))
    assert inp.counts["os_server"] == 1


def test_ph_is_v8_to_v91_uses_lower_catalog_package(an):
    assert not licenses.packages_for(licenses.Step("V8.x", "V9.1"), "PH / IS")     # tam kademe katalogda yok
    man = ManualInputs(existing_licenses={"ph_is": {"qty": 1, "version": "V8.1"}})
    v = licenses.build_view(dataclasses.replace(an, pcs7_family="V8.1", manual=man))
    step = [r for r in v.rows if r[2] == "PH / IS" and r[0] == "V8.x → V9.1"]
    assert step and all("V8.x to V9.0" in r[1] for r in step)                       # V8.x -> V9.0 paketi
    assert any(r[4] == "6ES7652-7AX58-2YE0" for r in step)
    assert any(r[2] == "PH / IS" and r[0] == "V9.x → V10.0" and r[4] for r in v.rows)
    assert "PH / IS upgrade paketi" not in dict(v.confirm)                          # boşluk teyidi kalktı


def test_step_without_any_lower_package_yields_no_row():
    assert not [r for r in licenses._step_rows(licenses.Step("V7.x", "V8.2")) if r.station_type == "PH / IS"]


def test_ph_is_gap_row_absent_without_ph_is(an):
    v = licenses.build_view(dataclasses.replace(an, pcs7_family="V8.1", manual=ManualInputs()))
    assert not any(r[2] == "PH / IS" for r in v.rows)
