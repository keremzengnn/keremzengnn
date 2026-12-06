"""
HW ağacı (parsers.hwtree.HwNode listesi) -> rapor / envanter görünümleri.

Tek yerde: station özeti (CPU / CP / ET 200M / GSD / PN), Hardware tablosu satırları, 'Mevcut durum' satırı, Word 'Saha I/O ve
cihazlar' metni. analyze.py (Station alanları), excel_report.py, inventory.py ve report.py bunu kullanır.
Kullanıcı çıktısında belirsizlik dili yok: güveni düşük düğümler tabloda 'HW Config'te doğrula' notuyla, ayrıntı teyit listesinde.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

_CPU = re.compile(r"^6ES7 ?(41\d|31[2-9])-")
_HSYNC = re.compile(r"^6ES7 ?960-1AA")
_F_ORDER = re.compile(r"^6ES7 ?(13[68]-|326-|336-)")
_IM153 = re.compile(r"^6ES7 ?153-(\d)")
_IM_OTHER = re.compile(r"^6ES7 ?(15[0-9])-(\d)")

NOTE_VERIFY = "HW Config'te doğrula"
DP_ADDRESS_CONFIRM = "DP adreslerini HW Config'ten doğrula: bazı slave'lerin DP adresi backup'taki S7Netze verisinden okunamadı."


def _fw_text(fw: str) -> str:
    return (fw or "").strip()


def im_label(mlfb: str) -> str:
    """'6ES7 153-2BA10-0XB0' -> 'IM 153-2'; IM 15x dışı -> ''."""
    m = _IM_OTHER.match((mlfb or "").strip())
    return f"IM {m.group(1)}-{m.group(2)}" if m else ""


def _device_label(n) -> str:
    """Dağıtık I/O head etiketi: 'ET 200M (IM 153-2)' | 'ET 200S (IM 151-1)' | family | MLFB."""
    im = im_label(n.mlfb)
    if _IM153.match(n.mlfb or ""):
        return f"ET 200M ({im})"
    fam = {"151": "ET 200S", "152": "ET 200iSP", "154": "ET 200pro", "155": "ET 200SP / MP"}.get(
        (re.match(r"^6ES7 ?(\d{3})-", n.mlfb or "") or [None, ""])[1], "")
    if fam:
        return f"{fam} ({im})"
    return n.family or n.mlfb or "-"


@dataclass
class TreeStation:
    project: str
    name: str
    station_type: str
    nodes: list = field(default_factory=list)
    cpus: list = field(default_factory=list)            # [(mlfb, fw, ad)]
    cps: list = field(default_factory=list)
    h_sync: int = 0
    f_modules: int = 0
    et200m: Counter = field(default_factory=Counter)    # {'ET 200M (IM 153-2)': n}
    other_dp: Counter = field(default_factory=Counter)  # {'ET 200S (IM 151-1)': n}
    gsd: Counter = field(default_factory=Counter)       # {'GSD dosyası': n}
    pn: int = 0
    inventory: Counter = field(default_factory=Counter)  # {(mlfb, fw): n}
    ratio: float = 0.0                                  # güvenilir düğüm oranı (PN hariç)
    sure: bool = False                                  # PN dışındaki tüm düğümler doğrulanmış
    low_nodes: int = 0

    @property
    def distributed_text(self) -> str:
        """'ET 200M ×5 (IM 153-2) · GSD ×2 · PN ×1' (Word 'Saha I/O ve cihazlar')."""
        parts = []
        by_fam: dict[str, list] = defaultdict(list)
        for k, n in sorted(self.et200m.items()):
            fam, _, im = k.partition(" (")
            by_fam[fam].append((im.rstrip(")"), n))
        for fam, lst in by_fam.items():
            parts.append(f"{fam} ×{sum(n for _, n in lst)} (" + ", ".join(im for im, _ in lst) + ")")
        for k, n in sorted(self.other_dp.items()):
            fam, _, im = k.partition(" (")
            parts.append(f"{fam} ×{n}" + (f" ({im.rstrip(')')})" if im else ""))
        if sum(self.gsd.values()):
            parts.append(f"GSD ×{sum(self.gsd.values())}")
        if self.pn:
            parts.append(f"PN ×{self.pn}")
        return " · ".join(parts)

    @property
    def line(self) -> str:
        """'CPU 410-5H V8.3 ×2 · CP 443-5 ×2 · ET 200M ×5 (IM 153-2) · GSD ×2'."""
        parts = []
        for title, items in (("", self.cpus), ("", self.cps)):
            c: Counter = Counter()
            for mlfb, fw, name in items:
                c[(f"{name or mlfb}" + (f" {fw}" if fw else "")).strip()] += 1
            parts += [f"{k} ×{n}" if n > 1 else k for k, n in c.items()]
        d = self.distributed_text
        if d:
            parts.append(d)
        return " · ".join(parts) or "CPU bulunamadı"


def tree_stations(nodes: list) -> list[TreeStation]:
    """Düğümleri (proje, station) bazında özetler."""
    by: dict[tuple, TreeStation] = {}
    for n in nodes:
        by.setdefault((n.project, n.station), TreeStation(n.project, n.station, n.station_type)).nodes.append(n)
    out = []
    for ts in by.values():
        seen_dev: set = set()
        check = [n for n in ts.nodes if n.subsys != "PN"]
        for n in ts.nodes:
            if n.mlfb:
                ts.inventory[(n.mlfb, _fw_text(n.fw))] += 1
            if n.subsys == "central" and n.role == "module":
                if _CPU.match(n.mlfb or ""):
                    ts.cpus.append((n.mlfb, _fw_text(n.fw), n.family))
                elif (n.mlfb or "").startswith("6GK7"):
                    ts.cps.append((n.mlfb, _fw_text(n.fw), n.family))
            if _HSYNC.match(n.mlfb or ""):
                ts.h_sync += 1
            if _F_ORDER.match(n.mlfb or ""):
                ts.f_modules += 1
            if n.role == "head" and n.subsys in ("DP", "PN"):
                key = (n.subsys, n.dp_system, n.slave, n.obj_id)
                if key in seen_dev:
                    continue
                seen_dev.add(key)
                if n.subsys == "PN":
                    ts.pn += 1
                elif n.gsd:
                    ts.gsd[n.gsd] += 1
                elif _IM153.match(n.mlfb or ""):
                    ts.et200m[_device_label(n)] += 1
                else:
                    ts.other_dp[_device_label(n)] += 1
        good = sum(1 for n in check if n.confidence == "high")
        ts.ratio = good / len(check) if check else 0.0
        ts.sure = bool(check) and good == len(check)
        ts.low_nodes = sum(1 for n in ts.nodes if n.confidence != "high")
        out.append(ts)
    return sorted(out, key=lambda t: (t.project, t.name))


def contradicts_s7h(ts: TreeStation) -> bool:
    return any(".s7h taramasıyla çelişiyor" in (n.confirm or "") for n in ts.nodes)


def accepted(ts: TreeStation, min_ratio: float = 0.8) -> bool:
    """Ağaç station'ın HW kaynağı olabilir mi: yeterince doğrulanmış, .s7h ile çelişmiyor, CPU var."""
    return ts.ratio >= min_ratio and not contradicts_s7h(ts) and bool(ts.cpus)


# --- Tablo satırları ------------------------------------------------------------------------------------------------

HW_TREE_HEADERS = ["Station", "Rack", "Slot", "Modül", "MLFB", "FW", "DP / PN", "DP adresi", "Not"]


def _dev_group(n, labels: dict) -> str:
    if n.subsys == "central":
        return "Merkezi"
    key = (n.station, n.subsys, n.dp_system, n.slave)
    lab = labels.get(key, "")
    pos = f"DP {n.dp_system if n.dp_system is not None else '-'} / slave {n.slave if n.slave is not None else '-'}" \
        if n.subsys == "DP" else f"PN / aygıt {n.slave if n.slave is not None else '-'}"
    return f"Dağıtık I/O: {lab} · {pos}" if lab else f"Dağıtık I/O: {pos}"


def hw_tree_rows(nodes: list) -> list[list]:
    """[station, rack, slot, modül, MLFB, FW, DP/PN, not] — station | rack | slot sırası; ET 200M head + altındaki modüller
    aynı 'Dağıtık I/O' grubunda ardışık."""
    labels: dict = {}
    for n in nodes:
        if n.role == "head" and n.subsys in ("DP", "PN"):
            labels[(n.station, n.subsys, n.dp_system, n.slave)] = (
                f"GSD {n.gsd}" if n.gsd else "PROFINET IO" if n.subsys == "PN" and not n.mlfb else _device_label(n))
    rows = []
    for n in nodes:
        slot = "" if n.slot is None else str(n.slot) + (f".{n.subslot}" if n.subslot else "")
        if n.slot is None and n.subslot:
            slot = f".{n.subslot}"
        mod = (n.family or n.gsd or n.mlfb or "-")
        if n.role == "rack":
            mod = n.family or "Rack"
        note = {"rack": "rack", "head": "slave head", "submodule": "submodule"}.get(n.role, "")
        if n.confidence != "high":
            note = (note + "; " if note else "") + NOTE_VERIFY
        rows.append([n.station, "-" if n.rack is None else n.rack, slot or "-", mod, n.mlfb or (n.gsd if n.gsd else "-"),
                     n.fw or "-", _dev_group(n, labels),
                     n.address if (n.address and n.address_conf == "high") else "-", note])
    return rows


def station_line(ts: TreeStation) -> str:
    return ts.line


def unread_dp_slaves(stations: list[TreeStation]) -> int:
    """DP slave head sayısı, adresi (high) okunamayan. Adresi olmayan station'da DP slave yoksa 0 (madde çıkmaz)."""
    return sum(1 for t in stations for n in t.nodes
               if n.role == "head" and n.subsys == "DP" and not (n.address and n.address_conf == "high"))


def confirm_lines(stations: list[TreeStation]) -> list[str]:
    """Teyit edilecek noktalar: tek DP adresi maddesi + düşük güvenli düğümü olan station'lar (yasak kalıpsız)."""
    out = []
    if unread_dp_slaves(stations):
        out.append(DP_ADDRESS_CONFIRM)
    low = [(t.name, t.low_nodes) for t in stations if t.low_nodes]
    if low:
        out.append("HW ağacında doğrulanamayan düğümler (HW Config'ten MLFB / firmware kontrol et): "
                   + ", ".join(f"{n} ({c} düğüm)" for n, c in low[:8]) + (f" (+{len(low) - 8} station)" if len(low) > 8 else "") + ".")
    return out
