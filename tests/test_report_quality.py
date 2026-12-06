"""Rapor kalitesi: yalnız-OS güvencesi, Word hücre kesmesi, yinelenen AS, etiketsiz MLFB, durum etiketi, NetPro ağ yapısı."""
from pathlib import Path

from _netze_fixture import write_netze

from pcs7_analyzer import netpro_view
from pcs7_analyzer.analyze import Station, analyze
from pcs7_analyzer.excel_report import build_workbook
from pcs7_analyzer.model import Finding, Severity
from pcs7_analyzer.parsers.netze import read_structure
from pcs7_analyzer.readiness import FINDING_STATUSES, finding_status, status_counts
from pcs7_analyzer.report import (NO_AS_TEXT, _actions_text, _as_rows, _first_sentence, _mlfb_text, build_document, decision,
                                  no_as_data, render_markdown, unique_stations)
from pcs7_analyzer.source import FolderSource
from pcs7_analyzer.unknown import UnknownRecorder


def _os_only(tmp_path: Path):
    p = tmp_path / "P1"
    (p / "GraCS").mkdir(parents=True)
    (p / "P1.mcp").write_bytes(b"V07.03.20.04")
    (p / "GraCS" / "a.pdl").write_bytes(b"x")
    return analyze(tmp_path)


def _text(doc) -> str:
    return "\n".join(str(getattr(b, "text", "")) + " " + str(getattr(b, "rows", "")) for b in doc)


# ---------------- yalnız-OS: yanlış güvence yok ----------------
def test_os_only_no_false_assurance(tmp_path):
    an = _os_only(tmp_path)
    assert no_as_data(an)
    title, last = decision(an)
    assert "AS verisi yok, AS kontrolleri yapılmadı" in last
    assert "engelleyen bir blok" not in last and "upgrade edilebilir" not in title
    doc = build_document(an, full=False)
    txt = _text(doc)
    assert NO_AS_TEXT in txt
    assert "Değişim gerekmiyor" not in txt and "Released Modules listesinde" not in txt.split("Referans")[0]
    md = render_markdown(an, doc)
    assert "Upgrade'i engelleyen bir blok, library veya hardware bulunmadı" not in md


def test_os_only_os_table_not_empty(tmp_path):
    an = _os_only(tmp_path)
    tables = [b for b in build_document(an, full=False) if getattr(b, "headers", None) == ["MP", "OS / PC yapısı"]]
    assert tables and tables[0].rows and "OS client" in tables[0].rows[0][1] and "P1" in tables[0].rows[0][1]
    assert "ES" not in tables[0].rows[0][1].split("\n")[0].replace("OS", "")      # ES olmayan girdide 'ES' yazılmaz


# ---------------- Word hücre kesmesi ----------------
def test_first_sentence_cuts_at_clause_and_marks_ellipsis():
    s = ("Listede olmayan MLFB için Released Modules Excel listesini kontrol et (manual ile Excel farklı olabilir; "
         "SIPLUS modülün standart muadili aranmalı) ve sonucu müşteriyle paylaş.")
    out = _first_sentence(s, 12)
    assert out.endswith("…") and out.count("(") == out.count(")")
    assert len(out.split()) <= 13
    assert _first_sentence("Kısa cümle. İkinci cümle.", 12) == "Kısa cümle."


def test_actions_text_keeps_owner_and_ids(tmp_path):
    fs = [Finding(check_id="HW_RELEASED", title="t", severity=Severity.HIGH, detail="d", fid="F-001"),
          Finding(check_id="HW_RELEASED", title="t", severity=Severity.HIGH, detail="d", fid="F-002")]
    cell = _actions_text(fs, 1, 12)
    assert "[F-001, F-002]" in cell
    assert "(" in cell.split("\n")[0] and cell.split("\n")[0].rstrip().endswith(")")      # sorumlu kaybolmadı
    assert len(cell.split()) <= 14


# ---------------- yinelenen AS ----------------
def test_unique_stations_and_rows(tmp_path):
    (tmp_path / "e").mkdir()
    an = analyze(tmp_path / "e")
    a = Station(name="AS01", source="x.cfg", project="P", kind="cfg", cpus=[("6ES7 414-5HM06-0AB0", "V6.0", "CPU 414-5H")])
    b = Station(name="as01", source="x.s7h", project="P", kind="s7h")
    a.inventory[("6ES7 414-5HM06-0AB0", "V6.0")] = 1
    an.stations += [b, a]
    assert [s.source for s in unique_stations(an)] == ["x.cfg"]         # en çok modüllü olan kalır
    assert len(_as_rows(an)) == 1


# ---------------- etiketsiz MLFB ----------------
def test_mlfb_text_never_bare():
    assert _mlfb_text("6ES7 414-5HM06-0AB0", "V6.0", "CPU 414-5H") == "CPU 414-5H V6.0"
    assert _mlfb_text("6ES7 999-9ZZ99-9ZZ9", "V1.0", "") == "6ES7 999-9ZZ99-9ZZ9 (modül) V1.0"
    t = _mlfb_text("6ES7 414-5HM06-0AB0", "V6.0", "")
    assert t.startswith("CPU") or "(CPU)" in t


# ---------------- durum etiketi tek kaynak ----------------
def test_status_counts_match_finding_status(tmp_path):
    (tmp_path / "e").mkdir()
    an = analyze(tmp_path / "e")
    an.findings = [Finding(check_id="A", title="a", severity=Severity.HIGH, detail="d", blocking=True),
                   Finding(check_id="B", title="b", severity=Severity.MEDIUM, detail="d"),
                   Finding(check_id="C", title="c", severity=Severity.LOW, detail="d")]
    an.not_checked = [("X", "neden")]
    c = status_counts(an)
    assert list(c) == list(FINDING_STATUSES)
    assert c == {"BLOCKER": 1, "RİSK": 1, "BİLGİ": 1, "VERİ YOK": 1}
    assert [finding_status(f) for f in an.findings] == ["BLOCKER", "RİSK", "BİLGİ"]


def test_os_role_note_hidden_when_role_from_file(tmp_path):
    from pcs7_analyzer.report import os_role_note
    an = _os_only(tmp_path)
    o = an.os_projects[0]
    o.role_note = "rol proje adından belirlenemedi"
    o.role_source = ""
    assert os_role_note(o) == "rol proje adından belirlenemedi"
    o.role_source = "winccom/SETTINGS.OM (ProjectType=1)"
    assert os_role_note(o) == ""


# ---------------- NetPro ağ yapısı ----------------
def _structure(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "ETH", "id": 20, "ref": 2}, {"kind": "ETH", "id": 21, "ref": 4},
                                    {"kind": "DP", "id": 10, "ref": 6, "ts": 2}],
                {2: [(0, 0, 1331459, 600, 9, 0)], 4: [(0, 0, 1331459, 600, 9, 0)], 6: [(0, 0, 1331458, 500, 9, 0)]},
                subnets=[{"kind": "PB", "id": 500}, {"kind": "ETH", "id": 600}, {"kind": 1, "id": 700}])
    with FolderSource(tmp_path) as src:
        return read_structure(src, "Proj", UnknownRecorder())


def test_structure_rows_only_resolved_and_unknown_recorded(tmp_path):
    s = _structure(tmp_path)
    rows = netpro_view.structure_rows({"Proj": s})
    assert rows == [["Proj", "Industrial Ethernet", 1, 2], ["Proj", "PROFIBUS", 1, 1]]
    assert not any("kod" in str(c) for r in rows for c in r)            # çözülemeyen tip kullanıcı tablosunda yok
    unk = UnknownRecorder()
    assert netpro_view.record_unknown({"Proj": s}, unk) == 1
    assert netpro_view.record_unknown({"Proj": s}, unk) == 0            # tekrar çağrı çift kayıt yazmaz
    e = unk.entries[0]
    assert e.reason == "bilinmeyen subnet tipi" and e.raw == "0x145101" and e.path.lower().endswith("s7nonfgx.tab")


def test_collect_structure_and_report_excel(tmp_path):
    _structure(tmp_path)
    unk = UnknownRecorder()
    with FolderSource(tmp_path) as src:
        got = netpro_view.collect_structure(src, ["Proj", "Bos"], unk)
    assert list(got) == ["Proj"] and len(unk) == 1
    (tmp_path / "e").mkdir()
    an = analyze(tmp_path / "e")
    an.net_structure = got
    md = render_markdown(an, build_document(an, full=True))
    table = md.split("## Ağ yapısı", 1)[1].split("\n## ", 1)[0]
    assert "Industrial Ethernet" in table and "PROFIBUS" in table and "0x145101" not in table     # çözülemeyen tip tabloda yok
    assert any(e.raw == "0x145101" for e in an.unknown.entries)                                    # unknown'a gitti
    sh = next(s for s in build_workbook(an).sheets if s["name"] == "Baglantilar")
    text = " ".join(str(getattr(c, "value", c)) for r in sh["rows"] for c in r)
    assert "Industrial Ethernet" in text and "Subnet" in text and "0x145101" not in text
    assert not build_document(an, full=False) or "Ağ yapısı" not in _text(build_document(an, full=False))     # Word'de yok
