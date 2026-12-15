"""Envanter 'Bağlantılar' bölümü: NetPro benzeri görsel + etkileşimli çizim (HTML parçası).

`render(inv) -> str`: üstte station kutuları (AS / OS PC / diğer), altta NetPro bağlantı tablosu
(Local ID | Partner ID | Partner | Bağlantı adı | ...). Station'a tıklanınca tablo yalnız o station'ın bağlantılarını gösterir,
çizimde station + partnerleri vurgulanır ve bağlantı çizgileri çizilir. Dış kütüphane yok (inline CSS + SVG + vanilla JS).

Kaynak alanlar: `inv.netpro` (parsers.netpro.NetPro: connections, pc_stations), `inv.pc_evidence` (PC rolleri),
`inv.hw_tree_stations` / `inv.hw_stations` (CPU adı). Tür / Aktif / Subnet sütunları yalnız parsers.netpro doğrulanmış alanları
(conn_type_name, active, subnet) doldurduysa yazılır. Bağlantı çizgisi subnet türüne göre (Industrial Ethernet yeşil, PROFIBUS mor)
ve subnet adıyla etiketlenir; station kutusunda arayüz özeti ve altta 'Subnet bağları' listesi yalnız S7Netze arayüz verisi
(`NetPro.interfaces`) varsa. Bağlantı yoksa '' döner.
"""
from __future__ import annotations

import html
import json

from . import netpro_view

MAX_COLS = 5            # bir satırdaki kutu sayısı
BOX_W, BOX_H = 180, 46
BOX_H_IF = 60           # arayüz özeti satırı olan kutu
GAP_X, GAP_Y = 12, 14
MARGIN = 10
BAND_TITLE_H = 26
VIEW_W = MARGIN * 2 + MAX_COLS * BOX_W + (MAX_COLS - 1) * GAP_X

# (öznitelik adları, sütun başlığı); bağlantı nesnesinde varsa sütun yazılır
_OPT_FIELDS = (
    (("conn_type_name", "connection_type", "type_name"), "Tür"),
    (("active", "is_active", "aktif"), "Aktif"),
    (("subnet", "subnet_name"), "Subnet"),
)
ROLE_LABEL = {"es": "ES", "ph": "PH", "client": "client", "standby": "standby", "server": "server", "single": "single", "os": "OS"}


def _e(v) -> str:
    return html.escape(str(v if v is not None else ""), quote=True)


def _clip(s: str, n: int) -> str:
    s = str(s or "")
    return s if len(s) <= n else s[: n - 1] + "…"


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


def _subnet_groups(np_) -> list[dict]:
    """Subnet -> bağlı station modülleri (S7Netze arayüzleri). Multiproject subnet adı (mp_subnet) olanlar projeler arasında
    birleşir; olmayanlar proje başına ayrı. [{name, sub (multiproject adı), kind, members: [(station, modül)]}]"""
    groups: dict = {}
    for i in getattr(np_, "interfaces", None) or []:
        if i.subnet_id is None or not i.subnet:
            continue
        key = ("mp", i.mp_subnet.casefold()) if i.mp_subnet else ("p", str(i.project), i.subnet_id)
        g = groups.setdefault(key, {"name": i.subnet, "mp": i.mp_subnet, "kind": _KIND_CLASS.get(i.kind, "other"),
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
    out.sort(key=lambda g: ({"eth": 0, "pb": 1}.get(g["kind"], 2), g["title"].casefold()))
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

    # station kutusundaki arayüz özeti (yalnız S7Netze'den doğrulanmış arayüz / subnet bağı varsa)
    for v in nodes.values():
        v["ifs"] = netpro_view.interface_summary(np_, v["name"]) if np_ is not None else ""
    box_h = BOX_H_IF if any(v["ifs"] for v in nodes.values()) else BOX_H

    # yerleşim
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
            "opt": [h for _n, h in opt_cols], "box_h": box_h, "subnets": _subnet_groups(np_)}


_CSS = """
.npd{--npd-bg:#fff;--npd-fg:#1b2a3a;--npd-mut:#5b6b7c;--npd-line:#c9d3dd;--npd-box:#f1f5f9;--npd-boxb:#9fb0c1;
--npd-navy:#00283c;--npd-acc:#009999;--npd-accbg:#d9f2f2;--npd-eth:#2e9e4f;--npd-pb:#7b4fb3;--npd-oth:#009999;
font:13px/1.45 "Segoe UI",system-ui,sans-serif;color:var(--npd-fg);margin:12px 0}
:root:not([data-theme="light"]) .npd{}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) .npd{--npd-bg:#0f1b26;--npd-fg:#e6edf3;--npd-mut:#9fb0c1;
--npd-line:#2b3d4f;--npd-box:#17283a;--npd-boxb:#4b6580;--npd-navy:#7fd1d1;--npd-acc:#2fc4c4;--npd-accbg:#10404a;--npd-eth:#4cc872;--npd-pb:#b18cf0;--npd-oth:#2fc4c4}}
:root[data-theme="dark"] .npd{--npd-bg:#0f1b26;--npd-fg:#e6edf3;--npd-mut:#9fb0c1;--npd-line:#2b3d4f;--npd-box:#17283a;--npd-boxb:#4b6580;
--npd-navy:#7fd1d1;--npd-acc:#2fc4c4;--npd-accbg:#10404a;--npd-eth:#4cc872;--npd-pb:#b18cf0;--npd-oth:#2fc4c4}
.npd *{box-sizing:border-box}
.npd-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:6px 0;color:var(--npd-mut)}
.npd-bar b{color:var(--npd-fg)}
.npd button{font:inherit;cursor:pointer;border:1px solid var(--npd-acc);background:transparent;color:var(--npd-acc);border-radius:4px;padding:2px 10px}
.npd button:hover,.npd button:focus-visible{background:var(--npd-accbg)}
.npd-svgwrap{background:var(--npd-bg);border:1px solid var(--npd-line);border-radius:6px;padding:4px}
.npd svg{width:100%;height:auto;display:block;overflow:visible}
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
.npd-chips{display:none;flex-wrap:wrap;gap:6px;margin:6px 0}
.npd-chips button.sel{background:var(--npd-acc);color:var(--npd-bg)}
.npd table{width:100%;border-collapse:collapse;margin-top:8px}
.npd th{background:#00283c;color:#fff;text-align:left;padding:5px 8px;font-weight:600}
.npd td{padding:4px 8px;border-bottom:1px solid var(--npd-line);word-break:break-word}
.npd tbody tr{cursor:pointer}.npd tbody tr:hover{background:var(--npd-accbg)}
.npd tr[hidden]{display:none}
.npd-leg{display:flex;gap:14px;margin:4px 0;color:var(--npd-mut);font-size:12px}
.npd-leg i{display:inline-block;width:22px;height:0;border-top:3px solid;vertical-align:middle;margin-right:4px}
.npd-n .s.i{font-size:10.5px}
.npd-subs{margin:8px 0;display:flex;flex-direction:column;gap:3px;font-size:12.5px}
.npd-sub{display:flex;gap:8px;align-items:baseline}
.npd-sub i{flex:0 0 28px;height:0;border-top:4px solid var(--npd-oth);transform:translateY(-3px)}
.npd-sub.eth i{border-color:var(--npd-eth)}.npd-sub.pb i{border-color:var(--npd-pb);border-top-style:dashed}
@media (max-width:640px){
.npd-svgwrap{display:none}.npd-chips{display:flex}
.npd thead{display:none}.npd table,.npd tbody,.npd tr,.npd td{display:block;width:100%}
.npd tr{border:1px solid var(--npd-line);border-radius:6px;margin:6px 0;padding:4px 0}
.npd td{border:0;padding:2px 10px}.npd td::before{content:attr(data-h) ": ";color:var(--npd-mut)}.npd td:empty{display:none}}
"""

_JS = r"""
(function(){
var root=document.getElementById('npd-root');if(!root)return;
var D=JSON.parse(document.getElementById('npd-data').textContent);
var NS='http://www.w3.org/2000/svg',sel=-1;
var els={},chips={};
root.querySelectorAll('.npd-n').forEach(function(g){els[g.getAttribute('data-n')]=g;});
root.querySelectorAll('.npd-chips button').forEach(function(b){chips[b.getAttribute('data-n')]=b;});
var rows=Array.prototype.slice.call(root.querySelectorAll('tbody tr'));
var linkG=root.querySelector('.npd-links'),info=root.querySelector('.npd-info'),all=root.querySelector('.npd-all');
function mid(n){return D.nodes[n];}
function draw(i,partners){
  while(linkG.firstChild)linkG.removeChild(linkG.firstChild);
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
function select(i){
  sel=(i===sel)?-1:i;
  var partners={};
  if(sel>=0)D.links.forEach(function(l){if(l[0]===sel)partners[l[1]]=1;else if(l[1]===sel)partners[l[0]]=1;});
  root.classList.toggle('has-sel',sel>=0);
  Object.keys(els).forEach(function(k){var c=els[k].classList;c.toggle('sel',+k===sel);c.toggle('hl',sel>=0&&!!partners[k]);});
  Object.keys(chips).forEach(function(k){chips[k].classList.toggle('sel',+k===sel);});
  var n=0;
  rows.forEach(function(r){var a=+r.getAttribute('data-a'),b=+r.getAttribute('data-b');
    var show=sel<0||a===sel||b===sel;r.hidden=!show;if(show)n++;});
  draw(sel,partners);
  all.hidden=sel<0;
  info.textContent=sel<0?(rows.length+' bağlantı (tüm station\'lar). Bir station\'a tıkla.'):
    '';
  if(sel>=0){var b=document.createElement('b');b.textContent=D.nodes[sel].name;info.appendChild(b);
    info.appendChild(document.createTextNode(' — '+n+' bağlantı, '+Object.keys(partners).length+' partner'));}
}
Object.keys(els).forEach(function(k){var g=els[k];
  g.addEventListener('click',function(){select(+k);});
  g.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();select(+k);}});});
Object.keys(chips).forEach(function(k){chips[k].addEventListener('click',function(){select(+k);});});
rows.forEach(function(r){r.addEventListener('click',function(){
  var a=+r.getAttribute('data-a'),b=+r.getAttribute('data-b'),t=(sel>=0&&a===sel)?b:(sel>=0&&b===sel?a:(a>=0?a:b));
  if(t>=0&&t!==sel)select(t);});});
all.addEventListener('click',function(){if(sel>=0)select(sel);});
select(-1);
})();
"""


def render(inv) -> str:
    """HTML parçası (div.npd); bağlantı yoksa ''."""
    m = build_model(inv)
    if not m:
        return ""
    nodes = m["nodes"]
    out = [f"<style>{_CSS}</style>", '<div class="npd" id="npd-root">',
           '<div class="npd-bar"><span class="npd-info"></span>'
           '<button type="button" class="npd-all" hidden>Tümünü göster</button></div>']
    kinds = {l[2] for l in m["links"] if l[2]} | {g["kind"] for g in m["subnets"]}
    if kinds:
        names = {"eth": ("Industrial Ethernet", "var(--npd-eth)"), "pb": ("PROFIBUS", "var(--npd-pb)"), "other": ("Diğer subnet", "var(--npd-oth)")}
        out.append('<div class="npd-leg">' + "".join(
            f'<span><i style="border-color:{names[k][1]}"></i>{_e(names[k][0])}</span>' for k in ("eth", "pb", "other") if k in kinds) + "</div>")
    out.append(f'<div class="npd-svgwrap"><svg viewBox="0 0 {VIEW_W} {m["height"]}" role="img" '
               'aria-label="NetPro station ve bağlantı çizimi" preserveAspectRatio="xMidYMin meet">')
    for b in m["bands"]:
        out.append(f'<text class="npd-band" x="{MARGIN}" y="{b["y"] + 16}">{_e(b["title"])}</text>')
    out.append('<g class="npd-links"></g>')
    bh = m["box_h"]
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
    if m["subnets"]:
        out.append('<div class="npd-subs"><b>Subnet bağları</b>')
        for g in m["subnets"]:
            alias = f' ({_e(g["alias"])})' if g["alias"] else ""
            mem = ", ".join(f"{_e(s)}: {_e(l)}" for s, l in g["members"])
            out.append(f'<div class="npd-sub {g["kind"]}"><i></i><span><b>{_e(g["title"])}</b>{alias} — {mem}</span></div>')
        out.append("</div>")
    out.append('<div class="npd-chips">' + "".join(
        f'<button type="button" data-n="{v["idx"]}">{_e(_clip(v["name"], 30))}</button>' for v in nodes) + "</div>")
    heads = ["Local ID", "Partner ID", "Partner", "Bağlantı adı", "Station", "Partner backup'ta"] + m["opt"]
    out.append("<table><thead><tr>" + "".join(f"<th>{_e(h)}</th>" for h in heads) + "</tr></thead><tbody>")
    for r in m["table"]:
        out.append(f'<tr data-a="{r["a"]}" data-b="{r["b"]}">' + "".join(
            f'<td data-h="{_e(h)}">{_e(c)}</td>' for h, c in zip(heads, r["cells"])) + "</tr>")
    out.append("</tbody></table>")
    out.append(f'<p class="npd-bar">{_e(netpro_view.SOURCE_NOTE)}</p>')
    data = {"nodes": [{"name": v["name"], "x": v["x"], "y": v["y"]} for v in nodes], "w": BOX_W, "h": bh, "links": m["links"]}
    out.append(f'<script type="application/json" id="npd-data">{_json(data)}</script>')
    out.append(f"<script>{_JS}</script></div>")
    return "\n".join(out)
