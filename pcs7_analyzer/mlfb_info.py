"""
MLFB -> okunur model adı ("6ES7 321-1BL00-0AA0" -> "SM321 DI 32xDC24V").

1) Released Modules listesindeki açıklama (birebir MLFB, KANIT: Siemens listesi)
2) Yoksa MLFB ailesinden genel ad (ör. "6ES7 32x" -> "SM 321 DI (S7-300 / ET 200M)"), ÇIKARIM.
Bulunamazsa boş döner; tahmin edilmez.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
SRC_LIST = "Released Modules listesi"
SRC_FAMILY = "MLFB ailesi (çıkarım)"


def norm(mlfb: str) -> str:
    return re.sub(r"[\s-]", "", (mlfb or "").upper())


@lru_cache(maxsize=1)
def _released() -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(DATA_DIR.glob("released_modules_*.csv")):
        try:
            with open(p, encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    note = (r.get("note") or "").strip()
                    if " | " in note:
                        desc = note.split(" | ", 1)[1].strip()
                        if desc:
                            out.setdefault(norm(r.get("mlfb", "")), desc)
        except (OSError, csv.Error):
            continue
    return out


def pretty(mlfb: str) -> str:
    """Normalize MLFB -> okunur biçim ('6ES76555PX111XX0' -> '6ES7 655-5PX11-1XX0'); 16 karakter değilse olduğu gibi."""
    n = norm(mlfb)
    return f"{n[:4]} {n[4:7]}-{n[7:12]}-{n[12:]}" if len(n) == 16 else mlfb


def near_released(mlfb: str) -> list[str]:
    """Released listesinde aynı ürünün başka MLFB varyantları (ilk iki grup aynı, son grup farklı: 6ES7655-5PX11-0XX0 ->
    6ES7655-5PX11-1XX0); yalnız Released açıklaması (ürün adı) aynı olan varyantlar. Birebir varsa / yoksa / adlar farklıysa boş."""
    n = norm(mlfb)
    if len(n) < 12 or n in _released():
        return []
    rel = _released()
    # Yön: yalnız aynı ürünün DAHA YENİ varyantı halef olabilir; son grubu (çıkış / sürüm) backup'tan küçük olan varyant eski
    # sürümdür, halef sayılmaz (artan sıra varsayımı, yalnız eleme için kullanılır: büyük / eşit olan tutulur).
    same = sorted(k for k in rel if k[:12] == n[:12] and k != n and k[12:] > n[12:])
    descs = {(rel[k] or "").strip().lower() for k in same}
    if len(descs) != 1 or "" in descs:      # farklı ürün adları (ör. '2 DI' / 'High Feature') ya da açıklamasız: eşleşme yok
        return []
    return same


@lru_cache(maxsize=1)
def _successors() -> dict[str, list[tuple[str, str]]]:
    """data/hw_successors.csv (mlfb, successor, kaynak): kaynağı olmayan satır yok sayılır (halef uydurulmaz)."""
    out: dict[str, list[tuple[str, str]]] = {}
    try:
        with open(DATA_DIR / "hw_successors.csv", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                m, s, k = norm(r.get("mlfb", "")), (r.get("successor") or "").strip(), (r.get("kaynak") or "").strip()
                if m and s and k:
                    out.setdefault(m, []).append((s, k))
    except (OSError, csv.Error):
        pass
    return out


SRC_SAME_PRODUCT = "Released listesinde aynı ürün"


def successors(mlfb: str) -> list[tuple[str, str]]:
    """Kaynağı olan halefler [(MLFB, kaynak)]: önce data/hw_successors.csv (kaynak sütunu zorunlu), sonra Released listesinde
    aynı ürünün (aynı açıklama) başka MLFB varyantı (`near_released`). İkisi de yoksa boş: halef tahmin edilmez."""
    n = norm(mlfb)
    out = [(pretty(s), f"kaynak: {k}") for s, k in _successors().get(n, [])]
    have = {norm(m) for m, _ in out}
    out += [(pretty(x), SRC_SAME_PRODUCT) for x in near_released(mlfb) if x not in have]
    return out


def successor_text(mlfb: str, limit: int = 2) -> str:
    """'Halef: 6ES7 655-5PX11-1XX0 (Released listesinde aynı ürün)'; halef yoksa ''."""
    sx = successors(mlfb)
    return "Halef: " + ", ".join(f"{m} ({src})" for m, src in sx[:limit]) if sx else ""


def _cpu4(m: re.Match) -> str:
    h = "H" if m.group(3) == "H" else ""
    if m.group(2) == "3" and m.group(3) in ("F", "E", "X"):     # 41x-3: 'F' = F-CPU PN/DP, 'E' = PN/DP, 'X' = DP (MLFB'nin 8. hanesi)
        return {"F": f"CPU 41{m.group(1)}F-3 PN/DP (S7-400 F)", "E": f"CPU 41{m.group(1)}-3 PN/DP (S7-400)",
                "X": f"CPU 41{m.group(1)}-3 DP (S7-400)"}[m.group(3)]
    return f"CPU 41{m.group(1)}-{m.group(2)}{h} (S7-400{'H' if h else ''})"


# (regex normalize edilmiş MLFB üzerinde, ad üreteci) — en spesifik önce
_FAMILY: list[tuple[str, object]] = [
    (r"^6ES741(\d)(\d)(\w)", _cpu4),
    (r"^6ES731(\d)(\d)(\w)", lambda m: (f"CPU 31{m.group(1)}C" if m.group(3) == "C" else
                                         f"CPU 31{m.group(1)}-{m.group(2)}" + {"E": " PN/DP", "A": " DP"}.get(m.group(3), ""))
                                        + " (S7-300)"),
    (r"^6ES71517", "IM 151-7 CPU (ET 200S)"),
    (r"^6ES71518", "IM 151-8 PN/DP CPU (ET 200S)"),
    (r"^6ES71548", "IM 154-8 PN/DP CPU (ET 200pro)"),
    (r"^6ES7960", "H-Sync modülü (FO, S7-400H)"),
    (r"^6ES76555PX1", "CFU PA (Compact Field Unit PA)"),                # Released listesindeki adlar: 5PX11 PA, 5PX31 DIQ, 5PX41 CIO HART
    (r"^6ES76555PX3", "CFU DIQ (Compact Field Unit DIQ)"),
    (r"^6ES76555PX4", "CFU CIO HART (Compact Field Unit CIO HART)"),
    (r"^6ES76555P", "CFU (Compact Field Unit)"),
    (r"^6GK5991", "SFP transceiver (SCALANCE)"),
    (r"^6GK52", "SCALANCE X (Industrial Ethernet switch)"),
    (r"^6ES7400", "Rack (S7-400 UR)"),
    (r"^6ES740[57]", "Power supply PS 40x (S7-400)"),
    (r"^6ES7307", "Power supply PS 307 (S7-300)"),
    (r"^6ES7321", "SM 321 DI (S7-300 / ET 200M)"),
    (r"^6ES7322", "SM 322 DO (S7-300 / ET 200M)"),
    (r"^6ES7323", "SM 323 DI/DO (S7-300 / ET 200M)"),
    (r"^6ES7326", "SM 326 F-DI/F-DO (ET 200M)"),
    (r"^6ES7331", "SM 331 AI (S7-300 / ET 200M)"),
    (r"^6ES7332", "SM 332 AO (S7-300 / ET 200M)"),
    (r"^6ES7334", "SM 334 AI/AO (S7-300 / ET 200M)"),
    (r"^6ES7336", "SM 336 F-AI (ET 200M)"),
    (r"^6ES734[01]", "CP 340/341 serial (S7-300)"),
    (r"^6ES735", "FM (S7-300 function module)"),
    (r"^6ES71531", "IM 153-1 (ET 200M)"),
    (r"^6ES71532", "IM 153-2 (ET 200M, redundant)"),
    (r"^6ES71534", "IM 153-4 PN (ET 200M)"),
    (r"^6ES71521", "IM 152-1 (ET 200iSP)"),
    (r"^6ES71511", "IM 151-1 (ET 200S, PROFIBUS DP)"),
    (r"^6ES71513", "IM 151-3 PN (ET 200S)"),
    (r"^6ES7151", "IM 151 (ET 200S)"),
    (r"^6ES71556", "IM 155-6 (ET 200SP)"),
    (r"^6ES71555", "IM 155-5 (ET 200MP)"),
    (r"^6ES71570", "DP/PA coupler / link (IM 157)"),
    (r"^6ES71580", "IM 158 (DP/DP coupler)"),
    (r"^6ES71317", "ET 200iSP DI"), (r"^6ES71327", "ET 200iSP DO"),
    (r"^6ES71347", "ET 200iSP AI"), (r"^6ES71357", "ET 200iSP AO"), (r"^6ES71387", "ET 200iSP modül"),
    # Elektronik modül numaralandırması (131 DI / 132 DO / 134 AI / 135 AO; -4 = ET 200S, -6 = ET 200SP): MLFB yapısından kesin
    (r"^6ES71314", "ET 200S DI modül"), (r"^6ES71324", "ET 200S DO modül"),
    (r"^6ES71344", "ET 200S AI modül"), (r"^6ES71354", "ET 200S AO modül"),
    (r"^6ES71316", "ET 200SP DI modül"), (r"^6ES71326", "ET 200SP DQ modül"),
    (r"^6ES71346", "ET 200SP AI modül"), (r"^6ES71356", "ET 200SP AQ modül"),
    (r"^6ES713[0-9]4", "ET 200S modül"),
    (r"^6ES713[0-9]6", "ET 200SP modül"),
    (r"^6ES7195", "Bus module / active backplane (ET 200M)"),
    (r"^6ES742", "SM 42x (S7-400 central I/O)"), (r"^6ES743", "SM 43x (S7-400 central I/O)"),
    (r"^6ES7972", "PROFIBUS repeater / connector"),
    (r"^6GK74431", "CP 443-1 (Industrial Ethernet, S7-400)"),
    (r"^6GK74435", "CP 443-5 (PROFIBUS, S7-400)"),
    (r"^6GK73431", "CP 343-1 (Industrial Ethernet, S7-300)"),
    (r"^6GK73425", "CP 342-5 (PROFIBUS, S7-300)"),
    (r"^6GK1", "SIMATIC NET network component"),
    (r"^6SL3", "SINAMICS drive"),
    (r"^6SE6", "MICROMASTER drive"),
    (r"^3RK", "ET 200 motor starter / AS-i"),
    (r"^6AV", "HMI panel"),
]


def describe(mlfb: str) -> tuple[str, str]:
    """(açıklama, kaynak). Bilinmiyorsa ('', '')."""
    n = norm(mlfb)
    if not n:
        return "", ""
    rel = _released()
    if n in rel:
        return rel[n], SRC_LIST
    for pat, name in _FAMILY:
        m = re.match(pat, n)
        if m:
            return (name(m) if callable(name) else name), SRC_FAMILY
    return "", ""


def label(mlfb: str) -> str:
    """'6ES7 321-1BL00-0AA0 (SM321 DI 32xDC24V)' — açıklama yoksa sadece MLFB."""
    d, _ = describe(mlfb)
    return f"{mlfb} ({d})" if d else mlfb


# "Released Modules listesinde bulunamadı" kalemlerinin türü: etki türe göre değişir (AS'in kendi donanımı mı, saha cihazı
# arayüzü mü, ağ bileşeni mi). (sıra, anahtar, etiket, regex normalize MLFB üzerinde); ilk eşleşen kazanır.
HW_CLASSES = (
    ("field", "Saha cihazı arayüzü", r"^6ES76555"),                       # CFU (PA / DIQ / CIO HART), Compact FF Link, AFD: AS CPU / I/O değil
    ("cpu", "CPU", r"^6ES7(41\d|31[2-9]|1517|1518|1548)"),
    ("cp", "CP (haberleşme)", r"^(6GK7|6ES734[01])"),               # CP 340 / 341 (seri, S7-300) 6ES7 ailesindedir
    ("net", "Ağ bileşeni", r"^6GK[15]"),
    ("im", "IM / DP coupler / link", r"^6ES7(15\d|46\d|36\d)"),
    ("acc", "Aksesuar", r"^6ES7960"),
    ("io", "I/O ve yardımcı modül (SM / FM / PS / rack)", r"^6ES7"),
)
# AS'in kendi donanımı: listede yokluğu doğrudan değişim / teyit konusu (etki Yüksek). Diğer türler Orta / Düşük.
AS_SIDE_CLASSES = frozenset({"cpu", "cp", "im", "io"})


def hw_class(mlfb: str) -> tuple[str, str]:
    """MLFB -> (anahtar, etiket): cpu / cp / im / io / field / net / acc; bilinmiyorsa ('other', 'Diğer')."""
    n = norm(mlfb)
    for key, lab, pat in HW_CLASSES:
        if re.match(pat, n):
            return key, lab
    return "other", "Diğer"


__all__ = ["successors", "successor_text", "near_released", "describe", "label", "norm", "hw_class", "HW_CLASSES", "AS_SIDE_CLASSES", "SRC_LIST", "SRC_FAMILY"]
