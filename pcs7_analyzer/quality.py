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
    return {"hw_sure": sum(1 for s in stations if station_sure(an, s)),
            "hw_total": len(stations),
            "folders_sure": sum(1 for b in counted if b.mapping_confidence == Confidence.HIGH.value),
            "folders_total": len(counted), "folders_empty": len(folders) - len(filled),
            "folders_ob_only": len(ob_only), "confirm": n_confirm,
            "warnings": len(getattr(an, "warnings", []) or [])}


def reason_class_counts(an, coverage_rows=None) -> dict:
    """DAHİLİ neden sınıfı sayımı (A–J; kullanıcı çıktısında yok): kapsam satırları (Var olmayan), unknown.log kayıtları ve
    kontrol edilemeyen check'ler (`an.not_checked`). -> {"coverage": {sınıf: n}, "unknown": {...}, "not_checked": {...}}"""
    from .readiness import classify_reason, coverage_json

    def tally(classes) -> dict:
        out: dict[str, int] = {}
        for c in classes:
            out[c] = out.get(c, 0) + 1
        return dict(sorted(out.items()))
    rows = coverage_rows if coverage_rows is not None else coverage_json(an)
    unk = getattr(an, "unknown", None)
    return {"coverage": tally(r["reason_class"] for r in rows if r.get("reason_class")),
            "unknown": unk.class_counts() if unk is not None and hasattr(unk, "class_counts") else {},
            "not_checked": tally(classify_reason(reason) for _cid, reason in (getattr(an, "not_checked", None) or []))}


def station_sure(an, s) -> bool:
    """HW kesin: .cfg export, doğrulanmış hOmSave7 ağacı veya .s7h taraması. .s7h station'ı, dosya adı (ID hex) aynı
    klasördeki HOBJECT1'de bir station kaydına (OBJLEVEL 5) karşılık geliyorsa VE CPU okunduysa kesindir; HW'si okunamayan
    ('hobject') station ve eşlenemeyen .s7h kesin değildir."""
    kind = getattr(s, "kind", "")
    if kind == "cfg":
        return True
    if kind == "hwtree":
        return bool(getattr(s, "tree_sure", False))
    if kind == "s7h":
        return bool(getattr(s, "cpus", None)) and s7h_files_mapped(getattr(an, "blockmap", None), s.project, str(s.source))
    return False


def s7h_files_mapped(bm, project: str, source: str) -> bool:
    """Virgülle ayrılmış .s7h dosyalarının hepsi HOBJECT1 station kaydına eşleniyor mu (`BlockMap.station_for_s7h`)."""
    rels = [r.strip() for r in source.split(", ") if r.strip()]
    if bm is None or not rels:
        return False
    return all(bm.station_for_s7h(project, r) for r in rels)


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
