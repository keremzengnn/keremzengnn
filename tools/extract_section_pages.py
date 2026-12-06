"""Siemens dokuman metninden (pdftotext -layout) bolum no -> basili sayfa no eslemesi.

Kullanim:
    python tools/extract_section_pages.py <metin.txt> <etiket, ör. [1]> [-o doc_pages.json]

Cikti: {"[1]": {"9.5": 75, ...}} (sadece bolum no -> sayfa). Birden fazla dokuman icin -o ile
var olan dosyaya etiket bazinda birlestirilir.

Yontem: icindekiler (TOC) satirlari 'x.y.z Baslik ..... sayfa' esas alinir. Govdede (TOC sayfalari
disinda) baslik satirinin ilk gectigi PDF sayfasi bulunur; PDF sayfa - TOC sayfa farki (offset) tum
dokumanda sabit olmali. Tutarsiz bolumler stderr'e yazilir, TOC degeri korunur.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

TOC_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)\s+(\S.*?)\s*\.{4,}\s*(\d+)\s*$")


def extract(text: str) -> tuple[dict[str, int], list[str]]:
    pages = text.split("\f")
    toc: dict[str, tuple[int, str]] = {}
    toc_pages: set[int] = set()
    for pi, page in enumerate(pages):
        n = 0
        for line in page.splitlines():
            m = TOC_RE.match(line)
            if m and m.group(1) not in toc:
                toc[m.group(1)] = (int(m.group(3)), m.group(2))
                n += 1
            elif m:
                n += 1
        if n >= 5:
            toc_pages.add(pi)
    # govde: ilk gecis
    found: dict[str, int] = {}
    for num, (_pg, title) in toc.items():
        key = re.sub(r"\s+", " ", title)[:18]
        pat = re.compile(r"^\s*" + re.escape(num) + r"\s+" + r"\s*".join(map(re.escape, key.split(" "))), re.M)
        for pi, page in enumerate(pages):
            if pi in toc_pages:
                continue
            if pat.search(page):
                found[num] = pi + 1
                break
    offsets = Counter(found[n] - toc[n][0] for n in found)
    base = offsets.most_common(1)[0][0] if offsets else 0
    notes = [f"offset (PDF sayfa - basili sayfa) en sik: {base} ({offsets.most_common(3)})"]
    for n in sorted(found, key=lambda s: [int(x) for x in s.split(".")]):
        if found[n] - toc[n][0] != base:
            notes.append(f"tutarsiz {n}: TOC {toc[n][0]}, govde PDF {found[n]} (offset {found[n] - toc[n][0]}); TOC esas")
    notes.append(f"TOC {len(toc)} bolum, govdede dogrulanan {len(found)}")
    return {n: v[0] for n, v in toc.items()}, notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("txt")
    ap.add_argument("label")
    ap.add_argument("-o", "--output")
    a = ap.parse_args(argv)
    text = Path(a.txt).read_text(encoding="utf-8", errors="replace")
    sections, notes = extract(text)
    for n in notes:
        print(n, file=sys.stderr)
    data: dict = {}
    out = Path(a.output) if a.output else None
    if out and out.exists():
        data = json.loads(out.read_text(encoding="utf-8"))
    data[a.label] = sections
    s = json.dumps(data, ensure_ascii=False, indent=0, sort_keys=True)
    if out:
        out.write_text(s + "\n", encoding="utf-8")
    else:
        print(s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
