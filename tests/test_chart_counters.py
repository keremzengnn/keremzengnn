"""CFC / SFC sayaçları: SUBBLK ES_MAP kayıtları (BLOCKNAME sabit tür adları) + FB300 instance. Sentetik fixture."""
from pathlib import Path

from _comm_fixture import FIELDS, rec

from pcs7_analyzer import inventory as I
from pcs7_analyzer._dbfwriter import write_dbf
from pcs7_analyzer.discovery import discover_source
from pcs7_analyzer.parsers import subblk
from pcs7_analyzer.source import open_source


def _rows(fc300_instances=3, chain_db=4, actions=3, trans=3):
    rows, nr = [rec("00014", 300, "SFC_RTS", "ES_SFC", mc5len=100)], 1
    for name, n in (("GROUP", 5), ("TASK", 2), ("ACTION", actions), ("TRANS", trans), ("WEIRD", 1)):
        for _ in range(n):
            rows.append(rec("00012", nr, name, "ES_MAP", mc5len=10)), 
            nr += 1
    for name, n in (("INSTANCE", 7), ("CHAIN_DB", chain_db), ("POOL", 2)):
        for _ in range(n):
            rows.append(rec("00010", nr, name, "ES_MAP", ssb=b"\x05\x00\x00", mc5len=4))
            nr += 1
    for _ in range(fc300_instances):
        rows.append(rec("00010", nr, "INSTANCE", "ES_MAP", ssb=bytes([0x0A, 300 & 255, 300 >> 8, 0, 5]), mc5len=4))
        nr += 1
    rows.append(rec("00012", 900, "GROUP", "BM", mc5len=10))          # custom FC adı GROUP: sayılmaz
    return rows


def _build(folder: Path, **kw) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    write_dbf(folder / "SUBBLK.DBF", FIELDS, _rows(**kw), memo="db4")
    return folder / "SUBBLK.DBF"


def test_counters(tmp_path):
    bf = subblk.parse_subblk(_build(tmp_path / "a"))
    c = subblk.chart_counters(bf)
    assert (c["runtime_groups"], c["tasks"], c["sfc_actions"], c["sfc_trans"]) == (5, 2, 3, 3)
    assert c["cfc_instances"] == 10 and c["pools"] == 2        # INSTANCE: 7 + FB300 instance DB'leri 3 (ES_MAP DB'ler)
    assert c["fb300"] == 3 and c["sfc_charts"] == 3 and c["chain_db"] == 4 and c["sfc_types"] == 1
    assert bf.cfc_counts["diğer"] == 1 and c["notes"] == []


def test_mismatch_notes(tmp_path):
    c = subblk.chart_counters(subblk.parse_subblk(_build(tmp_path / "b", actions=2)))
    assert any("ACTION" in n and "TRANS" in n for n in c["notes"]) and any("FB300" in n for n in c["notes"])


def test_no_es_map_empty(tmp_path):
    d = tmp_path / "c"
    d.mkdir()
    write_dbf(d / "SUBBLK.DBF", FIELDS, [rec("00012", 1, "GROUP", "BM", mc5len=1)], memo="db4")
    assert subblk.chart_counters(subblk.parse_subblk(d / "SUBBLK.DBF")) == {}


def test_inventory_cell_and_wording(tmp_path):
    bf = subblk.parse_subblk(_build(tmp_path / "d"))
    cell = I._chart_cell(bf)
    assert "5 runtime group" in cell and "SFC 3" in cell
    assert "SFC type" not in cell and "ACTION" not in cell and "CHAIN_DB" not in cell      # ayrıntı hücrede değil
    assert "chart sayısı" not in cell.lower()
