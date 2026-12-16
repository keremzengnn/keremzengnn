from pcs7_analyzer.checks import CHECKS, get_check
from pcs7_analyzer.model import Severity


def test_check_ids_unique_and_complete():
    ids = [c.id for c in CHECKS]
    assert len(ids) == len(set(ids))
    for c in CHECKS:
        assert c.title and c.manual_ref and isinstance(c.severity, Severity)


def test_consistency_is_separate_check():
    assert get_check("CONS_ES_SERVER").severity is Severity.MEDIUM   # OS PC kopyası farkında Yüksek'e çıkar
    assert get_check("HW_RELEASED")


def test_hw_cpu_props_writes_backup_values_as_info():
    from types import SimpleNamespace as NS
    from pcs7_analyzer.model import Confidence
    from pcs7_analyzer.parsers.hwtree import CpuParams
    c = get_check("HW_CPU_PROPS")

    def cpu(rack, ob32):
        p = CpuParams(cycle_monitor_ms=6000, comm_load_pct=20, local_data_total=65536, cyclic_ob={35: (12, 100, 0), 32: (9, ob32, 0)})
        return NS(project="P", station="AS01", rack=rack, slot=3, source="hOmSave7/x", cpu_params=p, dp_baud="1.5 Mbit/s", dp_subnet=7)

    f = c.func(c, NS(hw_tree=[cpu(0, 1000), cpu(1, 500)]))
    assert len(f) == 3 and all(x.confidence == Confidence.LOW for x in f)
    assert "cycle monitoring 6000 ms" in f[0].detail and "comm load %20" in f[0].detail and "OB35 100 ms" in f[0].detail
    assert "OB32" in f[1].detail and "H çiftinin" in f[1].detail
    assert f[2].detail.startswith("PROFIBUS baud: 1500 kbps (subnet 7)")
    assert c.func(c, NS(hw_tree=[])) == []
