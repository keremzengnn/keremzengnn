"""PCS 7 sürüm zinciri: .cfg yoksa station kaydındaki STEP 7 sürümü (blockmap.step7_fallback_versions) STEP 7 basamağında,
dahili düşük güven. Sentetik fixture; gerçek veri yok."""
from dbfwriter import SUBBLK_FIELDS, block, write_dbf
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.inventory import build_inventory
from test_blockmap_second_path import _project

MEMO = b"5.5.4.5_6.1.0.1|5.5.4.7_6.1.0.2"


def _build(root, memos, author="BM"):
    proj = _project(root, memos=memos)
    for hx, nr in (("00000011", 10), ("00000012", 20)):         # library author'ı olmasın: sürümü yalnız station kaydı versin
        write_dbf(proj / "ombstx" / "offline" / hx / "SUBBLK.DBF", SUBBLK_FIELDS,
                  [block("00004", nr, "F", "X", author=author)], memo="db4")
    return root


def _s7_rows(an):
    return [v for v in an.versions if v.item == "STEP 7 sürümü (station kaydından)"]


def test_station_record_gives_family_low_confidence(tmp_path):
    an = analyze(_build(tmp_path, [(0x21, 111853, MEMO)]))
    assert an.pcs7_family == "V8.1" and an.pcs7_family_source == "STEP 7"
    assert an.pcs7_family_confidence == "low"
    rows = _s7_rows(an)
    assert len(rows) == 1 and rows[0].value.startswith("V5.5 SP4") and "V8.1" in rows[0].value
    assert "111853" in rows[0].source and rows[0].confidence == "low"


def test_no_memo_no_candidate(tmp_path):
    an = analyze(_build(tmp_path, None))
    assert not _s7_rows(an) and an.pcs7_family is None


def test_station_record_never_makes_high_confidence_alone(tmp_path):
    # APL V8.1 library + station kaydı V8.1: station kaydı ikinci bağımsız kaynak sayılmaz
    an = analyze(_build(tmp_path, [(0x21, 111853, MEMO)], author="AdvLib81"))
    assert an.pcs7_family == "V8.1" and an.pcs7_family_confidence == "low"
    assert not any("kaynakları farklı" in o for o in an.open_items)


def test_conflict_with_library_is_open_item(tmp_path):
    an = analyze(_build(tmp_path, [(0x21, 111853, MEMO)], author="AdvLib91"))
    assert an.pcs7_family == "V9.1"                                # library > STEP 7
    assert any("Versiyon kaynakları farklı" in o for o in an.open_items)


def test_inventory_uses_station_record(tmp_path):
    inv = build_inventory(_build(tmp_path, [(0x21, 111853, MEMO)]))
    rows = [r for sh in inv.sheets for r in sh.rows if r[:2] == ["Yazılım", "PCS 7"]]
    assert rows and "V8.1" in rows[0][2] and "station kaydından" in rows[0][2]
