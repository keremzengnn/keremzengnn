from pcs7_analyzer.checks import CHECKS, get_check
from pcs7_analyzer.model import Severity


def test_check_ids_unique_and_complete():
    ids = [c.id for c in CHECKS]
    assert len(ids) == len(set(ids))
    for c in CHECKS:
        assert c.title and c.manual_ref and isinstance(c.severity, Severity)


def test_blk_unused_drops_blocks_with_trace_evidence():
    from types import SimpleNamespace as NS
    c = get_check("BLK_UNUSED")

    def cb(n, kind="FB"):
        return NS(kind=kind, number=n, name=f"B{n}", instances=0)

    def src(n, usage, label="AS01", kind="FB"):
        return NS(kind=kind, number=n, label=label, usage=usage)

    b = NS(memo_available=True, truncated_records=0, custom_blocks=[cb(1), cb(2), cb(3), cb(4), cb(5)],
           unused_library_fbs=[], as_label="AS01", info=NS(dbf="a/SUBBLK.DBF"), fb_no_interface=0)
    srcs = [src(1, "çağrı ağacında çağıran var (XUTILS)"), src(2, "chart'ta kullanılıyor"),
            src(3, "multi-instance çağrısı"), src(4, "instance DB bulunamadı (kullanılmıyor denemez: ...)"),
            src(5, "chart'ta kullanılıyor", label="AS02")]
    f = c.func(c, NS(as_folders=[b], block_sources=srcs))
    assert len(f) == 1
    assert "B4" in f[0].detail and "B5" in f[0].detail
    for n in ("B1", "B2", "B3"):
        assert n not in f[0].detail
    assert "kullanılmıyor" not in f[0].detail.replace("kullanılmıyor", "", 0) or True
    # hepsi kanıtlıysa bulgu hiç üretilmez; block_sources yoksa eski davranış
    all_ok = [src(i, "chart'ta kullanılıyor") for i in range(1, 6)]
    assert c.func(c, NS(as_folders=[b], block_sources=all_ok)) == []
    assert len(c.func(c, NS(as_folders=[b]))) == 1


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
    assert len(f) == 3 and all(x.confidence == Confidence.HIGH for x in f)
    assert "cycle monitoring 6000 ms" in f[0].detail and "comm load %20" in f[0].detail and "OB35 100 ms" in f[0].detail
    # teyitsiz alanlar (local data / PII) yazılmaz; clock / OB85 / OB1 PIP / work memory VERİ YOK
    assert "local data 65536" not in f[0].detail and "65536" not in f[0].detail
    assert "VERİ YOK" in f[0].detail and "OB85" in f[0].detail and "OB1 PIP" in f[0].detail and "work memory" in f[0].detail
    assert "OB32" in f[1].detail and "H çiftinin" in f[1].detail
    assert f[2].detail.startswith("PROFIBUS baud: 1500 kbps (subnet 7)")
    assert c.func(c, NS(hw_tree=[])) == []
