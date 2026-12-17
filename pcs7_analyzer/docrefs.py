"""Siemens dokuman referanslarina sayfa numarasi ekler.

Veri: data/doc_pages.json {"[1]": {"9.5": 75, ...}} (tools/extract_section_pages.py, TOC'taki basili sayfa).
`page_for("[1]", "9.5.3")` -> 76; bolum yoksa ust bolume duser ('9.5.3' yok -> '9.5'); hic yoksa None.
`with_page("[1, Bölüm 9.5.3]")` -> "[1, Bölüm 9.5.3, s. 76]". Sayfa bulunamazsa metin degismez.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

DATA_FILE = Path(__file__).parent / "data" / "doc_pages.json"

_data: dict[str, dict[str, int]] | None = None


def use_data(data: dict[str, dict[str, int]] | None) -> None:
    """Test / ozel veri: None = dosyadan yeniden yukle."""
    global _data
    _data = data


def _load() -> dict[str, dict[str, int]]:
    global _data
    if _data is None:
        try:
            _data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _data = {}
    return _data


def _label(doc: str) -> str:
    doc = doc.strip()
    return doc if doc.startswith("[") else f"[{doc}]"


def page_for(doc: str, section: str) -> int | None:
    """Bolumun basili sayfa numarasi; en uzun eslesen on ek ('9.5.3' yoksa '9.5', sonra '9')."""
    table = _load().get(_label(doc))
    if not table:
        return None
    parts = section.strip().strip(".").split(".")
    while parts:
        page = table.get(".".join(parts))
        if page is not None:
            return page
        parts.pop()
    return None


_BRACKET = re.compile(r"\[(\d+),\s*((?:Bölüm|Böl\.|Kısım|Section)\s+)?(\d+(?:\.\d+)*(?:\s*,\s*\d+(?:\.\d+)*)*)\]")
_PLAIN = re.compile(r"\[(\d+)\]\s+(\d+(?:\.\d+)+)(?![\d.]*\w)(?!,\s*s\.)")


def _bracket(m: re.Match) -> str:
    doc, prefix, secs = m.group(1), m.group(2) or "", m.group(3)
    sections = [s.strip() for s in secs.split(",")]
    pages = [page_for(doc, s) for s in sections]
    if all(p is None for p in pages):
        return m.group(0)
    if len(sections) == 1:
        return f"[{doc}, {prefix}{sections[0]}, s. {pages[0]}]"
    parts = [f"{s}, s. {p}" if p is not None else s for s, p in zip(sections, pages)]
    return f"[{doc}, {prefix}" + "; ".join(parts) + "]"


def _plain(m: re.Match) -> str:
    page = page_for(m.group(1), m.group(2))
    return m.group(0) if page is None else f"{m.group(0)}, s. {page}"


@dataclass(frozen=True)
class DocRecord:
    """Madde 129: kaynak doküman kaydı. Alanlar dışarıdan gelir (KB / elle girilen); eksik alan boş kalır, uydurulmaz."""
    title: str = ""
    version: str = ""
    pub_date: str = ""
    doc_no: str = ""
    sios_id: str = ""
    section: str = ""
    page: int | None = None

    @classmethod
    def from_dict(cls, d: dict) -> "DocRecord":
        page = d.get("page")
        return cls(*(str(d.get(k) or "").strip() for k in ("title", "version", "pub_date", "doc_no", "sios_id", "section")),
                   page=page if isinstance(page, int) else None)

    def missing(self) -> list[str]:
        """Doldurulmamış kimlik alanları (rapor 'doküman lazım' notu için)."""
        return [k for k in ("title", "version", "pub_date", "doc_no", "sios_id") if not getattr(self, k)]

    def label(self) -> str:
        parts = [self.title or self.doc_no or "(adsız doküman)"]
        if self.version:
            parts.append(self.version)
        if self.doc_no and self.title:
            parts.append(self.doc_no)
        if self.section:
            parts.append(f"Bölüm {self.section}")
        if self.page is not None:
            parts.append(f"s. {self.page}")
        return ", ".join(parts)


_VER = re.compile(r"V\s?(\d+)(?:[._](\d+))?(?:[ _-]?SP(\d+))?", re.IGNORECASE)


def _ver_key(v: str) -> tuple[int, int, int] | None:
    m = _VER.search(v or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0)


def applies_to_target(rec: DocRecord, target: str) -> bool | None:
    """True: doküman sürümü hedefle aynı (major.minor + SP); False: farklı; None: sürüm/hedef bilinmiyor."""
    a, b = _ver_key(rec.version), _ver_key(target)
    if a is None or b is None:
        return None
    return a == b


def version_table(records: list[DocRecord], target: str) -> list[dict]:
    """Madde 129 sürüm tablosu satırları (başlık, sürüm, tarih, no, SIOS ID, bölüm/sayfa, hedefe uygunluk).
    Eski sürüm dokümanı sessizce kullanılmaz: durum 'hedef sürüm değil' olarak işaretlenir."""
    rows = []
    for r in records:
        ok = applies_to_target(r, target)
        rows.append({
            "title": r.title, "version": r.version, "pub_date": r.pub_date, "doc_no": r.doc_no,
            "sios_id": r.sios_id, "section": r.section, "page": r.page,
            "status": {True: "hedef sürümle aynı", False: "hedef sürüm değil", None: "sürüm teyidi için doküman lazım"}[ok],
        })
    return rows


@dataclass(frozen=True)
class Conflict:
    """Madde 130: SOURCE A, SOURCE B, CONFLICT, LIKELY REASON, RECOMMENDED AUTHORITY."""
    topic: str
    source_a: DocRecord
    value_a: str
    source_b: DocRecord
    value_b: str
    likely_reason: str
    authority: str          # 'A' | 'B' | '' (karar için doküman lazım)

    def authority_text(self) -> str:
        return {"A": self.source_a.label(), "B": self.source_b.label()}.get(self.authority, "doküman lazım")

    def conflict_text(self) -> str:
        return f"{self.topic}: A = {self.value_a}; B = {self.value_b}"


def _norm(v: str) -> str:
    return " ".join((v or "").lower().split())


def _reason(a: DocRecord, b: DocRecord) -> str:
    if a.version and b.version and _ver_key(a.version) != _ver_key(b.version):
        return "farklı doküman sürümleri"
    if a.title and b.title and _norm(a.title) != _norm(b.title):
        return "farklı doküman / bileşen kapsamı"
    return "kaynaklardan belirlenemedi, doküman lazım"


def find_conflicts(claims: Iterable[tuple[str, str, DocRecord]], target: str) -> list[Conflict]:
    """claims: (konu, değer, kaynak). Aynı konuda farklı değer veren kaynak çiftleri çelişki olarak listelenir;
    sessizce seçilmez. Otorite yalnız tam bir kaynak hedef sürümle eşleşiyorsa önerilir, aksi halde boş (doküman lazım).
    Konu anahtarı büyük/küçük harf ve boşluktan bağımsız; çıktı sırası girdi sırasına göre deterministik."""
    by_topic: dict[str, list[tuple[str, str, DocRecord]]] = {}
    for topic, value, src in claims:
        by_topic.setdefault(_norm(topic), []).append((topic.strip(), value.strip(), src))
    out: list[Conflict] = []
    for items in by_topic.values():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                (ta, va, sa), (_, vb, sb) = items[i], items[j]
                if _norm(va) == _norm(vb):
                    continue
                ma, mb = applies_to_target(sa, target), applies_to_target(sb, target)
                auth = "A" if (ma is True and mb is False) else "B" if (mb is True and ma is False) else ""
                out.append(Conflict(ta, sa, va, sb, vb, _reason(sa, sb), auth))
    return out


def with_page(ref: str) -> str:
    """'[1, Bölüm 9.5.3]' / '[1] 9.5.3' / '[7] 7.3' / '[1, Bölüm 4.2, 9.8]' kalıplarına sayfa ekler."""
    return _PLAIN.sub(_plain, _BRACKET.sub(_bracket, ref))
