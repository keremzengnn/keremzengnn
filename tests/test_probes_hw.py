from pathlib import Path

from pcs7_analyzer._dbfwriter import write_dbf
from pcs7_analyzer.probes import hw_probe
from pcs7_analyzer.source import FolderSource

HO = [("ID", "N", 10), ("OBJTYP", "N", 10), ("UNITID", "N", 10), ("UNITTYP", "N", 10), ("NAME", "C", 80),
      ("EXTOBJT", "N", 10), ("CEXTTYPE", "C", 250), ("DPSUBSN", "N", 5), ("SUBSTATN", "N", 5),
      ("MODULN", "N", 5), ("SUBMODN", "N", 5), ("OBJLEVEL", "N", 5)]


def _rec(i, t, ct, sub, mod):
    return {"ID": i, "OBJTYP": t, "UNITID": 1, "UNITTYP": 5, "NAME": "GIZLI_PROJE", "EXTOBJT": 0, "CEXTTYPE": ct,
            "DPSUBSN": 0, "SUBSTATN": sub, "MODULN": mod, "SUBMODN": 0, "OBJLEVEL": 2}


def _build(root: Path):
    hs = root / "Proj" / "hOmSave7"
    for d in ("s7hstatx", "s7hk31ax", "MyPlant"):
        (hs / d).mkdir(parents=True)
    write_dbf(hs / "s7hstatx" / "HOBJECT1.DBF", HO, [_rec(1, 1315650, "", 0, 0)], memo=None)
    write_dbf(hs / "s7hk31ax" / "HOBJECT1.DBF", HO,
              [_rec(10, 5, "6ES7 414-4HJ00-0AB0", 0, 2), _rec(11, 6, "SIEM8047.GSD", 3, 4)], memo=None)
    write_dbf(hs / "s7hk31ax" / "HRELATI1.DBF",
              [("SOBJID", "N", 10), ("SOBJTYP", "N", 10), ("RELID", "N", 10), ("TOBJID", "N", 10),
               ("TOBJTYP", "N", 10), ("TUNITID", "N", 10), ("TUNITTYP", "N", 10)],
              [{"SOBJID": 10, "SOBJTYP": 5, "RELID": 16, "TOBJID": 99, "TOBJTYP": 1327361, "TUNITID": 1, "TUNITTYP": 3}],
              memo=None)
    write_dbf(hs / "s7hk31ax" / "HATTRIB1.DBF",
              [("IDA", "N", 10), ("ATTRIID", "N", 10), ("ATTFORMAT", "N", 5), ("LONGVALUE", "N", 10),
               ("STRINGVAL", "C", 250), ("CATNAME", "C", 20)],
              [{"IDA": 10, "ATTRIID": 3, "ATTFORMAT": 1, "LONGVALUE": 0, "STRINGVAL": "GIZLI_IP 10.1.2.3",
                "CATNAME": "Cat"},
               {"IDA": 10, "ATTRIID": 4, "ATTFORMAT": 1, "LONGVALUE": 0, "STRINGVAL": "V6.0", "CATNAME": "Cat"}],
              memo=None)
    write_dbf(hs / "MyPlant" / "HOBJECT1.DBF", HO, [_rec(1, 5, "", 0, 0)], memo=None)


def test_hw_probe_masks_and_measures(tmp_path):
    _build(tmp_path)
    with FolderSource(tmp_path) as src:
        text = "\n".join(hw_probe(src))
    assert "s7hk31ax=" in text and "MyPlant" not in text
    assert "GIZLI" not in text and "10.1.2.3" not in text
    assert "RELID=16 TOBJTYP×adet" in text            # CPU varsayımı yok: ilişki yalnız sayılır
    assert "IPv4" in text and "FW" in text and "MLFB" in text and "GSD" in text
    assert "6ES7 414-4HJ" not in text


def test_hw_probe_broken_and_empty(tmp_path):
    with FolderSource(tmp_path) as src:
        assert "hOmSave7 klasörü yok" in "\n".join(hw_probe(src))
    d = tmp_path / "P" / "hOmSave7" / "s7hk41ax"
    d.mkdir(parents=True)
    (d / "HOBJECT1.DBF").write_bytes(b"\x03garbage")
    (d / "HRELATI1.DBF").write_bytes(b"")
    with FolderSource(tmp_path) as src:
        out = hw_probe(src)
    assert any("Okunamayan" in x for x in out)
