"""CFC / SFC chart kayıtları (DOTS02.DAT + DOTS00.IDX), PH bağlantısı, chart -> block instance. Tamamen UYDURMA sentetik veri."""
import datetime
import struct
from pathlib import Path

from pcs7_analyzer._dbfwriter import SUBBLK_FIELDS, block, fb_instance, sfb_instance, write_dbf
from pcs7_analyzer.parsers import cfc_charts as cc
from pcs7_analyzer.parsers import loadrefs as lr
from pcs7_analyzer.parsers import subblk
from pcs7_analyzer.parsers.plant_hierarchy import PhNode, PlantHierarchy

_BASE = datetime.datetime(1984, 1, 1)


def _ts(dt: datetime.datetime) -> bytes:
    d = dt - _BASE
    return struct.pack(">IH", (d.seconds * 1000) + d.microseconds // 1000, d.days)


def _rec(name, no, grp=1, sfc=False, created=None, modified=None, ver=b"", aux=0) -> bytes:
    r = bytearray(cc.REC)
    struct.pack_into("<HBB", r, 0, cc.OBJ_CHART, grp, 0)
    if modified:
        r[0x6C:0x72] = _ts(modified)
    if created:
        r[0x72:0x78] = _ts(created)
    r[0x79:0x79 + len(ver)] = ver
    r[0x80] = aux
    r[0x85:0x85 + len(name)] = name.encode()
    r[0xDE] = 2 if sfc else 1
    struct.pack_into("<I", r, 0xF8, (grp << 28) | no)
    return bytes(r)


def _dat(recs) -> bytes:
    buf = bytearray(cc.FIRST_REC) + b"".join(recs)
    buf += b"\0" * (-len(buf) % cc.PAGE)
    return bytes(buf)


def _idx(entries) -> bytes:
    """entries: [(ad, nesne ID, tip byte)] tek sayfaya (34 byte'lık girdiler ofset 0x27'den)."""
    pg = bytearray(cc.PAGE)
    o = cc.IDX_FIRST
    for n, i, t in entries:
        pg[o:o + len(n)] = n.encode()
        struct.pack_into("<I", pg, o + 22, i)
        pg[o + 26] = t
        o += cc.IDX_ENTRY
    return bytes(cc.PAGE) + bytes(pg)


def _env(tmp_path: Path, recs, idx_entries=None, pro=True) -> Path:
    env = tmp_path / "Proj" / "ES_LOC" / "1" / "ENV"
    env.mkdir(parents=True)
    (env / "DOTS02.DAT").write_bytes(_dat(recs))
    if idx_entries is not None:
        (env / "DOTS00.IDX").write_bytes(_idx(idx_entries))
    if pro:
        (env / "DOTS00.PRO").write_bytes(b"[GENERAL]\r\nName=X-ES\r\n[TIMESTAMP]\r\nDate=5.4.2024\r\nTime=7:34:42\r\n[UNIT]\r\n")
    return env


T1 = datetime.datetime(2020, 5, 17, 10, 20, 30)
T2 = datetime.datetime(2024, 3, 2, 13, 0, 5)


def _recs():
    return [
        _rec("CH_A", 2, grp=2, created=T1, modified=T2, ver=b"3.0"),
        _rec("CH_B", 3, grp=1, created=T1, modified=T1),
        _rec("SEQ_1", 4, grp=3, sfc=True, created=T1, modified=T2, ver=b"1.0"),
        _rec("@(1)", 5, grp=3),
        _rec("CH_C", 6, grp=4, aux=7),
    ]


def test_parse_records_fields(tmp_path):
    recs = cc.parse_records(_dat(_recs()))
    assert [r.name for r in recs] == ["CH_A", "CH_B", "SEQ_1", "@(1)", "CH_C"]
    a = recs[0]
    assert a.obj_id == (2 << 28 | 2) + 2 and a.group == 2 and a.version == "3.0" and a.kind == cc.KIND_CFC
    assert (a.created, a.modified) == ("2020-05-17 10:20:30", "2024-03-02 13:00:05")
    assert recs[1].created == recs[1].modified == "2020-05-17 10:20:30"
    assert recs[2].kind == cc.KIND_SFC
    assert recs[3].system and recs[3].created == "" and recs[3].version == ""
    assert recs[4].aux == 7


def test_empty_and_foreign_records_skipped():
    junk = bytearray(cc.REC)
    junk[0x85:0x89] = b"JUNK"                       # tip baytı 0x14 değil -> chart değil
    assert cc.parse_records(_dat([bytes(cc.REC), bytes(junk), _rec("OK", 9)])) == cc.parse_records(_dat([_rec("OK", 9)]))
    assert [r.name for r in cc.parse_records(_dat([bytes(cc.REC), bytes(junk), _rec("OK", 9)]))] == ["OK"]


def test_store_with_index_agreement(tmp_path):
    recs = _recs()
    parsed = cc.parse_records(_dat(recs))
    idx = [(r.name, r.obj_id, cc.OBJ_CHART) for r in parsed[:4]]         # 5. chart indekste yok
    idx.append(("OLD_NAME", parsed[0].obj_id, cc.OBJ_CHART))              # eski girdi (aynı ID, eski ad): sorun değil
    idx.append(("GRP_X", 0x10000005, cc.OBJ_RUNTIME_GROUP))
    st = cc.parse_chart_store(_env(tmp_path, recs, idx))
    assert st.error == "" and len(st.records) == 5
    assert st.index_agreement == 4 and st.idx_chart_entries == 5 and st.idx_runtime_groups == 1
    assert [r.indexed for r in st.records] == [True, True, True, True, False]
    assert st.timestamp == "2024-04-05 07:34:42" and st.pro_name == "X-ES"
    assert st.counts() == {"records": 5, "cfc": 3, "sfc": 1, "system": 1, "index_agreement": 4, "idx_charts": 5}
    assert [r.name for r in st.user] == ["CH_A", "CH_B", "SEQ_1", "CH_C"]


def test_store_without_index_or_pro(tmp_path):
    st = cc.parse_chart_store(_env(tmp_path, _recs(), None, pro=False))
    assert st.index_agreement is None and st.timestamp == "" and len(st.records) == 5


def test_store_damaged_never_raises(tmp_path):
    assert cc.parse_chart_store(tmp_path / "yok").error
    env = tmp_path / "e" / "ES_LOC" / "1" / "ENV"
    env.mkdir(parents=True)
    (env / "DOTS02.DAT").write_bytes(b"\x00" * 100)
    assert cc.parse_chart_store(env).error == "DOTS02.DAT kayıt alanı yok"
    (env / "DOTS02.DAT").write_bytes(_dat(_recs()))
    (env / "DOTS00.IDX").write_bytes(b"\xff" * 5000)                       # çöp indeks: kayıtlar yine okunur
    st = cc.parse_chart_store(env)
    assert len(st.records) == 5 and st.error == ""


def test_chart_probe_reports_counts_without_names(tmp_path):
    from pcs7_analyzer.probes import chart_probe
    from pcs7_analyzer.source import FolderSource
    recs = _recs()
    parsed = cc.parse_records(_dat(recs))
    _env(tmp_path, recs, [(r.name, r.obj_id, cc.OBJ_CHART) for r in parsed])
    with FolderSource(tmp_path) as src:
        text = "\n".join(chart_probe(src))
    assert "chart kayıtları (DOTS02" in text and "5 kayıt, CFC 4, SFC 1, '@' sistem 1" in text
    assert "IDX ad+ID örtüşmesi 5/5" in text
    assert "CH_A" not in text and "SEQ_1" not in text


def test_find_env_dirs(tmp_path):
    env = _env(tmp_path, _recs())
    assert cc.find_env_dirs(tmp_path / "Proj") == [env]
    assert cc.find_env_dirs(tmp_path / "bos") == []


def _ph(links):
    """links: {klasör ObjId: [(tip, nesne ID)]}; iki seviyeli ağaç: kök 1 -> 2."""
    ph = PlantHierarchy()
    ph.nodes = {1: PhNode(1, "Plant", is_root=True, level=0, declared_children=1),
                2: PhNode(2, "Area", parent_id=1, level=1)}
    for fid, objs in links.items():
        ph.nodes[fid].objects = [(t, i, 0x1101001, 1) for t, i in objs]
    ph.tree_ok = True
    return ph


def test_link_plant_hierarchy_ids_kinds_and_unlinked(tmp_path):
    st = cc.parse_chart_store(_env(tmp_path, _recs()))
    ids = {r.name: r.obj_id for r in st.records}
    ph = _ph({2: [(0x1101002, ids["CH_A"]), (0x1101002, ids["CH_B"]), (0x1101003, ids["SEQ_1"])],
              1: [(0x1101002, ids["CH_C"])]})
    placed, info = cc.link_plant_hierarchy(st, ph)
    by = {p.record.name: p for p in placed}
    assert by["CH_A"].ph_path == "Plant\\Area" and by["CH_C"].ph_path == "Plant" and by["SEQ_1"].ph_kind == "sfc"
    assert by["@(1)"].ph_folder_id is None
    assert info == {"ph_links": 4, "matched": 4, "unmatched_ph": 0, "unlinked_records": 1, "kind_agree": 4, "tree_ok": True}
    assert cc.verify(st, info) == []


def test_verify_reports_mismatch(tmp_path):
    st = cc.parse_chart_store(_env(tmp_path, _recs()))
    ids = {r.name: r.obj_id for r in st.records}
    ph = _ph({2: [(0x1101002, ids["CH_A"]), (0x1101003, ids["CH_B"]), (0x1101002, 0x20000999)]})   # CH_B kind uyuşmaz, biri yok
    _, info = cc.link_plant_hierarchy(st, ph)
    probs = cc.verify(st, info)
    assert info["unmatched_ph"] == 1 and info["kind_agree"] == 1
    assert any("DOTS02'de yok" in p for p in probs) and any("CFC/SFC" in p for p in probs)


# ---------------------------------------------------------------------------------- chart -> block instance
def _subblk(folder: Path, with_dbt=True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    recs = [
        block("00014", 100, name="BLK_CUSTOM", author="INTEG", family="F1"),
        block("00014", 101, name="BLK_APL", author="AdvLib81", family="F2"),
        block("00010", 500, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(100)),
        block("00010", 501, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(101)),
        block("00010", 502, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(100)),
        block("00010", 503, family="X", name="INSTANCE", author="ES_MAP", ssb=sfb_instance(46)),
        block("00010", 504, family="X", name="INSTANCE", author="ES_MAP", ssb=b"\x05\x00\x00"),     # global DB
        block("00010", 505, family="X", name="INSTANCE", author="ES_MAP", ssb=None),
    ]
    write_dbf(folder / "SUBBLK.DBF", SUBBLK_FIELDS, recs, memo="db4" if with_dbt else None)
    return folder / "SUBBLK.DBF"


_LOG = "\r\n".join([
    "", " ***** LoadRefs of <P\\S\\C\\Prog\\Charts> on 04/05/24 10:11:12", "",
    "CH_A [FC10] (LD ) -> (LD ) -> CH_A.M1 [DB500] (LD )",
    "CH_A [FC10] (LD ) -> (LD ) -> CH_A.M2 [DB501] (LD )",
    "CH_B [FC11] (LD ) -> (LD ) -> CH_A.M1 [DB500] (LD )",          # CH_B, CH_A'nın block'una başvuruyor (sahip CH_A)
    "CH_B [FC11] (LD ) -> (LD ) -> CH_B.X [DB502] (LD )",
    "CH_B [FC11] (LD ) -> (LD ) -> CH_B.Y [DB503] (LD )",
    "CH_B [FC11] (LD ) -> (LD ) -> CH_B.Z [DB504] (LD )",
    "CH_B [FC11] (LD ) -> (LD ) -> CH_B.W [DB999] (LD )",          # SUBBLK'ta yok
    "@OB1_@(1)_(1) [FC1] (LD ) -> (LD ) -> @(1).S [DB600] (LD )",
    "",
])


def test_db_instance_map(tmp_path):
    m = cc.db_instance_map(_subblk(tmp_path / "a"))
    assert m == {500: ("FB", 100), 501: ("FB", 101), 502: ("FB", 100), 503: ("SFB", 46)}
    assert cc.db_instance_map(_subblk(tmp_path / "b", with_dbt=False)) == {}


def test_db_instance_map_matches_subblk_counts(tmp_path):
    dbf = _subblk(tmp_path / "a")
    bf = subblk.parse_subblk(dbf)
    m = cc.db_instance_map(dbf)
    assert sum(bf.instances_per_fb.values()) == len(m)
    from collections import Counter
    assert Counter(m.values()) == Counter({k: v for k, v in bf.instances_per_fb.items()})


def test_chart_blocks_owner_fb_and_library(tmp_path):
    dbf = _subblk(tmp_path / "a")
    log = tmp_path / "LOADREFS.LOG"
    log.write_bytes(_LOG.encode("latin1"))
    sec = lr.parse_loadrefs(log).latest
    bf = subblk.parse_subblk(dbf)
    hd = {(h.kind, h.number): h for h in bf.blocks}
    cb, info = cc.chart_blocks(sec, cc.db_instance_map(dbf), hd)
    assert set(cb) == {"CH_A", "CH_B"}                              # '@' sistem chart'ı yok
    assert [(u.instance, u.db) for u in cb["CH_A"]] == [("CH_A.M1", 500), ("CH_A.M2", 501)]
    by = {u.instance: u for u in cb["CH_B"]}
    assert "CH_A.M1" not in by                                        # başka chart'ın block'u CH_B'ye yazılmaz (sahip = ilk parça)
    assert info == {"instances": 6, "dbs": 6, "resolved": 4, "unresolved": 2}   # DB504 (global) + DB999 (yok)
    a1 = cb["CH_A"][0]
    assert a1.fb == ("FB", 100) and a1.fb_name == "BLK_CUSTOM" and a1.category is not None
    a2 = cb["CH_A"][1]
    assert a2.fb == ("FB", 101) and a2.category is None              # Siemens library (APL V8.1): listelenmez
    assert by["CH_B.Y"].fb == ("SFB", 46) and by["CH_B.Y"].fb_name == ""     # header yok -> ad boş
    assert by["CH_B.Z"].fb is None and by["CH_B.W"].fb is None


def test_chart_blocks_without_headers(tmp_path):
    log = tmp_path / "LOADREFS.LOG"
    log.write_bytes(_LOG.encode("latin1"))
    sec = lr.parse_loadrefs(log).latest
    cb, info = cc.chart_blocks(sec, {500: ("FB", 100)})
    assert cb["CH_A"][0].fb == ("FB", 100) and cb["CH_A"][0].library == "" and cb["CH_A"][0].category is None
    assert info["resolved"] == 1


def test_loadrefs_instance_dbs(tmp_path):
    log = tmp_path / "LOADREFS.LOG"
    log.write_bytes(_LOG.encode("latin1"))
    ch = lr.parse_loadrefs(log).charts["CH_A"]
    assert ch.instance_dbs == {"CH_A.M1": 500, "CH_A.M2": 501}
