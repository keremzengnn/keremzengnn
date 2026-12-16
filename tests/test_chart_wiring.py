"""DOTS02 chart deposu / chart başına custom block / s7asrcom source listesi -> analiz + envanter + paket. Tamamen sentetik."""
import datetime
import zipfile
from pathlib import Path

from pcs7_analyzer._dbfwriter import SUBBLK_FIELDS, block, fb_instance, write_dbf
from pcs7_analyzer.analyze import (analyze, chart_custom_text, chart_store_line, collect_chart_custom, collect_chart_stores,
                                   collect_sources, sources_text)
from pcs7_analyzer.collect import collect, deep_candidate, needed
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import CHART_SUMMARY_SHEET, build_inventory, render_html, write_outputs
from pcs7_analyzer.parsers import cfc_charts as cc
from pcs7_analyzer.parsers import s7sources as ss
from pcs7_analyzer.source import FolderSource, open_source
from test_cfc_charts import T1, T2, _dat, _idx, _rec
from test_s7sources import _mk

AS02 = "DEMO_MP/AS02"
LOG = "\r\n".join([
    "", f" ***** LoadRefs of <DEMO_MP\\AS02\\CPU 1\\AS02_Prog\\Charts> on 04/05/24 10:11:12", "",
    "CH_A [FC10] (LD ) -> (LD ) -> CH_A.M1 [DB500] (LD )",
    "CH_A [FC10] (LD ) -> (LD ) -> CH_A.M2 [DB501] (LD )",
    "CH_A [FC10] (LD ) -> (LD ) -> CH_A.M3 [DB502] (LD )",
    "CH_B [FC11] (LD ) -> (LD ) -> CH_B.X [DB503] (LD )",
    "CH_C [FC12] (LD ) -> (LD ) -> CH_C.X [DB501] (LD )",
    "@OB1_@(1)_(1) [FC1] (LD ) -> (LD ) -> @(1).S [DB600] (LD )", ""])


def _recs():
    return [_rec("CH_A", 2, grp=2, created=T1, modified=T2), _rec("CH_B", 3, grp=1, created=T1, modified=T1),
            _rec("CH_C", 4, grp=1, created=T1, modified=T1),
            _rec("SEQ_1", 5, grp=3, sfc=True, created=T1, modified=T2), _rec("@(1)", 6, grp=3)]


def _put_charts(bk: Path, pd: str = AS02):
    env = bk / pd / "ES_LOC" / "1" / "ENV"
    env.mkdir(parents=True, exist_ok=True)
    recs = _recs()
    (env / "DOTS02.DAT").write_bytes(_dat(recs))
    parsed = cc.parse_records(_dat(recs))
    (env / "DOTS00.IDX").write_bytes(_idx([(r.name, r.obj_id, cc.OBJ_CHART) for r in parsed]))
    (env / "DOTS00.PRO").write_bytes(b"[GENERAL]\r\nName=X-ES\r\n[TIMESTAMP]\r\nDate=5.4.2024\r\nTime=7:34:42\r\n[UNIT]\r\n")
    gen = bk / pd / "ES_LOC" / "1" / "GEN"
    gen.mkdir(parents=True, exist_ok=True)
    (gen / "LOADREFS.LOG").write_bytes(LOG.encode("latin1"))


def _put_subblk(bk: Path, pd: str = AS02):
    """AS02 block klasörünü custom (integratör 'BM') + F-System + APL FB'li sentetik SUBBLK ile değiştirir."""
    folder = next((bk / pd / "ombstx" / "offline").iterdir())
    recs = [block("00014", 100, name="BLK_CUSTOM", author="BM", family="F1"),
            block("00014", 101, name="BLK_APL", author="AdvLib81", family="F2"),
            block("00014", 102, name="BLK_SIS", author="F_SAFE13", family="F3"),
            block("00010", 500, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(100)),
            block("00010", 501, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(100)),
            block("00010", 502, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(101)),
            block("00010", 503, family="X", name="INSTANCE", author="ES_MAP", ssb=fb_instance(102))]
    write_dbf(folder / "SUBBLK.DBF", SUBBLK_FIELDS, recs, memo="db4")


def _put_sources(bk: Path, pd: str = AS02):
    t = datetime.datetime(2023, 11, 24, 14, 5, 9)
    _mk(bk / pd, [(1, "Sources")], {1: [(10, ss.TYPE_STL, "OB1_SRC", t), (11, ss.TYPE_SCL, "FB_SRC", t), (12, ss.TYPE_SCL, "FB_SRC2", t)]})
    d = bk / pd / "s7asrcom" / "00000001"
    (d / "0000000a.AWL").write_bytes(b"ORGANIZATION_BLOCK OB1 customer secret code")
    (d / "0000000b.SCL").write_bytes(b"FUNCTION_BLOCK FB1 customer secret code")


def _bk(tmp_path) -> Path:
    bk = build_demo_project(tmp_path / "d")
    _put_subblk(bk)
    _put_charts(bk)
    _put_sources(bk)
    return bk


# ------------------------------------------------------------------------------------------------ collect
def test_needed_chart_store_limits_and_source_text():
    assert needed("MP/P1/ES_LOC/2/ENV/DOTS02.DAT", 5_000_000)
    assert needed("MP/P1/ES_LOC/2/ENV/DOTS00.IDX", 7_900_000)
    assert not needed("MP/P1/ES_LOC/2/ENV/DOTS02.DAT", 9_000_000)
    assert not needed("MP/P1/ES_LOC/2/ENV/DOTS00.DAT", 5_000_000)         # yalnız bu iki dosya 8 MB
    assert not needed("MP/P1/ES_GLOB/1/ENV/DOTS02.DAT", 5_000_000)
    assert needed("MP/P1/ES_LOC/2/ENV/DOTS00.PRO", 2_000)
    assert needed("MP/P1/s7asrcom/00000001/S7CONTAI.DBF", 4_000)
    for ext in ("AWL", "SCL", "INP", "awl"):
        assert not needed(f"MP/P1/s7asrcom/00000001/0000000a.{ext}", 2_000)
        assert deep_candidate(f"MP/P1/s7asrcom/00000001/0000000a.{ext}", 2_000) == ""


# ------------------------------------------------------------------------------------------------ analiz
def test_analysis_chart_store_custom_sources(tmp_path):
    bk = _bk(tmp_path)
    an = analyze(bk)
    assert len(an.chart_store_info) == 1
    r = an.chart_store_info[0]
    assert (r["cfc"], r["sfc"], r["system"], r["records"]) == (3, 1, 1, 5) and r["project_dir"] == AS02
    assert r["ph_links"] == 0 and r["ph_linked"] == 0
    assert chart_store_line(an.chart_store_info) == "3 chart CFC · 1 SFC · 1 sistem"
    assert [len(s.records) for s in an.chart_store] == [5]                        # report.source_cmt_lines sözleşmesi (ChartStore listesi)
    assert an.chart_store[0].path == f"{AS02}/ES_LOC/1/ENV"                       # geçici klasör yolu sızmaz
    # custom / SIS: CH_A (BLK_CUSTOM x2 + APL), CH_B (BLK_SIS), CH_C (BLK_CUSTOM); APL sayılmaz
    c = an.chart_custom[0]
    assert (c["charts"], c["custom_charts"], c["instances"]) == (3, 3, 4)
    assert [(x["chart"], x["count"]) for x in c["rows"]] == [("CH_A", 2), ("CH_B", 1), ("CH_C", 1)]
    assert c["rows"][0]["blocks"] == ["FB100 BLK_CUSTOM ×2"] and c["rows"][1]["blocks"] == ["FB102 BLK_SIS"]
    assert chart_custom_text(an.chart_custom) == "AS02: 3 / 3 chart custom veya SIS block kullanıyor"
    # source: 1 STL + 2 SCL; kaynak metni okunmaz
    assert an.sources[0].total_sources == 3 and sources_text(an.source_info) == "3 source (STL 1 · SCL 2)"
    assert an.sources[0].path == f"{AS02}/s7asrcom"
    assert not any("secret" in str(v) for v in (an.chart_store_info, an.source_info))


def test_no_data_means_empty_and_no_warning(tmp_path):
    an = analyze(build_demo_project(tmp_path / "d"))
    assert an.chart_store == an.chart_custom == an.sources == [] and an.chart_store_info == []
    assert not [w for w in an.warnings if "chart" in w.lower() or "source" in w.lower()]


def test_chart_names_not_in_report_json(tmp_path):
    from pcs7_analyzer.report import render_json
    an = analyze(_bk(tmp_path))
    text = render_json(an)
    assert "CH_A" not in text and "CH_B" not in text and "SEQ_1" not in text


def test_package_listed_but_content_missing_is_not_a_warning(tmp_path):
    bk = _bk(tmp_path)
    dat = bk / AS02 / "ES_LOC" / "1" / "ENV" / "DOTS02.DAT"
    dat.write_bytes(dat.read_bytes() + b"\x00" * (9 * 1024 * 1024))          # > 8 MB: pakete içerik girmez, manifestte listelenir
    z = tmp_path / "paket.zip"
    collect(bk, z, log=lambda m: None)
    an = analyze(z)
    assert an.chart_store == [] and not [w for w in an.warnings if "chart deposu" in w]
    assert any(e.module == "chart_store" and "içerik pakette yok" in e.reason for e in an.unknown.entries)
    inv = build_inventory(z)
    assert not [w for w in inv.warnings if "chart / source" in w]


def test_corrupt_files_isolated(tmp_path):
    bk = _bk(tmp_path)
    (bk / AS02 / "ES_LOC" / "1" / "ENV" / "DOTS02.DAT").write_bytes(b"\x00" * 50)
    (bk / AS02 / "s7asrcom" / "S7CNTREF.DBF").write_bytes(b"garbage")
    an = analyze(bk)
    assert an.chart_store == [] and an.sources == []
    assert any("chart deposu" in w for w in an.warnings) and any("source listesi" in w for w in an.warnings)


# ------------------------------------------------------------------------------------------------ envanter
def test_inventory_rows_and_sheet(tmp_path):
    bk = _bk(tmp_path)
    inv = build_inventory(bk)
    cs = next(s for s in inv.sheets if s.name == "Mevcut durum")
    rows = {r[1]: r[2] for r in cs.rows}
    assert rows["Chart kayıtları (ES)"] == "3 chart CFC · 1 SFC · 1 sistem"
    assert rows["Custom / SIS block'lu chart"].startswith("AS02: 3 / 3 chart")
    assert "CH_A" not in rows["Custom / SIS block'lu chart"]
    assert rows["S7 source (STL / SCL)"] == "3 source (STL 1 · SCL 2)"
    sh = next(s for s in inv.sheets if s.name == CHART_SUMMARY_SHEET)
    assert sh.headers == ["AS", "Chart", "PH yolu", "Custom block sayısı", "Block'lar"]
    assert [(r[1], r[3]) for r in sh.rows] == [("CH_A", 2), ("CH_B", 1), ("CH_C", 1)]
    # analizle aynı sayılar (tekrar okunmadan)
    an = analyze(bk)
    assert [r["chart"] for r in an.chart_custom[0]["rows"]] == [r[1] for r in sh.rows]


def test_single_chart_source_when_store_read(tmp_path):
    """DOTS02 okunduysa envanter 'Mevcut durum' ve rapor 'Mevcut mimari' tek chart sayısı yazar (LOADREFS sistem chart'ı yok)."""
    from pcs7_analyzer import report
    bk = _bk(tmp_path)
    inv = build_inventory(bk)
    cs = next(s for s in inv.sheets if s.name == "Mevcut durum")
    assert not any(r[1] == "Chart sayımı" for r in cs.rows)
    assert not any("sistem chart'ı" in str(c) for s in inv.sheets for r in s.rows for c in r)
    an = analyze(bk)
    assert an.chart_counts and any(r.get("system") for r in an.chart_counts)       # LOADREFS verisi var, yazılmaz
    items = [i for i in report.architecture_items(an) if i.startswith("**Chart:**")]
    assert items == ["**Chart:** 3 chart CFC · 1 SFC · 1 sistem."]


def test_inventory_html_has_no_chart_names_xlsx_has(tmp_path):
    bk = _bk(tmp_path)
    inv = build_inventory(bk)
    assert "CH_A" not in render_html(inv)
    out = tmp_path / "o"
    write_outputs(inv, out)
    with zipfile.ZipFile(out / "envanter.xlsx") as zf:
        blob = b"".join(zf.read(n) for n in zf.namelist())
    assert b"CH_A" in blob and CHART_SUMMARY_SHEET.encode("utf-8") in blob


def test_inventory_nothing_when_no_data(tmp_path):
    inv = build_inventory(build_demo_project(tmp_path / "d"))
    names = [s.name for s in inv.sheets]
    assert CHART_SUMMARY_SHEET not in names
    cs = next(s for s in inv.sheets if s.name == "Mevcut durum")
    assert not any(r[1] in ("Chart kayıtları (ES)", "S7 source (STL / SCL)", "Custom / SIS block'lu chart") for r in cs.rows)


# ------------------------------------------------------------------------------------------------ paket = orijinal
def test_package_parity_and_no_source_text(tmp_path):
    bk = _bk(tmp_path)
    z = tmp_path / "paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert not st["errors"]
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
        assert any(n.endswith("ENV/DOTS02.DAT") for n in names)
        assert any(n.endswith("S7CONTAI.DBF") for n in names)
        assert not any(n.lower().endswith((".awl", ".scl", ".inp")) for n in names if "s7asrcom" in n.lower() and not n.endswith(".csv"))
        assert b"secret" not in b"".join(zf.read(n) for n in names if "s7asrcom" in n.lower())
    a, b = analyze(bk), analyze(z)
    assert [{k: v for k, v in r.items() if k != "store"} for r in a.chart_store_info] == [
        {k: v for k, v in r.items() if k != "store"} for r in b.chart_store_info] != []
    assert a.chart_custom == b.chart_custom
    assert [{k: v for k, v in r.items() if k != "inv"} for r in a.source_info] == [{k: v for k, v in r.items() if k != "inv"} for r in b.source_info]
    sa = next(s for s in build_inventory(bk).sheets if s.name == CHART_SUMMARY_SHEET)
    sb = next(s for s in build_inventory(z).sheets if s.name == CHART_SUMMARY_SHEET)
    assert sa.rows == sb.rows


# ------------------------------------------------------------------------------------------------ doğrudan fonksiyonlar
def test_collect_functions_direct(tmp_path):
    bk = _bk(tmp_path)
    with FolderSource(bk) as src:
        rows, paths = collect_chart_stores(src, [AS02])
        assert len(rows) == 1 and paths == {}
        errors: list = []
        assert collect_chart_stores(src, ["YOK"], errors=errors) == ([], {})
        assert collect_sources(src, ["YOK"]) == []
        dbf = next((bk / AS02 / "ombstx" / "offline").iterdir()) / "SUBBLK.DBF"
        rel = dbf.relative_to(bk).as_posix()
        out = collect_chart_custom(src, [(AS02, "AS02", "AS02", "AS02_Prog", rel)], {AS02: {"ch_a": "Plant\\Area"}}, errors=errors)
        assert out[0]["rows"][0]["ph_path"] == "Plant\\Area" and out[0]["rows"][1]["ph_path"] == ""
        assert collect_chart_custom(src, [(AS02, "AS02", "Baska", "Baska", rel)], {}) == []        # LOADREFS bölümü eşleşmez


def test_zip_source_roundtrip(tmp_path):
    bk = _bk(tmp_path)
    z = tmp_path / "ham.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in bk.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(bk).as_posix())
    with open_source(z) as src:
        rows, _ = collect_chart_stores(src, [AS02])
        assert rows and rows[0]["cfc"] == 3
        assert collect_sources(src, [AS02])[0]["sources"] == 3


def test_chart_store_plant_hierarchy_match(tmp_path):
    from test_cfc_charts import _ph
    bk = _bk(tmp_path)
    ids = {r.name: r.obj_id for r in cc.parse_records(_dat(_recs()))}
    ph = _ph({2: [(0x1101002, ids["CH_A"]), (0x1101003, ids["SEQ_1"])], 1: [(0x1101002, 0x20000999)]})
    with FolderSource(bk) as src:
        rows, paths = collect_chart_stores(src, [AS02], {AS02: ph})
    r = rows[0]
    assert (r["ph_links"], r["ph_matched"], r["ph_linked"]) == (3, 2, 2)
    assert paths == {AS02: {"ch_a": "Plant\\Area", "seq_1": "Plant\\Area"}}
    assert chart_store_line(rows) == "3 chart CFC · 1 SFC · 1 sistem; hiyerarşiye bağlı 2"
    assert any("DOTS02'de yok" in p for p in r["problems"])


# ------------------------------------------------------------------------------------------------ OS detayı satırları
def test_os_detail_rows_new_fields():
    from collections import Counter

    from pcs7_analyzer.inventory import os_detail_rows
    from pcs7_analyzer.parsers.os_detail import FOUND, FieldStatus, OsDetail
    det = OsDetail("OS1")
    det.tags = {"internal": 120, "external": 880, "total": 1000}
    det.users = {"users_groups": 12, "users": 10, "groups": 2, "areas": 3}
    det.alarm = {"classes": 4, "messages": 90}
    det.alarm_by_class = {1: 60, 2: 30}
    det.alarm_priorities = {0: 80, 5: 10}
    det.languages_filled = ["de-DE", "en-US"]
    for k in ("tags", "users", "alarm", "languages"):
        det.status[k] = FieldStatus(FOUND)
    det.languages = ["de-DE", "en-US", "tr-TR"]
    rows = {r[0]: r for r in os_detail_rows(det)}
    assert rows["Tag (WinCC)"][1:3] == ["iç 120 · dış 880 · toplam 1000", "Okundu"]
    assert rows["User Administrator"][1] == "kullanıcı + grup 12 · kullanıcı 10 · grup 2 · area 3"
    assert rows["Alarm sınıf / öncelik"][1] == "class 1: 60, 2: 30 · öncelik 0: 80, 5: 10"
    assert rows["Proje dili (metni dolu)"][1] == "de-DE, en-US"
    det2 = OsDetail("OS2")                                      # alan yoksa satır da yok
    names = [r[0] for r in os_detail_rows(det2)]
    assert "Tag (WinCC)" not in names and "Alarm sınıf / öncelik" not in names and "Proje dili (metni dolu)" not in names


# ------------------------------------------------------------------------------------------------ CPU parametreleri sayfası
def test_cpu_params_sheet_and_baud():
    from pcs7_analyzer.inventory import Inventory, _cpu_params_sheet
    from pcs7_analyzer.parsers.hwtree import CpuParams, HwNode

    def node(**kw):
        base = dict(project="P", station="ST1", station_type="S7-400", subsys="central", address="", rack=0, slot=3, subslot=None,
                    objtyp=1, family="CPU 410-5H", mlfb="6ES7 410-5HX08-0AB0", mlfb_src="catalog", fw="V8.2", fw_src="catalog",
                    gsd="", confidence="high", source="x", role="module")
        base.update(kw)
        return HwNode(**base)

    cp = CpuParams(cycle_monitor_ms=6000, comm_load_pct=20, local_data_total=65536, cyclic_ob={35: (12, 100, 0), 32: (None, 500, 0)})
    inv = Inventory(source="x", created="", discovery=None)
    inv.hw_tree = [node(cpu_params=cp), node(cpu_params=cp, family="dup"),                       # aynı rack / slot: bir satır
                   node(station="ST2", cpu_params=CpuParams(comm_load_pct=30)),
                   node(role="head", subsys="DP", rack=None, slot=None, obj_id=7, dp_system=1, dp_baud="1.5 Mbit/s"),
                   node(role="head", subsys="DP", rack=None, slot=None, obj_id=8, dp_system=1, dp_baud="1.5 Mbit/s")]
    _cpu_params_sheet(inv)
    sh = inv.sheet("CPU parametreleri")
    assert sh.rows[0] == ["ST1", "CPU 410-5H", 0, 3, 6000, 20, 65536, "OB32 500 ms · OB35 100 ms"]
    assert sh.rows[1][0] == "ST2" and sh.rows[1][4] == "-" and sh.rows[1][5] == 30 and sh.rows[1][6:] == ["-", "-"] and len(sh.rows) == 2
    assert not any("güven" in str(c).lower() for r in sh.rows for c in r) and "güven" not in sh.note.lower()
    assert inv.sheet("PROFIBUS baud").rows == [["ST1", 1, "1.5 Mbit/s", 2]]
    inv.hw_tree, inv.sheets = [], []
    _cpu_params_sheet(inv)
    assert inv.sheets == []                                      # veri yoksa sayfa yok
