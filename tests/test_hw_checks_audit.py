"""HW / check denetimi (B3, A7, A9, C5, C6): sentetik veri, müşteri verisi yok."""
from types import SimpleNamespace as N

from pcs7_analyzer import checks as K
from pcs7_analyzer.hw_view import tree_stations
from pcs7_analyzer.model import Confidence
from pcs7_analyzer.parsers import comm_params as C
from pcs7_analyzer.parsers.hwtree import HwNode

from test_checks_rules import an_, bf, run, st


def node(station="S1", subsys="central", role="module", mlfb="", rack=0, slot=1, family="", fw="V1.0"):
    return HwNode(project="P", station=station, station_type="S7400", subsys=subsys, address="", rack=rack, slot=slot,
                  subslot=None, objtyp=1, family=family, mlfb=mlfb, mlfb_src="catalog", fw=fw, fw_src="catalog", gsd="",
                  confidence="high", source="x", role=role)


def test_pc_station_cp_in_netpro_is_checked():
    conns = [N(station="AS01", partner_module="CP 1613", partner_station="OS01", partner_project="", source="HOMOVERB.DBF"),
             N(station="AS02", partner_module="CP 1613", partner_station="OS01", partner_project="", source="HOMOVERB.DBF"),
             N(station="AS01", partner_module="CP 1623", partner_station="OS02", partner_project="", source="HOMOVERB.DBF")]
    a = an_([st()])
    a.netpro = N(connections=conns, pc_stations=[])
    f = run("HW_UNSUPPORTED_CP", a)
    assert len(f) == 1 and f[0].scope == "OS01" and "CP 1613" in f[0].detail and f[0].confidence == Confidence.LOW
    assert "1623" not in f[0].detail                        # CP 1623 için kaynaklı kural yok: üretilmez
    a.netpro = None
    assert run("HW_UNSUPPORTED_CP", a) == []


def test_cp341_in_station_summary_and_duplicate_cpu_slot():
    nodes = [node(mlfb="6ES7 417-5HT06-0AB0", slot=3, family="CPU 417-5H"),
             node(mlfb="6ES7 417-4HT14-0AB0", slot=3, family="CPU 417-4H"),          # aynı rack / slot: artık kayıt
             node(mlfb="6ES7 417-5HT06-0AB0", rack=1, slot=3, family="CPU 417-5H"),
             node(mlfb="6ES7 341-1CH01-0AE0", slot=5, family="CP341-1C"),
             node(mlfb="6GK7 443-1EX30-0XE0", slot=6, family="CP 443-1")]
    ts = tree_stations(nodes)[0]
    assert len(ts.cpus) == 2 and len(ts.stale_cpus) == 1
    assert sorted(m for m, _, _ in ts.cps) == ["6ES7 341-1CH01-0AE0", "6GK7 443-1EX30-0XE0"]


def _m(label, db, status, partner, cp="", detail="", fb=209, name="SEND_R"):
    m = C.CommMatch(as_label=label, fb=fb, fb_name=name, db=db, role="send", id_param="ID", id=6, r_id=1, partner=partner,
                    status=status, counterpart=cp, detail=detail)
    return m


def test_comm_id_conflict_pairs_and_unpaired():
    paired = _m("AS01", 1, C.ST_OTHER_PARTNER, "OS06", "AS02 DB2 (FB210 REC_R, ID 0x6)",
                "partner: OS06; muhtemel hedef AS02, NetPro'daki AS01 -> AS02 Local ID: 0x9")
    plain = _m("AS03", 5, C.ST_OTHER_PARTNER, "OS06")
    a = N(comm_matches=[paired, plain], as_folders=[bf("AS01"), bf("AS03")], netpro=object(), target="V10.0SP2", stations=[])
    f = K.comm_id_conflict(K.get_check("COMM_ID_CONFLICT"), a)
    hi = [x for x in f if x.scope == "AS01"][0]
    lo = [x for x in f if x.scope == "AS03"][0]
    assert hi.severity == K.H and "0x9" in hi.detail and "AS02" in hi.detail
    assert lo.severity == K.M and lo.confidence == Confidence.LOW and lo.confirm_action


def test_match_finds_r_id_counterpart_via_netpro(tmp_path):
    from _comm_fixture import build_as
    a = build_as(tmp_path / "a", instances=[(12, "send_r", 6, 1)])
    b = build_as(tmp_path / "b", instances=[(22, "rec_r", 6, 1)])
    inst = {"ASA": C.read_comm_params(a, as_label="ASA"), "ASB": C.read_comm_params(b, as_label="ASB")}
    cn = lambda st, i, pm: N(station=st, local_id=i, partner_module=pm, partner_station=pm, partner_project="")  # noqa: E731
    np_ = N(pc_stations=[N(name="OS06")], connections=[cn("ASA", 6, "OS06"), cn("ASA", 9, "ASB"), cn("ASB", 6, "OS06"), cn("ASB", 9, "ASA")])
    rows = {r.as_label: r for r in C.match_with_netpro(inst, np_)}
    assert rows["ASA"].status == C.ST_OTHER_PARTNER and rows["ASA"].counterpart.startswith("ASB DB22")
    assert "Local ID: 0x9" in rows["ASA"].detail
    np2 = N(pc_stations=[N(name="OS06")], connections=[cn("ASA", 6, "OS06")])           # AS-AS bağlantısı yok: eşleşme kurulmaz
    assert not C.match_with_netpro(inst, np2)[0].counterpart


def test_apl_v8_severity_follows_multi_as_rule(monkeypatch):
    a = an_([st()], [bf("AS01", libraries={"APL": {"AdvLib81": 3}})])
    base = run("LIB_APL_V8", a)
    assert base and base[0].severity == K.L
    hi = K.Finding if False else None
    fake = [N(confidence=Confidence.HIGH, severity=K.H)]
    monkeypatch.setattr(K, "lib_apl_multi_as", lambda c, an: fake)
    assert run("LIB_APL_V8", a)[0].severity == K.H
