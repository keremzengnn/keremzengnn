"""Rapor QA kapısı (PROMPT_EK_RAPOR_KALITESI R8): üretilmiş çıktılar üzerinde otomatik kalite kontrolleri.

Girdi: rapor klasörü (report_ir.json, findings.json, rapor.md, rapor.docx, rapor.xlsx; olmayan atlanır, not düşülür).
Çıktı: `qa_report.md`; HATA varsa `python -m pcs7_analyzer qa <klasör>` çıkış kodu 1.
Kontroller tek listede (`QA_CHECKS`): yeni kontrol = bir fonksiyon + bir satır.
"""
from __future__ import annotations

import html
import json
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

HATA, UYARI = "HATA", "UYARI"
CELL_WORD_LIMIT = 25
# tek başına '?' (ör. "NetPro'da ? bağlantısına", "AS -> ?:") = boş değer yer tutucusu; soru cümlesi ('…mı?') değil
PLACEHOLDERS = re.compile(r"\b(TODO|TBD|FIXME|XXX|lorem ipsum|lorem)\b|(?<![\w/])N/A(?![\w/])|(?<=\s)\?(?=[\s'’:])", re.I)
EXCEL_ERRORS = ("#REF!", "#NAME?", "#DIV/0!", "#VALUE!", "#N/A", "#NUM!", "#NULL!")
SECRET_PATTERNS = [(re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "IP adresi"),
                   (re.compile(r"(?i)\b(password|passwd|şifre|parola)\s*[:=]\s*\S+"), "şifre")]
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
EXTRA_TEXTS = ("rapor.json", "rapor.html", "index.html", "yol_haritasi.html", "yol_haritasi.md", "envanter.html")
FORBIDDEN_MAX_PER_SOURCE = 8      # bir çıktıdan en fazla bu kadar yasak kalıp satırı raporlanır (kalanı özet)


@dataclass
class Issue:
    level: str
    check: str
    message: str
    where: str = ""


@dataclass
class QaInput:
    folder: Path
    ir: dict | None = None
    findings: list | None = None
    md: str | None = None
    docx: dict | None = None          # {"paras": [...], "tables": [...], "runs": [...]}
    xlsx: dict | None = None          # {sheet: [[cell, ...], ...]}
    texts: dict[str, str] = field(default_factory=dict)        # ek metin çıktıları (html / md), ham metin
    xlsx_other: dict[str, dict] = field(default_factory=dict)  # ek Excel çıktıları (envanter.xlsx)
    offer: dict | None = None         # teklif_taslak.xlsx (yalnız çelişki kontrolleri)
    forensic: dict | None = None      # forensic_coverage.json (isteğe bağlı; REASON_MISSING)
    missing: list[str] = field(default_factory=list)
    unreadable: dict[str, str] = field(default_factory=dict)   # dosya -> hata (bozuk çıktı: QA HATA)


# ---------------- okuma ----------------
def _read_docx(p: Path) -> dict:
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(p) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(f"{_W}body")
    runs, paras, tables = [], [], []
    for r in body.iter(f"{_W}r"):
        t = "".join(x.text or "" for x in r.iter(f"{_W}t"))
        rpr = r.find(f"{_W}rPr")
        runs.append({"text": t,
                     "highlight": rpr is not None and rpr.find(f"{_W}highlight") is not None,
                     "direct": [tag for tag in ("rFonts", "color", "sz")
                                if rpr is not None and rpr.find(f"{_W}{tag}") is not None]})
    for para in body.iter(f"{_W}p"):
        paras.append("".join(x.text or "" for x in para.iter(f"{_W}t")))
    for i, tbl in enumerate(body.iter(f"{_W}tbl")):
        trs = tbl.findall(f"{_W}tr")
        cells = [["\n".join("".join(x.text or "" for x in p.iter(f"{_W}t")) for p in tc.findall(f"{_W}p"))
                  for tc in tr.findall(f"{_W}tc")] for tr in trs]
        head = trs[0].find(f"{_W}trPr") if trs else None
        tables.append({"index": i + 1, "cells": cells,
                       "repeat_header": head is not None and head.find(f"{_W}tblHeader") is not None,
                       "cant_split": all(tr.find(f"{_W}trPr") is not None and
                                         tr.find(f"{_W}trPr").find(f"{_W}cantSplit") is not None for tr in trs[1:])})
    body_paras = ["".join(x.text or "" for x in p.iter(f"{_W}t")) for p in body.findall(f"{_W}p")]
    return {"runs": runs, "paras": paras, "body_paras": body_paras, "tables": tables}


def _read_xlsx(p: Path) -> dict:
    import xml.etree.ElementTree as ET
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    out = {}
    with zipfile.ZipFile(p) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.iter(f"{ns}t")) for si in sroot.findall(f"{ns}si")]
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        for sh in wb.iter(f"{ns}sheet"):
            target = targets.get(sh.get(f"{rel}id"), "")
            path = "xl/" + target.lstrip("/").removeprefix("xl/")
            root = ET.fromstring(z.read(path))
            rows = []
            for row in root.iter(f"{ns}row"):
                vals = []
                for c in row.findall(f"{ns}c"):
                    t = c.get("t")
                    if t == "inlineStr":
                        v = "".join(x.text or "" for x in c.iter(f"{ns}t"))
                    else:
                        ve = c.find(f"{ns}v")
                        v = ve.text if ve is not None else ""
                        if t == "s" and v:
                            v = shared[int(v)]
                    ref = re.match(r"[A-Z]+", c.get("r") or "")
                    if ref:     # boş hücreler yazılmaz: sütunu referanstan al (kaymasın)
                        ci = 0
                        for ch in ref.group():
                            ci = ci * 26 + ord(ch) - 64
                        vals += [""] * (ci - 1 - len(vals))
                    vals.append(v or "")
                rows.append(vals)
            out[sh.get("name")] = rows
    return out


def load(folder: Path) -> QaInput:
    folder = Path(folder)
    q = QaInput(folder)

    def opt(name, fn):
        p = folder / name
        if not p.exists():
            q.missing.append(name)
            return None
        try:
            return fn(p)
        except Exception as e:  # noqa: BLE001 - bozuk çıktı (ör. geçersiz XML'li docx) QA'yı durdurmaz, HATA olur
            q.unreadable[name] = f"{type(e).__name__}: {e}"
            return None
    q.ir = opt("report_ir.json", lambda p: json.loads(p.read_text(encoding="utf-8")))
    q.findings = opt("findings.json", lambda p: json.loads(p.read_text(encoding="utf-8")))
    q.md = opt("rapor.md", lambda p: p.read_text(encoding="utf-8"))
    q.docx = opt("rapor.docx", _read_docx)
    q.xlsx = opt("rapor.xlsx", _read_xlsx)
    p = folder / "forensic_coverage.json"       # isteğe bağlı (yoksa 'missing' notu düşülmez)
    if p.exists():
        try:
            q.forensic = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            q.unreadable["forensic_coverage.json"] = f"{type(e).__name__}: {e}"
    # isteğe bağlı çıktılar (yoksa 'missing' notu düşülmez): yasak kalıp taramasına girer
    for name in EXTRA_TEXTS:
        p = folder / name
        if p.exists():
            try:
                q.texts[name] = p.read_text(encoding="utf-8", errors="replace")
            except Exception as e:  # noqa: BLE001
                q.unreadable[name] = f"{type(e).__name__}: {e}"
    p = folder / "envanter.xlsx"
    if p.exists():
        try:
            q.xlsx_other["envanter.xlsx"] = _read_xlsx(p)
        except Exception as e:  # noqa: BLE001
            q.unreadable["envanter.xlsx"] = f"{type(e).__name__}: {e}"
    p = folder / "teklif_taslak.xlsx"         # yalnız çelişki kontrolleri okur (AS / H sayısı, safety maddesi)
    if p.exists():
        try:
            q.offer = _read_xlsx(p)
        except Exception as e:  # noqa: BLE001
            q.unreadable["teklif_taslak.xlsx"] = f"{type(e).__name__}: {e}"
    return q


def _glossary() -> dict:
    p = Path(__file__).with_name("data") / "glossary.json"
    return json.loads(p.read_text(encoding="utf-8"))


def _texts(q: QaInput):
    """(yer, metin) çiftleri: rapor.md satırları + Word paragrafları."""
    if q.md:
        for i, line in enumerate(q.md.splitlines(), 1):
            yield f"rapor.md:{i}", line
    if q.docx:
        for i, p in enumerate(q.docx["paras"], 1):
            yield f"rapor.docx ¶{i}", p


# ---------------- kontroller ----------------
def qa_placeholders(q):
    for where, t in _texts(q):
        m = PLACEHOLDERS.search(t)
        if m:
            yield Issue(HATA, "PLACEHOLDER", f"yer tutucu metin: '{m.group()}'", where)


def qa_actions(q):
    for f in q.findings or []:
        if f.get("status") in ("BLOCKER", "RİSK") and not f.get("action"):
            yield Issue(HATA, "NO_ACTION", f"{f.get('fid') or f.get('check_id')}: {f.get('status')} bulgunun aksiyonu yok",
                        "findings.json")


def qa_glossary(q):
    bad = _glossary().get("forbidden_translations", {})
    for where, t in _texts(q):
        low = t.lower()
        for k, v in bad.items():
            if re.search(rf"(?<!\w){re.escape(k)}", low):
                yield Issue(HATA, "GLOSSARY", f"yasak çeviri '{k}' -> '{v}' kullanılmalı", where)


def qa_counts(q):
    """IR stats == findings.json == Excel 'Bulgular' (durum bazında)."""
    sources = {}
    if q.findings is not None:
        # doğrulanmamış (ÇIKARIM) bulgular ana çıktılarda yok: teyit bölümünde; sayıma girmez
        sources["findings.json"] = Counter(f.get("status") for f in q.findings if f.get("guven") != "ÇIKARIM")
    if q.ir is not None:
        st = q.ir.get("stats", {})
        c = Counter(st.get("by_status", {}))
        if st.get("not_checked"):
            c["VERİ YOK"] = st["not_checked"]
        sources["report_ir.json"] = c
    if q.xlsx and "Bulgular" in q.xlsx:
        rows = q.xlsx["Bulgular"]
        col = rows[0].index("Durum") if rows and "Durum" in rows[0] else 2
        sources["rapor.xlsx/Bulgular"] = Counter(r[col] for r in rows[1:] if len(r) > col and r[col])
    if len(sources) < 2:
        return
    names = list(sources)
    ref = sources[names[0]]
    for n in names[1:]:
        if +sources[n] != +ref:
            yield Issue(HATA, "COUNTS", f"bulgu sayıları tutmuyor: {names[0]} {dict(sorted(ref.items()))} ≠ "
                                        f"{n} {dict(sorted(sources[n].items()))}", n)


def qa_unreadable(q):
    for name, err in q.unreadable.items():
        yield Issue(HATA, "UNREADABLE", f"çıktı dosyası okunamadı / bozuk ({err[:200]})", name)


def qa_highlight(q):
    """Word'de sarı highlight kullanılmaz (teyit bölümü dahil)."""
    if not q.docx:
        return
    hl = [r["text"] for r in q.docx["runs"] if r["highlight"] and r["text"].strip()]
    if hl:
        yield Issue(HATA, "HIGHLIGHT", f"{len(hl)} metin sarı highlight'lı (ilk: '{hl[0][:60]}')", "rapor.docx")


def qa_direct_format(q):
    if not q.docx:
        return
    n = Counter(t for r in q.docx["runs"] for t in r["direct"])
    if n:
        yield Issue(HATA, "DIRECT_FORMAT", f"şablon stili yerine doğrudan biçim (run): {dict(n)}", "rapor.docx")


def qa_excel_errors(q):
    for sheet, rows in (q.xlsx or {}).items():
        for i, r in enumerate(rows, 1):
            for v in r:
                if str(v).strip() in EXCEL_ERRORS:
                    yield Issue(HATA, "EXCEL_ERROR", f"formül hatası {v}", f"rapor.xlsx/{sheet} satır {i}")


def qa_empty_sections(q):
    for s in (q.ir or {}).get("sections", []):
        if s.get("title") and not s.get("blocks"):
            yield Issue(HATA, "EMPTY_SECTION", f"boş bölüm: '{s['title']}'", "report_ir.json")


def qa_omitted_blocker(q):
    ids = {f.get("fid") for f in q.findings or [] if f.get("status") == "BLOCKER"}
    for o in (q.ir or {}).get("omitted", []):
        if o.get("finding_id") in ids:
            yield Issue(HATA, "OMITTED_BLOCKER", f"BLOCKER rapora girmedi: {o['finding_id']}", "report_ir.json")


def qa_mask(q):
    if (q.ir or {}).get("profile") != "musteri":
        return
    for where, t in _texts(q):
        for rx, what in SECRET_PATTERNS:
            if rx.search(t):
                yield Issue(HATA, "MASK", f"maskelenmemiş {what}", where)


def qa_cell_words(q):
    if not q.docx:
        return
    for t in q.docx["tables"]:
        over = [c for row in t["cells"][1:] for c in row if len(c.split()) > CELL_WORD_LIMIT]
        if over:
            yield Issue(UYARI, "CELL_WORDS", f"Tablo {t['index']}: {len(over)} hücre > {CELL_WORD_LIMIT} kelime "
                                             f"(en uzun {max(len(c.split()) for c in over)})", "rapor.docx")


def qa_table_layout(q):
    if not q.docx:
        return
    for t in q.docx["tables"]:
        if len(t["cells"]) > 1 and not t["repeat_header"]:
            yield Issue(UYARI, "TABLE_HEADER", f"Tablo {t['index']}: başlık satırı tekrar etmiyor", "rapor.docx")
        if len(t["cells"]) > 1 and not t["cant_split"]:
            yield Issue(UYARI, "TABLE_SPLIT", f"Tablo {t['index']}: satır sayfa arasında bölünebilir", "rapor.docx")


def qa_repeats(q):
    if not q.docx:
        return
    # tablo hücreleri hariç (aynı değerin farklı satırlarda geçmesi normal)
    seen = Counter(p.strip() for p in q.docx.get("body_paras", []) if len(p.split()) >= 6)
    for s, n in sorted(seen.items()):
        if n > 1:
            yield Issue(UYARI, "REPEAT", f"aynı cümle {n} kez: '{s[:70]}'", "rapor.docx")


_CONFIRM_H = re.compile(r"(?i)<h[1-6][^>]*>\s*(?:Teyit edilecek noktalar|Teyit edilecekler)\b")


def _plain(raw: str, name: str) -> str:
    """Taranacak düz metin: html etiketsiz; teyit bölümü (başlıktan sonrası) hariç."""
    if name.endswith(".html"):
        if name in ("rapor.html", "envanter.html"):     # index / yol haritası: bölüm yok, sadece bağlantı metni (FORBIDDEN izin verir)
            m = _CONFIRM_H.search(raw)
            raw = raw[:m.start()] if m else raw
        raw = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
        return html.unescape(re.sub(r"<[^>]+>", " ", raw))
    from .confirm import HEADING
    out = []
    for line in raw.splitlines():
        if line.strip().lstrip("#").strip() == HEADING and line.lstrip().startswith("#"):
            break
        out.append(line)
    return "\n".join(out)


# confirm.FORBIDDEN tek tanım; kullanıcı çıktısında ek olarak 'kanıt' etiketi de yasak
# (findings.json / yapi_tanisi / blockmap_tanisi / unknown.log / log.txt taranmaz: dahili).
_REMOVED_ITEMS = (r"Aynı projenin farklı tarihli backup|PC hardware|SIMATIC Logon|Arşiv yapısı|OS PC'den alınmış|"
                  r"CFC / SFC chart verisi|DIAGNOSTICS \(SQL ERRORLOG")      # kullanıcı kararıyla çıkarılan yeterlilik / açık konu maddeleri
_EXTRA_FORBIDDEN = re.compile(r"kanıt|" + _REMOVED_ITEMS, re.IGNORECASE)
_JSON_FORBIDDEN = re.compile(r"teyit edilmeli", re.IGNORECASE)     # rapor.json: ham durum eki


def qa_forbidden_words(q):
    """Kullanıcı çıktılarında belirsizlik dili yok (confirm.FORBIDDEN); 'Teyit edilecek noktalar' bölümü / sayfası hariç."""
    from .confirm import FORBIDDEN, HEADING, SHEET_ANALYSIS, SHEET_INVENTORY
    FORBIDDEN_ALL = re.compile(FORBIDDEN.pattern + "|" + _EXTRA_FORBIDDEN.pattern, FORBIDDEN.flags)

    def scan(where: str, text: str, pat=None):
        n = 0
        for m in (pat or FORBIDDEN_ALL).finditer(text):
            n += 1
            if n <= FORBIDDEN_MAX_PER_SOURCE:
                s = text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")
                yield Issue(HATA, "FORBIDDEN_WORDS", f"yasak kalıp '{m.group()}': …{s.strip()}…", where)
        if n > FORBIDDEN_MAX_PER_SOURCE:
            yield Issue(HATA, "FORBIDDEN_WORDS", f"{n - FORBIDDEN_MAX_PER_SOURCE} yasak kalıp daha", where)

    skip = {SHEET_ANALYSIS.lower(), SHEET_INVENTORY.lower()}

    def scan_xlsx(fname: str, book: dict):
        for sheet, rows in book.items():
            if sheet.lower() in skip:
                continue
            yield from scan(f"{fname}/{sheet}", "\n".join(" | ".join(str(v) for v in r) for r in rows))
    if q.md:
        yield from scan("rapor.md", _plain(q.md, "rapor.md"))
    if q.docx:
        paras = q.docx["paras"]
        cut = next((i for i, p in enumerate(paras) if p.strip() == HEADING), len(paras))
        yield from scan("rapor.docx", "\n".join(paras[:cut]))     # tablo hücreleri paragraflara dahildir
    if q.xlsx:
        yield from scan_xlsx("rapor.xlsx", q.xlsx)
    for name, book in q.xlsx_other.items():
        yield from scan_xlsx(name, book)
    for name, raw in q.texts.items():
        if name == "rapor.json":
            yield from scan(name, raw, _JSON_FORBIDDEN)
        else:
            yield from scan(name, _plain(raw, name))


_SOURCE_BAD = re.compile(r"[A-Za-z]:[\\/]|\\\\|AppData|_MEI\d*", re.IGNORECASE)


def qa_source_paths(q):
    """Kaynak sütununda mutlak yol (C:\\, AppData, _MEI) yok: dosya adı / doküman adı (+ doküman sayfa no 's. 38' serbest)."""
    for f in q.findings or []:
        if not isinstance(f, dict):
            continue
        for s in f.get("sources", []) or []:
            m = _SOURCE_BAD.search(str(s))
            if m:
                yield Issue(HATA, "SOURCE_PATH", f"Kaynak'ta mutlak yol / sayfa no '{m.group()}': {str(s)[:80]}",
                            f"findings.json {f.get('fid') or f.get('check_id', '')}")
    for name, book in [("rapor.xlsx", q.xlsx or {}), *[(n, b) for n, b in q.xlsx_other.items()]]:
        for sheet, rows in book.items():
            if not rows:
                continue
            cols = [i for i, h in enumerate(rows[0]) if str(h).strip() == "Kaynak"]
            for r in rows[1:]:
                for i in cols:
                    m = _SOURCE_BAD.search(str(r[i])) if i < len(r) else None
                    if m and sheet in ("Bulgular", "Lisans_Upgrade", "Teklif_Girdileri", "Backup_Yeterlilik"):
                        yield Issue(HATA, "SOURCE_PATH", f"Kaynak sütununda mutlak yol / sayfa no '{m.group()}': {str(r[i])[:80]}",
                                    f"{name}/{sheet}")


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def qa_duplicate_as(q):
    """Aynı station / AS iki kez yazılmaz: Word tablolarında ('AS' sütunlu) ve Excel 'AS_Envanter'."""
    for t in (q.docx or {}).get("tables", []):
        cells = t["cells"]
        if not cells or not cells[0] or cells[0][0].strip() != "AS":
            continue
        dup = [k for k, n in Counter(_norm_key(r[0]) for r in cells[1:] if r and r[0].strip() not in ("", "-", "—")).items() if n > 1]
        if dup:
            yield Issue(HATA, "DUPLICATE_AS", f"Tablo {t['index']}: yinelenen AS satırı: {', '.join(sorted(dup)[:5])}", "rapor.docx")
    rows = (q.xlsx or {}).get("AS_Envanter") or []
    dup = [k for k, n in Counter(_norm_key(r[0]) for r in rows[1:] if r and str(r[0]).strip()).items() if n > 1]
    if dup:
        yield Issue(HATA, "DUPLICATE_AS", f"yinelenen AS satırı: {', '.join(sorted(dup)[:5])}", "rapor.xlsx/AS_Envanter")


_NO_AS_ASSURANCE = re.compile(r"Upgrade'i engelleyen bir blok, library veya hardware bulunmadı|Tüm modüller .{0,40}Released Modules "
                              r"listesinde|Değişim gerekmiyor", re.I)


def qa_os_only_assurance(q):
    """AS verisi hiç yoksa (HW station ve block klasörü 0) rapor 'engelleyici yok / modüller uygun' diyemez:
    kontrol edilmemiş alan için güvence verilmez; 'AS verisi yok' ifadesi bulunmalı."""
    st = (q.ir or {}).get("stats") or {}
    if not q.ir or st.get("stations") != 0 or st.get("block_folders") != 0:
        return
    for where, t in _texts(q):
        m = _NO_AS_ASSURANCE.search(t)
        if m:
            yield Issue(HATA, "OS_ONLY_ASSURANCE", f"AS verisi yokken güvence ifadesi: '{m.group()[:60]}'", where)
    alltext = "\n".join(t for _, t in _texts(q))
    if alltext and "AS verisi yok" not in alltext:
        yield Issue(HATA, "OS_ONLY_ASSURANCE", "AS verisi yok ama raporda 'AS verisi yok, AS kontrolleri yapılmadı' ifadesi yok",
                    "rapor.md" if q.md else "rapor.docx")
    for t in (q.docx or {}).get("tables", []):
        h = t["cells"][0] if t["cells"] else []
        if h[:2] == ["MP", "OS / PC yapısı"] and len(t["cells"]) == 1:
            yield Issue(HATA, "OS_ONLY_ASSURANCE", f"Tablo {t['index']}: OS tablosu boş", "rapor.docx")


_BARE_MLFB = re.compile(r"^6(ES7|GK7|AV\d|SL3|SE6)[\s\d\w-]{6,}$", re.I)


def _mlfb_ok_header(h: str) -> bool:
    return "mlfb" in h.lower()


def qa_bare_mlfb(q):
    """Etiketsiz (açıklamasız) MLFB: Word'de MLFB sütunu dışında çıplak MLFB hücresi; Excel'de MLFB sütunlu tabloda
    Model ve Tür ikisi de boş olan satır."""
    for t in (q.docx or {}).get("tables", []):
        cells = t["cells"]
        if not cells:
            continue
        for row in cells[1:]:
            for ci, c in enumerate(row):
                head = cells[0][ci] if ci < len(cells[0]) else ""
                if _BARE_MLFB.match(c.strip()) and not _mlfb_ok_header(head):
                    yield Issue(HATA, "BARE_MLFB", f"Tablo {t['index']}: açıklamasız MLFB '{c.strip()[:30]}' ('{head}' sütunu)",
                                "rapor.docx")
    books = [("rapor.xlsx", q.xlsx or {})] + list(q.xlsx_other.items())
    for name, book in books:
        for sheet, rows in book.items():
            if not rows:
                continue
            hdr = [str(h) for h in rows[0]]
            im = next((i for i, h in enumerate(hdr) if _mlfb_ok_header(h) and "goods" not in h.lower() and "online" not in h.lower()), None)
            ia = [i for i, h in enumerate(hdr) if h.startswith("Model") or h == "Tür"]
            if im is None or not ia:
                continue
            for r in rows[1:]:
                if im < len(r) and r[im].strip() not in ("", "-") and all(i >= len(r) or r[i].strip() in ("", "-") for i in ia):
                    yield Issue(HATA, "BARE_MLFB", f"etiketsiz MLFB satırı: {r[im][:30]}", f"{name}/{sheet}")


_FID = re.compile(r"\bF-\d{3,}\b")


def qa_word_cell_cut(q):
    """Word bulgu tablosu: aksiyon hücresinde Finding ID kaybolmaz, hücre yarım parantezle / virgülle bitmez (cümle ortası kesme)."""
    for t in (q.docx or {}).get("tables", []):
        cells = t["cells"]
        if not cells or not cells[0] or cells[0][-1].strip() != "Aksiyon (sorumlu)":
            continue
        for row in cells[1:]:
            if not _FID.search(row[-1]):
                yield Issue(HATA, "WORD_CELL_CUT", f"Tablo {t['index']}: '{row[0][:30]}' satırında Finding ID yok", "rapor.docx")
            for c in row:
                body = _FID.sub("", c).strip().rstrip("[], ")
                if c.count("(") > c.count(")") or body.endswith(("(", ",", ";", ":")):
                    yield Issue(HATA, "WORD_CELL_CUT", f"Tablo {t['index']}: hücre cümle ortasında kesilmiş: '{c[-40:]}'", "rapor.docx")


def qa_status_labels(q):
    """Durum etiketleri tek kümeden (readiness.FINDING_STATUSES) ve aynı bulgu için JSON / Excel'de aynı."""
    from .readiness import FINDING_STATUSES
    ok = set(FINDING_STATUSES)
    js = {f.get("fid"): f.get("status") for f in q.findings or [] if isinstance(f, dict) and f.get("fid")}
    for f in q.findings or []:
        if isinstance(f, dict) and f.get("status") not in ok:
            yield Issue(HATA, "STATUS_LABEL", f"bilinmeyen durum etiketi '{f.get('status')}'", "findings.json")
    for s in ((q.ir or {}).get("stats") or {}).get("by_status", {}):
        if s not in ok:
            yield Issue(HATA, "STATUS_LABEL", f"bilinmeyen durum etiketi '{s}'", "report_ir.json")
    rows = (q.xlsx or {}).get("Bulgular") or []
    if rows and "Durum" in rows[0] and "ID" in rows[0]:
        i_s, i_id = rows[0].index("Durum"), rows[0].index("ID")
        for r in rows[1:]:
            if len(r) <= max(i_s, i_id) or not r[i_s]:
                continue
            if r[i_s] not in ok:
                yield Issue(HATA, "STATUS_LABEL", f"bilinmeyen durum etiketi '{r[i_s]}'", "rapor.xlsx/Bulgular")
            elif r[i_id] in js and js[r[i_id]] != r[i_s]:
                yield Issue(HATA, "STATUS_LABEL", f"{r[i_id]}: findings.json '{js[r[i_id]]}' ≠ Excel '{r[i_s]}'", "rapor.xlsx/Bulgular")


# ---------------- çelişki kontrolleri (aynı olgu iki çıktıda / iki bölümde farklı söylenmez) ----------------
def _rapor_json(q) -> dict:
    try:
        r = json.loads(q.texts.get("rapor.json") or "{}")
    except ValueError:
        return {}
    return r if isinstance(r, dict) else {}


def _all_lines(q):
    """(yer, metin): rapor.md satırları, Word paragrafları + tablo hücreleri, teklif / envanter Excel hücreleri."""
    yield from _texts(q)
    for t in (q.docx or {}).get("tables", []):
        for row in t["cells"]:
            yield f"rapor.docx Tablo {t['index']}", " | ".join(row)
    for name, book in [("rapor.xlsx", q.xlsx or {})] + list(q.xlsx_other.items()) + [("teklif_taslak.xlsx", q.offer or {})]:
        for sheet, rows in book.items():
            for r in rows:
                yield f"{name}/{sheet}", " | ".join(str(c) for c in r)


_AS_ARCH = re.compile(r"AS:\**\s*(\d+) station \(H: (\d+), H olmayan: \d+\)")
_AS_QUOTE = re.compile(r"AS \(HW station\)\s*\|\s*(\d+) station, (\d+) H-system")
_AS_OFFER = re.compile(r"\b(\d+) AS \((\d+) H\)")


def qa_contra_as_count(q):
    """AS / H-system sayısı tek: 'Mevcut mimari', 'Teklif için girdiler' ve teklif taslağı (Mühendislik) aynı sayıyı yazar."""
    seen: dict[tuple, str] = {}
    for where, t in _all_lines(q):
        for rx in (_AS_ARCH, _AS_QUOTE, _AS_OFFER):
            for m in rx.finditer(t):
                seen.setdefault((int(m.group(1)), int(m.group(2))), where)
    if len(seen) > 1:
        yield Issue(HATA, "CONTRA_AS_COUNT", "AS / H sayısı çıktılar arasında farklı: "
                    + "; ".join(f"{n} AS, {h} H ({w})" for (n, h), w in sorted(seen.items())))


_AS_TOTAL_MD = re.compile(r"\*\*AS:\*\*\s*(\d+) station\b")              # rapor 'Mevcut mimari'
_AS_TOTAL_INDEX = re.compile(r"\bAS:\s*(\d+) station\b")                 # index.html özet satırı
_AS_TOTAL_OFFER = re.compile(r"—\s*(\d+) AS\b")                          # teklif Mühendislik: 'upgrade — 2 AS (1 H), …'


def qa_contra_as_total(q):
    """Toplam AS sayısı tek: rapor 'Mevcut mimari', index.html özeti ve teklif Mühendislik açıklaması aynı sayıyı yazar
    (H sayısı yazılmayan '2 AS' satırları da; qa_contra_as_count yalnız '(N H)' biçimini karşılaştırır)."""
    seen: dict[int, str] = {}
    for where, t in _texts(q):
        if where.startswith("rapor.md"):
            for m in _AS_TOTAL_MD.finditer(t):
                seen.setdefault(int(m.group(1)), where)
    idx = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", q.texts.get("index.html", ""))))
    for m in _AS_TOTAL_INDEX.finditer(idx):
        seen.setdefault(int(m.group(1)), "index.html")
    for r in (q.offer or {}).get("Mühendislik", []):
        for m in _AS_TOTAL_OFFER.finditer(" | ".join(str(c) for c in r)):
            seen.setdefault(int(m.group(1)), "teklif_taslak.xlsx/Mühendislik")
    if len(seen) > 1:
        yield Issue(HATA, "CONTRA_AS_TOTAL", "Toplam AS sayısı çıktılar arasında farklı: "
                    + "; ".join(f"{n} AS ({w})" for n, w in sorted(seen.items())))


_NO_BLOCKER = re.compile(r"engelleyen bir (?:blok|block), library (?:veya|ve) hardware bulunmadı|engelleyici (?:bulgu )?yok", re.I)


def qa_contra_blocker(q):
    """Doğrulanmış BLOCKER varken 'engelleyen ... bulunmadı / engelleyici yok' cümlesi yazılmaz."""
    n = sum(1 for f in q.findings or [] if isinstance(f, dict) and f.get("status") == "BLOCKER" and f.get("guven") != "ÇIKARIM")
    if not n:
        return
    for where, t in _texts(q):
        m = _NO_BLOCKER.search(t)
        if m:
            yield Issue(HATA, "CONTRA_BLOCKER", f"{n} BLOCKER bulgu var ama metin: '{m.group()}'", where)


_SAFETY = re.compile(r"safety imza|safety acceptance|F program şifresi|F-@ chart|collective signature|re-validation", re.I)


def qa_contra_fsystem(q):
    """F-System yoksa (block klasörlerinde F-System özelliği ve F bulgusu yok) safety / F program maddesi yazılmaz
    (rapor, Word, teklif Teknik Açıklamalar)."""
    rep = _rapor_json(q)
    if not rep:
        return
    has_f = (any("F-System" in (b.get("features") or []) for b in rep.get("block_folders") or [] if isinstance(b, dict))
             or "F-System" in (rep.get("global_features") or [])
             or any(str(f.get("check_id", "")).startswith(("LIB_F", "HW_F")) for f in q.findings or [] if isinstance(f, dict)))
    if has_f:
        return
    for where, t in _all_lines(q):
        m = _SAFETY.search(t)
        if m:
            yield Issue(HATA, "CONTRA_FSYSTEM", f"F-System yok ama safety maddesi var: '{m.group()}'", where)


def _md_section_items(md: str, heading: str) -> int | None:
    lines = md.splitlines()
    try:
        i = next(k for k, x in enumerate(lines) if x.strip() == f"## {heading}")
    except StopIteration:
        return None
    n = 0
    for x in lines[i + 1:]:
        if x.startswith("#"):
            break
        n += x.startswith("- ")
    return n


def qa_contra_confirm_count(q):
    """'Teyit edilecek noktalar' sayısı tek: rapor.md bölümü = report_ir stats.confirm_count = quality.confirm = index.html."""
    from .confirm import HEADING
    vals: dict[str, int] = {}
    st = (q.ir or {}).get("stats") or {}
    if isinstance(st.get("confirm_count"), int):
        vals["report_ir.json stats"] = st["confirm_count"]
    qual = (q.ir or {}).get("quality") or {}
    if isinstance(qual.get("confirm"), int):
        vals["report_ir.json quality"] = qual["confirm"]
    if q.md:
        n = _md_section_items(q.md, HEADING)
        if n is not None:
            vals["rapor.md"] = n
    m = re.search(r"Teyit edilecek noktalar: (\d+)(?: \(analiz raporu (\d+), envanter (\d+)\))?", q.texts.get("index.html", ""))
    if m and m.group(2) is not None:
        vals["index.html (analiz raporu)"] = int(m.group(2))
    if len(set(vals.values())) > 1:
        yield Issue(HATA, "CONTRA_CONFIRM_COUNT", "teyit madde sayısı tutmuyor: "
                    + ", ".join(f"{k} {v}" for k, v in vals.items()))


def qa_contra_index_counts(q):
    """index.html 'Bulgular' satırı rapor 'Bulgu durumu' (report_ir stats) ile aynı (doğrulanmamışlar teyit sayısında)."""
    m = re.search(r"Bulgular: BLOCKER (\d+) · RİSK (\d+) · BİLGİ (\d+)", q.texts.get("index.html", ""))
    st = (q.ir or {}).get("stats") or {}
    if not m or "by_status" not in st:
        return
    ir = tuple(int(st["by_status"].get(k, 0)) for k in ("BLOCKER", "RİSK", "BİLGİ"))
    idx = tuple(int(x) for x in m.groups())
    if ir != idx:
        yield Issue(HATA, "CONTRA_INDEX_COUNTS", f"index.html BLOCKER/RİSK/BİLGİ {idx} ≠ report_ir.json {ir}", "index.html")


_LM_USED = re.compile(r"Logic Matrix(?: \([^)]*\))?:? kullanılıyor\b|^Logic Matrix\b.*\| Kullanılan$")   # 'kullanılıyorsa' değil


def qa_contra_logic_matrix(q):
    """Logic Matrix 'kurulu, kullanılmıyor' iken hiçbir çıktı 'kullanılıyor' / 'Kullanılan' demez."""
    st = [str(v.get("status", "")) for v in (_rapor_json(q).get("lm_status") or {}).values() if isinstance(v, dict)]
    if not st or not all(s.startswith("kurulu, kullanılmıyor") for s in st):
        return
    for where, t in _all_lines(q):
        m = _LM_USED.search(t)
        if m:
            yield Issue(HATA, "CONTRA_LOGIC_MATRIX", f"Logic Matrix kullanılmıyor ama: '{m.group()[:60]}'", where)


_ACCESSORY = re.compile(r"6ES7 ?960-1(?:AA|AB|BB)")


def qa_contra_accessory(q):
    """Aksesuar (H-Sync modülü / sync kablosu) 'bulunamadı' diye yazılmaz (HW_Ozet / envanter 'Aksesuar' der)."""
    for where, t in _all_lines(q):
        if _ACCESSORY.search(t) and re.search(r"\bbulunamadı\b|listede yok\b", t):
            yield Issue(HATA, "CONTRA_ACCESSORY", f"aksesuar 'bulunamadı' olarak yazılmış: '{t[:80]}'", where)


def qa_contra_clients(q):
    """Client grupları: envanter 'OS client' satırı ile rapor client grupları (rapor.json) aynı ayrımı yapar."""
    groups = [g for g in _rapor_json(q).get("client_groups") or [] if isinstance(g, dict)]
    rows = ((q.xlsx_other.get("envanter.xlsx") or {}).get("Mevcut durum") or [])
    val = next((str(r[2]) for r in rows if len(r) > 2 and r[1] == "OS client"), "")
    if not groups or not val or "+" in val.split("–")[0]:
        return
    leaf = lambda p: str(p).replace("\\", "/").rsplit("/", 1)[-1]      # noqa: E731
    names = {leaf(m) for g in groups for m in g.get("members") or []}
    m = re.match(r"\s*\d+ proje \(([^)]*)\)", val)
    if not m or {x.strip() for x in m.group(1).split(",")} != names:
        return                                   # farklı client kümesi (ör. OS PC kopyaları): karşılaştırılmaz
    inv_other = ({x.strip() for x in re.findall(r"([^,;:]+?) \(referansa göre", val.split("ayrı:", 1)[1])}
                 if "ayrı:" in val else set())
    rep_other = {leaf(mm) for g in groups if not g.get("is_reference") for mm in g.get("members") or []}
    if inv_other != rep_other:
        yield Issue(HATA, "CONTRA_CLIENTS", f"client grupları farklı: envanter ayrı {sorted(inv_other) or '-'} ≠ rapor "
                                            f"referans dışı {sorted(rep_other) or '-'}", "envanter.xlsx/Mevcut durum")


_OPC_SENTENCE = re.compile(r"OPC lisansı tek istasyon")
_OFFER_MODEL = re.compile(r"Mevcut (6ES7[ \d\w-]+?) (\S.*?) yerine")


def _offer_lines(q):
    for sheet, rows in (q.offer or {}).items():
        for r in rows:
            yield f"teklif_taslak.xlsx/{sheet}", " | ".join(str(c) for c in r)


def qa_contra_offer_opc(q):
    """Teklif: 'OPC lisansı tek istasyon' cümlesi yalnız OpenPCS 7 adedi belliyse (adet '-' / 'adet belirlenemedi' ise yazılmaz)."""
    lines = list(_offer_lines(q))
    sentence = next((w for w, t in lines if _OPC_SENTENCE.search(t)), None)
    if not sentence:
        return
    # Adet yalnız giriş sayfasının adet sütunundan okunur ('Qty' başlıklı Proje sayfası; yoksa 'Adet'). Ürün Listesi'ndeki
    # '-' değerleri fiyat formüllerinin boş sonucudur, adet değildir (gerçek çıktıda yanlış HATA'ya yol açtı).
    for want in ("qty", "adet"):
        for sheet, rows in (q.offer or {}).items():
            hdr_i = next((i for i, r in enumerate(rows[:10])
                          if any(str(c).strip().lower() == want for c in r) and any("mlfb" in str(c).lower() for c in r)), None)
            if hdr_i is None:
                continue
            qcol = next(j for j, c in enumerate(rows[hdr_i]) if str(c).strip().lower() == want)
            for r in rows[hdr_i + 1:]:
                t = " | ".join(str(c) for c in r)
                if "OpenPCS 7" not in t:
                    continue
                qty = str(r[qcol]).strip() if qcol < len(r) else ""
                if qty in ("", "-", "0") or "belirlenemedi" in qty:
                    yield Issue(HATA, "CONTRA_OFFER_OPC", "OPC cümlesi var ama OpenPCS 7 adedi belirsiz: " + t[:80], sentence)
                return
    for w, t in lines:                       # adet sütunu bulunamadıysa: Teyit sayfasında 'adet belirlenemedi' maddesi
        if "OpenPCS 7" in t and "adet belirlenemedi" in t:
            yield Issue(HATA, "CONTRA_OFFER_OPC", "OPC cümlesi var ama OpenPCS 7 adedi belirsiz: " + t[:80], sentence)
            return


def qa_contra_offer_model(q):
    """Teklifteki 'Mevcut <MLFB> <model> yerine' model adı, rapor / envanter Excel'indeki aynı MLFB satırlarında geçmeli."""
    others = [(n, b) for n, b in [("rapor.xlsx", q.xlsx or {})] + list(q.xlsx_other.items())]
    for where, t in _offer_lines(q):
        m = _OFFER_MODEL.search(t)
        if not m:
            continue
        mlfb, model = m.group(1).strip(), m.group(2).strip()
        key = mlfb.replace(" ", "")
        rows = [" | ".join(str(c) for c in r) for _n, b in others for rs in b.values() for r in rs
                if key in " | ".join(str(c) for c in r).replace(" ", "")]
        if rows and not any(model in r for r in rows):
            yield Issue(HATA, "CONTRA_OFFER_MODEL", f"{mlfb} model adı teklifte '{model}', rapor/envanterde farklı", where)


_CHART_STORE = re.compile(r"\d+ chart CFC · \d+ SFC · \d+ sistem\b")          # DOTS02 chart deposu (analyze.chart_store_text)
_CHART_STORE_CFC = re.compile(r"(\d+) chart CFC\b")                          # 'Chart' satırı (analyze.chart_store_text)
_CHART_CMT_CFC = re.compile(r"chart kaydı: (?:\d+ \(CFC (\d+)|(\d+) CFC\b)")  # CMT satırı (report.source_cmt_lines)
_CHART_LOADREFS = re.compile(r"\d+ sistem chart'ı")                           # LOADREFS '@' sistem chart (analyze.chart_text)


def qa_contra_chart_counts(q):
    """Chart sayısı tek kaynak: DOTS02 chart deposu okunduysa ('N chart CFC · M SFC · K sistem') LOADREFS sistem chart sayısı
    ('K sistem chart'ı') aynı çıktıda yazılmaz (gerçek çıktıda 101 ↔ 10 sistem chart'ı çelişkisi)."""
    store = lr = None
    for where, t in _all_lines(q):
        if store is None and _CHART_STORE.search(t):
            store = where
        m = _CHART_LOADREFS.search(t)
        if m and lr is None:
            lr = (where, m.group())
    if store and lr:
        yield Issue(HATA, "CONTRA_CHART_COUNTS", f"iki farklı chart sayısı: chart deposu (DOTS02) {store} ve LOADREFS "
                                                 f"'{lr[1]}' ({lr[0]})", lr[0])
    # 'Chart' satırı (N chart CFC · …) ↔ CMT satırı (chart kaydı: N CFC …): aynı çıktıda kullanıcı CFC sayısı aynı olmalı
    per: dict[str, list] = {}                      # yer -> [Chart satırı toplamları, CMT satırı toplamları] (satır başına)
    for where, t in _all_lines(q):
        where = re.split(r"[:/ ]", where, maxsplit=1)[0]          # dosya düzeyi: 'rapor.md:12' / 'rapor.docx Tablo 3' -> dosya adı
        a = [int(x) for x in _CHART_STORE_CFC.findall(t)]
        b = [int(x or y) for x, y in _CHART_CMT_CFC.findall(t)]
        if a:
            per.setdefault(where, [set(), set()])[0].add(sum(a))
        if b:
            per.setdefault(where, [set(), set()])[1].add(sum(b))
    for where, (st_n, cmt_n) in per.items():
        if st_n and cmt_n and st_n != cmt_n:
            yield Issue(HATA, "CONTRA_CHART_COUNTS", f"CFC chart sayısı çelişiyor: 'Chart' satırı {sorted(st_n)}, "
                                                     f"CMT satırı {sorted(cmt_n)} ({where})", where)
    yield from _contra_cfc_export(q)


_CMT_EXPORT = re.compile(r"CMT / Control Modules:\**\s.*?CFC export: (\d+) chart, (\d+) block")     # report.source_cmt_lines


def _contra_cfc_export(q):
    """CMT satırı 'CFC export: N chart, M block' ↔ envanter 'CFC export' sayfası (her satır bir (proje, hiyerarşi, chart)): aynı sayı."""
    cmt = []
    for where, t in _texts(q):
        m = _CMT_EXPORT.search(t)
        if m:
            cmt.append((where, int(m.group(1)), int(m.group(2))))
    rows = (q.xlsx_other.get("envanter.xlsx") or {}).get("CFC export")
    if not cmt or rows is None:
        return
    hi = next((i for i, r in enumerate(rows) if r[:3] == ["Proje", "Hiyerarşi", "Chart"] or (r and r[0] == "Proje" and "Chart" in r)), None)
    if hi is None:
        return
    head = rows[hi]
    body = [r for r in rows[hi + 1:] if any(str(c).strip() for c in r)]
    charts = len(body)
    bi = head.index("Block sayısı") if "Block sayısı" in head else None
    blocks = None
    if bi is not None:
        try:
            blocks = sum(int(float(r[bi])) for r in body if len(r) > bi and str(r[bi]).strip())
        except ValueError:
            blocks = None
    for where, n, b in cmt:
        if n != charts or (blocks is not None and b != blocks):
            yield Issue(HATA, "CONTRA_CHART_COUNTS", f"CMT satırı 'CFC export: {n} chart, {b} block' ↔ envanter 'CFC export' sayfası "
                                                     f"{charts} chart, {blocks if blocks is not None else '?'} block", where)


_ST_SEQ = re.compile(r"\bES \d+(?: \(redundant\))?(?: · [A-Za-z' -]+? \d+(?: \(redundant\))?)*")
_ST_PART = re.compile(r"(ES|Server|Standby|Single|Client) (\d+)")


def qa_contra_station_counts(q):
    """İstasyon sayıları (ES / Server / Standby / Single / Client) tek: rapor 'Mevcut mimari', envanter 'İstasyon
    sayıları' ve teklif Mühendislik açıklaması aynı sayıyı yazar (gerçek çıktıda ES 1 · Single 1 ↔ ES 2 · Single 9)."""
    seen: dict[tuple, str] = {}
    for where, t in _all_lines(q):
        for m in _ST_SEQ.finditer(t):
            key = tuple(sorted((k, int(n)) for k, n in _ST_PART.findall(m.group(0))))
            if key:
                seen.setdefault(key, where)
    if len(seen) > 1:
        yield Issue(HATA, "CONTRA_STATION_COUNTS", "İstasyon sayıları çıktılar arasında farklı: "
                    + "; ".join(" · ".join(f"{k} {n}" for k, n in key) + f" ({w})" for key, w in sorted(seen.items())))


_COV_HEAD = ("Alt sistem", "Beklenen konum", "Bulundu", "Okundu", "Eksik ve etkisi", "Dış girdi gerekir mi")
_COV_YN = ("Evet", "Kısmen", "Hayır")


def _cov_block(rows) -> list[list[str]]:
    """Sayfadaki 'Alt sistem' başlıklı tablo satırları (başlıktan sonra ilk boş satıra kadar)."""
    out, on = [], False
    for r in rows:
        cells = [str(c).strip() for c in r]
        if not on:
            on = tuple(cells[:6]) == _COV_HEAD
            continue
        if not any(cells):
            break
        out.append(cells)
    return out


def qa_coverage_table(q):
    """Backup kapsamı tablosu veriyle tutarlı: sütun değerleri Evet / Kısmen / Hayır ile başlar; Okundu 'Evet' iken Bulundu 'Hayır'
    olamaz; Bulundu / Okundu eksikse 'Eksik ve etkisi' dolu; Dış girdi 'Evet' ise Eksik dolu; rapor.xlsx ile envanter.xlsx aynı alt
    sistem için aynı Bulundu değerini yazar; dahili neden harfi / güven etiketi sayfada yok."""
    seen: dict[str, dict[str, list[str]]] = {}
    books = [("rapor.xlsx", (q.xlsx or {}).get("Backup_Yeterlilik")), ("envanter.xlsx", (q.xlsx_other.get("envanter.xlsx") or {}).get("Backup kapsamı"))]
    for name, rows in books:
        if rows is None:
            continue
        block = _cov_block(rows)
        if not block:
            yield Issue(HATA, "COVERAGE_TABLE", "Backup kapsamı tablosu (Alt sistem başlıklı) bulunamadı", name)
            continue
        names = [r[0] for r in block]
        if len(set(names)) != len(names):
            yield Issue(HATA, "COVERAGE_TABLE", "Alt sistem satırı tekrarlanıyor", name)
        for r in block:
            r = r + [""] * (6 - len(r))
            sub, _exp, found, read, miss, ext = r[:6]
            seen.setdefault(sub, {})[name] = [found, read]
            if not found.startswith(_COV_YN) or not read.startswith(_COV_YN):
                yield Issue(HATA, "COVERAGE_TABLE", f"{sub}: Bulundu / Okundu 'Evet', 'Kısmen' veya 'Hayır' ile başlamalı", name)
            if read.startswith("Evet") and found.startswith("Hayır"):
                yield Issue(HATA, "COVERAGE_TABLE", f"{sub}: Okundu 'Evet' iken Bulundu 'Hayır'", name)
            if (found.startswith(("Hayır", "Kısmen")) or read.startswith(("Hayır", "Kısmen"))) and miss in ("", "-"):
                yield Issue(HATA, "COVERAGE_TABLE", f"{sub}: bulunamayan / okunamayan alt sistemin eksik ve etkisi boş", name)
            if ext.startswith("Evet") and miss in ("", "-"):
                yield Issue(HATA, "COVERAGE_TABLE", f"{sub}: dış girdi gerekiyor ama eksik yazılmamış", name)
            if re.search(r"\b(HIGH|MEDIUM|LOW)\b|neden sınıfı|reason", " ".join(r), re.I):
                yield Issue(HATA, "COVERAGE_TABLE", f"{sub}: dahili güven / neden etiketi kullanıcı sayfasında", name)
    for sub, by in seen.items():
        if len(by) == 2 and by["rapor.xlsx"][0].split(" · ")[0] != by["envanter.xlsx"][0].split(" · ")[0]:
            yield Issue(HATA, "COVERAGE_TABLE", f"{sub}: Bulundu rapor.xlsx '{by['rapor.xlsx'][0]}' ↔ envanter.xlsx '{by['envanter.xlsx'][0]}'")


# ---------------- yasak iddialar (docs/PROMPT_KAPSAM.md §3: R2, R4, R7, R17, R18, R24) ----------------
# Her kalıp kullanıcı çıktısında YAZILMAMASI gereken bir iddiadır; kod yazmıyor, QA ileride yazılırsa yakalar.
CLAIM_PATTERNS = [
    ("R17", re.compile(r"62443[^.\n|]{0,60}\b(?:uyumlu|uyumludur|compliant|compliance|conform\w*|sertifikalı)\b"
                       r"|\b(?:uyumlu|compliant)\b[^.\n|]{0,40}62443", re.I),
     "IEC 62443 uyumluluğu backup'tan söylenemez"),
    ("R24", re.compile(r"Windows[^.\n|]{0,40}\b(?:çalışıyor|çalıştığı|çalıştığından)\b[^.\n|]{0,40}\b(?:desteklen\w*|uyumlu\w*)", re.I),
     "Windows çalışıyor diye platform desteklenir denmez"),
    ("R7", re.compile(r"\bbackup\b[^.\n|]{0,30}\b(?:online|çalışan)\s+(?:AS|PLC)\b[^.\n|]{0,30}\b(?:ile aynı|ile birebir|ile tutarlı|ile uyumlu)\b"
                      r"|\b(?:AS|PLC)(?:'(?:te|de)|’(?:te|de))?\s+(?:şu an\s+)?yüklü(?:dür)?\s+(?:program|block)\w*\s+backup(?:'|’)?\w*\s+ile aynı", re.I),
     "backup online PLC durumunu göstermez"),
    ("R4", re.compile(r"\bdiscontinued\b[^.\n|]{0,60}\b(?:uyumsuz\w*|desteklenmiyor|desteklenmez|upgrade edilemez)\b"
                      r"|\b(?:uyumsuz\w*)\b[^.\n|]{0,40}\bdiscontinued\b", re.I),
     "discontinued uyumsuz demek değildir"),
    ("R13", re.compile(r"\bkesintisiz\w*|\bstop[- ]?free\b|\bSTOP['’]?suz\w*|\bAS(?:['’]\w+)?\s+STOP\s+(?:olmadan|olmaz|yok)\b", re.I),
     "CPU / library / interface / download doğrulanmadan 'kesintisiz / stop-free' denmez"),
]
# R13 yasak iddiadır; reddi (örn. 'kesintisiz denmez', 'stop-free iddiası yapılmaz') iddia sayılmaz
_CLAIM_NEGATION = {"R13": re.compile(r"\b(?:denmez|denemez|söylenemez|yapılmaz|yazılmaz|değil|iddia\w*|doğrulan\w*|teyit)\b", re.I)}


def qa_claims(q):
    """Yasak iddia kalıpları (62443 uyumlu, Windows çalışıyor = desteklenir, backup = online AS, discontinued = uyumsuz)."""
    seen = Counter()
    for where, t in _all_lines(q):
        for rid, pat, why in CLAIM_PATTERNS:
            m = pat.search(t)
            neg = _CLAIM_NEGATION.get(rid)
            if m and neg is not None and neg.search(t):
                continue
            if m and seen[(rid, where.split("/")[0])] < 3:
                seen[(rid, where.split("/")[0])] += 1
                yield Issue(HATA, "CLAIM_" + rid, f"{why}: '{m.group()[:80]}'", where)


_NOT_FOUND = re.compile(r"\bbulunamadı\b|\blistede (?:yok|değil)\b", re.I)
_UNSUPPORTED = re.compile(r"\b(?:desteklenmiyor|desteklenmez|uyumsuz\w*)\b", re.I)


def qa_contra_not_found_unsupported(q):
    """R2: Released Modules'ta 'bulunamadı' ≠ 'desteklenmiyor': aynı cümle / hücre parçasında ikisi birden yazılmaz."""
    for where, t in _all_lines(q):
        for part in re.split(r"[.|;]\s*|\n", t):
            if _NOT_FOUND.search(part) and _UNSUPPORTED.search(part) and not re.search(r"\bdeğil\b", part):
                yield Issue(HATA, "CONTRA_NOT_FOUND_UNSUPPORTED", f"'bulunamadı' ve 'desteklenmiyor / uyumsuz' aynı yerde: '{part.strip()[:80]}'", where)
                break


_FW_UNKNOWN = re.compile(r"FW okunamadı", re.I)
_FW_OK = re.compile(r"Değişim gerekmiyor|\buyumlu\b(?! değil)|değişim gerekmez", re.I)


def qa_contra_fw_unknown(q):
    """R18: FW okunamadı olan modül satırı 'uyumlu / Değişim gerekmiyor' demez (tablo satırı = ' | ' ile birleşik hücreler)."""
    for where, t in _all_lines(q):
        if not t or "bulunamadı" in t:
            continue
        for part in t.split("\n"):
            if _FW_UNKNOWN.search(part) and _FW_OK.search(part) and not re.search(r"\b(?:denmez|denemez|değil|söylenemez)\b", part):
                yield Issue(HATA, "CONTRA_FW_UNKNOWN", f"FW okunamadı ama 'uyumlu / değişim gerekmiyor': '{part.strip()[:80]}'", where)
                break


def qa_zero_safety(q):
    """144 / 145: kapsamsız negatif / sıfır iddiası ('BATCH yok', 'PDM kullanılmıyor', 'F-System: yok', '0 script') yazılmaz.
    Doğru ifade: 'tespit edilmedi' (+ okunan kaynak sayısı) veya 'incelenmedi' (`negative.py`). Kapsam ifadeli cümle
    ('tüm HW export'larında', 'okunan klasörlerde', 'denmez') ve tablo hücreleri ('|' ile ayrık, hazırlayan modül kapsamı doğrular) hariç."""
    from .negative import absolute_claims
    seen = Counter()
    for where, t in _all_lines(q):
        for claim in absolute_claims(t or ""):
            key = where.split("/")[0].split(" ")[0]
            if seen[key] < 5:
                seen[key] += 1
                yield Issue(HATA, "ZERO_SAFETY", f"kapsamsız negatif / sıfır iddiası: '{claim[:80]}' "
                            "(doğrusu: 'tespit edilmedi' veya 'incelenmedi')", where)


def qa_reason_missing(q):
    """Her VERİ YOK / kapsam 'Hayır' satırında neden var: findings.json VERİ YOK (detay + dahili sınıf), forensic_coverage.json
    Var olmayan satır (sınıf + eksik), rapor.xlsx 'Bulgular' VERİ YOK satırı (detay), kapsam tablosu 'Hayır' satırı (eksik ve etkisi)."""
    for f in q.findings or []:
        if f.get("status") == "VERİ YOK" and not (str(f.get("detail", "")).strip() and f.get("reason_class")):
            yield Issue(HATA, "REASON_MISSING", f"{f.get('check_id')}: VERİ YOK ama neden / sınıf yok", "findings.json")
    for r in (q.forensic or {}).get("rows", []):
        if r.get("status") != "Var" and not (r.get("reason_class") and str(r.get("missing", "")).strip() not in ("", "-")):
            yield Issue(HATA, "REASON_MISSING", f"{r.get('subsystem')}: Var olmayan kapsam satırında neden / eksik yok",
                        "forensic_coverage.json")
    rows = (q.xlsx or {}).get("Bulgular") or []
    hdr = next((r for r in rows if "Durum" in r and "Detay" in r), None)
    if hdr:
        i_st, i_dt = hdr.index("Durum"), hdr.index("Detay")
        for r in rows:
            r = r + [""] * (len(hdr) - len(r))
            if r[i_st] == "VERİ YOK" and len(r[i_dt].replace("Kontrol edilemedi:", "").strip()) < 3:
                yield Issue(HATA, "REASON_MISSING", f"{r[1]}: VERİ YOK satırında neden yok", "rapor.xlsx/Bulgular")
    for name, book in (("rapor.xlsx", (q.xlsx or {}).get("Backup_Yeterlilik")),
                       ("envanter.xlsx", (q.xlsx_other.get("envanter.xlsx") or {}).get("Backup kapsamı"))):
        for r in _cov_block(book or []):
            r = r + [""] * (6 - len(r))
            if (r[2].startswith("Hayır") or r[3].startswith("Hayır")) and r[4] in ("", "-"):
                yield Issue(HATA, "REASON_MISSING", f"{r[0]}: kapsam 'Hayır' ama neden yok", name)


QA_CHECKS = [qa_unreadable,
             qa_placeholders, qa_actions, qa_glossary, qa_counts, qa_highlight, qa_direct_format, qa_excel_errors,
             qa_forbidden_words, qa_source_paths,
             qa_empty_sections, qa_omitted_blocker, qa_mask, qa_cell_words, qa_table_layout, qa_repeats,
             qa_duplicate_as, qa_os_only_assurance, qa_bare_mlfb, qa_word_cell_cut, qa_status_labels,
             # çelişki kontrolleri
             qa_contra_as_count, qa_contra_blocker, qa_contra_fsystem, qa_contra_confirm_count, qa_contra_index_counts,
             qa_contra_logic_matrix, qa_contra_accessory, qa_contra_clients,
             qa_contra_offer_opc, qa_contra_offer_model, qa_contra_station_counts, qa_contra_as_total, qa_contra_chart_counts, qa_coverage_table,
             qa_claims, qa_contra_not_found_unsupported, qa_contra_fw_unknown, qa_reason_missing, qa_zero_safety]


def run_qa(folder: Path) -> tuple[list[Issue], QaInput]:
    q = load(folder)
    issues: list[Issue] = []
    for chk in QA_CHECKS:
        try:
            issues += list(chk(q))
        except Exception as e:  # noqa: BLE001 - bir kontrolün hatası diğerlerini durdurmaz
            issues.append(Issue(UYARI, chk.__name__, f"kontrol çalışmadı ({type(e).__name__}: {e})"))
    return issues, q


def render(issues: list[Issue], q: QaInput) -> str:
    n = Counter(i.level for i in issues)
    lines = ["# QA raporu", "", f"Sonuç: **{'GEÇMEDİ' if n[HATA] else 'GEÇTİ'}** — {n[HATA]} hata, {n[UYARI]} uyarı", ""]
    if q.missing:
        lines += [f"Kontrol edilemeyen çıktı (dosya yok): {', '.join(q.missing)}", ""]
    if issues:
        lines += ["| Seviye | Kontrol | Mesaj | Yer |", "|---|---|---|---|"]
        for i in sorted(issues, key=lambda x: (x.level != HATA, x.check)):
            lines.append(f"| {i.level} | {i.check} | {i.message.replace('|', '/')} | {i.where} |")
    lines += ["", "Kontroller: " + ", ".join(c.__name__.removeprefix("qa_") for c in QA_CHECKS)]
    return "\n".join(lines) + "\n"


def write_report(folder: Path) -> tuple[Path, int]:
    """qa_report.md yazar; (yol, hata sayısı) döndürür."""
    issues, q = run_qa(folder)
    p = Path(folder) / "qa_report.md"
    p.write_text(render(issues, q), encoding="utf-8")
    return p, sum(1 for i in issues if i.level == HATA)


__all__ = ["run_qa", "write_report", "render", "Issue", "QA_CHECKS", "HATA", "UYARI"]
