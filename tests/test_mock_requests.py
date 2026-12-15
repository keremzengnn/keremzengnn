"""Mock müşteri istekleri (tests/mock_requests.py): form program içinden yazılır / okunur, teklif ve teyit maddeleri beklentiyle aynı."""
import pytest

import mock_customer as mc
import mock_requests as mr
import offer_scenarios as osc
from pcs7_analyzer import isterler as ist_mod


@pytest.fixture(scope="module")
def analyses(tmp_path_factory):
    root = tmp_path_factory.mktemp("mockreq")
    out = {}
    with pytest.MonkeyPatch.context() as mp:
        from pcs7_analyzer import settings
        mp.setattr(settings, "offer_template_dirs", lambda: [])
        for s in (x for x in mc.SCENARIOS if not x.pcs):
            bk, _ = mc.build(root / s.name, s)
            an = osc.analyze(bk)
            out[s.name] = (s, an, osc.tool_items(an, osc.UPGRADE_ONLY))
    return out


def _items(an, ist):
    from pcs7_analyzer.pricing import build_draft
    d = build_draft(an, {}, isterler=ist)
    return [(p.mlfb.replace(" ", ""), p.qty) for p in d.products if p.mlfb]


def test_catalog_shape():
    scen = [s for s in mc.SCENARIOS if not s.pcs]         # elle PC yapılı senaryolar istek katalog dışı
    assert len(mr.REQUESTS) >= 5 * len(scen)
    assert {r.kind for r in mr.REQUESTS} == set(mr.KINDS)
    assert len({r.name for r in mr.REQUESTS}) == len(mr.REQUESTS)
    assert {r.scenario for r in mr.REQUESTS} == {s.name for s in scen}
    assert "bos_form" in mr.summary_md()


@pytest.mark.parametrize("req", mr.REQUESTS, ids=[r.name for r in mr.REQUESTS])
def test_request(req, analyses, tmp_path):
    spec, an, blank = analyses[req.scenario]
    form = ist_mod.write_form(tmp_path / "form.xlsx", req.answers)       # program içinden; repoya xlsx girmez
    ist = ist_mod.read_form(form)
    assert not [w for w in ist.warnings if "yok sayıldı" not in w], ist.warnings
    for k, v in req.answers.items():                                     # yazma -> okuma gidiş dönüş
        if k in ("os_mimarisi", "hedef_os_client_adet") and ist.get(k) is None and req.warn_has:
            continue
        assert ist.get(k) == v, (k, v, ist.get(k))
    if not req.answers:
        assert ist.is_empty
    for w in req.warn_has:
        assert any(w in x for x in ist.warnings), ist.warnings
    got = _items(an, ist)
    if req.same_as_blank:
        assert got == blank
    exp = mr.expected_offer(req, spec)
    if exp is not None:
        r = osc.compare(got, exp)
        known = set(osc.UPG.values()) | set(osc.FULL.values()) | set(osc.PO.values())
        # feature'a bağlı add-on satırları (Logic Matrix, Modbus, SFC ... adet None) osc kuralında yok: yalnız bilinen aileler kıyaslanır
        diffs = [d for d in r["farklar"] if not (d[0] == "fazla" and d[1] not in known)]
        assert not diffs, diffs
    topics = [t for t, _a in ist_mod.diff_items(an, ist)]
    for t in req.teyit_has:
        assert f"İster farkı: {t}" in topics, (t, topics)
    for t in req.teyit_not:
        assert f"İster farkı: {t}" not in topics, (t, topics)
    if req.plan:
        cur = mr.current_counts(spec)
        plan = {k: (c, t) for k, _lab, c, t in ist_mod.target_plan(an, ist)}
        for k, t in req.plan.items():
            assert plan.get(k) == (cur[k], t), (k, plan)
