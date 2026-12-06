"""WinCC .mdf tablo sayıları + derin probe: sentetik SQL Server sayfaları; gerçek müşteri verisi yok."""
import struct
from types import SimpleNamespace

from pcs7_analyzer import checks
from pcs7_analyzer.parsers import wincc_mdf
from pcs7_analyzer.parsers.wincc_mdf import counts_from_scan, read_wincc_mdf, scan_mdf, summarize
from pcs7_analyzer.probes import activex_markers, ole_directory, wincc_deep_probe, wincc_mdf_probe
from pcs7_analyzer.unknown import UnknownRecorder


def _row(nc: int, fixed: bytes, vars_: list[str]) -> bytes:
    nb = (nc + 7) // 8
    fe = 4 + len(fixed)
    vdata = [v.encode("utf-16-le") for v in vars_]
    head = struct.pack("<BBH", 0x30, 0, fe) + fixed + struct.pack("<H", nc) + bytes(nb) + struct.pack("<H", len(vars_))
    pos = len(head) + 2 * len(vars_)
    ends = []
    for v in vdata:
        pos += len(v)
        ends.append(pos)
    return head + struct.pack("<%dH" % len(ends), *ends) + b"".join(vdata)


def _page(rows: list[bytes], obj: int, idx: int = 1) -> bytes:
    pg = bytearray(8192)
    pg[1] = 1
    struct.pack_into("<h", pg, 6, idx)
    struct.pack_into("<H", pg, 22, len(rows))
    struct.pack_into("<i", pg, 24, obj)
    off = 96
    for i, r in enumerate(rows):
        pg[off:off + len(r)] = r
        struct.pack_into("<H", pg, 8190 - 2 * i, off)
        off += len(r)
    return bytes(pg)


def _sys(names: dict[int, str]) -> bytes:
    return _page([_row(10, struct.pack("<i", i) + bytes(36), [n]) for i, n in names.items()], 34)


def _unit(uid: int, name: str) -> bytes:
    return _row(8, struct.pack("<hh", uid, 0) + bytes(14), [name])


def _good(extra_rows: int = 5, names=None) -> bytes:
    names = names or {101: "MCPTCONNECTION", 102: "MCPTCHANNELUNIT", 103: "FOO_TAGS"}
    foo = _page([_row(4, bytes(8), []) for _ in range(extra_rows)], 103)
    return bytes(8192 * 2) + _sys(names) + _page([_unit(0, "Internal Tag"), _unit(2, "TCP/IP")], 102) + foo


def test_scan_validated_and_counts(monkeypatch):
    sc = scan_mdf(_good(7))
    assert sc.validated and sc.tables["FOO_TAGS"].rows == 7 and sc.tables["FOO_TAGS"].ncols == 4
    assert sc.tables["MCPTCHANNELUNIT"].rows == 2
    assert counts_from_scan(sc) == {}                     # gerçek tablo adı bilinmiyor: hiçbir metrik sayılmaz
    monkeypatch.setitem(wincc_mdf.COUNT_TABLES, "archive_tags", ("foo_tags",))
    assert counts_from_scan(sc) == {"archive_tags": 7}


def test_scan_not_validated_gives_no_counts(monkeypatch):
    monkeypatch.setitem(wincc_mdf.COUNT_TABLES, "archive_tags", ("FOO_TAGS",))
    sc = scan_mdf(_good(3, {103: "FOO_TAGS"}))             # çapa tablolar yok
    assert not sc.validated and "FOO_TAGS" in sc.tables and counts_from_scan(sc) == {}
    assert not scan_mdf(bytes(8192 * 3)).validated


def test_read_and_summarize(monkeypatch):
    monkeypatch.setitem(wincc_mdf.COUNT_TABLES, "languages", ("FOO_TAGS",))
    files = {"OS1/wincproj/P/P.mdf": _good(4), "OS1/wincproj/P/PTLG.mdf": _good(9), "OS1/wincproj/P/Q.mdf": bytes(8192 * 3),
             "OS2/wincproj/R/R.mdf": _good(2)}
    ents = [SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d)) for r, d in files.items()]
    src = SimpleNamespace(entries=ents, read_bytes=lambda rel: files[rel])
    unk = UnknownRecorder()
    items = read_wincc_mdf(src, unk, ["OS1"])
    assert [(m.os_project, m.counts) for m in items] == [("OS1", {"languages": 4})]     # TLG segmenti ve boş .mdf atlandı
    assert summarize(items) == {"OS1": {"languages": 4}}
    assert read_wincc_mdf(src, unk, ["OS1"], max_mdf=10) == [] and len(unk) == 2     # P.mdf + Q.mdf


def test_unknown_when_tables_not_mapped():
    files = {"OS1/wincproj/P/P.mdf": _good(4)}
    src = SimpleNamespace(entries=[SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d)) for r, d in files.items()],
                          read_bytes=lambda rel: files[rel])
    unk = UnknownRecorder()
    items = read_wincc_mdf(src, unk, ["OS1"])
    assert items[0].counts == {} and any("tablo adları bilinmiyor" in e.reason for e in unk.entries)


def _os(name):
    return SimpleNamespace(info=SimpleNamespace(name=name, path=name, is_library=False), role="server", in_es=True,
                           script_info=None)


def test_checks_use_counts_only_when_read():
    an = SimpleNamespace(os_projects=[_os("OS1"), _os("OS2")], wincc_mdf=[
        wincc_mdf.MdfCounts("OS1", "OS1/x.mdf", True, {"archive_tags": 90000, "languages": 3}, 5)])
    c = checks.get_check("LIC_ARCHIVE_TAGS")
    f = c.func(c, an)
    assert f[0].verified and "90.000" in f[0].detail and "AŞILIYOR" in f[0].detail and f[0].scope == "OS1"
    assert not f[1].verified                                     # OS2 sayısı okunamadı
    c = checks.get_check("OS_LANGUAGE")
    f = c.func(c, an)
    assert f[0].verified and "3 dil" in f[0].detail and not f[-1].verified
    an.wincc_mdf = []
    assert len(checks.get_check("LIC_ARCHIVE_TAGS").func(c, an)) == 1
    an.wincc_mdf = [wincc_mdf.MdfCounts("OS1", "x", False, {"archive_tags": 5}, 1)]   # doğrulanmamış: kullanılmaz
    f = checks.get_check("LIC_ARCHIVE_TAGS").func(c, an)
    assert len(f) == 1 and not f[0].verified


def _ole(names: list[str]) -> bytes:
    h = bytearray(512)
    h[:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<H", h, 30, 9)
    struct.pack_into("<i", h, 48, 0)
    d = bytearray(512)                         # sektör 0 (header'dan sonra: (0+1)*512)
    for i, n in enumerate(names):
        e = n.encode("utf-16-le") + b"\0\0"
        d[128 * i:128 * i + len(e)] = e
        struct.pack_into("<H", d, 128 * i + 64, len(e))
        d[128 * i + 66] = 5 if i == 0 else 2
        struct.pack_into("<Q", d, 128 * i + 120, 100 + i)
    return bytes(h) + bytes(d)


def test_ole_directory_masks_names():
    rows = ole_directory(_ole(["Root Entry", "Contents", "CustomerSecretName"]))
    assert [(t, n) for t, n, _ in rows] == [("root", "Root Entry"), ("stream", "Contents"), ("stream", "s3(18)")]
    assert ole_directory(b"x" * 600) is None


def test_activex_markers():
    d = (b"junk ProgID\x00\x00Acme.Chart.1 clsid {12345678-1234-1234-1234-123456789ABC} foo.ocx " +
         "ProgID Vendor.Ctl".encode("utf-16-le"))
    ax = activex_markers(d)
    assert ax["clsid"] == 1 and ax["ocx"] == ["foo.ocx"] and "Acme.Chart.1" in ax["progids"] and ax["progid_marks"] == 2


def test_deep_and_mdf_probe_no_values():
    pdl = _ole(["Root Entry", "SecretPicture"]) + b" ProgID MSComctlLib.Slider.2 {12345678-1234-1234-1234-123456789ABC}"
    files = {"OS1/wincproj/P/GraCS/Kunde_Anlage.pdl": pdl, "OS1/wincproj/P/P.mdf": _good(2)}
    src = SimpleNamespace(entries=[SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d)) for r, d in files.items()],
                          read_bytes=lambda rel: files[rel], read_head=lambda rel, n: files[rel][:n])
    out = "\n".join(wincc_deep_probe(src))
    assert "D0CF11E0" in out and "OLE imzası (D0CF11E0): var" in out and "MSComctlLib.Slider.2" in out
    assert "SecretPicture" not in out and "Kunde" not in out
    assert "FOO_TAGS: satır=2, sütun=4" in out and "geçti" in out
    assert "FOO_TAGS" in "\n".join(wincc_mdf_probe(src))
    assert "okunamadı" in "\n".join(wincc_deep_probe(SimpleNamespace(entries=None)))
