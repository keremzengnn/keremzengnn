import json
import zipfile
from pathlib import Path

from pcs7_analyzer._dbfwriter import write_dbf, write_hw_tree_project
from pcs7_analyzer.parsers.hwtree import HwNode, build_hw_tree, parse_umf
from pcs7_analyzer.source import FolderSource, open_source
from pcs7_analyzer.unknown import UnknownRecorder


def _zip_dir(root: Path, zpath: Path) -> Path:
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(root).as_posix())
    return zpath


def _tree(root: Path, **kw):
    info = write_hw_tree_project(root / "Proj", **kw)
    unk = UnknownRecorder()
    with FolderSource(root) as src:
        return info, build_hw_tree(src, unk), unk


def _key(n: HwNode):
    return (n.subsys, n.rack, n.slave, n.slot, n.subslot, n.mlfb or n.gsd or n.ct, n.fw)


def test_tree_matches_cfg_style_listing(tmp_path):
    info, nodes, unk = _tree(tmp_path)
    got = {_key(n) for n in nodes}
    cpu = "S7H_HSP_6ES7_410_5HX08_0AB0_FW830_CT"
    assert ("central", 0, None, None, None, "6ES7 400-2JA00-0AA0", "") in got                       # RACK 0
    assert ("central", 0, None, 1, None, "6ES7 407-0DA02-0AA0", "") in got                          # PS @1
    assert ("central", 0, None, 2, None, info["cpu_mlfb"], info["cpu_fw"]) in got                   # CPU @2 + FW (katalog)
    assert ("central", 1, None, 2, None, info["cpu_mlfb"], info["cpu_fw"]) in got                   # H yedek CPU, rack 1
    assert ("DP", None, 1, None, None, info["im_mlfb"], "") in got                                  # slave head
    assert ("DP", None, 1, 2, None, info["im_mlfb"], "") in got                                     # IM @2
    assert ("DP", None, 1, 4, None, info["di_mlfb"], "") in got                                     # DI32 @4
    assert cpu  # katalog bölüm adı sabiti kullanıldı
    st = {n.station for n in nodes}
    assert st == {info["station"]}
    assert all(n.station_type == "S7-400H" for n in nodes)


def test_parent_from_relations_not_unitid(tmp_path):
    # garbage_unitid: UNITID/UNITTYP mevcut olmayan nesneyi gösterir; H-Sync submodule'ü sadece 1315830 ilişkisiyle bağlanır
    _, nodes, _ = _tree(tmp_path, garbage_unitid=True)
    hsync = [n for n in nodes if n.mlfb == "6ES7 960-1AA06-0XA0"]
    assert sorted((n.rack, n.slot, n.subslot) for n in hsync) == [(0, 2, 3), (1, 2, 3)]
    assert all(n.role == "submodule" for n in hsync)


def test_dp_system_number_is_dpsubsn_minus_21(tmp_path):
    _, nodes, _ = _tree(tmp_path)
    dp = [n for n in nodes if n.subsys == "DP"]
    assert dp and {n.dp_system for n in dp} == {1}                  # DPSUBSN 22 -> cfg 'DPSUBSYSTEM 1'
    assert all(n.address == "" and n.address_conf == "" for n in dp)    # S7Netze yok: DP adresi boş, tahmin yok (bkz. test_hw_address)
    assert {n.slave for n in dp} == {1, 2}                          # SUBSTATN = sıra no


def test_gsd_slave_slot_and_module_name(tmp_path):
    info, nodes, _ = _tree(tmp_path)
    gsd = sorted((n.role, n.slot, n.family) for n in nodes if n.gsd)
    # MODULN 2 (arayüz) atlanır; MODULN 4/5 -> cfg slot 1/2; devam modülü '--> ' + önceki ad
    assert gsd == [("head", None, ""), ("module", 1, "Module X"), ("module", 2, "--> Module X")]
    assert all(n.gsd == info["gsd"] and n.mlfb == "" for n in nodes if n.gsd)


def test_ambiguous_catalog_leaves_mlfb_empty(tmp_path):
    _, nodes, _ = _tree(tmp_path, catalog_mlfb_ambiguous=True)
    di = [n for n in nodes if n.slot == 4 and n.subsys == "DP" and not n.gsd]
    assert len(di) == 1
    assert di[0].mlfb == "" and di[0].confidence == "low"
    assert "aday" in di[0].confirm


def test_ct_prefix_narrows_candidates(tmp_path):
    # aynı ObjType'ta iki MLFB + HATTRIB 4098 kısaltması (24 karakter + '~') -> ilgili bölüm seçilir
    write_hw_tree_project(tmp_path / "Proj")
    umf = tmp_path / "Proj" / "Global" / "S7hMetaData.umf"
    umf.write_bytes(umf.read_bytes() + b"[_S7H_6ES7_321_1BL01_0AA0_CT]\r\nObjType=1314826\r\nMLFB=6ES7 321-1BL01-0AA0\r\n")
    with FolderSource(tmp_path) as src:
        nodes = build_hw_tree(src, UnknownRecorder())
    di = [n for n in nodes if n.slot == 4 and n.subsys == "DP" and not n.gsd][0]
    assert di.mlfb == "6ES7 321-1BL00-0AA0" and di.mlfb_src == "catalog+ct"


def test_no_catalog_no_guess(tmp_path):
    _, nodes, unk = _tree(tmp_path, with_catalog=False)
    assert nodes and all(n.mlfb == "" for n in nodes if not n.gsd)
    assert any("S7hMetaData" in e.reason for e in unk.entries)
    assert all(n.confidence == "low" for n in nodes if not n.gsd)


def test_zip_equals_folder(tmp_path):
    write_hw_tree_project(tmp_path / "src" / "Proj")
    with FolderSource(tmp_path / "src") as a:
        n1 = build_hw_tree(a, UnknownRecorder())
    z = _zip_dir(tmp_path / "src", tmp_path / "b.zip")
    with open_source(z) as b:
        n2 = build_hw_tree(b, UnknownRecorder())
    assert [vars(n) for n in n1] == [vars(n) for n in n2]


def test_broken_dbf_and_missing_files_do_not_crash(tmp_path):
    write_hw_tree_project(tmp_path / "Proj")
    (tmp_path / "Proj" / "hOmSave7" / "s7hk41ax" / "HOBJECT1.DBF").write_bytes(b"\x00garbage")
    (tmp_path / "Proj" / "hOmSave7" / "s7hss30x" / "HRELATI1.DBF").unlink()
    unk = UnknownRecorder()
    with FolderSource(tmp_path) as src:
        nodes = build_hw_tree(src, unk)
    assert isinstance(nodes, list)
    assert any("okunamadı" in e.reason or "bağlanamadı" in e.reason for e in unk.entries)


def test_cyclic_unitid_does_not_hang(tmp_path):
    root = tmp_path / "Proj" / "hOmSave7" / "s7hk32ax"
    write_hw_tree_project(tmp_path / "Proj", garbage_unitid=False)
    rows = [{"ID": 1, "OBJTYP": 1314826, "UNITID": 2, "UNITTYP": 1314826, "NAME": "A", "EXTOBJT": 0, "CEXTTYPE": "",
             "LASTID": 0, "RSLOCK": 0, "USLOCK": 0, "UXLOCK": 0, "DPSUBSN": 22, "SUBSTATN": 1, "MODULN": 4, "SUBMODN": 0,
             "OBJLEVEL": 2},
            {"ID": 2, "OBJTYP": 1314826, "UNITID": 1, "UNITTYP": 1314826, "NAME": "B", "EXTOBJT": 0, "CEXTTYPE": "",
             "LASTID": 0, "RSLOCK": 0, "USLOCK": 0, "UXLOCK": 0, "DPSUBSN": 22, "SUBSTATN": 1, "MODULN": 5, "SUBMODN": 0,
             "OBJLEVEL": 2}]
    from pcs7_analyzer._dbfwriter import HWT_HOBJECT
    write_dbf(root / "HOBJECT1.DBF", HWT_HOBJECT, rows, memo=None)
    (root / "HRELATI1.DBF").unlink()
    unk = UnknownRecorder()
    with FolderSource(tmp_path) as src:
        nodes = build_hw_tree(src, unk)
    assert not [n for n in nodes if n.objtyp == 1314826]            # station'a bağlanamayan nesneler düşer, çökme yok
    assert any("döngüsel" in e.reason for e in unk.entries)


def test_parse_umf_basic():
    cat = parse_umf("[A_CT]\r\nObjType=5\r\nMLFB=6ES7 321-1BL00-0AA0\r\nFW_VERSION=V1.0\r\n[B_CT]\r\nMLFB=x\r\n")
    assert list(cat) == [5] and cat[5][0]["fw"] == "V1.0" and cat[5][0]["section"] == "A_CT"


def test_hw_codes_file_is_consistent():
    p = Path(__file__).resolve().parent.parent / "pcs7_analyzer" / "data" / "hw_codes.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for sec in ("station_types", "relations", "objlevel", "slave_objtypes"):
        for e in d[sec]:
            assert isinstance(e["confirmed"], bool)
            if e["confirmed"] and sec in ("station_types", "slave_objtypes"):
                assert e.get("evidence")                           # cfg ile doğrulanmayan kod confirmed=true olamaz


def test_cexttype_only_mlfb_is_not_evidence(tmp_path):
    """Katalogla doğrulanmayan (yalnız CEXTTYPE'tan gelen) MLFB düğümün MLFB alanına / envantere girmez: low + teyit notu."""
    from pcs7_analyzer._vendor import dbfread
    from pcs7_analyzer._dbfwriter import HWT_HOBJECT
    write_hw_tree_project(tmp_path / "Proj", with_catalog=False)
    for f in (tmp_path / "Proj" / "hOmSave7").rglob("HOBJECT1.DBF"):
        rows = [{k.upper(): v for k, v in r.items()} for r in dbfread.DBF(str(f), encoding="latin1")]
        for r in rows:
            if r["OBJLEVEL"] == 2 and not r["CEXTTYPE"]:     # modül düğümlerine MLFB benzeri CEXTTYPE yaz
                r["CEXTTYPE"] = "6ES7 410-5HX08-0AB0"
        write_dbf(f, HWT_HOBJECT, rows, memo=None)
    with FolderSource(tmp_path) as src:
        nodes = build_hw_tree(src, UnknownRecorder())
    hit = [n for n in nodes if "CEXTTYPE'tan" in (n.confirm or "")]
    assert hit and all(n.confidence == "low" and not n.mlfb and n.mlfb_src == "" for n in hit)
