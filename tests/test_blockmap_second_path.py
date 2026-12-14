"""blockmap: station -> CPU ikinci bağımsız yol (RELID 1315838) ve station STEP 7 sürüm memo'su (111853). Sentetik; gerçek veri yok."""
import json
from pathlib import Path

from dbfwriter import SUBBLK_FIELDS, block, write_dbf
from pcs7_analyzer._dbfwriter import HW_HRELATI_FIELDS, write_project_links
from pcs7_analyzer.blockmap import parse_step7_versions, resolve, step7_fallback_versions
from pcs7_analyzer.source import open_source

CPU_OBJTYP = 1327361
STATION_REL = 1315838
PROGS = [{"id": 3, "name": "Prog_A", "folder_id": 0x11, "cpu_id": 900, "cpu_name": "CPU 417-4H", "station_id": 0x21,
          "station_name": "ST_NORTH"},
         {"id": 5, "name": "Prog_B", "folder_id": 0x12, "cpu_id": 901, "cpu_name": "CPU 410-5H", "station_id": 0x22,
          "station_name": "ST_SOUTH"}]


def _rel(s, rid, t, tt):
    return {"SOBJID": s, "SOBJTYP": 1315650, "RELID": rid, "TOBJID": t, "TOBJTYP": tt, "TUNITID": 0, "TUNITTYP": 0}


def _project(root, *, first_path_for=(900, 901), second=((0x21, 900), (0x22, 901)), memos=None):
    proj = root / "MP" / "P1"
    proj.mkdir(parents=True)
    (proj / "P1.s7p").write_bytes(b"x")
    for hx, nr in (("00000011", 10), ("00000012", 20)):
        d = proj / "ombstx" / "offline" / hx
        d.mkdir(parents=True)
        write_dbf(d / "SUBBLK.DBF", SUBBLK_FIELDS, [block("00004", nr, "F", "X", author="AdvLib81")], memo="db4")
    write_project_links(proj, PROGS)
    cpu_rel = proj / "hOmSave7" / "s7hk41ax" / "HRELATI1.DBF"
    keep = [r for r in _read(cpu_rel) if r["RELID"] == 16 or r["SOBJID"] in first_path_for]
    write_dbf(cpu_rel, HW_HRELATI_FIELDS, keep, memo=None)                 # CPU -> station (1314972) yalnız seçilenlerde
    write_dbf(proj / "hOmSave7" / "s7hstatx" / "HRELATI1.DBF", HW_HRELATI_FIELDS,
              [_rel(s, STATION_REL, c, CPU_OBJTYP) for s, c in second], memo=None)
    if memos is not None:
        write_dbf(proj / "hOmSave7" / "s7hstatx" / "HATTRME1.DBF",
                  [("IDM", "N", 10), ("ATTRIIDM", "N", 10), ("MEMOARRAYM", "M", 10)],
                  [{"IDM": i, "ATTRIIDM": a, "MEMOARRAYM": m} for i, a, m in memos], memo="db4")
    return proj


def _read(path):
    from pcs7_analyzer._vendor import dbfread
    return [{k.upper(): v for k, v in r.items()} for r in dbfread.DBF(str(path), encoding="latin1")]


def _resolve(root):
    with open_source(root) as src:
        return resolve(src, ["MP/P1"])


def test_second_path_fills_missing_link(tmp_path):
    _project(tmp_path, first_path_for=())                                  # mevcut yollar boş: yalnız 1315838
    bm = _resolve(tmp_path)
    a = bm.for_folder("MP/P1/ombstx/offline/00000011")
    b = bm.for_folder("MP/P1/ombstx/offline/00000012")
    assert (a.station_name, b.station_name) == ("ST_NORTH", "ST_SOUTH")
    assert any("RELID 1315838" in e and "ikinci yol" in e for e in a.evidence)
    assert not [u for u in bm.unknown if "CPU bulundu, station bağı yok" in u]   # orphan / uyarı yok


def test_existing_path_wins_and_agreement_is_silent(tmp_path):
    _project(tmp_path)                                                     # iki yol aynı station'ı söylüyor
    bm = _resolve(tmp_path)
    a = bm.for_folder("MP/P1/ombstx/offline/00000011")
    assert a.station_name == "ST_NORTH" and not any("ikinci yol" in e for e in a.evidence)
    assert not bm.unknown


def test_conflict_keeps_existing_and_warns(tmp_path):
    _project(tmp_path, second=((0x22, 900), (0x22, 901)))                  # CPU 900: ikinci yol başka station diyor
    bm = _resolve(tmp_path)
    a = bm.for_folder("MP/P1/ombstx/offline/00000011")
    assert a.station_name == "ST_NORTH"                                    # mevcut yol kazanır
    warn = [u for u in bm.unknown if "ikinci yol" in u]
    assert len(warn) == 1 and "CPU 900" in warn[0] and warn[0].startswith("blockmap | ")


def test_second_path_ignores_station_typed_target(tmp_path):
    proj = _project(tmp_path, first_path_for=(), second=())
    write_dbf(proj / "hOmSave7" / "s7hstatx" / "HRELATI1.DBF", HW_HRELATI_FIELDS,
              [_rel(0x21, STATION_REL, 900, 1315650)], memo=None)           # TOBJTYP station tipi: CPU değil
    bm = _resolve(tmp_path)
    assert bm.for_folder("MP/P1/ombstx/offline/00000011").station_id is None


def test_station_step7_memo_is_low_confidence_model_field(tmp_path):
    memo = b"5.5.4.5_6.1.0.1|5.5.4.7_6.1.0.2|5.5.2.0_6.0.0.1"
    _project(tmp_path, memos=[(0x21, 111853, memo), (0x21, 4098, b"ignored"), (0x22, 111853, b"junk"),
                              (999, 111853, memo)])                         # 999 station değil
    bm = _resolve(tmp_path)
    info = bm.station_step7[("MP/P1", 0x21)]
    assert info.versions == ["5.5.4.7", "5.5.4.5", "5.5.2.0"] and info.confidence == "low"
    assert "111853" in info.source and ("MP/P1", 0x22) not in bm.station_step7 and ("MP/P1", 999) not in bm.station_step7
    assert step7_fallback_versions(bm) == ["5.5.4"]
    assert step7_fallback_versions(bm, have_cfg=True) == []                 # .cfg varsa öncelik cfg'de


def test_parse_step7_versions_edge_cases():
    assert parse_step7_versions(None) == [] and parse_step7_versions(b"") == []
    assert parse_step7_versions(b"\x00\xff garbage 12.3") == []
    assert parse_step7_versions(b"5.5.4.5_6.1.0.1|5.5.4.5_6.1.0.1") == ["5.5.4.5"]


def test_hw_codes_lists_new_codes_unconfirmed():
    p = Path(__file__).resolve().parent.parent / "pcs7_analyzer" / "data" / "hw_codes.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    rel = next(e for e in d["relations"] if e["code"] == STATION_REL)
    memo = next(e for e in d["station_memos"] if e["code"] == 111853)
    assert rel["confirmed"] is False and memo["confirmed"] is False
