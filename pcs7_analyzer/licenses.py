"""Lisans upgrade paketleri: hangi PCS 7 ailesinden V10.0'a hangi adımlarla, hangi paketlerle.

Kaynak: `data/license_upgrades_V10.0.csv` (Siemens ST PCS 7 2024 Bölüm 16, `tools/extract_license_upgrades.py`).
Fiyat / maliyet yok. V10.0 ve V10.0 SP2 aynı lisansları kullanır (kullanıcı bilgisi): V9.x -> V10.0 paketleri SP2 için de
geçerli, ayrı SP2 paketi yok. Zincir kuralları `analyze.staged_path_from` ile uyumlu; ara adım / halef tahmini yapılmaz.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "license_upgrades_V10.0.csv"
CATALOG_SOURCE = "Siemens ST PCS 7 (2024) Bölüm 16 Update/upgrade packages"
UNSUPPORTED_NOTE = ("Güncel katalogda bu sürüm için upgrade paketi yok / belgelenmiş prosedür kapsamıyor; "
                    "lisans yolu teyit edilmeli (ara adım veya halef paket tahmin edilmedi).")


@dataclass(frozen=True)
class Step:
    from_v: str
    to_v: str
    source: str = CATALOG_SOURCE


@dataclass(frozen=True)
class Row:
    from_version: str
    to_version: str
    package: str
    station_type: str
    delivery: str
    mlfb: str
    catalog_page: str
    source: str


@dataclass
class QuoteLine:
    step: Step
    package: str
    station_type: str
    qty: int | None                      # None = sayı bilinmiyor (tahmin yok)
    mlfbs: dict[str, str] = field(default_factory=dict)   # teslim tipi -> MLFB
    page: str = ""


# station_type -> counts anahtarı
COUNT_KEYS = {
    "Engineering AS/OS": "es", "OS Single Station": "os_single", "OS Server": "os_server",
    "OS Client / SFC Visualization": "os_client", "Web Server": "web", "PH / IS": "ph_is",
    "Maintenance Station": "maintenance", "BATCH Server": "batch_server", "BATCH Client": "batch_client",
    "Route Control": "route_control", "Route Control Center": "route_control_center",
    "Logic Matrix Viewer": "logic_matrix", "SIMATIC Logon": "logon",
}


def _parse(family: str | None) -> tuple[int, int] | None:
    if not family:
        return None
    m = re.match(r"\s*V(\d+)\.(\d+|x)", family)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)) if m.group(2).isdigit() else 0


def upgrade_chain(pcs7_family: str | None) -> list[Step]:
    """V8.x -> [V8.x->V9.1, V9.x->V10.0]; V9.0/V9.1 -> [V9.x->V10.0]; V10.x -> []; diğerleri (V7.1, V6.x, bilinmeyen) -> []
    (bu durumda `chain_note` açıklar)."""
    v = _parse(pcs7_family)
    if v is None:
        return []
    major = v[0]
    if major >= 10:
        return []
    if major == 9:
        return [Step("V9.x", "V10.0")]
    if major == 8:
        return [Step("V8.x", "V9.1"), Step("V9.x", "V10.0")]
    return []


def chain_note(pcs7_family: str | None) -> str:
    """Zincir boşsa neden: V10.x = adım yok; diğerleri = kapsam dışı / teyit gerek."""
    v = _parse(pcs7_family)
    if v is not None and v[0] >= 10:
        return "Zaten V10.x; lisans upgrade adımı yok."
    if upgrade_chain(pcs7_family):
        return ""
    return UNSUPPORTED_NOTE


@lru_cache(maxsize=1)
def _rows() -> tuple[Row, ...]:
    out: list[Row] = []
    if not DATA.exists():
        return ()
    with DATA.open(encoding="utf-8", newline="") as f:
        lines = (ln for ln in f if not ln.startswith("#"))
        for r in csv.DictReader(lines):
            out.append(Row(**{k: (r.get(k) or "") for k in Row.__dataclass_fields__}))
    return tuple(out)


def _from_match(step_from: str, row_from: str) -> bool:
    if step_from == row_from:
        return True
    # V8.x adımı: V8.2 gibi belirli sürüm satırlarını da kapsar
    return step_from.endswith(".x") and row_from.startswith(step_from[:-1])


def packages_for(step: Step, station_type: str | None = None) -> list[Row]:
    out = [r for r in _rows() if r.to_version == step.to_v and _from_match(step.from_v, r.from_version)]
    if station_type:
        out = [r for r in out if r.station_type == station_type]
    return out


def _count_key(row: Row) -> str:
    if row.station_type == "PH / IS" and row.package.startswith("SIMATIC PCS 7 IS "):
        return "is_only"
    return COUNT_KEYS.get(row.station_type, "")


def quote_lines(chain: list[Step], counts: dict[str, int | None] | None = None) -> list[QuoteLine]:
    """Her adım x paket için bir satır; `counts` anahtarları COUNT_KEYS değerleri (es, os_server, os_client, os_single,
    batch_server ...). Sayı yoksa qty=None. ASIA (SN) varyant paketleri listelenmez (ayrı bölgesel ürün)."""
    counts = counts or {}
    out: list[QuoteLine] = []
    for step in chain:
        by_pkg: dict[str, QuoteLine] = {}
        for r in packages_for(step):
            if "ASIA" in r.package:
                continue
            ql = by_pkg.get(r.package)
            if ql is None:
                ql = by_pkg[r.package] = QuoteLine(step, r.package, r.station_type,
                                                   counts.get(_count_key(r)), {}, r.catalog_page)
            if r.delivery != "ASIA":
                ql.mlfbs.setdefault(r.delivery or "-", r.mlfb)
        out.extend(by_pkg.values())
    return out
