"""AS sınıflandırması (proses / haberleşme / boş), OPC kanıt kuralı, server + standby + client lisans sayımı (sentetik)."""
from dbfwriter import SUBBLK_FIELDS, block, write_dbf
from pcs7_analyzer import licenses
from pcs7_analyzer._dbfwriter import write_project_links
from pcs7_analyzer.analyze import analyze, comm_stations, opc_in_use, proses_stations
from pcs7_analyzer.readiness import quote_inputs

PROGS = [
    {"id": 3, "name": "Prog_A", "folder_id": 0x11, "cpu_id": 900, "cpu_name": "CPU 410-5H", "station_id": 0x21, "station_name": "AS_PROC"},
    {"id": 4, "name": "Prog_B", "folder_id": 0x12, "cpu_id": 901, "cpu_name": "CPU 410-5H", "station_id": 0x22, "station_name": "AS_COMM"},
    {"id": 5, "name": "Prog_C", "folder_id": 0x13, "cpu_id": 902, "cpu_name": "CPU 410-5H", "station_id": 0x23, "station_name": "AS_EMPTY"},
]


def _proj(root):
    proj = root / "MP" / "P1"
    proj.mkdir(parents=True)
    (proj / "P1.s7p").write_bytes(b"x")
    recs = {
        "00000011": [block("00012", i, "", "", author="ES_MAP") for i in range(1, 4)]
                    + [block("00004", 10 + i, "F", f"APL{i}", author="AdvLib81") for i in range(6)],
        "00000012": [block("00004", 50 + i, "", "TCON", version=None, author="") for i in range(12)],      # yalnız Siemens standart
        "00000013": [block("00017", i, "", "", author="") for i in range(4)],                              # 4 alt kayıt
    }
    for hx, recs_ in recs.items():
        d = proj / "ombstx" / "offline" / hx
        d.mkdir(parents=True)
        write_dbf(d / "SUBBLK.DBF", SUBBLK_FIELDS, recs_, memo="db4")
    write_project_links(proj, PROGS)
    (tmp := root / "exports").mkdir()
    for n in ("AS_PROC", "AS_COMM", "AS_EMPTY"):
        (tmp / f"{n}.cfg").write_bytes(
            f'FILEVERSION "3.2"\r\n#STEP7_VERSION V5.5 SP4\r\nSTATION S7400H , "{n}"\r\n'.encode("latin1"))
    return proj


def test_as_kind_folders_and_stations(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    by = {b.info.path.rsplit("/", 1)[-1]: b for b in an.block_folders}
    assert by["00000011"].as_kind == "proses"
    assert by["00000012"].as_kind == "haberleşme" and by["00000012"].as_kind_reason
    assert by["00000013"].as_kind == "boş" and "4 kayıt" in by["00000013"].as_kind_reason
    sk = {s.name: s.as_kind for s in an.stations}
    assert sk["AS_PROC"] == "proses" and sk["AS_COMM"] == "haberleşme" and sk["AS_EMPTY"] == "haberleşme"
    assert [s.name for s in proses_stations(an)] == ["AS_PROC"] and len(comm_stations(an)) == 2
    assert any(e.module == "as_kind" for e in an.unknown.entries)                # kanıt unknown'da
    q = {r[0]: r[1] for r in quote_inputs(an)}
    assert q["AS (HW station)"].startswith("1 station") and "haberleşme için 2 station" in q["AS (HW station)"]
    from pcs7_analyzer import pricing
    p = pricing._params(an, {"as_n": 1, "custom_n": 0, "klasor_n": 0, "os_n": 0})
    assert p["as"].startswith("1 AS") and "haberleşme için 2 station" in p["as"]


def _os(root, name, ptype=None):
    d = root / "MP" / "P1" / "OS" / "wincproj" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.mcp").write_bytes(b"\x00WinCC\x00V07.03.20.04\x00")
    (d / f"{name}.MDF").write_bytes(b"db")
    (d / "GraCS").mkdir(exist_ok=True)
    (d / "GraCS" / "p.pdl").write_bytes(b"pdl")
    (d / "opc" / "dataaccess").mkdir(parents=True, exist_ok=True)           # varsayılan klasör
    (d / "opc" / "dataaccess" / "x.txt").write_bytes(b"x")
    if ptype is not None:
        (d / "winccom").mkdir(exist_ok=True)
        (d / "winccom" / "SETTINGS.OM").write_bytes(f"[Properties]\r\nProjectType={ptype}\r\n".encode())


def _multi(tmp_path, ptypes):
    (tmp_path / "MP" / "P1").mkdir(parents=True)
    (tmp_path / "MP" / "P1" / "P1.s7p").write_bytes(b"x")
    for n in ("OS_SRV1", "OS_SRV1_StBy", "OSC01", "OSC02", "OSC03"):
        _os(tmp_path, n, ptypes.get(n))
    return analyze(tmp_path)


def test_opc_folder_alone_is_not_evidence(tmp_path):
    an = _multi(tmp_path, {})
    assert all(o.opc == [] and o.opc_folder for o in an.os_projects)
    assert not opc_in_use(an) and "OS_OPC" not in {f.check_id for f in an.findings}


def test_server_standby_clients_license_counts_name_rule(tmp_path):
    an = _multi(tmp_path, {})
    c = licenses.counts_from_analysis(an).counts
    assert (c["os_server"], c["os_client"]) == (2, 3) and not c.get("os_single")


def test_projecttype_single_with_clients_counts_as_server(tmp_path):
    # ProjectType=1 olan server + client'lar (Single Station'ın client'ı olamaz): Single DEĞİL, server
    an = _multi(tmp_path, {"OS_SRV1": 1, "OS_SRV1_StBy": 1, "OSC01": 3, "OSC02": 3, "OSC03": 3})
    c = licenses.counts_from_analysis(an).counts
    assert (c["os_server"], c["os_client"]) == (2, 3) and not c.get("os_single")
    srv = next(o for o in an.os_projects if o.info.name == "OS_SRV1")
    assert srv.license_role == "" and "server sayıldı" in srv.role_source


def test_real_single_station_stays_single(tmp_path):
    (tmp_path / "MP" / "P1").mkdir(parents=True)
    (tmp_path / "MP" / "P1" / "P1.s7p").write_bytes(b"x")
    _os(tmp_path, "OS_SRV1", 1)
    an = analyze(tmp_path)
    assert licenses.counts_from_analysis(an).counts["os_single"] == 1
