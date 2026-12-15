"""AS-AS haberleşme entegrasyonu: analiz aşaması, COMM_* check'leri, rapor / Excel tabloları, know-how, min PO (sentetik veri)."""
from types import SimpleNamespace as N

from _comm_fixture import build_as

from pcs7_analyzer import checks as K
from pcs7_analyzer import report as R
from pcs7_analyzer.analyze import Analysis, BlockFolderResult, _analyze_comm
from pcs7_analyzer.fmt import fmt_mb
from pcs7_analyzer.parsers import comm_params as C
from pcs7_analyzer.parsers.comm_params import CommMatch


def _m(label, db, status, partner="X", fb=209, name="SEND_R", id_=6, rid=1, role="send", cp=""):
    return CommMatch(as_label=label, fb=fb, fb_name=name, db=db, role=role, id_param="ID", id=id_, r_id=rid,
                     partner=partner, status=status, counterpart=cp)


def _b(label, **kw):
    d = dict(info=N(dbf=f"{label}/SUBBLK.DBF", path=label), as_label=label, as_kind="proses", counts={"FB": 3},
             custom_blocks=[], fb_by_name={}, standard_blocks=[], sfb_instances={}, fb_instances={}, fb_instances_eff={},
             protected=[], multi_instances={}, fb_library={}, fc_callers={}, callers_stale=False, features=[],
             code_bytes=1_970_000, data_bytes=740_000, block_names=[])
    d.update(kw)
    return N(**d)


def _an(matches, folders, **kw):
    return N(comm_matches=matches, as_folders=folders, tcon_pars={}, netpro=object(), target="V10.0SP2", stations=[], **kw)


def test_new_checks_have_actions():
    for cid in ("COMM_ID_CONFLICT", "COMM_PEER_MISMATCH", "COMM_PEER_UNREAD"):
        assert K.action_for(cid)[0] and K.get_check(cid)


def test_id_conflict_is_high_and_mismatch_is_medium():
    m1 = _m("AS01", 3832, C.ST_OTHER_PARTNER, "OS06", cp="AS02 DB1 (FB210 REC_R, ID 0x6)")
    m1.detail = "partner: OS06; muhtemel hedef AS02, NetPro'daki AS01 -> AS02 Local ID: 0x9"
    an = _an([m1, _m("AS01", 3830, C.ST_OTHER_PARTNER, "OS06", fb=210, name="REC_R", cp="AS02 DB2 (FB209 SEND_R, ID 0x6)"),
              _m("AS02", 5, C.ST_NO_PEER, "AS03"), _m("AS02", 6, C.ST_OK, "AS03")], [_b("AS01"), _b("AS02")])
    f = K.comm_id_conflict(K.get_check("COMM_ID_CONFLICT"), an)
    assert len(f) == 1 and f[0].severity == K.H and f[0].scope == "AS01"
    assert "ID 0x6" in f[0].detail and "OS06" in f[0].detail and "SEND_R DB3832" in f[0].detail
    g = K.comm_peer_mismatch(K.get_check("COMM_PEER_MISMATCH"), an)
    assert len(g) == 1 and g[0].severity == K.M and "AS03" in g[0].detail          # tutarlı satır bulgu değil


def test_peer_unread_is_confirm_item():
    an = _an([_m("AS01", 1, C.ST_PEER_UNREAD, "AS09")], [_b("AS01")])
    f = K.comm_peer_unread(K.get_check("COMM_PEER_UNREAD"), an)
    assert len(f) == 1 and f[0].confirm_action and f[0].confidence.value == "low"
    assert K.comm_id_conflict(K.get_check("COMM_ID_CONFLICT"), _an([], [])) == []


def test_unknown_partner_is_confirm_not_conflict_and_no_question_mark():
    """Partner adı NetPro'da yoksa COMM_ID_CONFLICT (Yüksek) değil, COMM_PEER_UNREAD teyit maddesi; metinde '?' yok."""
    an = _an([_m("AS01", 7, C.ST_PARTNER_UNKNOWN, ""), _m("AS01", 8, C.ST_NO_CONN, "")], [_b("AS01")])
    assert K.comm_id_conflict(K.get_check("COMM_ID_CONFLICT"), an) == []
    f = K.comm_peer_unread(K.get_check("COMM_PEER_UNREAD"), an)
    assert len(f) == 1 and f[0].confidence.value == "low" and f[0].confirm_action
    assert "partner adı yok" in f[0].detail and "?" not in f[0].detail
    g = K.comm_peer_mismatch(K.get_check("COMM_PEER_MISMATCH"), an)
    assert len(g) == 1 and "?" not in g[0].detail and g[0].detail.startswith("AS01: ")


def test_comm_std_drops_no_data_sentence_when_matched():
    b = _b("AS01", fb_by_name={"SEND_R": 209}, fb_instances_eff={209: 3})
    c = K.get_check("COMM_STD")
    old = K.comm_std(c, N(as_folders=[b], netpro=object(), comm_matches=[], tcon_pars={}))
    assert "VERİ YOK" in old[0].detail
    new = K.comm_std(c, _an([_m("AS01", 1, C.ST_OK), _m("AS01", 2, C.ST_NO_PEER)], [b]))
    assert "VERİ YOK" not in new[0].detail and "okunmadı" not in new[0].detail
    assert "SEND_R (FB209, 3 inst.)" in new[0].detail and "2 bağlantı, 1 tutarlı" in new[0].detail


def test_comm_as_as_dropped_when_all_matched():
    cb = N(number=1, name="SEND_R_X", kind="FB", instances=1)
    b = _b("AS01", custom_blocks=[cb], fb_by_name={"SEND_R_X": 1})
    c = K.get_check("COMM_AS_AS")
    assert len(K.comm_as_as(c, _an([], [b]))) == 1                       # eşleşme yok: teyit maddesi
    m = _m("AS01", 1, C.ST_OK, fb=1)
    assert K.comm_as_as(c, _an([m], [b])) == []                          # tüm AS-AS block'ları eşleşti


def test_know_how_text_and_changed_library_call(monkeypatch):
    c = K.get_check("BLK_KNOW_HOW")
    changes = [{"name": "CntOhSc", "interface_change": "yes"}]
    monkeypatch.setattr(K, "_block_changes", lambda an: changes)
    b = _b("AS01", protected=["FB900"], multi_instances={"FB7": ["FB900"]}, fb_library={7: ("OtherFb", "APL", "AdvLib91")})
    f = K.blk_know_how(c, N(as_folders=[b], target="V10.0SP2"))
    assert "interface'i değişen library block'u yok" in f[0].detail and f[0].confirm_action      # FC çağrıları referans verisi yok
    assert "teyit edilmeli" not in f[0].detail
    b2 = _b("AS01", protected=["FB900"], multi_instances={"FB7": ["FB900"]}, fb_library={7: ("CntOhSc", "APL", "AdvLib91")})
    f2 = K.blk_know_how(c, N(as_folders=[b2], target="V10.0SP2"))
    assert f2[0].confidence.value == "high" and "FB900 -> CntOhSc" in f2[0].detail


def test_min_po_mentions_program_size():
    st = N(name="AS01", cpus=[("6ES7 414-5HM06-0AB0", "", "")])
    an = N(stations=[st], as_folders=[_b("AS01", code_bytes=1_970_000, data_bytes=740_000)])
    f = K.as_min_po_memory(K.get_check("AS_MIN_PO_MEMORY"), an)
    assert "kod 2,0 MB / veri 0,7 MB" in f[0].detail and "kod 2,0 MB / veri 0,7 MB" in f[0].confirm_action


def test_fmt_mb():
    assert fmt_mb(1_970_000) == "2,0 MB" and fmt_mb(744_424) == "0,7 MB" and fmt_mb(0) == "0 MB" and fmt_mb(37_586) == "0,04 MB"


def test_analyze_comm_stage_and_tables(tmp_path):
    a = build_as(tmp_path / "A" / "ombstx" / "offline" / "00000001", instances=[(12, "send_r", 6, 1)])
    b = build_as(tmp_path / "B" / "ombstx" / "offline" / "00000001", instances=[(22, "rec_r", 6, 1)])

    class Src:
        def materialize(self, rel):
            return tmp_path / rel

    def folder(label, dbf):
        rel = str(dbf.relative_to(tmp_path)).replace("\\", "/")
        info = N(dbf=rel, dbt=rel[:-1] + "T", path=rel.rsplit("/", 1)[0], is_library=False)
        return BlockFolderResult(info=info, as_label=label, mapping="-", mapping_confidence="low", counts={"FB": 5},
                                 as_kind="proses")

    an = Analysis(source="t", target="V10.0SP2", tool_version="0", created="", discovery=N())
    an.block_folders = [folder("ASA", a), folder("ASB", b)]
    conn = lambda st, lid, pm: N(station=st, local_id=lid, partner_module=pm, partner_station="CP", partner_project="")  # noqa: E731
    an.netpro = N(pc_stations=[N(name="OS06")], connections=[conn("ASA", 6, "ASB"), conn("ASB", 6, "OS06")])
    an.blockmap = None
    _analyze_comm(Src(), None, an, lambda m: None)
    assert not an.unknown.entries
    st = {(m.as_label, m.db): m.status for m in an.comm_matches}
    assert st[("ASA", 12)] == C.ST_PEER_ID_OTHER                                  # ASA ID 6 -> ASB; ASB ID 6 -> OS06
    assert st[("ASB", 22)] == C.ST_OTHER_PARTNER
    assert all(i.params == {} and not i.source.startswith("/") for v in an.comm_instances.values() for i in v)
    assert R.comm_rows(an) and R.COMM_HEADERS[0] == "AS"
