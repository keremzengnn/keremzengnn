"""Backup kapsamı tablosu (alt sistem bazında), dahili neden sınıfı, müşteriden istenecek veri + saha doğrulama planı."""
import re

from pcs7_analyzer import confirm, qa
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.confirm import FORBIDDEN
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import SHEETS, build_workbook
from pcs7_analyzer.inventory import build_inventory
from pcs7_analyzer.readiness import (COVERAGE_COLUMNS, REASON_CLASSES, VAR, backup_coverage, classify_reason, coverage_json,
                                     coverage_table, coverage_user_rows, findings_json)

SUBSYSTEMS = ["STEP 7 projesi", "HW Config", "NetPro", "Block klasörleri", "Symbol table", "CFC / SFC chart", "Plant Hierarchy",
              "OS (WinCC)", "OS .mdf", "Process Historian", "Lisans / Installed Software", "Diagnostics"]
FORENSIC = ["S7 source dosyaları", "SFC", "PROFIBUS DP", "PROFINET IO", "GSD dosyaları", "GSDML dosyaları", "PDM", "Script'ler (C / VBS)",
            "PC station'lar", "Runtime arşiv verisi", "ArchiveManager / Tag Logging konfigürasyonu", "BATCH", "Route Control",
            "Master data library", "CPU parametreleri", "Time synchronization", "ES compile / download log'u"]
_LABELS = re.compile(FORBIDDEN.pattern + r"|kanıt|güven|\b(high|medium|low)\b", re.I)


def test_table_shape_and_language(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    rows = coverage_user_rows(an)
    assert [r[0] for r in rows] == SUBSYSTEMS + FORENSIC
    assert all(len(r) == len(COVERAGE_COLUMNS) == 6 for r in rows)
    for r in rows:
        assert r[2].startswith(("Evet", "Kısmen", "Hayır")) and r[3].startswith(("Evet", "Kısmen", "Hayır"))
        assert not _LABELS.search(" | ".join(r)), r
        assert not re.search(r"\b[A-J]\b sınıf", " ".join(r))


def test_internal_reason_only_for_gaps(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    tab = coverage_table(an)
    assert all(r.reason in REASON_CLASSES for r in tab if r.status != VAR)
    assert all(r.reason == "" for r in tab if r.status == VAR)
    assert all(r.internal_conf in ("high", "medium", "low") for r in tab)
    js = coverage_json(an)
    assert {j["key"] for j in js} >= {"hw", "netpro", "license"} and all("reason_class" in j for j in js)
    assert not any("reason_class" in dict(zip(COVERAGE_COLUMNS, r)) for r in coverage_user_rows(an))


def test_missing_netpro_changes_row(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    ok = {r.key: r for r in coverage_table(an)}["netpro"]
    assert ok.read == "Evet" and ok.status == VAR
    an.netpro = None
    r = {r.key: r for r in coverage_table(an)}["netpro"]
    assert r.read == "Hayır" and r.missing != "-"
    assert {r.key: r for r in coverage_table(an)}["hw"].status == VAR       # diğer satırlar etkilenmez


def test_backup_coverage_legacy_unchanged_shape(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    assert all(len(r) == 4 for r in backup_coverage(an))


def test_classify_reason():
    assert classify_reason("HW Config (.cfg / .s7h) bulunamadı") == "A"
    assert classify_reason("WinCC Configuration Studio export'u yok (Tag Management / Alarm Logging -> Export)") == "D"
    assert classify_reason("online CPU gerekir") == "E"
    assert classify_reason("Installed Software verilmedi") == "G"
    assert classify_reason("ALM key listesi yok") == "H"
    assert classify_reason("şu garip durum") == "B"


def test_findings_json_reason(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    an.not_checked.append(("X_TEST", "HW Config (.cfg / .s7h) bulunamadı"))
    row = next(r for r in findings_json(an) if r.get("check_id") == "X_TEST")
    assert row["status"] == "VERİ YOK" and row["reason_class"] == "A" and row["confidence"] == "low"


def test_data_requests_and_site_checks(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    reqs, site = confirm.data_requests(an), confirm.site_checks(an)
    assert reqs and site
    keys = [r.key for r in reqs]
    assert len(keys) == len(set(keys)) and len({s.key for s in site}) == len(site)
    assert "sw" in keys and "alm" in keys and "compat" in keys              # demo'da Installed Software / ALM export yok
    for r in reqs:
        assert r.why and r.source and r.owner in confirm.OWNERS
        assert not _LABELS.search(" | ".join(r.row())), r
    for s in site:
        assert s.where and s.why and s.owner in confirm.OWNERS
        assert not _LABELS.search(" | ".join(s.row())), s
    # teyit listesiyle aynı cümle tekrarlanmaz
    acts = {i.action.strip().lower() for i in confirm.consolidate(confirm.collect(an))}
    assert not [r for r in reqs if r.item.strip().lower() in acts or r.source.strip().lower() in acts]


def test_excel_sheets_and_inventory_agree(tmp_path):
    an = analyze(build_demo_project(tmp_path / "d"))
    wb = build_workbook(an)
    names = [s["name"] for s in wb.sheets]
    assert "Istenecek_Veri" in SHEETS and "Saha_Dogrulama" in SHEETS and names[:len(SHEETS)] == SHEETS
    inv = build_inventory(tmp_path / "d")
    assert {"Backup kapsamı", "İstenecek veri", "Saha doğrulama"} <= {s.name for s in inv.sheets}
    cov = inv.sheet("Backup kapsamı")
    assert [r[0] for r in cov.rows] == SUBSYSTEMS + FORENSIC and cov.headers == COVERAGE_COLUMNS
    # Analiz ile envanter aynı alt sistem için aynı 'Bulundu' (discovery tek kaynak)
    a = {r[0]: r[2].split(" · ")[0] for r in coverage_user_rows(an)}
    assert {r[0]: r[2].split(" · ")[0] for r in cov.rows} == a


def test_qa_coverage_table_detects_inconsistency():
    head = list(qa._COV_HEAD)
    good = [head, ["NetPro", "S7Netze/", "Evet", "Evet", "-", "Hayır"]]
    bad = [head, ["NetPro", "S7Netze/", "Hayır", "Evet", "-", "Hayır"], ["HW Config", "x", "Evet", "Hayır", "-", "Hayır"],
           ["OS", "x", "Evet", "Evet", "-", "Evet: export"]]

    class Q:
        xlsx = {"Backup_Yeterlilik": good}
        xlsx_other = {}
    assert not list(qa.qa_coverage_table(Q))
    Q.xlsx = {"Backup_Yeterlilik": bad}
    msgs = [i.message for i in qa.qa_coverage_table(Q)]
    assert len(msgs) == 4 and any("Okundu 'Evet' iken Bulundu 'Hayır'" in m for m in msgs)
