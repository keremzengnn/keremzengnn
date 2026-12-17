"""Backup yeterlilik, teklif girdileri, güven etiketleri ve DIAGNOSTICS entegrasyonu (demo projesiyle)."""
import zipfile

from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.collect import collect
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.excel_report import SHEETS, write_excel
from pcs7_analyzer.readiness import backup_coverage, findings_rows, quote_inputs
from pcs7_analyzer.report import build_document, render_html

ERRORLOG = ("2024-03-01 10:00:00.11 Server      Microsoft SQL Server 2014 (SP3) - 12.0.6024.0 (Intel X86)\r\n"
            "2024-03-01 10:00:00.12 Server      Registry startup parameters: \r\n"
            "\t -g512\r\n"
            "2024-03-01 11:00:00.00 spid51      Error: 823, Severity: 24, State: 2.\r\n"
            "2024-03-01 11:00:00.00 spid51      The operating system returned error 21 to SQL Server.\r\n")


def test_coverage_and_inputs(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    cov = {r[0]: r for r in backup_coverage(an)}
    assert cov["Multiproject / proje (.s7f / .s7p)"][1] == "Var"
    assert not any(k.startswith(("HW Config export", "Hardware (HW Config", "HW backup içi")) for k in cov)   # HW okundu: madde yok
    assert cov["Lisans (PO, archive tag, ALM key)"][1] == "VERİ YOK"
    removed = ("DIAGNOSTICS", "Aynı projenin farklı tarihli", "OS PC'den alınmış", "CFC / SFC chart", "PC station envanteri",
               "Archive SQL")
    assert not any(k.startswith(removed) for k in cov)
    assert not any("SIMATIC Logon" in k for k in cov)
    assert not any(k.startswith("NetPro bağlantıları") for k in cov)   # demo'da NetPro okundu: madde yok
    an.netpro = None
    assert any(k.startswith("NetPro bağlantıları") for k in {r[0] for r in backup_coverage(an)})   # okunamadı -> teyit
    q = {r[0]: r[1] for r in quote_inputs(an)}
    assert q["AS (HW station)"].startswith("2 station") and "AS02" in q["F-System"]
    rows = findings_rows(an)
    assert {r[4] for r in rows if r[2] != "VERİ YOK"} <= {"KANIT", "ÇIKARIM"}
    assert all(r[0].startswith("F-") and r[6] != "-" for r in rows if r[2] in ("BLOCKER", "RİSK"))
    md = render_html(an, build_document(an))
    assert "Backup içeriği ve yeterlilik" in md and "Teklif için girdiler" in md and "Ek C: Bulgular" in md
    assert "Diagnostics (server fail)" not in md
    assert not any(f.check_id == "PROJ_MIN_VERSION" for f in an.findings)           # V8.1 >= V7.1 SP4
    assert any(f.check_id == "LIB_F_SYSTEM" and "şart sağlanıyor" in f.detail for f in an.findings)


def test_diagnostics_integration(tmp_path):
    bk = build_demo_project(tmp_path / "d")
    log = bk / "DIAGNOSTICS" / "MSSQL" / "Log"
    log.mkdir(parents=True)
    (log / "ERRORLOG").write_bytes(b"\xff\xfe" + ERRORLOG.encode("utf-16-le"))
    (bk / "DIAGNOSTICS" / "Application.evtx").write_bytes(b"ElfFile\x00" + b"\x00" * 100)
    an = analyze(bk)
    assert an.diag is not None and an.diag.sql["bits"] == "32"
    assert any("823" in f.detail for f in an.diag.findings)
    html = render_html(an, build_document(an))
    assert "Diagnostics (server fail)" in html and "-g512" in html
    xl = tmp_path / "r.xlsx"
    write_excel(an, xl)
    with zipfile.ZipFile(xl) as z:
        wb = z.read("xl/workbook.xml").decode()
    assert all(f'name="{s}"' in wb for s in SHEETS) and 'name="Diagnostics"' in wb
    pkg = tmp_path / "p.zip"
    collect(bk, pkg, log=lambda m: None)
    with zipfile.ZipFile(pkg) as z:
        assert "DIAGNOSTICS/MSSQL/Log/ERRORLOG" in z.namelist()
    assert analyze(pkg).diag.sql["bits"] == "32"


def test_comm_std_and_min_version(tmp_path):
    from pcs7_analyzer.checks import CHECKS, NotChecked
    an = analyze(build_demo_project(tmp_path))
    comm = [f for f in an.findings if f.check_id == "COMM_STD"]
    assert comm and "SEND_R" in comm[0].detail and "VERİ YOK" in comm[0].detail
    chk = next(c for c in CHECKS if c.id == "PROJ_MIN_VERSION")
    an.pcs7_family = "V7.0"
    old = chk.func(chk, an)[0]
    assert old.blocking                                     # önem/blocking değişmez
    assert "geçiş yolu belgede yok" in old.detail
    assert "ara versiyon" not in old.detail and "edilemez" not in old.detail   # ara adım / 'yükseltilemez' ifadesi yok
    assert "Siemens desteğine" in old.confirm_action
    an.pcs7_family = None
    try:
        chk.func(chk, an)
        raise AssertionError("NotChecked bekleniyordu")
    except NotChecked:
        pass


# ---------------- PROFIBUS / PROFINET satırları (hOmSave7 ağacı olguları, DP adresi çıktıya alınmaz) ----------------
def _node(**kw):
    from pcs7_analyzer.parsers.hwtree import HwNode
    base = dict(project="P", station="AS01", station_type="S7400", subsys="DP", address="", rack=None, slot=None, subslot=None,
                objtyp=1, family="", mlfb="", mlfb_src="", fw="", fw_src="", gsd="", confidence="high", source="s", role="head")
    base.update(kw)
    return HwNode(**base)


def _bus_rows(tmp_path, nodes, s7netze):
    from pcs7_analyzer.readiness import coverage_table
    an = analyze(build_demo_project(tmp_path))
    an.hw_tree = nodes
    an.discovery.markers["s7netze"] = s7netze
    return {r.key: r for r in coverage_table(an)}


def test_profibus_row_classes(tmp_path):
    r = _bus_rows(tmp_path / "a", [], 0)["profibus"]
    assert r.reason == "A" and "S7Netze/ backup'ta yok" in r.missing
    ok = [_node(dp_system=1, address_conf="high", dp_baud="1.5 Mbit/s", dp_baud_conf="low")]
    r = _bus_rows(tmp_path / "b", ok, 3)["profibus"]
    assert r.reason == "C" and "DP adresi çıktıya alınmaz" in r.missing and ".cfg ile doğrulanmadı" in r.missing
    assert "baud hızı 1 head için okundu" in r.read
    r = _bus_rows(tmp_path / "c", [_node()], 3)["profibus"]
    assert r.reason == "B" and "bağlanamadı" in r.missing


def test_profinet_row_classes(tmp_path):
    r = _bus_rows(tmp_path / "a", [_node(subsys="PN", pn_io_system=100)], 3)["profinet"]
    assert r.reason == "C" and "IO system no okundu" in r.read
    r = _bus_rows(tmp_path / "b", [_node()], 3)["profinet"]
    assert r.reason == "A" and "tespit edilmedi" in r.missing


def test_batch_rc_ph_use_evidence_counter(tmp_path):
    rows = _bus_rows(tmp_path, [], 0)
    for k in ("batch", "route_control"):
        assert "tespit edilmedi (1/5 kaynak okundu" in rows[k].missing and "kullanılmadığı anlamına gelmez" in rows[k].missing
    assert "tespit edilmedi (1/4 kaynak okundu" in rows["ph"].missing


def test_backup_kinds_contract_names():
    """P-B <-> P-C sözleşmesi: yeni tür adları sabit ve tekrarsız; eski 7 tür korunur."""
    from pcs7_analyzer.readiness import BACKUP_KINDS
    old = ("project", "multiproject", "os_only", "library", "diagnostics", "pc_image", "export_only")
    new = ("os_server_copy", "runtime_archive", "batch", "route_control", "master_data_library", "ph_backup")
    assert BACKUP_KINDS[:7] == old and BACKUP_KINDS[7:] == new and len(set(BACKUP_KINDS)) == 13
