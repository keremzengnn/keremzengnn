"""Block klasörü ↔ AS eşlemesi kalıcı regression (sentetik; gerçek veri yok).

Gerçek projelerde (zincir: S7 program -> CPU -> station ID) eşleşme doğru çıktı; bu test aynı yapıyı sentetik dosyalarla korur:
  - aynı projede birden çok AS: H station (iki CPU: dolu program + yalnız OB içeren yedek program), tek CPU'lu station,
    PC station'ın S7 programı;
  - her block klasörü KENDİ station'ına eşlenir (isimden / sıradan değil, ID zincirinden);
  - PC station programı AS sayılmaz (`Analysis.as_folders`), envanterde AS satırı olmaz;
  - H yedek programı analizde '(boş S7 program)' etiketli, envanterde listelenmez (not + sayaç).
"""
import pytest

from dbfwriter import SUBBLK_FIELDS, block, write_dbf
from pcs7_analyzer._dbfwriter import HWT_HOBJECT, NP_OBJ_PCSTATION, write_netpro_project, write_project_links
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.inventory import build_inventory

H_STATION, S300_STATION = 1315650, 1314969
APPL = 17895435          # PC station uygulaması: 'WinCC Appl.'

# (klasör kimliği hex, FB numaraları): dolu programlar
FOLDERS = {"00000011": ("main_h", list(range(10, 19))),   # H station ana programı (> 10 kayıt: yedek program 'boş' sayılır)
           "00000013": ("single", [20, 21]),          # tek CPU'lu station
           "00000014": ("pc", [30, 31])}              # PC station programı


def _write_folder(proj, hexid, records):
    d = proj / "ombstx" / "offline" / hexid
    d.mkdir(parents=True)
    write_dbf(d / "SUBBLK.DBF", SUBBLK_FIELDS, records, memo="db4")


def _project(root):
    proj = root / "MP" / "P1"
    proj.mkdir(parents=True)
    (proj / "P1.s7p").write_bytes(b"x")
    # PC station NetPro'da (HW Config) uygulamasıyla tanımlı; id 1
    write_netpro_project(proj, [{"name": "PC_ES", "type": NP_OBJ_PCSTATION, "tables": [], "apps": [APPL]}], project_name="P1")
    for hexid, (_who, fbs) in FOLDERS.items():
        _write_folder(proj, hexid, [block("00014", n, "F", f"BLK{n}", author="AdvLib81") for n in fbs]
                      + [block("00012", n + 100, "F", f"FC{n}", author="ES_MAP") for n in fbs])
    # H yedek CPU programı: yalnız OB (<= 10 kayıt, FB / FC yok)
    _write_folder(proj, "00000012", [block("00008", 1, "", "OB1"), block("00008", 100, "", "OB100")])
    write_project_links(proj, [
        {"id": 3, "name": "Prog_H", "folder_id": 0x11, "cpu_id": 900, "cpu_name": "CPU 410-5H", "station_id": 0x21,
         "station_name": "AS_H", "station_type": H_STATION},
        {"id": 4, "name": "Prog_H_R", "folder_id": 0x12, "cpu_id": 901, "cpu_name": "CPU 410-5H", "station_id": 0x21,
         "station_name": "AS_H", "station_type": H_STATION},
        {"id": 5, "name": "Prog_S", "folder_id": 0x13, "cpu_id": 910, "cpu_name": "CPU 315-2 PN/DP", "station_id": 0x22,
         "station_name": "AS_S", "station_type": S300_STATION},
        {"id": 6, "name": "Prog_PC", "folder_id": 0x14, "cpu_id": 920, "cpu_name": "WinAC RTX", "station_id": 1,
         "station_name": "PC_ES", "station_type": NP_OBJ_PCSTATION},
    ])
    # HW Config export'ları (AS'ler): station adı çapraz kontrolü eşlemeyi doğrular (güven yüksek)
    (root / "exports").mkdir()
    for name, kind in (("AS_H", "S7400H"), ("AS_S", "S7300")):
        (root / "exports" / f"{name}.cfg").write_bytes(
            f'FILEVERSION "3.2"\r\n#STEP7_VERSION V5.5 SP4\r\nSTATION {kind} , "{name}"\r\n'.encode("latin1"))
    # station listesi tek dosyada: AS'ler (blockmap zinciri) + PC station (NetPro PC uygulaması bağı) birlikte
    stations = [(1, "PC_ES", NP_OBJ_PCSTATION), (0x21, "AS_H", H_STATION), (0x22, "AS_S", S300_STATION)]
    write_dbf(proj / "hOmSave7" / "s7hstatx" / "HOBJECT1.DBF", HWT_HOBJECT,
              [{"ID": i, "OBJTYP": t, "UNITID": i, "UNITTYP": t, "NAME": n, "OBJLEVEL": 5} for i, n, t in stations], memo=None)
    return proj


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("multi_as")
    _project(root)
    return analyze(root), root


def _by_folder(an_):
    return {b.info.path.rsplit("/", 1)[-1]: b for b in an_.block_folders}


def test_each_folder_maps_to_its_own_station(an):
    a, _ = an
    by = _by_folder(a)
    lab = {k: v.as_label for k, v in by.items()}
    assert lab["00000011"] == "AS_H"
    assert lab["00000013"] == "AS_S"
    assert lab["00000014"] == "PC_ES"
    assert lab["00000012"].startswith("AS_H")                  # yedek program aynı station'a bağlı (başka AS'e kaymaz)
    for hx in ("00000011", "00000012", "00000013", "00000014"):
        assert by[hx].mapping_confidence is not None and by[hx].mapping.startswith("ID zinciri")


def test_pc_station_program_is_not_an_as(an):
    a, _ = an
    labels = {b.as_label for b in a.as_folders}
    assert "PC_ES" not in labels and {"AS_H", "AS_S"} <= labels
    assert any(b.as_label == "PC_ES" for b in a.block_folders)  # klasör okundu / eşlendi, yalnız AS sayılmaz


def test_empty_h_spare_program_label(an):
    a, _ = an
    spare = _by_folder(a)["00000012"]
    assert spare.as_label == "AS_H (boş S7 program)"
    main = _by_folder(a)["00000011"]
    assert main.as_label == "AS_H"                              # asıl program etiketi sade kalır


def test_inventory_hides_ob_only_h_spare_and_pc_program_is_no_as(an):
    _, root = an
    inv = build_inventory(root)
    assert inv.ob_only_n == 1
    rows = inv.sheet("Block klasörleri").rows
    ases = [str(r[1]) for r in rows]
    assert sum(x.startswith("AS_H") for x in ases) == 1         # yedek program ikinci kez listelenmez
    assert any(x.startswith("AS_S · CPU") and "S7-300" not in x for x in ases)     # AS hücresi kısa: 'AS · CPU …'
    assert not any("PC_ES" in x for x in ases)                  # PC station programı AS satırı olarak eşlenmez
    assert "listelenmedi" in inv.sheet("Block klasörleri").note
    # her klasör satırı kendi station'ıyla: AS_H satırının block sayısı ana programınki (3 FB)
    h = next(r for r in rows if str(r[1]).startswith("AS_H"))
    assert "FB 9" in h[2]
    s = next(r for r in rows if str(r[1]).startswith("AS_S"))
    assert "FB 2" in s[2]
