"""CFC export CSV (PS / B) okuyucusu, discovery / forensics / collect / probe / envanter bağlantısı. Tamamen UYDURMA sentetik veri."""
import csv
import io

from pcs7_analyzer import forensics
from pcs7_analyzer.collect import needed
from pcs7_analyzer.discovery import discover
from pcs7_analyzer.parsers import cfc_export as cx
from pcs7_analyzer.unknown import UnknownRecorder

PS_HEAD = list(cx.PS_COLUMNS)
B_HEAD = list(cx.B_COLUMNS)


def _row(head, **kw):
    return [kw.get(h.replace("/", "_").replace(" ", "_"), "") for h in head]


def _ps_rows():
    # (hierarchy, chart, block, io, interconnection, watched, block type)
    return [
        ("P1\\Z1\\", "CH_A", "BLK1", "IO1", "", "0", "TypeX"),
        ("P1\\Z1\\", "CH_A", "BLK1", "IO2", "CH_A/BLK2.OUT", "1", "TypeX"),
        ("P1\\Z1\\", "CH_A", "BLK2", "IO1", "", "0", "TypeY"),
        ("P1\\Z1\\", "CH_B", "BLK3", "IO1", "CH_A/BLK1.Q", "1", "TypeX"),
        ("P1\\Z1\\", "CH_B", "BLK3", "IO2", "", "0", "TypeX"),
    ]


def _write_ps(path, header=PS_HEAD, enc="latin1", rows=None, bom=b""):
    buf = io.StringIO(newline="")
    w = csv.writer(buf, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    w.writerow(header)
    for h, c, b, ioname, ic, wt, bt in (rows if rows is not None else _ps_rows()):
        vals = {"Hierarchy": h, "Chart": c, "Block": b, "I/O name": ioname, "I/O comment": "Gecikme, s\xfcre [s]",
                "Value": "0.0", "Interconnection": ic, "Watched": wt, "Block type": bt, "Data type": "REAL"}
        w.writerow([vals.get(col, "") for col in header])
    path.write_bytes(bom + buf.getvalue().encode(enc))
    return path


def test_ps_counts_latin1_quoted_comma(tmp_path):
    ex = cx.parse_ps(_write_ps(tmp_path / "a_PS.csv"))
    assert ex.readable and ex.rows == 5 and ex.bad_rows == 0 and not ex.warnings
    assert ex.charts == 2 and ex.blocks == 3
    assert dict(ex.block_types) == {"TypeX": 2, "TypeY": 1}
    assert ex.io_rows == 5 and ex.interconnected == 2 and ex.watched == 2
    assert ex.summary()["charts"] == 2


def test_ps_shuffled_columns_same_result(tmp_path):
    base = cx.parse_ps(_write_ps(tmp_path / "a_PS.csv")).summary()
    shuffled = list(reversed(PS_HEAD))
    ex = cx.parse_ps(_write_ps(tmp_path / "b_PS.csv", header=shuffled))
    assert ex.summary() == base and not ex.unknown_columns


def test_ps_encodings(tmp_path):
    base = cx.parse_ps(_write_ps(tmp_path / "a_PS.csv")).summary()
    u8 = cx.parse_ps(_write_ps(tmp_path / "u8_PS.csv", enc="utf-8", bom=b"\xef\xbb\xbf"))
    assert u8.encoding == "utf-8-sig" and u8.summary() == base
    u16 = cx.parse_ps(_write_ps(tmp_path / "u16_PS.csv", enc="utf-16"))
    assert u16.encoding == "utf-16" and u16.summary() == base


def test_b_header_only_zero_rows_no_warning(tmp_path):
    p = tmp_path / "x_B.csv"
    p.write_bytes(('"' + '","'.join(B_HEAD) + '"\r\n').encode("latin1"))
    ex = cx.parse_b(p)
    assert ex.readable and ex.rows == 0 and ex.charts == 0 and not ex.warnings


def test_b_rows_and_types(tmp_path):
    p = tmp_path / "x_B.csv"
    p.write_text('"Hierarchy","Chart","Block","Block comment","Block type"\n'
                 '"P1\\","C1","B1","c","TypeX"\n"P1\\","C1","B2",,"TypeY"\n', encoding="latin1")
    ex = cx.parse_b(p)
    assert ex.charts == 1 and ex.blocks == 2 and dict(ex.block_types) == {"TypeX": 1, "TypeY": 1}


def test_bad_row_and_unknown_column_go_to_unknown_log(tmp_path):
    p = tmp_path / "x_PS.csv"
    p.write_text('"Hierarchy","Chart","Block","I/O name","Zzz extra"\n'
                 '"P1\\","C1","B1","I1","v"\n"P1\\","C1"\n"P1\\","C2","B2","I1","v"\n', encoding="latin1")
    unk = UnknownRecorder()
    ex = cx.parse_ps(p, unk)
    assert ex.rows == 2 and ex.bad_rows == 1 and ex.unknown_columns == ["Zzz extra"]
    reasons = " | ".join(e.reason for e in unk.entries)
    assert "bozuk satır" in reasons and "bilinmeyen başlık" in reasons


def test_missing_required_header_is_recognized_unreadable(tmp_path):
    p = tmp_path / "x_PS.csv"
    p.write_text('"Hierarchie","Diagramm","Baustein"\n"a","b","c"\n', encoding="latin1")
    unk = UnknownRecorder()
    ex = cx.parse_ps(p, unk)
    assert not ex.readable and ex.rows == 0 and any("okunamadı" in w for w in ex.warnings)
    assert unk.entries


def test_name_and_signature():
    assert cx.is_name("Prj/Global/a_PS.csv") == "ps" and cx.is_name("Prj/Global/a_B.csv") == "b"
    assert cx.is_name("Prj/Other/a_PS.csv") == "" and cx.is_name("Prj/Global/a.csv") == ""
    ps = ('"' + '","'.join(PS_HEAD) + '"\n').encode()
    b = ('"' + '","'.join(B_HEAD) + '"\n').encode()
    assert cx.looks_like(ps) == "ps" and cx.looks_like(b) == "b" and cx.looks_like(b"a,b,c\n") == ""
    assert cx.looks_like(ps, "b") == ""


def _tree(root):
    g = root / "Prj" / "Global"
    g.mkdir(parents=True)
    _write_ps(g / "MP_Prj_CH_PS.csv")
    (g / "MP_Prj_CH_B.csv").write_text('"Hierarchy","Chart","Block","Block comment","Block type"\n', encoding="latin1")
    (g / "Other_PS.csv").write_text("not,a,cfc,export\n1,2,3,4\n", encoding="latin1")
    (root / "Prj" / "Prj.s7p").write_bytes(b"x" * 64)
    return root


def test_discovery_recognizes_and_not_unused(tmp_path):
    root = _tree(tmp_path / "bk")
    d = discover(root)
    assert [p.rsplit("/", 1)[-1] for p in d.cfc_ps_files] == ["MP_Prj_CH_PS.csv"]    # başlık imzası olmayan dosya girmez
    assert [p.rsplit("/", 1)[-1] for p in d.cfc_b_files] == ["MP_Prj_CH_B.csv"]
    assert forensics.probable_subsystem("Prj/Global/MP_Prj_CH_PS.csv") == "cfc"
    assert needed("Prj/Global/MP_Prj_CH_PS.csv", 100) and needed("Prj/Global/MP_Prj_CH_B.csv", 100)
    unused = {e["path"] for e in d.unused["entries"]}
    assert not any(p.endswith("PS.csv") and "Other" not in p for p in unused)
    assert not any(e["reason"].startswith("tanınmayan") and e["probable_subsystem"] == "cfc" for e in d.unused["entries"])


def test_yapi_tanisi_probe_has_no_names(tmp_path):
    from pcs7_analyzer import probes
    from pcs7_analyzer.source import FolderSource
    root = _tree(tmp_path / "bk")
    with FolderSource(root) as src:
        text = "\n".join(probes.cfc_sct_probe(src))
    assert "PS.csv 1" in text and "Hierarchy" in text
    for secret in ("CH_A", "CH_B", "BLK1", "BLK3", "TypeX", "P1", "Prj"):
        assert secret not in text
    assert "192.0.2." not in text


def test_analysis_and_inventory(tmp_path):
    from pcs7_analyzer.analyze import analyze
    from pcs7_analyzer.inventory import build_inventory
    root = _tree(tmp_path / "bk")
    an = analyze(root)
    assert len(an.cfc_exports) == 1
    e = an.cfc_exports[0]
    assert e["charts"] == 2 and e["blocks"] == 3 and e["files_ps"] == 1 and e["files_b"] == 1 and e["io_rows"] == 5
    assert an.cfc_chart_cross[0]["export_charts"] == 2
    inv = build_inventory(root)
    sh = next(s for s in inv.sheets if s.name == "CFC export")
    assert sh.headers[0] == "Proje" and len(sh.rows) == 2 and sh.rows[0][3] == 2
    assert "CH_A" not in inv.diagnostics
