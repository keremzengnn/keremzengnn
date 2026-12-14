"""Teklif senaryo harness'i: sentetik backup'lar + ister varyantları -> aracın teklif kalemleri ↔ kuralla beklenen kalemler.

  python tools/teklif_senaryo.py [-o senaryo_ozet.md] [--json senaryo_ozet.json]

Tamamen sentetik (tests/offer_scenarios.py); müşteri verisi yok. Çıktı yerel bir özet (tablo + fark sınıfları).
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))           # PYTHONPATH ile verilen (ör. başka bir worktree'deki) paket önce gelir
sys.path.insert(0, str(ROOT / "tests"))

import offer_scenarios as sc  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-o", "--out", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as td:
        rows = sc.evaluate(Path(td))
    md = "# Teklif senaryo harness'i (sentetik)\n\n" + sc.summary_md(rows)
    if a.out:
        a.out.write_text(md, encoding="utf-8")
    else:
        print(md)
    if a.json:
        a.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
