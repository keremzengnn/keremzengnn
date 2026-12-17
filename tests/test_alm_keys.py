"""ALM license keys export'u: sentetik CSV (başlık biçimi taklidi; key / seri değerleri yapay ve okunmaz)."""
import zipfile

from pcs7_analyzer.analyze import ManualInputs, analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.licenses import ExistingLicense, effective_existing
from pcs7_analyzer.parsers import alm_keys as alm

HEAD = ('"Status";"Family";"Product";"Version";"Number of license keys";"License key";"License number";'
        '"Standard license type";"License type";"Validity";"Article No."\r\n')


def row(status, product, ver, n, ltype="Unlimited", validity="Unlimited"):
    return (f'"{status}";"SIMATIC PCS 7";"{product}";"{ver}";"{n}";"SECRETKEY123";"99999999";"Floating";'
            f'"{ltype}";"{validity}";"-"\r\n')


CSV = (HEAD + row("Unknown", "AS RT PO (10000)", "-", 1, "Countable objects", "10000 (10000)")
       + row("Unknown", "AS RT PO (5000)", "-", 1, "Countable objects", "5000 (5000)")
       + row("Unknown", "WinCC RT PO (5000)", "7.5", 1, "Countable objects", "5000 (5000)")
       + row("Unknown", "OS Server", "10.0", 2) + row("Unknown", "OS Server", "9.1", 1)
       + row("Unknown", "AS Engineering", "10.0", 1) + row("Unknown", "OS Engineering", "10.0", 1)
       + row("Unknown", "OS Client", "10.0", 3)
       + row("License key corrupt", "OS Single Station", "10.0", 1)
       + row("Unknown", "PCS 7 Trial", "10.0", 1, "Trial", "0 day(s) (14 days)")
       + row("Unknown", "OpenPCS 7 Station / OS", "10.0", 1)
       + row("Unknown", "Some Unmapped Product", "1.0", 1))


def test_parse_and_mapping_no_secrets():
    ks = alm.parse(CSV.encode("utf-8-sig"), "License keys.csv")
    assert ks.encoding == "utf-8-sig" and len(ks) == 12
    assert ks.header[0] == "Status" and ("License key", "GİZLİ (okunmaz)") in ks.field_classes()
    assert all("SECRET" not in repr(k) and "9999999" not in repr(k) for k in ks)
    assert "SECRET" not in repr(ks.to_summary()) and "99999999" not in repr(ks.to_summary())
    by = alm.to_existing(ks)
    assert by["as_rt_po"].qty == 15000
    assert by["os_po"].qty == 5000 and by["os_po"].version == "V7.5"
    assert by["os_server"].qty == 3 and by["os_server"].version == "V10.0"
    assert by["es"].qty == 1                       # OS Engineering çift sayılmaz
    assert by["os_client"].qty == 3 and by["openpcs"].qty == 1
    assert "os_single" not in by                   # bozuk anahtar sayılmaz
    assert ks.unknown == ["Some Unmapped Product"] and any("eşlenemedi" in w for w in ks.warnings)
    trial = next(k for k in ks if k.product == "PCS 7 Trial")
    assert not trial.counted and trial.key == ""


def test_encodings_and_delimiter():
    for enc in ("utf-16", "utf-8", "cp1252"):
        assert len(alm.parse(CSV.encode(enc))) == 12
    assert len(alm.parse(CSV.replace(";", ",").encode())) == 12


def test_bad_empty_and_header_missing():
    assert alm.parse(b"").warnings and list(alm.parse(b"")) == []
    k = alm.parse(b"foo;bar\r\n1;2\r\n")
    assert list(k) == [] and k.warnings
    k2 = alm.parse((HEAD + "\r\n;;;\r\n" + row("Unknown", "OS Server", "10.0", 1)).encode())
    assert len(k2) == 1


def test_looks_like():
    assert alm.looks_like(CSV.encode()) and not alm.looks_like(b"a;b\r\n")
    assert alm.is_name("x/License keys.csv") and not alm.is_name("x/data.csv")


def test_effective_existing_merge_manual_wins():
    ks = alm.parse(CSV.encode())
    m = ManualInputs(existing_licenses={"os_server": {"qty": 7, "version": "V9.1"}}, alm_existing=alm.to_existing(ks))
    ex = effective_existing(m)
    assert ex["os_server"].qty == 7                # manuel öncelikli
    assert ex["os_client"].qty == 3 and ex["as_rt_po"].qty == 15000
    assert isinstance(ex["es"], ExistingLicense)
    assert effective_existing(ManualInputs()) == {}


def test_analysis_from_zip_feeds_effective_existing(tmp_path):
    bk = build_demo_project(tmp_path)
    z = tmp_path / "bk.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in bk.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(bk.parent).as_posix())
        zf.writestr("DEMO_BACKUP/License keys.csv", CSV)
    an = analyze(z)
    assert an.discovery.alm_key_files == ["DEMO_BACKUP/License keys.csv"]
    assert an.alm_licenses is not None and len(an.alm_licenses) == 12
    assert effective_existing(an.manual)["os_server"].qty == 3


def test_known_products_not_reported_unmapped_and_other_rows():
    txt = (HEAD + row("Unknown", "SFC", "7.1", 1) + row("Unknown", "Safety Matrix Viewer", "7.0", 1)
           + row("Unknown", "S7-PLCSIM V5.4", "5.4", 2) + row("License key corrupt", "AS Engineering", "10.0", 1)
           + row("Unknown", "Countable Test License (unlimited)", "-", 1) + row("Unknown", "OS Server", "10.0", 1))
    ks = alm.parse(txt.encode(), "License keys.csv")
    assert ks.unknown == [] and not ks.warnings
    rows = alm.other_rows(ks)
    names = {r[0]: r for r in rows}
    assert names["S7-PLCSIM V5.4"][1] == 2 and "OS Server" not in names
    assert "durum" in names["AS Engineering"][3] and "test" in names["Countable Test License (unlimited)"][3]
    assert "SECRET" not in repr(rows) and "99999999" not in repr(rows)
    assert "es" not in alm.to_existing(ks) and alm.to_existing(ks)["os_server"].version == "V10.0"
