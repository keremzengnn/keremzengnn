"""MLFB -> açıklama kataloğu. Kaynaklar: CSV / xlsx (kullanıcının kataloğu) ve repodaki data CSV'leri.

FİYAT OKUNMAZ: xlsx / CSV'de yalnız MLFB ve açıklama sütunları alınır; başka sütun (fiyat, GA, indirim ...) okunmaz.
PDF katalog: kb'nin PDF metin okuyucusu ile best-effort (satır başında MLFB + devamındaki metin); metin kalitesi düşükse boş döner.
Veri yoksa açıklama `mlfb_info.describe` ve data CSV'lerinden gelir.
(Modül adı `catalog` değildi: .gitignore / test_private_guard 'catalog' içeren dosya adlarını yasaklar.)
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

from .xlsxread import norm, read_cells

DATA = Path(__file__).resolve().parent.parent / "data"
MLFB_RE = re.compile(r"\b(\d[A-Z]{2}\d ?\d{3}-\d[A-Z0-9]{2}\d{2}(?:-\d[A-Z0-9]{3})?)\b")
_MLFB_HDR = ("mlfb", "order number", "sipariş no", "article number")
_DESC_HDR = ("description", "açıklama", "ürün açıklaması", "short text", "text", "product description")


def key(mlfb: str) -> str:
    return re.sub(r"\s+", "", mlfb or "").upper()


def _from_rows(rows: list[tuple[str, str]], out: dict[str, str]) -> None:
    for m, d in rows:
        if m and d and key(m) not in out:
            out[key(m)] = d.strip()


def load_csv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        heads = {norm(h): h for h in (rd.fieldnames or [])}
        mh = next((heads[h] for h in _MLFB_HDR if h in heads), None)
        dh = next((heads[h] for h in _DESC_HDR if h in heads), None)
        if mh and dh:
            _from_rows([(r.get(mh, ""), r.get(dh, "")) for r in rd], out)
    return out


def load_xlsx(path: Path) -> dict[str, str]:
    """Yalnız MLFB ve açıklama sütunları (başlık metninden); gizli / fiyat sayfaları ve diğer sütunlar okunmaz."""
    out: dict[str, str] = {}
    for _sheet, cells in read_cells(Path(path)).items():
        hdr = next((r for (c, r), v in sorted(cells.items(), key=lambda x: (x[0][1], len(x[0][0])))
                    if norm(v) in _MLFB_HDR), None)
        if hdr is None:
            continue
        mc = next(c for (c, r), v in cells.items() if r == hdr and norm(v) in _MLFB_HDR)
        dc = next((c for (c, r), v in cells.items() if r == hdr and norm(v) in _DESC_HDR), None)
        if dc is None:
            continue
        rows = sorted({r for (_c, r) in cells if r > hdr})
        _from_rows([(cells.get((mc, r), ""), cells.get((dc, r), "")) for r in rows], out)
    return out


def load_pdf(path: Path) -> dict[str, str]:
    """Best-effort: 'MLFB açıklama' satırları. kb PDF okuyucusu yoksa / metin çıkmazsa boş."""
    try:
        from .. import kb
        pages, _q = kb.pdf_text(Path(path), kb.find_pdftotext())
    except Exception:  # noqa: BLE001 - PDF okunamıyorsa katalog boş kalır
        return {}
    out: dict[str, str] = {}
    for page in pages:
        for line in page.splitlines():
            m = MLFB_RE.search(line)
            if m:
                rest = (line[:m.start()] + " " + line[m.end():]).strip()
                if len(rest) > 6 and key(m.group(1)) not in out:
                    out[key(m.group(1))] = rest[:120]
    return out


@lru_cache(maxsize=1)
def builtin() -> dict[str, str]:
    """Repodaki data CSV'lerinden MLFB -> açıklama (lisans upgrade paketleri + `license_items_V10.0.csv`)."""
    out: dict[str, str] = {}
    try:
        with (DATA / "license_upgrades_V10.0.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(ln for ln in f if not ln.startswith("#")):
                if r.get("mlfb") and r.get("package"):
                    out.setdefault(key(r["mlfb"]), r["package"])
        with (DATA / "license_items_V10.0.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("mlfb") and r.get("urun"):
                    out.setdefault(key(r["mlfb"]), r["urun"])
    except (OSError, KeyError):
        pass
    return out


def load(path: Path | None = None) -> dict[str, str]:
    """Kullanıcı kataloğu (varsa) + yerleşik veri; kullanıcı kataloğu öncelikli."""
    out: dict[str, str] = {}
    if path:
        p = Path(path)
        try:
            out.update(load_csv(p) if p.suffix.lower() == ".csv" else load_pdf(p) if p.suffix.lower() == ".pdf" else load_xlsx(p))
        except (OSError, ValueError, KeyError):
            pass
    for k, v in builtin().items():
        out.setdefault(k, v)
    return out


def describe(mlfb: str, catalog: dict[str, str] | None = None) -> str:
    """Katalog (varsa) > yerleşik veri > Released Modules / MLFB ailesi. Bilinmiyorsa ''."""
    k = key(mlfb)
    if catalog and k in catalog:
        return catalog[k]
    if k in builtin():
        return builtin()[k]
    from ..mlfb_info import describe as mdesc
    return mdesc(mlfb)[0]
