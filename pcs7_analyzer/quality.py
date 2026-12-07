"""Veri kalitesi sayıları: ne kadarı backup'tan kesin okundu. Sadece sayı; yöntem anlatılmaz.

`compute(an)` -> {"hw_sure", "hw_total", "folders_sure", "folders_total", "confirm", "warnings"}.
`line(q)` -> 'Veri kalitesi: HW kesin 3/5 · Block klasörü eşleşmesi 12/15 · Teyit edilecek noktalar 17'.
"""
from __future__ import annotations

from .model import Confidence


def compute(an) -> dict:
    stations = list(getattr(an, "stations", []) or [])
    folders = list(getattr(an, "as_folders", []) or [])
    try:       # raporun 'Teyit edilecek noktalar' bölümüyle aynı liste (report_ir stats.confirm_count ile aynı sayı)
        from .report import confirm_items
        n_confirm = len(confirm_items(an))
    except Exception:  # noqa: BLE001 - kalite özeti raporu durdurmaz
        n_confirm = 0
    filled = [b for b in folders if is_filled(b)]
    ob_only = [b for b in filled if is_ob_only(b)]
    counted = [b for b in filled if not is_ob_only(b)]
    return {"hw_sure": sum(1 for s in stations if s.kind == "cfg" or (s.kind == "hwtree" and getattr(s, "tree_sure", False))),
            "hw_total": len(stations),
            "folders_sure": sum(1 for b in counted if b.mapping_confidence == Confidence.HIGH.value),
            "folders_total": len(counted), "folders_empty": len(folders) - len(filled),
            "folders_ob_only": len(ob_only), "confirm": n_confirm,
            "warnings": len(getattr(an, "warnings", []) or [])}


def is_filled(b) -> bool:
    """Boş olmayan block klasörü (counts dolu). Boş klasör normaldir, kaliteye sayılmaz."""
    return any((v or 0) > 0 for v in (getattr(b, "counts", None) or {}).values())


def is_ob_only(b) -> bool:
    """Yalnız OB içeren klasör (FB / FC / DB yok)."""
    c = getattr(b, "counts", None) or {}
    return is_filled(b) and all((v or 0) == 0 for k, v in c.items() if k != "OB")


def line(q: dict, with_confirm: bool = True) -> str:
    """with_confirm=False: teyit sayısı aynı sayfada ayrı satırda yazılıyorsa (index.html) tekrar edilmez."""
    parts = []
    if q.get("hw_total"):
        parts.append(f"HW kesin {q['hw_sure']}/{q['hw_total']}")
    if q.get("folders_total") or q.get("folders_ob_only") or q.get("folders_empty"):
        extra = [f"{label} {q[k]}" for k, label in (("folders_ob_only", "yalnız OB"), ("folders_empty", "boş")) if q.get(k)]
        txt = f"Block klasörü eşleşmesi {q.get('folders_sure', 0)}/{q.get('folders_total', 0)}"
        parts.append(txt + (f" ({', '.join(extra)}{' hariç' if extra else ''})" if extra else ""))
    if with_confirm:
        parts.append(f"Teyit edilecek noktalar {q.get('confirm', 0)}")
    return "Veri kalitesi: " + " · ".join(parts) if parts else ""
