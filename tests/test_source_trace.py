"""Block kaynak izi (parsers.source_trace) + dahili köken sınıfı. Sentetik veri."""
from types import SimpleNamespace as NS

from pcs7_analyzer.parsers import source_trace as st
from pcs7_analyzer.parsers import subblk as sb


def _rows(pd="P1", files=(), folder="0000000a"):
    srcs = [NS(kind=k, name=n, filename=f"{i:08x}.AWL") for i, (k, n) in enumerate(files, 1)]
    return [{"project_dir": pd, "inv": NS(containers=[NS(folder=folder, sources=srcs)])}]


def _ref(**kw):
    d = dict(kind="FB", number=900, name="PUMP_X", author="BM", lang="00001", code_len=1200)
    d.update(kw)
    return st.BlockRef(**d)


def test_no_sources_is_not_broken():
    ctx = st.build_context("P1", "P1/ombstx/offline/0000000a", [], [])
    r = st.trace_block(_ref(), ctx)
    assert r.compiled is True and r.source is False
    assert r.status == "derlenmiş; kaynak backup'ta yok"
    assert "bozuk" not in r.status


def test_match_needs_name_and_type():
    ctx = st.build_context("P1", "P1/ombstx/offline/0000000a", _rows(files=[("STL", "PUMP_X"), ("SCL", "OTHER")]), [])
    ok = st.trace_block(_ref(), ctx)
    assert ok.source and "kaynak backup'ta (STL: PUMP_X)" in ok.status
    scl = st.trace_block(_ref(lang="00004"), ctx)           # SCL block, yalnız STL aynı isimli
    assert not scl.source and "2 dosya var; eşleme okunamadı" in scl.status
    lad = st.trace_block(_ref(lang="00002"), ctx)           # LAD: tür uyumu yok
    assert not lad.source
    nameless = st.trace_block(_ref(name=""), ctx)
    assert not nameless.source


def test_ambiguous_not_matched():
    ctx = st.build_context("P1", "P1/ombstx/offline/0000000a", _rows(files=[("STL", "PUMP_X"), ("STL", "pump_x")]), [])
    r = st.trace_block(_ref(), ctx)
    assert not r.source and "birden fazla aday" in r.status


def test_library_copy_is_not_source():
    ctx = st.build_context("P1", "P1/ombstx/offline/0000000a", [], [("L1", "Master_Lib", [("FB", "PUMP_X")])])
    r = st.trace_block(_ref(), ctx)
    assert not r.source and r.lib_copies == ["Master_Lib"] and "derlenmiş kopya" in r.status
    assert r.steps[0][0] == 3


def test_export_artifact_step7():
    ex = st.export_artifacts(["x/PUMP_X.AWL", "P1/s7asrcom/0000000a/00000001.AWL", "a.txt"])
    assert [e[1] for e in ex] == ["PUMP_X"]
    ctx = st.build_context("P1", "P1/ombstx/offline/0000000a", [], [], exports=ex)
    assert st.trace_block(_ref(), ctx).source


def test_protected_and_unreadable_code():
    ctx = st.build_context("P1", "p/0000000a", [], [])
    assert st.trace_block(_ref(protected=True), ctx).status.startswith("derlenmiş (know-how protected)")
    r = st.trace_block(_ref(code_len=None), ctx)
    assert r.compiled is None and "bozuk" not in r.status


def test_usage_never_claims_unused():
    assert "kullanılmıyor denemez" in st.usage_text(_ref())
    assert st.usage_text(_ref(callers=2)).startswith("çağrı ağacında")
    assert "chart" in st.usage_text(_ref(in_charts=True))
    assert "multi-instance" in st.usage_text(_ref(multi_instance=True))
    ctx = st.build_context("P1", "p/0000000a", [], [])
    assert st.trace_block(_ref(), ctx).unused_proven is False


def _h(author, name="X", fam="", num=1):
    return sb.BlockHeader("FB", num, fam, name, "", author, "00001")


def test_origin_class():
    assert sb.origin_class(_h("BM")) == sb.ORIGIN_INTEGRATOR
    assert sb.origin_class(_h("AdvLib91", "MOTOR")) == sb.ORIGIN_PCS7_LIBRARY
    assert sb.origin_class(_h("SIEMENS", "MB_CLIENT")) == sb.ORIGIN_ADDON
    assert sb.origin_class(_h("ZZZZ")) == sb.ORIGIN_UNKNOWN
    assert sb.origin_class(_h("", "")) == sb.ORIGIN_UNKNOWN
    assert sb.origin_class(_h("MOT_SC")) == sb.ORIGIN_SIEMENS_SPECIAL       # Siemens kaynaklı, projeye özel (K-2)
    assert sb.origin_class(_h("", "TCON")) == sb.ORIGIN_SIEMENS_STANDARD
    # block_category değişmedi
    assert sb.block_category(_h("MOT_SC"), False) == sb.CAT_UNKNOWN_AUTHOR


def test_library_project_source_uses_library_step():
    """Library projesinin kendi s7asrcom source'u 'MP'deki diğer projeler' (5) değil library adımında (6) aranır."""
    rows = _rows(pd="LIB1", files=[("STL", "PUMP_X")], folder="00000001")
    mp = lambda p: "MP"                                           # noqa: E731  (hepsi aynı multiproject)
    ctx = st.build_context("P1", "P1/ombstx/offline/0000000a", rows, [("LIB1", "Std_Lib", [("FB", "PUMP_X")]), ("LIB2", "Other", [])], mp)
    r = st.trace_block(_ref(), ctx)
    assert r.source and [s[0] for s in r.steps] == [6]
    assert r.steps[0][1] == st.STEP_NAMES[6]
    # library olmayan başka proje: adım 5
    ctx2 = st.build_context("P1", "P1/ombstx/offline/0000000a", _rows(pd="P2", files=[("STL", "PUMP_X")]), [], mp)
    assert [s[0] for s in st.trace_block(_ref(), ctx2).steps] == [5]


def test_origin_of_and_counts_use_protected():
    bf = sb.BlockFolder(path=None)
    h1, h2 = _h("ZZZZ", "A", num=1), _h("ZZZZ", "B", num=2)
    bf.blocks = [h1, h2]
    bf.protected = {("FB", 1)}
    assert sb.origin_of(bf, h1) == sb.origin_class(h1, True)
    c = sb.origin_counts(bf)
    assert sum(c.values()) == 2 and set(c) <= set(sb.ORIGIN_CLASSES)


def test_status_summary():
    assert st.status_summary(["a", "a"]) == "a"
    assert st.status_summary(["a", "b", "a"]) == "a (2) · b (1)"
