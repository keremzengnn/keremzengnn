"""NetPro doğrulanmış alanları (Tür / Aktif / Subnet / arayüzler) envanter, rapor ve checks'e bağlı; sentetik veri."""
from types import SimpleNamespace as NS

from pcs7_analyzer import checks, inventory as I, netpro_view, report
from pcs7_analyzer.parsers.netpro import Connection, NetPro, StationIface


def _conn(station, partner_station="", partner_name="", **kw):
    base = dict(station=station, name="C_" + station, partner_project="PrjB", partner_station=partner_station,
                local_project_same=False, type_code=None, art_code=None, source="x", project="p", local_id=1,
                partner_module=partner_name, partner_station_name=partner_name,
                partner_object="CPU-L" if partner_name else "")
    base.update(kw)
    return Connection(**base)


def _np(conns, ifaces=()):
    return NetPro(connections=list(conns), project_names=["PrjB"], interfaces=list(ifaces))


def _iface(station="AS01", module="CPU 414", interface="DP", sid=1, subnet="PB_1", kind="PB"):
    return StationIface(project="p", station=station, module=module, interface=interface, kind=kind, subnet_id=sid,
                        subnet=subnet)


class _Inv:
    def __init__(self):
        self.sheets, self.confirm_items = [], []

    def add_confirm(self, *a):
        self.confirm_items.append(a)


def _run_inv_stage(monkeypatch, n):
    import pcs7_analyzer.parsers.netpro as P
    monkeypatch.setattr(P, "read_netpro", lambda *a, **k: n)
    monkeypatch.setattr(I, "_stale_dirs", lambda inv: (set(), []))
    monkeypatch.setattr(I, "_proj_dirs", lambda d: [])
    inv = _Inv()
    I._netpro(None, None, inv)
    return inv


def test_inventory_connection_sheet_has_ext_columns_only_with_data(monkeypatch):
    plain = _run_inv_stage(monkeypatch, _np([_conn("AS01", "X")]))
    sh = next(s for s in plain.sheets if s.name == "Bağlantılar")
    assert sh.headers == netpro_view.HEADERS[:4] and all(len(r) == 4 for r in sh.rows)
    assert not any(s.name == "Arayüzler" for s in plain.sheets)          # veri yok: sayfa yok

    c = _conn("AS01", "X", "AS02", conn_type_name="S7 connection", active=True, subnet="Net_A [IE]")
    inv = _run_inv_stage(monkeypatch, _np([c], [_iface()]))
    sh = next(s for s in inv.sheets if s.name == "Bağlantılar")
    assert sh.headers == netpro_view.HEADERS[:4] + ["Tür", "Aktif", "Subnet"]
    assert sh.rows[0][4:] == ["S7 connection", "Evet", "Net_A [IE]"] and len(sh.widths) == len(sh.headers)
    ih = next(s for s in inv.sheets if s.name == "Arayüzler")
    assert ih.headers == netpro_view.IFACE_HEADERS and ih.rows[0][:4] == ["AS01", "CPU 414", "DP", "PB_1"]
    assert "Arayüzler" in I.SHEET_ORDER


def test_hw_row_interface_tail():
    inv = NS(netpro=_np([], [_iface(), _iface(interface="MPI/DP", sid=None, subnet=""),
                              _iface(module="CP 443-1", interface="", subnet="Eth", kind="ETH")]))
    assert I._iface_tail(inv, "as01") == " · Arayüz: DP, CP 443-1"       # bağlı olmayan MPI/DP yazılmaz
    assert I._iface_tail(inv, "AS99") == "" and I._iface_tail(NS(netpro=None), "AS01") == ""


def test_report_connection_table_ext_columns():
    c = _conn("AS01", "X", "AS02", conn_type_name="S7 connection", active=False, subnet="Net_A [IE]")
    an = NS(netpro=_np([c]), net_structure=None, unknown=None)
    doc = []
    report._netpro_section(an, doc)
    t = doc[-1]
    assert t.headers[-3:] == ["Tür", "Aktif", "Subnet"] and t.rows[0][-3:] == ["S7 connection", "Hayır", "Net_A [IE]"]
    doc2 = []
    report._netpro_section(NS(netpro=_np([_conn("AS01", "X")]), net_structure=None, unknown=None), doc2)
    assert doc2[-1].headers == netpro_view.HEADERS                        # veri yok: eski 5 sütun


def test_partner_names_uses_unit_name_and_old_field():
    c = _conn("AS01", partner_station="CP 443-1 IF", partner_name="AS02")
    assert "as02" in checks._partner_names(c) and "cp 443-1 if" in checks._partner_names(c)
    old = _conn("AS01", partner_station="AS02")                            # eski alan geri dönüşü
    assert "as02" in checks._partner_names(old)


def test_comm_hidden_matches_partner_by_station_name(monkeypatch):
    chk = next(c for c in checks.CHECKS if c.id == "COMM_HIDDEN")
    monkeypatch.setattr(checks, "_hidden_comm_hits", lambda b: ["PUT (SFB, 2 inst.)"])

    def run(conn):
        n = _np([conn])
        n.per_station_counts = {"X": {"project": "PrjA"}}
        b = NS(as_label="AS02", info=NS(project="PrjA", dbf="d", path="pth"), mapping_confidence="high")
        bm = NS(for_folder=lambda p: NS(station_name="AS02"))
        return chk.func(chk, NS(netpro=n, blockmap=bm, as_folders=[b]))

    # AS02'ye yalnız partner olarak bağlanan bağlantı (REMSSNAME arayüz adı, UN_MODNAME station adı): bulgu yok
    assert run(_conn("AS01", partner_station="CP 443-1", partner_name="AS02", project="PrjA")) == []
    # hiçbir bağlantı AS02'yi içermiyor: bulgu var
    assert run(_conn("AS01", partner_station="CP 443-1", partner_name="AS09", project="PrjA"))
