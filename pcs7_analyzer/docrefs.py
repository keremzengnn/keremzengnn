"""Siemens dokuman referanslarina sayfa numarasi ekler.

Veri: data/doc_pages.json {"[1]": {"9.5": 75, ...}} (tools/extract_section_pages.py, TOC'taki basili sayfa).
`page_for("[1]", "9.5.3")` -> 76; bolum yoksa ust bolume duser ('9.5.3' yok -> '9.5'); hic yoksa None.
`with_page("[1, Bölüm 9.5.3]")` -> "[1, Bölüm 9.5.3, s. 76]". Sayfa bulunamazsa metin degismez.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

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


def with_page(ref: str) -> str:
    """'[1, Bölüm 9.5.3]' / '[1] 9.5.3' / '[7] 7.3' / '[1, Bölüm 4.2, 9.8]' kalıplarına sayfa ekler."""
    return _PLAIN.sub(_plain, _BRACKET.sub(_bracket, ref))
