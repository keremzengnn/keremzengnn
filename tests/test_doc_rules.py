"""Belgelerden çıkan kurallar: Licenses V10.0 [7], Released Modules V9.1 [8], FAQ 38855207 [9], Software update [1]
(sentetik Analysis taklidi; müşteri verisi yok)."""
import csv
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from pcs7_analyzer import licenses, released_extract
from pcs7_analyzer.checks import ACTIONS, CHECKS, NotChecked, get_check
from pcs7_analyzer.model import Confidence, Severity
from pcs7_analyzer.released_modules import MatchStatus, ReleasedModules

DATA = Path(__file__).resolve().parent.parent / "pcs7_analyzer" / "data"
IDS = ["OS_LIMITS", "LIC_ARCHIVE_TAGS", "LIC_PDM_TAGS", "AS_MIN_PO_MEMORY", "HW_CPU_PROPS", "LIB_APL_BASIS_PAIR",
       "HW_RELEASED_DROPPED", "OS_LANGUAGE"]


def run(cid, an):
    c = get_check(cid)
    return c.func(c, an)


def st(name="AS01", inv=None, cpus=(), pdm=None, project="P1"):
    return NS(name=name, source="x.cfg", project=project, inventory=Counter(inv or {}), cpus=list(cpus), pdm_used=pdm,
              station_text="", gsd=Counter())


def osp(name, role, path=None, note="", in_es=True):
    p = path if path is not None else f"{name}/wincproj/{name}"
    return NS(role=role, role_note=note, in_es=in_es, info=NS(name=name, path=p, is_library=False, project="P1"))


def bf(label="AS01", libs=None, features=(), **kw):
    d = dict(as_label=label, info=NS(project="P1", dbf="ombstx/offline/0001/SUBBLK.DBF"), counts={"FB": 1},
             features=list(features), libraries=libs or {})
    d.update(kw)
    return NS(**d)


def an_(**kw):
    d = dict(stations=[], as_folders=[], os_projects=[], hw_matches=[], released_list="released.csv", po=None, manual=None)
    d.update(kw)
    return NS(**d)


def test_registered_with_manual_ref_and_action():
    ids = {c.id for c in CHECKS}
    assert set(IDS) <= ids and len(ids) == len(CHECKS)
    for i in IDS:
        assert ACTIONS[i][0] and ACTIONS[i][1]
        assert get_check(i).manual_ref != "-"
    assert "Licenses and configuration limits V10.0" in get_check("OS_LIMITS").manual_ref


def test_empty_analysis_no_crash():
    for i in IDS:
        try:
            assert run(i, an_()) == []
        except NotChecked:
            pass


# ---- OS limitleri (Licenses V10.0, 7.3)
def test_os_limits_po_servers_clients():
    po = NS(os_po_by_project={"SRV1/wincproj/SRV1": (12001, 0), "SRV2/wincproj/SRV2": (12000, 0),
                              "SS/wincproj/SS": (8501, 0)}, as_po_by_project={"P1/meldeom/MELDOM.DBF": 2601})
    oss = [osp("SRV1", "server"), osp("SRV2", "server"), osp("SS", "single")]
    f = run("OS_LIMITS", an_(os_projects=oss, po=po))
    txt = " ".join(x.detail for x in f)
    assert "SRV1" in txt and "en fazla 12" in txt
    assert not any("SRV2" in x.detail for x in f)                      # tam sınır aşılmaz
    assert any("SS" in x.detail and "single" in x.detail for x in f)
    asf = [x for x in f if "AS RT PO" in x.detail]
    assert asf and asf[0].confidence == Confidence.LOW and asf[0].confirm_action
    assert all(x.confidence == Confidence.HIGH for x in f if "AS RT PO" not in x.detail)


def test_os_limits_counts_and_low_confidence_when_role_uncertain():
    many = [osp(f"S{i}", "server") for i in range(19)] + [osp(f"C{i}", "client") for i in range(41)]
    f = run("OS_LIMITS", an_(os_projects=many))
    assert any(x.detail.startswith("19 OS server") for x in f) and any(x.detail.startswith("41 OS client") for x in f)
    assert all(x.confidence == Confidence.HIGH for x in f)
    many[0] = osp("S0", "server", note="rol adından")
    assert all(x.confidence == Confidence.LOW for x in run("OS_LIMITS", an_(os_projects=many)))
    assert run("OS_LIMITS", an_(os_projects=[osp("S", "server")])) == []


def test_os_limits_ignores_library_and_reference():
    oss = [osp(f"R{i}", "reference") for i in range(30)] + [osp(f"L{i}", "library") for i in range(30)]
    assert run("OS_LIMITS", an_(os_projects=oss)) == []


# ---- archive tag / dil / bellek: backup'tan okunamayan kurallar teyit maddesidir (LOW + confirm)
def test_unreadable_rules_are_low_confirm_findings():
    f = run("LIC_ARCHIVE_TAGS", an_(os_projects=[osp("SRV1", "server")]))
    assert f[0].confidence == Confidence.LOW and "80.000" in f[0].confirm_action
    assert run("LIC_ARCHIVE_TAGS", an_()) == []
    f = run("OS_LANGUAGE", an_(os_projects=[osp("SRV1", "server")]))
    assert f[0].confidence == Confidence.LOW and "hardlock" in f[0].detail
    assert "?" not in f[0].confirm_action


def test_min_po_memory_only_with_h_cpu():
    assert run("AS_MIN_PO_MEMORY", an_(stations=[st(cpus=[("6ES7 414-3EM05-0AB0", "V5.1", "CPU")])])) == []
    f = run("AS_MIN_PO_MEMORY", an_(stations=[st(cpus=[("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410")])]))
    assert f and f[0].confidence == Confidence.LOW and "1.626" in f[0].detail


def test_min_po_table_matches_faq_and_helper():
    rows = list(csv.DictReader((DATA / "min_po_by_memory.csv").open(encoding="utf-8")))
    assert len(rows) == 256 and {r["cpu_family"] for r in rows} == {"414-5H", "416-5H", "417-5H/410-5H"}
    # FAQ 38855207 tablosundan noktasal örnekler (birebir)
    assert licenses.min_po_for_memory(1, 1) == 90
    assert licenses.min_po_for_memory(4, 4) == 397
    assert licenses.min_po_for_memory(10, 10) == 1011
    assert licenses.min_po_for_memory(16, 1) == 858
    assert licenses.min_po_for_memory(1, 16) == 858
    assert licenses.min_po_for_memory(16, 16) == 1626
    assert licenses.min_po_for_memory(17, 1) is None and licenses.min_po_for_memory(0, 0) is None
    t = {(int(r["code_mb"]), int(r["data_mb"])): int(r["min_po"]) for r in rows}
    assert all(t[(a, b)] == t[(b, a)] for a in range(1, 17) for b in range(1, 17))      # tablo simetrik
    assert all(t[(a, b)] < t[(a + 1, b)] for a in range(1, 16) for b in range(1, 17))   # bellek arttıkça min PO artar


# ---- PDM tag (Licenses V10.0, 5.9 / 5.11)
def test_pdm_tags():
    assert run("LIC_PDM_TAGS", an_(stations=[st(pdm=False)])) == []
    f = run("LIC_PDM_TAGS", an_(stations=[st(pdm=True, inv={("6GK1 411-5AB00", ""): 2})]))
    assert len(f) == 1 and "PDM TAG" in f[0].detail and "4 cihaz" in f[0].detail and "20 TAG" in f[0].detail
    assert f[0].confidence == Confidence.HIGH and f[0].confirm_action


# ---- CPU properties (Software update 9.3.3) / APL-Basis (8.7)
def test_cpu_props_only_with_library_blocks():
    assert run("HW_CPU_PROPS", an_(as_folders=[bf(features=[])])) == []
    # bulgu üretmez (teyit / risk tablosuna girmez); bilgi adımı yol haritasında
    assert run("HW_CPU_PROPS", an_(as_folders=[bf(features=["APL"]), bf("AS02", features=["Basis"])])) == []


def test_apl_basis_pair():
    apl_only = bf(libs={"APL": {"AdvLib91": 5}})
    f = run("LIB_APL_BASIS_PAIR", an_(as_folders=[apl_only]))
    assert len(f) == 1 and "Basis Library block'u yok" in f[0].detail
    mism = bf("AS02", libs={"APL": {"AdvLib91": 5}, "Basis Library": {"DRIVER81": 3}})
    assert len(run("LIB_APL_BASIS_PAIR", an_(as_folders=[mism]))) == 1
    ok = bf("AS03", libs={"APL": {"AdvLib91": 5}, "Basis Library": {"DRIVER91": 3}})
    assert run("LIB_APL_BASIS_PAIR", an_(as_folders=[ok])) == []
    assert run("LIB_APL_BASIS_PAIR", an_(as_folders=[bf("AS04", libs={"Basis Library": {"DRIVER91": 3}})])) == []


# ---- Released Modules geçmişi (V9.1 -> V10.0 SP2)
def _released(tmp_path):
    p = tmp_path / "released_modules_V10.0SP2.csv"
    p.write_text("mlfb,fw,status,note\n6ES7 410-5HX08-0AB0,V8.2.x,listed,x\n", encoding="utf-8")
    return str(p)


def test_released_dropped_flags_v91_only_modules(tmp_path):
    nf = MatchStatus.NOT_FOUND.value
    m_drop = NS(kind="modül", status=nf, order="6ES7 654-0UE23-0XX1", fw="", count=1, stations=["PC1"])   # V9.1'de var, V10'da yok
    m_never = NS(kind="modül", status=nf, order="6ES7 999-9XX99-9XX9", fw="", count=1, stations=["PC1"])  # hiçbir listede yok
    m_ok = NS(kind="modül", status=MatchStatus.LISTED.value, order="6ES7 410-5HX08-0AB0", fw="V8.2", count=1, stations=["AS01"])
    a = an_(stations=[st()], hw_matches=[m_drop, m_never, m_ok], released_list=_released(tmp_path))
    f = run("HW_RELEASED_DROPPED", a)
    assert len(f) == 1 and "654-0UE23-0XX1" in f[0].detail and "999" not in f[0].detail
    assert any("[8]" in s for s in f[0].sources)
    with pytest.raises(NotChecked):
        run("HW_RELEASED_DROPPED", an_())


def test_released_dropped_severity_follows_hw_class(tmp_path):
    """HW_RELEASED ile aynı etki kuralı: yalnız saha arayüzü (CFU) düştüyse Düşük; AS donanımı (I/O) varsa check etkisi (Orta)."""
    nf = MatchStatus.NOT_FOUND.value
    cfu = NS(kind="modül", status=nf, order="6ES7 655-5PX11-0XX0", fw="V1.2", count=2, stations=["AS01"])
    io = NS(kind="modül", status=nf, order="6ES7 654-0UE23-0XX1", fw="", count=1, stations=["AS01"])
    only_cfu = run("HW_RELEASED_DROPPED", an_(stations=[st()], hw_matches=[cfu], released_list=_released(tmp_path)))
    assert len(only_cfu) == 1 and only_cfu[0].severity is Severity.LOW
    both = run("HW_RELEASED_DROPPED", an_(stations=[st()], hw_matches=[cfu, io], released_list=_released(tmp_path)))
    assert both[0].severity is get_check("HW_RELEASED_DROPPED").severity


def test_released_v91_csv_is_reproducible_and_complete_enough():
    rows = list(csv.DictReader((DATA / "released_modules_V9.1.csv").open(encoding="utf-8")))
    assert 600 < len(rows) < 800
    rm = ReleasedModules.load(DATA / "released_modules_V9.1.csv")
    # IM 153-4 PN HF: FW V4.x şartı (Released Modules V9.1, 3.1); CP 443-5 Extended FW'li satırlar
    assert rm.match("6ES7 153-4BA00-0XB0", "V4.2").status == MatchStatus.LISTED
    assert rm.match("6ES7 153-4BA00-0XB0", "V3.0").status == MatchStatus.LISTED_FW_DIFFERS
    assert rm.match("6GK7 443-5DX04-0XE0", "V6.1").status == MatchStatus.LISTED
    assert rm.match("6GK7 443-5DX04-0XE0", "V5.0").status == MatchStatus.LISTED_FW_DIFFERS
    assert rm.match("6ES7 654-0UE23-0XX1", "").status == MatchStatus.LISTED
    v10 = ReleasedModules.load(DATA / "released_modules_V10.0SP2.csv")
    assert v10.match("6ES7 153-4BA00-0XB0", "V4.1").status == MatchStatus.LISTED          # V10'da da var: ayrı kural gerekmez
    assert v10.match("6GK7 443-5DX05-0XE0", "V7.1").status == MatchStatus.LISTED
    assert v10.match("6ES7 654-0UE23-0XX1", "").status == MatchStatus.NOT_FOUND            # AS RTX: V10'da yok


LAYOUT = """\
5.1               AI
Product name            Article no.                              Brief description
CP 443-5 Extended   6GK7 443-5DX03-0XE0   PROFIBUS CP: DP master;                          05/
                    V4.0                  with sync/freeze
                                          S7 functions                                     05
CP 443-5 Extended   6GK7 443-5DX04-0XE0   PROFIBUS CP: DP master;
                    V6.x                  CiR
5.2               DI
DI 16               6ES7 131-4BD01-0AA0   DI 16
"""


def test_layout_extractor():
    rows = released_extract.extract_rows_layout(LAYOUT)
    got = {(r["mlfb"], r["fw"], r["note"]) for r in rows}
    assert got == {("6GK7 443-5DX03-0XE0", "V4.0", "5.1 AI"), ("6GK7 443-5DX04-0XE0", "V6.x", "5.1 AI"),
                   ("6ES7 131-4BD01-0AA0", "", "5.2 DI")}
    assert all(r["status"] == "listed" for r in rows)


def test_v91_csv_matches_extractor_on_source_text_if_available():
    src = Path("/tmp/claude-0/s/422670896976/scratchpad/pdf/dd62276c-S7pcshwb.txt")
    if not src.exists():
        pytest.skip("kaynak metin yok")
    rows = released_extract.extract_rows_layout(src.read_text(encoding="utf-8"))
    cur = list(csv.DictReader((DATA / "released_modules_V9.1.csv").open(encoding="utf-8")))
    assert [(r["mlfb"], r["fw"], r["note"]) for r in rows] == [(r["mlfb"], r["fw"], r["note"]) for r in cur]


def test_references_include_new_docs():
    from pcs7_analyzer.report import REFERENCES
    nos = [r[0] for r in REFERENCES]
    assert {"[7]", "[8]", "[9]"} <= set(nos) and len(nos) == len(set(nos))
