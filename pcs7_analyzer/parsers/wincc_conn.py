"""
WinCC Tag Management bağlantıları: OS projesi .mdf dosyasından (MCPTCONNECTION + MCPTCHANNELUNIT) bağlantı adı ve kanal birimi.

SQL Server veri sayfası ham ayrıştırması (probes._mdf_rows; SQL Server gerekmez, sadece okuma).
Eşleme (3 gerçek projede tutarlı, 2026-12): bağlantı satırı = 2 değişken sütun (ad, parametre dizesi) + 32 bayt sabit alan;
sabit alanın int16 @6 değeri = CHANNELUNITID (@0, 18 baytlık MCPTCHANNELUNIT satırının int16'sı). ID'ler projeye göre değişir
(biri 0/120.., diğeri 0/2..), bu yüzden eşleme aynı .mdf içindeki kanal birimi tablosundan yapılır. Çözülemeyen ID = kanal belli değil.
Parametre dizesi (IP / S7$ adresi) HİÇBİR yere kopyalanmaz. Okuma sadece; hata unknown'a yazılır.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

MAX_MDF = 512 * 1024 * 1024     # ana OS .mdf (gerçek projede 367 MB) okunur; daha büyüğü (OSRT) değil
_CONN_NC = (11, 12, 13, 14)  # sütun sayısı WinCC sürümüne göre değişir (11 / 12 / 13 / 14)
_UNIT_NAMES = ("internal tag", "mpi", "profibus", "industrial ethernet", "slot plc", "tcp/ip", "named connections",
               "soft plc", "opc", "simatic", "system info", "profinet")


@dataclass
class WinccConn:
    os_project: str
    name: str
    kind: str          # named / industrial_ethernet / opc / diğer (ham kanal adı)
    channel: str       # kanal birimi adı (çözülemezse "kanal birimi çözülemedi")
    source: str        # .mdf yolu


def classify_channel(channel: str) -> str:
    low = channel.lower()
    if low.startswith("named connections"):
        return "named"
    if low.startswith(("industrial ethernet", "tcp/ip")):
        return "industrial_ethernet"
    if low.startswith("opc"):
        return "opc"
    return channel


def _dec(v: bytes) -> str | None:
    try:
        s = v.decode("utf-16-le")
    except UnicodeDecodeError:
        return None
    return s if s.isprintable() else None


def parse_mdf(data: bytes) -> tuple[list[tuple[str, str]], bool]:
    """-> ([(bağlantı adı, kanal birimi adı)], mdf Tag Management tablosu içeriyor mu).
    Önce tablo adıyla (os_detail._connections: sütun sayısından bağımsız: 11 / 12 / 13 / 14); tablo zinciri çözülemezse
    ham satır eşlemesi (`parse_mdf_raw`, eski davranış)."""
    try:
        from .os_detail import _Mdf, _connections
        m = _Mdf(data)
        if m.has("MCPTCONNECTION") and m.has("MCPTCHANNELUNIT"):
            rows, ok = _connections(m)
            if ok and "internal tag" in {ch.lower().strip() for ch in _unit_names(m)}:
                return rows, True
    except Exception:  # noqa: BLE001 - tablo okuyucu hatası ham eşlemeye düşer
        pass
    return parse_mdf_raw(data)


def _unit_names(m) -> list[str]:
    out = []
    for _fx, vals in m.rows("MCPTCHANNELUNIT"):
        n = _dec(vals[0]) if vals else None
        if n:
            out.append(n)
    return out


def parse_mdf_raw(data: bytes) -> tuple[list[tuple[str, str]], bool]:
    """Ham sayfa satırlarından (tablo zinciri gerekmez): kanal birimi satırı 18 bayt sabit, bağlantı satırı 32 bayt sabit
    + 2 değişken sütun, sütun sayısı 11-14."""
    from ..probes import _mdf_rows
    units: dict[int, str] = {}
    conns: list[tuple[int, int, str]] = []
    for _pg, nc, fx, vals in _mdf_rows(data):
        if len(vals) == 1 and len(fx) == 18:
            n = _dec(vals[0])
            if n and n.lower().startswith(_UNIT_NAMES):
                units.setdefault(struct.unpack_from("<h", fx, 0)[0], n)
        elif len(vals) == 2 and len(fx) == 32 and nc in _CONN_NC:
            a, b = _dec(vals[0]), _dec(vals[1])
            if a and b is not None:
                conns.append((struct.unpack_from("<h", fx, 0)[0], struct.unpack_from("<h", fx, 6)[0], a))
    if "internal tag" not in {u.lower() for u in units.values()}:
        return [], False
    out: list[tuple[str, str]] = []
    seen: set[tuple[int, str]] = set()
    for cid, fk, name in conns:
        if (cid, name) in seen:
            continue
        seen.add((cid, name))
        ch = units.get(fk, "kanal birimi çözülemedi")
        if ch.lower() == "internal tag":
            continue
        out.append((name, ch))
    return out, True


def read_wincc_connections(src, unknown, os_project_paths: list[str], max_mdf: int = MAX_MDF) -> list[WinccConn]:
    res: list[WinccConn] = []
    for osp in os_project_paths:
        pref = (osp + "/") if osp else ""
        osname = osp.rsplit("/", 1)[-1] if osp else "?"
        for e in src.entries:
            if not e.name.lower().endswith(".mdf") or not e.rel.startswith(pref) or "wincproj" not in e.rel.lower():
                continue
            if "archivemanager" in e.rel.lower().split("/"):   # segment .mdf'leri: bağlantı tablosu yok, sessizce atlanır
                continue
            if e.size > max_mdf:
                unknown.add("wincc_conn", e.rel, f".mdf {e.size} bayt > {max_mdf}: bağlantılar okunmadı")
                continue
            try:
                rows, ok = parse_mdf(src.read_bytes(e.rel))
            except Exception as ex:  # noqa: BLE001
                unknown.add("wincc_conn", e.rel, f".mdf okunamadı ({type(ex).__name__}: {ex})")
                continue
            if not ok:
                continue
            for name, ch in rows:
                if ch == "kanal birimi çözülemedi":
                    unknown.add("wincc_conn", e.rel, "bağlantının kanal birimi çözülemedi (ID tabloda yok)")
                res.append(WinccConn(osname, name, classify_channel(ch), ch, e.rel))
    return res


def summarize(conns: list[WinccConn]) -> dict[str, dict]:
    """{os_project: {'named': n, 'industrial_ethernet': n, 'opc': n, 'diğer': n, 'names': [...]}}"""
    out: dict[str, dict] = {}
    for c in conns:
        d = out.setdefault(c.os_project, {"named": 0, "industrial_ethernet": 0, "opc": 0, "diğer": 0, "names": []})
        d[c.kind if c.kind in ("named", "industrial_ethernet", "opc") else "diğer"] += 1
        d["names"].append(c.name)
    return out
