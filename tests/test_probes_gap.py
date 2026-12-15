"""S3 prob'ları: HATTARY1 IDY düzeltmesi, cpu_param_probe, chart_probe, ph_probe (sentetik fixture, sızıntı testi)."""
from pathlib import Path

from pcs7_analyzer._dbfwriter import write_dbf
from pcs7_analyzer.probes import chart_probe, cpu_param_probe, hw_probe, ph_probe
from pcs7_analyzer.source import FolderSource

PW = b"GIZLI_PAROLA_42"
ME = [("IDM", "N", 10), ("ATTRIIDM", "N", 10), ("MEMOM", "M", 10)]
AY = [("IDY", "N", 10), ("VERSION", "N", 5), ("COUNT", "N", 5), ("LISTLEN", "N", 5), ("MEMOAARRAY", "M", 10)]


def _hw(root: Path):
    d = root / "Proj" / "hOmSave7" / "s7hk41ax"
    d.mkdir(parents=True)
    m110717 = bytes.fromhex("0a02140000") + b"\x21\x17\x70" + b"\x00" * 10
    m111139 = b"\x16\x13" + (65536).to_bytes(4, "little") + b"\x40\x00\x40\x00" + b"\x00" * 10
    m111142 = b"\x0c\x0f\x00\x02" + PW
    write_dbf(d / "HATTRME1.DBF", ME,
              [{"IDM": 1, "ATTRIIDM": 110717, "MEMOM": m110717}, {"IDM": 1, "ATTRIIDM": 111139, "MEMOM": m111139},
               {"IDM": 1, "ATTRIIDM": 111142, "MEMOM": m111142}], memo="dbt")
    write_dbf(d / "HATTARY1.DBF", AY,
              [{"IDY": 777, "VERSION": 2, "COUNT": 1, "LISTLEN": 12,
                "MEMOAARRAY": b"\x02\x00\x01\x00" + (5).to_bytes(4, "little") + b"\x00" * 8}], memo="dbt")


def test_cpu_param_probe_no_raw_password(tmp_path):
    _hw(tmp_path)
    with FolderSource(tmp_path) as src:
        text = "\n".join(cpu_param_probe(src))
    assert "ATTRIIDM 110717" in text and "ATTRIIDM 111139" in text and "ATTRIIDM 111142" in text
    assert "0a0214" in text                       # izinli memo: ilk baytlar
    assert "0c0f" in text                         # 111142: yalnız ilk 2 bayt
    assert "0c0f0002" not in text and PW.hex() not in text and "GIZLI" not in text
    assert "VERSION" in text and "777" in text    # HATTARY1 IDY histogramı doldu


def test_hw_probe_hattary_idy_histogram(tmp_path):
    _hw(tmp_path)
    with FolderSource(tmp_path) as src:
        text = "\n".join(hw_probe(src))
    assert "IDY ilk 40: 777×1" in text
    assert "GIZLI" not in text


def test_chart_probe(tmp_path):
    p = tmp_path / "Proj" / "ES_LOC" / "1"
    (p / "UNIT").mkdir(parents=True)
    (p / "GEN").mkdir()
    (tmp_path / "Proj" / "ES_GLOB" / "1" / "ENV").mkdir(parents=True)
    (p / "UNIT" / "DOTS00.DAT").write_bytes(bytes(range(32)) + b"MUSTERI_ADI" * 10)
    (p / "UNIT" / "DOTS00.IDX").write_bytes(b"x" * 10)
    (tmp_path / "Proj" / "ES_GLOB" / "1" / "ENV" / "DOTS00.DAT").write_bytes(b"\xaa" * 40)
    (p / "GEN" / "S7MODLOG.OUT").write_bytes(b"IM_DRV a\n@CHART1 b\nERROR x\nWARNING y\nSFC z\nF_CYC_CO\n")
    (p / "GEN" / "MusteriOzelDosyaAdi.log").write_bytes(b"ERROR\n")
    with FolderSource(tmp_path) as src:
        text = "\n".join(chart_probe(src))
    assert "DOTS00.DAT 142 bayt" in text and bytes(range(32)).hex() in text
    assert "S7MODLOG.OUT" in text and "IM_DRV=1" in text and "ERROR=1" in text and "@ chart yolu=1" in text
    assert "(diğer)" in text
    assert "MUSTERI" not in text and "MusteriOzel" not in text and "MUSTERIOZEL" not in text and "4d555354" not in text


def test_chart_probe_empty(tmp_path):
    with FolderSource(tmp_path) as src:
        assert "yok" in "\n".join(chart_probe(src))


def test_ph_probe(tmp_path):
    pr = tmp_path / "Proj"
    for d in ("AMOBJS", "s7extref", "S7PPLOMX", "XDBs"):
        (pr / d).mkdir(parents=True)
    (pr / "AMOBJS" / "AMDBase.db").write_bytes(b"\x00" * 100)
    (pr / "s7extref" / "MusteriTesisi.xml").write_bytes(b"<Root><Plant name='GIZLI_TESIS'/><Plant/></Root>")
    (pr / "S7PPLOMX" / "layout").write_bytes(b"\x01" * 130)
    (pr / "XDBs" / "pcst_1.xdb").write_bytes(b"\x02" * 190)
    with FolderSource(tmp_path) as src:
        text = "\n".join(ph_probe(src))
    assert "AMObjs/AMDBase.db: 1 dosya" in text and "AMDBase.dbn: yok" in text
    assert "etiket sayısı 3, farklı etiket adı sayısı 2" in text
    assert "XDBs/*: 1 dosya" in text and "S7PPLOMX/layout: 1 dosya" in text
    # etiket / öznitelik adları izin listesinde değilse '(diğer)'; veri-güdümlü ad çıktıda görünmez
    assert "GIZLI" not in text and "MusteriTesisi" not in text and "Root" not in text and "(diğer)×1" in text


def test_xml_schema_allowlist(tmp_path):
    pr = tmp_path / "Proj" / "s7extref"
    pr.mkdir(parents=True)
    (pr / "a.xml").write_text(
        '<envs><env id="1" guid="x" Plant_GIZLI_MUSTERI="5"/><plant id="2" GIZLI_ATTR="v"/>'
        '<Plant_Name_GIZLIFIRMA id="3"/></envs>')
    with FolderSource(tmp_path) as src:
        text = "\n".join(ph_probe(src))
    assert "envs×1" in text and "env×1" in text and "plant×1" in text and "id×" in text and "guid×1" in text
    assert "(diğer)" in text and "GIZLI" not in text and "Plant_Name" not in text


def test_chart_probe_dots_head_masks_printable_run(tmp_path):
    p = tmp_path / "Proj" / "ES_LOC" / "1" / "UNIT"
    p.mkdir(parents=True)
    (p / "DOTS00.DAT").write_bytes(b"\x01\x02GIZLI\x03\x04ab\x05" + b"\x00" * 30)
    with FolderSource(tmp_path) as src:
        text = "\n".join(chart_probe(src))
    assert "4749" not in text and "GIZLI".encode().hex() not in text
    assert "0102" + "xx" * 5 + "0304616205" in text.replace(" ", "")   # 'GIZLI' maskeli, 2 harfli 'ab' açık
