"""Envanter 'Bağlantılar' bölümü: NetPro benzeri görsel + etkileşimli çizim (HTML parçası).

`render(inv) -> str`. İki düzen:
- **Bus düzeni** (subnet + arayüz verisi `NetPro.interfaces` çözüldüyse): üstte her subnet için yatay bus çizgisi (Industrial Ethernet
  yeşil kalın, PROFIBUS mor, MPI turuncu; solda ad + tür), altında station kutuları (AS satırı, sonra PC / diğer satırı), kutuda
  modül kartları (arayüz adı + subnet renginde kare) ve her bağlı arayüzden ilgili bus çizgisine dikey kablo. Her station kendi x
  aralığına sahiptir (kablolar başka kutunun üstünden geçmez); geniş çizim yatay kaydırılır.
- **Grid düzeni** (subnet / arayüz çözülemediyse, uyumluluk): station kutuları ızgarası, seçilince bağlantı eğrileri.
Her iki düzende bağlantı tablosu başlangıçta kapalıdır; station'a (veya kartına) tıklayınca 'Bağlantılar: <station>' tablosu
aşağı doğru açılır, 'Kapat' / aynı station'a tekrar tıklama kapatır. Seçili station'ın partnerleri kutu kenarıyla vurgulanır.
Dar ekranda (≤640px) çizim yerine chip + kart düzeni.

Kaynak alanlar: `inv.netpro` (parsers.netpro.NetPro: connections, pc_stations, interfaces), `inv.pc_evidence` (PC rolleri),
`inv.hw_tree_stations` / `inv.hw_stations` (CPU adı). Tür / Aktif / Subnet sütunları yalnız parsers.netpro doğrulanmış alanları
doldurduysa yazılır. Dış kütüphane yok (inline CSS + SVG + vanilla JS). Bağlantı yoksa '' döner.
"""
from __future__ import annotations

import html
import json

from . import netpro_view

MAX_COLS = 5            # grid: bir satırdaki kutu sayısı
BOX_W, BOX_H = 180, 46
BOX_H_IF = 60           # arayüz özeti satırı olan kutu
GAP_X, GAP_Y = 12, 14
MARGIN = 10
BAND_TITLE_H = 26
VIEW_W = MARGIN * 2 + MAX_COLS * BOX_W + (MAX_COLS - 1) * GAP_X

# bus düzeni
LABEL_W = 176           # solda subnet / satır adı sütunu
LANE_H = 38             # iki bus çizgisi arası
CARD_W, CARD_H = 70, 36
CARD_GAP = 4
MAX_CARDS = 10
BUS_BOX_H = 8 + CARD_H + 8 + 30      # kartlar üstte, ad altta
BUS_BOX_PLAIN_H = 46
BUS_MIN_W = 118
BUS_GAP = 14
ROW_GAP = 26
REPEAT_LABEL_EVERY = 900

# (öznitelik adları, sütun başlığı); bağlantı nesnesinde varsa sütun yazılır
_OPT_FIELDS = (
    (("conn_type_name", "connection_type", "type_name"), "Tür"),
    (("active", "is_active", "aktif"), "Aktif"),
    (("subnet", "subnet_name"), "Subnet"),
)
ROLE_LABEL = {"es": "ES", "ph": "PH", "client": "client", "standby": "standby", "server": "server", "single": "single", "os": "OS"}
_LANE_TYPE = {"eth": "Industrial Ethernet", "pb": "PROFIBUS", "mpi": "MPI", "other": ""}


def _e(v) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


def _clip(s: str, n: int) -> str:
    s = str(s or "")
    return s if len(s) <= n else s[: max(n - 1, 1)] + "…"


def _json(obj) -> str:
    """script içine güvenli JSON: '<', '>', '&' ve satır ayırıcıları kaçırılır (</script> çıkamaz)."""
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def _opt(c, names):
    for n in names:
        v = getattr(c, n, None)
        if v is not None and v != "":
            return v
    return None


def _opt_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Evet" if v else "Hayır"
    return str(v)


def _subnet_kind(text: str) -> str:
    t = (text or "").casefold()
    if "[ie]" in t:
        return "eth"
    if "profibus" in t or t.startswith("pb"):
        return "pb"
    if "ethernet" in t or "industrial" in t or t.startswith("eth"):
        return "eth"
    return "other" if t else ""


_KIND_CLASS = {"eth": "eth", "pb": "pb", "mpi": "other", "ETH": "eth", "PB": "pb", "MPI": "other"}
_LANE_KIND = {"ETH": "eth", "PB": "pb", "MPI": "mpi"}


def _link_kind(c, text: str) -> str:
    k = getattr(c, "subnet_kind", "") or ""
    return _KIND_CLASS.get(k, "") or _subnet_kind(text)


def _link_label(text: str) -> str:
    """'A [IE] / A [IE]' -> 'A' (çizgi etiketi kısa; tam metin tabloda)."""
    names = []
    for p in str(text or "").split(" / "):
        p = p.rsplit(" [", 1)[0].strip()
        if p and p not in names:
            names.append(p)
    return " / ".join(names)


def _gkey(i) -> tuple:
    """Subnet grup anahtarı: multiproject adı olanlar projeler arasında birleşir, olmayanlar proje başına ayrı."""
    return ("mp", i.mp_subnet.casefold()) if i.mp_subnet else ("p", str(i.project), i.subnet_id)


def _subnet_groups(np_) -> list[dict]:
    """Subnet -> bağlı station modülleri (S7Netze arayüzleri).
    [{key, name, title, alias, kind (eth|pb|mpi|other), members: [(station, modül)]}]"""
    groups: dict = {}
    for i in getattr(np_, "interfaces", None) or []:
        if i.subnet_id is None or not i.subnet:
            continue
        key = _gkey(i)
        g = groups.setdefault(key, {"key": key, "name": i.subnet, "mp": i.mp_subnet, "project": str(i.project or ""),
                                    "kind": _LANE_KIND.get(i.kind, "other"),
                                    "members": [], "names": set()})
        g["names"].add(i.subnet)
        lab = f"{i.module} {i.interface}" if i.interface else i.module
        if (i.station, lab) not in g["members"]:
            g["members"].append((i.station, lab))
    out = []
    for g in groups.values():
        names = sorted(g.pop("names"))
        title = g["mp"] or names[0]
        g["title"] = title
        g["alias"] = ", ".join(n for n in names if n != title)
        out.append(g)
    out.sort(key=lambda g: ({"eth": 0, "pb": 1, "mpi": 2}.get(g["kind"], 3), g["title"].casefold()))
    return out


def _cpu_map(inv) -> dict:
    """{ad.casefold(): (görünen ad, 'CPU 417-4H' ya da '', H mi)}"""
    out: dict = {}
    try:
        from .readiness import is_h_station
    except Exception:  # noqa: BLE001 - yalnız H etiketi kaybolur
        is_h_station = None
    for s in getattr(inv, "hw_tree_stations", None) or []:
        name = str(getattr(s, "name", "") or "")
        if not name:
            continue
        cpu = ""
        cpus = getattr(s, "cpus", None) or []
        if cpus:
            try:
                mlfb, _fw, ad = cpus[0]
                cpu = str(ad or mlfb or "")
            except (TypeError, ValueError):
                cpu = ""
        h = False
        if is_h_station is not None:
            try:
                h = bool(is_h_station(s))
            except Exception:  # noqa: BLE001
                h = False
        out.setdefault(name.casefold(), (name, cpu, h))
    for s in getattr(inv, "hw_stations", None) or []:
        name = str(s.get("name", "") if isinstance(s, dict) else getattr(s, "name", "") or "")
        if name:
            out.setdefault(name.casefold(), (name, "", False))
    return out


def _pc_roles(inv, netpro) -> dict:
    """{pc adı.casefold(): rol etiketi}; pc_evidence yoksa readiness'tan NetPro'dan türetilir."""
    ev = getattr(inv, "pc_evidence", None) or {}
    if not ev and netpro is not None:
        try:
            from .readiness import pc_station_evidence
            ev = pc_station_evidence(netpro)
        except Exception:  # noqa: BLE001
            ev = {}
    roles: dict = {}
    try:
        from .readiness import single_pcs
        singles = {str(n) for n in single_pcs(ev)} if ev else set()
    except Exception:  # noqa: BLE001
        singles = set()
    master = {str(n) for n in (getattr(ev, "master_os", None) or [])}
    for key in ("es", "ph", "client", "standby", "os"):
        for n in ev.get(key, []) if ev else []:
            n = str(n)
            if key == "os":
                lab = "single" if n in singles and n not in master else ("server" if n in master else "OS")
            else:
                lab = ROLE_LABEL[key]
            roles.setdefault(n.casefold(), (n, lab))
    return roles


def _station_ifaces(np_, name: str) -> list:
    fn = getattr(np_, "station_interfaces", None)
    if fn is None:
        return []
    try:
        return list(fn(name))
    except Exception:  # noqa: BLE001
        return []


def _bus_model(nodes: dict, np_, groups: list[dict]) -> dict | None:
    """Bus düzeni geometrisi; subnet'e bağlı arayüz yoksa None (grid'e düşülür).
    Her station ayrı bir x aralığı alır (kablolar başka kutunun üstünden geçmez); satırlar AS / PC / diğer."""
    if not groups or np_ is None:
        return None
    lane_of = {g["key"]: j for j, g in enumerate(groups)}
    cards_of: dict = {}
    used = False
    for k, v in nodes.items():
        cards = []
        for i in _station_ifaces(np_, v["name"]):
            lane = lane_of.get(_gkey(i)) if (i.subnet_id is not None and i.subnet) else None
            l1 = i.interface or i.module
            l2 = i.module if i.interface and i.interface != i.module else ""
            tip = " ".join(x for x in (i.module, i.interface) if x) + (f" — {i.subnet}" if lane is not None else " — subnet bağı yok")
            cards.append({"l1": l1, "l2": l2, "lane": lane, "tip": tip})
            used = used or lane is not None
        cards_of[k] = cards
    if not used:
        return None
    lane_y = [MARGIN + 16 + j * LANE_H for j in range(len(groups))]
    bands = [("as", "AS station'lar"), ("os", "OS PC / PC station'lar"), ("other", "Diğer partnerler")]
    lane_x2 = [LABEL_W + 40] * len(groups)
    by_band = {b: sorted((k for k, v in nodes.items() if v["band"] == b), key=lambda k: nodes[k]["name"].casefold())
               for b, _t in bands}
    prio = {"ES": 0, "server": 1, "single": 1, "OS": 1, "standby": 2, "client": 3, "PH": 4}
    by_band["os"].sort(key=lambda k: (prio.get(nodes[k]["sub"], 5), nodes[k]["name"].casefold()))
    # satır y'leri: AS, PC, diğer (boş satır atlanır)
    ys, y = {}, lane_y[-1] + 48
    for band, _t in bands:
        if by_band[band]:
            ys[band] = y
            y += (BUS_BOX_H if any(cards_of[k] for k in by_band[band]) else BUS_BOX_PLAIN_H) + ROW_GAP
    height = y - ROW_GAP + MARGIN
    # x dizilimi: her station ayrı x aralığı; PC'ler AS kutuları arasındaki boşluklara dağıtılır (AS'ler arasında kablo
    # geçişi için kutu çakışması olmaz), böylece iki satır da baştan dolu görünür.
    seq: list = []
    a_keys, p_keys = by_band["as"], by_band["os"]
    if a_keys and p_keys:
        chunk = -(-len(p_keys) // (len(a_keys) + 1))
        for gi in range(len(a_keys) + 1):
            seq += p_keys[gi * chunk:(gi + 1) * chunk]
            if gi < len(a_keys):
                seq.append(a_keys[gi])
    else:
        seq = a_keys + p_keys
    seq += by_band["other"]
    placed: dict = {}
    rows: list = []
    x = LABEL_W + BUS_GAP
    for k in seq:
        cards = cards_of[k][:MAX_CARDS]
        band = nodes[k]["band"]
        row_cards = any(cards_of[q] for q in by_band[band])
        w = max(BUS_MIN_W, 12 + len(cards) * (CARD_W + CARD_GAP) - CARD_GAP)
        bh = BUS_BOX_H if row_cards else BUS_BOX_PLAIN_H
        geo = {"x": x, "y": ys[band], "w": w, "h": bh, "cards": [], "more": max(len(cards_of[k]) - MAX_CARDS, 0)}
        for n, c in enumerate(cards):
            cx = x + 6 + n * (CARD_W + CARD_GAP)
            geo["cards"].append(dict(c, x=cx))
            if c["lane"] is not None:
                lane_x2[c["lane"]] = max(lane_x2[c["lane"]], cx + CARD_W / 2 + 18)
        placed[k] = geo
        x += w + BUS_GAP
    width = max(x, max(lane_x2)) + MARGIN
    rows.extend({"title": t, "y": ys[b]} for b, t in bands if b in ys)
    lanes = []
    dup = {}
    for g in groups:
        dup[g["title"].casefold()] = dup.get(g["title"].casefold(), 0) + 1
    for j, g in enumerate(groups):
        typ = _LANE_TYPE.get(g["kind"], "")
        if dup[g["title"].casefold()] > 1 and g.get("project") and not g["mp"]:   # aynı ad, ayrı proje subnet'i
            typ = " · ".join(x for x in (typ, g["project"]) if x)
        lanes.append({"y": lane_y[j], "x2": lane_x2[j], "kind": g["kind"], "title": g["title"], "alias": g["alias"], "type": typ})
    return {"nodes": placed, "lanes": lanes, "rows": rows, "w": width, "h": height}


def build_model(inv) -> dict | None:
    """Çizim + tablo modeli; bağlantı yoksa None."""
    np_ = getattr(inv, "netpro", None)
    conns = list(getattr(np_, "connections", None) or [])
    if not conns:
        return None
    cpus = _cpu_map(inv)
    pcs = _pc_roles(inv, np_)
    for p in getattr(np_, "pc_stations", None) or []:
        n = str(getattr(p, "name", "") or "")
        if n:
            pcs.setdefault(n.casefold(), (n, "PC"))

    nodes: dict = {}                    # casefold -> dict(name, band, sub)

    def add(name: str, band: str | None = None):
        name = str(name or "").strip()
        if not name:
            return None
        k = name.casefold()
        if k in nodes:
            return k
        if k in pcs:
            nm, lab = pcs[k]
            nodes[k] = {"name": nm, "band": "os", "sub": lab}
        elif band == "as" or k in cpus:
            nm, cpu, h = cpus.get(k, (name, "", False))
            sub = " · ".join(x for x in (cpu, "H" if h and "H" not in cpu.split() else "") if x)
            nodes[k] = {"name": nm, "band": "as", "sub": sub}
        else:
            nodes[k] = {"name": name, "band": "other", "sub": ""}
        return k

    for k in cpus:
        add(cpus[k][0], "as")
    for k in pcs:
        add(pcs[k][0])
    rows_src = []
    for c in netpro_view.unique(conns):
        a = add(getattr(c, "station", ""), "as")
        b = add(netpro_view.partner_station_of(c))
        rows_src.append((c, a, b))
    for i in getattr(np_, "interfaces", None) or []:      # bağlantısı olmayan ama subnet'e bağlı station'lar da çizilir
        if i.subnet_id is not None and i.subnet:
            add(i.station)

    # station kutusundaki arayüz özeti (yalnız S7Netze'den doğrulanmış arayüz / subnet bağı varsa)
    for v in nodes.values():
        v["ifs"] = netpro_view.interface_summary(np_, v["name"]) if np_ is not None else ""
    box_h = BOX_H_IF if any(v["ifs"] for v in nodes.values()) else BOX_H

    # grid yerleşimi (bus düzeni yoksa kullanılır)
    bands = [("as", "AS station'lar"), ("os", "OS PC / PC station'lar"), ("other", "Diğer partnerler")]
    order = {}
    pos = []
    y = MARGIN
    for band, title in bands:
        keys = sorted((k for k, v in nodes.items() if v["band"] == band), key=lambda k: nodes[k]["name"].casefold())
        if not keys:
            continue
        pos.append({"title": title, "y": y})
        y += BAND_TITLE_H
        for i, k in enumerate(keys):
            r, col = divmod(i, MAX_COLS)
            order[k] = len(order)
            nodes[k].update(x=MARGIN + col * (BOX_W + GAP_X), y=y + r * (box_h + GAP_Y), idx=order[k])
        y += ((len(keys) - 1) // MAX_COLS + 1) * (box_h + GAP_Y) + 6
    height = y + MARGIN
    ordered = sorted(nodes.values(), key=lambda v: v["idx"])

    groups = _subnet_groups(np_)
    bus = None
    try:
        bus = _bus_model(nodes, np_, groups)
    except Exception:  # noqa: BLE001 - bus düzeni kurulamazsa grid'e düş
        bus = None
    if bus is not None:
        for k, geo in bus["nodes"].items():
            nodes[k]["bus"] = geo

    table, links = [], []
    names = {str(n).casefold() for n in (getattr(np_, "project_names", None) or [])}
    opt_cols = [(names_, head) for names_, head in _OPT_FIELDS
                if any(_opt(c, names_) is not None for c, _a, _b in rows_src)]
    for c, a, b in rows_src:
        sub = ""
        for names_, head in opt_cols:
            if head == "Subnet":
                sub = _opt_text(_opt(c, names_))
        cells = [netpro_view._hex(getattr(c, "local_id", None)), netpro_view._hex(getattr(c, "partner_id", None)),
                 netpro_view.partner_netpro(c), getattr(c, "name", "") or "-", getattr(c, "station", "") or "-",
                 netpro_view._in_backup(c, names)]
        cells += [_opt_text(_opt(c, n)) for n, _h in opt_cols]
        ti = len(table)
        ai = nodes[a]["idx"] if a else -1
        bi = nodes[b]["idx"] if b else -1
        table.append({"a": ai, "b": bi, "cells": cells})
        if ai >= 0 and bi >= 0 and ai != bi:
            links.append([ai, bi, _link_kind(c, sub), _link_label(sub), ti])
    return {"nodes": ordered, "bands": pos, "height": height, "table": table, "links": links,
            "opt": [h for _n, h in opt_cols], "box_h": box_h, "subnets": groups, "bus": bus}


_CSS = """
.npd{--npd-bg:#fff;--npd-fg:#1b2a3a;--npd-mut:#5b6b7c;--npd-line:#c9d3dd;--npd-box:#f1f5f9;--npd-boxb:#9fb0c1;
--npd-navy:#00283c;--npd-acc:#009999;--npd-accbg:#d9f2f2;--npd-eth:#2e9e4f;--npd-pb:#7b4fb3;--npd-mpi:#d9822b;--npd-oth:#009999;
font:13px/1.45 "Segoe UI",system-ui,sans-serif;color:var(--npd-fg);margin:12px 0}
:root:not([data-theme="light"]) .npd{}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .npd{--npd-bg:#0f1b26;--npd-fg:#e6edf3;--npd-mut:#9fb0c1;
--npd-line:#2b3d4f;--npd-box:#17283a;--npd-boxb:#4b6580;--npd-navy:#7fd1d1;--npd-acc:#2fc4c4;--npd-accbg:#10404a;--npd-eth:#4cc872;--npd-pb:#b18cf0;--npd-mpi:#f0a050;--npd-oth:#2fc4c4}}
:root[data-theme="dark"] .npd{--npd-bg:#0f1b26;--npd-fg:#e6edf3;--npd-mut:#9fb0c1;--npd-line:#2b3d4f;--npd-box:#17283a;--npd-boxb:#4b6580;
--npd-navy:#7fd1d1;--npd-acc:#2fc4c4;--npd-accbg:#10404a;--npd-eth:#4cc872;--npd-pb:#b18cf0;--npd-mpi:#f0a050;--npd-oth:#2fc4c4}
.npd *{box-sizing:border-box}
.npd-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:6px 0;color:var(--npd-mut)}
.npd-bar b{color:var(--npd-fg)}
.npd button{font:inherit;cursor:pointer;border:1px solid var(--npd-acc);background:transparent;color:var(--npd-acc);border-radius:4px;padding:2px 10px}
.npd button:hover,.npd button:focus-visible{background:var(--npd-accbg)}
.npd-svgwrap{background:var(--npd-bg);border:1px solid var(--npd-line);border-radius:6px;padding:4px}
.npd svg{width:100%;height:auto;display:block;overflow:visible}
.npd-svgwrap.bus{overflow-x:auto;overflow-y:hidden}
.npd-svgwrap.bus svg{width:auto;max-width:none;overflow:hidden}
.npd svg text{font-family:inherit;fill:var(--npd-fg)}
.npd-band{font-size:12px;font-weight:600;fill:var(--npd-navy)!important}
.npd-n rect{fill:var(--npd-box);stroke:var(--npd-boxb);stroke-width:1}
.npd-n{cursor:pointer;outline:none}
.npd-n .t{font-size:12.5px;font-weight:600}
.npd-n .s{font-size:11px;fill:var(--npd-mut)}
.npd-n:hover rect,.npd-n:focus-visible rect{stroke:var(--npd-acc);stroke-width:2}
.npd-n.hl rect{stroke:var(--npd-acc);fill:var(--npd-accbg);stroke-width:1.5}
.npd-n.sel rect{stroke:var(--npd-navy);fill:var(--npd-accbg);stroke-width:2.5}
.npd.has-sel .npd-n:not(.hl):not(.sel){opacity:.35}
.npd-l{fill:none;stroke-width:2;stroke:var(--npd-oth)}
.npd-l.eth{stroke:var(--npd-eth)}.npd-l.pb{stroke:var(--npd-pb);stroke-dasharray:6 3}
.npd-ll{font-size:10.5px}
.npd .npd-n rect.npd-card{fill:var(--npd-bg);stroke:var(--npd-boxb);stroke-width:1}
.npd-n .c1{font-size:10.5px;font-weight:600}
.npd-n .c2{font-size:9.5px;fill:var(--npd-mut)}
.npd .npd-n rect.npd-sq{stroke:none}
.npd .npd-n rect.npd-sq.eth,.npd-d.eth{fill:var(--npd-eth)}.npd .npd-n rect.npd-sq.pb,.npd-d.pb{fill:var(--npd-pb)}
.npd .npd-n rect.npd-sq.mpi,.npd-d.mpi{fill:var(--npd-mpi)}.npd .npd-n rect.npd-sq.other,.npd-d.other{fill:var(--npd-oth)}
.npd .npd-n rect.npd-sq.none{fill:none;stroke:var(--npd-boxb);stroke-width:1}
.npd-c{stroke-width:2;stroke:var(--npd-oth);fill:none}
.npd-c.eth{stroke:var(--npd-eth);stroke-width:2.5}.npd-c.pb{stroke:var(--npd-pb)}.npd-c.mpi{stroke:var(--npd-mpi)}
.npd-n.sel .npd-c{stroke-width:3.5}
.npd-lane{stroke-width:3;stroke:var(--npd-oth);stroke-linecap:round}
.npd-lane.eth{stroke:var(--npd-eth);stroke-width:5}.npd-lane.pb{stroke:var(--npd-pb)}.npd-lane.mpi{stroke:var(--npd-mpi)}
.npd-lt{font-size:12px;font-weight:600}
.npd-lt2{font-size:10px;fill:var(--npd-mut)!important}
.npd-lr{font-size:11px;font-weight:600;paint-order:stroke;stroke:var(--npd-bg);stroke-width:4px;stroke-linejoin:round}
.npd-chips{display:none;flex-wrap:wrap;gap:6px;margin:6px 0}
.npd-chips button.sel{background:var(--npd-acc);color:var(--npd-bg)}
.npd-tp{max-height:0;overflow:hidden;visibility:hidden;transition:max-height .35s ease,visibility 0s .35s}
.npd-tp.open{visibility:visible;transition:max-height .35s ease,visibility 0s}
@media (prefers-reduced-motion:reduce){.npd-tp,.npd-tp.open{transition:none}}
.npd-th{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:8px;padding-bottom:2px;border-bottom:2px solid var(--npd-acc)}
.npd table{width:100%;border-collapse:collapse;margin-top:4px}
.npd th{background:#00283c;color:#fff;text-align:left;padding:5px 8px;font-weight:600}
.npd td{padding:4px 8px;border-bottom:1px solid var(--npd-line);word-break:break-word}
.npd tbody tr{cursor:pointer}.npd tbody tr:hover{background:var(--npd-accbg)}
.npd tr[hidden]{display:none}
.npd-leg{display:flex;flex-wrap:wrap;gap:14px;margin:4px 0;color:var(--npd-mut);font-size:12px}
.npd-leg i{display:inline-block;width:22px;height:0;border-top:3px solid;vertical-align:middle;margin-right:4px}
.npd-n .s.i{font-size:10.5px}
.npd-subs{margin:8px 0;display:flex;flex-direction:column;gap:3px;font-size:12.5px}
.npd-subs.bus{display:none}
.npd-sub{display:flex;gap:8px;align-items:baseline}
.npd-sub i{flex:0 0 28px;height:0;border-top:4px solid var(--npd-oth);transform:translateY(-3px)}
.npd-sub.eth i{border-color:var(--npd-eth)}.npd-sub.pb i{border-color:var(--npd-pb);border-top-style:dashed}.npd-sub.mpi i{border-color:var(--npd-mpi)}
@media (max-width:640px){
.npd-svgwrap{display:none}.npd-chips{display:flex}.npd-subs.bus{display:flex}
.npd thead{display:none}.npd table,.npd tbody,.npd tr,.npd td{display:block;width:100%}
.npd tr{border:1px solid var(--npd-line);border-radius:6px;margin:6px 0;padding:4px 0}
.npd td{border:0;padding:2px 10px}.npd td::before{content:attr(data-h) ": ";color:var(--npd-mut)}.npd td:empty{display:none}}
"""

_JS = r"""
(function(){
var root=document.getElementById('npd-root');if(!root)return;
var D=JSON.parse(document.getElementById('npd-data').textContent);
var NS='http://www.w3.org/2000/svg',sel=-1,openAll=false;
var els={},chips={};
root.querySelectorAll('.npd-n').forEach(function(g){els[g.getAttribute('data-n')]=g;});
root.querySelectorAll('.npd-chips button').forEach(function(b){chips[b.getAttribute('data-n')]=b;});
var rows=Array.prototype.slice.call(root.querySelectorAll('tbody tr'));
var linkG=root.querySelector('.npd-links'),info=root.querySelector('.npd-info'),all=root.querySelector('.npd-all');
var tp=root.querySelector('.npd-tp'),tt=root.querySelector('.npd-tt'),closeB=root.querySelector('.npd-close');
function mid(n){return D.nodes[n];}
function draw(i){
  if(D.mode!=='grid'||!linkG)return;
  while(linkG.firstChild)linkG.removeChild(linkG.firstChild);
  if(i<0)return;
  var drawn={};
  D.links.forEach(function(l){
    var o=l[0]===i?l[1]:(l[1]===i?l[0]:-1);if(o<0||drawn[o+l[2]+l[3]])return;drawn[o+l[2]+l[3]]=1;
    var a=mid(i),b=mid(o),w=D.w,h=D.h,x1=a.x+w/2,x2=b.x+w/2,y1,y2,d;
    if(Math.abs(a.y-b.y)<2){y1=a.y;y2=b.y;var yc=a.y-34;d='M'+x1+' '+y1+' C'+x1+' '+yc+' '+x2+' '+yc+' '+x2+' '+y2;}
    else{y1=b.y>a.y?a.y+h:a.y;y2=b.y>a.y?b.y:b.y+h;var ym=(y1+y2)/2;d='M'+x1+' '+y1+' C'+x1+' '+ym+' '+x2+' '+ym+' '+x2+' '+y2;}
    var p=document.createElementNS(NS,'path');p.setAttribute('d',d);p.setAttribute('class','npd-l '+l[2]);linkG.appendChild(p);
    if(l[3]){var t=document.createElementNS(NS,'text');t.setAttribute('x',(x1+x2)/2);t.setAttribute('y',(y1+y2)/2-3);
      t.setAttribute('text-anchor','middle');t.setAttribute('class','npd-ll');t.textContent=l[3];linkG.appendChild(t);}
  });
}
function panel(open,title){
  if(open){tt.textContent=title;tp.classList.add('open');tp.style.maxHeight=tp.scrollHeight+'px';}
  else{if(tp.classList.contains('open')){tp.style.maxHeight=tp.scrollHeight+'px';void tp.offsetHeight;}
    tp.classList.remove('open');tp.style.maxHeight='0px';}
}
tp.addEventListener('transitionend',function(e){if(e.propertyName==='max-height'&&tp.classList.contains('open'))tp.style.maxHeight='none';});
function update(){
  var partners={};
  if(sel>=0)D.links.forEach(function(l){if(l[0]===sel)partners[l[1]]=1;else if(l[1]===sel)partners[l[0]]=1;});
  root.classList.toggle('has-sel',sel>=0);
  Object.keys(els).forEach(function(k){var c=els[k].classList;c.toggle('sel',+k===sel);c.toggle('hl',sel>=0&&!!partners[k]);});
  Object.keys(chips).forEach(function(k){chips[k].classList.toggle('sel',+k===sel);});
  var n=0;
  rows.forEach(function(r){var a=+r.getAttribute('data-a'),b=+r.getAttribute('data-b');
    var show=openAll||(sel>=0&&(a===sel||b===sel));r.hidden=!show;if(show)n++;});
  draw(sel);
  info.textContent='';
  if(sel>=0){var b=document.createElement('b');b.textContent=D.nodes[sel].name;info.appendChild(b);
    info.appendChild(document.createTextNode(' — '+n+' bağlantı, '+Object.keys(partners).length+' partner'));}
  else info.textContent=rows.length+' bağlantı. Tabloyu açmak için bir station\'a tıkla.';
  all.textContent=openAll?'Tümünü gizle':'Tümünü göster';
  panel(sel>=0||openAll,sel>=0?'Bağlantılar: '+D.nodes[sel].name:'Bağlantılar: tümü ('+rows.length+')');
}
function select(i){sel=(i===sel)?-1:i;openAll=false;update();}
Object.keys(els).forEach(function(k){var g=els[k];
  g.addEventListener('click',function(){select(+k);});
  g.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();select(+k);}});});
Object.keys(chips).forEach(function(k){chips[k].addEventListener('click',function(){select(+k);});});
rows.forEach(function(r){r.addEventListener('click',function(){
  var a=+r.getAttribute('data-a'),b=+r.getAttribute('data-b'),t=(sel>=0&&a===sel)?b:(sel>=0&&b===sel?a:(a>=0?a:b));
  if(t>=0&&t!==sel){sel=-1;select(t);}});});
all.addEventListener('click',function(){sel=-1;openAll=!openAll;update();});
closeB.addEventListener('click',function(){sel=-1;openAll=false;update();});
update();
})();
"""


def _legend(m) -> str:
    kinds = {l[2] for l in m["links"] if l[2]} | {g["kind"] for g in m["subnets"]}
    if not kinds:
        return ""
    names = {"eth": ("Industrial Ethernet", "var(--npd-eth)"), "pb": ("PROFIBUS", "var(--npd-pb)"),
             "mpi": ("MPI", "var(--npd-mpi)"), "other": ("Diğer subnet", "var(--npd-oth)")}
    return '<div class="npd-leg">' + "".join(
        f'<span><i style="border-color:{names[k][1]}"></i>{_e(names[k][0])}</span>'
        for k in ("eth", "pb", "mpi", "other") if k in kinds) + "</div>"


def _svg_grid(m) -> list[str]:
    nodes, bh = m["nodes"], m["box_h"]
    out = [f'<div class="npd-svgwrap"><svg viewBox="0 0 {VIEW_W} {m["height"]}" role="img" '
           'aria-label="NetPro station ve bağlantı çizimi" preserveAspectRatio="xMidYMin meet">']
    for b in m["bands"]:
        out.append(f'<text class="npd-band" x="{MARGIN}" y="{b["y"] + 16}">{_e(b["title"])}</text>')
    out.append('<g class="npd-links"></g>')
    for v in nodes:
        sub, ifs = v["sub"], v.get("ifs", "")
        tip = v["name"] + (" · " + sub if sub else "") + ("\n" + ifs.replace(" · ", "\n") if ifs else "")
        out.append(
            f'<g class="npd-n" data-n="{v["idx"]}" tabindex="0" role="button" aria-label="{_e(v["name"])}">'
            f'<title>{_e(tip)}</title>'
            f'<rect x="{v["x"]}" y="{v["y"]}" width="{BOX_W}" height="{bh}" rx="5"/>'
            f'<text class="t" x="{v["x"] + 8}" y="{v["y"] + 19}">{_e(_clip(v["name"], 24))}</text>'
            f'<text class="s" x="{v["x"] + 8}" y="{v["y"] + 35}">{_e(_clip(sub, 30))}</text>'
            + (f'<text class="s i" x="{v["x"] + 8}" y="{v["y"] + 51}">{_e(_clip(ifs, 32))}</text>' if ifs else "")
            + "</g>")
    out.append("</svg></div>")
    return out


def _svg_bus(m) -> list[str]:
    bus = m["bus"]
    W, H = int(bus["w"]), int(bus["h"])
    out = [f'<div class="npd-svgwrap bus"><svg viewBox="0 0 {W} {H}" style="width:{W}px;height:{H}px" role="img" '
           'aria-label="NetPro subnet ve station çizimi">']
    for r in bus["rows"]:
        out.append(f'<text class="npd-band" x="{MARGIN}" y="{r["y"] + 16}">{_e(r["title"])}</text>')
    for ln in bus["lanes"]:
        y = ln["y"]
        full = ln["title"] + (f" ({ln['alias']})" if ln["alias"] else "")
        out.append(f'<g class="npd-lanes"><title>{_e(full + (" — " + ln["type"] if ln["type"] else ""))}</title>'
                   f'<text class="npd-lt" x="{MARGIN}" y="{y - 1}">{_e(_clip(ln["title"], 24))}</text>'
                   + (f'<text class="npd-lt2" x="{MARGIN}" y="{y + 11}">{_e(_clip(ln["type"], 30))}</text>' if ln["type"] else "")
                   + f'<line class="npd-lane {ln["kind"]}" x1="{LABEL_W - 6}" y1="{y}" x2="{ln["x2"]:.0f}" y2="{y}"/>')
        xr = LABEL_W + REPEAT_LABEL_EVERY
        while xr < ln["x2"] - 120:
            out.append(f'<text class="npd-lr" x="{xr}" y="{y - 6}">{_e(_clip(ln["title"], 24))}</text>')
            xr += REPEAT_LABEL_EVERY
        out.append("</g>")
    for v in m["nodes"]:
        geo = v.get("bus")
        if not geo:
            continue
        x, y, w, h = geo["x"], geo["y"], geo["w"], geo["h"]
        sub, ifs = v["sub"], v.get("ifs", "")
        tip = v["name"] + (" · " + sub if sub else "") + ("\n" + "\n".join(c["tip"] for c in geo["cards"]) if geo["cards"] else "")
        if geo["more"]:
            tip += f"\n(+{geo['more']} arayüz daha)"
        g = [f'<g class="npd-n" data-n="{v["idx"]}" tabindex="0" role="button" aria-label="{_e(v["name"])}">',
             f'<title>{_e(tip)}</title>', f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5"/>']
        cy = y + 8
        for c in geo["cards"]:
            cx = c["x"]
            kind = bus["lanes"][c["lane"]]["kind"] if c["lane"] is not None else "none"
            if c["lane"] is not None:
                ly = bus["lanes"][c["lane"]]["y"]
                mx = cx + CARD_W / 2
                g.append(f'<line class="npd-c {kind}" x1="{mx:.0f}" y1="{cy}" x2="{mx:.0f}" y2="{ly}"/>'
                         f'<circle class="npd-d {kind}" cx="{mx:.0f}" cy="{ly}" r="4"/>')
            g.append(f'<rect class="npd-card" x="{cx}" y="{cy}" width="{CARD_W}" height="{CARD_H}" rx="3"><title>{_e(c["tip"])}</title></rect>'
                     f'<rect class="npd-sq {kind}" x="{cx + 1}" y="{cy + 1}" width="{CARD_W - 2}" height="5" rx="1.5"/>'
                     f'<text class="c1" x="{cx + 4}" y="{cy + 18}">{_e(_clip(c["l1"], 11))}</text>')
            if c["l2"]:
                g.append(f'<text class="c2" x="{cx + 4}" y="{cy + 30}">{_e(_clip(c["l2"], 12))}</text>')
        if geo["cards"]:
            ty = y + 8 + CARD_H + 17
        else:
            ty = y + 19
        nch = max(int((w - 12) / 6.6), 8)
        g.append(f'<text class="t" x="{x + 6}" y="{ty}">{_e(_clip(v["name"], nch))}</text>')
        if sub:
            g.append(f'<text class="s" x="{x + 6}" y="{ty + 14}">{_e(_clip(sub, int((w - 12) / 6.0)))}</text>')
        g.append("</g>")
        out.append("".join(g))
    out.append("</svg></div>")
    return out


def render(inv) -> str:
    """HTML parçası (div.npd); bağlantı yoksa ''."""
    m = build_model(inv)
    if not m:
        return ""
    nodes = m["nodes"]
    bus_mode = m["bus"] is not None
    out = [f"<style>{_CSS}</style>", '<div class="npd" id="npd-root">',
           '<div class="npd-bar"><span class="npd-info"></span>'
           '<button type="button" class="npd-all">Tümünü göster</button></div>']
    leg = _legend(m)
    if leg:
        out.append(leg)
    out += _svg_bus(m) if bus_mode else _svg_grid(m)
    if m["subnets"]:
        out.append(f'<div class="npd-subs{" bus" if bus_mode else ""}"><b>Subnet bağları</b>')
        for g in m["subnets"]:
            alias = f' ({_e(g["alias"])})' if g["alias"] else ""
            mem = ", ".join(f"{_e(s)}: {_e(l)}" for s, l in g["members"])
            out.append(f'<div class="npd-sub {g["kind"]}"><i></i><span><b>{_e(g["title"])}</b>{alias} — {mem}</span></div>')
        out.append("</div>")
    out.append('<div class="npd-chips">' + "".join(
        f'<button type="button" data-n="{v["idx"]}">{_e(_clip(v["name"], 30))}</button>' for v in nodes) + "</div>")
    heads = ["Local ID", "Partner ID", "Partner", "Bağlantı adı", "Station", "Partner backup'ta"] + m["opt"]
    out.append('<div class="npd-tp"><div class="npd-th"><b class="npd-tt"></b>'
               '<button type="button" class="npd-close">Kapat</button></div>')
    out.append("<table><thead><tr>" + "".join(f"<th>{_e(h)}</th>" for h in heads) + "</tr></thead><tbody>")
    for r in m["table"]:
        out.append(f'<tr data-a="{r["a"]}" data-b="{r["b"]}">' + "".join(
            f'<td data-h="{_e(h)}">{_e(c)}</td>' for h, c in zip(heads, r["cells"])) + "</tr>")
    out.append("</tbody></table></div>")
    out.append(f'<p class="npd-bar">{_e(netpro_view.SOURCE_NOTE)}</p>')
    data = {"mode": "bus" if bus_mode else "grid",
            "nodes": [{"name": v["name"], "x": v["x"], "y": v["y"]} for v in nodes], "w": BOX_W, "h": m["box_h"],
            "links": m["links"]}
    out.append(f'<script type="application/json" id="npd-data">{_json(data)}</script>')
    out.append(f"<script>{_JS}</script></div>")
    return "\n".join(out)
