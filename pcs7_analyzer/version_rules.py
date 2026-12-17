"""Kaynaklı sürüm / uyumluluk kuralları (hedef: PCS 7 V10.0 SP2).

Veri: `data/pcs7_version_rules.json` (üretici: `tools/extract_version_rules.py`). Kaynaklar: Version Reference (Inventory
profil XML), PCS 7 V10.0 compatibility list (xlsx), Entry-ID 39980937 brief instructions, Software update V10.0 SP2
Service Manual 4.3. Burada yalnız kaynakta yazan okunur; kaynakta olmayan adım / sürüm için sonuç `None` veya `doc_needed`.

- `compare_installed(sw)`: kurulu yazılım (parsers.installed_sw) x V10.0 SP2 referans sürümü: older / at_ref / newer / unparsed.
- `families_for(product, label)`: (ürün, sürüm) compatibility list'te hangi PCS 7 ailesiyle birlikte geçiyor.
- `delivery_versions(family)`: o ailenin teslim sürümleri (STEP 7, WinCC, CFC ...).
- `upgrade_plan(from_label)`: dokümanlı güncelleme adımları (V9.1 -> SP1 -> SP2; V10.0 -> SP1 -> (UC01) -> SP2; V9.1.x -> V10.0 SP2).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "pcs7_version_rules.json"
TARGET = "V10.0 SP2"
DOC_NEEDED = "doküman lazım"

Ver = tuple[int, int, int, int]       # (major, minor, SP, Upd)


@lru_cache(maxsize=1)
def rules() -> dict:
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version_reference": {"products": []}, "compatibility": {"software": [], "operating_systems": []},
                "delivery_versions": {}, "upgrade": {"steps": []}}


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", name.replace("_", " ")).strip().lower()


def parse_version(text: str | None) -> Ver | None:
    """'V10.0 + SP2 + Upd1' / 'V10.0 SP1 Upd2' / '10.00.02.01' / '2024 SP1 Upd3' -> (maj, min, sp, upd); okunamazsa None."""
    t = (text or "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)\.(\d+)", t)
    if m:
        return tuple(int(x) for x in m.groups())          # type: ignore[return-value]
    m = re.match(r"V?(\d+)(?:\.(\d+))?(?![\d.])", t)
    if not m:
        return None
    sp = re.search(r"\bSP\s*(\d+)", t, re.I)
    upd = re.search(r"\bUpd\s*(\d+)", t, re.I)
    return (int(m.group(1)), int(m.group(2) or 0), int(sp.group(1)) if sp else 0, int(upd.group(1)) if upd else 0)


@lru_cache(maxsize=1)
def _reference() -> dict[str, dict]:
    return {norm(p["installed_name"]): p for p in rules()["version_reference"]["products"]}


def reference_for(installed_name: str) -> dict | None:
    return _reference().get(norm(installed_name))


@dataclass
class Compare:
    name: str
    host: str
    installed: str
    reference: str
    status: str                 # older / at_ref / newer / unparsed
    target: str = ""            # alias hedef sürümü referanstan farklıysa (kaynakta ayrı yazılı)


def compare_one(name: str, version_label: str, host: str = "PC-1") -> Compare | None:
    ref = reference_for(name)
    if ref is None:
        return None
    iv, rv = parse_version(version_label), parse_version(ref["ref"])
    status = "unparsed" if iv is None or rv is None else "older" if iv < rv else "newer" if iv > rv else "at_ref"
    return Compare(name, host, version_label, ref["ref_display"], status, ref.get("target_display", ""))


def compare_installed(sw) -> list[Compare]:
    """`sw`: parsers.installed_sw.InstalledSoftware. Referansta olmayan ürünler atlanır (sonuçta yoktur)."""
    out = []
    for it in sw.items:
        c = compare_one(it.name, it.label, it.host)
        if c:
            out.append(c)
    return out


def delivery_versions(family: str = TARGET) -> dict[str, list[str]]:
    return rules().get("delivery_versions", {}).get(family, {})


def families_for(product: str, version_label: str) -> list[dict]:
    """compatibility list: (ürün, sürüm) hangi PCS 7 ailelerinde geçiyor -> [{'family', 'delivery'}]. Yoksa []."""
    want = parse_version(version_label)
    out = []
    for e in rules()["compatibility"]["software"]:
        if norm(e["product"]) != norm(product) or want is None or parse_version(e["version"]) != want:
            continue
        for fam, info in e["families"].items():
            out.append({"family": fam, "delivery": info.get("delivery", False)})
    return out


def pcs7_families_for_step7(version_label: str) -> list[str]:
    return [f["family"] for f in families_for("STEP 7", version_label)]


def pcs7_families_for_wincc(version_label: str) -> list[str]:
    return [f["family"] for f in families_for("WinCC", version_label)]


def _family_key(label: str | None) -> tuple[int, int, int, bool] | None:
    m = re.match(r"\s*V(\d+)\.(\d+)(?:\.x)?(?:\s*\+?\s*SP(\d+))?", label or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), bool(re.search(r"UC\s*0?1", label or "", re.I))


def _step(frm: str, to: str) -> dict | None:
    return next((s for s in rules()["upgrade"]["steps"] if s["from"].startswith(frm) and s["to"] == to), None)


def upgrade_plan(from_label: str | None) -> dict:
    """Dokümanlı güncelleme adımları. {'from', 'direct', 'steps': [...], 'gaps': [...], 'notes': [...]}.
    Kaynakta olmayan geçiş 'gaps' altında DOC_NEEDED ile işaretlenir; tahmin yapılmaz."""
    up = rules()["upgrade"]
    plan: dict = {"from": from_label or "", "target": TARGET, "direct": None, "steps": [], "gaps": [], "notes": []}
    k = _family_key(from_label)
    if k is None:
        plan["gaps"].append(f"Başlangıç sürümü okunamadı: {DOC_NEEDED}")
        return plan
    major, minor, sp, uc = k
    if (major, minor, sp) >= (10, 0, 2):
        plan["direct"], plan["notes"] = True, ["Zaten hedef sürümde veya üstünde; güncelleme adımı yok."]
        return plan
    if (major, minor) < (9, 1):
        b = up["below_v91"]
        plan["direct"] = False
        plan["steps"].append({"action": b["action"], "doc": b["doc"], "supported_os": b["supported_os"]})
        plan["gaps"].append(f"Ara adımlar: {DOC_NEEDED} ({b['also'].split(';')[-1].strip()})")
        return plan
    if (major, minor) == (9, 1):
        plan["direct"] = True                                     # kılavuz V9.1.x -> V10.0.x yazar
        seq = [("V9.1", "V9.1 SP1")] if sp == 0 else []
        seq += [("V9.1 SP1", "V9.1 SP2")] if sp <= 1 else []
        plan["steps"] = [s for s in (_step(a, b) for a, b in seq) if s]
        final = next(s for s in up["steps"] if s["to"] == TARGET and s["from"].startswith("V9.1 /"))
        plan["steps"].append(final)
        plan["notes"].append("Brief instructions V9.1 içi SP adımlarını anlatır; kılavuz V9.1.x'ten V10.0.x'e geçişi ayrıca yazar, ara adım zorunluluğu belirtmez.")
        return plan
    # V10.0 / V10.0 SP1
    plan["direct"] = True
    if sp == 0:
        s = _step("V10.0", "V10.0 SP1")
        if s:
            plan["steps"].append(s)
    if not (sp == 1 and uc):
        plan["gaps"].append(f"V10.0 SP1 -> V10.0 SP1 UC01 geçişi: {DOC_NEEDED}")
    s = _step("V10.0 SP1 UC01", TARGET)
    if s:
        plan["steps"].append(s)
    return plan
