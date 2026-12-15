"""NetPro ekranı alanları (parsers/netpro.py): Tür / Aktif / Partner ID / Partner / Subnet + station arayüz / subnet bağları.
Tamamen uydurma sentetik proje (gerçek ad / IP yok): S7Netze .tab/.lnk + CONN + hOmSave7 `_dbfwriter.write_netpro_project`."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pcs7_analyzer import netpro_diagram, netpro_view, probes
from pcs7_analyzer._dbfwriter import NP_OBJ_PCSTATION, write_netpro_project
from pcs7_analyzer.parsers import hwtree
from pcs7_analyzer.parsers import netpro as npm
from pcs7_analyzer.source import open_source
from pcs7_analyzer.unknown import UnknownRecorder

FT, S7, ODD = 1332289, 1332225, 1332999          # fault-tolerant / S7 connection / doğrulanmamış uydurma kod
WREF = 17895442

CONNS_H = [
    {"name": "conn_op", "type": FT, "aufbau": 0, "partner_project": "PRJ_X", "partner_station": "IF_ZZ",
     "partner_module": "PC_OP1", "partner_object": "WinCC Appl. Ref.", "partner_id": 1},
    {"name": "conn_s3", "type": S7, "aufbau": 1, "partner_project": "PRJ_X", "partner_station": "IF_YY",
     "partner_module": "AS_S3", "partner_object": "CPU_S3", "partner_id": 3},
    {"name": "conn_odd", "type": ODD, "aufbau": 2, "partner_project": "PRJ_X", "partner_module": "AS_S3",
     "partner_object": "{0123ABCD-0123-4567-89AB-0123456789AB}", "partner_id": 0},
]
SUBNETS = [{"id": 7, "kind": "ETH", "name": "NetA", "mp_name": "Ethernet-wide(1)"},
           {"id": 3, "kind": "PB", "name": "PROFIBUS(1)"},
           {"id": 5, "kind": "MPI", "name": "MPI(1)"}]
STATIONS = [
    {"name": "AS_H1", "tables": [CONNS_H, CONNS_H],                       # H: iki CPU tablosu, ikincisi node'a bağlı değil
     "ifaces": [{"name": "CP_A", "kind": "ETH", "subnet": 7, "conns": [(0, 1), (0, 2), (0, 3)]},
                {"name": "CP_B", "kind": "ETH", "subnet": 7, "conns": [(0, 1)]},
                {"name": "DP", "module": "CPU_H_A", "kind": "PB", "subnet": 3},
                {"name": "MPI/DP", "module": "CPU_H_A", "kind": "MPI", "subnet": None},
                {"name": "IM_SLAVE", "kind": "PB", "subnet": 3, "slave": True}]},
    {"name": "PC_OP1", "type": NP_OBJ_PCSTATION, "apps": [WREF], "tables": [],
     "ifaces": [{"name": "PC_CP", "kind": "ETH", "subnet": 7}]},
    {"name": "AS_S3", "type": 1314969, "tables": [[{"name": "conn_h1", "type": S7, "aufbau": 0, "partner_project": "PRJ_X",
                                                    "partner_module": "AS_H1", "partner_object": "CPU_H_A", "partner_id": 2}]],
     "ifaces": [{"name": "PN-IO", "module": "CPU_S3", "kind": "ETH", "subnet": 7, "conns": [(0, 1)]}]},
]


def _read(root: Path, codes_override=None, monkeypatch=None):
    if codes_override is not None:
        monkeypatch.setattr(hwtree, "_load_codes", lambda: codes_override)
    src = open_source(root)
    try:
        u = UnknownRecorder()
        return npm.read_netpro(src, u), u
    finally:
        src.close()


@pytest.fixture()
def built(tmp_path):
    root = tmp_path / "mp"
    write_netpro_project(root / "PrjDir", STATIONS, project_name="PRJ_X", subnets=SUBNETS)
    return root


def _by(n):
    return {(c.station, c.name, c.table_id): c for c in n.connections}


def test_type_active_partner_fields(built):
    n, _u = _read(built)
    by = _by(n)
    op, s3, odd = by[("AS_H1", "conn_op", 1)], by[("AS_H1", "conn_s3", 1)], by[("AS_H1", "conn_odd", 1)]
    assert op.conn_type_name == "S7 connection fault-tolerant" and op.active is False
    assert s3.conn_type_name == "S7 connection" and s3.active is True
    assert odd.conn_type_name == "" and odd.active is None              # doğrulanmamış kod / bilinmeyen AUFBAU: boş
    assert (op.partner_id, s3.partner_id, odd.partner_id) == (1, 3, None)  # REMCONNID; 0 = boş
    assert op.partner_object == "WinCC Appl. Ref." and op.partner_station_name == "PC_OP1"
    assert odd.partner_object == "" and odd.partner_station_name == ""   # GUID biçimi: partner nesnesi sayılmaz
    assert op.partner_station == "IF_ZZ"                                 # eski alan aynen (diğer modüller kullanıyor)
    assert netpro_view.partner_netpro(op) == "PRJ_X / PC_OP1 / WinCC Appl. Ref."
    assert netpro_view._partner(op) == "PC_OP1 / PRJ_X"


def test_connection_subnet_from_netze(built):
    n, _u = _read(built)
    by = _by(n)
    assert by[("AS_H1", "conn_op", 1)].subnet == "NetA [IE] / NetA [IE]"   # iki yerel arayüz (fault-tolerant)
    assert by[("AS_H1", "conn_op", 1)].subnet_kind == "eth"
    assert by[("AS_H1", "conn_s3", 1)].subnet == "NetA [IE]"
    assert by[("AS_H1", "conn_op", 2)].subnet == ""                       # ikinci tablo node'a bağlı değil: uydurulmaz
    assert by[("AS_S3", "conn_h1", 3)].subnet == "NetA [IE]"
    assert n.stats["conn_subnet_resolved"] == 4 and n.stats["conn_subnet_unresolved"] == 3
    # görünüm: aynı bağlantının iki tablosu tek satır, boş subnet diğer kopyadan tamamlanır
    rows = netpro_view.rows(n, extended=True)
    assert netpro_view.ext_headers(n) == ["Tür", "Aktif", "Subnet"]
    h1 = [r for r in rows if r[0] == "AS_H1"]
    assert len(h1) == 3 and all(len(r) == 8 for r in rows)
    op = next(r for r in h1 if r[1] == "conn_op")
    assert op[5:] == ["S7 connection fault-tolerant", "Hayır", "NetA [IE] / NetA [IE]"]
    assert all(len(r) == 5 for r in netpro_view.rows(n))                  # varsayılan 5 sütun (HEADERS)


def test_subnets_and_station_interfaces(built):
    n, u = _read(built)
    subs = {s.subnet_id: s for s in n.subnets}
    assert (subs[7].kind, subs[7].name, subs[7].mp_name, subs[7].type_name) == ("ETH", "NetA", "Ethernet-wide(1)",
                                                                                 "Industrial Ethernet")
    assert (subs[3].kind, subs[5].kind, subs[5].name) == ("PB", "MPI", "MPI(1)")
    ifs = {(i.station, i.label): i for i in n.interfaces}
    assert set(ifs) == {("AS_H1", "CP_A"), ("AS_H1", "CP_B"), ("AS_H1", "CPU_H_A · DP"), ("AS_H1", "CPU_H_A · MPI/DP"),
                        ("PC_OP1", "PC_CP"), ("AS_S3", "CPU_S3 · PN-IO")}      # DP slave arayüzü yok
    assert ifs[("AS_H1", "CPU_H_A · MPI/DP")].subnet_id is None
    assert ifs[("AS_H1", "CPU_H_A · DP")].subnet == "PROFIBUS(1)"
    pc = next(p for p in n.pc_stations if p.name == "PC_OP1")
    assert [i.module for i in pc.interfaces] == ["PC_CP"]
    s = netpro_view.interface_summary(n, "AS_H1")
    assert "CP_A: NetA" in s and "CPU_H_A DP: PROFIBUS(1)" in s and "MPI/DP" not in s
    rows = netpro_view.interface_rows(n)
    assert ["AS_H1", "CPU_H_A", "MPI/DP", "bağlı değil", "MPI"] in rows
    assert ["AS_H1", "CP_A", "-", "NetA (Ethernet-wide(1))", "Industrial Ethernet"] in rows
    assert not [e for e in u.entries if "subnet" in e.reason]


def test_unconfirmed_codes_not_written(built, monkeypatch):
    codes = json.loads(json.dumps(hwtree._load_codes()))
    for e in codes["netpro"]["connection_types"]:
        e["confirmed"] = False
    codes["netpro"]["fields"]["active"]["confirmed"] = False
    codes["netpro"]["fields"]["conn_subnet"]["confirmed"] = False
    codes["netpro"]["fields"]["station_interfaces"]["confirmed"] = False
    codes["netpro"]["subnet_abbr"] = []
    n, _u = _read(built, codes, monkeypatch)
    assert all(c.conn_type_name == "" and c.active is None and c.subnet == "" for c in n.connections)
    assert n.interfaces == [] and netpro_view.ext_headers(n) == []
    assert n.subnets and all(s.name for s in n.subnets)                  # subnet listesi yine okunur (yalnız prob)


def test_type_text_conflict_and_corrupt_lnk(tmp_path):
    root = tmp_path / "mp"
    subs = [{"id": 7, "kind": "PB", "name": "NetC", "type_name": "Industrial Ethernet"}]   # tip metni kodla çelişiyor
    write_netpro_project(root / "PrjDir", STATIONS[:1], project_name="PRJ_X", subnets=subs)
    n, u = _read(root)
    assert n.subnets[0].kind == "" and any("çelişiyor" in e.reason for e in u.entries)
    lnk = root / "PrjDir" / "S7Netze" / "S7NONFGX.lnk"
    lnk.write_bytes(lnk.read_bytes()[:600])                                # sayfalar kesik: çökme yok, subnet yazılmaz
    n, u = _read(root)
    assert n.connections and all(c.subnet == "" for c in n.connections)
    (root / "PrjDir" / "S7Netze" / "S7NONFGX.tab").write_bytes(b"\x00garbage")
    n, _u = _read(root)
    assert n.connections and n.subnets == []


def test_no_netze_keeps_old_behaviour(tmp_path):
    root = tmp_path / "mp"
    write_netpro_project(root / "PrjDir", [{"name": "AS_Q", "tables": [[{"name": "c1", "partner_project": "PRJ_Q",
                                                                         "partner_station": "AS_W"}]]}], project_name="PRJ_Q")
    n, _u = _read(root)
    c = n.connections[0]
    assert c.subnet == "" and c.partner_object == "" and c.partner_id is None and n.subnets == [] and n.interfaces == []
    assert netpro_view._partner(c) == "AS_W / PRJ_Q" and netpro_view.partner_netpro(c) == "AS_W / PRJ_Q"


def test_diagram_uses_verified_fields(built):
    n, _u = _read(built)
    inv = SimpleNamespace(netpro=n, pc_evidence={}, hw_tree_stations=[], hw_stations=[])
    m = netpro_diagram.build_model(inv)
    assert m["opt"] == ["Tür", "Aktif", "Subnet"] and m["box_h"] == netpro_diagram.BOX_H_IF
    names = {v["name"] for v in m["nodes"]}
    assert {"AS_H1", "PC_OP1", "AS_S3"} <= names and "IF_ZZ" not in names    # partner = UN_MODNAME station adı
    assert any(l[2] == "eth" and l[3] == "NetA" for l in m["links"])
    g = {x["title"]: x for x in m["subnets"]}
    assert g["Ethernet-wide(1)"]["kind"] == "eth" and g["Ethernet-wide(1)"]["alias"] == "NetA"
    assert ("AS_H1", "CPU_H_A DP") in g["PROFIBUS(1)"]["members"] and g["PROFIBUS(1)"]["kind"] == "pb"
    h = netpro_diagram.render(inv)
    assert "Subnet bağları" in h and 'class="npd-sub eth"' in h and 'class="npd-sub pb"' in h
    assert "Tür</th>" in h and "S7 connection fault-tolerant" in h and "PRJ_X / PC_OP1 / WinCC Appl. Ref." in h
    assert h.count("</script>") == 2


def test_probe_is_masked(built):
    src = open_source(built)
    try:
        lines = probes.netpro_probe(src)
    finally:
        src.close()
    txt = "\n".join(lines)
    assert "1332289=" in txt and "doğrulandı" in txt and "1332999=" in txt and "doğrulanmamış" in txt
    assert "S7Netze subnet: 3" in txt and "Station arayüzü" in txt
    for name in ("NetA", "AS_H1", "PC_OP1", "CP_A", "PRJ_X", "WinCC Appl", "Ethernet-wide"):
        assert name not in txt


def test_hw_codes_netpro_section():
    d = json.loads((Path(npm.__file__).resolve().parent.parent / "data" / "hw_codes.json").read_text(encoding="utf-8"))
    np_ = d["netpro"]
    for e in np_["connection_types"] + np_["subnet_abbr"]:
        assert isinstance(e["confirmed"], bool) and e.get("evidence")
    for k, v in np_["fields"].items():
        assert isinstance(v["confirmed"], bool) and v.get("evidence"), k
    codes = npm.load_codes()
    assert codes.conn_types == {FT: "S7 connection fault-tolerant", S7: "S7 connection"}
    assert codes.abbr == {"industrial ethernet": "IE"}                     # PROFIBUS / MPI kısaltması doğrulanmadı
