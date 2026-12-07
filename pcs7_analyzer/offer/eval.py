"""Aracın ürettiği teklif kalemleri <-> gerçek (örnek) teklif karşılaştırması. Müşteri / fiyat bilgisi okunmaz ve yazılmaz:
yalnız MLFB, kalem tipi ve adet. Çıktı `offer_eval.md` repoya girmez (.gitignore).

Kalem tipleri: upgrade lisans paketi / tam lisans / PO paketi / opsiyon yazılım / REDCONNECT-CP / IPC-server / network /
HW değişimi / diğer.
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from . import mlfb_lookup as catalog
from .xlsxread import norm, read_cells

TYPES = ["upgrade lisans paketi", "tam lisans", "PO paketi", "opsiyon yazılım", "REDCONNECT-CP", "IPC-server", "network",
         "HW değişimi", "diğer"]
_PREFIX = [
    (r"^6GK1716|^6GK1162", "REDCONNECT-CP"),
    (r"^6ES7(647|650|660|661|670|672)|^6ES7730|^9LA1110", "IPC-server"),
    (r"^6GK[1-7]|^6XV1|^6XV8", "network"),
    (r"^6ES7833-1|^6ES7658-1JB|^6ES7652-0XD|^6ES7658-0|^6ES7658-3L|^6DL5410|^6ES7658-4", "opsiyon yazılım"),
    (r"^6ES7653-2BA00|^6ES7658-2XA00|^6ES7658-2XB00", "PO paketi"),
    (r"^6ES7(651|652|657|658)-[A-Z0-9]{5}-[A-Z0-9]{2}Y[KE]", "upgrade lisans paketi"),
    (r"^6ES7(651|652|653|657|658)-", "tam lisans"),
    (r"^6(ES7|DL1|ES5)", "HW değişimi"),
]


def classify(mlfb: str) -> str:
    k = catalog.key(mlfb)
    if not k:
        return "diğer"
    try:
        from ..licenses import _rows
        if k in {catalog.key(r.mlfb) for r in _rows()}:
            return "upgrade lisans paketi"
    except Exception:  # noqa: BLE001
        pass
    for pat, typ in _PREFIX:
        if re.search(pat, k):
            return typ
    return "diğer"


def read_offer_items(path: Path) -> list[tuple[str, int | None]]:
    """Gerçek teklif xlsx'inden (mlfb, adet): önce 'Ürün Listesi' B/C (formül önbelleği), boşsa 'Proje' D/E. Fiyat sayfaları okunmaz."""
    cells = read_cells(Path(path))

    def grab(sheet_needles, cm, cq, first):
        for name, c in cells.items():
            if any(n in norm(name) for n in sheet_needles):
                rows = sorted({r for (_col, r) in c if r >= first})
                out = []
                for r in rows:
                    m = (c.get((cm, r)) or "").strip()
                    if re.match(r"\d[A-Z]{2}\d", m.replace(" ", "")):
                        q = c.get((cq, r), "")
                        try:
                            qty = int(float(q))
                        except ValueError:
                            qty = None
                        out.append((m, qty))
                if out:
                    return out
        return []
    return grab(("ürün listesi", "parts list"), "B", "C", 2) or grab(("proje",), "D", "E", 5)


def type_table(items: list[tuple[str, int | None]]) -> dict[str, list[tuple[str, int | None]]]:
    out: dict[str, list] = defaultdict(list)
    for m, q in items:
        out[classify(m)].append((m, q))
    return out


def compare(tool: list[tuple[str, int | None]], real: list[tuple[str, int | None]]) -> dict:
    """Kalem tipi bazında eşleşen / eksik (gerçekte var, araçta yok) / fazla (araçta var, gerçekte yok) / adet farkı."""
    def agg(items):
        d: dict[str, int | None] = {}
        for m, q in items:
            k = catalog.key(m)
            d[k] = (d.get(k) or 0) + q if q is not None else d.get(k)
        return d
    a, b = agg(tool), agg(real)
    res: dict[str, dict] = {t: {"eşleşen": [], "eksik": [], "fazla": [], "adet_farkı": []} for t in TYPES}
    for k in sorted(set(a) | set(b)):
        t = classify(k)
        if k in a and k in b:
            res[t]["eşleşen"].append(k)
            if a[k] != b[k]:
                res[t]["adet_farkı"].append((k, a[k], b[k]))
        elif k in b:
            res[t]["eksik"].append(k)
        else:
            res[t]["fazla"].append(k)
    return res


def coverage(res: dict) -> float:
    real = sum(len(v["eşleşen"]) + len(v["eksik"]) for v in res.values())
    return 100.0 * sum(len(v["eşleşen"]) for v in res.values()) / real if real else 0.0


def render_md(res: dict | None, real: list, tool: list | None = None) -> str:
    """offer_eval.md: yalnız MLFB + kalem tipi + adet (müşteri / fiyat yok)."""
    lines = ["# Teklif değerlendirmesi (yerel; repoya girmez)", ""]
    tt = type_table(real)
    lines += ["## Gerçek teklifin kalem tipleri", "", "| Tip | Satır | MLFB |", "|---|---|---|"]
    for t in TYPES:
        if tt.get(t):
            lines.append(f"| {t} | {len(tt[t])} | {', '.join(m for m, _ in tt[t][:8])}{' …' if len(tt[t]) > 8 else ''} |")
    if res is not None:
        lines += ["", f"## Araç ↔ gerçek: kapsama %{coverage(res):.0f}", "",
                  "| Tip | Eşleşen | Eksik (araç yazmadı) | Fazla (araç yazdı) | Adet farkı |", "|---|---|---|---|---|"]
        for t in TYPES:
            v = res[t]
            if any(v.values()):
                lines.append(f"| {t} | {len(v['eşleşen'])} | {', '.join(v['eksik']) or '-'} | {', '.join(v['fazla']) or '-'} | "
                             + (", ".join(f"{m}: araç {x} / gerçek {y}" for m, x, y in v["adet_farkı"]) or "-") + " |")
    else:
        lines += ["", "Aracın çıktısı ile karşılaştırma için aynı projenin backup'ı gerekir (yalnız yapı sınıflandırıldı)."]
    return "\n".join(lines) + "\n"
