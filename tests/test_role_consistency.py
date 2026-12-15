"""Rapor <-> envanter <-> lisans tutarlılığı (tamamen sentetik, tests/mock_customer.py): OS rolü (NetPro PC station kanıtı),
single PC listesi, custom FB sayısı. Aynı kanıt / tek tanım: analyze, inventory, licenses, pricing aynı sonucu verir."""
import dataclasses
import re

import pytest

import mock_customer as mc
from pcs7_analyzer import analyze, inventory, pricing, readiness


def _both(root, spec):
    bk, gt = mc.build(root / spec.name, spec)
    return analyze.analyze(bk, log=lambda m: None), inventory.build_inventory(bk), gt


def _inject_pcs(monkeypatch, **extra):
    """NetPro PC station kanıtına (readiness.pc_station_evidence) sentetik PC'ler ekler; analiz + envanter + lisans aynı fonksiyonu çağırır."""
    orig = readiness.pc_station_evidence

    def fake(netpro):
        ev = orig(netpro)
        for k, v in extra.items():
            if k in ("master_os", "ref"):
                setattr(ev, k, list(v))
            else:
                ev[k] = list(v)
        return ev
    monkeypatch.setattr(readiness, "pc_station_evidence", fake)


def test_role_evidence_same_in_report_inventory_license(tmp_path, monkeypatch):
    spec = dataclasses.replace(mc.by_name("M01"), name="R1_rol_kaniti", os=mc.OsSpec(unknown_name=1))
    _inject_pcs(monkeypatch, os=["SRVPC1"], master=["SRVPC1"])
    an, inv, _gt = _both(tmp_path, spec)
    unk = next(o for o in an.os_projects if o.info.name == "OS_PLANT1")
    assert unk.role == "server" and unk.role_evidence            # analiz: NetPro kanıtıyla server (client değil)
    inv_role = next(r for o, r, _y in inv.os_rows if o.name == "OS_PLANT1")
    assert inv_role == unk.role                                  # envanter: aynı rol
    assert not any("rolü proje adından belirlenemedi" in c.action for c in inv.confirm)
    srv_sheet = [r for r in inv.sheet("OS projeleri").rows if r[0] == "OS_PLANT1"]
    assert srv_sheet and srv_sheet[0][1] == "server"
    # istasyon sayıları: rapor ↔ envanter aynı satır
    assert readiness.station_counts_text(readiness.analysis_station_counts(an)) == inventory._station_counts_line(inv, set())
    assert analyze_role_counts(an)["server"] == 1


def analyze_role_counts(an):
    return readiness.analysis_station_counts(an)


def test_role_evidence_idempotent_before_checks(tmp_path, monkeypatch):
    """Rol, rol-bağımlı aşamalardan ÖNCE atanır; run_checks'teki tekrar çağrı bir şey değiştirmez."""
    spec = dataclasses.replace(mc.by_name("M01"), name="R2_idempotent", os=mc.OsSpec(unknown_name=1))
    _inject_pcs(monkeypatch, os=["SRVPC1"], master=["SRVPC1"])
    bk, _gt = mc.build(tmp_path / spec.name, spec)
    an = analyze.analyze(bk, log=lambda m: None)
    assert readiness.apply_role_evidence(an) == []               # zaten atanmış: tekrar çağrı hiçbir şeyi değiştirmez
    assert any(f for f in an.os_projects if f.role_evidence)


def test_single_pcs_excludes_server_pc_in_inventory(tmp_path, monkeypatch):
    spec = dataclasses.replace(mc.by_name("M08"), name="R3_single_pc", os=mc.OsSpec(singles=1))
    _inject_pcs(monkeypatch, os=["SRVPC1", "REFPC1"], master=["SRVPC1"], master_os=["SRVPC1"], ref=["REFPC1"])
    _an, inv, _gt = _both(tmp_path, spec)
    assert readiness.single_pcs(inv.pc_evidence) == ["REFPC1"]
    rows = inventory._os_state_rows(inv, set())
    single = [r for r in rows if r[1] == "OS single station"]
    assert single and "SRVPC1" not in single[0][2]               # server PC'si single PC listesinde görünmez


@pytest.mark.parametrize("name", ["M01", "M06", "M09", "M12"])
def test_custom_fb_count_single_definition(tmp_path, name):
    an, inv, gt = _both(tmp_path, mc.by_name(name))
    n_report = analyze.custom_fb_count(an)
    assert n_report == len(pricing.fb_sets(an)[1]) == gt.custom_fb      # rapor = teklif = ground truth
    row = next((r[2] for r in inv.sheet("Mevcut durum").rows if r[1] == "Custom FB"), "")
    m = re.match(r"(\d+) FB integratör", row)
    if n_report:
        assert m and int(m.group(1)) == n_report, row                  # envanter aynı tekil sayı (AS toplamı değil)
    # tanınmayan author (şifresiz) custom FB toplamına girmez
    cust_keys = analyze.unique_custom_fb(
        (x.kind, x.number, x.name, x.category) for b in an.as_folders for x in b.custom_blocks)
    assert len(cust_keys) == n_report
