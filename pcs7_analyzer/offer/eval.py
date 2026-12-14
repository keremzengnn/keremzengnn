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
    (r"^6ES7653-2B[ABC]00|^6ES7658-2X[ABC]00", "PO paketi"),        # AS / OS Runtime PO 100 / 1 000 / 5 000-10 000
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


# ---------------------------------------------------------------------------------------------------------------------
# Toplu ölçüm (--set): eslesme.csv -> ozet.md + ozet.json. Anonim: teklifler T1, T2... (müşteri / dosya adı / fiyat yok).
# ---------------------------------------------------------------------------------------------------------------------
SCOPES = ("yalniz_upgrade", "hedef_konfig_degisti", "bilinmiyor")
# Müşteri isteğine / saha durumuna bağlı tipler: araçtan beklenmez, eksikleri "manuel".
MANUAL_TYPES = frozenset({"IPC-server", "network", "HW değişimi", "diğer"})
ERR_CLASSES = ("kural yok", "adet yanlış", "yanlış kalem / fazla", "manuel", "veri okunmuyor")
_COUNT_KEYS = ("gerçek", "eşleşen", "eksik", "fazla", "adet_tuttu", "adet_farkı")


def read_set(folder: Path) -> list[dict]:
    """`eslesme.csv` (teklif, backup, kapsam; yollar klasöre göreli, backup boş olabilir). Bilinmeyen kapsam -> 'bilinmiyor'."""
    import csv
    folder = Path(folder)
    out = []
    with (folder / "eslesme.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            offer = (row.get("teklif") or "").strip()
            if not offer:
                continue
            bk = (row.get("backup") or "").strip()
            sc = (row.get("kapsam") or "").strip()
            ist = (row.get("isterler") or "").strip()      # opsiyonel: müşteri isterleri formu (hedef konfigürasyonu simüle eder)
            out.append({"teklif": folder / offer, "backup": (folder / bk) if bk else None,
                        "kapsam": sc if sc in SCOPES else "bilinmiyor", "isterler": (folder / ist) if ist else None})
    return out


def _zero() -> dict:
    return {k: 0 for k in _COUNT_KEYS}


def _add(a: dict, b: dict) -> None:
    for k in _COUNT_KEYS:
        a[k] += b.get(k, 0)


def pair_metrics(res: dict) -> dict[str, dict]:
    """compare() sonucu -> tip bazında sayılar (MLFB anahtarı sayısı)."""
    out = {}
    for t in TYPES:
        v = res[t]
        m = len(v["eşleşen"])
        d = len(v["adet_farkı"])
        out[t] = {"gerçek": m + len(v["eksik"]), "eşleşen": m, "eksik": len(v["eksik"]), "fazla": len(v["fazla"]),
                  "adet_tuttu": m - d, "adet_farkı": d}
    return out


def pair_errors(res: dict, tool: list) -> list[dict]:
    """Hata satırları: kural yok / adet yanlış / yanlış kalem-fazla / manuel (veri okunmuyor ayrı eklenir)."""
    tool_types = {classify(m) for m, _ in tool}
    rows = []
    for t in TYPES:
        v = res[t]
        for k in v["eksik"]:
            if t in MANUAL_TYPES:
                cls = "manuel"
            else:
                cls = "kural yok"
            rows.append({"sınıf": cls, "tip": t, "mlfb": k, "araç_tipi_üretiyor": t in tool_types})
        for k, x, y in v["adet_farkı"]:
            rows.append({"sınıf": "adet yanlış", "tip": t, "mlfb": k, "araç": x, "gerçek": y})
        for k in v["fazla"]:
            rows.append({"sınıf": "yanlış kalem / fazla", "tip": t, "mlfb": k})
    return rows


def build_summary(entries: list[dict]) -> dict:
    """entries: {kapsam, real: [(mlfb, qty)], tool: [(mlfb, qty)] | None, error: str | None, has_backup: bool}.
    Çıktı anonim sözlük (ozet.json)."""
    teklifler = []
    totals: dict[str, dict[str, dict]] = {}   # kapsam etiketi ('tümü', 'yalniz_upgrade', ...) -> tip -> sayılar
    errors: dict[tuple, dict] = {}
    type_dist: dict[str, int] = defaultdict(int)
    for i, e in enumerate(entries, 1):
        tid = f"T{i}"
        real = e["real"]
        for m, _q in real:
            type_dist[classify(m)] += 1
        row = {"id": tid, "kapsam": e["kapsam"], "backup": bool(e.get("has_backup")), "durum": "yalnız dağılım",
               "kalem_sayısı": len(real)}
        if e.get("error") or (e.get("has_backup") and e.get("tool") is None):
            row["durum"] = "veri okunmuyor"
            row["hata"] = e.get("error") or "analiz yok"
            k = ("veri okunmuyor", "-", "-")
            errors.setdefault(k, {"sınıf": k[0], "tip": k[1], "mlfb": k[2], "teklif": 0, "adet": 0})["teklif"] += 1
        elif e.get("tool") is not None:
            res = compare(e["tool"], real)
            pm = pair_metrics(res)
            row["durum"] = "ölçüldü"
            row["tipler"] = {t: v for t, v in pm.items() if any(v.values())}
            tot = _zero()
            for v in pm.values():
                _add(tot, v)
            row["toplam"] = tot
            row["kapsama"] = round(coverage(res), 1)
            for label in ("tümü", e["kapsam"]):
                d = totals.setdefault(label, {})
                for t, v in pm.items():
                    _add(d.setdefault(t, _zero()), v)
            for er in pair_errors(res, e["tool"]):
                k = (er["sınıf"], er["tip"], er["mlfb"])
                x = errors.setdefault(k, {"sınıf": k[0], "tip": k[1], "mlfb": k[2], "teklif": 0})
                x["teklif"] += 1
        teklifler.append(row)
    # yalniz_upgrade her zaman bulunsun (boş da olsa) ki compare-to / render sabit kalsın
    totals.setdefault("yalniz_upgrade", {})
    measured = [t for t in teklifler if t["durum"] == "ölçüldü"]
    def macro(rows):
        return round(sum(r["kapsama"] for r in rows) / len(rows), 1) if rows else None
    ort = {"tümü": macro(measured)}
    for sc in SCOPES:
        ort[sc] = macro([r for r in measured if r["kapsam"] == sc])
    hatalar = sorted(errors.values(), key=lambda r: (-r["teklif"], r["sınıf"], r["tip"], r["mlfb"]))
    sinif = defaultdict(int)
    for r in hatalar:
        sinif[r["sınıf"]] += r["teklif"]
    return {"schema_version": 1, "teklif_sayısı": len(entries), "ölçülen": len(measured),
            "kapsam_adet": {sc: sum(1 for t in teklifler if t["kapsam"] == sc) for sc in SCOPES},
            "teklifler": teklifler, "toplam": totals, "kapsama_ortalaması": ort,
            "kalem_tipi_dağılımı": {t: type_dist[t] for t in TYPES if type_dist.get(t)},
            "hata_sınıfı_sayısı": {c: sinif.get(c, 0) for c in ERR_CLASSES}, "hatalar": hatalar}


def _pct(a: int, b: int) -> str:
    return f"%{100.0 * a / b:.0f}" if b else "-"


def _type_rows(d: dict) -> list[str]:
    rows = []
    for t in TYPES:
        v = d.get(t)
        if not v or not any(v.values()):
            continue
        rows.append(f"| {t} | {v['gerçek']} | {v['eşleşen']} | {_pct(v['eşleşen'], v['gerçek'])} | "
                    f"{_pct(v['adet_tuttu'], v['eşleşen'])} | {v['eksik']} | {v['fazla']} |")
    return rows


def _scope_total(d: dict) -> dict:
    tot = _zero()
    for v in d.values():
        _add(tot, v)
    return tot


def _rate(prev: dict | None, label: str, t: str, key: str):
    """Önceki özetteki oran/sayı (kapsama % ya da fazla)."""
    v = ((prev or {}).get("toplam", {}).get(label, {}) or {}).get(t)
    if not v:
        return None
    if key == "kapsama":
        return 100.0 * v["eşleşen"] / v["gerçek"] if v["gerçek"] else None
    return v.get(key)


def render_set_md(s: dict, prev: dict | None = None) -> str:
    L = ["# Toplu teklif ölçümü (anonim; yerel, repoya girmez)", ""]
    L.append(f"Teklif: {s['teklif_sayısı']} · ölçülen (backup + analiz tamam): {s['ölçülen']} · kapsam etiketi: "
             + ", ".join(f"{k} {v}" for k, v in s["kapsam_adet"].items()))
    L += ["", "## Teklif başına", "",
          "| Teklif | Kapsam | Durum | Gerçek kalem (MLFB) | Eşleşen | Kapsama | Adet tuttu | Eksik | Fazla |",
          "|---|---|---|---|---|---|---|---|---|"]
    for t in s["teklifler"]:
        tot = t.get("toplam")
        if tot:
            L.append(f"| {t['id']} | {t['kapsam']} | {t['durum']} | {tot['gerçek']} | {tot['eşleşen']} | "
                     f"{_pct(tot['eşleşen'], tot['gerçek'])} | {_pct(tot['adet_tuttu'], tot['eşleşen'])} | "
                     f"{tot['eksik']} | {tot['fazla']} |")
        else:
            L.append(f"| {t['id']} | {t['kapsam']} | {t['durum']} | {t['kalem_sayısı']} satır | - | - | - | - | - |")
    L += ["", "## Özet (kapsama ve fazla kalem yan yana)", "",
          "| Küme | Teklif | Kapsama (toplam) | Kapsama (teklif ortalaması) | Adet tuttu | Fazla kalem |", "|---|---|---|---|---|---|"]
    for label in ["tümü", "yalniz_upgrade"] + [x for x in SCOPES if x != "yalniz_upgrade"]:
        d = s["toplam"].get(label)
        n = s["ölçülen"] if label == "tümü" else sum(1 for t in s["teklifler"] if t["durum"] == "ölçüldü" and t["kapsam"] == label)
        if not d or not n:
            if label in ("tümü", "yalniz_upgrade"):
                L.append(f"| {label} | 0 | - | - | - | - |")
            continue
        tot = _scope_total(d)
        o = s["kapsama_ortalaması"].get(label)
        L.append(f"| {label} | {n} | {_pct(tot['eşleşen'], tot['gerçek'])} | {'%.0f' % o if o is not None else '-'} | "
                 f"{_pct(tot['adet_tuttu'], tot['eşleşen'])} | {tot['fazla']} |")
    for label in ("tümü", "yalniz_upgrade"):
        d = s["toplam"].get(label)
        L += ["", f"## Kalem tipi bazında: {label}", ""]
        if not d:
            L.append("Ölçülen teklif yok.")
            continue
        L += ["| Tip | Gerçek | Eşleşen | Kapsama | Adet tuttu | Eksik | Fazla |", "|---|---|---|---|---|---|---|"] + _type_rows(d)
    L += ["", "## Kalem tipi dağılımı (tüm teklifler, backup'sız dahil; satır)", "", "| Tip | Satır |", "|---|---|"]
    L += [f"| {t} | {n} |" for t, n in s["kalem_tipi_dağılımı"].items()]
    L += ["", "## Hata sınıfları", "", "| Sınıf | Adet |", "|---|---|"]
    L += [f"| {c} | {n} |" for c, n in s["hata_sınıfı_sayısı"].items()]
    L += ["", "## En sık 10 hata satırı", "", "| # | Sınıf | Tip | MLFB | Teklif sayısı |", "|---|---|---|---|---|"]
    for i, r in enumerate(s["hatalar"][:10], 1):
        L.append(f"| {i} | {r['sınıf']} | {r['tip']} | {r['mlfb']} | {r['teklif']} |")
    if not s["hatalar"]:
        L.append("| - | hata yok | - | - | - |")
    if prev is not None:
        L += ["", "## Önceki koşuya göre (kapsama / fazla)", "",
              "| Küme | Tip | Kapsama önce → şimdi | Fazla önce → şimdi |", "|---|---|---|---|"]
        any_row = False
        for label in ("tümü", "yalniz_upgrade"):
            cur = s["toplam"].get(label) or {}
            for t in TYPES:
                v = cur.get(t)
                pc, pf = _rate(prev, label, t, "kapsama"), _rate(prev, label, t, "fazla")
                if not v and pc is None and pf is None:
                    continue
                cc = 100.0 * v["eşleşen"] / v["gerçek"] if v and v["gerçek"] else None
                cf = v["fazla"] if v else None
                f = lambda x, p=False: "-" if x is None else (f"%{x:.0f}" if p else f"{x}")  # noqa: E731
                dc = f" ({cc - pc:+.0f})" if cc is not None and pc is not None else ""
                df = f" ({cf - pf:+d})" if cf is not None and pf is not None else ""
                L.append(f"| {label} | {t} | {f(pc, True)} → {f(cc, True)}{dc} | {f(pf)} → {f(cf)}{df} |")
                any_row = True
        if not any_row:
            L.append("| - | - | - | - |")
        po = prev.get("hata_sınıfı_sayısı", {})
        L += ["", "| Hata sınıfı | önce → şimdi |", "|---|---|"]
        L += [f"| {c} | {po.get(c, 0)} → {n} |" for c, n in s["hata_sınıfı_sayısı"].items()]
    return "\n".join(L) + "\n"


def run_set(folder: Path, analyze_fn=None) -> dict:
    """Klasördeki çiftleri ölçer. analyze_fn(backup_path) -> [(mlfb, adet)] (test için enjekte edilir); backup başına bir kez.
    Varsayılan yolda analiz backup başına bir kez yapılır, teklif kalemleri satırın ister formuyla (varsa) üretilir."""
    cache: dict = {}
    entries = []
    for row in read_set(folder):
        e = {"kapsam": row["kapsam"], "real": [], "tool": None, "error": None, "has_backup": row["backup"] is not None}
        try:
            e["real"] = read_offer_items(row["teklif"])
        except Exception as ex:  # noqa: BLE001
            e["error"] = f"teklif okunamadı: {type(ex).__name__}"
        if row["backup"] is not None and not e["error"]:
            key = str(row["backup"])
            if key not in cache:
                try:
                    cache[key] = (analyze_fn or _analyze)(row["backup"])
                except Exception as ex:  # noqa: BLE001
                    cache[key] = ex
            r = cache[key]
            if isinstance(r, Exception):
                e["error"] = f"analiz hatası: {type(r).__name__}"
            elif analyze_fn is not None:
                e["tool"] = r
            else:
                try:
                    e["tool"] = _items(r, row.get("isterler"))
                except Exception as ex:  # noqa: BLE001
                    e["error"] = f"teklif / ister hatası: {type(ex).__name__}"
        entries.append(e)
    return build_summary(entries)


def _analyze(path: Path):
    from ..analyze import ManualInputs, analyze_source
    from ..source import open_source
    with open_source(Path(path), lambda m: None) as src:
        return analyze_source(src, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


def _items(an, isterler_path: Path | None = None) -> list[tuple[str, int | None]]:
    import copy
    from .. import settings
    from ..isterler import merge_manual, read_form
    from .rules import build_draft
    ist = read_form(isterler_path) if isterler_path else None
    if ist is not None and (ist.existing or ist.per_mp or ist.pc_stations):
        an = copy.copy(an)                       # formun 'Mevcut lisanslar' sayfası (CLI'deki gibi manuel girişe)
        an.manual = merge_manual(ist.to_manual(), an.manual)
    d = build_draft(an, settings.load(), isterler=ist)
    return [(p.mlfb, p.qty) for p in d.products if p.mlfb]


def _analyze_backup(path: Path) -> list[tuple[str, int | None]]:
    return _items(_analyze(path))
