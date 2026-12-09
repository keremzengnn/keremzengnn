"""Geliştirici C turu (2026-12-09 denetimi): envanter / hardware / özet sayfası düzeltmeleri (sentetik fixture)."""
import json
import os
import struct
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))

from pcs7_analyzer import index_page, inventory as I
from pcs7_analyzer._dbfwriter import NP_OBJ_PCSTATION, write_netpro_project
from pcs7_analyzer.blockmap import orphan_s7h
from pcs7_analyzer.hw_view import merge_items
from pcs7_analyzer.mlfb_info import near_released
from pcs7_analyzer.source import open_source

APPL, REF = 17895435, 17895442


def _pc(n, a):
    return {"name": n, "type": NP_OBJ_PCSTATION, "apps": [a]}


def test_inventory_netpro_skips_stale_copy(tmp_path):
    write_netpro_project(tmp_path / "new" / "Plant", [_pc("ES01", APPL), _pc("OS01", REF)], project_name="Plant")
    write_netpro_project(tmp_path / "old" / "Plant", [_pc("ES01", APPL), _pc("OS01", REF), _pc("OS02", REF), _pc("OS03", REF)],
                         project_name="Plant")
    for p in (tmp_path / "old").rglob("*"):
        os.utime(p, (1.5e9, 1.5e9))
    with open_source(tmp_path) as src:
        inv = I.build_inventory_source(src)
    assert len(inv.pc_evidence.get("os") or []) == 1        # eski kopyadaki OS02 / OS03 sayılmaz


def test_orphan_s7h_truncated_hobject_makes_no_decision(tmp_path):
    from test_blockmap import _project
    from pcs7_analyzer.demo import _s7h
    proj = _project(tmp_path)
    st = proj / "hOmSave7" / "s7hstatx"
    for n in ("21", "22"):
        (st / f"{n}.s7h").write_bytes(_s7h([("6ES7 417-4HT14-0AB0", "V4.5")]))
    h = st / "HOBJECT1.DBF"
    with open_source(tmp_path) as src:
        rels = {e.name: e.rel for e in src.entries if e.name.endswith(".s7h")}
        assert orphan_s7h(src, rels["21.s7h"]) is True     # tam DBF: 0x21 station, 0x22 de station; 21 / 22 ikisi de yok sayılan ID değil
    raw = h.read_bytes()
    hl, rl = struct.unpack("<H", raw[8:10])[0], struct.unpack("<H", raw[10:12])[0]
    h.write_bytes(raw[:hl + rl + 1])                       # header N kayıt diyor, dosyada 1 kayıt
    with open_source(tmp_path) as src:
        rels = {e.name: e.rel for e in src.entries if e.name.endswith(".s7h")}
        assert not any(orphan_s7h(src, v) for v in rels.values())


def test_merge_items_none_adet_without_fw_collapses():
    c = Counter({("CPU", "6ES7 410-5HX08-0AB0", "CPU 410-5H", "V8.1"): None, ("CPU", "6ES7 410-5HX08-0AB0", "CPU 410-5H", ""): None})
    assert list(merge_items(c)) == [("CPU", "6ES7 410-5HX08-0AB0", "CPU 410-5H", "V8.1")]
    assert I._hw_line(c, []) == "CPU 410-5H V8.1"


def test_near_released_requires_same_product_name():
    from pcs7_analyzer import mlfb_info
    rel = mlfb_info._released()
    groups: dict = {}
    for k, v in rel.items():
        groups.setdefault(k[:12], []).append((k, v))
    mixed = next((g for g in groups.values() if len({v for _, v in g}) > 1), None)
    if mixed:                                               # farklı ürün adlı varyantlar: eşleşme yok
        probe = mixed[0][0][:12] + "ZZZZ"
        assert near_released(probe) == []
    assert near_released("6ES7 655-5PX11-0XX0") == ["6ES76555PX111XX0"]


def test_h_spare_program_rule():
    info = lambda path, n, proj="P": SimpleNamespace(path=path, project=proj, n_records=n, is_empty=n == 0)  # noqa: E731
    big, small, other = info("P/big", 500), info("P/small", 4), info("Q/x", 3, "Q")
    d = SimpleNamespace(block_folders=[big, small, other])
    bf = lambda counts, n: SimpleNamespace(counts=counts, n_records=n)  # noqa: E731
    lk = lambda st: SimpleNamespace(station_id=st)  # noqa: E731
    bm = SimpleNamespace(for_folder=lambda p: {"P/big": lk(1), "P/small": lk(1)}.get(p))
    assert I._is_h_spare_program(small, bf({"OB": 3, "DB": 1}, 4), d, bm)       # DB olsa da FB / FC yok: boş sayılır
    assert not I._is_h_spare_program(big, bf({"FB": 5}, 500), d, bm)
    assert not I._is_h_spare_program(other, bf({"OB": 3}, 3), d, bm)            # başka projede dolu program yok
    bm2 = SimpleNamespace(for_folder=lambda p: {"P/big": lk(1), "P/small": lk(2)}.get(p))
    assert not I._is_h_spare_program(small, bf({"OB": 3}, 4), d, bm2)           # başka station'ın programı gizlenmez
    assert I._is_h_spare_program(small, bf({}, 4), d, SimpleNamespace(for_folder=lambda p: None))   # station yok, tek dolu program


def test_scan_line_uses_model_names_not_raw_mlfb():
    items = {("CPU", "6ES7 315-2EH14-0AB0", "CPU 315-2 PN/DP (S7-300)", "V3.2"): 1,
             ("CP", "6GK7 342-5DA03-0XE0", "CP 342-5 (PROFIBUS, S7-300)", ""): 3,
             ("IM", "6ES7 158-0AD01-0XA0", "IM 158 (DP/DP coupler)", ""): 3}
    assert I._scan_line(Counter(items)) == "CPU 315-2 PN/DP V3.2 · CP 342-5 ×3 · IM 158-0AD01 ×3"


def test_scan_cp_count_for_s7300_file():
    from test_inventory_wp2 import _inv
    inv = _inv([("P", "P/hOmSave7/s7hstatx/1.s7h", I.SRC_S7H, "6ES7 315-2EH14-0AB0", "V3.2", 1),
                ("P", "P/hOmSave7/s7hstatx/1.s7h", I.SRC_S7H, "6GK7 342-5DA03-0XE0", "", 3)])
    assert I._scan_by_project(inv, set())["P"][("CP", "6GK7 342-5DA03-0XE0", "")][0] == 3


def test_index_size_is_decimal_like_report():
    assert index_page._size(36_937_889_263) == "36.94 GB"


def test_index_cpu_name_from_mlfb():
    assert index_page._cpu_name("6ES7 315-2EH14-0AB0") == "CPU 315-2 PN/DP"


def test_index_confirm_dedup_by_topic(tmp_path):
    ir = {"stats": {"confirm_count": 2},
          "sections": [{"title": "Teyit edilecek noktalar", "blocks": [{"items": [
              {"text": "**PC station:** x"}, {"text": "**Block author'ları:** y"}]}]}]}
    (tmp_path / "report_ir.json").write_text(json.dumps(ir), encoding="utf-8")
    (tmp_path / "envanter_ozet.json").write_text(json.dumps(
        {"confirm_count": 3, "confirm_topics": ["PC station", "Hardware", "Block author'ları"]}), encoding="utf-8")
    assert index_page.confirm_parts(tmp_path) == (2, 1)       # yalnız 'Hardware' envanterde ayrı konu


def test_excel_where_text_and_log_only_filter():
    from pcs7_analyzer import excel_report as E
    assert E._where_text("hOmSave7/x.DBF") == "hOmSave7/x.DBF"
    assert E._where_text("CONS_ES_SERVER") != "CONS_ES_SERVER"
    assert E._LOG_ONLY.search("Os/hOmSave7/s7hstatx/11.s7h: aynı station'ın özdeş .s7h kaydı: modüller bir kez sayıldı")


def test_library_v71_single_label(tmp_path):
    from pcs7_analyzer.parsers import subblk
    assert subblk.classify_author("TECHN71") and subblk.classify_author("BASIS71")
