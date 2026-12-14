"""Mock müşteri: SENTETİK PCS 7 backup'ları üretir (gerçek STEP 7 V5 klasör yapısı, müşteri verisi yok) ve isteğe bağlı olarak
müşteri akışını uçtan uca çalıştırır: paketleme (--collect) -> orijinal + paket analizi -> çıktı farkı -> ground truth kontrolü.

  python tools/mock_musteri.py --list                         # senaryo katalogu
  python tools/mock_musteri.py -o D:\\mock M01 M13             # yalnız backup klasörleri (+ ground_truth.json)
  python tools/mock_musteri.py -o D:\\mock --zip M02           # müşterinin gönderdiği gibi .zip
  python tools/mock_musteri.py -o D:\\mock --run               # tüm senaryolar: üret + paketle + analiz + kontrol

Senaryolar `tests/mock_customer.py` (SCENARIOS). Çıktı klasöründe her senaryo için <ad>/ (backup), <ad>_cikti/ (analiz),
<ad>_paket/ (paket + paketten analiz), ground_truth.json; --run sonunda özet tablo (geçti / sapmalar).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))           # PYTHONPATH ile verilen (ör. başka bir worktree'deki) paket önce gelir
sys.path.insert(0, str(ROOT / "tests"))

import mock_customer as mc  # noqa: E402


def _gt_json(gt) -> str:
    d = {k: (sorted(v) if isinstance(v, set) else v) for k, v in gt.__dict__.items()}
    return json.dumps(d, ensure_ascii=False, indent=1, default=str)


def run_flow(out: Path, spec, log=lambda m: None) -> list[str]:
    """Bir senaryonun müşteri akışı; sapma listesi döner (boş = geçti)."""
    from pcs7_analyzer import cli
    from pcs7_analyzer.outdiff import compare_outputs
    bk, gt = mc.build(out, spec)
    (out / f"{spec.name}_ground_truth.json").write_text(_gt_json(gt), encoding="utf-8")
    pkt = cli.run(bk, out / f"{spec.name}_paket", collect=True, log=log)
    cli.run(bk, out / f"{spec.name}_cikti", log=log)
    cli.run(pkt, out / f"{spec.name}_paket" / "analiz", log=log)
    bad = [f"paket ≠ orijinal: {r.section} / {r.key}" for r in compare_outputs(out / f"{spec.name}_cikti",
                                                                             out / f"{spec.name}_paket" / "analiz")[0]]
    qa = (out / f"{spec.name}_cikti" / "qa_report.md").read_text(encoding="utf-8")
    bad += [f"QA: {ln}" for ln in qa.splitlines() if ln.startswith("| HATA")]
    bad += mc.check_outputs(out / f"{spec.name}_cikti", gt)
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="Senaryo adı veya kısa kodu (M01 ...); boş = hepsi")
    ap.add_argument("-o", "--out", type=Path, help="Çıktı klasörü")
    ap.add_argument("--list", action="store_true", help="Senaryo katalogunu yaz")
    ap.add_argument("--zip", action="store_true", help="Backup'ı ayrıca .zip olarak yaz")
    ap.add_argument("--run", action="store_true", help="Müşteri akışını çalıştır ve ground truth ile karşılaştır")
    a = ap.parse_args(argv)
    if a.list or not a.out:
        print(mc.catalog_md())
        return 0 if a.list else 2
    specs = [mc.by_name(n) for n in a.names] if a.names else list(mc.SCENARIOS)
    a.out.mkdir(parents=True, exist_ok=True)
    fails = 0
    for s in specs:
        if a.run:
            bad = run_flow(a.out, s)
            fails += bool(bad)
            print(f"{s.name}: {'geçti' if not bad else 'SAPMA'}")
            for b in bad:
                print(f"   - {b}")
            continue
        bk, gt = mc.build(a.out, s)
        (a.out / f"{s.name}_ground_truth.json").write_text(_gt_json(gt), encoding="utf-8")
        print(bk)
        if a.zip:
            print(mc.zip_backup(bk))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
