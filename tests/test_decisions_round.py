"""Karar turu (2026-12-15): rolü belirsiz OS + NetPro PC station kanıtı, Logic Matrix Viewer adetsiz satır, COMM_AS_AS etiketi,
OS projesi olmayan backup'ta ister hedef farkı. Sentetik veri."""
from types import SimpleNamespace as N

import pytest

import mock_customer as mc
import offer_scenarios as osc
from pcs7_analyzer import checks as K
from pcs7_analyzer import licenses, readiness
from pcs7_analyzer import isterler as ist_mod
from pcs7_analyzer.parsers.netpro import PcStation
from pcs7_analyzer.pricing import build_draft

SPEC = {s.name[:3]: s for s in mc.SCENARIOS}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("decisions")
    out = {}
    with pytest.MonkeyPatch.context() as mp:
        from pcs7_analyzer import settings
        mp.setattr(settings, "offer_template_dirs", lambda: [])
        for k in ("M05", "M11", "M16"):
            bk, _ = mc.build(root / k, SPEC[k])
            out[k] = osc.analyze(bk)
    return out


def _unsure(an):
    return [o for o in an.os_projects if readiness.ROLE_UNSURE_MARK in (o.role_note or "")]


# --- (1) rolü belirsiz OS: NetPro PC station kanıtı -------------------------------------------------------------------
def test_m11_no_spare_pc_keeps_unknown_role(built):
    an = built["M11"]
    u = _unsure(an)
    assert u and not getattr(u[0], "role_evidence", "")             # 2 client PC = 2 bilinen client projesi: kanıt yok
    lic = licenses.counts_from_analysis(an)
    assert lic.counts["os_client"] is None and any("client sayısı boş" in n.lower() for n in lic.notes)


def _with_pcs(an, extra):
    """Analysis'in kopyası yerine NetPro'ya PC station ekler; projelerin rol notu geri alınır (idempotent test)."""
    for o in _unsure(an):
        o.role_evidence = ""
    np_ = an.netpro
    base = list(np_.pc_stations)
    np_.pc_stations = base + [PcStation(project="X", name=n, type_code=0, apps=list(a)) for n, a in extra]
    return base


def test_client_pc_surplus_assigns_client_and_counts_from_netpro(built):
    an = built["M11"]
    base = _with_pcs(an, [("OSCLT03", ["client"]), ("OSCLT04", ["client"])])
    try:
        names = readiness.apply_role_evidence(an)
        assert names and all(o.role == "client" and o.role_evidence for o in an.os_projects if o.info.name in names)
        assert readiness.apply_role_evidence(an) == []                  # idempotent
        lic = licenses.counts_from_analysis(an)
        assert lic.counts["os_client"] == 4                             # NetPro client PC sayısı
        assert readiness.analysis_station_counts(an)["client"] == 4     # rapor / envanter / teklif tek kaynak
        assert any(i for i in __import__("pcs7_analyzer.confirm", fromlist=["x"]).collect(an) if "OS rolleri" in i.topic)   # kısa teyit
        qty = [p.qty for p in build_draft(an, {}).products if p.mlfb.replace(" ", "") in (osc.UPG[("V8", "os_client")], osc.UPG[("V9", "os_client")])]
        assert qty and set(qty) == {4}                                    # kademeli yol (V8 + V9 paketi): adet = NetPro client PC sayısı
    finally:
        an.netpro.pc_stations = base
        for o in an.os_projects:
            if getattr(o, "role_evidence", ""):
                o.role_evidence, o.role_note = "", "rol proje adından belirlenemedi, client olarak sınıflandırıldı"


def test_both_sides_surplus_is_ambiguous(built):
    an = built["M11"]
    base = _with_pcs(an, [("OSCLT03", ["client"]), ("OSCLT04", ["client"]), ("OSSRV9", ["wincc"])])
    try:
        assert readiness.apply_role_evidence(an) == []
        assert licenses.counts_from_analysis(an).counts["os_client"] is None
    finally:
        an.netpro.pc_stations = base


def test_server_pc_surplus_assigns_server():
    def osp(name, role, note=""):
        return N(info=N(name=name), role=role, in_es=True, role_note=note, role_source="", license_role="")
    an = N(os_projects=[osp("OS_SRV1", "server"), osp("OS_PLANT1", "client", readiness.ROLE_UNSURE_MARK + ", client olarak")],
           netpro=N(pc_stations=[N(name="S1", project="p", apps=["wincc"]), N(name="S2", project="p", apps=["wincc"])]))
    assert readiness.apply_role_evidence(an) == ["OS_PLANT1"]
    assert an.os_projects[1].role == "server" and "NetPro" in an.os_projects[1].role_note
    # PC kanıtı yoksa değişmez
    an2 = N(os_projects=[osp("OS_PLANT1", "client", readiness.ROLE_UNSURE_MARK)], netpro=None)
    assert readiness.apply_role_evidence(an2) == [] and an2.os_projects[0].role == "client"


# --- (2) Logic Matrix Viewer: adetsiz satır + teyit (davranış korunur) ---------------------------------------------------
def test_logic_matrix_viewer_row_is_quantityless_with_confirm(built):
    d = build_draft(built["M05"], {})
    rows = [p for p in d.products if "Logic Matrix Viewer" in p.desc]
    assert rows and all(p.qty is None for p in rows)
    assert any("Logic Matrix Viewer adedi belirlenemedi" in a for _t, a in d.confirm)


# --- (3) COMM_AS_AS etiketi ---------------------------------------------------------------------------------------------
def _folder(author):
    return N(info=N(dbf="AS01/SUBBLK.DBF", path="AS01"), as_label="AS01", custom_blocks=[],
             fb_by_name={"SEND_R": 209, "REC_R": 210}, fb_instances={}, fb_instances_eff={209: 1, 210: 1},
             fb_library={209: ("SEND_R", "x", author), 210: ("REC_R", "x", author)})


@pytest.mark.parametrize("author,label", [("DRIVER91", "SEND_R/REC_R"), ("AdvLib91", "SEND_R/REC_R"), ("COMM71", "COMM71 SEND_R/REC_R")])
def test_comm_as_as_label(author, label):
    an = N(as_folders=[_folder(author)], comm_matches=[])
    f = K.comm_as_as(K.get_check("COMM_AS_AS"), an)
    assert f and label in f[0].detail
    assert ("COMM71" in f[0].detail) == (author == "COMM71")


# --- (4) OS'siz backup + ister hedef konfigürasyonu ------------------------------------------------------------------------
ANS = {"os_mimarisi": ist_mod.CHANGE, "hedef_os_server_adet": 2, "hedef_server_redundant": True, "hedef_os_client_adet": 2}


def test_os_less_backup_target_rows_and_confirm(built):
    an = built["M16"]
    ist = osc.isterler(ANS)
    assert ist_mod.existing_counts(an)["os_client"] == 0
    topics = [t for t, _a in ist_mod.diff_items(an, ist)]
    assert "İster farkı: OS yapısı" in topics
    d = build_draft(an, {}, isterler=ist)
    full = [p for p in d.products if p.kind == "tam lisans"]
    assert full and any("OS Client" in p.reason or "OS Client" in p.desc for p in full)
    assert any("backup'ta OS projesi yok; hedef adetler yeni kurulum" in note for _t, note in d.ister_notes) or \
        any("backup'ta OS projesi yok; hedef adetler yeni kurulum" in str(x) for x in d.info_notes)


def test_os_less_backup_blank_form_unchanged(built):
    an = built["M16"]
    blank = [(p.mlfb, p.qty) for p in build_draft(an, {}).products]
    empty = [(p.mlfb, p.qty) for p in build_draft(an, {}, isterler=osc.isterler({})).products]
    assert blank == empty
    assert ist_mod.diff_items(an, osc.isterler({})) == []
