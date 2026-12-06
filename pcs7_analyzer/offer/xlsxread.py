"""Ortak xlsx okuyucu (bağımlılıksız). `qa._read_xlsx` ile aynı mantık; ek olarak:

- gizli sayfalar ve fiyat sayfaları (Fiyatlar, Configurator_EM, Data, PMD Profili) varsayılan olarak ATLANIR (fiyat okunmaz);
- hücre adresi ile okuma (`read_cells`): {sayfa: {(sütun, satır): metin}}.
Formül hücrelerinde önbellekteki değer okunur (formül metni değil).
"""
from __future__ import annotations

import re
import unicodedata
import zipfile
from pathlib import Path

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PRICE_SHEETS = {"fiyatlar", "configurator_em", "data", "pmd profili"}


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", s or "").casefold().strip()


def col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def read_cells(path: Path, include_hidden: bool = False, include_price_sheets: bool = False) -> dict[str, dict[tuple[str, int], str]]:
    import xml.etree.ElementTree as ET
    out: dict[str, dict[tuple[str, int], str]] = {}
    with zipfile.ZipFile(path) as z:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            sroot = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = ["".join(t.text or "" for t in si.iter(f"{NS}t")) for si in sroot.findall(f"{NS}si")]
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        for sh in wb.iter(f"{NS}sheet"):
            name = sh.get("name") or ""
            if not include_price_sheets and norm(name) in PRICE_SHEETS:
                continue
            if not include_hidden and sh.get("state") in ("hidden", "veryHidden"):
                continue
            target = targets.get(sh.get(f"{REL}id"), "")
            path_in = "xl/" + target.lstrip("/").removeprefix("xl/")
            root = ET.fromstring(z.read(path_in))
            cells: dict[tuple[str, int], str] = {}
            for c in root.iter(f"{NS}c"):
                m = re.fullmatch(r"([A-Z]+)(\d+)", c.get("r") or "")
                if not m:
                    continue
                t = c.get("t")
                if t == "inlineStr":
                    v = "".join(x.text or "" for x in c.iter(f"{NS}t"))
                else:
                    ve = c.find(f"{NS}v")
                    v = ve.text if ve is not None and ve.text else ""
                    if t == "s" and v:
                        v = shared[int(v)]
                if v != "":
                    cells[(m.group(1), int(m.group(2)))] = v
            out[name] = cells
    return out


def read_xlsx(path: Path, **kw) -> dict[str, list[list[str]]]:
    """{sayfa: satırlar} (boş hücreler '' ile doldurulur: sütunlar kaymaz); qa._read_xlsx ile aynı biçim."""
    res: dict[str, list[list[str]]] = {}
    for name, cells in read_cells(path, **kw).items():
        by_row: dict[int, dict[int, str]] = {}
        for (col, r), v in cells.items():
            by_row.setdefault(r, {})[col_index(col)] = v
        res[name] = [[row.get(i, "") for i in range(1, max(row) + 1)] for _r, row in sorted(by_row.items())]
    return res
