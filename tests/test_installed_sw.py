"""Installed Software export'u: sentetik CSV (yalnız başlık / biçim taklidi, gerçek veri yok)."""
import zipfile

from pcs7_analyzer.analyze import analyze, author_version_confirmed
from pcs7_analyzer.confirm import FORBIDDEN
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.parsers import installed_sw as isw

BODY = (
    "SIMATIC products,,,,\r\n,,,,\r\nName, Version, Release, Release number,\r\n,,,,\r\n"
    "STEP 7, V5.7 + SP3 + HF1, K5.7.3.1_12.1.0.1, K5.7.3.1\r\n"
    "CFC, V10.0 + SP1, 10.00.01.00_01.10.00.11, K10.0.1.0\r\n"
    "SIMATIC SFC, V10.0 + SP1, 10.00.01.00_01.10.00.11, K10.0.1.0\r\n"
    "WinCC Runtime, V8.0 + Upd7, V08.00.00.07_01.09.00.01, K8.0.0.7\r\n"
    "WinCC Configuration, V8.0 + Upd7, V08.00.00.07\r\n"
    "SIMATIC PCS 7 Tools, V10.0 + SP1, 10.00.01.00_09.01.00.03, K10.0.1.0\r\n"
    "__SIMATIC PCS 7 EU__, V10.0 + SP1, V10.00.01.00_09.01.00.03, ---\r\n"
    "SIMATIC PCS 7 Advanced Process Library, V10.0 + SP1, 10.00.01.00_03.04.00.01, K10.0.1.0\r\n"
    "SIMATIC PCS 7 Basis Library, V7.1 + SP3 + Upd11, K07.01.03.11_01.01.00.03, K07.01.03.11\r\n"
    "Automation License Manager, V6.2 + SP2, 06.02.02.00_00.00.00.37, K6.2.2.0\r\n"
)
OS_BODY = ("SIMATIC products,,,,\r\nName, Version, Release, Release number,\r\n"
           "WinCC Runtime, V8.0 + Upd7, x, y\r\nSIMATIC PCS 7 Tools, V10.0 + SP1, x, y\r\n")


def test_parse_utf8_bom_and_nul_artifacts():
    raw = b"\xef\xbb\xbf" + BODY.encode().replace(b"\r\n", b"\r\n\x00")
    sw = isw.parse(raw, "x.csv")
    assert sw.encoding == "utf-8-sig" and sw.hosts == ["PC-1"]
    assert sw.header == ["Name", "Version", "Release", "Release number"]
    by = {i.name: i for i in sw.items}
    assert by["STEP 7"].version == "V5.7" and by["STEP 7"].update == "SP3 + HF1" and by["STEP 7"].category == "step7"
    assert by["CFC"].category == "cfc" and by["SIMATIC SFC"].category == "sfc" and by["WinCC Runtime"].category == "wincc"
    assert by["SIMATIC PCS 7 Advanced Process Library"].category == "apl"
    assert by["SIMATIC PCS 7 Basis Library"].category == "basis_library"
    assert by["Automation License Manager"].category == "alm"
    assert by["SIMATIC PCS 7 Tools"].category == "pcs7"
    assert sw.pcs7_version() == ("V10.0", "V10.0 SP1")
    assert sw.wincc_versions() == {"PC-1": "V8.0 Upd7"}


def test_parse_utf16_semicolon_and_tab():
    for enc in ("utf-16", "utf-16-le"):
        sw = isw.parse(BODY.encode(enc), "x")
        assert len(sw.items) == 10 and sw.pcs7_version() == ("V10.0", "V10.0 SP1")
    sw = isw.parse(BODY.replace(", ", ";").replace(",", ";").encode("utf-8"))
    assert sw.of("step7")[0].label == "V5.7 SP3 HF1"
    sw = isw.parse(BODY.replace(",,,,", "").replace(", ", "\t").replace(",", "\t").encode("utf-8"))
    assert len(sw.items) == 10


def test_two_hosts_anonymous_and_roles():
    sw = isw.parse_many([("backup/ES_PC.csv", BODY.encode()), ("backup/OS_PC.csv", OS_BODY.encode())])
    assert sw.hosts == ["PC-1", "PC-2"]
    assert sw.roles() == {"PC-1": "ES", "PC-2": "OS"}
    assert sw.wincc_versions() == {"PC-1": "V8.0 Upd7", "PC-2": "V8.0 Upd7"}
    assert all(i.host in ("PC-1", "PC-2") for i in sw.items)


def test_pcs7_conflict_no_guess():
    other = OS_BODY.replace("V10.0 + SP1", "V9.1 + SP2")
    sw = isw.parse_many([("a.csv", BODY.encode()), ("b.csv", other.encode())])
    assert sw.pcs7_version() is None and "V9.1 SP2" in sw.pcs7_conflict()


def test_bad_rows_empty_and_no_core():
    bad = "SIMATIC products,,\r\nName, Version, Release\r\nSTEP 7, V5.7 + SP3, a\r\ngarbage, , \r\n,x,y\r\n"
    sw = isw.parse(bad.encode())
    assert len(sw.items) == 1 and sw.bad_rows == 1 and sw.warnings
    assert sw.pcs7_version() is None          # çekirdek paket yok: eşleme / tahmin yok
    e = isw.parse(b"")
    assert e.items == [] and e.warnings
    e2 = isw.parse(b"\xef\xbb\xbf\r\n\r\n")
    assert e2.items == []


def test_looks_like_and_name():
    assert isw.looks_like(BODY.encode()) and not isw.looks_like(b"a,b,c\r\n1,2,3\r\n")
    assert isw.is_name("x/installedsftwexport.csv") and isw.is_name("Installed_Software_Info.TXT")
    assert not isw.is_name("x/report.csv")


def _zip_demo(tmp_path, **files):
    bk = build_demo_project(tmp_path)
    z = tmp_path / "bk.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in bk.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(bk.parent).as_posix())
        for n, data in files.items():
            zf.writestr(f"DEMO_BACKUP/{n}", data)
    return z


def test_discovery_and_analysis_in_zip(tmp_path):
    z = _zip_demo(tmp_path, **{"installedsftwexport.csv": BODY, "notes.csv": "a,b\r\n1,2\r\n"})
    an = analyze(z)
    assert an.discovery.installed_sw_files == ["DEMO_BACKUP/installedsftwexport.csv"]
    assert an.installed_software and an.installed_software.pcs7_version() == ("V10.0", "V10.0 SP1")
    assert an.pcs7_family == "V10.0" and an.pcs7_family_confidence == "high"
    items = {v.item: v for v in an.versions}
    assert items["PCS 7 (kurulu)"].value == "V10.0 SP1" and items["STEP 7 (kurulu)"].value == "V5.7 SP3 HF1"
    assert items["WinCC (kurulu)"].source.endswith("installedsftwexport.csv")
    assert not FORBIDDEN.search(" ".join(v.value for v in an.versions if "kurulu" in v.item))


def test_no_export_means_none(tmp_path):
    an = analyze(_zip_demo(tmp_path))
    assert an.installed_software is None and an.alm_licenses is None
    assert an.discovery.installed_sw_files == [] and an.discovery.alm_key_files == []


def test_v10_author_confirmed_but_not_family_when_others_older(tmp_path):
    """AdvLb100 = APL V10.0 (teyitli). V10 block'ları eski projeye kopyalanmış olabilir: WinCC / STEP 7 V10'dan eski
    gösteriyorsa proje sürümü V10.0 yazılmaz."""
    assert author_version_confirmed("AdvLb100") == "V10.0" and author_version_confirmed("AdvLib91") == "V9.1"
    an = analyze(build_demo_project(tmp_path))
    assert "V10.0" in " ".join(v.value for v in an.versions)
    assert an.pcs7_family != "V10.0" or an.pcs7_family_confidence != "high"


def test_collect_keeps_export():
    from pcs7_analyzer.collect import needed
    assert needed("MP/installedsftwexport.csv", 4000) and needed("MP/License keys.csv", 8000)


def test_classify_extra_products_synthetic():
    c = isw.classify
    assert c("WinCC Advanced Process Control") == "apc"
    assert c("OpenPCS 7") == "openpcs"
    assert c("SIMATIC S7 F Systems Library") == "f_systems" and c("S7 F ConfigurationPack") == "f_systems"
    assert c("SIMATIC NET PC Software") == "net"
    assert c("SIMATIC PCS 7 PID-Tuner") == "pid_tuner"
    assert c("SIMATIC IL Step7 Function Blocks for S7 300") == "industry_library"
    assert c("SIMATIC IL PCS 7 Faceplates for PCS7 OS") == "industry_library"
    assert c("WinCC OPC Server") == "wincc" and c("SIMATIC PCS 7 Library") == "library"


def test_roles_need_wincc_core_not_opc_option():
    sw = isw.parse(("Name, Version, Release, Release number\r\nWinCC OPC Server, V3.9 + SP1, x, y\r\n").encode(), "x.csv")
    assert sw.roles() == {"PC-1": "-"}
    sw = isw.parse(OS_BODY.encode(), "x.csv")
    assert sw.roles() == {"PC-1": "OS"}
