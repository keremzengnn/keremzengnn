"""OS teyit maddelerini kapatan kurallar (sentetik; müşteri verisi yok):
NetPro'dan OS-AS ataması, Info.LicCount archive tag, OSAlg dilleri, ArchiveManager segmentleri, TRANSFER.LOG compile seçenekleri."""
from datetime import datetime
from types import SimpleNamespace as NS

from pcs7_analyzer import checks, licenses
from pcs7_analyzer.model import Confidence
from pcs7_analyzer.parsers import po_count as pc
from pcs7_analyzer.parsers.wincc import archive_manager_summary, transferlog_options

TRANSFER_LOG = (
    "SIMATIC AS-OS-Engineering V8.1\r\n\r\nCompilation log\r\n===============\r\n\r\n"
    "S7 project name:                              OSP\r\n"
    "Compilation mode:                             Area-oriented\r\n"
    "Scope of compilation:                         Changes\r\n"
    "Date of compilation:                          Thursday, June 18, 2026 10:54:29 AM\r\n\r\n"
    "Options\r\n-------\r\n\r\n"
    "Variables and messages                        Yes\r\n"
    "SFC Visualization                             Yes\r\n"
    "Picture tree                                  No\r\n"
    "Archive tags                                  Yes   (Minimum acquisition cycle: 5 seconds)\r\n"
    "Compression of archive tags                   No\r\n\r\n\r\n"
    "WinCC project paths\r\n-------------------\r\n\r\nOS   C:\\x\\OS.mcp\r\n\r\n\r\n"
    "OS area assignments\r\n-------------------\r\n\r\n"
    "Area                     OS                       Activated\r\n\r\n"
    "1000                     OS                       No\r\n"
    "1300                     OS                       Yes\r\n\r\n\r\n"
    "AS-OS assignments and network connections\r\n-----------------------------------------\r\n"
)


def test_transferlog_options_parse():
    o = transferlog_options(TRANSFER_LOG)
    assert o["compilation_mode"] == "Area-oriented" and o["scope"] == "Changes"
    assert o["sfc_visualization"] is True and o["archive_tags"] is True and o["archive_min_cycle"] == "5 seconds"
    assert o["options"]["Picture tree"] is False and o["options"]["Compression of archive tags"] is False
    assert o["areas"] == [("1000", "OS", False), ("1300", "OS", True)]
    assert transferlog_options("") == {} and transferlog_options("rastgele\nmetin") == {}


def test_archive_manager_summary():
    G = 1024 ** 3
    items = [("ArchiveManager/AlarmLogging/ES01_OS_ALG_202607170627_202607201642.mdf", 2 * G, 0),
             ("ArchiveManager/AlarmLogging/ES01_OS_ALG_202607170627_202607201642.ldf", G // 8, 0),
             ("ArchiveManager/AlarmLogging/ES01_OS_ALG_202607201642_202610191353.mdf", 3 * G, 0),
             ("ArchiveManager/TagLoggingFast/ES01_OS_TLG_F_202607170627_202607240627.mdf", G, 0),
             ("ArchiveManager/TagLoggingSlow/ES01_OS_TLG_S_202607170627_202607240627.mdf", G // 4, 0),
             ("ArchiveManager/readme.txt", 5, 0)]
    s = archive_manager_summary(items, "OS")
    assert {k: v["segments"] for k, v in s["groups"].items()} == {"AlarmLogging": 2, "TagLoggingFast": 1, "TagLoggingSlow": 1}
    assert s["pcs"] == ["ES01"] and s["segments"] == 4 and s["groups"]["AlarmLogging"]["log_size"] == G // 8
    assert s["first"] == datetime(2026, 7, 17, 6, 27) and s["last"] == datetime(2026, 10, 19, 13, 53)
    assert archive_manager_summary([], "OS") == {} and archive_manager_summary(None) == {}


def _po(tmp_path):
    d = tmp_path / "Proj" / "wincproj" / "OS1"
    d.mkdir(parents=True, exist_ok=True)
    (d / "Info.LicCount").write_bytes(b"ProcessObjects: 3358\r\nArchiveTags: 4\r\nArchiveLongTimeTags: 2592\r\n")
    (d / "TRANSFER.LOG").write_bytes(TRANSFER_LOG.encode("latin1"))
    return pc.po_estimate(tmp_path / "Proj", driver_fbs=set(), driver_types=set())


def test_po_estimate_keeps_archive_tags_raw_and_compile_options(tmp_path):
    est = _po(tmp_path)
    (rel, (a, lt, _mt)), = est.os_archive_by_project.items()
    assert rel.endswith("OS1/Info.LicCount") and (a, lt) == (4, 2592) and est.os_archive_tags == 2596
    assert est.os_po == 3358
    (orel, opts), = est.compile_options.items()
    assert orel.endswith("OS1/TRANSFER.LOG") and opts["sfc_visualization"] is True


def _os(name="OS1", project="OSP", path="Proj/wincproj/OS1", role="server"):
    return NS(info=NS(name=name, path=path, project=project, is_library=False), role=role, in_es=True, role_note="",
              archives={}, sfc={})


def _an(tmp_path, **kw):
    est = _po(tmp_path)
    # po_estimate yolu geçici klasörün proje köküne göredir: OS yolu da buna eşlenir
    rel = next(iter(est.os_po_by_project))
    path = rel.rsplit("/", 1)[0]
    base = dict(os_projects=[_os(path=path)], po=est, stations=[], as_folders=[], block_folders=[], wincc_mdf=[], wincc_alg={},
                netpro=None, wincc={})
    base.update(kw)
    return NS(**base)


def run(cid, an):
    c = checks.get_check(cid)
    return c.func(c, an)


# ---- B: archive tag ---------------------------------------------------------------------------------------

def test_archive_tags_from_liccount_close_confirm(tmp_path):
    an = _an(tmp_path)
    f = run("LIC_ARCHIVE_TAGS", an)
    assert len(f) == 1 and f[0].confidence == Confidence.HIGH and not f[0].confirm_action
    assert "2.596" in f[0].detail and "ArchiveTags 4" in f[0].detail and "ArchiveLongTimeTags 2.592" in f[0].detail
    bk = licenses.po_from_backup(an)
    assert bk["archive_tags"]["qty"] == 2596 and bk["archive_tags"]["tags"] == 4 and bk["archive_tags"]["long_time_tags"] == 2592
    assert "Info.LicCount" in bk["archive_tags"]["text"] and "son OS compile" not in bk["os_po"]["text"]
    assert bk["os_po"]["text"].startswith("3358 (Info.LicCount, ")


def test_archive_tags_limit_and_fallback(tmp_path):
    an = _an(tmp_path)
    an.po.os_archive_by_project = {k: (90000, 0, v[2]) for k, v in an.po.os_archive_by_project.items()}
    f = run("LIC_ARCHIVE_TAGS", an)
    assert "LİMİT AŞILIYOR" in f[0].detail
    an.po.os_archive_by_project = {}                       # LicCount yok -> OSTlg tablosu (OS-1), o da yoksa teyit maddesi
    an.wincc_alg = {"OS1": {"archive_tags_table": 2625, "source_tlg": "x/OSTlg.mdf"}}
    assert "2.625" in run("LIC_ARCHIVE_TAGS", an)[0].detail
    an.wincc_alg = {}
    f = run("LIC_ARCHIVE_TAGS", an)
    assert f[0].confidence == Confidence.LOW and "80.000" in f[0].confirm_action


# ---- C: dil ------------------------------------------------------------------------------------------------

def test_os_language_from_alg(tmp_path):
    langs = {"ENU": {"rows": 1000, "filled": 990}, "DEU": {"rows": 1000, "filled": 12}, "FRA": {"rows": 1000, "filled": 12},
             "ITA": {"rows": 1000, "filled": 0}}
    an = _an(tmp_path, wincc_alg={"OS1": {"languages": langs, "source": "a/OSAlg.mdf"}})
    f = run("OS_LANGUAGE", an)
    assert f[0].confidence == Confidence.HIGH and "ENU (+ DEU/FRA sistem metinleri)" in f[0].detail and "Asya dili yok" in f[0].detail
    assert "ITA" in f[0].detail                              # metni olmayan dil de görünür
    assert f[-1].confidence == Confidence.LOW and "PC işletim sistemi dili" in f[-1].confirm_action
    assert "hardlock" not in f[-1].detail and "alarm dilleri" not in f[-1].confirm_action
    langs["JPN"] = {"rows": 1000, "filled": 900}
    f = run("OS_LANGUAGE", an)
    assert "Asya dili var (JPN)" in f[0].detail and "hardlock" in f[0].detail


def test_os_language_without_alg_keeps_old_confirm(tmp_path):
    f = run("OS_LANGUAGE", _an(tmp_path))
    assert f[-1].confidence == Confidence.LOW and "hardlock" in f[-1].detail


# ---- A: OS-AS ataması ----------------------------------------------------------------------------------------

def _st(name, project):
    return NS(name=name, project=project, cpus=[("6ES7 410", "V8", "CPU")], source="x")


def _bf(label, project, apl=None):
    return NS(as_label=label, info=NS(project=project, dbf="ombstx/x/SUBBLK.DBF"), block_names=[], libraries={"APL": apl or {}},
              counts={"FB": 1}, features=[])


def _cn(project, station, partner_project, partner_station="CP"):
    return NS(project=project, station=station, partner_project=partner_project, partner_station=partner_station,
              source=f"{project}/CONN/CO_1/HOMOVERB.DBF: ID 1")


def _net(extra=()):
    conns = [_cn("As01", "AS01", "OSP"), _cn("As02", "AS02", "OSP"), _cn("As03", "AS03", "OSP"),
             _cn("OSP", "ES01", "AS01"), _cn("OSP", "OS01", "AS03"), *extra]
    return NS(connections=conns, pc_stations=[NS(project="OSP", name="ES01"), NS(project="OSP", name="OS01")])


def _links_an(tmp_path, **kw):
    sts = [_st("AS01", "As01"), _st("AS02", "As02"), _st("AS03", "As03")]
    folders = [_bf("AS01", "As01"), _bf("AS02", "As02", {"AdvLib91": 5}), _bf("AS03", "As03", {"AdvLib81": 5})]
    base = dict(stations=sts, as_folders=folders, block_folders=folders, netpro=_net())
    base.update(kw)
    return _an(tmp_path, **base)


def test_apl_multi_as_netpro_certain(tmp_path):
    f = run("LIB_APL_MULTI_AS", _links_an(tmp_path))
    assert len(f) == 1 and f[0].confidence == Confidence.HIGH and not f[0].confirm_action and f[0].scope == "OS1"
    d = f[0].detail
    assert "3 AS'e bağlı (AS01, AS02, AS03)" in d and "AS03 (APL V8.1)" in d
    assert "AS02" not in d.split("eski block'lu AS:")[1]


def test_apl_multi_as_second_evidence_and_ambiguous(tmp_path):
    # NetPro bağlantısı yok; alarm tablosu önekleri ikinci kanıt
    an = _links_an(tmp_path, netpro=NS(connections=[], pc_stations=[]),
                   wincc_alg={"OS1": {"as_prefixes": {"AS01": 5, "AS03": 7}, "source": "a/OSAlg.mdf"}})
    f = run("LIB_APL_MULTI_AS", an)
    assert f and f[0].confidence == Confidence.HIGH and "alarm tablosundaki AS öneklerine" in f[0].detail
    # aynı S7 projesinde iki OS projesi: PC station -> OS eşlemesi belirsiz -> eski teyit maddesi
    an = _links_an(tmp_path)
    an.os_projects.append(_os("OS2", path="Proj/wincproj/OS2"))
    f = run("LIB_APL_MULTI_AS", an)
    assert f and all(x.confidence == Confidence.LOW for x in f) and "OS compile wizard" in f[-1].confirm_action
    # tek AS'e bağlı OS: kısıt yok
    an = _links_an(tmp_path, netpro=NS(connections=[_cn("As03", "AS03", "OSP")], pc_stations=[]))
    assert run("LIB_APL_MULTI_AS", an) == []


# ---- E / F: arşiv ve compile seçenekleri ---------------------------------------------------------------------

def test_archives_use_archive_manager(tmp_path):
    G = 1024 ** 3
    am = [(f"ArchiveManager/AlarmLogging/ES01_OS1_ALG_2026071706{i:02d}_202607201642.mdf", G, 0) for i in range(27, 29)] + \
         [("ArchiveManager/TagLoggingFast/ES01_OS1_TLG_F_202607170627_202607240627.mdf", G, 0),
          ("ArchiveManager/TagLoggingSlow/ES01_OS1_TLG_S_202607170627_202610160627.mdf", G // 2, 0)]
    an = _an(tmp_path)
    an.os_projects[0].archives = {"segments": [], "alg_tlg": [("OS1Alg.mdf", 1, 1.0)], "archive_manager": am,
                                  "main_mdf": None, "main_ldf": None}
    f = run("ARCHIVES", an)
    assert len(f) == 1
    d = f[0].detail
    assert "AlarmLogging 2 / TagLogging Fast 1 + Slow 1 segment (17.07–16.10.2026, ES01)" in d
    assert "toplam 3,5 GB" in d and "ALG 0" not in d and "TLG 0" not in d


def test_sfc_visualization_flag_and_compile_rows(tmp_path):
    from pcs7_analyzer import report
    an = _an(tmp_path, as_folders=[NS(fb_instances={}, features=[])])
    an.os_projects[0].sfc = {"present": True, "filled": True, "charts": 3, "groups": ["a"], "first": None, "last": None, "files": {}}
    f = run("SFC_VISU", an)
    assert "'SFC Visualization' seçeneği işaretli (TRANSFER.LOG)" in f[0].detail
    rows = report.compile_option_rows(an)
    assert rows == [["OS1", "Area-oriented", "Changes", "Yes", "Yes (min 5 seconds)", "2 area OS'e atanmış; compile'da aktif: 1300"]]
    assert "Area-oriented" in report._compile_summary(an)
    an.po.compile_options = {}
    assert report.compile_option_rows(an) == [] and report._compile_summary(an) == ""
