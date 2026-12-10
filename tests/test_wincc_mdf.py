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
    files = {"OS1/wincproj/P/P.mdf": _good(4), "OS1/wincproj/P/ArchiveManager/Seg/Tlg_1.mdf": _good(9), "OS1/wincproj/P/PTLG.mdf": _good(5), "OS1/wincproj/P/Q.mdf": bytes(8192 * 3),
             "OS2/wincproj/R/R.mdf": _good(2)}
    ents = [SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d)) for r, d in files.items()]
    src = SimpleNamespace(entries=ents, read_bytes=lambda rel: files[rel])
    unk = UnknownRecorder()
    items = read_wincc_mdf(src, unk, ["OS1"])
    assert [(m.os_project, m.counts) for m in items] == [("OS1", {"languages": 4}), ("OS1", {"languages": 5})]   # segment + boş .mdf atlandı; <os>Tlg.mdf segment değil
    assert summarize(items) == {"OS1": {"languages": 9}}
    assert read_wincc_mdf(src, unk, ["OS1"], max_mdf=10) == [] and len(unk) == 3     # P.mdf + PTLG.mdf + Q.mdf


def test_unknown_when_tables_not_mapped(monkeypatch):
    monkeypatch.setattr(wincc_mdf, "COUNT_TABLES", {})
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


def _alloc(auid: int, owner: int, typ: int = 1) -> bytes:
    return _row(12, struct.pack("<QBQ", auid, typ, owner) + bytes(20), [])


def _rowset(rid: int, obj: int) -> bytes:
    return _row(18, struct.pack("<QBii", rid, 1, obj, 0) + bytes(20), [])


def _schobj(oid: int, name: str, typ: str = "U ") -> bytes:
    return _row(12, struct.pack("<iiBi", oid, 1, 0, 0) + typ.encode("latin1") + bytes(20), [name])


def _col(oid: int, n: int, name: str) -> bytes:
    return _row(16, struct.pack("<ihi", oid, n, n) + bytes(30), [name])


def _chain_mdf(rows_a: int = 6, rows_b: int = 3) -> bytes:
    """Kullanıcı tabloları sayfa başlığında object_id DEĞİL, allocation unit zinciriyle çözülür."""
    def auid(obj, idx=1):
        return (idx << 48) | (obj << 16)
    pgs = [bytes(8192 * 2)]
    pgs.append(_page([_schobj(900, "MCPTCONNECTION"), _schobj(901, "MCPTCHANNELUNIT"), _schobj(902, "ALG_THING"),
                      _schobj(5, "sysrowsets", "S ")], 34))
    pgs.append(_page([_alloc(auid(7000), 111), _alloc(auid(7001), 112), _alloc(auid(7002), 113),
                      _alloc(auid(7002, 3), 114), _alloc(auid(7003), 115, 2)], 7))
    pgs.append(_page([_rowset(111, 900), _rowset(112, 901), _rowset(113, 902), _rowset(114, 902)], 5))
    cols = [_col(7, i, n) for i, n in enumerate(["auid", "type", "ownerid", "status"])]
    cols += [_col(5, i, n) for i, n in enumerate(["rowsetid", "ownertype", "idmajor"])]
    cols += [_col(34, i, n) for i, n in enumerate(["id", "name", "nsid", "type"])]
    pgs.append(_page(cols, 41))
    pgs.append(_page([_unit(0, "Internal Tag"), _unit(2, "TCP/IP")], 7001))
    pgs.append(_page([_row(4, bytes(8), []) for _ in range(rows_a)], 7002))
    pgs.append(_page([_row(4, bytes(8), []) for _ in range(rows_b)], 7002, idx=3))     # nonclustered: sayılmaz
    pgs.append(_page([_row(4, bytes(8), [])], 7000))
    return b"".join(pgs)


def test_scan_allocation_unit_chain():
    sc = scan_mdf(_chain_mdf(6))
    assert sc.chain_ok and sc.schema_ok and sc.validated
    assert sc.tables["ALG_THING"].rows == 6 and sc.tables["ALG_THING"].ncols == 4
    assert sc.tables["MCPTCONNECTION"].rows == 1 and sc.tables["MCPTCHANNELUNIT"].rows == 2
    assert "ALG_THING" in sc.user_tables and "SYSROWSETS" not in sc.user_tables


def test_probe_lists_user_tables_main_first():
    d = _chain_mdf(4)
    files = {"OS1/wincproj/P/ArchiveManager/X/seg.mdf": d, "OS1/wincproj/P/P.mdf": d}
    src = SimpleNamespace(entries=[SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(x)) for r, x in files.items()],
                          read_bytes=lambda rel: files[rel])
    out = wincc_mdf_probe(src)
    txt = "\n".join(out)
    assert "kullanıcı tabloları" in txt and "ALG_THING: satır=4, sütun=4" in txt and "zincir=çözüldü" in txt
    first = [l for l in out if l.startswith("  - ")]
    assert len(first) == 2 and "ArchiveManager: 1" in out[0]
    assert wincc_mdf_probe(SimpleNamespace(entries=list(reversed(src.entries)), read_bytes=src.read_bytes))[1] == first[0]


def test_schobjs_shape_probe_reports_structure_without_values():
    from pcs7_analyzer.probes import _schobjs_shape
    page = bytearray(8192)
    page[1] = 1                                   # veri sayfası
    struct.pack_into("<i", page, 24, 34)           # nesne 34 = sysschobjs
    struct.pack_into("<H", page, 22, 1)            # 1 slot
    struct.pack_into("<H", page, 8190, 96)         # slot 0 -> ofset 96
    page[96], page[97] = 0x30, 0x00
    struct.pack_into("<H", page, 98, 8)            # sabit kısım sonu
    struct.pack_into("<H", page, 104, 2)           # 2 sütun
    out = _schobjs_shape(bytes(page) + bytes(8192))
    assert out[0] == "    - sysschobjs (nesne 34): sayfa=1, slot=1"
    assert "status=0x30/0x00, sabit=8, sütun=2" in out[1]


def test_is_segment():
    from pcs7_analyzer.parsers.wincc_mdf import is_segment
    assert not is_segment("O/wincproj/P/PAlg.mdf") and not is_segment("O/wincproj/P/PTlg.mdf")
    assert is_segment("O/wincproj/P/ArchiveManager/x/PAlg.mdf") and is_segment("O/wincproj/P/Alg_2020.mdf")


def _fixed_row(fixed: bytes) -> bytes:
    """Değişken sütunsuz satır (status 0x10: bit 0x20 kapalı), ör. sysallocunits / sysrowsets."""
    nc = 4
    return struct.pack("<BBH", 0x10, 0, 4 + len(fixed)) + fixed + struct.pack("<H", nc) + bytes(1)


def test_fixed_only_rows_and_user_idx_256_chain():
    from pcs7_analyzer.probes import _mdf_rows

    def auid(obj, idx=256):
        return (idx << 48) | (obj << 16)
    pgs = [bytes(8192 * 2)]
    pgs.append(_page([_schobj(900, "MCPTCONNECTION"), _schobj(901, "MCPTCHANNELUNIT"), _schobj(902, "ALG_THING")], 34))
    allocs = [_fixed_row(struct.pack("<QBQ", auid(a), 1, o) + bytes(20)) for a, o in ((30, 111), (31, 112), (32, 113))]
    pgs.append(_page(allocs, 7))
    pgs.append(_page([_fixed_row(struct.pack("<QBii", r, 1, o, 0) + bytes(20)) for r, o in ((111, 900), (112, 901), (113, 902))], 5))
    pgs.append(_page([_unit(0, "Internal Tag"), _unit(2, "TCP/IP")], 31, idx=256))
    pgs.append(_page([_row(4, bytes(8), []) for _ in range(5)], 32, idx=256))
    pgs.append(_page([_row(4, bytes(8), [])], 30, idx=256))
    d = b"".join(pgs)
    assert sum(1 for pg, nc, fx, vals in _mdf_rows(d) if vals == [] and len(fx) == 37) == 6     # sysallocunits + sysrowsets satırları
    sc = scan_mdf(d)
    assert sc.chain_ok and sc.validated
    assert sc.tables["ALG_THING"].rows == 5 and sc.tables["MCPTCHANNELUNIT"].rows == 2


def test_real_table_names_mapped_and_live_rows_used(monkeypatch):
    """Gerçek WinCC tablo adları eşlenir; sayım canlı (silinmemiş) kayıtla yapılır (slot toplamı değil)."""
    assert wincc_mdf.COUNT_TABLES["tags"] == ("MCPTVARIABLEDESC",) and wincc_mdf.COUNT_TABLES["alarms"] == ("MSMSGS",)
    from pcs7_analyzer.parsers.wincc_mdf import MdfScan, TableInfo
    sc = MdfScan(validated=True, tables={"MCPTVARIABLEDESC": TableInfo("MCPTVARIABLEDESC", 4800, 29, "U ", 188)})
    assert counts_from_scan(sc) == {"tags": 188}
