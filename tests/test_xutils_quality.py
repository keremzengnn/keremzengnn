"""XUTILS güncellik (generated_at / 'eski' bayrağı) ve kapsam (FC)."""
import datetime
import os
from types import SimpleNamespace as N

from pcs7_analyzer._dbfwriter import write_xutils
from pcs7_analyzer.parsers import xutils
from pcs7_analyzer.source import FolderSource


def _set(tmp_path, mtime):
    write_xutils(tmp_path / "P", 1, calls=[(12, 5, 14, 100, 66), (8, 1, 12, 5, 66), (12, 6, 14, 100, 66)],
                 blocks=[(14, 100, 4), (12, 5, 4), (12, 6, 4), (8, 1, 4)])
    ct = tmp_path / "P" / "XUTILS" / "1" / "CT000001.DBF"
    os.utime(ct, (mtime, mtime))
    with FolderSource(tmp_path) as src:
        return xutils.read_all(src)[0]


def test_generated_at_and_coverage(tmp_path):
    old = datetime.datetime(2010, 1, 1).timestamp()
    xs = _set(tmp_path, old)
    assert abs(xs.generated_at - old) < 1
    assert xs.fc_numbers() == {5, 6}
    bfr = N(code_len={"FC5": 10, "FC6": 10, "FC7": 10, "FC8": 10, "FB100": 5},
            newest_block_ts=datetime.datetime(2020, 5, 1))
    xutils.annotate(xs, bfr)
    assert xs.coverage_counts == (2, 4) and xs.coverage == 0.5
    assert xs.stale is True
    note = xs.quality_note()
    assert "çağıran bilgisi eski" in note and "%50" in note and "2/4" in note
    s = xs.summary()
    assert s["stale"] is True and s["coverage"] == 0.5 and s["generated_at"] == xs.generated_at


def test_fresh_and_full_coverage_no_note(tmp_path):
    xs = _set(tmp_path, datetime.datetime(2021, 1, 1).timestamp())
    xutils.annotate(xs, N(code_len={"FC5": 1, "FC6": 1}, newest_block_ts=datetime.datetime(2020, 5, 1)))
    assert xs.stale is False and xs.coverage == 1.0 and xs.quality_note() == ""
    xutils.annotate(xs, N(code_len={}))                       # bilgi yok: bayrak / kapsam belirsiz, çökme yok
    assert xs.stale is None and xs.coverage is None
