"""Sıfır / negatif bulgu güvenliği (PROMPT_V2 144 / 145): negative.py + qa.qa_zero_safety. Sentetik."""
from pathlib import Path

import pytest

from pcs7_analyzer import qa
from pcs7_analyzer.negative import (ABSENT, FOUND, PARTIAL, UNREAD, NegativeEvidence, absolute_claims, embedded_pdl_text,
                                    zero_text)


def _all(subsystem, value):
    ev = NegativeEvidence(subsystem)
    for k, _ in ev.kinds:
        ev.observe(k, value)
    return ev


# ---------------- sayım ----------------
def test_zero_text_variants():
    assert zero_text(3, "script", read=True) == "3 script"
    assert zero_text(0, "script", read=True) == "0 script (dosya sisteminde tespit edilmedi)"
    assert zero_text(0, "script", read=False) == "script incelenmedi"
    assert zero_text(0, "script", read=None) == "script incelenmedi"
    assert "incelenmedi" in embedded_pdl_text(0, read=None)
    assert "tespit edilmedi" in embedded_pdl_text(0, read=True)


# ---------------- çoklu negatif kanıt ----------------
def test_batch_needs_all_five_evidence_kinds():
    assert [k for k, _ in NegativeEvidence("batch").kinds] == ["pc_station", "project_object", "block", "project_data", "artifact"]
    ev = NegativeEvidence("batch")
    assert ev.state == UNREAD and "incelenmedi" in ev.text()
    for k in ("pc_station", "project_object", "block", "project_data"):
        ev.observe(k, False)
    assert ev.state == PARTIAL
    assert ev.text().startswith("tespit edilmedi (4/5 kaynak okundu") and "backup artifact" in ev.text()
    assert "kullanılmadığı anlamına gelmez" in ev.text() and not ev.may_claim_unused
    ev.observe("artifact", False)
    assert ev.state == ABSENT and ev.text().startswith("tespit edilmedi (5/5")
    assert not ev.may_claim_unused          # BATCH kanıtı ayrı backup'ta durur: 'kullanılmıyor' hiçbir zaman


def test_found_wins_and_unknown_kind_rejected():
    ev = _all("route_control", False)
    ev.observe("block", True)
    assert ev.state == FOUND and ev.text() == "izi bulundu"
    with pytest.raises(KeyError):
        ev.observe("nonsense", False)


def test_f_system_unused_claim_only_when_every_source_negative():
    ev = _all("f_system", False)
    assert ev.state == ABSENT and ev.may_claim_unused
    ev.observe("hw_io", None)               # F Configuration Pack'siz export: F-I/O görünmez -> kanıt okunmadı
    assert ev.state == PARTIAL and not ev.may_claim_unused
    assert "HW F-I/O" in ev.text()


def test_pdm_partial_is_not_unused():
    ev = NegativeEvidence("pdm").observe("hw_export", False)
    assert not ev.may_claim_unused and ev.sentence().startswith("PDM: tespit edilmedi (1/3")


# ---------------- QA kalıbı ----------------
@pytest.mark.parametrize("text", [
    "BATCH yok.", "Route Control yok", "**PDM:** kullanılmıyor", "F-System: yok",
    "Bu projede 0 script var", "OS'te script yok", "Process Historian bulunmuyor", "BATCH'te yok",
])
def test_absolute_claims_caught(text):
    assert absolute_claims(text), text


@pytest.mark.parametrize("text", [
    "BATCH tespit edilmedi (5/5 kaynak okundu, hiçbirinde iz yok).",
    "PDM kullanılmıyor (tüm HW export'larında PDM_PARAM 0)",
    "0 script (dosya sisteminde tespit edilmedi)",
    "BATCH yok denmez: ayrı backup'ta olabilir",
    "Route Control kullanımı (var / yok, sürüm) müşteriden sorulur",
    "Process Historian sürümü ve update seviyesi (yoksa 'yok' bilgisi)",
    "10 script dosyası", "BATCH | yok | okundu", "script içeriği okunmaz",
    "PDM ile parametrelenmiş cihaz tespit edilmedi",
])
def test_scoped_or_unrelated_not_flagged(text):
    assert absolute_claims(text) == [], text


def _q(md):
    return qa.QaInput(folder=Path("."), md=md)


def test_qa_zero_safety_flags_and_registered():
    assert any(c.__name__ == "qa_zero_safety" for c in qa.QA_CHECKS)
    issues = list(qa.qa_zero_safety(_q("# Rapor\n\nBATCH yok.\nF-System: tespit edilmedi (okunan 2 klasör).\n")))
    assert [i.check for i in issues] == ["ZERO_SAFETY"] and issues[0].level == qa.HATA and issues[0].where == "rapor.md:3"
    assert list(qa.qa_zero_safety(_q("BATCH: tespit edilmedi (4/5 kaynak okundu)\n0 script (dosya sisteminde tespit edilmedi)\n"))) == []


def test_checks_use_scoped_wording_for_logic_matrix(tmp_path):
    """checks.py: 'kurulu, kullanılmıyor' bulgusu WinCC sıfırını kapsamıyla yazar (QA kalıbına takılmaz)."""
    from types import SimpleNamespace as NS
    from pcs7_analyzer.checks import get_check
    b = NS(as_label="AS01", features=["Logic Matrix"], info=NS(dbf="x.dbf"))
    an = NS(as_folders=[b], wincc={}, lm_status={"AS01": {"status": "kurulu, kullanılmıyor", "blocks": 2, "instances": 0, "wincc": 0}})
    f = get_check("LIB_LOGIC_MATRIX").func(get_check("LIB_LOGIC_MATRIX"), an)
    assert f and "0 LM tag/mesajı (WinCC export'larında tespit edilmedi)" in f[0].detail
    assert absolute_claims(f[0].detail) == []


def test_negative_counters_internal():
    from pcs7_analyzer.negative import negative_counters
    ev = NegativeEvidence("batch")
    ev.observe("pc_station", False).observe("block", None).observe("artifact", True)
    c = ev.counters()
    assert c["total"] == 5 and c["read"] == 2 and c["found"] == 1 and c["absent"] == 1 and c["unread"] == 3
    assert c["state"] == FOUND and not c["may_claim_unused"]
    assert set(c["unread_kinds"]) == {"project_object", "block", "project_data"}
    allc = negative_counters([_all("pdm", False), _all("f_system", False)])
    assert list(allc) == ["f_system", "pdm"] and allc["f_system"]["may_claim_unused"] and allc["pdm"]["absent"] == 3
    import json
    assert json.loads(json.dumps(allc)) == allc


def test_scoped_instance_phrases_not_flagged():
    assert absolute_claims("Logic Matrix: kurulu, AS'te instance yok (WinCC export'u olmadan kesinleşmez)") == []
    assert absolute_claims("3 instance, instance sayısı doğrulanamadı, instance DB'si bulunamadı") == []
