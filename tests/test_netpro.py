"""NetPro bağlantı okuyucusu (parsers/netpro.py): sentetik fixture, VERBTAB tutarlılığı, bozuk DBF, zip = klasör, collect."""
import zipfile
from pathlib import Path

from pcs7_analyzer._dbfwriter import NP_OBJ_PCSTATION, write_netpro_project
from pcs7_analyzer.collect import needed
from pcs7_analyzer.parsers.netpro import read_netpro
from pcs7_analyzer.source import open_source
from pcs7_analyzer.unknown import UnknownRecorder

STATIONS = [
    {"name": "AS_ONE", "tables": [
        [{"name": "Conn_A", "partner_project": "OTHER_PRJ", "partner_station": "AS_FAR"},
         {"name": "Conn_B", "partner_project": "", "partner_module": "CPU_X"}],
        [{"name": "Conn_A", "partner_project": "OTHER_PRJ", "partner_station": "AS_FAR"},
         {"name": "Conn_B", "partner_project": "", "partner_module": "CPU_X"}]]},
    {"name": "AS_TWO", "tables": [[{"name": "Conn_C", "partner_project": "PROJ_A", "partner_station": "AS_ONE", "art": 7}]]},
    {"name": "PC_ONE", "type": NP_OBJ_PCSTATION, "tables": [[{"name": "Conn_D", "partner_project": "OTHER_PRJ",
                                                              "partner_station": "AS_FAR", "type": 1332225}]]},
    {"name": "PC_EMPTY", "type": NP_OBJ_PCSTATION, "tables": []},
]


def _build(tmp_path: Path, **kw) -> tuple[Path, dict]:
    root = tmp_path / "mp"
    info = write_netpro_project(root / "ProjDir", STATIONS, project_name="PROJ_A", **kw)
    return root, info


def _read(root: Path):
    src = open_source(root)
    try:
        u = UnknownRecorder()
        return read_netpro(src, u), u
    finally:
        src.close()


def test_connections_and_partners(tmp_path):
    root, info = _build(tmp_path)
    n, u = _read(root)
    assert len(n.connections) == info["total"] == 6
    assert len(u) == 0 and n.consistent
    by = {(c.station, c.name): c for c in n.connections}
    a = by[("AS_ONE", "Conn_A")]
    assert (a.partner_project, a.partner_station, a.local_project_same) == ("OTHER_PRJ", "AS_FAR", False)
    assert a.project_name == "PROJ_A" and a.table_id in (1, 2) and a.source.endswith(": ID 1")
    assert by[("AS_ONE", "Conn_B")].local_project_same is True          # REMPRJNAME boş = aynı proje
    assert by[("AS_ONE", "Conn_B")].partner_module == "CPU_X"
    c = by[("AS_TWO", "Conn_C")]
    assert c.local_project_same is True and c.partner_station == "AS_ONE" and c.art_code == 7   # kendi proje adı = aynı
    d = by[("PC_ONE", "Conn_D")]                                         # PC station (UNITID zinciri) da çözülür
    assert d.type_code == 1332225 and d.station_type_code == NP_OBJ_PCSTATION
    assert all(c.station for c in n.connections)


def test_same_project_by_station_name(tmp_path):
    """Partner station aynı projenin station listesinde -> Evet (REMPRJNAME .s7p adından farklı olsa da); yoksa Hayır; bilinmiyorsa None."""
    stations = [
        {"name": "AS_ONE", "tables": [[
            {"name": "C_same", "partner_project": "InternalProjName", "partner_station": "AS_TWO"},
            {"name": "C_other", "partner_project": "InternalProjName", "partner_station": "AS_FAR"},
            {"name": "C_unknown", "partner_project": "InternalProjName", "partner_station": ""}]]},
        {"name": "AS_TWO", "tables": []},
    ]
    root = tmp_path / "mp"
    write_netpro_project(root / "ProjDir", stations, project_name="PROJ_A")
    n, _u = _read(root)
    by = {c.name: c.local_project_same for c in n.connections}
    assert by == {"C_same": True, "C_other": False, "C_unknown": None}


def test_distributions_are_raw_codes(tmp_path):
    n, _ = _read(_build(tmp_path)[0])
    assert n.art_dist == {0: 5, 7: 1}
    assert n.type_dist == {1332289: 5, 1332225: 1}


def test_per_station_counts_dedup_h_tables(tmp_path):
    n, _ = _read(_build(tmp_path)[0])
    one = n.per_station_counts["AS_ONE"]
    assert (one["tables"], one["records"], one["unique"], one["anzverb"]) == (2, 4, 2, 4)   # H: iki CPU tablosu, aynı bağlantılar
    assert n.per_station_counts["AS_TWO"]["unique"] == 1
    assert n.per_station_counts["PC_ONE"]["records"] == 1


def test_pc_stations(tmp_path):
    n, _ = _read(_build(tmp_path)[0])
    pcs = {p.name: p for p in n.pc_stations}
    assert set(pcs) == {"PC_ONE", "PC_EMPTY"}
    assert pcs["PC_ONE"].n_connection_tables == 1 and pcs["PC_EMPTY"].n_connection_tables == 0
    assert pcs["PC_ONE"].type_code == NP_OBJ_PCSTATION and pcs["PC_ONE"].source.endswith("ID 3")


def test_anzverb_mismatch_goes_to_unknown(tmp_path):
    root, _ = _build(tmp_path, anz_override={3: 0})
    n, u = _read(root)
    assert not n.consistent
    assert len(n.connections) == 6                                          # kayıtlar yine de okunur
    assert [e.reason for e in u.entries if "ANZVERB" in e.reason] and "ANZVERB=0" in u.entries[0].raw


def test_missing_homtabv5_keeps_connection(tmp_path):
    root, _ = _build(tmp_path, skip_v5=True)
    n, u = _read(root)
    assert len(n.connections) == 6
    assert all(c.partner_project == "" and c.partner_station == "" for c in n.connections)


def test_corrupt_dbf_does_not_crash(tmp_path):
    root, _ = _build(tmp_path, corrupt=(("homoverb", 3),))
    n, u = _read(root)
    assert len(n.connections) == 5                                          # bozuk tablo atlandı, diğerleri okundu
    assert any("DBF okunamadı" in e.reason for e in u.entries)
    assert n.consistent                                                     # okunamayan tabloda tutarlılık hükmü verilmez


def test_empty_backup_returns_empty(tmp_path):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "a.txt").write_text("x")
    n, u = _read(tmp_path / "x")
    assert n.connections == [] and n.pc_stations == [] and n.per_station_counts == {} and len(u) == 0


def test_probe_has_code_distribution_without_names(tmp_path):
    from pcs7_analyzer.probes import hw_probe, netpro_probe
    root, _ = _build(tmp_path)
    src = open_source(root)
    try:
        text = "\n".join(netpro_probe(src))
        assert "HOMOVERB.ART: 0×5, 7×1" in text and "1332289×5" in text
        assert "hepsi tutuyor" in text and "Aynı proje / farklı proje / belirsiz: 3 / 3 / 0" in text
        for secret in ("Conn_A", "Conn_B", "AS_ONE", "AS_FAR", "OTHER_PRJ", "PROJ_A", "PC_ONE", "CPU_X"):
            assert secret not in text
        assert "## NetPro bağlantıları (CONN)" in "\n".join(hw_probe(src))      # yapi_tanisi'ye hw_probe ile girer
    finally:
        src.close()
    (tmp_path / "e").mkdir()
    src = open_source(tmp_path / "e")
    try:
        assert "yok" in netpro_probe(src)[0]
    finally:
        src.close()


def test_zip_equals_folder_and_collect(tmp_path):
    root, _ = _build(tmp_path)
    zp = tmp_path / "mp.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(root).as_posix())
    a, _ = _read(root)
    b, _ = _read(zp)
    key = lambda n: sorted((c.station, c.name, c.partner_project, c.partner_station, c.local_project_same) for c in n.connections)
    assert key(a) == key(b) and a.per_station_counts == b.per_station_counts
    for p in root.rglob("*.DBF"):
        assert needed(p.relative_to(root).as_posix(), p.stat().st_size), p       # collect: paketten düşmez
