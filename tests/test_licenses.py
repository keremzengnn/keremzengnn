"""Lisans upgrade zinciri ve paket tablosu; katalog metni repoda yok, sentetik mini metin kullanılır."""
import csv
import importlib.util
import re
from pathlib import Path

from pcs7_analyzer import licenses

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("extract_license_upgrades", ROOT / "tools" / "extract_license_upgrades.py")
ext = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ext)

MINI = """Upgrades from SIMATIC PCS 7 V9.x to V10.0
16/3
Selection and ordering data
SIMATIC PCS 7 OS Server Upgrade
Package V9.x to V10.0
For OS Server
* Goods delivery
- License key on USB flash drive
6ES7652-5BX78-0YE0
* Online delivery
- License key download
6ES7652-5BX78-0YK0
SIMATIC PCS 7 OS Server SN ASIA
Upgrade Package V9.x to V10.0
* Goods delivery
- ASIA license key USB hardlock
6ES7658-2BA78-6CE0
Operating System Packages for SIMATIC Process Control System IPC
6ES7650-4MB01-0UD0
Updates/upgrades asynchronous to the PCS 7 version
6ES7999-9AA99-9XX9
"""


def _fv(fam):
    return [(s.from_v, s.to_v) for s in licenses.upgrade_chain(fam)]


def test_extract_mini():
    rows, skipped = ext.extract(MINI)
    assert [r["mlfb"] for r in rows] == ["6ES7652-5BX78-0YE0", "6ES7652-5BX78-0YK0", "6ES7658-2BA78-6CE0"]
    assert rows[0]["station_type"] == "OS Server" and rows[0]["delivery"] == "goods"
    assert rows[1]["delivery"] == "online" and rows[2]["delivery"] == "ASIA"
    assert rows[0]["from_version"] == "V9.x" and rows[0]["to_version"] == "V10.0"
    assert rows[0]["catalog_page"] == "16/3"
    assert skipped == 1                      # IPC OS paketi; asenkron bölüm sonrası okunmaz


def test_mlfb_regex():
    assert ext.MLFB_RE.search("x 6ES7651-5AX78-0YE5 y")
    assert not ext.MLFB_RE.search("6ES7651-5AX78")


def test_chain_rules():
    assert _fv("V8.1") == [("V8.x", "V9.1"), ("V9.x", "V10.0")]
    assert _fv("V8.2") == [("V8.x", "V9.1"), ("V9.x", "V10.0")]
    assert _fv("V9.1") == [("V9.x", "V10.0")]
    assert _fv("V9.0") == [("V9.x", "V10.0")]
    assert licenses.upgrade_chain("V10.0") == []
    assert "teyit" not in licenses.chain_note("V10.0")


def test_unsupported_chain_has_note():
    for fam in ("V7.1", "V7.1 SP4", "V6.1", None, "garip"):
        assert licenses.upgrade_chain(fam) == []
        assert "teyit" in licenses.chain_note(fam)


def test_csv_content():
    text = licenses.DATA.read_text(encoding="utf-8")
    assert not re.search(r"[€$]|EUR|price|fiyat", text, re.I)
    rows = licenses._rows()
    assert len(rows) > 50
    for r in rows:
        assert re.fullmatch(r"6ES7\d{3}-\d[A-Z0-9]{2}\d{2}-\d[A-Z]{2}\d", r.mlfb), r
    with licenses.DATA.open(encoding="utf-8") as f:
        header = next(csv.reader(ln for ln in f if not ln.startswith("#")))
    assert "price" not in " ".join(header).lower() and "catalog_page" in header and "source" in header


def test_packages_and_quote_lines():
    chain = licenses.upgrade_chain("V8.1")
    assert licenses.packages_for(chain[1], "OS Server")
    assert all(r.to_version == "V10.0" for r in licenses.packages_for(chain[1]))
    lines = licenses.quote_lines(chain, {"os_server": 2})
    srv = [q for q in lines if q.station_type == "OS Server"]
    assert len(srv) == 2 and all(q.qty == 2 for q in srv)     # her adımda bir OS Server paketi
    assert all("ASIA" not in q.package for q in lines)
    es = [q for q in lines if q.station_type == "Engineering AS/OS"]
    assert es and all(q.qty is None for q in es)               # sayı bilinmiyor -> tahmin yok
    assert licenses.quote_lines([]) == []
