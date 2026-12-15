"""Rapor denetimi düzeltmeleri (genel kurallar, sentetik veri): özet cümlesi / HW çelişkisi, Türkçe başlık,
know-how etiketi, müşteri soruları, dahili terimler."""
from types import SimpleNamespace

from pcs7_analyzer.analyze import Analysis, CustomBlock
from pcs7_analyzer.model import Finding, Severity
from pcs7_analyzer.parsers.subblk import CAT_CUSTOM
from pcs7_analyzer import report
from pcs7_analyzer.report import _plain, _protected_line, _tr_title, decision


def _an(findings):
    an = Analysis.__new__(Analysis)
    an.__dict__.update(findings=findings, pcs7_family="V8.1", stations=[object()], hw_tree=None, block_folders=[], all_findings=findings)
    return an


def _f(cid, sev):
    return Finding(cid, "t", sev, "d")


def test_decision_does_not_claim_no_hardware_issue_when_released_missing_high():
    title, last = decision(_an([_f("HW_RELEASED", Severity.HIGH)]))
    assert "hardware bulunmadı" not in last
    assert "Released Modules listesinde bulunmayan hardware" in last and "yüksek etkili" in last


def test_decision_other_high_keeps_old_text_and_no_high_unchanged():
    assert "hardware bulunmadı" in decision(_an([_f("BLK_CUSTOM", Severity.HIGH)]))[1]
    assert "hardware bulunmadı" in decision(_an([]))[1]


def test_turkish_title_has_no_combining_dot():
    for src, want in (("PROJE ENVANTERİ", "Proje Envanteri"), ("RİSKLER", "Riskler"), ("ÖZET", "Özet"), ("IŞIK", "Işık")):
        out = _tr_title(src)
        assert out == want and "̇" not in out


def test_protected_line_labels_integrators_as_non_siemens_author():
    cb = lambda n, cat: CustomBlock("FB", n, "X", "", "A", "SCL", "1.0", 0, False, cat)
    b = SimpleNamespace(protected=["FB675", "FB900"], custom_blocks=[cb(675, CAT_CUSTOM), cb(900, "Şifreli, tanınmayan author")])
    line = _protected_line(b)
    assert "Siemens dışı author, integratör): FB675" in line and "tanınmayan author): FB900" in line
    assert "FB675" not in line.split("\n")[-1]


def test_plain_terms():
    out = _plain("OS PO Info.LicCount; CPU_RT var; objects.dat; iç prosedürümüz gereği")
    for bad in ("Info.LicCount", "CPU_RT var", "objects.dat", "iç prosedür"):
        assert bad not in out


def test_questions_skip_known_things():
    an = SimpleNamespace(as_folders=[SimpleNamespace(libraries={"Redundant IO library": {"RED_IO52": 3}})],
                         netpro=SimpleNamespace(pc_stations=[SimpleNamespace(name="PH01", project="P", apps=["ph"])]))
    assert report._has_redundant_io(an)
    q = report._batch_question(an)
    assert "Process Historian" not in q and "BATCH" in q
    an2 = SimpleNamespace(as_folders=[], netpro=None)
    assert not report._has_redundant_io(an2) and "Process Historian" in report._batch_question(an2)
