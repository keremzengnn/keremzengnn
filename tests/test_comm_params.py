"""AS-AS haberleşme parametreleri (ID / R_ID), NetPro eşleştirme ve TCON_PAR (sentetik veri)."""
import struct
from types import SimpleNamespace as N

from _comm_fixture import FIELDS, build_as, rec, ts

from pcs7_analyzer._dbfwriter import write_dbf
from pcs7_analyzer.parsers import comm_params as C


def conn(station, local_id, partner_module, partner_station="CP", partner_project=""):
    return N(station=station, local_id=local_id, partner_module=partner_module, partner_station=partner_station,
             partner_project=partner_project)


def _inst(tmp_path):
    a = build_as(tmp_path / "a", instances=[(10, "snd", 0x10, 0x12), (11, "rcv", 0x10, 0x04), (12, "send_r", 6, 1)])
    b = build_as(tmp_path / "b", instances=[(20, "rcv", 0x10, 0x12), (21, "snd", 0x10, 0x04), (22, "rec_r", 6, 1)])
    return {"ASA": C.read_comm_params(a, as_label="ASA"), "ASB": C.read_comm_params(b, as_label="ASB")}


def test_read_comm_params(tmp_path):
    inst = _inst(tmp_path)["ASA"]
    assert [(i.fb_name, i.db, i.role) for i in inst] == [("XRCV", 11, "recv"), ("XSND", 10, "send"), ("SEND_R", 12, "send")]
    snd = next(i for i in inst if i.db == 10)
    assert [(s.id_param, s.id, s.r_id_param, s.r_id) for s in snd.ids] == [("ID_0", 0x10, "R_ID0", 0x12),
                                                                          ("ID_1", 0x11, "R_ID1", 0x12)]
    sr = next(i for i in inst if i.db == 12)
    assert sr.params["ID"] == 6 and sr.params["R_ID"] == 1 and sr.params["COM"] is True and sr.params["EDC_MIN"] == 1
    assert C.read_comm_params(tmp_path / "yok" / "SUBBLK.DBF") == []
    assert [i.db for i in C.read_comm_params(tmp_path / "a" / "SUBBLK.DBF", fb_filter={209})] == [12]


def test_match_with_netpro(tmp_path):
    inst = _inst(tmp_path)
    np_ = N(pc_stations=[N(name="PCX")], connections=[
        conn("ASA", 0x10, "ASB"), conn("ASA", 0x11, "ASB"), conn("ASA", 6, "OS06"),
        conn("ASB", 0x10, "ASA"), conn("ASB", 0x11, "ASA"), conn("ASB", 6, "ASA")])
    rows = C.match_with_netpro(inst, np_)
    by = {(r.as_label, r.db, r.id): r for r in rows}
    assert by["ASA", 10, 0x10].status == C.ST_OK and by["ASA", 10, 0x10].partner == "ASB"
    assert "DB20" in by["ASA", 10, 0x10].counterpart
    assert by["ASA", 11, 0x11].status == C.ST_OK                       # R_ID 4: ASB'deki send DB21 karşısı
    assert by["ASA", 12, 6].status == C.ST_OTHER_PARTNER and by["ASA", 12, 6].partner == "OS06"
    assert by["ASB", 22, 6].status == C.ST_PEER_ID_OTHER              # karşı block ID 6, ASA'da OS06'ya gidiyor
    lines = C.summary_lines(rows)
    assert any(x.startswith("ASA -> ASB: tutarlı (ID 0x10, 0x11; 1 send / 1 recv") for x in lines)


def test_match_missing_peer_and_unknown_id(tmp_path):
    inst = _inst(tmp_path)
    inst["ASB"] = [i for i in inst["ASB"] if i.db != 20]               # karşı block silindi
    np_ = N(pc_stations=[], connections=[conn("ASA", 0x10, "ASB"), conn("ASA", 0x11, "ASB"),
                                          conn("ASB", 0x10, "ASA"), conn("ASB", 0x11, "ASA")])
    rows = {(r.as_label, r.db, r.id): r for r in C.match_with_netpro(inst, np_)}
    assert rows["ASA", 10, 0x10].status == C.ST_NO_PEER
    assert rows["ASA", 12, 6].status == C.ST_NO_CONN                   # ID 6 NetPro'da yok
    only_a = C.match_with_netpro({"ASA": inst["ASA"]}, np_)            # partner AS'in block klasörü verilmedi
    assert {r.status for r in only_a if r.id in (0x10, 0x11)} == {C.ST_PEER_UNREAD}


def test_match_partner_name_missing_is_unknown_not_conflict(tmp_path):
    """NetPro'da Local ID'li bağlantı var ama partner adı (modül / station / proje) boş: 'başka partnere gidiyor' denmez."""
    inst = _inst(tmp_path)
    np_ = N(pc_stations=[], connections=[conn("ASA", 6, "", partner_station="", partner_project="")])
    rows = {(r.as_label, r.db, r.id): r for r in C.match_with_netpro({"ASA": inst["ASA"]}, np_)}
    assert rows["ASA", 12, 6].status == C.ST_PARTNER_UNKNOWN and rows["ASA", 12, 6].partner == ""
    lines = C.summary_lines(list(rows.values()))
    assert not any(" ?" in x or "?:" in x for x in lines)
    assert any(x.startswith(f"ASA: {C.ST_PARTNER_UNKNOWN} (ID 0x6") for x in lines)


def test_tcon_par(tmp_path):
    blk = bytearray(64)
    blk[0:2] = b"\x00\x40"
    blk[2:4] = struct.pack(">H", 0x71)
    blk[4], blk[5], blk[6] = 0x11, 1, 5
    blk[7], blk[8], blk[9], blk[10] = 0, 0, 4, 2
    blk[34:38] = bytes([10, 1, 2, 3])
    blk[40:42] = struct.pack(">H", 502)
    data = b"\x00\x00" + bytes(blk) + b"\x01" * 10
    d = tmp_path / "t"
    d.mkdir()
    write_dbf(d / "SUBBLK.DBF", FIELDS, [rec("00010", 11, "MBPARAM", mc5=data, stamp=ts(9000))], memo="db4")
    found = C.find_tcon_par(d / "SUBBLK.DBF")
    assert len(found) == 1
    t = found[0]
    assert (t.db, t.id, t.conn_type, t.remote_ip, t.remote_port, t.active) == (11, 0x71, 0x11, "10.1.2.3", 502, True)
    assert C.find_tcon_par(d / "SUBBLK.DBF", interface_ids=(0x0099,)) == []
