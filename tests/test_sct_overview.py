"""MP_Overview.xml ve CFC_HWC_data.xml okuyucuları + bağlantı. Tamamen UYDURMA sentetik veri (IP: 192.0.2.x, onaltılık)."""
from pcs7_analyzer.discovery import discover
from pcs7_analyzer.parsers import sct_overview as so

# 192.0.2.10 = C000020A, 192.0.2.11 = C000020B, 255.255.255.0 = FFFFFF00
MP_XML = ('<?xml version="1.0" encoding="UTF-8"?><MultiProjectOverview Version="1.0"><MultiProject multiprojectId="{M}">'
          '<AdditionalDeviceList>'
          '<Device projectId="{P1}" name="DevA" shortName="A"><Interface name="DP" ipAddress="" subnetMask=""/>'
          '<Interface name="PN" ipAddress="C000020A" subnetMask="FFFFFF00"/></Device>'
          '<Device projectId="{P2}" name="DevB" shortName="B"><Interface name="PN" ipAddress="C000020B" subnetMask="FFFFFF00"/></Device>'
          '</AdditionalDeviceList></MultiProject><ProjectList/></MultiProjectOverview>')

HWC_XML = ('<?xml version="1.0"?><CFC_HWC date="2000-01-01"><Multiproject name="M"><Project name="P1">'
           '<AS name="AS1"><HWObject name="H1"><CFCObject path="S/@(1)/a" name="a"/></HWObject>'
           '<HWObject name="H2"><CFCObject path="S/@(1)/b" name="b"/><CFCObject path="S/@(4)/b" name="b"/></HWObject></AS>'
           '<AS name="AS2"><HWObject name="H3"/></AS></Project></Multiproject></CFC_HWC>')


def test_decode_ip():
    assert so.decode_ip("C000020A") == "192.0.2.10" and so.decode_ip("192.0.2.5") == "192.0.2.5"
    assert so.decode_ip("") == "" and so.decode_ip("zz") == ""


def test_mp_overview_counts(tmp_path):
    p = tmp_path / "MP_Overview.xml"
    p.write_text(MP_XML, encoding="utf-8")
    ov = so.parse_mp_overview(p)
    assert (ov.projects, ov.devices, ov.interfaces) == (2, 2, 3) and not ov.error
    assert ("DevA", "PN", "192.0.2.10") in ov.rows and ("DevA", "DP", "") in ov.rows


def test_mp_overview_broken_xml_is_error_not_crash(tmp_path):
    p = tmp_path / "MP_Overview.xml"
    p.write_text("<a><b>", encoding="utf-8")
    assert so.parse_mp_overview(p).error


def test_cfc_hwc_empty_and_filled(tmp_path):
    e = tmp_path / "e.xml"
    e.write_text('<?xml version="1.0"?><CFC_HWC date="2000-01-01"/>', encoding="utf-8")
    r = so.parse_cfc_hwc(e)
    assert r.stations == [] and not r.error and r.summary() == {"as": 0, "hw_objects": 0, "cfc_objects": 0}
    f = tmp_path / "f.xml"
    f.write_text(HWC_XML, encoding="utf-8")
    r = so.parse_cfc_hwc(f)
    assert [(s.name, s.hw_objects, s.cfc_objects) for s in r.stations] == [("AS1", 2, 3), ("AS2", 1, 0)]
    assert r.confidence == "low"


def _tree(root):
    (root / "Prj" / "Global" / "SCT").mkdir(parents=True)
    (root / "Prj" / "Global" / "SCT" / "MP_Overview.xml").write_text(MP_XML, encoding="utf-8")
    (root / "MPdir").mkdir()
    (root / "MPdir" / "CFC_HWC_data.xml").write_text(HWC_XML, encoding="utf-8")
    (root / "Prj" / "Prj.s7p").write_bytes(b"x" * 64)
    return root


def test_discovery_and_forensics(tmp_path):
    from pcs7_analyzer import forensics
    from pcs7_analyzer.collect import needed
    d = discover(_tree(tmp_path / "bk"))
    assert d.sct_overview_files == ["Prj/Global/SCT/MP_Overview.xml"] and d.cfc_hwc_files == ["MPdir/CFC_HWC_data.xml"]
    assert forensics.probable_subsystem(d.sct_overview_files[0]) == "netpro"
    assert forensics.probable_subsystem(d.cfc_hwc_files[0]) == "cfc"
    assert needed(d.sct_overview_files[0], 10) and needed(d.cfc_hwc_files[0], 10)
    assert not any(e["probable_subsystem"] in ("cfc", "netpro") for e in d.unused["entries"])


def test_probe_no_ip_and_inventory_sheet(tmp_path):
    from pcs7_analyzer import probes
    from pcs7_analyzer.analyze import analyze
    from pcs7_analyzer.inventory import build_inventory
    from pcs7_analyzer.source import FolderSource
    root = _tree(tmp_path / "bk")
    with FolderSource(root) as src:
        text = "\n".join(probes.cfc_sct_probe(src))
    assert "192.0.2" not in text and "C000020" not in text and "DevA" not in text
    assert "Device×2" in text and "CFCObject×3" in text
    an = analyze(root)
    assert (an.sct_overview[0].projects, an.sct_overview[0].devices) == (2, 2)
    assert an.cfc_hwc[0].summary()["cfc_objects"] == 3
    inv = build_inventory(root)
    sh = next(s for s in inv.sheets if s.name == "MP overview")
    assert ["DevA", "PN", "192.0.2.10"] in sh.rows
    assert "192.0.2" not in inv.diagnostics
