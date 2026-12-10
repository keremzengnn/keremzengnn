"""Genel düzeltmeler (2026-12-10 turu): ET 200S CPU, PC station S7 programı, klasör → station kapsamı, sürüm kaynağı metni,
NetPro partner metni. Sentetik veri."""
from types import SimpleNamespace as NS

from pcs7_analyzer import mlfb_info, netpro_view
from pcs7_analyzer.analyze import _CPU, Analysis
from pcs7_analyzer.checks import _folder_stations


def test_et200s_cpu_is_cpu():
    assert _CPU.match("6ES7 151-8AB00-0AB0")
    assert _CPU.match("6ES7 154-8AB01-0AB0")
    assert not _CPU.match("6ES7 151-3AA23-0AB0")          # IM 151-3 arayüz modülü, CPU değil
    assert mlfb_info.describe("6ES7 151-8AB00-0AB0")[0].startswith("IM 151-8 PN/DP CPU")


def test_partner_same_project_without_station():
    c = NS(partner_station="", partner_project="", local_project_same=True)
    assert netpro_view._partner(c).startswith("aynı proje")
    assert netpro_view._partner(NS(partner_station="", partner_project="", local_project_same=None)) == "-"


def test_folder_stations_scoped_by_label():
    h = NS(project="P", name="H Station", cpus=[("6ES7 414-4HM14-0AB0", "V4.5", "")])
    et = NS(project="P", name="ET Station", cpus=[("6ES7 151-8AB00-0AB0", "V2.7", "")])
    an = NS(stations=[h, et])
    assert _folder_stations(an, NS(as_label="H Station", info=NS(project="P"))) == [h]
    assert _folder_stations(an, NS(as_label="başka", info=NS(project="P"))) == [h, et]   # eşleşme yoksa eski davranış


def test_pc_station_program_not_as_folder():
    an = Analysis.__new__(Analysis)
    f_as = NS(as_label="AS01", info=NS(project="P", is_library=False))
    f_pc = NS(as_label="SCADA", info=NS(project="P", is_library=False))
    an.block_folders = [f_as, f_pc]
    an.netpro = NS(pc_stations=[NS(project="P", name="SCADA")])
    assert an.as_folders == [f_as]


def test_version_head_names_real_source():
    from pcs7_analyzer.report import _version_bullets
    from pcs7_analyzer.discovery import DiscoveryResult
    an = Analysis(source="x", target="V10.0 SP2", tool_version="t", created="c", discovery=DiscoveryResult(root="x"),
                  pcs7_family="V8.1", pcs7_family_source="WinCC")
    txt = _version_bullets(an)[0]
    assert "WinCC sürümünden" in txt and "AS library" not in txt


def test_library_version_from_plurality_including_unconfirmed():
    """Basis'te DRIVR100 ×18 (teyitsiz V10 kodu) + DRIVER71 ×2: proje sürümü V7.1 sayılmaz; karışık APL'de en çok olan seçilir."""
    from collections import Counter
    from pcs7_analyzer.analyze import _top_confirmed
    assert not _top_confirmed(Counter({"V10.0": 18, "V7.1": 2}), Counter({"V7.1": 2}))
    assert _top_confirmed(Counter({"V8.1": 3, "V8.0": 1, "V10.0": 1}), Counter({"V8.1": 3, "V8.0": 1}))


def test_h_station_uses_station_type_when_known():
    """410-5H tek CPU olarak da kullanılır: station tipi 'S7-400' ve H-Sync yoksa H sayılmaz; tip bilinmiyorsa CPU kuralı."""
    from pcs7_analyzer.readiness import is_h_station
    cpu = [("6ES7 410-5HX08-0AB0", "V8.2", "")]
    assert not is_h_station(NS(h_sync=0, station_text="S7-400", cpus=cpu))
    assert is_h_station(NS(h_sync=0, station_text="S7-400H UR2-H", cpus=cpu))
    assert is_h_station(NS(h_sync=0, station_text="", cpus=cpu))
    assert is_h_station(NS(h_sync=2, station_text="S7-400", cpus=cpu))
