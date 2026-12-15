"""LOADREFS.LOG / LOADPROT.LOG ayrıştırıcısı: tamamen UYDURMA sentetik log (gerçek ad / yol yok)."""
from pcs7_analyzer.parsers import loadrefs
from pcs7_analyzer.parsers.loadrefs import (
    parse_endpoint, parse_loadprot, parse_loadrefs, parse_ref_line,
)

HDR1 = " ***** LoadRefs of <MPX\\PRJ1\\CPU 1\\PRG\\Charts> on 02/03/21 10:00:00"
HDR2 = " ***** LoadRefs of <MPX\\PRJ1\\CPU 1\\PRG\\Charts> on 07/27/22 17:28:48"

BODY = [
    "@Sys_Chart_(1)_(2) [FC700] (LD ) -> (LD ) -> OB_END [FC280]       (LD )  ",
    "@Sys_Chart_(2)_(1) [FC701] (LD ) -> (LD ) -> CPU_X [FB128]        (LD )  ",
    "Alpha(1) [FC800]    (LD ) -> (LD ) -> Alpha.Blk1 [DB10]  (LD )  ",
    "Alpha(2) [FC801]    (LD ) -> (LD ) -> Alpha.Blk2 [DB11]  (CHG)  ",
    "Beta [FC802]        (LD ) -> (LD ) -> DB61                 (CLM)  ",
    "@Sys_Chart_(1)_(2) [FC700] (LD ) -> (LD ) -> @(2).Sys_X [DB12]  (LD )  ",
    "OB1 [OB1]           (LD ) -> (LD ) -> OB1 [FC0]  (LD )  ",
    "FB10.DB20.3 -> 1 X-Y:0 (LD) -> (---) -> Gamma [FB900]  (LD)  ",
    "Blk_P [FB12].Out {2} -> Z (LD) -> (---) -> Beta [FC802]   (LD)  ",
    "satir tanimsiz bicim",
    "",
]


def _write(tmp_path, name, lines, enc="latin1"):
    p = tmp_path / name
    p.write_bytes(("\r\n".join(lines) + "\r\n").encode(enc))
    return p


def test_endpoint_forms():
    e = parse_endpoint("Alpha(6) [FC799]     (LD )")
    assert (e.name, e.kind, e.number, e.tag) == ("Alpha(6)", "FC", 799, "LD")
    e = parse_endpoint("Blk_P [FB12].Out {2}")
    assert (e.name, e.kind, e.number) == ("Blk_P", "FB", 12) and e.rest == ".Out {2}"
    e = parse_endpoint("DB61                 (CLM)")
    assert (e.name, e.kind, e.number, e.tag) == ("DB61", "", None, "CLM")
    e = parse_endpoint("FB10.DB20.3")
    assert e.name == "FB10.DB20.3" and e.kind == ""


def test_ref_line_arrows():
    r = parse_ref_line(BODY[2])
    assert r and r.target.kind == "DB" and r.middle == ["(LD )"]
    r3 = parse_ref_line(BODY[7])
    assert r3 and len(r3.middle) == 2
    assert parse_ref_line("yalniz metin") is None
    assert parse_ref_line("a -> b") is None  # 2 parça: ok yok sayılır


def test_parse_loadrefs_counts(tmp_path):
    p = _write(tmp_path, "LOADREFS.LOG", ["", HDR1, ""] + BODY + [HDR2, ""] + BODY)
    lr = parse_loadrefs(p)
    assert lr.error == "" and lr.encoding == "latin1" and not lr.truncated
    assert len(lr.sections) == 2
    assert lr.sections[0].path_parts == ["MPX", "PRJ1", "CPU 1", "PRG", "Charts"]
    assert lr.sections[0].date_iso == "2021-02-03 10:00:00"
    assert lr.latest is lr.sections[1] and lr.latest.date_iso == "2022-07-27 17:28:48"
    assert lr.other_lines == 2          # tanımsız satır, her bölümde bir
    assert lr.total_refs == 9
    # kullanıcı chart'ları: Alpha (FC kaynak + DB hedef), Beta (FC kaynak), Blk_P değil (FB)
    names = sorted(c.name for c in lr.latest.user_charts)
    assert names == ["Alpha", "Beta"]
    # '@' sistem chart'ları ayrı: iki FC kaynak adı (sondaki '(n)' atılır) + '@(2)' DB öneki
    sysn = sorted(c.name for c in lr.latest.system_charts)
    assert sysn == ["@(2)", "@Sys_Chart_(1)_", "@Sys_Chart_(2)_"]
    assert lr.user_chart_count == 2 and lr.system_chart_count == 3
    a = lr.charts["Alpha"]
    assert a.source_lines == 2 and a.instance_refs == 2
    assert a.instances == {"Alpha.Blk1", "Alpha.Blk2"} and a.fc_numbers == {800, 801}
    assert lr.user_instance_count == 2
    assert lr.latest.pin_refs == 2
    assert lr.latest.ref_types["FC->DB"] == 3
    assert lr.latest.tags["LD"] >= 5


def test_system_chart_not_counted_as_user(tmp_path):
    p = _write(tmp_path, "LOADREFS.LOG", [HDR1, BODY[0], BODY[1]])
    lr = parse_loadrefs(p)
    assert lr.user_chart_count == 0 and lr.system_chart_count == 2
    assert lr.charts["@Sys_Chart_(1)_"].fc_numbers == {700}


def test_no_header_and_garbage(tmp_path):
    p = tmp_path / "LOADREFS.LOG"
    p.write_bytes(b"\x00\xff\xfe garbage\r\n -> -> ->\r\n" + BODY[2].encode() + b"\r\n")
    lr = parse_loadrefs(p)               # çökmez
    assert lr.error == "" and lr.user_chart_count == 1


def test_missing_file_no_crash(tmp_path):
    lr = parse_loadrefs(tmp_path / "yok.log")
    assert lr.error and lr.user_chart_count == 0 and lr.latest is None


def test_utf16_encoding(tmp_path):
    p = tmp_path / "LOADREFS.LOG"
    p.write_bytes(("\r\n".join([HDR1] + BODY[2:4]) + "\r\n").encode("utf-16"))
    lr = parse_loadrefs(p)
    assert lr.encoding == "utf-16" and lr.user_chart_count == 1 and lr.total_refs == 2
    p2 = tmp_path / "LR2.LOG"
    p2.write_bytes(("\r\n".join([HDR1] + BODY[2:4]) + "\r\n").encode("utf-16-le"))
    lr2 = parse_loadrefs(p2)
    assert lr2.encoding == "utf-16-le" and lr2.user_chart_count == 1


def test_truncation_streams(tmp_path):
    lines = [HDR1] + [f"Ch{i}(1) [FC{i}] (LD ) -> (LD ) -> Ch{i}.B [DB{i}] (LD )" for i in range(2000)]
    p = _write(tmp_path, "LOADREFS.LOG", lines)
    lr = parse_loadrefs(p, max_bytes=20000)
    assert lr.truncated and 0 < lr.user_chart_count < 2000 and lr.bytes_read == 20000
    full = parse_loadrefs(p)
    assert not full.truncated and full.user_chart_count == 2000


def test_summary_has_no_names(tmp_path):
    p = _write(tmp_path, "LOADREFS.LOG", [HDR1] + BODY)
    s = loadrefs.chart_summary(parse_loadrefs(p))
    assert s["user_charts"] == 2 and s["system_charts"] == 3 and s["sections"] == 1
    assert "Alpha" not in str(s)


def test_loadprot_summary(tmp_path):
    lines = [
        "", " ***** Protocol Of Loading <MPX\\PRJ1\\CPU 1\\PRG\\Charts> on 12/10/20 17:04:38", "",
        "[05:05:02.10 PM] DB9 (LOADED)",
        "[05:05:02.11 PM] DB10 (LOADED)",
        "[05:05:02.12 PM] FB3 (OVERLOAD)",
        "[05:05:02.13 PM] Load aborted: error in block (X)",
        "[05:05:02.14 PM] Warning: something (IGN)",
        "[05:05:02.15 PM] ONLINE TS SET (12/10/2020 5:05:02)",
        "tanimsiz",
        " ***** Protocol Of Loading <MPX\\PRJ1\\CPU 1\\PRG\\Charts> on 01/02/21 08:00:00",
        "[08:00:00.01 AM] DB9 (LOADED)",
    ]
    p = _write(tmp_path, "LOADPROT.LOG", lines)
    lp = parse_loadprot(p)
    assert len(lp.sections) == 2 and lp.entries == 7 and lp.other_lines == 1
    assert lp.errors == 1 and lp.warnings == 1
    assert lp.first_date == "2020-12-10 17:04:38" and lp.last_date == "2021-01-02 08:00:00"
    assert lp.status_counts["LOADED"] == 3 and lp.status_counts["OVERLOAD"] == 1
    assert lp.status_counts["ONLINE TS SET"] == 1
    assert lp.sections[0].entries == 6


def test_loadprot_missing(tmp_path):
    lp = parse_loadprot(tmp_path / "yok.log")
    assert lp.error and lp.entries == 0
