"""Yapı tanısı ilerleme logu: adım başladı / bitti, süre özeti, probe hatasında çökme yok."""
from pcs7_analyzer import inventory
from pcs7_analyzer import probes
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import diagnostics
from pcs7_analyzer.source import open_source


def _diag(tmp_path, log):
    proj = build_demo_project(tmp_path / "d")
    with open_source(proj) as src:
        return diagnostics(src, log)


def test_progress_lines_and_timing_section(tmp_path):
    msgs = []
    txt = _diag(tmp_path, msgs.append)
    for name in ("DBF şemaları", "hw_probe", "netpro_probe", "version_probe", "wincc_probe", "wincc_conn_probe"):
        assert f"  tanı: {name} başladı" in msgs
        assert any(m.startswith(f"  tanı: {name} bitti (") and m.endswith(" sn)") for m in msgs)
    assert "## Tanı süreleri" in txt
    tail = txt.split("## Tanı süreleri", 1)[1].strip().splitlines()
    assert tail and all(l.rsplit(": ", 1)[1].endswith(" sn") for l in tail)


def test_slow_step_note(tmp_path, monkeypatch):
    monkeypatch.setattr(inventory, "SLOW_STEP_SECONDS", -1.0)
    msgs = []
    _diag(tmp_path, msgs.append)
    assert any("yavaş adım: hw_probe" in m for m in msgs)


def test_probe_exception_keeps_going(tmp_path, monkeypatch):
    def boom(src):
        raise RuntimeError("x")
    monkeypatch.setattr(probes, "_hw_probe", boom)
    msgs = []
    txt = _diag(tmp_path, msgs.append)
    assert "- hw_probe: okunamadı (RuntimeError)" in txt
    assert "  tanı: hw_probe bitti (" in " ".join(msgs) or any("hw_probe bitti" in m for m in msgs)


def test_log_optional(tmp_path):
    assert "## Tanı süreleri" in _diag(tmp_path, None)
