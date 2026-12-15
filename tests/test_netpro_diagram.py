"""netpro_diagram.render: sentetik NetPro (3 AS + 6 PC + bağlantılar), kaçırma, boş veri."""
import re
from types import SimpleNamespace

from pcs7_analyzer import netpro_diagram
from pcs7_analyzer.parsers.netpro import Connection, NetPro, PcStation


def _conn(station, name, partner, lid, pid=None, proj="PrjA"):
    return Connection(station=station, name=name, partner_project=proj if partner else "", partner_station=partner,
                      local_project_same=True, type_code=None, art_code=None, source="x", project="p", local_id=lid,
                      partner_id=pid)


def _inv(extra=None):
    pcs = [PcStation("p", n, 1, apps=a) for n, a in [
        ("ES01", []), ("OS_SRV1", ["wincc"]), ("OS_SRV2", ["wincc"]), ("OS_CLT1", ["client"]), ("OS_CLT2", ["client"]),
        ("PH01", ["ph"])]]
    conns = [_conn("AS01", "S7 connection_1", "OS_SRV1", 1, 2), _conn("AS01", "S7 connection_2", "OS_SRV2", 2),
             _conn("AS02", "S7 connection_1", "OS_SRV1", 1), _conn("AS03", "Verb<script>", "</script>X", 3),
             _conn("AS02", "to AS03", "AS03", 4)]
    if extra:
        conns += extra
    npd = NetPro(connections=conns, pc_stations=pcs, project_names=["PrjA"])
    ev = {"es": ["ES01"], "os": ["OS_SRV1", "OS_SRV2"], "client": ["OS_CLT1", "OS_CLT2"], "ph": ["PH01"],
          "standby": [], "master": []}
    tree = [SimpleNamespace(name=n, cpus=[("6ES7 417-4HT14-0AB0", "V8.2", "CPU 417-4H")], h_sync=1) for n in ("AS01", "AS02", "AS03")]
    return SimpleNamespace(netpro=npd, pc_evidence=ev, hw_tree_stations=tree, hw_stations=[])


def test_render_content():
    h = netpro_diagram.render(_inv())
    for n in ("AS01", "AS02", "AS03", "ES01", "OS_SRV1", "OS_CLT2", "PH01"):
        assert n in h
    assert "CPU 417-4H" in h and "W#16#0001" in h and "W#16#0001" in h
    assert "Tümünü göster" in h and "<script>" in h and "<svg" in h
    assert h.count("<tr data-a") == 5
    assert "server" in h or "OS" in h
    # Subnet / Tür / Aktif verisi yok -> sütun yok
    assert "Subnet</th>" not in h


def test_script_escape():
    h = netpro_diagram.render(_inv())
    assert h.count("</script>") == 2                    # yalnız bizim iki script bloğu
    assert "&lt;/script&gt;X" in h or "&lt;/script&gt;" in h
    data = re.search(r'id="npd-data">(.*?)</script>', h, re.S).group(1)
    assert "<" not in data and ">" not in data


def test_optional_subnet_columns():
    c = _conn("AS01", "eth", "AS02", 9)
    c.subnet = "Industrial Ethernet(1)"
    c.active = True
    h = netpro_diagram.render(_inv([c]))
    assert "Subnet</th>" in h and "Aktif</th>" in h and "Industrial Ethernet(1)" in h


def test_empty():
    assert netpro_diagram.render(SimpleNamespace(netpro=None)) == ""
    assert netpro_diagram.render(SimpleNamespace()) == ""
    assert netpro_diagram.render(SimpleNamespace(netpro=NetPro())) == ""


def test_many_stations():
    conns = [_conn(f"AS{i:03d}", "c", f"PC{i:03d}", i) for i in range(200)]
    inv = SimpleNamespace(netpro=NetPro(connections=conns), pc_evidence={}, hw_tree_stations=[], hw_stations=[])
    h = netpro_diagram.render(inv)
    assert h.count('class="npd-n"') == 400
