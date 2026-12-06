from pathlib import Path

from _netze_fixture import write_netze
from pcs7_analyzer.parsers.netze import hw_addresses, read_netze
from pcs7_analyzer.source import FolderSource
from pcs7_analyzer.unknown import UnknownRecorder

HEAD = (2365085, 1)
IF2 = (2365086, 1)


def _read(root: Path, unk=None):
    with FolderSource(root) as src:
        return read_netze(src, "Proj", unk)


def _hw(head, iface):
    return (head[0], head[1], iface[0], iface[1], 65, 0)


def test_ts_adr_offset_and_links(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}],
                {2: [(0, 0, 1331458, 500, 9, 0), _hw(HEAD, IF2)]})
    n = _read(tmp_path)
    assert len(n) == 1 and n[0].kind == "DP" and n[0].node_id == 10
    assert n[0].ts_adr == 7                         # +8 byte; çevre byte'lar (0x11 / 0x55 / 0x66) tuzak
    assert n[0].link_ok and n[0].subnet_id == 500 and len(n[0].links) == 2
    assert "S7NONFGX.tab" in n[0].source


def test_hw_address_uses_moduln2_interface(tmp_path):
    objs = {IF2: {"MODULN": 2}, (1314826, 1): {"MODULN": 4}}
    write_netze(tmp_path / "Proj",
                [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}, {"kind": "DP", "id": 11, "ref": 4, "ts": 1}],
                {2: [_hw(HEAD, IF2)], 4: [_hw(HEAD, (1314826, 1))]})        # ikinci arayüz = master tarafı (adres 1)
    a = hw_addresses(_read(tmp_path), objs)
    assert list(a) == [HEAD]
    assert a[HEAD].value == 7 and a[HEAD].confidence == "high" and a[HEAD].kind == "DP"
    assert a[HEAD].source.endswith("node 10") and a[HEAD].method


def test_no_moduln2_interface_no_address(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}], {2: [_hw(HEAD, IF2)]})
    unk = UnknownRecorder()
    assert hw_addresses(_read(tmp_path), {IF2: {"MODULN": 4}}, unk) == {}
    assert any("MODULN 2" in e.reason for e in unk.entries)


def test_conflicting_values_empty(tmp_path):
    write_netze(tmp_path / "Proj",
                [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}, {"kind": "DP", "id": 11, "ref": 4, "ts": 8}],
                {2: [_hw(HEAD, IF2)], 4: [_hw(HEAD, IF2)]})
    unk = UnknownRecorder()
    assert hw_addresses(_read(tmp_path), {IF2: {"MODULN": 2}}, unk) == {}
    assert any("tek TS_ADR" in e.reason for e in unk.entries)


def test_unvalidated_linkref_page_gives_no_address(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}], {2: [_hw(HEAD, IF2)]}, bad_first={2})
    unk = UnknownRecorder()
    n = _read(tmp_path, unk)
    assert n[0].ts_adr == 7 and not n[0].link_ok and n[0].links == []
    assert hw_addresses(n, {IF2: {"MODULN": 2}}) == {}
    assert any("doğrulanamadı" in e.reason for e in unk.entries)


def test_linkref_out_of_file_gives_no_address(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 400, "ts": 7}], {2: [_hw(HEAD, IF2)]})
    n = _read(tmp_path)
    assert n and not n[0].link_ok and hw_addresses(n, {IF2: {"MODULN": 2}}) == {}


def test_more_than_20_entries_rejected(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}], {2: [_hw(HEAD, IF2)]}, count_override={2: 21})
    unk = UnknownRecorder()
    n = _read(tmp_path, unk)
    assert not n[0].link_ok and hw_addresses(n, {IF2: {"MODULN": 2}}) == {}
    assert any("çok sayfalı" in e.reason for e in unk.entries)


def test_exactly_20_entries_ok(tmp_path):
    ents = [(9, i, 9, i, 11, 0) for i in range(1, 20)] + [_hw(HEAD, IF2)]
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}], {2: ents})
    n = _read(tmp_path)
    assert n[0].link_ok and len(n[0].links) == 20
    assert hw_addresses(n, {IF2: {"MODULN": 2}})[HEAD].value == 7


def test_ts_adr_out_of_range_dropped(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "DP", "id": 10, "ref": 2, "ts": 200}], {2: [_hw(HEAD, IF2)]})
    unk = UnknownRecorder()
    n = _read(tmp_path, unk)
    assert n[0].ts_adr is None and any("aralık" in e.reason for e in unk.entries)


def test_missing_s7netze_and_broken_files(tmp_path):
    (tmp_path / "Proj").mkdir()
    assert _read(tmp_path) == []
    d = tmp_path / "Proj" / "S7Netze"
    d.mkdir()
    (d / "S7NONFGX.tab").write_bytes(b"\x00garbage\x02\x52\x14\x00")
    assert _read(tmp_path) == []                                   # lnk yok
    (d / "S7NONFGX.lnk").write_bytes(b"\x01\x02")
    assert _read(tmp_path) == []                                   # başlık eşleşmez / sayfa yok
    (d / "S7NONFGX.tab").write_bytes(b"")
    assert _read(tmp_path) == []


def test_ethernet_ip_kept_in_memory_only(tmp_path):
    write_netze(tmp_path / "Proj", [{"kind": "ETH", "id": 20, "ref": 2, "ip": "0A0B0C0D"}], {2: [(0, 0, 1331459, 600, 9, 0)]})
    unk = UnknownRecorder()
    n = _read(tmp_path, unk)
    assert n[0].kind == "ETH" and n[0].ip == "0A0B0C0D" and n[0].ts_adr is None
    assert "0A0B0C0D" not in repr(n[0])                            # repr'e girmez
    assert hw_addresses(n, {}) == {}                               # IP adres olarak üretilmez
    assert not any("0A0B0C0D" in repr(e) for e in unk.entries)
