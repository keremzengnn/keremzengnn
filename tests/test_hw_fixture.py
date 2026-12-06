import zipfile
from pathlib import Path

from pcs7_analyzer._dbfwriter import write_dbf, write_hw_station, write_meldom, write_textom
from pcs7_analyzer.probes import _hw_rows, hw_probe
from pcs7_analyzer.source import FolderSource, open_source


def _zip_dir(root: Path, zpath: Path, lower_memo_ext: bool = False) -> Path:
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(root.rglob("*")):
            if p.is_file():
                arc = p.relative_to(root).as_posix()
                if lower_memo_ext and arc.upper().endswith(".DBT"):
                    arc = arc[:-4] + ".dbt"
                zf.write(p, arc)
    return zpath


def _build(root: Path, **kw) -> dict:
    info = write_hw_station(root / "Proj", **kw)
    write_meldom(root / "Proj" / "wincproj_x")
    write_textom(root / "Proj" / "hOmSave7")
    return info


def _memo_values(src, rel):
    _, rows = _hw_rows(src, rel)
    return sorted(str(r["MEMOARRAYM"]) for r in rows)


REL_ME = "Proj/hOmSave7/s7hk41ax/HATTRME1.DBF"


def test_fixture_dbt_written_and_folder_reads_memo(tmp_path):
    info = _build(tmp_path)
    assert (tmp_path / REL_ME.replace("HATTRME1.DBF", "HATTRME1.DBT")).exists()
    with FolderSource(tmp_path) as src:
        vals = _memo_values(src, REL_ME)
    assert any(info["memo_texts"]["cpu"] in v for v in vals)


def test_zip_and_folder_return_same_memo(tmp_path):
    src_dir = tmp_path / "src"
    _build(src_dir)
    z = _zip_dir(src_dir, tmp_path / "b.zip")
    with FolderSource(src_dir) as fs, open_source(z) as zs:
        a, b = _memo_values(fs, REL_ME), _memo_values(zs, REL_ME)
    assert a == b and a and all("PARAMDATA" in v for v in a)


def test_zip_lowercase_memo_extension(tmp_path):
    src_dir = tmp_path / "src"
    _build(src_dir)
    z = _zip_dir(src_dir, tmp_path / "b.zip", lower_memo_ext=True)
    with open_source(z) as zs:
        assert all("PARAMDATA" in v for v in _memo_values(zs, REL_ME))


def test_memo_missing_is_not_an_error(tmp_path):
    _build(tmp_path, with_memo_files=False)
    with FolderSource(tmp_path) as src:
        _, rows = _hw_rows(src, REL_ME)
        assert len(rows) == 2 and all(r["MEMOARRAYM"] is None for r in rows)
        assert src.materialize_with_memo(REL_ME).name == "HATTRME1.DBF"


def test_probe_zip_reads_memo_and_masks(tmp_path):
    src_dir = tmp_path / "src"
    _build(src_dir, station_name="GIZLI_PROJE", cpu_fw="GIZLI_IP 10.1.2.3")
    z = _zip_dir(src_dir, tmp_path / "b.zip")
    with open_source(z) as zs:
        text = "\n".join(hw_probe(zs))
    assert "memo biçim sınıfı" in text                   # memo zip girdide okunuyor (MLFB / FW memo'da değil, katalogda)
    for leak in ("GIZLI_PROJE", "GIZLI_IP", "10.1.2.3", "414-5HM06", "153-2BA02", "321-1BH02"):
        assert leak not in text
    assert "okunamadı" not in text


def test_probe_cpu_by_tobjtyp_and_sections(tmp_path):
    _build(tmp_path)
    with FolderSource(tmp_path) as src:
        text = "\n".join(hw_probe(src))
    assert "RELID=16 TOBJTYP×adet" in text and "1327361" in text
    assert "TUNITID" not in text
    assert "1327367" in text                              # IM / GSD head ayrı sayılır
    assert "Proje geneli" in text and "Konum tekilliği" in text and "S7VERS" in text
    assert "MELDOM.DBF 3 kayıt; SUBCOUNT toplamı 70" in text
    assert "Station bazında" in text and "UMCPROJ.DBF yok" in text


def test_probe_broken_memo_no_crash(tmp_path):
    d = tmp_path / "P" / "hOmSave7" / "s7hk41ax"
    d.mkdir(parents=True)
    write_dbf(d / "HATTRME1.DBF", [("IDM", "N", 10), ("ATTRIIDM", "N", 10), ("MEMOARRAYM", "M", 10)],
              [{"IDM": 1, "ATTRIIDM": 7, "MEMOARRAYM": b"PARAMDATA"}])
    (d / "HATTRME1.DBT").write_bytes(b"\xff" * 7)          # kesik / bozuk DBT
    (d / "HATTARY1.DBF").write_bytes(b"")                  # boş DBF
    (d / "HOBJECT1.DBF").write_bytes(b"\x03garbage")
    (tmp_path / "MELDOM.DBF").write_bytes(b"\x00")
    (tmp_path / "TEXTOM.DBF").write_bytes(b"")
    with FolderSource(tmp_path) as src:
        out = hw_probe(src)
    assert isinstance(out, list) and out
