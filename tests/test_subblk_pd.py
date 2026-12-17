"""P-D: block başına zaman damgası, library türü, 'Blok detayı' tarih sütunu. Sentetik veri."""
import datetime
from pathlib import Path

from _comm_fixture import build_as

from pcs7_analyzer import inventory as I
from pcs7_analyzer.parsers import subblk as sb


def _h(author, name="X", kind="FB", num=1):
    return sb.BlockHeader(kind, num, "", name, "", author, "00001")


def _bf(*headers, protected=()):
    bf = sb.BlockFolder(path=Path("."))
    bf.blocks = list(headers)
    bf.protected = set(protected)
    return bf


def test_block_ts_per_block(tmp_path):
    bf = sb.parse_subblk(Path(build_as(tmp_path / "p", instances=[(10, "snd", 16, 18)])))
    assert bf.block_ts and all(isinstance(v, datetime.datetime) for v in bf.block_ts.values())
    assert bf.newest_block_ts == max(bf.block_ts.values())
    for h in bf.blocks:
        assert h.timestamp == bf.block_ts.get((h.kind, h.number))
    assert any(h.timestamp is not None for h in bf.blocks)


def test_ts_key_invalid_gives_none():
    assert sb._ts_key(b"\x00\x00\x00\x00\x00\x00") is None
    assert sb._ts_key(b"\x00") is None


def test_library_kind():
    assert sb.library_kind(_bf(_h("BM")), "Soda_lib") == sb.LIB_INTEGRATOR
    assert sb.library_kind(_bf(_h("AdvLib91", "MOTOR")), "Soda_lib") == sb.LIB_SIEMENS_COPY
    assert sb.library_kind(_bf(_h("BM")), "Master_Data_Lib") == sb.LIB_MASTER       # ad kanıtı block içeriğinden önce
    assert sb.library_kind(_bf(_h("MOT_SC")), "Plant_lib") == sb.LIB_CUSTOM_PROJECT
    assert sb.library_kind(_bf(_h("ZZZZ")), "x") == sb.LIB_UNKNOWN                   # tanınmayan author: tahmin yok
    assert sb.library_kind(_bf(), "x") == sb.LIB_UNKNOWN
    assert set(sb.LIBRARY_KIND_TEXT) == {sb.LIB_MASTER, sb.LIB_CUSTOM_PROJECT, sb.LIB_SIEMENS_COPY, sb.LIB_INTEGRATOR, sb.LIB_UNKNOWN}


def test_detail_rows_date_column():
    d = [("AS01", "BM", "SCL", ("FB", 1), "FB1 A"), ("AS02", "BM", "SCL", ("FB", 2), "FB2 B"),
         ("AS01", "", "STL", ("FC", 5), "FC5 X")]
    ts = [datetime.datetime(2019, 3, 4, 10, 0), datetime.datetime(2021, 6, 1, 0, 0), None]
    rows = I._special_detail_rows(d, ts)
    bm = next(r for r in rows if r[0] == "BM")
    assert bm[4] == "2019-03-04 – 2021-06-01"
    assert next(r for r in rows if r[0] == "(header'sız)")[4] == ""
    # tarih yoksa sütun hiç eklenmez (eski biçim aynen)
    assert all(len(r) == 4 for r in I._special_detail_rows(d, [None, None, None]))
    assert all(len(r) == 4 for r in I._special_detail_rows(d))
    one = I._special_detail_rows(d[:1], ts[:1])
    assert one[0][4] == "2019-03-04"
