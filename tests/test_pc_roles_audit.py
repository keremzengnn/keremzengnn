"""PC station rolleri yapı kanıtından: 'WinCC Appl.' altında OS nesnesi (HRELATI RELID 86 -> TOBJTYP 17895425) = server / single,
OS nesnesi yok = ES; ad (ES / ENG) yalnız yapı kanıtı okunamayınca geri dönüş. Uydurma adlarla."""
from types import SimpleNamespace as N

from pcs7_analyzer._dbfwriter import NP_OBJ_PCSTATION, write_netpro_project
from pcs7_analyzer.parsers.netpro import read_netpro
from pcs7_analyzer.readiness import pc_station_evidence, station_counts, station_counts_text
from pcs7_analyzer.source import open_source

APPL, REF, PH = 17895435, 17895442, 17895449


def _pc(name, *apps, os_obj=False):
    return {"name": name, "type": NP_OBJ_PCSTATION, "apps": list(apps), "os_obj": os_obj}


def _read(tmp_path, stations):
    write_netpro_project(tmp_path / "Pr", stations, project_name="Pr")
    with open_source(tmp_path) as src:
        return read_netpro(src)


def _structure(with_os_obj=True):
    return ([_pc("ENG_PCA", APPL, os_obj=with_os_obj), _pc("ES_PCB", APPL)]
            + [_pc(f"PCC{i:02d}", REF) for i in range(1, 10)] + [_pc("PCPH", PH)])


def test_os_object_makes_server_not_es(tmp_path):
    n = _read(tmp_path, _structure())
    ev = pc_station_evidence(n)
    assert ev["es"] == ["ES_PCB"] and ev["master"] == ["ENG_PCA"] and ev.master_os == ["ENG_PCA"]
    assert ev["ph"] == ["PCPH"] and len(ev.ref) == 9
    c = station_counts({"single": 1}, h_system=False, es_present=True, pcs=ev)
    assert (c["es"], c["server"], c["single"], c["ph"], c["client"]) == (1, 1, 9, 1, 0)
    assert station_counts_text(c) == "ES 1 · Server 1 · Single 9 · Process Historian 1"


def test_no_os_relation_readable_falls_back_to_name_rule(tmp_path):
    """Projede hiçbir 'WinCC Appl.' için OS ilişkisi okunamıyorsa tahmin yok: ad kuralı (eski davranış)."""
    n = _read(tmp_path, _structure(with_os_obj=False))
    ev = pc_station_evidence(n)
    assert ev["es"] == ["ENG_PCA", "ES_PCB"] and not ev["master"] and not ev.master_os


def test_without_refs_single_pc_count_unchanged():
    ev = pc_station_evidence(N(pc_stations=[N(name="X1", apps=["wincc"], project="P", os_obj=True)]))
    c = station_counts({"single": 1}, h_system=False, es_present=False, pcs=ev)
    assert (c["server"], c["single"]) == (0, 1)


def test_license_counts(tmp_path):
    from pcs7_analyzer.licenses import counts_from_analysis
    n = _read(tmp_path, _structure())
    os_ = N(info=N(name="OSP", project="Pr"), role="server", license_role="single", in_es=True, role_note="", sfc={}, opc=[])
    an = N(os_projects=[os_], netpro=n, as_folders=[1], discovery=None, manual=None, lm_status={}, stations=[])
    li = counts_from_analysis(an)
    assert (li.counts["es"], li.counts["os_server"], li.counts["os_single"]) == (1, 1, 9)


def test_wincc_appl_without_os_object_and_neutral_name_is_not_es(tmp_path):
    """OS nesnesi olmayan 'WinCC Appl.' tek başına ES kanıtı değil (redundant ortak PC'si olabilir): ad kuralı belirler."""
    n = _read(tmp_path, [_pc("SRVA", APPL), _pc("SRVB", APPL, os_obj=True)])
    ev = pc_station_evidence(n)
    assert ev["es"] == [] and sorted(ev["master"]) == ["SRVA", "SRVB"]
