"""HW Config PC station uygulamaları (WinCC Appl. / Ref. / Process Historian) -> istasyon ve lisans sayımı.

Gerçek projede görülen yapı: tek OS projesi (SETTINGS.OM ProjectType=1, single-user), ES PC'de 'WinCC Appl.', 8+ OS PC'de
'WinCC Appl. Ref.' (aynı projeyi çalıştıran ek single station), ayrı PC'de 'Process Historian'.
"""
from types import SimpleNamespace as N

from pcs7_analyzer._dbfwriter import NP_OBJ_PCSTATION, write_netpro_project
from pcs7_analyzer.parsers.netpro import read_netpro
from pcs7_analyzer.readiness import pc_station_evidence, station_counts, station_counts_text
from pcs7_analyzer.source import open_source

APPL, REF, PH = 17895435, 17895442, 17895449


def _pc(name, *apps):
    return {"name": name, "type": NP_OBJ_PCSTATION, "apps": list(apps)}


def test_read_netpro_pc_apps(tmp_path):
    write_netpro_project(tmp_path / "Os", [_pc("ES01", APPL), _pc("OS01", REF), _pc("OS02", REF), _pc("PH_PC1", PH),
                                           _pc("PC_X")], project_name="Os")
    with open_source(tmp_path) as src:
        n = read_netpro(src)
    apps = {p.name: p.apps for p in n.pc_stations}
    assert apps == {"ES01": ["wincc"], "OS01": ["wincc_ref"], "OS02": ["wincc_ref"], "PH_PC1": ["ph"], "PC_X": []}
    assert pc_station_evidence(n) == {"es": ["ES01"], "os": ["OS01", "OS02"], "ph": ["PH_PC1"]}
    assert n.project_names == ["Os"]


def _np(**pcs):
    return N(pc_stations=[N(name=k, apps=v) for k, v in pcs.items()])


def test_single_station_count_from_ref_pcs():
    ev = pc_station_evidence(_np(ES01=["wincc"], ES02=["wincc"], OS01=["wincc_ref"], OS02=["wincc_ref"],
                                 OS03=["wincc_ref"], PH_PC1=["ph"]))
    c = station_counts({"single": 1}, h_system=True, es_present=True, pcs=ev)
    assert (c["es"], c["single"], c["ph"], c["h_os_pc"]) == (2, 3, 1, 3)
    assert station_counts_text(c) == "ES 2 · Single 3 · Process Historian 1"


def test_server_project_not_overridden_by_pc_count():
    """Server / client projesi varsa PC sayısı Single'a yazılmaz (Ref. = standby olabilir)."""
    ev = pc_station_evidence(_np(OS01=["wincc"], OS02=["wincc_ref"], OSC1=["wincc_ref"]))
    c = station_counts({"server": 1, "client": 1}, h_system=False, es_present=True, pcs=ev)
    assert (c["server"], c["single"], c["client"]) == (1, 0, 1)


def test_license_counts_use_pc_evidence():
    from pcs7_analyzer.licenses import counts_from_analysis
    os_ = N(info=N(name="OS", project="Os"), role="server", license_role="single", in_es=True, role_note="",
            sfc={}, opc=[])
    an = N(os_projects=[os_], netpro=_np(ES01=["wincc"], ES02=["wincc"], **{f"OS0{i}": ["wincc_ref"] for i in range(1, 10)},
                                         PH_PC1=["ph"]),
           as_folders=[1], discovery=None, manual=None, lm_status={})
    li = counts_from_analysis(an)
    assert li.counts["os_single"] == 9 and li.counts["es"] == 2
    assert any(lbl == "PH / IS" and val.startswith("var (Process Historian PC station: PH_PC1") for lbl, val, _ in li.flags)
    assert any(t == "Process Historian" for t, _ in li.confirms)
