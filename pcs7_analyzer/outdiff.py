"""
İki ÇIKTI klasörünün karşılaştırılması (`python -m pcs7_analyzer fark A B`): aynı backup'ın farklı çalıştırmaları.

Kullanım:
- Kullanıcının PC'sinde tam backup ile alınan çıktı ↔ paket (`--collect`) ile alınan çıktı: paket analizi eksik mi?
- Eski sürüm (exe) çıktısı ↔ yeni sürüm çıktısı: düzeltmeler neyi değiştirdi, istenmeyen değişiklik var mı?

Girdi: çıktı klasörü veya onun zip'i (içinde rapor.json bulunan ilk klasör kullanılır). Sadece çıktı dosyaları okunur
(rapor.json, envanter_ozet.json, findings.json, teklif_proje.csv, qa_report.md); backup'a dokunulmaz.
Sonuç: bölüm bazında 'sadece A' / 'sadece B' / 'farklı' satırları -> cikti_farki.md + cikti_farki.json.
"""
from __future__ import annotations

import csv
import io
import json
import re
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

SECTIONS = ("Genel", "Genel değerlendirme", "Mevcut durum", "Station", "OS", "Block klasörü", "Bulgu", "Teklif", "QA")
# Çalıştırmaya bağlı değişen, karşılaştırılmayan anahtarlar (kaynak adı, dosya sayısı, tarih)
_SKIP_STATE = {("Genel", "Kaynak")}


@dataclass
class Row:
    section: str
    key: str
    a: str
    b: str

    @property
    def kind(self) -> str:
        return "sadece A" if not self.b else "sadece B" if not self.a else "farklı"


def _resolve(p: Path, tmp: Path) -> Path:
    """Çıktı klasörü: rapor.json'un bulunduğu klasör (zip ise geçici klasöre açılır)."""
    p = Path(p)
    if p.is_file() and zipfile.is_zipfile(p):
        dest = tmp / p.stem
        with zipfile.ZipFile(p) as z:
            for n in z.namelist():                         # yol kaçışı olan girdi açılmaz
                if n.startswith("/") or ".." in Path(n).parts:
                    continue
                z.extract(n, dest)
        p = dest
    if (p / "rapor.json").is_file() or (p / "envanter_ozet.json").is_file():
        return p
    for cand in sorted(p.rglob("rapor.json")) + sorted(p.rglob("envanter_ozet.json")):
        return cand.parent
    raise FileNotFoundError(f"rapor.json / envanter_ozet.json bulunamadı: {p}")


def _json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _num(s) -> str:
    return str(s if s is not None else "")


def summarize(folder: Path) -> dict[str, dict[str, str]]:
    """{bölüm: {anahtar: değer}} — karşılaştırmada kullanılan özet (çalıştırmaya özgü alanlar hariç)."""
    out: dict[str, dict[str, str]] = {s: {} for s in SECTIONS}
    rep = _json(folder / "rapor.json") or {}
    inv = _json(folder / "envanter_ozet.json") or {}
    g = out["Genel"]
    for k in ("pcs7_family", "target"):
        if rep.get(k):
            g[k] = _num(rep[k])
    po = rep.get("po") or {}
    for k in ("as_po_meldom", "os_po"):
        if po.get(k) is not None:
            g[k] = _num(po[k])
    out["Genel değerlendirme"] = _table1(_json(folder / "report_ir.json"))
    for r in inv.get("current_state") or []:
        if len(r) >= 3 and (r[0], r[1]) not in _SKIP_STATE:
            key = f"{r[0]} / {r[1]}"
            out["Mevcut durum"][key] = (out["Mevcut durum"].get(key, "") + " | " if key in out["Mevcut durum"] else "") + str(r[2])
    for s in rep.get("stations") or []:
        cpus = ", ".join(f"{c[0]} {c[1]}".strip() for c in s.get("cpus") or [])
        cps = len(s.get("cps") or [])
        key = f"{s.get('name', '-')} [{s.get('project', '-')}]"
        out["Station"][key] = f"CPU: {cpus or '-'}; CP: {cps}; tür: {s.get('as_kind') or '-'}"
    for o in rep.get("os_projects") or []:
        info = o.get("info") or {}
        key = f"{info.get('project', '-')}/{info.get('mcp') or info.get('path', '-')}"
        out["OS"][key] = (f"rol: {o.get('role')}; lisans rolü: {o.get('license_role') or '-'}; ES: {o.get('in_es')}; "
                          f"custom picture: {info.get('custom_pictures')}")
    for b in rep.get("block_folders") or []:
        counts = b.get("counts") or {}
        if not counts:
            continue
        info = b.get("info") or {}
        cnt = " · ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        out["Block klasörü"][info.get("path", "-")] = (f"{b.get('as_label', '-')}; {cnt}; custom {len(b.get('custom_blocks') or [])}")
    for f in _json(folder / "findings.json") or []:
        key = f"{f.get('check_id')} · {f.get('scope') or '-'}"
        detail = re.sub(r"\s+", " ", str(f.get("detail", "")))[:160]
        val = f"{f.get('status', '')} / {f.get('severity', '')}: {detail}"
        out["Bulgu"][key] = (out["Bulgu"][key] + " || " + val) if key in out["Bulgu"] else val
    out["Teklif"] = _offer(folder / "teklif_proje.csv")
    qa = folder / "qa_report.md"
    if qa.is_file():
        m = re.search(r"Sonuç:\s*\**([^*\n]+)\**\s*—\s*([^\n]+)", qa.read_text(encoding="utf-8", errors="replace"))
        if m:
            out["QA"]["Sonuç"] = f"{m.group(1).strip()} — {m.group(2).strip()}"
    return out


def _table1(ir) -> dict[str, str]:
    """report_ir.json -> rapor Tablo 1 'Genel değerlendirme' satırları {Konu: 'Durum: Not'} (F-I/O notu gibi metin değişimleri
    fark'ta görünsün). report_ir yoksa / tablo yoksa boş."""
    found: dict[str, str] = {}

    def walk(x):
        if found:
            return
        if isinstance(x, dict):
            if "Genel değerlendirme" in str(x.get("caption", "")) and isinstance(x.get("rows"), list):
                for r in x["rows"]:
                    cells = [re.sub(r"\s+", " ", str(c.get("text", "") if isinstance(c, dict) else c)).strip()
                             for c in (r.get("cells") if isinstance(r, dict) else r) or []]
                    if cells and cells[0]:
                        key = cells[0]
                        val = ": ".join(x for x in (cells[1] if len(cells) > 1 else "", cells[2] if len(cells) > 2 else "") if x)
                        found[key] = (found[key] + " | " + val) if key in found else val
                return
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(ir or {})
    return found


def _offer(p: Path) -> dict[str, str]:
    """teklif_proje.csv (';' ayraçlı, başlık 'Position' satırı) -> {grup · MLFB/ürün: adet}."""
    if not p.is_file():
        return {}
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    hdr = next((i for i, r in enumerate(rows) if r and r[0].strip() == "Position"), None)
    if hdr is None:
        return {}
    h = [c.strip() for c in rows[hdr]]
    col = {n: h.index(n) for n in ("Item Group Number 1", "Product Description", "MLFB", "Qty") if n in h}
    out: dict[str, str] = {}
    for r in rows[hdr + 1:]:
        if not any(c.strip() for c in r):
            continue
        get = lambda n: r[col[n]].strip() if n in col and col[n] < len(r) else ""   # noqa: E731
        key = f"{get('Item Group Number 1')} · {get('MLFB') or get('Product Description')}"
        out[key] = get("Qty") or "-"
    return out


def diff(a: dict[str, dict[str, str]], b: dict[str, dict[str, str]]) -> list[Row]:
    rows: list[Row] = []
    for sec in SECTIONS:
        da, db = a.get(sec, {}), b.get(sec, {})
        for k in sorted(set(da) | set(db)):
            va, vb = da.get(k, ""), db.get(k, "")
            if va != vb:
                rows.append(Row(sec, k, va, vb))
    return rows


def compare_outputs(a: Path, b: Path) -> tuple[list[Row], dict]:
    with tempfile.TemporaryDirectory() as td:
        fa, fb = _resolve(Path(a), Path(td) / "a"), _resolve(Path(b), Path(td) / "b")
        sa, sb = summarize(fa), summarize(fb)
    meta = {"a": str(a), "b": str(b), "sizes": {s: [len(sa.get(s, {})), len(sb.get(s, {}))] for s in SECTIONS}}
    return diff(sa, sb), meta


def _cell(s: str) -> str:
    return (s or "—").replace("|", "/").replace("\n", " ")


def render(rows: list[Row], meta: dict) -> str:
    lines = ["# Çıktı karşılaştırması", "", f"- **A:** {meta['a']}", f"- **B:** {meta['b']}", ""]
    if not rows:
        lines.append("**Fark yok:** karşılaştırılan tüm bölümler aynı.")
        return "\n".join(lines) + "\n"
    lines += ["| Bölüm | A kayıt | B kayıt | Fark |", "|---|---|---|---|"]
    for s in SECTIONS:
        n = sum(1 for r in rows if r.section == s)
        sa, sb = meta["sizes"][s]
        lines.append(f"| {s} | {sa} | {sb} | {n} |")
    for s in SECTIONS:
        sec = [r for r in rows if r.section == s]
        if not sec:
            continue
        lines += ["", f"## {s} ({len(sec)})", "", "| Anahtar | Durum | A | B |", "|---|---|---|---|"]
        for r in sec:
            lines.append(f"| {_cell(r.key)} | {r.kind} | {_cell(r.a)} | {_cell(r.b)} |")
    return "\n".join(lines) + "\n"


def write_outputs(rows: list[Row], meta: dict, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "cikti_farki.md"
    md.write_text(render(rows, meta), encoding="utf-8")
    (out_dir / "cikti_farki.json").write_text(
        json.dumps({"meta": meta, "rows": [asdict(r) | {"kind": r.kind} for r in rows]}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    return md


__all__ = ["Row", "SECTIONS", "summarize", "diff", "compare_outputs", "render", "write_outputs"]
