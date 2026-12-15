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

_CPU = re.compile(r"^6ES7 ?(41\d-|31[2-9]-|151-[78]|154-8)")   # S7-400 + S7-300 CPU + ET 200S/pro CPU (IM151-7/8, IM154-8); analyze ile aynı
_HSYNC = re.compile(r"^6ES7 ?960-1AA")
_F_ORDER = re.compile(r"^6ES7 ?(13[68]-|326-|336-)")
_IM153 = re.compile(r"^6ES7 ?153-(\d)")
_IM_OTHER = re.compile(r"^6ES7 ?(15[0-9])-(\d)")

NOTE_VERIFY = "HW Config'te doğrula"

from .mlfb_info import hw_class   # noqa: E402  (MISSING_SHORT ile birlikte: 'listede yok' kalemlerinin türü)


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


_IM1532 = re.compile(r"^6ES7 ?153-2")


def _partner_slaves(nodes) -> set:
    """Redundant IM 153-2 cihazları: head'in aynı slave'de aynı MLFB'li modül kaydı (rack'teki IM) varsa slave anahtarı
    (station, subsys, dp_system, slave). Fiziksel IM adedi = 2 / cihaz (IM 153-2 redundant çifti); kayıt yoksa 1."""
    heads = {(n.station, n.subsys, n.dp_system, n.slave): n.mlfb for n in nodes
             if n.role == "head" and n.subsys in ("DP", "PN") and n.mlfb and _IM1532.match(n.mlfb)}
    return {(n.station, n.subsys, n.dp_system, n.slave) for n in nodes
            if n.role != "head" and n.subsys in ("DP", "PN") and n.mlfb
            and heads.get((n.station, n.subsys, n.dp_system, n.slave)) == n.mlfb}


def _is_head_interface(n, heads: dict) -> bool:
    """Head'in aynı slave'deki aynı MLFB'li kaydı (arayüz / yedek IM): ayrı modül olarak sayılmaz."""
    return (n.role != "head" and n.subsys in ("DP", "PN") and bool(n.mlfb)
            and heads.get((n.station, n.subsys, n.dp_system, n.slave)) == n.mlfb)


@dataclass
class TreeStation:
    project: str
    name: str
    station_type: str
    nodes: list = field(default_factory=list)
    cpus: list = field(default_factory=list)            # [(mlfb, fw, ad)]
    cps: list = field(default_factory=list)
    stale_cpus: list = field(default_factory=list)      # aynı rack / slotta ikinci CPU kaydı (eski / artık nesne; sayılmaz)
    h_sync: int = 0
    f_modules: int = 0
    et200m: Counter = field(default_factory=Counter)    # {'ET 200M (IM 153-2)': n}
    et200m_im: Counter = field(default_factory=Counter)  # {'ET 200M (IM 153-2)': fiziksel IM adedi (redundant: 2 / cihaz)}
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
            ims = []
            for im, n in lst:
                phys = self.et200m_im.get(f"{fam} ({im})", n)
                ims.append(f"{im} ×{phys}, redundant" if phys == 2 * n else f"{im} ×{phys}" if phys != n else im)
            parts.append(f"{fam} ×{sum(n for _, n in lst)} (" + ", ".join(ims) + ")")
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
                c[(f"{name or model_of(mlfb) or mlfb}" + (f" {fw}" if fw else "")).strip()] += 1   # HW Config adı yoksa model adı (MLFB değil)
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
        seen_inv: set = set()
        cpu_pos: set = set()
        check = [n for n in ts.nodes if n.subsys != "PN"]
        heads = {(n.station, n.subsys, n.dp_system, n.slave): n.mlfb for n in ts.nodes
                 if n.role == "head" and n.subsys in ("DP", "PN") and n.mlfb}
        partners = _partner_slaves(ts.nodes)
        for n in ts.nodes:
            if n.mlfb and not _is_head_interface(n, heads):
                if n.role == "head" and n.subsys in ("DP", "PN"):
                    ik = (n.subsys, n.dp_system, n.slave, n.obj_id)
                    if ik in seen_inv:
                        continue
                    seen_inv.add(ik)
                    phys = 2 if (n.station, n.subsys, n.dp_system, n.slave) in partners and _IM153.match(n.mlfb) else 1
                else:
                    phys = 1
                ts.inventory[(n.mlfb, _fw_text(n.fw))] += phys
            if n.subsys == "central" and n.role == "module":
                if _CPU.match(n.mlfb or ""):
                    # Bir rack / slotta tek modül olur: aynı konumda ikinci CPU kaydı (eski / artık nesne) CPU sayısını şişirmez
                    pos = (n.rack, n.slot)
                    if None not in pos and pos in cpu_pos:
                        ts.stale_cpus.append((n.mlfb, _fw_text(n.fw), n.family))
                        continue
                    cpu_pos.add(pos)
                    ts.cpus.append((n.mlfb, _fw_text(n.fw), n.family))
                elif (n.mlfb or "").startswith("6GK7") or _CP_S7.match(n.mlfb or ""):
                    ts.cps.append((n.mlfb, _fw_text(n.fw), n.family))
            elif n.role == "module" and _CP_S7.match(n.mlfb or ""):
                ts.cps.append((n.mlfb, _fw_text(n.fw), n.family))      # ET 200M içindeki CP 340 / CP 341 de AS özetine girer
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
                    ts.et200m_im[_device_label(n)] += 2 if (n.station, n.subsys, n.dp_system, n.slave) in partners else 1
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

HW_HEADERS = ["Station", "Tür", "MLFB", "Model", "FW", "Adet", "V10.0 SP2"]
HW_UNREAD = "HW okunamadı"        # station HOBJECT1'den biliniyor (sayılır), HW verisi (.s7h / export) backup'ta yok
KIND_ORDER = ("Rack", "PS", "CPU", "CP", "IM", "modül", "GSD", "Aksesuar", "diğer")

_CP_S7 = re.compile(r"^6ES7 ?34[01]-")        # CP 340 / CP 341 (S7-300 seri CP): 6ES7 ailesinde ama CP
_RACK = re.compile(r"^6ES7 ?(400|390)-")
_PS = re.compile(r"^6ES7 ?(40[57]|307)-")
_IM_KIND = re.compile(r"^6ES7 ?(15\d|46\d|36\d)-")
_OTHER_KIND = re.compile(r"^6ES7 ?972-")

ACCESSORY_STATUS = "Aksesuar, uyumluluk sorunu değildir"
GSD_STATUS = "GSD cihazı, Released listesi kapsamı dışında"
NOT_FOUND_PREFIX = "Released listesinde yok"
NOT_FOUND_STATUS = NOT_FOUND_PREFIX + ", halef belirlenemedi"      # halef yoksa (kaynaklı halef varsa 'Halef: <MLFB> (kaynak)' yazılır)
MISSING_SHORT = {"cpu": "CPU", "cp": "CP", "im": "IM", "io": "modül", "field": "saha arayüzü", "net": "ağ bileşeni",
                 "acc": "aksesuar", "other": "diğer"}      # 'listede yok' kalemlerinin türü (mlfb_info.hw_class)


def is_network_component(mlfb: str) -> bool:
    """6GK5 (SCALANCE switch, SFP transceiver …): PCS 7 upgrade kapsamı dışı; hardware tabloları, Released kontrolü ve
    teklif dışında tutulur (kullanıcı kararı, 2026-12-09)."""
    return re.sub(r"[\s-]", "", (mlfb or "").upper()).startswith("6GK5")


def kind_of(mlfb: str, header: bool = False, gsd: bool = False) -> str:
    """MLFB -> Hardware tablosu türü (Rack / PS / CPU / CP / IM / modül / GSD / Aksesuar / diğer)."""
    m = (mlfb or "").strip()
    if gsd:
        return "GSD"
    if _CPU.match(m):
        return "CPU"
    if m.startswith("6GK7") or _CP_S7.match(m):
        return "CP"
    if _HSYNC.match(m) or re.match(r"^6ES7 ?960-1(AB|BB)", m):
        return "Aksesuar"
    if _RACK.match(m):
        return "Rack"
    if header or _IM_KIND.match(m):
        return "IM"
    if _PS.match(m):
        return "PS"
    if _OTHER_KIND.match(m):
        return "diğer"
    return "modül"


def model_of(mlfb: str, fallback: str = "") -> str:
    """Model: Released Modules açıklaması (kesin); yoksa projedeki HW Config adı / katalog adı; o da yoksa MLFB ailesi."""
    from .mlfb_info import SRC_FAMILY, describe
    desc, dsrc = describe(mlfb)
    if desc and dsrc != SRC_FAMILY:
        return desc
    return fallback or desc


def load_released(target: str = "V10.0SP2"):
    """Gömülü Released Modules listesi (yoksa None)."""
    from .analyze import data_dirs
    from .released_modules import ReleasedModules
    for d in data_dirs():
        if d.is_dir():
            for p in sorted(d.glob(f"released_modules_{target}*.csv")):
                try:
                    return ReleasedModules.load(p)
                except Exception:  # noqa: BLE001
                    return None
    return None


NO_FW_STATUS = "Released listesinde (HW Config bu modül için FW tutmaz)"
# HW ağacında katalog bölümünde FW_VERSION olmayan MLFB'ler (HwNode.fw_src == 'not_in_config'; ör. IM 153-2).
# tree_items doldurur; FW'siz satırın nedeni 'okunamadı' değil 'HW Config'te yok' olarak yazılır.
NO_FW_IN_CONFIG: set = set()


def v10_status(kind: str, mlfb: str, fw: str, released) -> str:
    """'V10.0 SP2' sütunu. Listede olmayan asla 'uyumlu' denmez."""
    from .released_modules import MatchStatus
    if kind == "GSD":
        return GSD_STATUS
    if kind == "Aksesuar":
        return ACCESSORY_STATUS
    if released is None:
        return "Kontrol edilmedi (Released listesi yok)"
    if not (mlfb or "").strip() or mlfb == "-":
        return "-"
    r = released.match(mlfb, fw or "")
    if r.status is MatchStatus.NOT_FOUND:
        if r.note:
            return ACCESSORY_STATUS
        from .mlfb_info import successor_text
        sx = successor_text(mlfb)         # kaynağı olan halef (Released'ta aynı ürün / hw_successors.csv); yoksa 'halef belirlenemedi'
        return f"{NOT_FOUND_PREFIX}, {sx}" if sx else NOT_FOUND_STATUS
    if r.status is MatchStatus.LISTED_FW_DIFFERS:
        return "FW güncellemesi gerekli (listede: " + ", ".join(sorted({e.fw for e in r.entries if e.fw})) + ")"
    if not fw and all(e.fw for e in r.entries):
        if mlfb in NO_FW_IN_CONFIG:
            return NO_FW_STATUS
        return "Released listesinde (FW okunamadı)"
    return "Released listesinde"


def tree_items(nodes: list) -> dict:
    """HW ağacı düğümleri -> {station: Counter{(tür, mlfb, model, fw): adet}}. submodule / interface düğümleri yazılmaz."""
    out: dict[str, Counter] = {}
    seen_dev: set = set()
    NO_FW_IN_CONFIG.update(n.mlfb for n in nodes if n.mlfb and getattr(n, "fw_src", "") == "not_in_config")
    head_mlfb = {(n.station, n.subsys, n.dp_system, n.slave): n.mlfb for n in nodes
                 if n.role == "head" and n.subsys in ("DP", "PN") and n.mlfb}
    partners = _partner_slaves(nodes)
    for n in nodes:
        if n.role == "submodule":
            # sadece Aksesuar kalıbındaki (H-Sync vb.) submodule yazılır; interface satırları yazılmaz
            if n.mlfb and kind_of(n.mlfb) == "Aksesuar":
                out.setdefault(n.station, Counter())[("Aksesuar", n.mlfb, model_of(n.mlfb, n.family or n.name), _fw_text(n.fw))] += 1
            continue
        if (n.role != "head" and n.subsys in ("DP", "PN") and n.mlfb
                and head_mlfb.get((n.station, n.subsys, n.dp_system, n.slave)) == n.mlfb):
            continue                     # head'in arayüz kaydı (aynı MLFB): ayrı modül sayılmaz
        c = out.setdefault(n.station, Counter())
        if n.role == "head" and n.subsys in ("DP", "PN"):
            key = (n.station, n.subsys, n.dp_system, n.slave, n.obj_id)
            if key in seen_dev:
                continue
            seen_dev.add(key)
        if n.gsd:
            if n.role == "head":         # GSD cihazı bir kez; altındaki modül / arayüz kayıtları ayrı yazılmaz
                c[("GSD", n.gsd, n.family or "", "")] += 1
        elif n.role == "rack":
            if n.mlfb or n.family:
                c[("Rack", n.mlfb or "", model_of(n.mlfb, n.family or n.name), _fw_text(n.fw))] += 1
        elif n.mlfb:
            phys = 2 if (n.role == "head" and (n.station, n.subsys, n.dp_system, n.slave) in partners
                         and _IM153.match(n.mlfb)) else 1          # redundant IM 153-2: fiziksel IM adedi
            c[(kind_of(n.mlfb, header=n.role == "head"), n.mlfb, model_of(n.mlfb, n.family or n.name), _fw_text(n.fw))] += phys
    return out


def merge_items(items) -> Counter:
    """Network bileşenleri (6GK5) çıkar; aynı MLFB'nin FW'siz + FW'li aynı adetli kaydı tek (FW'li). Rapor / envanter ortak."""
    out = Counter({k: n for k, n in dict(items).items() if not is_network_component(k[1])})
    with_fw: dict = {}
    for (kind, mlfb, model, fw), n in out.items():
        if fw and mlfb and (n is None or isinstance(n, int)):
            with_fw.setdefault((kind, mlfb), []).append(n)
    for key in [k for k in out if not k[3] and k[1] and (out[k] is None or (isinstance(out[k], int) and out[k]))
                and (k[0], k[1]) in with_fw]:
        fws = with_fw[key[0], key[1]]
        if out[key] is None:
            if all(x is None for x in fws):          # adedi bilinmeyen: FW'li kayıt aynı cihaz
                del out[key]
        elif sum(x for x in fws if x) == out[key]:
            del out[key]
    return out


def rows_from_items(by_station: dict, released=None) -> list[list]:
    """{station: Counter{(tür, mlfb, model, fw): adet}} -> Hardware tablosu satırları (station başına tür sırası, tekrarsız)."""
    order = {k: i for i, k in enumerate(KIND_ORDER)}
    rows = []
    for st in sorted(by_station, key=lambda s: str(s).lower()):
        if by_station[st] is None:               # station biliniyor, HW verisi backup'ta okunamadı
            rows.append([st, "-", "-", "-", "-", "-", HW_UNREAD])
            continue
        items = merge_items(by_station[st])     # aynı cihazın FW'siz + FW'li kaydı tek, 6GK5 yok
        for (kind, mlfb, model, fw), n in sorted(items.items(),
                                                 key=lambda x: (order.get(x[0][0], 99), x[0][1], x[0][3])):
            if (not mlfb and kind != "Rack") or is_network_component(mlfb):
                continue
            if kind == "Aksesuar":
                continue                 # H-Sync vb. aksesuar Hardware satırı değil (rapordaki aksesuar notu analizde kalır)
            if kind == "GSD":
                model = "GSD cihazı" + (f" {model}" if model and model != mlfb else "")
            rows.append([st, kind, mlfb or "-", model or "-", fw or "-", n, v10_status(kind, mlfb, fw, released)])
    return rows


def hw_summary_rows(nodes: list, released=None) -> list[list]:
    """HW ağacı -> station başına özet satırları (HW_HEADERS)."""
    return rows_from_items(tree_items(nodes), released)


def analysis_rows(an) -> list[list]:
    """Analysis -> Hardware tablosu satırları (hOmSave7 station'ları düğümlerden, .cfg / .s7h station'ları envanterden)."""
    released = load_released() if an.released_list else None
    tree = tree_items(an.hw_tree) if an.hw_tree else {}
    items: dict = {}
    for st in an.stations:
        if getattr(st, "hw_unread", False):
            items.setdefault(st.name, None)       # aynı adlı okunmuş station varsa onun satırları kalır
            continue
        if st.kind == "hwtree" and st.name in tree:
            items[st.name] = tree[st.name]
            continue
        if items.get(st.name, 0) is None:
            items[st.name] = Counter()      # aynı adlı okunmuş station var: okunamadı işareti kalkar
        c = items.setdefault(st.name, Counter())
        for (order, fw), n in st.inventory.items():
            c[(kind_of(order), order, model_of(order, (getattr(st, "names", None) or {}).get(order, "")), fw)] += n
        for k, n in st.gsd.items():
            m = re.match(r"(.*) \((.*)\)$", k)
            c[("GSD", m.group(2) if m else k, m.group(1) if m else "", "")] += n
    return rows_from_items(items, released)


def station_summary(rows: list[list]) -> dict:
    """Hardware satırları -> {station: 'Tümü Released listesinde' | 'N modül: FW güncellemesi gerekli' ...} (Word Tablo 2)."""
    by: dict[str, dict] = {}
    for r in rows:
        s = r[6]
        d = by.setdefault(r[0], {"fw": 0, "yok": 0, "oku": 0, "ok": 0, "nc": 0, "oku_m": Counter(), "cfg_m": Counter(),
                                 "yok_k": Counter(), "unread": False})
        n = r[5] if isinstance(r[5], int) else 1
        if s == HW_UNREAD:
            d["unread"] = True
        elif "HW Config bu modül için FW tutmaz" in s:
            d["ok"] += n
            d["cfg_m"][re.sub(r"\s*-\s+", " ", str(r[3] or r[2])).strip()] += n
        elif s.startswith("Kontrol edilmedi"):
            d["nc"] += n
        elif s.startswith("FW güncellemesi"):
            d["fw"] += n
        elif s.startswith(NOT_FOUND_PREFIX):
            d["yok"] += n
            d["yok_k"][MISSING_SHORT.get(hw_class(str(r[2]))[0], "diğer")] += n
        elif "FW okunamadı" in s:
            d["oku"] += n
            d["oku_m"][re.sub(r"\s*-\s+", " ", str(r[3] or r[2])).strip()] += n     # 'ET 200M- IM 153-2' -> 'ET 200M IM 153-2' 
        elif s.startswith("Released listesinde"):
            d["ok"] += n
    out = {}
    for st, d in by.items():
        if d["unread"]:
            out[st] = "HW backup'ta okunamadı (.s7h yok)"
            continue
        parts = []
        if d["fw"]:
            parts.append(f"{d['fw']} modül FW güncellemesi gerektiriyor")
        if d["yok"]:
            kinds = ", ".join(f"{k} ×{v}" for k, v in d["yok_k"].most_common())
            parts.append(f"{d['yok']} modül listede yok ({kinds})" if kinds else f"{d['yok']} modül listede yok")
        if d["oku"]:
            mods = ", ".join(f"{m} ×{k}" for m, k in d["oku_m"].most_common(3))
            parts.append(f"{mods}: tip listede var, FW backup'tan okunamadı (HW Config'te bak)")
        base = ("Kontrol edilmedi (Released listesi yok)" if d["nc"] and not d["ok"] else "Tüm modüller listede")
        if d["cfg_m"]:
            mods = ", ".join(f"{m} ×{k}" for m, k in d["cfg_m"].most_common(3))
            parts.append(f"{mods}: tip listede var, HW Config FW tutmaz (firmware online kontrol edilmeli)")
            if len(parts) == 1:
                parts.insert(0, base)
        out[st] = "; ".join(parts) or base
    return out


def station_line(ts: TreeStation) -> str:
    return ts.line


def unread_dp_slaves(stations: list[TreeStation]) -> int:
    """DP slave head sayısı, adresi (high) okunamayan. Adresi olmayan station'da DP slave yoksa 0 (madde çıkmaz)."""
    return sum(1 for t in stations for n in t.nodes
               if n.role == "head" and n.subsys == "DP" and not (n.address and n.address_conf == "high"))


def confirm_lines(stations: list[TreeStation]) -> list[str]:
    """Teyit edilecek noktalar: düşük güvenli düğümü olan station'lar (yasak kalıpsız). DP adresi çıktıda yer almaz."""
    out = []
    low = [(t.name, t.low_nodes) for t in stations if t.low_nodes]
    if low:
        out.append("HW ağacında doğrulanamayan düğümler (HW Config'ten MLFB / firmware kontrol et): "
                   + ", ".join(f"{n} ({c} düğüm)" for n, c in low[:8]) + (f" (+{len(low) - 8} station)" if len(low) > 8 else "") + ".")
    return out
