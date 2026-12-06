import zipfile
from pathlib import Path

from pcs7_analyzer._dbfwriter import write_meldom
from pcs7_analyzer.parsers import po_count as pc
from pcs7_analyzer.unknown import UnknownRecorder

INST, MSG = pc.OBJ_INSTANCE, pc.OBJ_MESSAGE


def _recs():
    # 3 FB tipi: FB10 (2 instance, biri mesajlı), FB20 = driver (1, mesajlı), FB30 (1, mesajsız), SFB35 (mesajlı)
    return [
        {"OBJTYPE": INST, "OBJID": 1, "PARTYPN": "FB10"},
        {"OBJTYPE": INST, "OBJID": 2, "PARTYPN": "FB10"},
        {"OBJTYPE": INST, "OBJID": 3, "PARTYPN": "FB20"},
        {"OBJTYPE": INST, "OBJID": 4, "PARTYPN": "FB30"},
        {"OBJTYPE": INST, "OBJID": 5, "PARTYPN": "SFB35"},
        {"OBJTYPE": INST, "OBJID": 6, "PARTYPN": ""},
        {"OBJTYPE": MSG, "OBJID": 101, "PAROI": 1, "ATYPE": "alarm_8p"},
        {"OBJTYPE": MSG, "OBJID": 102, "PAROI": 1, "ATYPE": "alarm_8p"},
        {"OBJTYPE": MSG, "OBJID": 103, "PAROI": 3},
        {"OBJTYPE": MSG, "OBJID": 105, "PAROI": 5},
    ]


def _log(scope, tags, msgs):
    head = f"Compilation log\nScope of compilation:                         {scope}\n"
    t = "".join(f"{n:<40}S7$Program(8)/{ty:<20}Structured tag                 {a}\r\n" for n, ty, a in tags)
    m = "".join(f"ALARM_8P              1.01     671088641  SYS100                   SYS100                    {o}\r\n"
                for o in msgs)
    return head + t + m


def test_liccount_parse(tmp_path):
    f = tmp_path / "Info.LicCount"
    f.write_bytes(b"ProcessObjects: 371\r\nProcessObjectMembers: 22534\r\nArchiveTags: 0\r\n")
    assert pc.read_liccount(f) == 371
    f.write_bytes(b"")
    assert pc.read_liccount(f) is None
    f.write_bytes(b"\x00\xffgarbage\r\nProcessObjects: abc\r\n")
    assert pc.read_liccount(f) is None
    assert pc.read_liccount(tmp_path / "yok") is None
    assert pc.parse_liccount("ProcessObjects: 5\nArchiveTags: 2")["ArchiveTags"] == 2


def test_meldom_instances(tmp_path):
    p = write_meldom(tmp_path, records=_recs())
    assert pc.meldom_instances(p) == {10: (2, 1), 20: (1, 1), 30: (1, 0)}
    # FB20 driver, SFB35 ve tipsiz hariç -> sadece FB10'un mesajlısı
    assert pc.as_po_upper(p, driver_fbs={20}) == 1
    assert pc.as_po_upper(p) == 2


def test_meldom_corrupt(tmp_path):
    bad = tmp_path / "MELDOM.DBF"
    bad.write_bytes(b"\x00" * 5)
    unk = UnknownRecorder()
    assert pc.meldom_instances(bad, unk) == {}
    assert pc.as_po_upper(bad, unknown=unk) is None
    assert len(unk) >= 1


def test_transferlog_full_delta_duplicate():
    full = _log("Entire OS with memory reset", [("A/MON", "T1", "created"), ("B/MON", "T1", "created"),
                                                ("B/MON", "T1", "created"), ("C/MON", "T2", "created")], ["A/MON", "C/MON"])
    delta = _log("Changes", [("A/MON", "T1", "deleted"), ("D/MON", "T1", "created")], ["D/MON", "X/MON"])
    st = pc.transferlog_state([("1", full), ("2", delta)])
    assert set(st.structs) == {"B/MON", "C/MON", "D/MON"}
    assert (st.created, st.deleted, st.duplicates, st.full_logs) == (4, 1, 1, 1)
    # yeni tam compile sıfırlar
    st2 = pc.transferlog_state([("1", full), ("2", delta), ("3", full)])
    assert set(st2.structs) == {"A/MON", "B/MON", "C/MON"}


def _project(tmp_path, with_logs=True):
    root = tmp_path / "Proj"
    os_dir = root / "wincproj" / "OS1"
    os_dir.mkdir(parents=True)
    (os_dir / "Info.LicCount").write_bytes(b"ProcessObjects: 12\r\n")
    write_meldom(root / "meldeom", records=_recs())
    if with_logs:
        d = root / "protocols" / "OS_Compiling"
        d.mkdir(parents=True)
        full = _log("Entire OS with memory reset", [("I1/MON", "T10", "created"), ("I2/MON", "T10", "created"),
                                                    ("I3/MON", "DRV", "created"), ("I4/MON", "T30", "created")],
                    ["I1/MON", "I3/MON"])
        delta = _log("Changes", [("I5/MON", "T10", "created")], ["I5/MON", "I2/MON", "NOSTRUCT/MON"])
        for nm, txt in (("20260101_000001_TransferLog.zip", full), ("20260102_000001_TransferLog.zip", delta)):
            with zipfile.ZipFile(d / nm, "w") as zf:
                zf.writestr("TRANSFER.LOG", txt.encode("latin1"))
    return root


def test_po_estimate_folder(tmp_path):
    root = _project(tmp_path)
    est = pc.po_estimate(root, driver_fbs={20}, driver_types={"DRV"})
    assert est.os_po == 12 and est.os_po_src.endswith("Info.LicCount") and est.os_po_date
    # mesajlı instance'lar: FB10 -> 1, struct'ı olmayan mesaj origin'i NOSTRUCT exact'e girmez
    assert est.as_po_upper == 1
    # exact: I1, I2, I5 (I3 driver tipi, NOSTRUCT struct'sız)
    assert est.as_po_exact == 3 and est.as_po_exact_date
    assert "OS_Compiling" in est.as_po_exact_src


def test_po_estimate_zip_and_missing(tmp_path):
    root = _project(tmp_path)
    zp = tmp_path / "b.zip"
    with zipfile.ZipFile(zp, "w") as zf:
        for p in root.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(root.parent).as_posix())
    est = pc.po_estimate(zp, driver_fbs={20}, driver_types={"DRV"})
    assert (est.os_po, est.as_po_upper, est.as_po_exact) == (12, 1, 3)
    empty = tmp_path / "bos"
    empty.mkdir()
    (empty / "x.txt").write_text("a")
    e2 = pc.po_estimate(empty)
    assert e2.os_po is None and e2.as_po_exact is None and e2.as_po_upper is None and e2.source_notes


def test_meldom_per_project_sum_excludes_library(tmp_path):
    """AS RT PO = AS projelerinin MELDOM toplamı (en büyük değil); .s7l library projesi toplama girmez; TransferLog yoksa
    as_po_exact boş kalır (MELDOM kesin sayılmaz), alternatif as_po_meldom 'meldom_driver_excluded' etiketiyle döner."""
    root = tmp_path / "MP"
    for name, k in (("AsA", 1), ("AsB", 2)):
        write_meldom(root / name / "meldeom", records=[
            {"OBJTYPE": INST, "OBJID": i, "PARTYPN": "FB10"} for i in range(1, k + 1)] + [
            {"OBJTYPE": MSG, "OBJID": 100 + i, "PAROI": i} for i in range(1, k + 1)] + [
            {"OBJTYPE": INST, "OBJID": 50, "PARTYPN": "FB20"}, {"OBJTYPE": MSG, "OBJID": 150, "PAROI": 50}])
        (root / name / f"{name}.s7p").write_bytes(b"x")
    write_meldom(root / "LibX" / "meldeom", records=[{"OBJTYPE": INST, "OBJID": 1, "PARTYPN": "FB10"},
                                                    {"OBJTYPE": MSG, "OBJID": 101, "PAROI": 1}])
    (root / "LibX" / "LibX.s7l").write_bytes(b"x")
    est = pc.po_estimate(root, driver_fbs={20}, driver_types=set())
    assert sorted(est.as_po_by_project.values()) == [1, 2]            # FB20 driver dışlandı, library yok
    assert (est.as_po_meldom, est.as_po_upper) == (3, 3) and est.as_po_meldom_src == "meldom_driver_excluded"
    assert len(est.as_po_library_projects) == 1 and est.as_po_exact is None and est.as_po_meldom_vs_exact is None


def test_meldom_vs_transferlog_difference_reported(tmp_path):
    root = _project(tmp_path)                       # MELDOM (driver hariç) = 1, TransferLog exact = 3
    est = pc.po_estimate(root, driver_fbs={20}, driver_types={"DRV"})
    assert est.as_po_meldom_vs_exact == (1, 3) and est.as_po_exact == 3
    assert any("fark -2" in n for n in est.source_notes)


def test_po_estimate_bad_zip(tmp_path):
    root = _project(tmp_path, with_logs=False)
    d = root / "protocols" / "OS_Compiling"
    d.mkdir(parents=True)
    (d / "20260101_000001_TransferLog.zip").write_bytes(b"not a zip")
    unk = UnknownRecorder()
    est = pc.po_estimate(root, driver_fbs=set(), driver_types=set(), unknown=unk)
    assert est.as_po_exact is None and est.os_po == 12
    assert len(unk) >= 1
