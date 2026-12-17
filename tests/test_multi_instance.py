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


# ---------------- 86: XUTILS çağrı ağacıyla dışlama + 13 sıfır instance kilidi (sentetik) ----------------
def _folder(**kw):
    from types import SimpleNamespace as NS
    d = dict(memo_available=True, truncated_records=0, fb_no_interface=0, as_label="AS01", info=NS(dbf="p/SUBBLK.DBF"),
             custom_blocks=[], unused_library_fbs=[], unknown_authors=[], callers={}, fc_callers={}, callers_stale=False)
    d.update(kw)
    return NS(**d)


def _cb(n):
    from types import SimpleNamespace as NS
    return NS(kind="FB", number=n, name=f"B{n}", instances=0, lang="1", category="Custom", author="BM")


def _run(cid, an):
    from pcs7_analyzer.checks import get_check
    c = get_check(cid)
    return c.func(c, an)


def test_blk_unused_excludes_blocks_called_in_xutils_call_tree():
    from types import SimpleNamespace as NS
    b = _folder(custom_blocks=[_cb(1), _cb(2), _cb(3), _cb(4)],
                unused_library_fbs=["FB60 LIBBLK (Siemens)", "FB61 OTHER (Siemens)"],
                callers={1: [("FC", 10, 3)], 2: [("FB", 20, 1)], 3: [("FB", 3, 4)], 60: [("OB", 1, 1)]})
    f = _run("BLK_UNUSED", NS(as_folders=[b], block_sources=[]))
    assert len(f) == 1
    d = f[0].detail
    assert "B3" in d and "B4" in d                       # B3 yalnız kendini çağırıyor: kanıt sayılmaz
    assert "B1" not in d and "B2" not in d
    assert "FB61" in d and "FB60" not in d               # library FB de çağrı ağacıyla dışlanır
    # hepsi çağrılıyorsa bulgu hiç üretilmez
    b2 = _folder(custom_blocks=[_cb(1)], callers={1: [("OB", 35, 2)]})
    assert _run("BLK_UNUSED", NS(as_folders=[b2], block_sources=[])) == []


def test_blk_unused_ignores_stale_or_missing_xutils():
    from types import SimpleNamespace as NS
    stale = _folder(custom_blocks=[_cb(1)], callers={1: [("FC", 10, 3)]}, callers_stale=True)
    assert len(_run("BLK_UNUSED", NS(as_folders=[stale], block_sources=[]))) == 1      # eski çağıran bilgisi kanıt değil
    none = _folder(custom_blocks=[_cb(1)])
    assert len(_run("BLK_UNUSED", NS(as_folders=[none], block_sources=[]))) == 1       # XUTILS yok: eski davranış


def test_xutils_called_fc_and_fb_trees():
    from pcs7_analyzer.checks import xutils_called
    b = _folder(callers={5: [("FC", 1, 1)]}, fc_callers={7: [("OB", 35, 1)], 8: [("FC", 8, 2)]})
    assert xutils_called(b, "FB", 5) and not xutils_called(b, "FB", 6)
    assert xutils_called(b, "FC", 7) and not xutils_called(b, "FC", 8)


def test_zero_instance_lock_texts():
    from pcs7_analyzer.negative import absolute_claims, instance_count_text, instance_tag
    assert instance_count_text(3, read=True) == "3 instance"
    assert instance_count_text(0, read=False) == "instance sayısı doğrulanamadı"
    assert instance_count_text(0, read=True, complete=False) == "instance sayısı doğrulanamadı"
    assert "çağrı kanıtı var" in instance_count_text(0, read=True, called=True)
    z = instance_count_text(0, read=True)
    assert z.startswith("0 instance") and "tespit edilmedi" in z and absolute_claims(z) == []
    assert instance_tag(2, read=True) == " [2 inst.]" and instance_tag(0, read=False) == ""
    assert instance_tag(0, read=True) == " [0 inst.]"
    assert instance_tag(0, read=True, complete=False) == " [inst. doğrulanamadı]"
    assert "çağrılıyor" in instance_tag(0, read=True, called=True) and "0 inst" not in instance_tag(0, read=True, called=True)
    # kapsamsız sıfır instance ifadeleri QA kalıbına takılır
    for bad in ("Logic Matrix var (0 instance).", "FB12 için instance yok."):
        assert absolute_claims(bad), bad


def test_blk_custom_zero_instance_lock():
    from types import SimpleNamespace as NS
    x = _cb(900)
    called = _folder(custom_blocks=[x], callers={900: [("FC", 1, 1)]})
    d = _run("BLK_CUSTOM", NS(as_folders=[called], block_sources=[]))[0].detail
    assert "[0 inst.]" not in d and "çağrılıyor" in d
    incomplete = _folder(custom_blocks=[x], fb_no_interface=2)
    d = _run("BLK_CUSTOM", NS(as_folders=[incomplete], block_sources=[]))[0].detail
    assert "[0 inst.]" not in d and "doğrulanamadı" in d
    plain = _folder(custom_blocks=[x])
    assert "[0 inst.]" in _run("BLK_CUSTOM", NS(as_folders=[plain], block_sources=[]))[0].detail


def test_logic_matrix_instance_zero_is_scoped():
    from types import SimpleNamespace as NS
    from pcs7_analyzer.negative import absolute_claims
    b = NS(as_label="AS01", features=["Logic Matrix"], info=NS(dbf="x.dbf"))
    st = {"status": "kurulu, kullanılmıyor", "blocks": 2, "instances": 0, "wincc": 0}
    f = _run("LIB_LOGIC_MATRIX", NS(as_folders=[b], wincc={}, lm_status={"AS01": st}))
    assert "0 instance (instance DB'si olarak tespit edilmedi)" in f[0].detail and absolute_claims(f[0].detail) == []
    b2 = NS(as_label="AS01", features=["Logic Matrix"], info=NS(dbf="x.dbf"), memo_available=False)
    f = _run("LIB_LOGIC_MATRIX", NS(as_folders=[b2], wincc={}, lm_status={"AS01": st}))
    assert "instance sayısı doğrulanamadı" in f[0].detail
