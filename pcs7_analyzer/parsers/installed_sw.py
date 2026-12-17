"""SIMATIC 'Installed Software Information' export'u (CSV) okuyucusu.

Biçim (örnek export'tan, yalnız yapı): UTF-8 (BOM'lu olabilir; satır başlarında \\x00 artığı olabilir, UTF-16 da
desteklenir), ayraç ',' (';' / TAB da tanınır). Bölüm başlığı satırı ("SIMATIC products"), sonra başlık satırı
`Name, Version, Release, Release number`, sonra ürün satırları. Sürüm hücresi `V10.0 + SP1 + Upd2`.

Bu export mevcut kurulu yazılımın KESİN kaynağıdır (backup'ta yok). Host adı çıktıya yazılmaz: dosya başına 'PC-1',
'PC-2' ... etiketi. Eşleme tablosu (STEP 7 / WinCC -> PCS 7) yoktur; PCS 7 sürümü yalnız PCS 7 çekirdek paketlerinin
(`data/installed_sw_rules.json`) kendi sürümünden okunur.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

RULES = Path(__file__).resolve().parent.parent / "data" / "installed_sw_rules.json"

NAME_RE = re.compile(r"installed.*(sw|sftw|soft)", re.I)
_CATEGORIES = ("step7", "cfc", "sfc", "wincc", "apc", "pcs7", "basis_library", "apl", "industry_library", "library",
               "faceplate", "f_systems", "openpcs", "net", "pid_tuner", "alm", "sql", "os", "other")


@lru_cache(maxsize=1)
def rules() -> dict:
    try:
        return json.loads(RULES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"pcs7_core_products": [], "wincc_core_products": []}


def norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip().lower()


def classify(name: str) -> str:
    n = norm_name(name)
    if re.match(r"^(simatic )?step 7( |$)", n) and not re.search(r"option|safety|distributed", n):
        return "step7"
    if re.match(r"^(simatic )?cfc\b", n):
        return "cfc"
    if re.match(r"^simatic sfc\b|^sfc\b", n):
        return "sfc"
    if re.match(r"^(simatic )?wincc advanced process control\b", n):
        return "apc"                                   # WinCC APC: WinCC çekirdeği değil, ayrı ürün
    if re.match(r"^(simatic )?s7[ -]f\b", n) or re.search(r"f systems|f device integration|configuration ?pack", n):
        return "f_systems"
    if re.match(r"^openpcs\b", n):
        return "openpcs"
    if re.match(r"^simatic net\b", n):
        return "net"
    if re.search(r"pid[- ]?tuner", n):
        return "pid_tuner"
    if re.match(r"^simatic il\b", n):
        return "industry_library"                      # 'SIMATIC IL ...' paketleri = PCS 7 Industry Library
    if "faceplate" in n:
        return "faceplate"
    if "advanced process library" in n:
        return "apl"
    if "basis library" in n:
        return "basis_library"
    if "industry library" in n:
        return "industry_library"
    if re.search(r"pcs 7 library|drv ?pcs7-lib|drivepcs7|\blibrary\b", n):
        return "library"
    if re.match(r"^(simatic )?wincc\b", n):
        return "wincc"
    if n in set(rules().get("pcs7_core_products", [])) or re.match(r"^simatic pcs 7\b", n):
        return "pcs7"
    if "license manager" in n or n.startswith("alm"):
        return "alm"
    if "sql server" in n:
        return "sql"
    if re.search(r"^microsoft windows|windows (server|10|11)", n):
        return "os"
    return "other"


@dataclass
class Item:
    name: str
    version: str = ""            # V10.0
    update: str = ""             # SP1 + Upd2
    release: str = ""            # build dizisi (10.00.01.00_01.10.00.11)
    release_number: str = ""
    category: str = "other"
    host: str = "PC-1"
    section: str = ""
    vendor: str = ""

    @property
    def label(self) -> str:
        return (self.version + (" " + self.update.replace(" + ", " ") if self.update else "")).strip()


@dataclass
class InstalledSoftware:
    items: list[Item] = field(default_factory=list)
    hosts: list[str] = field(default_factory=list)              # 'PC-1', 'PC-2'
    source_file: str = ""
    encoding: str = ""
    header: list[str] = field(default_factory=list)             # yalnız başlık satırı (değer yok)
    host_sources: dict[str, str] = field(default_factory=dict)  # {'PC-1': dosya}
    warnings: list[str] = field(default_factory=list)
    bad_rows: int = 0

    def of(self, *cats: str, host: str | None = None) -> list[Item]:
        return [i for i in self.items if i.category in cats and (host is None or i.host == host)]

    def roles(self) -> dict[str, str]:
        """Host başına rol: STEP 7 / CFC varsa ES; yoksa WinCC varsa OS; aksi '-'. (ES'te WinCC de bulunur.)"""
        out = {}
        for h in self.hosts:
            if self.of("step7", "cfc", host=h):
                out[h] = "ES"
            elif any(norm_name(i.name) in set(rules().get("wincc_core_products", [])) for i in self.of("wincc", host=h)):
                out[h] = "OS"
            else:
                out[h] = "-"
        return out

    def pcs7_version(self) -> tuple[str, str] | None:
        """(aile 'V10.0', etiket 'V10.0 SP1') — yalnız PCS 7 çekirdek paketlerinden; hostlar çelişirse veya paket yoksa None."""
        core = set(rules().get("pcs7_core_products", []))
        found = {(i.version, i.label) for i in self.items if norm_name(i.name) in core and i.version}
        if len(found) != 1:
            return None
        fam, label = next(iter(found))
        m = re.match(r"V\d+\.\d+", fam)
        return (m.group(0) if m else fam, label)

    def pcs7_conflict(self) -> str:
        core = set(rules().get("pcs7_core_products", []))
        found = sorted({i.label for i in self.items if norm_name(i.name) in core and i.version})
        return ", ".join(found) if len(found) > 1 else ""

    def wincc_versions(self) -> dict[str, str]:
        """{host: etiket} (WinCC Runtime / Configuration)."""
        core = set(rules().get("wincc_core_products", []))
        out: dict[str, str] = {}
        for i in self.items:
            if norm_name(i.name) in core and i.version:
                out.setdefault(i.host, i.label)
        return out

    def to_summary(self) -> dict:
        """Çıktıya yazılabilir özet: yalnız başlık + sınıf sayıları (ürün değerleri / host adı yok)."""
        cnt: dict[str, int] = {}
        for i in self.items:
            cnt[i.category] = cnt.get(i.category, 0) + 1
        return {"source_file": self.source_file, "encoding": self.encoding, "header": self.header,
                "hosts": len(self.hosts), "items": len(self.items), "categories": cnt, "bad_rows": self.bad_rows}


# ---------------------------------------------------------------------------
def decode(data: bytes) -> tuple[str, str]:
    """(metin, kodlama). BOM / NUL desenine bakar; \\x00 artıkları temizlenir."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace").replace("\x00", ""), "utf-16"
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", errors="replace").replace("\x00", ""), "utf-8-sig"
    sample = data[:400]
    if len(sample) >= 8:
        odd0 = sum(1 for b in sample[1::2] if b == 0)
        even0 = sum(1 for b in sample[0::2] if b == 0)
        half = len(sample) // 2
        if odd0 > 0.8 * half:
            return data.decode("utf-16-le", errors="replace").replace("\x00", ""), "utf-16-le"
        if even0 > 0.8 * half:
            return data.decode("utf-16-be", errors="replace").replace("\x00", ""), "utf-16-be"
    try:
        return data.decode("utf-8").replace("\x00", ""), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace").replace("\x00", ""), "cp1252"


def looks_like(head: bytes) -> bool:
    """Dosya başı: 'SIMATIC products' bölümü veya `Name, Version, Release` başlığı."""
    if not head:
        return False
    t = decode(head)[0][:4000]
    return bool(re.search(r"^\s*SIMATIC products\b", t, re.M | re.I)
                or re.search(r"^\s*Name\s*[,;\t]\s*Version\s*[,;\t]\s*Release", t, re.M | re.I))


def is_name(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    return name.endswith((".csv", ".txt")) and bool(NAME_RE.search(name))


def _delim(lines: list[str]) -> str:
    head = next((ln for ln in lines if re.match(r"\s*Name\s*[,;\t]", ln, re.I)), "")
    probe = head or "\n".join(lines[:10])
    return max(",;\t", key=probe.count)


def _split_version(v: str) -> tuple[str, str]:
    parts = [p.strip() for p in v.split("+") if p.strip()]
    if not parts:
        return "", ""
    return parts[0], " + ".join(parts[1:])


def parse(src, source_file: str = "") -> InstalledSoftware:
    """`src`: Path / str yol veya bytes. Boş / bozuk dosya çökmez: items boş + uyarı. Tek dosya = tek host (PC-1)."""
    if isinstance(src, (bytes, bytearray)):
        data = bytes(src)
    else:
        p = Path(src)
        source_file = source_file or p.name
        data = p.read_bytes()
    res = InstalledSoftware(source_file=source_file, hosts=["PC-1"], host_sources={"PC-1": source_file})
    text, res.encoding = decode(data)
    lines = [ln for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    if not text.strip():
        res.warnings.append("Installed Software dosyası boş.")
        return res
    delim = _delim(lines)
    section, cols = "", None
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delim, skipinitialspace=True)
    for row in reader:
        cells = [c.strip() for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if not cells:
            continue
        low = [c.lower() for c in cells]
        if low[0] in ("name", "product", "ürün") and len(cells) >= 2 and "version" in " ".join(low):
            cols = {k: next((i for i, c in enumerate(low) if c == k), None)
                    for k in ("name", "version", "release", "release number")}
            cols["name"] = 0
            if not res.header:
                res.header = cells
            continue
        if len(cells) == 1:
            section = cells[0]
            continue
        if cols is None:
            res.bad_rows += 1
            continue

        def cell(k: str) -> str:
            i = cols.get(k)
            return cells[i] if i is not None and i < len(cells) else ""
        name, ver = cell("name"), cell("version")
        if not name or not ver:
            res.bad_rows += 1
            continue
        v, upd = _split_version(ver)
        res.items.append(Item(name=name, version=v, update=upd, release=cell("release"),
                              release_number=cell("release number"), category=classify(name),
                              host="PC-1", section=section))
    if not res.items:
        res.warnings.append("Installed Software dosyasında ürün satırı bulunamadı (başlık / biçim tanınmadı).")
    if res.bad_rows:
        res.warnings.append(f"Installed Software: {res.bad_rows} satır okunamadı (atlandı).")
    return res


def parse_many(files: list[tuple[str, bytes]]) -> InstalledSoftware:
    """Birden çok dosya (her biri bir PC): host etiketleri PC-1, PC-2 ... (dosya sırasıyla, anonim)."""
    out = InstalledSoftware()
    encs = []
    for n, (rel, data) in enumerate(files, 1):
        rel = rel.replace("\\", "/").rsplit("/", 1)[-1]      # sadece dosya adı: klasör yolunda PC / müşteri adı olabilir
        one = parse(data, rel)
        label = f"PC-{n}"
        for it in one.items:
            it.host = label
        out.items += one.items
        out.hosts.append(label)
        out.host_sources[label] = rel
        out.warnings += [f"{label}: {w}" for w in one.warnings]
        out.bad_rows += one.bad_rows
        encs.append(one.encoding)
        if not out.header:
            out.header = one.header
    out.source_file = ", ".join(rel.replace("\\", "/").rsplit("/", 1)[-1] for rel, _ in files)
    out.encoding = ", ".join(sorted(set(encs)))
    return out
