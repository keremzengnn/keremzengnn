"""Kritik davranış kuralları (docs/PROMPT_KAPSAM.md §3: R2, R3 / R22, R4, R7, R10, R11, R17, R18, R23, R24, R26) ve genel hükmün
6 boyuttan türemesi (PK-2). Sentetik veri; müşteri verisi yok."""
import copy
import re
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from pcs7_analyzer import qa
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.checks import get_check
from pcs7_analyzer.cli import run
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.model import Finding, Severity
from pcs7_analyzer.parsers.os_detail import FOUND, NOT_IN_BACKUP, NOT_PARSABLE, PARTIAL, FieldStatus, OsDetail
from pcs7_analyzer.readiness import quote_inputs
from pcs7_analyzer.report import (DIM_COND, DIM_NO_DATA, DIM_NOT_READY, DIM_READY, Table, _version_bullets, build_document, decision,
                                  os_script_summary, render_markdown, verdict_state)


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    root = tmp_path_factory.mktemp("guards_demo")
    bk = build_demo_project(root)
    return analyze(bk, released_csv=root / "released_demo.csv")


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    root = tmp_path_factory.mktemp("guards_out")
    o = root / "o"
    run(build_demo_project(root / "d"), o, log=lambda m: None)
    return o


def _qa(md="", **kw) -> list:
    q = qa.QaInput(folder=Path("."), md=md, **kw)
    return [i for chk in (qa.qa_claims, qa.qa_contra_not_found_unsupported, qa.qa_contra_fw_unknown) for i in chk(q)]


# ---------------- QA: yasak iddialar (R2, R4, R7, R17, R18, R24) ----------------
@pytest.mark.parametrize("text,check", [
    ("Sistem IEC 62443 ile uyumludur ve hardening tamam.", "CLAIM_R17"),
    ("Bu proje 62443 uyumlu olarak teslim edilebilir.", "CLAIM_R17"),
    ("Windows çalışıyor, bu yüzden platform desteklenir.", "CLAIM_R24"),
    ("Backup, online AS ile aynı kabul edilir.", "CLAIM_R7"),
    ("Discontinued modül uyumsuz ve değiştirilmeli.", "CLAIM_R4"),
    ("6ES7 999-0AA00 listede bulunamadı, desteklenmiyor.", "CONTRA_NOT_FOUND_UNSUPPORTED"),
    ("6ES7 321-1BH01 | listede, FW okunamadı | Değişim gerekmiyor", "CONTRA_FW_UNKNOWN"),
])
def test_forbidden_claims_are_caught(text, check):
    assert check in {i.check for i in _qa(text)}


@pytest.mark.parametrize("text", [
    "IEC 62443 hardening durumu müşteriden istenir.",
    "Windows sürümü ve SQL uyumu sahada kontrol edilir.",
    "Backup online AS durumunu göstermez; sahada karşılaştırılır.",
    "Discontinued modüller hâlâ desteklenir, yedek parça planı çıkarılır.",
    "6ES7 999-0AA00 Released Modules listesinde bulunamadı, teyit edilmeli.",
    "CAS V10'da desteklenmiyor.",
    "6ES7 321-1BH01 | listede, FW okunamadı | FW teyit edilmeli",
])
def test_legit_texts_not_flagged(text):
    assert _qa(text) == []


def test_demo_outputs_pass_new_qa_checks(out):
    issues, _q = qa.run_qa(out)
    bad = [i for i in issues if i.check.startswith("CLAIM_") or i.check in ("CONTRA_FW_UNKNOWN", "CONTRA_NOT_FOUND_UNSUPPORTED")]
    assert bad == []
    for name in ("qa_claims", "qa_contra_not_found_unsupported", "qa_contra_fw_unknown"):
        assert any(c.__name__ == name for c in qa.QA_CHECKS)


# ---------------- R3 / R22: tespit edilmedi != kullanılmıyor (quote_inputs, PDM) ----------------
def _quiet(an):
    """SFC / F / LM kanıtı olmayan kopya (kanıt yok durumu)."""
    a = copy.deepcopy(an)
    for b in a.as_folders:
        b.fb_instances = {}
        b.features = [f for f in b.features if f not in ("SFC", "F-System", "Logic Matrix")]
    for o in a.os_projects:
        o.sfc = {}
    a.lm_status = {}
    return a


def _row(an, name):
    return next(r for r in quote_inputs(an) if r[0].startswith(name))


def test_quote_inputs_absence_claimed_only_with_healthy_folders(demo):
    a = _quiet(demo)
    for b in a.as_folders:
        b.memo_available, b.truncated_records, b.error = True, 0, ""
        b.dbt_missing_in_package = False
    assert _row(a, "SFC")[1].startswith("tespit edilmedi (okunan block klasörleri: ")      # 'yok' değil: kapsam yazılır
    assert _row(a, "Logic Matrix")[1].startswith("tespit edilmedi (okunan block klasörleri: ")
    bad = copy.deepcopy(a)
    victim = next(b for b in bad.as_folders if not getattr(b.info, "is_empty", False))
    victim.memo_available = False
    for name in ("SFC", "F-System", "Logic Matrix"):
        v = _row(bad, name)[1]
        assert v.startswith("tespit edilmedi") and "yok" not in v.split("(")[0], (name, v)


def test_pdm_unused_claim_needs_export_coverage(demo):
    a = copy.deepcopy(demo)
    sts = a.stations
    assert len(sts) >= 2
    for s in sts:
        s.pdm_used = None
    sts[0].pdm_used = False
    line = next(x for x in _version_bullets(a) if x.startswith("**PDM:**"))
    assert "tespit edilmedi" in line and "kontrol edilmedi" in line and "kullanılmıyor" not in line
    for s in sts:
        s.pdm_used = False
    line = next(x for x in _version_bullets(a) if x.startswith("**PDM:**"))
    assert line.startswith("**PDM:** tespit edilmedi (1/3 kaynak okundu") and "PDM_PARAM 0" in line     # 144: kapsamsız 'kullanılmıyor' yok
    assert "kullanılmıyor" not in line


# ---------------- R4: discontinued != uyumsuz ----------------
def test_discontinued_is_low_and_still_supported():
    c = get_check("HW_DISCONTINUED")
    assert c.severity is Severity.LOW
    m = NS(kind="modül", order="6ES7 414-2XJ00-0AB0", fw="", count=1, stations=["AS01"], discontinued="04/98")
    f = c.func(c, NS(hw_matches=[m], released_list="released.csv"))
    assert len(f) == 1 and f[0].severity is Severity.LOW and not f[0].blocking
    assert "hâlâ desteklenir" in f[0].detail and "uyumsuz" not in f[0].detail.lower()


# ---------------- R10 / R11: PROFIBUS adresi / PROFINET topolojisi uydurulmaz ----------------
_NO_ADDR_TOPO = re.compile(r"TS_ADR|(?:DP|PROFIBUS) adres\w*\s*[:=]\s*\d|\bport bağlantı|PROFINET topoloji\w*\s+(?:çıkarıldı|okundu|bulundu)", re.I)


def test_no_profibus_address_or_profinet_topology_in_outputs(out):
    _issues, q = qa.run_qa(out)
    hits = [(w, t[:80]) for w, t in qa._all_lines(q) if _NO_ADDR_TOPO.search(t)]
    hits += [(n, "") for n, t in q.texts.items() if _NO_ADDR_TOPO.search(t)]
    assert hits == []


# ---------------- R23: 0 script != yok (Ek A / Excel 'Script' sütunu) ----------------
def _os(n_scripts, key="P/OS1"):
    return NS(scripts=["ScriptLib/a.bmo"] * n_scripts, info=NS(path=key, name="OS1"))


def _an_with(det, key="P/OS1"):
    return NS(os_details={key: det} if det is not None else {})


def _det(embedded=FOUND, custom=3, **emb):
    d = OsDetail("OS1")
    d.pdl = {"custom": custom}
    d.embedded = {"examined": custom, "c": 0, "vbs": 0, "any": 0, **emb}
    d.status = {"embedded": FieldStatus(embedded, "" if embedded == FOUND else "C"), "scripts": FieldStatus(FOUND)}
    return d


def test_script_cell_counts_embedded_pdl_actions():
    s = os_script_summary(_an_with(_det(any=2, c=1, vbs=1)), _os(0))
    assert "PDL içi action: 2 picture" in s and "C 1" in s and "VBS 1" in s
    assert s != "0" and "tespit edilmedi" in s.split(";")[0]          # 0 dosya 'yok' gibi okunmaz


def test_script_cell_unread_and_missing_summary_are_stated():
    assert "okunamadı" in os_script_summary(_an_with(_det(PARTIAL, examined=1)), _os(2))
    assert "okunamadı" in os_script_summary(_an_with(_det(NOT_PARSABLE, examined=0)), _os(2))
    s = os_script_summary(_an_with(None), _os(0))
    assert "PDL özeti yok" in s and "incelenmedi" in s
    d = _det()
    d.status["embedded"] = FieldStatus(NOT_IN_BACKUP, "A", "PDL yok")
    assert "backup'ta PDL yok" in os_script_summary(_an_with(d), _os(1))
    assert "tespit edilmedi (3 picture incelendi)" in os_script_summary(_an_with(_det()), _os(1))
    d = _det(custom=0)
    assert "custom picture yok" in os_script_summary(_an_with(d), _os(1))


def test_script_columns_are_not_bare_numbers(demo, out):
    doc = build_document(demo, full=True)
    t = next(b for b in doc if isinstance(b, Table) and "OS projesi" in b.headers and any(h.startswith("Script") for h in b.headers))
    col = next(i for i, h in enumerate(t.headers) if h.startswith("Script"))
    assert t.rows and all(not str(r[col]).strip().isdigit() and "PDL" in str(r[col]) for r in t.rows)
    _i, q = qa.run_qa(out)
    rows = q.xlsx["OS_WinCC"]
    hdr = next(r for r in rows if "Script (dosya; PDL içi action)" in [str(c) for c in r])
    c = [str(x) for x in hdr].index("Script (dosya; PDL içi action)")
    body = [r for r in rows[rows.index(hdr) + 1:] if len(r) > c and r[1]]
    assert body and all(not str(r[c]).strip().isdigit() for r in body[:3])


# ---------------- R26: girdi türü etiketi ----------------
def test_input_kind_label_in_appendix_b(demo):
    md = render_markdown(demo, build_document(demo, full=True))
    line = next(x for x in md.splitlines() if "Girdi türü:" in x)
    assert "multiproject" in line or "STEP 7 projesi" in line


def test_input_kind_os_only(tmp_path):
    p = tmp_path / "P1"
    (p / "GraCS").mkdir(parents=True)
    (p / "P1.mcp").write_bytes(b"V07.03.20.04")
    (p / "GraCS" / "a.pdl").write_bytes(b"x")
    an = analyze(tmp_path)
    md = render_markdown(an, build_document(an, full=True))
    assert "Girdi türü: yalnız OS (WinCC) projesi" in md


# ---------------- 0AT: kapsam tablosu sonuçlardan ÖNCE (full rapor) ----------------
def test_coverage_table_precedes_results_in_full_report(demo):
    doc = build_document(demo, full=True)
    heads = [getattr(b, "text", None) for b in doc if hasattr(b, "level")]
    i_cov = heads.index("Backup kapsamı (alt sistem bazında)")
    assert i_cov < heads.index("Hazırlık boyutları")
    first_table = next(i for i, b in enumerate(doc) if isinstance(b, Table) and b.caption)
    cov_pos = next(i for i, b in enumerate(doc) if getattr(b, "text", None) == "Backup kapsamı (alt sistem bazında)")
    assert cov_pos < first_table                                 # 'Tablo 1: Genel değerlendirme'den önce
    assert heads.count("Backup kapsamı (alt sistem bazında)") == 1


def test_word_structure_unchanged_without_dimensions_or_coverage(demo):
    doc = build_document(demo, full=False)
    txt = "\n".join(str(getattr(b, "text", "")) for b in doc)
    assert "Hazırlık boyutları" not in txt and "Backup kapsamı" not in txt and "Koşullu boyut" not in txt
    caps = [b.caption for b in doc if isinstance(b, Table) and b.caption]
    assert caps[0].startswith("Tablo 1: Genel değerlendirme")
    assert [int(re.match(r"Tablo (\d+)", c).group(1)) for c in caps] == list(range(1, len(caps) + 1))


# ---------------- Genel hüküm 6 boyuttan türer ----------------
def _bare(demo, findings, not_checked=()):
    a = copy.deepcopy(demo)
    a.findings = list(findings)
    a.all_findings = list(findings)
    a.not_checked = list(not_checked)
    return a


def test_verdict_blocking_means_not_ready(demo):
    a = _bare(demo, [Finding("HW_BOX_RTX", "t", Severity.HIGH, "d", blocking=True)])
    state, dims = verdict_state(a)
    assert state == DIM_NOT_READY and len(dims) == 10
    assert decision(a)[0] == "Sonuç: Proje mevcut haliyle upgrade edilemez"


def test_verdict_ready_and_title(demo):
    a = _bare(demo, [])
    state, _d = verdict_state(a)
    assert state == DIM_READY
    assert decision(a)[0] == "Sonuç: Proje upgrade edilebilir"


def test_verdict_conditional_is_appended_not_hidden(demo):
    a = _bare(demo, [Finding("HW_RELEASED", "t", Severity.HIGH, "d")], [("HW_CPU_PROPS", "okunamadı")])
    state, dims = verdict_state(a)
    assert state == DIM_COND
    title, last = decision(a, dims_note=True)
    assert "zorluklar var" in title and "Koşullu boyut: Hardware" in last
    assert "Koşullu boyut" not in decision(a)[1]                 # Word müşteri raporunda boyut adı yok


def test_verdict_no_data_when_nothing_assessable(demo):
    a = _bare(demo, [], [("HW_RELEASED", "x"), ("LIB_APL_V8", "x"), ("OS_OPC", "x"), ("LICENSES", "x")])
    state, _d = verdict_state(a)
    assert state == DIM_NO_DATA
    title, last = decision(a)
    assert title == "Sonuç: Veri yetersiz, hüküm verilemedi" and "upgrade edilebilir" not in title


def test_verdict_state_survives_incomplete_analysis():
    assert verdict_state(NS(findings=[])) == ("", [])


def test_rapor_json_and_index_carry_dimensions(out):
    import json
    from pcs7_analyzer import index_page
    rep = json.loads((out / "rapor.json").read_text(encoding="utf-8"))
    rd = rep["readiness"]
    assert len(rd["dimensions"]) == 10 and rd["state"]
    lines = index_page.dimension_lines(out)
    assert lines[0].startswith("Genel hüküm: ") and len(lines) == 11
    assert "Hazırlık boyutları" in (out / "index.html").read_text(encoding="utf-8")


# ---------------- PK-2 (a): R13 'kesintisiz / stop-free' QA kalıbı ----------------
@pytest.mark.parametrize("text", [
    "Upgrade kesintisiz yapılır.",
    "Kesintisiz geçiş mümkün.",
    "Bu AS için stop-free download uygulanır.",
    "AS STOP olmadan download edilir.",
])
def test_r13_stop_free_claims_are_caught(text):
    assert "CLAIM_R13" in {i.check for i in _qa(text)}


@pytest.mark.parametrize("text", [
    "CPU / library / interface / download doğrulanmadan kesintisiz denmez.",
    "Stop-free iddiası yapılmaz; download şekli MANUAL.",
    "Download etkisi: COMPLETE (complete compile + complete download).",
])
def test_r13_legit_texts_not_flagged(text):
    assert "CLAIM_R13" not in {i.check for i in _qa(text)}


def test_demo_outputs_have_no_r13_claim(out):
    issues, _q = qa.run_qa(out)
    assert [i for i in issues if i.check == "CLAIM_R13"] == []


# ---------------- PK-2 (a): hüküm başlığı boyut durumundan türer (74) ----------------
def test_title_follows_dimension_state_medium_only(demo):
    """Yalnız Orta etkili doğrulanmış bulgu -> boyut 'Mühendislik aksiyonuyla hazır' -> başlık 'zorluklar var'
    (eskiden bulgu tabanlı: Yüksek yoksa 'upgrade edilebilir' derdi; boyut durumuyla çelişirdi)."""
    a = _bare(demo, [Finding("LIB_APL_V8", "t", Severity.MEDIUM, "d")])
    state, _d = verdict_state(a)
    assert state != DIM_READY
    assert "zorluklar var" in decision(a)[0]


def test_title_ready_when_only_low(demo):
    a = _bare(demo, [Finding("LIB_APL_V8", "t", Severity.LOW, "d")])
    state, _d = verdict_state(a)
    assert state == DIM_READY and decision(a)[0] == "Sonuç: Proje upgrade edilebilir"


# ---------------- PK-6 (a) / PK-3 (a): Ek A satırları (13, 64) ----------------
def test_appendix_has_driver_and_loadprot_lines_only_when_data(demo):
    from pcs7_analyzer.report import driver_compile_lines, es_last_download_line
    a = copy.deepcopy(demo)
    a.loadprot = {}
    assert es_last_download_line(a) == ""
    a.loadprot = {"AS01": {"first": "2022-01-01 10:00", "last": "2022-07-27 08:00", "source": "P/ES_LOC/1/GEN/LOADPROT.LOG"}}
    line = es_last_download_line(a)
    assert "AS01: 2022-07-27" in line and "LOADPROT.LOG" in line
    assert not any(w in line.lower() for w in ("aynı", "tutarlı", "güncel"))     # online karşılaştırma yargısı yok
    lines = driver_compile_lines(a)
    assert lines and all("download sınıfı:" in x for x in lines)
    full = [getattr(b, "text", "") for b in build_document(a, full=True) if hasattr(b, "level")]
    word = [getattr(b, "text", "") for b in build_document(a, full=False) if hasattr(b, "level")]
    assert "Driver generator / complete compile etkisi" in full and "ES son yükleme (log)" in full
    assert "Driver generator / complete compile etkisi" not in word and "ES son yükleme (log)" not in word
