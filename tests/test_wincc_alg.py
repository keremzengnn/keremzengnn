"""WinCC Alg/Tlg .mdf okuyucu: sentetik SQL Server sayfaları (müşteri verisi yok)."""
import struct
from types import SimpleNamespace

from pcs7_analyzer.analyze import Analysis, _analyze_wincc_alg
from pcs7_analyzer.parsers.wincc_alg import read_alg, read_tlg, table_keys
from pcs7_analyzer.unknown import UnknownRecorder
from test_wincc_mdf import _fixed_row, _page, _row, _schobj


def _auid(obj, idx=256):
    return (idx << 48) | (obj << 16)


def _db(tables: dict[str, list[bytes]]) -> bytes:
    """tables: ad -> satırlar (kullanıcı tablosu, sayfa başlığı m_objId = 30+i, indexId 256)."""
    names = list(tables)
    pgs = [bytes(8192 * 2)]
    pgs.append(_page([_schobj(900 + i, n) for i, n in enumerate(names)], 34))
    pgs.append(_page([_fixed_row(struct.pack("<QBQ", _auid(30 + i), 1, 100 + i) + bytes(20)) for i in range(len(names))], 7))
    pgs.append(_page([_fixed_row(struct.pack("<QBii", 100 + i, 1, 900 + i, 0) + bytes(20)) for i in range(len(names))], 5))
    for i, n in enumerate(names):
        pgs.append(_page(tables[n], 30 + i, idx=256))
    return b"".join(pgs)


def _alg_row(origin: str, text: str) -> bytes:
    return _row(6, bytes(8), [origin, "x", text])


def test_read_alg_languages_and_prefixes():
    enu = [_alg_row("AS01/@(1)", "a"), _alg_row("AS01/@(2)", "b"), _alg_row("AS02/@(1)", "c"), _alg_row("pc", "d"),
           _alg_row("AS02/@(3)", "")]
    deu = [_alg_row("AS01/@(1)", "a"), _alg_row("AS01/@(2)", ""), _row(4, bytes(8), [])]
    r = read_alg(_db({"AlgCSDataENU": enu, "AlgCSDataDEU": deu, "Other": [_alg_row("AS09/@(1)", "z")]}))
    assert r["languages"] == {"DEU": {"rows": 3, "filled": 1}, "ENU": {"rows": 5, "filled": 4}}
    assert r["as_prefixes"] == {"AS01": 2, "AS02": 2}


def test_read_tlg_archive_rows():
    d = _db({"Archive": [_row(4, bytes(8), ["SystemArchive\\t%d" % i]) for i in range(7)] + [_fixed_row(bytes(8))]})
    assert read_tlg(d) == {"archive_tags": 8}


def test_unverifiable_gives_none():
    assert read_alg(bytes(8192 * 4)) is None and read_tlg(bytes(8192 * 4)) is None
    assert table_keys(bytes(8192 * 4)) is None
    assert read_alg(_db({"Foo": [_alg_row("a", "b")]})) is None          # dil tablosu yok
    assert read_tlg(_db({"Foo": [_alg_row("a", "b")]})) is None          # Archive tablosu yok


def test_analyze_stage():
    alg = _db({"AlgCSDataENU": [_alg_row("AS01/@(1)", "a")]})
    tlg = _db({"Archive": [_row(4, bytes(8), ["t"])] * 2})
    files = {"P/OS1/wincproj/O/O.mcp": b"x", "P/OS1/wincproj/O/OAlg.mdf": alg, "P/OS1/wincproj/O/OTlg.mdf": tlg,
             "P/OS1/wincproj/O/ArchiveManager/s/Alg_1.mdf": alg, "P/OS2/wincproj/O/O.mcp": b"x",
             "P/OS2/wincproj/O/OAlg.mdf": bytes(8192 * 3)}
    src = SimpleNamespace(entries=[SimpleNamespace(rel=r, name=r.rsplit("/", 1)[-1], size=len(d)) for r, d in files.items()],
                          read_bytes=lambda rel: files[rel])
    def osp(n):
        return SimpleNamespace(info=SimpleNamespace(name=n, path="P/" + n, is_library=False), in_es=True)
    an = Analysis.__new__(Analysis)
    an.os_projects = [osp("OS1"), osp("OS2")]
    an.unknown = UnknownRecorder()
    an.wincc_alg = {}
    _analyze_wincc_alg(src, None, an)
    assert an.wincc_alg == {"OS1": {"languages": {"ENU": {"rows": 1, "filled": 1}}, "as_prefixes": {"AS01": 1},
                                    "source": "P/OS1/wincproj/O/OAlg.mdf", "archive_tags_table": 2,
                                    "source_tlg": "P/OS1/wincproj/O/OTlg.mdf"}}
    assert len(an.unknown) == 1                                          # OS2: doğrulanamadı
