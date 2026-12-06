"""
NetPro nesne deposu (S7Netze/S7NONFGX.tab + S7NONFGX.lnk): PROFIBUS DP adresi (TS_ADR) ve node -> HW nesnesi bağı.

Gerçek STEP 7 V5.5 / V5.7 projeleri + HW Config export'u (.cfg) ile doğrulandı: 4 cfg ile 207 slave'in 207'sinde DP adresi
birebir tuttu. Ofsetler yalnız bu ailede doğrulandı; doğrulama şartı sağlanmazsa adres BOŞ kalır + `unknown` kaydı (tahmin yok).

Format:
- .tab node başlığı: <tag> <tip u32: 1331714 PROFIBUS node | 1331715 Ethernet node> <node id u32> 0 0 <1122305 u32><proje id u32>
  <u32> 00 <linkref u32>. Alt tipler: 1331458 PROFIBUS subnet, 1331459 Ethernet subnet (bu modül yalnız node'lara bakar).
- Adres: node içindeki 'TS_ADR' attribute'u; adı (`TS_ADR` + 01 00) bittikten 8 byte sonraki byte = mevcut adres.
- .lnk: 512 byte'lık sayfalar; linkref*256 = sayfa ofseti; sayfanın ilk word'ü bu ofsete eşit olmalı (doğrulama);
  word[2] = girdi sayısı (<= 20, yoksa çok sayfalı / bozuk); girdiler 24 byte (unittyp, unitid, objtyp, objid, rol, x):
  rol 65 = HW arayüzü (unit = slave head), rol 9 = subnet, rol 11 = station.
- Kural: slave adresi = head'e bağlı node'lardan, arayüz nesnesinin MODULN == 2 olanının TS_ADR'si (PA/DP master gibi ikinci
  arayüz MODULN 4 = master tarafı, onun adresi seçilmez). Değer tek değilse adres boş.
Ethernet IP (attribute 0x0FE2) okunabilir ama `NetNode.ip` yalnız bellekte tutulur; hiçbir rapor / log / prob çıktısına girmez.
"""
from __future__ import annotations

import bisect
import re
import struct
from dataclasses import dataclass, field

T_PB_NODE, T_ETH_NODE, T_PB_SUBNET, T_ETH_SUBNET = 1331714, 1331715, 1331458, 1331459
ROLE_HW_IF, ROLE_SUBNET, ROLE_STATION = 65, 9, 11
MAX_LINKS = 20                         # 512 byte sayfa: (128 - 4) // 6; fazlası çok sayfalı / bozuk
_MAX_FILE = 64_000_000
_NODE = re.compile(rb"[\x02\x03]\x52\x14\x00(.{4})\x00{8}\x01\x20\x11\x00(.{4})(.{4})\x00(.{4})", re.S)
_TS = re.compile(rb"TS_ADR\x01\x00")
_IP = re.compile(rb"\xe2\x0f\x00\x00\xe2\x0f\x00\x00\x00")
_IPVAL = re.compile(rb"\x08([0-9A-F]{8})")
_REL_TAB = "s7netze/s7nonfgx.tab"
_REL_LNK = "s7netze/s7nonfgx.lnk"


@dataclass
class NetNode:
    kind: str                           # 'DP' (PROFIBUS node) | 'ETH' (Ethernet node)
    node_id: int
    subnet_id: int | None
    ts_adr: int | None
    ip: str = field(default="", repr=False)    # yalnız bellekte; çıktıya girmez
    links: list = field(default_factory=list)  # [(unittyp, unitid, objtyp, objid, rol, x)]; doğrulanmadıysa []
    source: str = ""
    link_ok: bool = False


@dataclass
class NetAddr:
    kind: str                           # 'DP' (IP bu sürümde üretilmez)
    value: int
    subnet: int | None
    node_id: int
    source: str
    confidence: str                     # high (tüm doğrulama şartları sağlandı)
    method: str = "S7Netze TS_ADR (MODULN 2 arayüz)"


def _unk(unknown, path: str, reason: str, where: str = "", raw="") -> None:
    if unknown is not None:
        try:
            unknown.add("netze", path, reason, where, raw)
        except Exception:
            pass


def _u32(b: bytes) -> int:
    return struct.unpack("<I", b)[0]


def _page(lnk: bytes, linkref: int):
    """Doğrulanmış lnk sayfasından girdiler; doğrulanamazsa (None, neden)."""
    off = linkref * 256
    if off <= 0 or off + 512 > len(lnk):
        return None, "linkref sayfası dosya dışında"
    w = struct.unpack_from("<128I", lnk, off)
    if w[0] != off:
        return None, "linkref sayfası doğrulanamadı (ilk word ofsete eşit değil)"
    if w[2] > MAX_LINKS:
        return None, "lnk sayfası çok sayfalı / girdi sayısı > 20"
    return [tuple(w[4 + 6 * j:10 + 6 * j]) for j in range(w[2])], ""


def read_netze(src, prefix: str, unknown=None) -> list[NetNode]:
    """`prefix` projesinin S7Netze'sinden node'lar. Dosya yoksa / bozuksa boş liste (çökme yok)."""
    return _read(src, prefix, unknown)[0]


def read_structure(src, prefix: str, unknown=None) -> "NetStructure":
    """Ağ yapısı özeti (subnet listesi + node sayıları + station başına arayüz sayısı). Dosya yoksa boş yapı."""
    nodes, tab, rel = _read(src, prefix, unknown)
    if tab is None:
        return NetStructure([], nodes, 0, {}, "")
    try:
        return build_structure(nodes, tab, rel)
    except Exception as e:
        _unk(unknown, rel, f"Ağ yapısı çözülemedi: {type(e).__name__}", "", str(e)[:60])
        return NetStructure([], nodes, 0, {}, rel)


def _read(src, prefix: str, unknown=None):
    try:
        base = f"{prefix}/" if prefix else ""
        index = {e.rel.lower(): e.rel for e in src.entries}
        trel, lrel = index.get(f"{base}{_REL_TAB}".lower()), index.get(f"{base}{_REL_LNK}".lower())
        if not trel or not lrel:
            return [], None, ""
        tp, lp = src.materialize(trel), src.materialize(lrel)
        if tp.stat().st_size > _MAX_FILE or lp.stat().st_size > _MAX_FILE:
            _unk(unknown, trel, "S7Netze dosyası çok büyük, okunmadı")
            return [], None, ""
        tab, lnk = tp.read_bytes(), lp.read_bytes()
    except Exception as e:
        _unk(unknown, prefix or "-", f"S7Netze okunamadı: {type(e).__name__}", "", str(e)[:60])
        return [], None, ""
    try:
        return _parse(tab, lnk, trel, unknown), tab, trel
    except Exception as e:                                   # bozuk içerik: uyarı, çökme yok
        _unk(unknown, trel, f"S7Netze çözülemedi: {type(e).__name__}", "", str(e)[:60])
        return [], None, ""


@dataclass
class NetSubnet:
    subnet_id: int
    kind: str                           # 'ETH' | 'PB' | 'OTHER' (ham kod `raw_type`'ta; tahmin yok)
    raw_type: int
    type_name: str                      # 'Industrial Ethernet' | 'PROFIBUS' | 'kod <N>'
    node_count: int                     # lnk'de bu subnet'e bağlı (rol 9) node'lar
    name: str = ""                      # subnet adı bu sürümde çözülmedi (boş); IP/mask asla okunmaz
    source: str = ""


@dataclass
class NetStructure:
    subnets: list
    nodes: list
    unconnected_eth: int                # hiçbir subnet'e bağlı olmayan Ethernet arayüzü
    station_interfaces: dict            # {(unittyp, unitid) station: {'ETH': n, 'DP': n}}
    source: str = ""

    def counts(self) -> dict:
        """{'ETH': subnet sayısı, 'PB': ..., 'OTHER': ...}"""
        out: dict = {}
        for s in self.subnets:
            out[s.kind] = out.get(s.kind, 0) + 1
        return out

    def subnet_nodes(self, subnet_id: int) -> list:
        return [n for n in self.nodes if n.subnet_id == subnet_id]


_SUBHDR = re.compile(rb"([\x01-\x0f])\x51\x14\x00(.{4})\x00{8}\x01\x20\x11\x00", re.S)
_SUBTYPE = {T_PB_SUBNET: ("PB", "PROFIBUS"), T_ETH_SUBNET: ("ETH", "Industrial Ethernet")}
ROLE_STATION_TYP = 1122305


def build_structure(nodes: list, tab: bytes, rel: str = "") -> NetStructure:
    """Subnet başlıkları (.tab) + node bağları (.lnk'den `nodes`). Tip kodu bilinmiyorsa 'OTHER' + ham kod."""
    by_subnet: dict[int, int] = {}
    unconnected = 0
    st: dict = {}
    for n in nodes:
        if n.subnet_id is not None:
            by_subnet[n.subnet_id] = by_subnet.get(n.subnet_id, 0) + 1
        elif n.kind == "ETH":
            unconnected += 1
        for e in n.links:
            if e[4] == ROLE_STATION and e[0] == ROLE_STATION_TYP:
                d = st.setdefault((e[0], e[1]), {"ETH": 0, "DP": 0})
                d[n.kind] += 1
                break
    subs, seen = [], set()
    for m in _SUBHDR.finditer(tab):
        sid = _u32(m.group(2))
        raw = 0x145100 | m.group(1)[0]
        if sid in seen:
            continue
        seen.add(sid)
        kind, label = _SUBTYPE.get(raw, ("OTHER", f"kod {raw}"))
        subs.append(NetSubnet(sid, kind, raw, label, by_subnet.get(sid, 0), "", f"{rel}: subnet {sid}"))
    return NetStructure(subs, nodes, unconnected, st, rel)


def probe_lines(s: NetStructure) -> list[str]:
    """yapi_tanisi için maskeli satırlar: yalnız tip kodu, id, sayılar (ad / IP / MAC yok)."""
    out = [f"netze: subnet {len(s.subnets)} · bağsız Ethernet arayüzü {s.unconnected_eth} · station {len(s.station_interfaces)}"]
    for x in s.subnets:
        out.append(f"netze: subnet id {x.subnet_id} tip {x.kind} ham-kod {x.raw_type} node {x.node_count}")
    unk = sorted({x.raw_type for x in s.subnets if x.kind == "OTHER"})
    if unk:
        out.append(f"netze: çözülemeyen subnet tip kodları {unk}")
    out.append("netze: subnet adı bu sürümde çözülmedi (blob içinde ad alanı ofseti doğrulanmadı)")
    return out


def _parse(tab: bytes, lnk: bytes, rel: str, unknown) -> list[NetNode]:
    heads = []
    for m in _NODE.finditer(tab):
        heads.append((m.start(), T_PB_NODE if tab[m.start()] == 2 else T_ETH_NODE, _u32(m.group(1)), _u32(m.group(4))))
    starts = [h[0] for h in heads]
    ts: dict[int, int] = {}
    ips: dict[int, str] = {}
    for m in _TS.finditer(tab):
        i = bisect.bisect(starts, m.start()) - 1
        if i >= 0 and i not in ts and m.end() + 8 < len(tab):
            ts[i] = tab[m.end() + 8]
    for m in _IP.finditer(tab):
        i = bisect.bisect(starts, m.start()) - 1
        v = _IPVAL.search(tab, m.start(), m.start() + 40)
        if i >= 0 and v and i not in ips:
            ips[i] = v.group(1).decode()
    out: list[NetNode] = []
    for i, (off, typ, nid, ref) in enumerate(heads):
        kind = "DP" if typ == T_PB_NODE else "ETH"
        links, why = _page(lnk, ref)
        adr = ts.get(i) if kind == "DP" else None
        if adr is not None and not 0 <= adr <= 126:
            _unk(unknown, rel, "TS_ADR aralık dışı", f"node {nid}", adr)
            adr = None
        if links is None:
            if kind == "DP":
                _unk(unknown, rel, why, f"node {nid}")
            links, ok = [], False
        else:
            ok = True
        subnet = next((e[3] for e in links if e[4] == ROLE_SUBNET), None)
        out.append(NetNode(kind, nid, subnet, adr, ips.get(i, ""), links, f"{rel}: node {nid}", ok))
    return out


def hw_addresses(nodes: list[NetNode], objs: dict, unknown=None) -> dict:
    """{(objtyp, id) slave head: NetAddr}. objs: {(OBJTYP, ID): HOBJECT satırı (büyük harfli alan adları)}.
    Yalnız doğrulama şartları sağlanan head'ler: lnk sayfası doğrulanmış, MODULN == 2 arayüzüne bağlı, tek değer."""
    by: dict[tuple, dict[tuple, list[NetNode]]] = {}
    for n in nodes:
        if n.kind != "DP" or n.ts_adr is None or not n.link_ok:
            continue
        for e in n.links:
            if e[4] == ROLE_HW_IF and e[0] and e[1]:
                by.setdefault((e[0], e[1]), {}).setdefault((e[2], e[3]), []).append(n)
    out: dict = {}
    for head, ifs in by.items():
        main = [(k, v) for k, v in ifs.items() if _moduln(objs.get(k)) == 2]
        if not main:
            _unk(unknown, "-", "slave head'in MODULN 2 arayüzü yok: adres okunmadı", "head", head)
            continue
        cand = [n for _, v in main for n in v]
        vals = {n.ts_adr for n in cand}
        if len(vals) != 1:
            _unk(unknown, cand[0].source.split(":")[0], "slave head'e bağlı node'larda tek TS_ADR değeri yok", "head", head)
            continue
        n0 = cand[0]
        out[head] = NetAddr("DP", next(iter(vals)), n0.subnet_id, n0.node_id, n0.source, "high")
    return out


def _moduln(o) -> int | None:
    try:
        return int((o or {}).get("MODULN"))
    except (TypeError, ValueError):
        return None


__all__ = ["NetNode", "NetAddr", "NetSubnet", "NetStructure", "read_netze", "read_structure", "build_structure",
           "probe_lines", "hw_addresses"]
