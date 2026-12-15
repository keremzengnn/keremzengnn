"""OS detay okuyucusu (parsers.os_detail): tamamen uydurma sentetik OS klasörü (PDL OLE başlıkları, .mdf tabloları, script'ler).
Gerçek müşteri / picture / tag adı yok."""
import struct
from types import SimpleNamespace

from pcs7_analyzer.parsers import os_detail as od
from test_wincc_alg import _db
from test_wincc_mdf import _fixed_row, _row

SEC = 512


# --------------------------------------------------------------------------- sentetik OLE (CFB v3, mini stream yok)
def _dirent(name: str, typ: int, start: int, size: int) -> bytes:
    e = bytearray(128)
    n = name.encode("utf-16-le") + b"\x00\x00"
    e[:len(n)] = n
    struct.pack_into("<H", e, 64, len(n))
    e[66] = typ
    struct.pack_into("<iii", e, 68, -1, -1, -1)
    struct.pack_into("<i", e, 116, start)
    struct.pack_into("<Q", e, 120, size)
    return bytes(e)


def _cfb(streams: dict[str, bytes]) -> bytes:
    """Sektör 0 = FAT, 1..k = dizin, sonra akış verileri. Mini stream kesimi 0: tüm akışlar normal sektörde."""
    names = list(streams)
    nd = (len(names) + 1 + 3) // 4                        # dizin sektörü (sektör başına 4 giriş)
    fat = [-3] + [i + 1 if i < nd else -2 for i in range(1, nd + 1)]
    data, starts = b"", {}
    nxt = 1 + nd
    for n in names:
        b = streams[n]
        ns = max(1, (len(b) + SEC - 1) // SEC)
        starts[n] = nxt
        fat += [nxt + i + 1 for i in range(ns - 1)] + [-2]
        data += b.ljust(ns * SEC, b"\x00")
        nxt += ns
    assert len(fat) <= 128
    fat += [-1] * (128 - len(fat))
    h = bytearray(512)
    h[:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<HH", h, 30, 9, 6)
    struct.pack_into("<I", h, 44, 1)
    struct.pack_into("<i", h, 48, 1)
    struct.pack_into("<I", h, 56, 0)                       # mini stream kesimi 0
    struct.pack_into("<i", h, 60, -2)
    struct.pack_into("<109i", h, 76, *([0] + [-1] * 108))
    dirb = _dirent("Root Entry", 5, -2, 0) + b"".join(_dirent(n, 2, starts[n], len(streams[n])) for n in names)
    dirb = dirb.ljust(nd * SEC, b"\x00")
    return bytes(h) + struct.pack("<128i", *fat) + dirb + data


def _contents(w: int, h: int, name: str = "Bild") -> bytes:
    n = name.encode("utf-16-le")
    return bytes(18) + b"\xff\xfe\xff" + bytes([len(name)]) + n + struct.pack("<4i", 0, 0, w, h) + bytes(64)


def _summary(comment: str) -> bytes:
    val = comment.encode("utf-16-le") + b"\x00\x00"
    body = struct.pack("<II", 6, 16) + struct.pack("<II", 31, len(comment) + 1) + val      # (pid 6, ofset 16) + değer
    sect = struct.pack("<II", 8 + len(body), 1) + body
    head = struct.pack("<HHI", 0xFFFE, 0, 0) + bytes(16) + struct.pack("<I", 1) + bytes(16) + struct.pack("<I", 48)
    return head + sect


def _pdl(w=1920, h=1000, c_action=False, vbs=False, saved="Saved with Version: V7.3\r\nSaved with Version: V7.4 SP1 Upd11"):
    s = {"Contents": _contents(w, h), "\x05SummaryInformation": _summary(saved),
         "AP_INPROC_ADMIN": bytes(100 if c_action else 12), "AP_INPROC_PCODE": bytes(600 if c_action else 4),
         "AP_INPROC_SCODE": bytes(4), "DynamicsStream": bytes(4)}
    if vbs:
        s["Events"] = b"x" * 700
    return _cfb(s)


def test_pdl_info_reads_size_actions_and_version():
    i = od.pdl_info(_pdl(1680, 839, c_action=True))
    assert i.ole and i.dir_complete and i.size == (1680, 839)
    assert i.c_action is True and i.vbs_action is False and i.saved_with == "V7.4 SP1 Upd11"
    j = od.pdl_info(_pdl(vbs=True))
    assert j.c_action is False and j.vbs_action is True and j.size == (1920, 1000)


def test_pdl_info_tolerates_garbage_and_truncation():
    assert od.pdl_info(b"").ole is False
    assert od.pdl_info(b"not an ole file" * 100).ole is False
    d = _pdl(c_action=True)
    cut = od.pdl_info(d[:512 + 512])                       # yalnız header + FAT: dizin yok
    assert cut.ole and cut.c_action is None and cut.size is None
    bad = bytearray(d)
    bad[30] = 7                                            # geçersiz sektör boyu
    assert od.pdl_info(bytes(bad)).ole is False


def test_contents_size_rejects_implausible():
    assert od.contents_size(_contents(1920, 1080)) == (1920, 1080)
    assert od.contents_size(_contents(5, 5)) is None
    assert od.contents_size(b"\x00" * 40) is None


def test_faceplate_class():
    assert od.faceplate_class("@PG_APL_X.pdl") == ("apl", "APL")
    assert od.faceplate_class("@PG_SWC_MOS1.pdl")[0] == "f"
    assert od.faceplate_class("@PG_LM_A.pdl")[0] == "lm"
    assert od.faceplate_class("@PG_@SFC_A.pdl")[0] == "sfc"
    assert od.faceplate_class("@PG_MOTL_STANDARD.pdl") == ("other", "MOTL")
    assert od.faceplate_class("Kazan.pdl") is None


# --------------------------------------------------------------------------- sentetik .mdf
def _mdf(time_sync=True, tree=True):
    t = {
        "MCPTCHANNELUNIT": [_row(8, struct.pack("<hh", 0, 0) + bytes(14), ["Internal Tag"]),
                            _row(8, struct.pack("<hh", 5, 0) + bytes(14), ["Named Connections"]),
                            _row(8, struct.pack("<hh", 6, 0) + bytes(14), ["TCP/IP"]),
                            _row(8, struct.pack("<hh", 7, 0) + bytes(14), ["OPC Groups (OPCHN Unit #1)"])],
        "MCPTCONNECTION": [_row(13, struct.pack("<hhhh", 1, 0, 2, 0) + bytes(24), ["intern", "p"]),
                           _row(13, struct.pack("<hhhh", 2, 0, 2, 5) + bytes(24), ["c1", "p"]),
                           _row(13, struct.pack("<hhhh", 3, 0, 2, 5) + bytes(24), ["c2", "p"]),
                           _row(13, struct.pack("<hhhh", 4, 0, 2, 6) + bytes(24), ["c3", "p"]),
                           _row(13, struct.pack("<hhhh", 5, 0, 2, 7) + bytes(24), ["c4", "p"]),
                           _row(13, struct.pack("<hhhh", 6, 0, 2, 99) + bytes(24), ["c5", "p"])],
        "TXTLanguages": [_fixed_row(struct.pack("<i", 0x0407) + bytes(36)), _fixed_row(struct.pack("<i", 0x0409) + bytes(36)),
                         _fixed_row(struct.pack("<i", 0x041F) + bytes(36))],
        "CC_Prj_Options": [_row(4, struct.pack("<i", 0x0409) + bytes(8), ["HMIProject.DefaultLanguage"]),
                           _row(4, bytes(12), ["S7Project.IsPCS7"])],
        "MCPTSTARTUNIT": [_row(16, bytes(24), ["pdlrt.exe"]), _row(16, bytes(24), ["CCTMTimesync.exe"]),
                          _row(16, bytes(24), ["Ozel.exe"])],
        "MSClass": [_fixed_row(bytes(40))] * 3, "MSType": [_fixed_row(bytes(40))] * 5, "MSMsgs": [_fixed_row(bytes(40))] * 7,
        "PDE#ARCHIVES": [_row(29, bytes(40), ["SystemArchive"])], "PDE#TIMES": [_fixed_row(bytes(18))] * 4,
        "UA#Archive": [_fixed_row(bytes(19))] * 2, "PRT#JOBS": [_fixed_row(bytes(29))] * 9,
        "PW_USER": [_fixed_row(bytes(13))] * 4, "PW_PERM": [_fixed_row(bytes(11))] * 6, "LBM_INFO": [_fixed_row(bytes(36))],
    }
    if time_sync:
        t["TimeSyncGeneral"] = [_row(2, b"", ["Deactivated", "no"]), _row(2, b"", ["3rdPartySync", "no"])]
        t["TimeSyncDevices"] = [_row(7, struct.pack("<iii", 1, 2, 10), ["{X}", "CP", "IE"]),
                                _row(7, struct.pack("<iii", 2, 1, 30), ["{Y}", "LAN-Device", "LAN", "\\\\M"])]
    if tree:
        t["TM_Hierarchie"] = [_row(5, struct.pack("<iiii", 1, 100, 0, 0), []),
                              _row(5, struct.pack("<iiii", 2, 101, 100, 0), ["a1.pdl"]),
                              _row(5, struct.pack("<iiii", 3, 102, 101, 0), ["a2.pdl"]),
                              _row(5, struct.pack("<iiii", 4, 103, 102, 0), ["yok.pdl"])]
    return _db(t)


class _Src:
    def __init__(self, files: dict[str, bytes], listed: dict[str, int] | None = None):
        self.files = files
        self.entries = [SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d), mtime=0.0) for r, d in files.items()]
        for r, n in (listed or {}).items():                # pakette yalnız listede (içerik yok)
            self.entries.append(SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=n, mtime=0.0))

    def read_head(self, rel, n):
        if rel not in self.files:
            raise FileNotFoundError(rel)
        return self.files[rel][:n]

    def read_bytes(self, rel):
        return self.read_head(rel, 1 << 40)

    def materialize(self, rel):
        raise FileNotFoundError(rel)


def _os(**kw):
    o = "P/wincproj/OSX/"
    files = {o + "OSX.mcp": b"x", o + "OSX.mdf": _mdf(**kw),
             o + "GraCS/a1.pdl": _pdl(1920, 1000, c_action=True), o + "GraCS/a2.pdl": _pdl(1920, 1000, vbs=True),
             o + "GraCS/a3.pdl": _pdl(1280, 900), o + "GraCS/@PG_APL_X.pdl": b"z", o + "GraCS/@PG_MOTL_A.pdl": b"z",
             o + "GraCS/@PG_SWC_MOS2.pdl": b"z", o + "GraCS/@@ConfigTypicals.pdl": b"z", o + "GraCS/@PCS7Typicals.pdl": b"z",
             o + "PC1/Pas/autoload.pas": b"x", o + "PC1/Pas/ozel.pas": b"x", o + "Library/f1.fct": b"x",
             o + "Library/apdefap.h": b"x", o + "ScriptLib/m.bmo": b"x", o + "ScriptAct/a.bac": b"x",
             o + "WScripts/PCS7BlockIconMigration.cfg": b"x", o + "WebNavigator/ProjectData.xml": b"x"}
    return files


def test_os_detail_full_folder():
    d = od.os_detail(_Src(_os()), "P/wincproj/OSX")
    assert d.os_project == "OSX"
    assert d.pdl["total"] == 8 and d.pdl["custom"] == 3 and d.pdl["system"] == 1 and d.pdl["typicals"] == 1
    assert d.pdl["f_faceplate"] == 1 and d.pdl["faceplate"] == 2
    assert dict(d.resolution) == {"1920x1000": 2, "1280x900": 1} and d.status["resolution"].status == od.FOUND
    assert d.embedded["examined"] == 3 and d.embedded["c"] == 1 and d.embedded["vbs"] == 1 and d.embedded["any"] == 2
    assert d.status["embedded"].status == od.FOUND and d.saved_with["V7.4 SP1 Upd11"] == 3
    assert d.faceplates["apl"] == 1 and d.faceplates["f"] == 1 and d.faceplates["other"] == 1
    assert d.faceplates["types"] == {"APL": 1, "MOTL": 1, "SWC": 1} and d.faceplates["block_icon_migration"]
    assert d.scripts["c_action_std"] == 1 and d.scripts["c_action_custom"] == 1 and d.scripts["c_function"] == 1
    assert d.scripts["header_std"] == 1 and d.scripts["vbs_module"] == 1 and d.scripts["vbs_action"] == 1
    assert dict(d.connections) == {"named": 2, "tcpip": 1, "opc": 1, "kanal çözülemedi": 1}
    assert d.status["connections"].status == od.PARTIAL
    assert d.languages == ["de-DE", "en-US", "tr-TR"] and d.default_language == "en-US"
    assert d.time_sync["configured"] and d.time_sync["active"] and d.time_sync["devices"] == {"IE": 1, "LAN": 1}
    pt = d.picture_tree
    assert pt["pictures"] == 3 and pt["in_gracs"] == 2 and pt["custom_in_tree"] == 2 and pt["custom_total"] == 3
    assert pt["depth"] == 3 and pt["ph_picture_links"] is None
    assert d.status["picture_tree_ph"].reason_class == "C"
    assert d.alarm == {"classes": 3, "types": 5, "messages": 7}
    assert d.archive == {"pv_archives": 1, "cycles": 4, "user_archives": 2, "report_jobs": 9}
    assert d.users == {"users_groups": 4, "permissions": 6}
    assert d.options["lifebeat"] and d.options["web_navigator"] and not d.options["opc_da_config"]
    assert "Graphics Runtime" in d.startup_apps and "Time Synchronization" in d.startup_apps and "diğer" in d.startup_apps
    assert d.status["as_time_sync"].status == od.NOT_PARSABLE and not d.notes
    rows = d.summary_rows()
    assert rows and all(len(r) == 3 for r in rows)
    text = " ".join(" ".join(r) for r in rows)
    for secret in ("a1.pdl", "ozel", "c1", "Bild", "LAN-Device", "\\\\M"):    # ad / adres yazılmaz
        assert secret not in text


def test_os_detail_package_without_pdl_content_and_no_timesync():
    files = _os(time_sync=False, tree=False)
    listed = {}
    for k in [k for k in files if k.endswith(("a2.pdl", "a3.pdl"))]:
        listed[k] = len(files.pop(k))
    d = od.os_detail(_Src(files, listed), "P/wincproj/OSX")
    assert d.pdl["custom"] == 3 and d.embedded["examined"] == 1 and d.embedded["not_read"] == 2
    assert d.status["embedded"].status == od.PARTIAL and d.status["resolution"].status == od.PARTIAL
    rows = dict((r[0], r[1]) for r in d.summary_rows())
    assert rows["PDL içi action (custom)"].startswith("doğrulanamadı")
    assert d.time_sync == {"configured": False} and d.status["time_sync"].status == od.PARTIAL
    assert d.picture_tree == {} and d.status["picture_tree"].reason_class == "C"


def test_os_detail_missing_and_corrupt_inputs():
    d = od.os_detail(_Src({"X/wincproj/E/E.mcp": b"x"}), "X/wincproj/E")
    assert d.status["pdl"].status == od.NOT_IN_BACKUP and d.status["time_sync"].status == od.NOT_IN_BACKUP
    files = {"X/wincproj/E/E.mcp": b"x", "X/wincproj/E/E.mdf": b"\x01" * 9000, "X/wincproj/E/GraCS/k.pdl": b"\xd0\xcf" * 10}
    d = od.os_detail(_Src(files), "X/wincproj/E")
    assert d.status["connections"].status == od.NOT_PARSABLE and d.embedded["not_ole"] == 1
    assert d.status["embedded"].status == od.NOT_PARSABLE


def test_os_detail_section_error_is_isolated(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(od, "_mdf_part", boom)
    d = od.os_detail(_Src(_os()), "P/wincproj/OSX")
    assert any(n.startswith("mdf:") for n in d.notes) and d.pdl["custom"] == 3


def test_ph_picture_links_compared():
    from pcs7_analyzer.parsers.plant_hierarchy import PhNode, PlantHierarchy
    ph = PlantHierarchy(tree_ok=True)
    ph.nodes = {1: PhNode(1, "n", is_root=True, objects=[(0x1111002, 5, 0, 0), (0x1111002, 6, 0, 0), (0x1101002, 7, 0, 0)])}
    d = od.os_detail(_Src(_os()), "P/wincproj/OSX", ph=ph)
    assert d.picture_tree["ph_picture_links"] == 2 and d.status["picture_tree_ph"].status == od.FOUND


def test_pdl_budget_limits_reading():
    d = od.os_detail(_Src(_os()), "P/wincproj/OSX", pdl_budget=1)
    assert d.embedded["examined"] == 1 and d.embedded["budget_skipped"] == 2
    assert d.status["embedded"].status == od.PARTIAL
