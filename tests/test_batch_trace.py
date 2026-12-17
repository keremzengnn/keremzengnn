"""SIMATIC BATCH izi (BatchPrj/batch.ini + [BATCH_SOFTWARE]), AMDBase.db yardımcı tabloları, PH ağacı okunamadı durumu. Sentetik."""
import pytest

from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.collect import needed
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.discovery import discover
from pcs7_analyzer.forensics import probable_subsystem
from pcs7_analyzer.parsers.plant_hierarchy import parse_amdbase
from pcs7_analyzer.readiness import coverage_table
from test_plant_hierarchy import CONT, LINK, PS, TREE, _cont_row, _header, _page, _systable_row


def _mk(root, rel, data):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


def test_batch_ini_marks_trace(tmp_path):
    _mk(tmp_path, "P1/BatchPrj/batch.ini", b"[BATCH_SOFTWARE]\r\nKey=1\r\n")
    d = discover(tmp_path)
    assert d.markers.get("batch") == 1
    assert "batch" in d.input_kinds()


def test_batch_ini_without_signature_not_marked(tmp_path):
    _mk(tmp_path, "P1/BatchPrj/batch.ini", b"[OTHER]\r\nKey=1\r\n")
    _mk(tmp_path, "P1/readme/other.ini", b"[BATCH_SOFTWARE]\r\n")        # ad tutmuyor
    assert not discover(tmp_path).markers.get("batch")


def test_batch_ini_utf16(tmp_path):
    _mk(tmp_path, "P1/BatchPrj/batch.ini", "[BATCH_SOFTWARE]\r\nA=1\r\n".encode("utf-16-le"))
    assert discover(tmp_path).markers.get("batch") == 1


def test_batch_ini_subsystem_and_collect():
    assert probable_subsystem("P1/BatchPrj/batch.ini") == "batch"
    assert needed("P1/BatchPrj/batch.ini", 200) is True
    assert needed("P1/BatchPrj/batch.ini", 10_000_000) is False


def test_readiness_batch_row_trace_wording(tmp_path):
    root = build_demo_project(tmp_path / "d")
    _mk(root, "BatchPrj/batch.ini", b"[BATCH_SOFTWARE]\r\n")
    r = {x.key: x for x in coverage_table(analyze(root))}["batch"]
    assert r.status == "Kısmen" and r.found.startswith("Evet")
    assert "BATCH izi bulundu (BATCH projesi içeriği okunmadı)" in r.missing
    assert "yok" not in r.missing.lower().replace("okunmadı", "")


def test_readiness_batch_absent_keeps_negative_wording(tmp_path):
    r = {x.key: x for x in coverage_table(analyze(build_demo_project(tmp_path / "d")))}["batch"]
    assert r.status == "Yok" and "kullanılmadığı anlamına gelmez" in r.missing


def _db_aux(tmp_path, with_aux=True):
    rows = [_cont_row(**d) for d in TREE]
    pages = [_header(0)]
    cat = [_systable_row(CONT, len(TREE) + 1, 2, "FHContTable"), _systable_row(LINK, 0, 4, "FHContLinkTable")]
    if with_aux:
        cat += [_systable_row(171, 3, 9, "BatchPcellTable"), _systable_row(172, 0, 9, "RCobjProjTable")]
    pages.append(_page(1, cat))
    pages.append(_page(CONT, rows[:4], nxt=3))
    pages.append(_page(CONT, rows[4:], prev=2))
    pages.append(_page(LINK, []))
    pages.append(b"\x00" * PS)
    pages[0] = _header(len(pages))
    p = tmp_path / "AMDBase.db"
    p.write_bytes(b"".join(pages))
    return p


def test_amdbase_aux_tables_internal(tmp_path):
    ph = parse_amdbase(_db_aux(tmp_path))
    assert ph.aux_tables == {"BatchPcellTable": 3, "RCobjProjTable": 0}
    assert "aux_tables" not in ph.summary() and "BatchPcell" not in str(ph.summary())     # kullanıcı / özet çıktısında yok


def test_amdbase_without_aux_tables(tmp_path):
    assert parse_amdbase(_db_aux(tmp_path, with_aux=False)).aux_tables == {}


@pytest.mark.parametrize("nodes,expect", [(0, "Kısmen"), (6, "Var")])
def test_readiness_ph_unread_vs_read(tmp_path, nodes, expect):
    an = analyze(build_demo_project(tmp_path / "d"))
    an.plant_hierarchies = {"AS01": {"nodes": nodes, "tree_ok": bool(nodes)}}
    r = {x.key: x for x in coverage_table(an)}["plant"]
    assert r.status == expect
    if not nodes:
        assert "PH ağacı okunamadı (şema farklı)" in r.missing and r.read == "Hayır"
