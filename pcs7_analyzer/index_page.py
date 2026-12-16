"""
Çıktı klasörünün giriş sayfası: index.html.

Her modda (analiz, envanter, keşif, paket, karşılaştırma) cli.run sonunda yazılır. Sadece klasördeki dosyalardan
beslenir (rapor.json, findings.json, report_ir.json, envanter_ozet.json): hangi mod çalışmış olursa olsun aynı kod.
İçerik: ne analiz edildi (kaynak, tarih, boyut), 5 satırlık proje özeti, üretilen dosyalar + ne işe yaradıkları,
geliştiriciye gönderilebilecek (maskeli) tanı dosyaları.
"""
from __future__ import annotations

import html
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import __version__
from .confirm import HEADING

INDEX = "index.html"
INV_SUMMARY = "envanter_ozet.json"
STATUSES = ("BLOCKER", "RİSK", "BİLGİ", "VERİ YOK")

# (dosya / glob, grup, açıklama). Sıra = sayfadaki sıra.
FILES = [
    ("envanter.html", "Önce bakın", "Mevcut durum: versiyonlar, library'ler, hardware, OS projeleri (değerlendirme yok)"),
    ("yol_haritasi.html", "Önce bakın", "Yol haritası: upgrade için adım adım ne yapılmalı"),
    ("rapor.html", "Önce bakın", "Çalışma raporu (mühendis): tüm bulgular, kaynaklar, açık konular, ekler"),
    ("rapor.docx", "Müşteri / teklif", "Müşteri raporu (Word template'iyle): özet, envanter, riskler"),
    ("rapor.xlsx", "Müşteri / teklif", "Analiz Excel'i: AS envanteri, HW modüller, custom block'lar, OS/WinCC, farklar"),
    ("teklif_taslak.xlsx", "Müşteri / teklif", "Teklif taslağı: fiyatlama şablonu doldurulmuş (şablon verilmediyse şablonsuz taslak): MLFB / adet / açıklama, mühendislik, teknik açıklamalar; fiyat yok"),
    ("teklif_dayanak.xlsx", "Müşteri / teklif", "Teklif dayanağı: her satırın nedeni + Finding ID, risk girdileri, teyit edilecek noktalar"),
    ("teklif_proje.csv", "Müşteri / teklif", "Teklif ürün kalemleri, şablondaki Proje sayfası CSV biçiminde (';' ayraçlı, içe aktarma için)"),
    ("envanter.xlsx", "Detay", "Envanter Excel'i: backup'taki her şey sayfa sayfa (Mevcut durum ilk sayfa)"),
    ("semboller.xlsx", "Detay", "Symbol table'lar (tüm semboller) ve sembol kontrolleri"),
    ("fark.xlsx", "Detay", "Karşılaştırma: iki backup arasındaki farklar + hangisi baz alınmalı"),
    ("fark.md", "Detay", "Karşılaştırma özeti (metin)"),
    ("*_paket.zip", "Detay", "Paket: analiz için gereken dosyalar (müşteri verisi içerir; paylaşmadan önce veri kullanım kurallarını kontrol edin)"),
    ("kesif.md", "Detay", "Keşif: backup klasör yapısı (proje, block klasörü, HW, OS)"),
    ("qa_report.md", "Detay", "Rapor kalite kontrolü (HATA varsa raporu müşteriye göndermeden düzeltin)"),
    ("revizyon.md", "Detay", "Revizyon: önceki rapora göre yeni / kapanan / değişen bulgular"),
    ("rapor.md", "Detay", "Çalışma raporunun Markdown hali"),
    ("yol_haritasi.md", "Detay", "Yol haritasının Markdown hali"),
    ("findings.json", "Detay", "Bulgular (BLOCKER / RİSK / BİLGİ / VERİ YOK) — makine okunur"),
    ("rapor.json", "Detay", "Analiz verisinin tamamı — makine okunur"),
    ("report_ir.json", "Detay", "Rapor modeli (profil, bölümler, istatistik) — makine okunur"),
    ("log.txt", "Detay", "Çalışma günlüğü: uyarılar, hatalar (müşteri dosya yolları içerir)"),
    ("unknown.log", "Detay", "Okunamayan / analiz edilemeyen dosyalar (müşteri dosya yolları içerir)"),
    ("yapi_tanisi.txt", "Geliştiriciye gönder", "Yapı tanısı: DBF alan adları ve kayıt sayıları, isimler maskeli"),
    ("blockmap_tanisi.txt", "Geliştiriciye gönder", "Block klasörü ↔ AS zinciri tanısı, isimler maskeli"),
]
GROUPS = ("Önce bakın", "Müşteri / teklif", "Detay", "Geliştiriciye gönder")


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _size(n) -> str:
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):          # 1000 tabanı: rapor / envanterdeki 'N.NN GB' ile aynı
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.2f} {unit}"
        n /= 1000
    return ""


def write_inventory_summary(inv, out_dir: Path) -> Path | None:
    """Envanterin 'Mevcut durum' satırlarını envanter_ozet.json'a yazar (index.html için; değerlendirme içermez)."""
    try:
        d = getattr(inv, "discovery", None)
        rows = []
        try:
            rows = [list(map(str, r[:3])) for r in inv.sheet("Mevcut durum").rows]
        except (StopIteration, AttributeError):
            pass
        fa = getattr(inv, "folder_as", {}) or {}
        quality = _inventory_quality(inv, fa)
        view = inv.confirm_view() if hasattr(inv, "confirm_view") else list(getattr(inv, "confirm", []) or [])   # birleşik liste
        data = {"source": _leaf(getattr(inv, "source", "")), "created": str(getattr(inv, "created", "")),
                "quality": quality,
                "n_files": getattr(d, "n_files", None), "total_bytes": getattr(d, "total_bytes", None),
                "current_state": rows, "warnings": len(getattr(inv, "warnings", []) or []),
                "confirm_count": len(view),
                "confirm_topics": [str(getattr(c, "topic", "")) for c in view]}
        p = Path(out_dir) / INV_SUMMARY
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return p
    except Exception:  # noqa: BLE001 - özet dosyası olmazsa index daha az bilgiyle yazılır
        return None


def _cpu_name(mlfb: str) -> str:
    """CPU adı yoksa MLFB'den model adı ('CPU 315-2 PN/DP'; parantez açıklaması yok); bilinmiyorsa MLFB."""
    try:
        from .hw_view import model_of
        name = re.sub(r"\s*\(.*?\)\s*$", "", model_of(mlfb) or "").strip()
    except Exception:  # noqa: BLE001
        name = ""
    return name or str(mlfb or "")


def _scan_sure(inv, stale: set) -> int:
    """.s7h taramasından gelen station'lardan kesin olanlar (analizdeki `quality.station_sure` ile aynı kural): projenin
    okunan .s7h dosyalarının hepsi HOBJECT1 station adına eşleniyor (`inv.s7h_station`) ve CPU okundu. `_scan_stations`
    ile aynı gruplama (proje başına bir giriş)."""
    from .inventory import SRC_S7H, hw_kind
    names = getattr(inv, "s7h_station", {}) or {}
    by: dict = {}
    for proj, rel, method, mlfb, _fw, _n in getattr(inv, "hw_scan", []) or []:
        if method != SRC_S7H or proj in stale:
            continue
        d = by.setdefault(proj, {"rels": set(), "cpu": False})
        d["rels"].add(rel)
        d["cpu"] = d["cpu"] or hw_kind(mlfb) == "CPU"
    return sum(1 for d in by.values() if d["cpu"] and d["rels"] and all(names.get(r) for r in d["rels"]))


def _inventory_quality(inv, fa: dict) -> dict:
    """Analizdeki `quality.compute` ile aynı tanım: dolu (FB / FC / DB ... içeren) block klasörleri, yalnız OB olanlar ve
    library projeleri paydadan hariç; HW = export + hOmSave7 ağacı + .s7h taraması station'ları."""
    from .quality import is_filled, is_ob_only
    data = [(i, bf) for i, bf in (getattr(inv, "block_data", []) or []) if not getattr(i, "is_library", False)]
    filled = [(i, bf) for i, bf in data if is_filled(bf)]
    counted = [i.path for i, bf in filled if not is_ob_only(bf)]
    if not getattr(inv, "block_data", None):          # eski envanter nesnesi: klasör ↔ AS eşlemesinden
        counted = list(fa)
    hw_sure = hw_total = 0
    try:
        from .inventory import _scan_stations, _stale_dirs, _unread_stations
        stale, _ = _stale_dirs(inv)
        exp = getattr(inv, "hw_stations", []) or []
        tree = [t for t in (getattr(inv, "hw_tree_stations", []) or []) if t.project not in stale]
        hw_total = len(exp) + len(tree) + len(_scan_stations(inv, stale)) + len(_unread_stations(inv, stale))
        hw_sure = len(exp) + sum(1 for t in tree if getattr(t, "sure", False)) + _scan_sure(inv, stale)
    except Exception:  # noqa: BLE001 - HW sayısı yoksa satır yazılmaz
        pass
    return {"hw_sure": hw_sure, "hw_total": hw_total,
            "folders_sure": sum(1 for p in counted if p in fa and "ÇIKARIM" not in str(fa[p])),
            "folders_total": len(counted),
            "folders_empty": sum(1 for i in (getattr(getattr(inv, "discovery", None), "block_folders", []) or [])
                                 if i.is_empty and not i.is_library) + len(data) - len(filled),
            "folders_ob_only": int(getattr(inv, "ob_only_n", 0) or 0) + len(filled) - len(counted),
            "confirm": len(inv.confirm_view() if hasattr(inv, "confirm_view") else (getattr(inv, "confirm", []) or [])),
            "warnings": len(getattr(inv, "warnings", []) or [])}


def _state_rows(inv: dict | None, section: str) -> list[list[str]]:
    return [r for r in (inv or {}).get("current_state", []) if r and r[0] == section]


def _state_value(inv: dict | None, section: str, topic: str) -> str:
    return next((r[2] for r in _state_rows(inv, section) if len(r) > 2 and r[1] == topic), "")


def summary_lines(out_dir: Path) -> list[str]:
    """5 satır: PCS 7 versiyonu, AS + CPU, OS projeleri, özel / custom block, BLOCKER / RİSK sayıları."""
    out_dir = Path(out_dir)
    rep = _load(out_dir / "rapor.json")
    inv = _load(out_dir / INV_SUMMARY)
    fnd = _load(out_dir / "findings.json")
    ir = _load(out_dir / "report_ir.json")
    lines = []

    # 1) PCS 7 versiyonu
    ver = ""
    if isinstance(rep, dict) and rep.get("pcs7_family") and rep.get("pcs7_family_confidence") == "high":
        ver = str(rep["pcs7_family"])
    ver = ver or _state_value(inv, "Yazılım", "PCS 7")          # envanter: library / STEP 7 / WinCC kaynağıyla
    if not ver and isinstance(rep, dict) and rep.get("pcs7_family"):
        ver = f"{rep['pcs7_family']} (teyit edilecek)"
    if ver == "tespit edilemedi":
        ver = ""
    if ver or rep or inv:
        lines.append(f"PCS 7 versiyonu: {ver or 'tespit edilemedi'} (proje dosyalarından)")

    # 2) AS + CPU tipleri
    if isinstance(rep, dict) and rep.get("stations"):
        cpus = Counter()
        for st in rep["stations"]:
            for c in st.get("cpus") or []:
                c = list(c) + ["", "", ""]
                cpus[" ".join(x for x in (c[2] or _cpu_name(c[0]), c[1]) if x)] += 1
        cpu_txt = ", ".join(f"{k} ×{n}" if n > 1 else k for k, n in cpus.most_common()) or "CPU tespit edilemedi"
        n_unread = sum(1 for st in rep["stations"] if st.get("kind") == "hobject")
        lines.append(f"AS: {len(rep['stations'])} station — {cpu_txt}"
                     + (f" ({n_unread} station'ın HW'si okunamadı)" if n_unread else ""))
    elif _state_rows(inv, "Hardware"):
        hw = [r for r in _state_rows(inv, "Hardware") if r[1] != "-"]
        cpus = Counter(r[2].split(",")[0].split(";")[0].strip() for r in hw if "CPU" in r[2])
        cpu_txt = ", ".join(f"{k} ×{n}" if n > 1 else k for k, n in cpus.most_common()) or "CPU tespit edilemedi"
        lines.append(f"AS: {len(hw)} station / proje — {cpu_txt}" if hw else "AS: HW bilgisi bulunamadı")
    elif rep or inv:
        lines.append("AS: HW bilgisi bulunamadı")

    # 3) OS projeleri
    roles = Counter()
    n_copies = 0
    if isinstance(rep, dict) and rep.get("os_projects"):
        ops = [o for o in rep["os_projects"] if isinstance(o, dict)]
        es_any = any(o.get("in_es") for o in ops)          # rapor 'Mevcut mimari' gibi: OS PC kopyaları rol sayımına girmez
        n_copies = sum(1 for o in ops if es_any and o.get("in_es") is False)
        roles = Counter(("single station" if o.get("license_role") == "single" else str(o.get("role") or "?"))
                        for o in ops if not (es_any and o.get("in_es") is False))
    elif _state_rows(inv, "OS"):
        for r in _state_rows(inv, "OS"):   # 'OS server' / 'OS client' ... ; değer 'N proje …' ile başlayabilir
            m = re.match(r"\s*(\d+) proje", r[2] if len(r) > 2 else "")
            roles[(r[1].replace("OS ", "", 1).strip() or "?")] += int(m.group(1)) if m else 1
    if roles:
        known = [(k, n) for k, n in roles.most_common() if k != "?" and not k.endswith("?")]
        line = f"OS projeleri: {sum(roles.values())}"        # rolü belirsiz olanlar dökümde yok (teyit sayısına girer)
        lines.append(line + (f" ({', '.join(f'{k} {n}' for k, n in known)})" if known else "")
                     + (f" + {n_copies} OS PC kopyası" if n_copies else ""))
    elif rep or inv:
        lines.append("OS projeleri: bulunamadı")

    # 4) Dikkat edilecek block
    special = _state_value(inv, "Library", "Dikkat edilecek block")
    if special:
        lines.append(f"Dikkat edilecek block: {special.split(' -> ')[0]}")
    elif isinstance(rep, dict) and rep.get("block_folders") is not None:
        n = sum(len(b.get("custom_blocks") or []) for b in rep["block_folders"])
        lines.append(f"Custom block: {n} ({len(rep['block_folders'])} block klasörü)")

    # 5) Bulgular
    by = Counter()
    if isinstance(fnd, list):
        # doğrulanmamış bulgular teyit sayısında (rapor 'Bulgu durumu' ile aynı sayım; iki yerde sayılmaz)
        by = Counter(str(x.get("status")) for x in fnd if isinstance(x, dict) and x.get("status") and not _unverified(x))
    elif isinstance(ir, dict):
        by = Counter((ir.get("stats") or {}).get("by_status") or {})
    if fnd is not None or ir is not None:
        lines.append("Bulgular: " + " · ".join(f"{s} {by.get(s, 0)}" for s in STATUSES))
    elif inv:
        lines.append("Bulgular: değerlendirme yapılmadı (sadece envanter)")

    # 6) Teyit edilecek noktalar: doğrulanamayan bulgular + envanter maddeleri
    n_rep, n_inv = confirm_parts(out_dir)
    if n_rep + n_inv:
        lines.append(f"Teyit edilecek noktalar: {n_rep + n_inv}"
                     + (f" (analiz raporu {n_rep}, envanter {n_inv})" if n_rep and n_inv else ""))

    # 7) Veri kalitesi (analiz: report_ir.json, yoksa envanter_ozet.json)
    q = (ir or {}).get("quality") if isinstance(ir, dict) else None
    if not isinstance(q, dict) and isinstance(inv, dict):
        q = inv.get("quality")
    if isinstance(q, dict):
        from .quality import line as quality_line
        ql = quality_line(q, with_confirm=False)       # teyit sayısı yukarıdaki satırda (tek sayı)
        if ql:
            lines.append(ql)
    return lines


def dimension_lines(out_dir: Path) -> list[str]:
    """Genel hüküm + 10 boyut durumu (rapor.json 'readiness', `report.verdict_state` ile aynı kaynak; son 4 boyut kesittir ve
    hükmü etkilemez, Backup confidence düz etiket: Tam / Büyük kısmı / Kısmen / Yetersiz). summary_lines'a girmez:
    özet satır sayısı sabit kalır. rapor.json yoksa / alan yoksa boş."""
    rep = _load(Path(out_dir) / "rapor.json")
    rd = rep.get("readiness") if isinstance(rep, dict) else None
    if not isinstance(rd, dict) or not rd.get("dimensions"):
        return []
    out = [f"Genel hüküm: {rd.get('state') or 'belirlenemedi'}"]
    out += [f"{x.get('dimension')}: {x.get('state')}" for x in rd["dimensions"] if isinstance(x, dict)]
    return out


def _unverified(x) -> bool:
    """findings.json kaydı teyit listesinde mi (ana tabloda değil): confidence low / assumption, VERİ YOK hariç."""
    return (isinstance(x, dict) and x.get("status") != "VERİ YOK"
            and (x.get("confidence") == "low" or x.get("assumption") is True))


def confirm_count(out_dir: Path) -> int:
    """Teyit edilecek noktalar: analiz raporunun teyit bölümü + envanter teyit sayfası (`confirm_parts` toplamı)."""
    return sum(confirm_parts(out_dir))


def _topic_key(t) -> str:
    return re.sub(r"\s+", " ", str(t or "").strip().lower().rstrip(":"))


def _report_confirm_topics(ir: dict) -> set:
    """report_ir.json 'Teyit edilecek noktalar' bölümündeki madde konuları ('**Konu:** ...' başlığı)."""
    out: set = set()
    for sec in ir.get("sections") or []:
        if not isinstance(sec, dict) or HEADING.lower() not in str(sec.get("title", "")).lower():
            continue
        for blk in sec.get("blocks") or []:
            for it in (blk.get("items") or []) if isinstance(blk, dict) else []:
                m = re.match(r"\*\*(.+?):?\*\*", str((it or {}).get("text", "")))
                if m:
                    out.add(_topic_key(m.group(1)))
    return out


def confirm_parts(out_dir: Path) -> tuple[int, int]:
    """(rapor, envanter): rapor = report_ir.json stats.confirm_count (yoksa findings.json'daki doğrulanmamış bulgular),
    envanter = envanter_ozet.json 'confirm_count'."""
    out_dir = Path(out_dir)
    fnd = _load(out_dir / "findings.json")
    inv = _load(out_dir / INV_SUMMARY)
    ir = _load(out_dir / "report_ir.json")
    a = b = 0
    stats = ir.get("stats") if isinstance(ir, dict) else None
    if isinstance(stats, dict) and isinstance(stats.get("confirm_count"), int):
        a = stats["confirm_count"]                     # rapor 'Teyit edilecek noktalar' bölümündeki madde sayısı
    elif isinstance(fnd, list):
        a = sum(1 for x in fnd if _unverified(x))
    if isinstance(inv, dict):
        try:
            b = int(inv.get("confirm_count") or 0)
        except (TypeError, ValueError):
            pass
        topics = inv.get("confirm_topics")
        if isinstance(topics, list) and topics and isinstance(ir, dict):
            seen = _report_confirm_topics(ir)           # aynı konu rapor bölümünde varsa envanterde ikinci kez sayılmaz
            b = sum(1 for t in topics if _topic_key(t) not in seen)
    return a, b


def _leaf(s) -> str:
    """Mutlak yol yerine sadece klasör / zip adı ('A ↔ B' karşılaştırma etiketinde her iki taraf ayrı)."""
    def one(x: str) -> str:
        x = x.strip().replace("\\", "/").rstrip("/")
        return x.rsplit("/", 1)[-1] or x
    return " ↔ ".join(one(p) for p in str(s or "").split(" ↔ "))


def _source_info(out_dir: Path, source) -> dict:
    info = _source_info_raw(out_dir, source)
    info["source"] = _leaf(info["source"])
    return info


def _source_info_raw(out_dir: Path, source) -> dict:
    rep = _load(out_dir / "rapor.json")
    inv = _load(out_dir / INV_SUMMARY)
    info = {"source": str(source or ""), "date": "", "size": ""}
    if isinstance(rep, dict):
        d = rep.get("discovery") or {}
        info["source"] = info["source"] or str(rep.get("source", ""))
        info["date"] = str(rep.get("created", ""))
        if d.get("n_files") is not None:
            info["size"] = f"{d['n_files']} dosya, {_size(d.get('total_bytes'))}"
    if isinstance(inv, dict):
        info["source"] = info["source"] or inv.get("source", "")
        info["date"] = info["date"] or inv.get("created", "")
        if not info["size"] and inv.get("n_files") is not None:
            info["size"] = f"{inv['n_files']} dosya, {_size(inv.get('total_bytes'))}"
    if not info["size"] and source and Path(source).is_file():
        try:
            info["size"] = _size(Path(source).stat().st_size)
        except OSError:
            pass
    info["date"] = info["date"].replace("T", " ") or f"{datetime.now():%Y-%m-%d %H:%M}"
    return info


def produced_files(out_dir: Path) -> list[tuple[str, str, str]]:
    """[(grup, dosya adı, açıklama)] sadece klasörde var olanlar."""
    out_dir = Path(out_dir)
    res = []
    for pat, group, desc in FILES:
        for p in sorted(out_dir.glob(pat)) if "*" in pat else [out_dir / pat]:
            if p.is_file():
                res.append((group, p.name, desc))
    return res


def next_steps(files: set[str], n_confirm: int = 0) -> list[str]:
    s = []
    if n_confirm and "envanter.html" in files:
        rep = "<a href=\"rapor.html\">rapor.html</a> ve " if "rapor.html" in files else ""      # maddelerin çoğu çalışma raporunda
        s.append(f"{HEADING} ({n_confirm}): {rep}<a href=\"envanter.html#teyit\">envanter.html</a> son bölümü; "
                 "Müşteri / Siemens / Ekip diye gruplu.")
    elif n_confirm and "rapor.html" in files:
        s.append(f"{HEADING} ({n_confirm}): <a href=\"rapor.html\">rapor.html</a>.")
    if "envanter.html" in files:
        s.append("Mevcut durumu kontrol edin: <a href=\"envanter.html\">envanter.html</a> (versiyon, library, hardware, OS).")
    if "yol_haritasi.html" in files:
        s.append("Upgrade yolunu okuyun: <a href=\"yol_haritasi.html\">yol_haritasi.html</a>.")
    if "rapor.html" in files:
        s.append("BLOCKER / RİSK bulgularını ve açık konuları inceleyin: <a href=\"rapor.html\">rapor.html</a>.")
    if "rapor.docx" in files:
        s.append("Müşteri raporunu gözden geçirin: <a href=\"rapor.docx\">rapor.docx</a>.")
    if "qa_report.md" in files:
        s.append("Göndermeden önce <a href=\"qa_report.md\">qa_report.md</a>'de HATA olmadığından emin olun.")
    return s


def _css() -> str:
    try:
        from .report import _css as report_css
        return report_css()
    except Exception:  # noqa: BLE001
        return "body{font-family:Segoe UI,Arial,sans-serif;background:#F3F3F0;color:#000028;margin:0}"


def render(out_dir: Path, source=None, mode: str = "analysis") -> str:
    out_dir = Path(out_dir)
    e = html.escape
    info = _source_info(out_dir, source)
    lines = summary_lines(out_dir)
    files = produced_files(out_dir)
    names = {n for _g, n, _d in files}
    mode_txt = {"analysis": "Upgrade analizi (PCS 7 V10.0 SP2) + envanter", "inventory": "Envanter (mevcut durum)",
                "discover": "Keşif (klasör yapısı)", "collect": "Paket", "compare": "Karşılaştırma"}.get(mode, mode)
    parts = [f"<!doctype html><html lang=\"tr\"><head><meta charset=\"utf-8\">"
             f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\"><title>PCS 7 Analiz Özeti</title>"
             f"<style>{_css()}\n.files td:first-child{{white-space:nowrap}} .summary li{{font-size:15px}}</style></head><body>",
             "<header><div class=\"topline\">SIMATIC PCS 7 · Upgrade ön değerlendirme</div>"
             f"<h1><b>Analiz özeti</b></h1><div class=\"sub\">{e(mode_txt)} · pcs7_analyzer {e(__version__)}</div></header>",
             "<main>",
             "<section><h2>Ne analiz edildi</h2><table><tbody>",
             f"<tr><th>Kaynak</th><td>{e(info['source']) or '-'}</td></tr>",
             f"<tr><th>Tarih</th><td>{e(info['date'])}</td></tr>",
             f"<tr><th>Boyut</th><td>{e(info['size']) or '-'}</td></tr>",
             f"<tr><th>Çıktı klasörü</th><td>{e(out_dir.resolve().name)}</td></tr>",
             "</tbody></table>",
             "<p class=\"note\">Backup sadece okundu; hiçbir dosyası değiştirilmedi ve hiçbir yere gönderilmedi. "
             "Bu klasördeki dosyalar müşteri verisi içerir (\"Geliştiriciye gönder\" grubu hariç).</p></section>"]
    if lines:
        parts.append("<section><h2>Proje özeti</h2><ul class=\"summary\">"
                     + "".join(f"<li>{e(x)}</li>" for x in lines) + "</ul></section>")
    dim = dimension_lines(out_dir)
    if dim:
        parts.append("<section><h2>Hazırlık boyutları</h2><ul class=\"summary\">"
                     + "".join(f"<li>{e(x)}</li>" for x in dim) + "</ul></section>")
    steps = next_steps(names, confirm_count(out_dir))
    if steps:
        parts.append("<section><h2>Sonraki adımlar</h2><ol>" + "".join(f"<li>{s}</li>" for s in steps) + "</ol></section>")
    for g in GROUPS:
        rows = [(n, d) for gg, n, d in files if gg == g]
        if not rows:
            continue
        intro = ("<p>Bir şey ters giderse sadece bu dosyaları geliştiriciye gönderin: isimler maskelidir, "
                 "müşteri verisi içermez. log.txt / unknown.log dosya yolu içerir, göndermeden önce bakın.</p>"
                 if g == "Geliştiriciye gönder" else "")
        parts.append(f"<section><h2>{e(g)}</h2>{intro}<table class=\"files\"><tbody>"
                     + "".join(f"<tr><td><a href=\"{e(n)}\">{e(n)}</a></td><td>{e(d)}</td></tr>" for n, d in rows)
                     + "</tbody></table></section>")
    parts.append(f"</main><footer>pcs7_analyzer {e(__version__)} · {datetime.now():%Y-%m-%d %H:%M}</footer></body></html>")
    return "\n".join(parts)


def write_index(out_dir: Path, source=None, mode: str = "analysis") -> Path:
    p = Path(out_dir) / INDEX
    p.write_text(render(out_dir, source, mode), encoding="utf-8")
    return p
