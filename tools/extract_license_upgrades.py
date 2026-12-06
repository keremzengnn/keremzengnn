"""Siemens ST PCS 7 Bölüm 16 (Update/upgrade packages) metninden lisans upgrade paketlerini çıkarır.

Kullanım: python tools/extract_license_upgrades.py --catalog-text <pdftotext.txt> -o pcs7_analyzer/data/license_upgrades_V10.0.csv
Maliyet sütunu okunmaz/yazılmaz. MLFB yalnız metinde bir paket başlığının altında geçiyorsa alınır; başlığı
bulunamayan MLFB atlanır (sayısı yazılır). Katalog dosyasının kendisi repoya girmez; yalnız türetilmiş tablo girer.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

SOURCE = "Siemens ST PCS 7 (2024) Bolum 16 Update/upgrade packages"
MLFB_RE = re.compile(r"\b(6ES7\d{3}-\d[A-Z0-9]{2}\d{2}-\d[A-Z]{2}\d)\b")
SECTIONS = [
    (re.compile(r"^Upgrades from SIMATIC PCS 7 V9\.x to V10\.0\s*$"), ("V9.x", "V10.0")),
    (re.compile(r"^Upgrades from SIMATIC PCS 7 V8\.x/V9\.0 to V9\.1\s*$"), ("V8.x/V9.0", "V9.1")),
    (re.compile(r"^Upgrades for SIMATIC PCS 7 V8\.x to V9\.0\s*$"), ("V8.x", "V9.0")),
]
END_RE = re.compile(r"^Updates/upgrades asynchronous")
PAGE_RE = re.compile(r"^16/(\d+)\s*$")
IPC_RE = re.compile(r"^Operating System Packages")
TITLE_START = re.compile(r"^SIMATIC\b")
TITLE_OK = re.compile(r"(Upgrade|Update)", re.I)
FROMTO = re.compile(r"V\d[\w./]* to V\d+\.\d")

# (regex, istasyon tipi) sırayla denenir
STATION = [
    (r"ES Single Station", "Engineering (ES Single Station)"),
    (r"Engineering Upgrade Package AS/OS|Engineering", "Engineering AS/OS"),
    (r"Logic Matrix", "Logic Matrix Viewer"),
    (r"OS Single Station", "OS Single Station"),
    (r"OS Server", "OS Server"),
    (r"OS Client|SFC Visualization", "OS Client / SFC Visualization"),
    (r"OS Web|Web Server|Web Diagnostics", "Web Server"),
    (r"OpenPCS 7", "OpenPCS 7"),
    (r"PH/IS|Process Historian|IS Upgrade|Information Server", "PH / IS"),
    (r"Maintenance Station", "Maintenance Station"),
    (r"BATCH Server", "BATCH Server"),
    (r"BATCH Client", "BATCH Client"),
    (r"BATCH", "BATCH"),
    (r"Route Control Center", "Route Control Center"),
    (r"Route Control", "Route Control"),
    (r"Logon", "SIMATIC Logon"),
    (r"Management Console", "Management Console"),
]
FIELDS = ["from_version", "to_version", "package", "station_type", "delivery", "mlfb", "catalog_page", "source"]


def station_type(title: str) -> str:
    for rx, name in STATION:
        if re.search(rx, title, re.I):
            return name
    return ""


def _delivery(lines: list[str], i: int, lo: int) -> str:
    """MLFB satırından geriye bakıp en yakın teslim tipi işaretini bul."""
    for j in range(i - 1, max(lo, i - 12) - 1, -1):
        s = lines[j]
        if MLFB_RE.search(s):
            break
        if re.search(r"ASIA", s) and re.search(r"(license|hardlock|Goods delivery)", s, re.I):
            return "ASIA"
        if re.search(r"Online delivery", s, re.I):
            return "online"
        if re.search(r"Goods delivery", s, re.I):
            return "goods"
    return ""


def _title_at(lines: list[str], i: int) -> str:
    """i satırı SIMATIC ile başlıyorsa ve (en çok 2 devam satırıyla) Upgrade/Update içeriyorsa başlık döndür."""
    if not TITLE_START.match(lines[i]):
        return ""
    t = lines[i].strip()
    k = i
    while not (FROMTO.search(t) and TITLE_OK.search(t)) and k < i + 2 and k + 1 < len(lines):
        k += 1
        t = t + " " + lines[k].strip()
    if not TITLE_OK.search(t) or "Software Media" in t.split("Upgrade")[0]:
        return ""
    t = re.sub(r"\s+", " ", t)
    # başlık: "... V9.x to V10.0" kısmına kadar
    m = re.search(r"V\d[\w./]* to V\d+\.\d", t)
    if m:
        t = t[: m.end()]
    return t


def extract(text: str, verbose: bool = False) -> tuple[list[dict], int]:
    lines = text.splitlines()
    rows: list[dict] = []
    skipped = 0
    ver = None
    page = ""
    title = ""
    seen: set[tuple] = set()
    for i, ln in enumerate(lines):
        s = ln.strip()
        if END_RE.match(s) and ver:
            break
        for rx, v in SECTIONS:
            if rx.match(s):
                if v != ver:
                    title = ""
                ver = v
        if ver is None:
            continue
        m = PAGE_RE.match(s)
        if m:
            page = "16/" + m.group(1)
        if IPC_RE.match(s):
            title = ""
        t = _title_at(lines, i)
        if t:
            title = t
        for mm in MLFB_RE.finditer(s):
            mlfb = mm.group(1)
            if not title:
                skipped += 1
                if verbose:
                    print("  atlandi:", mlfb, "sayfa", page, file=sys.stderr)
                continue
            key = (ver, mlfb)
            if key in seen:
                continue
            seen.add(key)
            tm = re.search(r"(V\d[\w./]*) to (V\d+\.\d)", title)
            fv, tv = (tm.group(1), tm.group(2)) if tm else ver
            rows.append({
                "from_version": fv, "to_version": tv, "package": title,
                "station_type": station_type(title), "delivery": _delivery(lines, i, 0),
                "mlfb": mlfb, "catalog_page": page, "source": SOURCE,
            })
    return rows, skipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--catalog-text", required=True, type=Path)
    ap.add_argument("-o", "--output", required=True, type=Path)
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args(argv)
    text = a.catalog_text.read_text(encoding="utf-8", errors="replace")
    rows, skipped = extract(text, a.verbose)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("w", newline="", encoding="utf-8") as f:
        f.write(f"# Kaynak: {SOURCE}; teslim: goods/online/ASIA\n")
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} satir yazildi, atlanan (paket basligi bulunamayan MLFB): {skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
