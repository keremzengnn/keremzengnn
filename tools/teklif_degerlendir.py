"""Gerçek (örnek) teklif ↔ aracın ürettiği teklif kalemleri. Çıktı offer_eval.md repoya girmez (.gitignore).

  python tools/teklif_degerlendir.py <gerçek_teklif.xlsx> [--backup <klasör|zip>] [-o offer_eval.md]

--backup verilmezse yalnız gerçek teklifin kalem tipleri sınıflandırılır (yapı denemesi). Fiyat / müşteri bilgisi okunmaz.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pcs7_analyzer.offer import eval as ev  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("offer", type=Path, nargs="?")
    ap.add_argument("--backup", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=None)
    ap.add_argument("--set", type=Path, help="klasör: eslesme.csv (teklif, backup, kapsam[, isterler]) -> toplu ozet.md + ozet.json; "
                                             "isterler = müşteri isterleri formu (hedef konfigürasyonu simüle eder)")
    ap.add_argument("--compare-to", type=Path, help="önceki ozet.json (yalnız --set ile)")
    a = ap.parse_args(argv)
    if a.set:
        import json
        out = a.out or (a.set / "ozet.md")
        prev = json.loads(a.compare_to.read_text(encoding="utf-8")) if a.compare_to else None
        s = ev.run_set(a.set)
        out.write_text(ev.render_set_md(s, prev), encoding="utf-8")
        out.with_suffix(".json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
        print(out)
        return 0
    if a.offer is None:
        ap.error("teklif xlsx veya --set <klasör> gerekli")
    a.out = a.out or Path("offer_eval.md")
    real = ev.read_offer_items(a.offer)
    res = None
    if a.backup:
        from pcs7_analyzer.analyze import ManualInputs, analyze_source
        from pcs7_analyzer.offer.rules import build_draft
        from pcs7_analyzer.source import open_source
        from pcs7_analyzer import settings
        with open_source(a.backup, lambda m: None) as src:
            an = analyze_source(src, "V10.0SP2", None, lambda m: None, ManualInputs(), None)
        d = build_draft(an, settings.load())
        res = ev.compare([(p.mlfb, p.qty) for p in d.products if p.mlfb], real)
    a.out.write_text(ev.render_md(res, real), encoding="utf-8")
    print(a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
