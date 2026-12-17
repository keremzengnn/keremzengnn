"""CPU parametreleri (HATTRME1 memo 110717 / 111139), PN IO system alanları ve DP baud (S7Netze) — sentetik fixture.
Gerçek biçim .cfg referansı olmadan çıkarıldı: bütün alanlar low güven, çıktıya bağlı değil (docs/hw_params_findings.md)."""
import struct
import zipfile
from pathlib import Path

from _netze_fixture import subnet_bytes, write_netze
from pcs7_analyzer._dbfwriter import HW_HRELATI_FIELDS, HWT_HOBJECT, write_dbf, write_hw_tree_project
from pcs7_analyzer.parsers import netze
from pcs7_analyzer.parsers.hwtree import build_hw_tree, parse_cpu_params
from pcs7_analyzer.source import FolderSource, open_source
from pcs7_analyzer.unknown import UnknownRecorder

IM_HEAD, IM_IF = (2365085, 1), (2365086, 1)
PN_HEAD = (2365433, 31)
HME_FIELDS = [("IDM", "N", 10), ("ATTRIIDM", "N", 10), ("ATTFORMATM", "N", 5), ("MEMOARRAYM", "M", 10)]


def _tlv(tag: int, payload: bytes) -> bytes:
    return bytes([len(payload) + 2, tag]) + payload


def _cycle_memo(*, load=20, mon=6000, diag=120, local=(8, 8, 4), cyclic=((7, 5000, 0), (8, 2000, 0), (9, 1000, 0))) -> bytes:
    b = _tlv(2, bytes([load, 0x21]) + struct.pack(">H", mon) + b"\x00" * 4)
    b += _tlv(3, struct.pack("<H", diag) + b"\x01\x01\x00\x00")
    b += _tlv(4, b"".join(struct.pack("<H", v) for v in local))
    b += _tlv(13, b"".join(bytes([p or 0, 0]) + struct.pack(">HH", iv, ph) for p, iv, ph in cyclic))
    b += _tlv(21, b"x" * 12)                     # ad / metin tag'leri okunmaz
    return b + b"\x00"                           # gerçek memo'larda sonda 1 artık byte


def _local_memo(total=65536, pii=16384, piq=16384) -> bytes:
    return b"\x16\x13" + struct.pack(">IHH", total, pii, piq) + b"\x00" * 8


def _write_cpu_memos(proj: Path, rows: list[dict]) -> None:
    write_dbf(proj / "hOmSave7" / "s7hk41ax" / "HATTRME1.DBF", HME_FIELDS, rows, memo="db4")


def _tree(root: Path):
    unk = UnknownRecorder()
    with FolderSource(root) as src:
        return build_hw_tree(src, unk), unk


def _cpu(nodes, rack):
    return next(n for n in nodes if n.role == "module" and n.subsys == "central" and n.rack == rack and n.mlfb.startswith("6ES7 410"))


def test_parse_cpu_params_fields():
    p = parse_cpu_params(_cycle_memo(), _local_memo(), "src")
    assert (p.cycle_monitor_ms, p.comm_load_pct, p.diag_buffer) == (6000, 20, 120)
    assert p.local_data_kb == (8, 8, 4)
    assert p.cyclic_ob == {30: (7, 5000, 0), 31: (8, 2000, 0), 32: (9, 1000, 0)}
    assert (p.local_data_total, p.pii_bytes, p.piq_bytes) == (65536, 16384, 16384)
    assert p.confidence == "low" and p.source == "src"


def test_cyclic_ob_unset_priority_and_unused_slot():
    p = parse_cpu_params(_cycle_memo(cyclic=((0, 5000, 0), (9, 0, 0), (12, 100, 20))), None)
    assert p.cyclic_ob == {30: (None, 5000, 0), 32: (12, 100, 20)}        # aralık 0 = kullanılmıyor; öncelik 0 = ayarlanmamış
    assert p.local_data_total is None


def test_unrecognised_memo_gives_none_not_guess():
    assert parse_cpu_params(b"\xff" * 30, b"\x00" * 12) is None            # TLV zinciri tutmuyor, 111139 başlığı yok
    assert parse_cpu_params(None, None) is None
    # makul aralık dışı değerler alan bazında atlanır
    p = parse_cpu_params(_cycle_memo(load=0, mon=0, diag=0, cyclic=()), _local_memo(total=0, pii=0, piq=0))
    assert p is None or (p.cycle_monitor_ms is None and p.comm_load_pct is None and p.diag_buffer is None)


def test_cpu_params_bound_to_central_cpu_only(tmp_path):
    proj = tmp_path / "Proj"
    write_hw_tree_project(proj)
    _write_cpu_memos(proj, [{"IDM": 14, "ATTRIIDM": 110717, "ATTFORMATM": 4, "MEMOARRAYM": _cycle_memo()},
                            {"IDM": 14, "ATTRIIDM": 111139, "ATTFORMATM": 4, "MEMOARRAYM": _local_memo()},
                            {"IDM": 16, "ATTRIIDM": 110717, "ATTFORMATM": 4, "MEMOARRAYM": b"\xff" * 30}])
    nodes, unk = _tree(tmp_path)
    c0, c1 = _cpu(nodes, 0), _cpu(nodes, 1)
    assert c0.cpu_params is not None and c0.cpu_params.cycle_monitor_ms == 6000
    assert c0.cpu_params.local_data_total is None and c0.cpu_params.pii_bytes is None   # 111139 teyitsiz: düğüme bağlanmaz
    assert "HATTRME1.DBF" in c0.cpu_params.source
    assert c1.cpu_params is None                                          # tanınmayan memo -> alan yok, uyarı var
    assert any("tanınmadı" in str(r.get("reason", "")) for r in unk.to_list())
    assert all(n.cpu_params is None for n in nodes if n is not c0)


def test_cpu_params_bound_when_cpu_mlfb_unresolved(tmp_path):
    """MLFB'si çözülemeyen CPU (katalog yok) s7hk41ax dizininden tanınır; memo yoksa bağlanmaz."""
    from pcs7_analyzer.parsers import hwtree
    proj = tmp_path / "Proj"
    write_hw_tree_project(proj)
    _write_cpu_memos(proj, [{"IDM": 14, "ATTRIIDM": 110717, "ATTFORMATM": 4, "MEMOARRAYM": _cycle_memo(cyclic=((7, 5000, 0), (11, 350, 0)))}])
    with FolderSource(tmp_path) as src:
        nodes = build_hw_tree(src, UnknownRecorder())
        for n in nodes:
            n.cpu_params = None
            if n.role == "module" and n.subsys == "central" and n.mlfb.startswith("6ES7 410"):
                n.mlfb = ""
        hwtree._bind_cpu_params(src, nodes, {e.rel.lower(): e.rel for e in src.entries}, UnknownRecorder())
    bound = [n for n in nodes if n.cpu_params is not None]
    assert len(bound) == 1 and bound[0].cpu_params.cycle_monitor_ms == 6000 and bound[0].cpu_params.cyclic_ob[30][1] == 5000
    assert all(n.cpu_params is None or not n.mlfb for n in nodes)


def test_cpu_params_absent_when_no_hattrme(tmp_path):
    write_hw_tree_project(tmp_path / "Proj")
    nodes, _ = _tree(tmp_path)
    assert all(n.cpu_params is None for n in nodes)


def test_cpu_params_same_in_zip(tmp_path):
    proj = tmp_path / "f" / "Proj"
    write_hw_tree_project(proj)
    _write_cpu_memos(proj, [{"IDM": 14, "ATTRIIDM": 110717, "ATTFORMATM": 4, "MEMOARRAYM": _cycle_memo(mon=1500)}])
    z = tmp_path / "p.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted((tmp_path / "f").rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(tmp_path / "f").as_posix())
    with open_source(z) as src:
        nodes = build_hw_tree(src, UnknownRecorder())
    assert _cpu(nodes, 0).cpu_params.cycle_monitor_ms == 1500


# --- S7Netze baud ---------------------------------------------------------------------------------------------

def _attr(name: bytes, val: bytes) -> bytes:
    return bytes([len(name)]) + name + b"\x01\x00" + b"\x00\x01\x00\x01\x00\x00\x00"[:6] + b"\x00\x00" + val + b"\x00" * 10


def _net_project(root: Path, *, sub_baud=6, node_baud=6, tslot=300, hsa=126, node_attr=True) -> Path:
    proj = root / "Proj"
    write_netze(proj, [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}],
                {2: [(0, 0, 1331458, 500, 9, 0), (IM_HEAD[0], IM_HEAD[1], IM_IF[0], IM_IF[1], 65, 0)]},
                subnets=[{"kind": "PB", "id": 500}])
    tab = proj / "S7Netze" / "S7NONFGX.tab"
    old = tab.read_bytes()
    cut = 16 + len(subnet_bytes("PB", 500))
    sub_attrs = _attr(b"HSA", bytes([hsa])) + _attr(b"Baudrate", bytes([sub_baud, sub_baud, 6])) + _attr(b"TSLOT", struct.pack("<H", tslot))
    node_attrs = _attr(b"Baudrate", bytes([node_baud])) if node_attr else b""
    tab.write_bytes(old[:cut] + sub_attrs + old[cut:] + node_attrs)
    return proj


def _structure(root: Path):
    with FolderSource(root) as src:
        return netze.read_structure(src, "Proj")


def test_subnet_baud_from_record(tmp_path):
    _net_project(tmp_path)
    st = _structure(tmp_path)
    s = next(x for x in st.subnets if x.subnet_id == 500)
    assert (s.baud_code, s.baud_kbps, s.baud_label, s.baud_conf) == (6, 1500.0, "1.5 Mbit/s", "low")
    assert (s.tslot, s.hsa, s.baud_note) == (300, 126, "")
    assert st.nodes[0].baud_code == 6 and st.nodes[0].ts_adr == 7          # TS_ADR okuması bozulmadı


def test_baud_node_subnet_conflict_gives_no_speed(tmp_path):
    _net_project(tmp_path, sub_baud=6, node_baud=9)
    s = next(x for x in _structure(tmp_path).subnets if x.subnet_id == 500)
    assert s.baud_kbps is None and s.baud_label == "" and "çelişiyor" in s.baud_note


def test_baud_unknown_code_and_tslot_mismatch(tmp_path):
    _net_project(tmp_path, sub_baud=15, node_baud=15)
    s = next(x for x in _structure(tmp_path).subnets if x.subnet_id == 500)
    assert s.baud_kbps is None and s.baud_code == 15 and "teyitli değil" in s.baud_note
    _net_project(tmp_path / "b", sub_baud=6, node_baud=6, tslot=1000)
    s = next(x for x in _structure(tmp_path / "b").subnets if x.subnet_id == 500)
    assert s.baud_kbps == 1500.0 and "TSLOT" in s.baud_note


def test_baud_unconfirmed_codes_give_no_speed(tmp_path):
    """Kod 2 (45,45 kbps) dahil teyitsiz kodlar: hız / etiket yazılmaz (kullanıcı kararı)."""
    assert 2 not in netze.BAUD_KBPS and set(netze.BAUD_KBPS) == {4, 6, 9}
    for i, code in enumerate((2, 5, 0)):
        d = tmp_path / f"c{i}"
        _net_project(d, sub_baud=code, node_baud=code, tslot=100)
        s = next(x for x in _structure(d).subnets if x.subnet_id == 500)
        assert s.baud_kbps is None and s.baud_label == "" and s.baud_code == code and "teyitli değil" in s.baud_note
    hc = Path(netze.__file__).resolve().parents[1] / "data" / "hw_codes.json"
    assert "45.45" not in hc.read_text(encoding="utf-8")


def test_no_baud_attribute_leaves_fields_empty(tmp_path):
    proj = tmp_path / "Proj"
    write_netze(proj, [{"kind": "DP", "id": 10, "ref": 2, "ts": 7}], {2: [(0, 0, 1331458, 500, 9, 0)]}, subnets=[{"kind": "PB", "id": 500}])
    s = next(x for x in _structure(tmp_path).subnets if x.subnet_id == 500)
    assert s.baud_kbps is None and s.baud_code is None and "Baudrate" in s.baud_note


def test_probe_lines_have_only_codes(tmp_path):
    _net_project(tmp_path)
    lines = netze.probe_lines(_structure(tmp_path))
    assert any("(6, 300)" in ln for ln in lines)


def test_dp_head_gets_subnet_baud_low(tmp_path):
    proj = _net_project(tmp_path)
    write_hw_tree_project(proj)
    # write_hw_tree_project S7Netze'ye dokunmaz; ama DP head / arayüz nesneleri yukarıdaki lnk ile eşleşir
    nodes, _ = _tree(tmp_path)
    im = [n for n in nodes if n.subsys == "DP" and n.slave == 1]
    assert im and all(n.address == "7" and n.dp_baud == "1.5 Mbit/s" and n.dp_baud_conf == "low" and n.dp_subnet == 500 for n in im)
    gsd = [n for n in nodes if n.subsys == "DP" and n.slave == 2]
    assert gsd and all(n.dp_baud == "" and n.dp_subnet is None for n in gsd)


def test_dp_baud_empty_without_netze(tmp_path):
    write_hw_tree_project(tmp_path / "Proj")
    nodes, _ = _tree(tmp_path)
    assert all(n.dp_baud == "" and n.dp_baud_conf == "" for n in nodes)


# --- PN IO system ---------------------------------------------------------------------------------------------

def _add_pn(proj: Path, *, device_no=5, with_netze=True, linked=True) -> None:
    d = proj / "hOmSave7" / "s7hpnomx"
    d.mkdir(parents=True, exist_ok=True)

    def row(i, typ, lvl, unit, **kw):
        base = {"ID": i, "OBJTYP": typ, "UNITID": unit[0], "UNITTYP": unit[1], "NAME": f"PN{i}", "EXTOBJT": 0, "CEXTTYPE": "",
                "DPSUBSN": 54, "SUBSTATN": 0, "MODULN": 0, "SUBMODN": 0, "OBJLEVEL": lvl}
        base.update(kw)
        return base
    rows = [row(30, 1316787, 4, (7, 1315650)),
            row(PN_HEAD[1], PN_HEAD[0], 3, (30, 1316787), SUBSTATN=device_no),
            row(32, 2365546, 2, (PN_HEAD[1], PN_HEAD[0]), SUBSTATN=device_no, MODULN=2)]
    write_dbf(d / "HOBJECT1.DBF", HWT_HOBJECT, rows, memo=None)
    write_dbf(d / "HRELATI1.DBF", HW_HRELATI_FIELDS, [], memo=None)
    if with_netze:
        pages = {2: [(PN_HEAD[0], PN_HEAD[1] if linked else 999, 2365434, 2, 65, 0), (0, 0, 1331459, 600, 9, 0)]}
        write_netze(proj, [{"kind": "ETH", "id": 40, "ref": 2, "ip": "0A0B0C0D"}], pages)


def test_pn_system_and_device_fields(tmp_path):
    proj = tmp_path / "Proj"
    write_hw_tree_project(proj)
    _add_pn(proj)
    nodes, _ = _tree(tmp_path)
    pn = [n for n in nodes if n.pn_io_system is not None]
    assert len(pn) == 2 and {n.role for n in pn} == {"head", "module"}
    assert all(n.pn_io_system == 100 and n.pn_device_no == 5 for n in pn)   # DPSUBSN 54 + 46; SUBSTATN = device no adayı
    assert all(n.subsys == "PN" for n in pn)                                # profinet_io_system doğrulanmış sayılır: hw_view PN yolu açık
    head = next(n for n in pn if n.role == "head")
    assert head.pn_net_linked is True
    assert all(n.pn_io_system is None for n in nodes if n not in pn)


def test_pn_devices_counted_in_hw_view(tmp_path):
    """profinet_io_system doğrulanmış: hw_view PN cihazını ayrı sayar (DP / other_dp'ye düşmez)."""
    from pcs7_analyzer import hw_view
    proj = tmp_path / "Proj"
    write_hw_tree_project(proj)
    _add_pn(proj)
    nodes, _ = _tree(tmp_path)
    ts = hw_view.tree_stations(nodes)
    assert sum(t.pn for t in ts) == 1
    assert not any(n.subsys == "?" for n in nodes if n.role == "head")


def test_pn_head_without_ethernet_link_is_false_and_without_netze_none(tmp_path):
    proj = tmp_path / "a" / "Proj"
    write_hw_tree_project(proj)
    _add_pn(proj, linked=False)
    nodes, _ = _tree(tmp_path / "a")
    assert next(n for n in nodes if n.pn_io_system and n.role == "head").pn_net_linked is False
    proj = tmp_path / "b" / "Proj"
    write_hw_tree_project(proj)
    _add_pn(proj, with_netze=False)
    nodes, _ = _tree(tmp_path / "b")
    assert next(n for n in nodes if n.pn_io_system and n.role == "head").pn_net_linked is None


def test_negative_substatn_gives_no_device_no(tmp_path):
    proj = tmp_path / "Proj"
    write_hw_tree_project(proj)
    _add_pn(proj, device_no=-1)
    nodes, _ = _tree(tmp_path)
    assert all(n.pn_device_no is None for n in nodes if n.pn_io_system is not None)
