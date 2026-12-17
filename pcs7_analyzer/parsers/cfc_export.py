"""CFC export CSV okuyucusu (`<MP>_<Proje>_<hiyerarşi>_<chart>_PS.csv` ve `..._B.csv`, Global klasörü).

PS dosyası: chart / block / I/O parametre satırları. B dosyası: chart başına block satırları.
Başlık ADLA eşlenir (sütun sırası varsayılmaz); bilinmeyen başlık uyarı olur; zorunlu başlık (Hierarchy / Chart / Block)
yoksa dosya 'tanındı, okunamadı' sayılır. Streaming okuma (csv); kodlama: UTF-16 / UTF-8 BOM, aksi halde UTF-8 denenir,
olmazsa latin1.

GİZLİLİK: chart / block adı ve değerler yalnız envanter Excel'ine gider (`per_chart`); tanı dosyasına yalnız başlık adları,
sayılar ve değer şekilleri girer.
"""
from __future__ import annotations

import codecs
import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

PS_COLUMNS = ("Hierarchy", "Chart", "Block", "I/O name", "I/O comment", "Value", "Unit", "Interconnection", "Signal",
              "Identifier", "Text 0", "Text 1", "Invisible", "Watched", "Enumeration", "Data type", "I/O", "Block type",
              "I/O type")
B_COLUMNS = ("Hierarchy", "Chart", "Block", "Block comment", "Create block icon", "Block icon", "OCM possible",
             "Readback allowed", "Block group", "Block type")
_REQUIRED = ("hierarchy", "chart", "block")
_PS_SIG = ("hierarchy", "chart", "block", "i/o name")
_B_SIG = ("hierarchy", "chart", "block", "block type")
_HEAD = 8192
_BOM = chr(0xFEFF)

# yol kalıbı: Global klasörü altında <...>_PS.csv / <...>_B.csv
_SUFFIX = {"_ps.csv": "ps", "_b.csv": "b"}


def is_name(rel: str) -> str:
    """Ad / konum kalıbı: 'ps' | 'b' | '' (başlık imzası ayrıca `looks_like`)."""
    low = "/" + rel.lower().replace("\\", "/")
    if "/global/" not in low:
        return ""
    for suf, kind in _SUFFIX.items():
        if low.endswith(suf):
            return kind
    return ""


def detect_encoding(head: bytes) -> str:
    if head[:3] == b"\xef\xbb\xbf":
        return "utf-8-sig"
    if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    try:
        dec = codecs.getincrementaldecoder("utf-8")()
        dec.decode(head, final=False)          # kesik son çok baytlı karakter hata sayılmaz
        return "utf-8"
    except UnicodeDecodeError:
        return "latin1"


def _header_of(head: bytes) -> list[str]:
    enc = detect_encoding(head)
    text = head.decode(enc, "replace")
    line = text.splitlines()[0] if text.splitlines() else ""
    try:
        row = next(csv.reader([line]))
    except Exception:  # noqa: BLE001
        return []
    return [c.strip().lstrip(_BOM) for c in row]


def looks_like(head: bytes, kind: str = "") -> str:
    """Başlık imzası: 'ps' | 'b' | '' . kind verilirse yalnız o tür kabul edilir."""
    cols = {c.lower() for c in _header_of(head)}
    got = "ps" if all(s in cols for s in _PS_SIG) else "b" if all(s in cols for s in _B_SIG) else ""
    return got if (not kind or got == kind) else ""


@dataclass
class ChartStat:
    blocks: dict = field(default_factory=dict)      # blok adı -> blok tipi ('' = bilinmiyor)
    io_rows: int = 0
    interconnected: int = 0
    watched: int = 0


@dataclass
class CfcExport:
    kind: str                                       # 'ps' | 'b'
    path: str = ""
    encoding: str = ""
    columns: list = field(default_factory=list)     # dosyadaki başlık adları (olduğu gibi)
    unknown_columns: list = field(default_factory=list)
    readable: bool = True
    rows: int = 0
    bad_rows: int = 0
    per_chart: dict = field(default_factory=dict)   # (hierarchy, chart) -> ChartStat   (YALNIZ envanter)
    warnings: list = field(default_factory=list)

    @property
    def charts(self) -> int:
        return len(self.per_chart)

    @property
    def blocks(self) -> int:
        return sum(len(c.blocks) for c in self.per_chart.values())

    @property
    def block_types(self) -> Counter:
        cnt: Counter = Counter()
        for c in self.per_chart.values():
            cnt.update(t for t in c.blocks.values() if t)
        return cnt

    @property
    def io_rows(self) -> int:
        return sum(c.io_rows for c in self.per_chart.values())

    @property
    def interconnected(self) -> int:
        return sum(c.interconnected for c in self.per_chart.values())

    @property
    def watched(self) -> int:
        return sum(c.watched for c in self.per_chart.values())

    def summary(self) -> dict:
        """Ad içermeyen sayısal özet (rapor.json / tanı için güvenli)."""
        return {"kind": self.kind, "rows": self.rows, "charts": self.charts, "blocks": self.blocks,
                "block_types": dict(self.block_types), "io_rows": self.io_rows, "interconnected": self.interconnected,
                "watched": self.watched, "bad_rows": self.bad_rows, "readable": self.readable}


def _raise_field_limit() -> None:
    try:
        if csv.field_size_limit() < 10_000_000:
            csv.field_size_limit(10_000_000)
    except Exception:  # noqa: BLE001
        pass


def _parse(path, kind: str, unk=None, rel: str = "") -> CfcExport:
    _raise_field_limit()
    p = Path(path)
    shown = rel or p.name
    res = CfcExport(kind=kind, path=shown)
    known = {c.lower() for c in (PS_COLUMNS if kind == "ps" else B_COLUMNS)}
    with open(p, "rb") as fh:
        head = fh.read(_HEAD)
    res.encoding = detect_encoding(head)
    with open(p, "rb") as raw:
        text = io.TextIOWrapper(raw, encoding=res.encoding, errors="replace", newline="")
        rd = csv.reader(text)
        try:
            header = next(rd)
        except StopIteration:
            res.readable = False
            res.warnings.append("CFC export boş: başlık satırı yok")
            return res
        header = [c.strip().lstrip(_BOM) for c in header]
        res.columns = header
        idx: dict[str, int] = {}                                 # ad -> sütun (ilk eşleşme)
        for i, c in enumerate(header):
            idx.setdefault(c.lower(), i)
        res.unknown_columns = [c for c in header if c.lower() not in known]
        if res.unknown_columns:
            res.warnings.append(f"CFC export: {len(res.unknown_columns)} bilinmeyen başlık sütunu")
            if unk is not None:
                unk.add("cfc_export", shown, "bilinmeyen başlık sütunu (sütun adıyla eşlenir, okunmadı)",
                        where="header", raw=", ".join(res.unknown_columns)[:80])
        if not all(r in idx for r in _REQUIRED):
            res.readable = False
            res.warnings.append("CFC export tanındı, okunamadı: zorunlu başlıklar (Hierarchy / Chart / Block) yok")
            if unk is not None:
                unk.add("cfc_export", shown, "tanındı, okunamadı: zorunlu başlıklar yok", where="header")
            return res
        ih, ic, ib = idx["hierarchy"], idx["chart"], idx["block"]
        it = idx.get("block type")
        iw = idx.get("watched")
        ii = idx.get("interconnection")
        first_bad = 0
        n = len(header)
        for lineno, row in enumerate(rd, 2):
            if not row or not any(c.strip() for c in row):
                continue
            if len(row) != n or not row[ic].strip() or not row[ib].strip():
                res.bad_rows += 1
                first_bad = first_bad or lineno
                continue
            res.rows += 1
            st = res.per_chart.setdefault((row[ih].strip(), row[ic].strip()), ChartStat())
            btype = row[it].strip() if it is not None else ""
            bname = row[ib].strip()
            if bname not in st.blocks or (btype and not st.blocks[bname]):
                st.blocks[bname] = btype
            if kind == "ps":
                st.io_rows += 1
                if ii is not None and row[ii].strip():
                    st.interconnected += 1
                if iw is not None and row[iw].strip().lower() in ("1", "true", "yes", "evet"):
                    st.watched += 1
    if res.bad_rows:
        msg = f"{res.bad_rows} bozuk satır atlandı (ilk: satır {first_bad})"
        res.warnings.append(f"CFC export: {msg}")
        if unk is not None:
            unk.add("cfc_export", shown, msg, where=f"satır {first_bad}")
    return res


def parse_ps(path, unk=None, rel: str = "") -> CfcExport:
    """PS (parametre / I/O) export'u. unk: UnknownRecorder (opsiyonel); rel: kullanıcıya / loga yazılacak backup içi yol."""
    return _parse(path, "ps", unk, rel)


def parse_b(path, unk=None, rel: str = "") -> CfcExport:
    """B (block listesi) export'u. Yalnız başlıklı dosya = 0 satır, uyarı yok."""
    return _parse(path, "b", unk, rel)


def merge(exports) -> dict:
    """Aynı projenin PS / B dosyalarını birleştirir: {(hierarchy, chart): ChartStat}. Aynı blok adı iki dosyada geçerse tek sayılır;
    I/O / interconnection / watched yalnız PS'ten gelir."""
    out: dict = {}
    for ex in exports:
        for key, st in ex.per_chart.items():
            tgt = out.setdefault(key, ChartStat())
            for b, t in st.blocks.items():
                if b not in tgt.blocks or (t and not tgt.blocks[b]):
                    tgt.blocks[b] = t
            tgt.io_rows += st.io_rows
            tgt.interconnected += st.interconnected
            tgt.watched += st.watched
    return out


__all__ = ["PS_COLUMNS", "B_COLUMNS", "CfcExport", "ChartStat", "is_name", "looks_like", "parse_ps", "parse_b", "merge",
           "detect_encoding"]
