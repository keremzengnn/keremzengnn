"""P2-5: müşteri girdi matrisi (6 sütun), saha doğrulama planı, CONFIGURED vs ACTUAL firmware, dry-run süreç adımları,
compile sırası tutarlılığı. Sentetik."""
import re
from types import SimpleNamespace as N

from pcs7_analyzer import confirm
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.confirm import DATA_COLUMNS, DATA_COLUMNS_FULL, FW_CONFIGURED_NOTE, _MATRIX
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.model import Confidence, Finding, Severity
from pcs7_analyzer.roadmap import compile_sequence, dry_run_plan

_LABELS = re.compile(confirm.FORBIDDEN.pattern + r"|kanıt|güven|\b(high|medium|low)\b|\bFAT\b|\bSAT\b|eğitim", re.I)


def _demo(tmp_path):
    return analyze(build_demo_project(tmp_path))


def test_full_matrix_rows_have_six_filled_fields_and_row_stays_four(tmp_path):
    reqs = confirm.data_requests(_demo(tmp_path))
    assert len(DATA_COLUMNS_FULL) == 6 and len(DATA_COLUMNS) == 4
    for r in reqs:
        assert len(r.row()) == 4
        full = r.row_full()
        assert len(full) == 6 and all(x.strip() for x in full), r.key
        assert not _LABELS.search(" | ".join(full)), r.key
    assert {r.key for r in reqs} <= set(_MATRIX)


def test_new_rows_conditional(tmp_path):
    an = _demo(tmp_path)
    keys = {r.key for r in confirm.data_requests(an)}
    assert {"fw_actual", "media", "netdraw", "downtime"} <= keys              # demo'da AS var
    assert "edd" not in keys or any(getattr(s, "pdm_used", None) for s in an.stations)   # PDM yoksa EDD istenmez


def test_fw_configured_vs_actual_wording(tmp_path):
    an = _demo(tmp_path)
    reqs = {r.key: r for r in confirm.data_requests(an)}
    site = {s.key: s for s in confirm.site_checks(an)}
    assert "yapılandırılmış" in FW_CONFIGURED_NOTE and "doğrulanmadı" in FW_CONFIGURED_NOTE
    assert FW_CONFIGURED_NOTE in reqs["fw_actual"].why and FW_CONFIGURED_NOTE in site["fw_actual"].why
    assert "doğrulanamaz" in site["online_as"].why                            # 78: offline = online eşitliği backup'tan doğrulanamaz


def test_site_checks_cover_minimum_list(tmp_path):
    an = _demo(tmp_path)
    keys = {s.key for s in confirm.site_checks(an)}
    must = {"fw_actual", "sw", "alm", "win_sql", "pc_roles", "redundancy", "topology", "third", "time", "disk", "custom_drv",
            "av", "maint", "cpu_stop", "online_as"}
    assert must <= keys, must - keys
    for s in confirm.site_checks(an):
        assert s.where and s.why and s.owner in confirm.OWNERS and not _LABELS.search(" | ".join(s.row())), s.key
    assert "NTP" in next(s for s in confirm.site_checks(an) if s.key == "time").item


def _an(findings=()):
    b = N(as_label="AS01", counts={"FB": 3}, as_kind="proses", libraries={"APL": {"AdvLib91": 5}}, fb_instances={},
          features=["APL"], info=N(project="P1", dbf="P1/SUBBLK.DBF"), block_names=[])
    return N(as_folders=[b], stations=[], findings=list(findings), not_checked=[], os_projects=[N(role="server")],
             pcs7_family="V8.1", warnings=[], target="V10.0SP2", project_name="P", source="x", tool_version="t")


def test_fw_s7h_only_row_and_backup_confidence_single_source(tmp_path):
    from pcs7_analyzer import readiness, report
    an = _demo(tmp_path)
    assert "fw_s7h" not in {r.key for r in confirm.data_requests(an)}
    an.hw_tree = [N(fw_source="s7h komşu dize"), N(fw_source="hwtree"), N(fw_source="")]
    rows = {r.key: r for r in confirm.data_requests(an)}
    assert "fw_s7h" in rows and "yalnız .s7h komşu dizeden okundu (1 modül)" in rows["fw_s7h"].item
    assert all(x.strip() for x in rows["fw_s7h"].row_full())
    lab, pct, unread = report.backup_confidence(an)
    cp = readiness.coverage_pct(an)
    assert (pct, unread) == (cp["pct"], cp["unread"])
    assert lab == {"full": "Tam", "most": "Büyük kısmı", "partial": "Kısmen", "low": "Yetersiz"}[cp["level"]]


def test_dry_run_process_steps_present_and_internal_or_sourced():
    rows = dry_run_plan(_an())
    text = " ".join(r[1] for r in rows)
    for needle in ("salt-okur", "ayrı paket", "Baseline compile", "migration log", "Baseline karşılaştırma"):
        assert needle.lower() in text.lower(), needle
    assert {"Hazırlık", "Baseline", "Migration", "Karşılaştırma", "Kapanış"} <= {r[0] for r in rows}
    assert all(r[4] and (r[2] != "-" or "genel prosedür (iç)" in r[4]) for r in rows)
    assert not _LABELS.search(" ".join(" ".join(r) for r in rows))


def test_dry_run_process_rows_link_to_findings():
    f = Finding("LIB_SFC", "SFC", Severity.MEDIUM, "x", scope="AS01", fid="F-009", confidence=Confidence.HIGH)
    rows = dry_run_plan(_an([f]))
    assert any(r[0] == "Migration" and r[2] == "F-009" for r in rows)
    assert not any(r[0] == "Migration" and "IM_DRV" in r[1] for r in dry_run_plan(_an()))      # bulgu yok -> case yok


def test_dry_run_compile_sequence_consistent():
    an = _an()
    comp = compile_sequence(an)
    n = sum(1 for r in comp if not r[3].startswith("Bu projede gerekmez"))
    rows = dry_run_plan(an)
    row = next(r for r in rows if "Compile sırası tablosundaki" in r[1])
    assert f"{n} uygulanabilir" in row[1]
    assert [r[0] for r in comp] == [str(i) for i in range(1, len(comp) + 1)]
    # download adımı compile sırasında da dry-run'da da AS bazında 'Download etkisi' tablosuna bağlı
    assert any(r[1] == "AS: download" and "download_impact" in r[4] for r in comp)
    assert any("Download etkisi" in r[1] for r in rows)
