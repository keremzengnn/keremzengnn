"""PK-1 (a): backup_map.json, MP dışı proje etiketi, backup tür etiketleri, QA REASON_MISSING, Analiz_Edilemeyenler sayfası."""
import json
import zipfile

from pcs7_analyzer import cli, confirm
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.discovery import DiscoveryResult, _markers
from pcs7_analyzer.qa import HATA, QaInput, qa_reason_missing, run_qa
from pcs7_analyzer.readiness import BACKUP_KINDS, backup_map, forensic_coverage


def test_standalone_project_label():
    d = DiscoveryResult(root="x", multiprojects=["MP/MP.s7f"], projects=["MP/PrjA/PrjA.s7p", "Other/Solo/Solo.s7p"])
    assert d.standalone_projects() == ["Other/Solo/Solo.s7p"]
    assert d.project_label("Other/Solo/Solo.s7p") == "multiproject dışı proje" and d.project_label("MP/PrjA/PrjA.s7p") == ""
    assert DiscoveryResult(root="x", projects=["A/A.s7p"]).standalone_projects() == []     # .s7f yok: kavram yok
    assert DiscoveryResult(root="x", multiprojects=["MP.s7f"], projects=["A/A.s7p"]).standalone_projects() == []   # kökteki .s7f her şeyi kapsar


def test_pc_image_kind_and_label_set():
    assert "pc_image" in _markers("imaj/PC1.vhdx") and "pc_image" in _markers("x/disk.TIB")
    d = DiscoveryResult(root="x", markers={"pc_image": 1})
    assert "pc_image" in d.input_kinds()
    d2 = DiscoveryResult(root="x", multiprojects=["a.s7f"], projects=["a/a.s7p"], libraries=["l/l.s7l"],
                         markers={"evtx": 2})
    assert {"multiproject", "project", "library", "diagnostics"} <= set(d2.input_kinds())
    # P-C ek türleri (P-B BACKUP_KINDS'e ekleyene kadar bu testte hariç tutulur)
    assert set(d.input_kinds() + d2.input_kinds()) - set(_P_C_KINDS) <= set(BACKUP_KINDS)


_P_C_KINDS = ("os_server_copy", "runtime_archive", "batch", "route_control", "master_data_library")


def test_new_backup_kinds():
    from pcs7_analyzer.discovery import BlockFolderInfo, OsProjectInfo
    assert "archive_runtime" in _markers("OS1/ArchiveManager/x.dat") and "archive_runtime" in _markers("OS1/OS1Alg.mdf")
    assert "archive_runtime" in _markers("OS1/OS1_TLG_20240101.ldf") and "archive_runtime" not in _markers("OS1/OS1.mdf")
    assert DiscoveryResult(root="x").input_kinds() == []            # veri yok: tür uydurulmaz
    d = DiscoveryResult(root="x", markers={"archive_runtime": 2, "batch": 1, "routecontrol": 1})
    assert {"runtime_archive", "batch", "route_control"} <= set(d.input_kinds())

    def osp(project):
        return OsProjectInfo(path="OS1", project=project, mcp="OS1.mcp", wincc_build="", n_files=1, custom_pictures=0,
                             faceplates_and_templates=0, vbs_modules=0, vbs_actions=0, c_actions=0, newest_mtime="-")
    assert "os_server_copy" in DiscoveryResult(root="x", os_projects=[osp("-")]).input_kinds()
    assert "os_server_copy" not in DiscoveryResult(root="x", os_projects=[osp("P/P.s7p")]).input_kinds()

    def bf(lib, n):
        return BlockFolderInfo(path="L/ombstx/offline/0000000a", project="L/L.s7l", dbf="d", dbt=None, dbf_size=1, dbf_mtime="-",
                               n_records=n, dbt_size=None, dbt_mtime=None, has_baustein=False, is_library=lib)
    assert "master_data_library" in DiscoveryResult(root="x", block_folders=[bf(True, 5)]).input_kinds()
    assert "master_data_library" not in DiscoveryResult(root="x", block_folders=[bf(True, 0), bf(False, 5)]).input_kinds()


def test_backup_map_sections_and_privacy(tmp_path):
    proj = build_demo_project(tmp_path / "demo")
    an = analyze(proj)
    an.unknown.add("hwconfig", "DEMO_MP/Musteri_Proje/hOmSave7/x.s7h", "okunamadı")
    m = backup_map(an)
    assert {"scripts", "graphics", "archive_configuration", "batch_rc", "unknown_files", "backup_kinds", "projects"} <= set(m)
    assert m["unknown_files"]["count"] >= 1
    text = json.dumps(m, ensure_ascii=False)
    assert "Musteri_Proje" not in text and "DEMO_MP" not in text and str(tmp_path) not in text and "\\" not in text
    assert forensic_coverage(an)["backup_kinds"] == an.discovery.input_kinds()


def test_cli_writes_backup_map_and_sheet(tmp_path):
    proj = build_demo_project(tmp_path / "demo")
    out = tmp_path / "out"
    cli.run(proj, out)
    p = out / "backup_map.json"
    assert p.exists()
    js = json.loads(p.read_text(encoding="utf-8"))
    assert js["schema_version"] == 1 and str(tmp_path) not in p.read_text(encoding="utf-8")
    assert "backup_map" not in (out / "rapor.json").read_text(encoding="utf-8").lower()
    issues, _ = run_qa(out)
    assert not [i for i in issues if i.level == HATA], [i.message for i in issues if i.level == HATA]


def test_unknown_sheet_written(tmp_path):
    from pcs7_analyzer.excel_report import build_workbook
    an = analyze(build_demo_project(tmp_path))
    an.unknown.add("blocks", "a/SUBBLK.DBF", "garip durum")
    names = [s["name"] for s in build_workbook(an).sheets]
    assert "Analiz_Edilemeyenler" in names


def test_qa_reason_missing():
    q = QaInput(folder=None)
    q.findings = [{"status": "VERİ YOK", "check_id": "X", "detail": "", "reason_class": ""},
                  {"status": "VERİ YOK", "check_id": "Y", "detail": "dosya yok", "reason_class": "A"}]
    q.forensic = {"rows": [{"subsystem": "S1", "status": "Yok", "reason_class": "", "missing": "-"},
                           {"subsystem": "S2", "status": "Var", "reason_class": "", "missing": "-"}]}
    msgs = [i.message for i in qa_reason_missing(q)]
    assert len(msgs) == 2 and msgs[0].startswith("X") and msgs[1].startswith("S1")
    ok = QaInput(folder=None)
    assert not list(qa_reason_missing(ok))


def test_cyber_row_has_no_compliance_claim(tmp_path):
    an = analyze(build_demo_project(tmp_path))
    row = next(r for r in confirm.data_requests(an) if r.key == "hardening")
    txt = " ".join(row.row())
    assert "Cyber security" in txt and "62443" not in txt and "uyumlu" not in txt.lower()
