"""Multi-instance (FB interface `ad : FB n;`), program boyutu, block zamanı ve interface çözümleyici (s7iface)."""
import datetime
from pathlib import Path

from _comm_fixture import SEND_R_IFACE, SND_IFACE, build_as

from pcs7_analyzer.parsers import s7iface, subblk


def test_multi_instances_text():
    mi = s7iface.multi_instances(SND_IFACE)
    assert mi == [("FB", 12), ("FB", 12), ("SFB", 4)]
    # VAR_INPUT / OUTPUT içindeki `: FB n` multi-instance sayılmaz; attribute içi ':=' / ';' sorun çıkarmaz
    txt = "VAR_INPUT\n X { a := 'b;c' }: FB 5;\nEND_VAR\nVAR\n A, B : FB 7;\nEND_VAR"
    assert s7iface.multi_instances(txt) == [("FB", 7), ("FB", 7)]


def test_layout_alignment_and_decode():
    lay = {p.name: p for p in s7iface.input_layout(SEND_R_IFACE)}
    assert (lay["ID"].offset, lay["R_ID"].offset) == (0, 2)
    assert (lay["COM"].offset, lay["COM"].bit, lay["FAST"].bit) == (6, 0, 1)
    assert lay["EDC_MIN"].offset == 8                      # BOOL koşusundan sonra çift adrese hizalanır
    lay2 = s7iface.input_layout(SND_IFACE)
    assert [(p.name, p.offset) for p in lay2] == [("ID_0", 0), ("R_ID0", 2), ("EN", 6), ("ID_1", 8), ("R_ID1", 10)]
    assert s7iface.id_pairs(lay2) == [("ID_0", "R_ID0"), ("ID_1", "R_ID1")]
    assert s7iface.is_comm_interface(lay2)
    assert not s7iface.is_comm_interface(s7iface.input_layout("VAR_INPUT\n ID : WORD;\nEND_VAR"))   # R_ID şart
    vals = s7iface.decode(lay2, bytes.fromhex("00100000001201000011") + b"\x00\x00\x00\x12")
    assert vals["ID_0"] == 0x10 and vals["R_ID0"] == 0x12 and vals["EN"] is True and vals["ID_1"] == 0x11


def test_parse_subblk_multi_instance_and_sizes(tmp_path):
    dbf = build_as(tmp_path / "p", instances=[(10, "snd", 16, 18), (11, "snd", 16, 4), (12, "rcv", 16, 18)])
    bf = subblk.parse_subblk(Path(dbf))
    assert bf.multi_instances[("FB", 12)] == [("FB", 127), ("FB", 127)]
    assert bf.multi_instances[("FB", 13)] == [("FB", 126), ("FB", 126)]
    assert bf.multi_instances[("SFB", 4)] and 127 in bf.interface_fbs
    assert bf.instances_per_fb[("FB", 127)] == 2
    # BSEND (FB12) kendi instance DB'si yok ama 2 DB x 2 deklarasyon = 4 etkin instance
    assert not bf.instances_per_fb.get(("FB", 12))
    assert subblk.effective_instances(bf, ("FB", 12)) == 4
    assert subblk.used_as_multi_instance(bf, ("FB", 12))
    assert subblk.instanceless(bf, [("FB", 12), ("FB", 13), ("FB", 999)]) == [("FB", 999)]
    assert subblk.multi_instance_counts(bf)[("FB", 12)] == 2
    assert set(bf.comm_ifaces) == {("FB", 127), ("FB", 126), ("FB", 209), ("FB", 210)}
    # kod = OB + FC + FB MC5LEN; veri = DB MC5LEN
    assert bf.code_bytes == 50 + 70 + 100 + 100 + 4 * 3000
    assert bf.data_bytes == sum(bf.data_len.values()) > 0
    assert bf.newest_block_ts == datetime.datetime(1984, 1, 1) + datetime.timedelta(days=9500, milliseconds=1000)


def test_no_interface_record_means_unknown(tmp_path):
    bf = subblk.parse_subblk(Path(build_as(tmp_path / "q", with_iface=False, instances=[(10, "snd", 1, 1)])))
    assert not bf.multi_instances and not bf.comm_ifaces and not bf.interface_fbs
