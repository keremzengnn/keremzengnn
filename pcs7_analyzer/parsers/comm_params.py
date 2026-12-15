"""
AS-AS haberleşme parametreleri (SEND_R / REC_R / BSEND / BRCV / USEND / URCV ve ID + R_ID girişli custom FB'ler:
S7_3_SND, S7H4_SND ...) ve Modbus TCON_PAR (IP / port) okuyucuları.

Yöntem (gerçek PCS 7 projesinde ID / R_ID değerleriyle doğrulandı; başka tipte block'ta hizalama farkı = ÇIKARIM):
  * FB'nin plaintext interface kaydı (SUBBLKTYP 00004) `subblk.parse_subblk` içinde okunur; ID (WORD) + R_ID (DWORD)
    girişi olan FB'ler `BlockFolder.comm_ifaces`'e girer (`parsers.s7iface`: S7 hizalama kuralıyla ofset).
  * Instance DB'nin MC5CODE memo'su = DB veri byte'ları; yalnız bu FB'lerin instance DB'leri için, RawMemoFile ile, akışla okunur.
  * ID = NetPro 'Local ID' (Connection.local_id); R_ID karşı block'ta aynı olmalı (SEND <-> REC).
Gerçek backup'ta çökme yok: okunamayan memo / bozuk kayıt atlanır (sonuç eksik, istisna yok).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import s7iface, subblk

# --------------------------------------------------------------------------- instance okuma


@dataclass
class CommId:
    id_param: str                 # 'ID' / 'ID_0'
    id: int | None
    r_id_param: str | None        # 'R_ID' / 'R_ID0' (yoksa None)
    r_id: int | None


@dataclass
class CommInstance:
    fb: int
    fb_name: str
    db: int
    params: dict = field(default_factory=dict)        # baştaki skaler giriş parametreleri {ad: değer}
    ids: list = field(default_factory=list)           # [CommId] (redundant block'ta iki slot: ID_0 / ID_1)
    role: str = ""                                    # send | recv | '' (FB adından / parametre adlarından, ÇIKARIM)
    as_label: str = ""
    source: str = ""                                  # SUBBLK.DBF yolu

    @property
    def fb_kind(self) -> str:
        return "FB"


def role_of(fb_name: str, param_names=()) -> str:
    n = (fb_name or "").upper()
    if re.search(r"SND|SEND", n):
        return "send"
    if re.search(r"RCV|REC", n):
        return "recv"
    for p in param_names:
        up = p.upper()
        if up.startswith("SND"):
            return "send"
        if up.startswith("RCV"):
            return "recv"
    return ""


def _open_table(dbf_path: Path):
    return subblk._SubblkDBF(str(dbf_path), encoding=subblk.DBF_ENCODING, ignore_missing_memofile=False,
                             char_decode_errors="ignore", parserclass=subblk._SubblkFieldParser)


def read_comm_params(dbf_path, dbt_path=None, fb_filter=None, as_label: str = "") -> list[CommInstance]:
    """
    Block klasöründeki haberleşme instance'ları: [CommInstance]. fb_filter: yalnız bu FB numaraları (None = interface'inde
    ID + R_ID olan tüm FB'ler). DBT yoksa / okunamazsa [] (istisna yok).
    """
    dbf_path = Path(dbf_path)
    dbt = Path(dbt_path) if dbt_path else dbf_path.with_suffix(".DBT")
    if not dbt.exists() or not dbf_path.exists():
        return []
    try:
        bf = subblk.parse_subblk(dbf_path)
    except Exception:            # noqa: BLE001
        return []
    layouts = {nr: lay for (k, nr), lay in bf.comm_ifaces.items() if k == "FB" and (fb_filter is None or nr in fb_filter)}
    if not layouts:
        return []
    names = {b.number: b.name for b in bf.blocks if b.kind == "FB"}
    out: list[CommInstance] = []
    try:
        table = _open_table(dbf_path)
        for rec in table:
            if str(rec.get("SUBBLKTYP")).strip() != subblk.SUBBLK_DB:
                continue
            ssb = rec.get("SSBPART")
            if not ssb or len(ssb) < 3 or ssb[0] != subblk.SSB_FB_INSTANCE:
                continue
            fb = ssb[1] | (ssb[2] << 8)
            lay = layouts.get(fb)
            if lay is None:
                continue
            try:
                db = int(rec.get("BLKNUMBER"))
            except (TypeError, ValueError):
                continue
            ref, rm = rec.get("MC5CODE"), table.raw_memo
            if not ref or rm is None:
                continue
            try:
                data = rm[int(ref)] or b""
            except Exception:    # noqa: BLE001
                continue
            n = subblk._int0(rec.get("MC5LEN"))
            if 0 < n < len(data):
                data = data[:n]
            vals = s7iface.decode(lay, data)
            ids = [CommId(i, vals.get(i), r, vals.get(r) if r else None) for i, r in s7iface.id_pairs(lay)]
            out.append(CommInstance(fb=fb, fb_name=names.get(fb, ""), db=db, params=vals, ids=ids,
                                    role=role_of(names.get(fb, ""), [p.name for p in lay]), as_label=as_label,
                                    source=str(dbf_path)))
    except Exception:            # noqa: BLE001 - bozuk DBF: şimdiye kadar okunanlar döner
        pass
    out.sort(key=lambda c: (c.fb, c.db))
    return out


# --------------------------------------------------------------------------- TCON_PAR (Modbus / TCP)


@dataclass
class TconPar:
    db: int
    db_name: str
    offset: int
    id: int                        # bağlantı ID'si (WORD)
    conn_type: int                 # 0x11 TCP, 0x12 UDP, 0x13 ISO-on-TCP (ÇIKARIM)
    active: bool
    local_device_id: int
    local_port: int | None
    remote_ip: str
    remote_port: int | None


def _tcon_pattern(interface_ids):
    head = (b"(?:" + b"|".join(re.escape(int(i).to_bytes(2, "big")) for i in interface_ids) + b")"
            if interface_ids else b"..")
    return re.compile(head + rb"(..)([\x11\x12\x13])([\x00\x01])(.)(.)(.)(.)(.)(.)", re.S)


def parse_tcon_par(data: bytes, interface_ids=(0x0040,)) -> list[dict]:
    """Ham DB verisinde TCON_PAR (IPv4) imzası: `00 40 ?? ?? 11|12|13`; IP ofset 34, port ofset 40."""
    out = []
    for m in _tcon_pattern(interface_ids).finditer(data):
        o = m.start()
        if len(data) < o + 64:
            continue
        blk = data[o:o + 64]
        lt, rs, ra, rt = blk[7], blk[8], blk[9], blk[10]
        if rs not in (0, 4) or ra not in (0, 4) or rt not in (0, 2):
            continue
        ip = ".".join(str(x) for x in blk[34:38]) if ra == 4 else ""
        if interface_ids is None and not (ip and ip != "0.0.0.0"):
            continue                          # imza gevşekken yanlış pozitifi azalt
        out.append({"offset": o, "id": int.from_bytes(blk[2:4], "big"), "conn_type": blk[4], "active": bool(blk[5]),
                    "local_device_id": blk[6], "local_port": int.from_bytes(blk[12:14], "big") if lt == 2 else None,
                    "remote_ip": ip, "remote_port": int.from_bytes(blk[40:42], "big") if rt == 2 else None})
    return out


MAX_TCON_DB_BYTES = 1 << 20


def find_tcon_par(dbf_path, dbt_path=None, interface_ids=(0x0040,)) -> list[TconPar]:
    """Tüm DB'lerde TCON_PAR ara (MC5CODE memo akışla). interface_ids None = herhangi bir interface ID (IP şartıyla)."""
    dbf_path = Path(dbf_path)
    dbt = Path(dbt_path) if dbt_path else dbf_path.with_suffix(".DBT")
    out: list[TconPar] = []
    if not dbt.exists() or not dbf_path.exists():
        return out
    try:
        table = _open_table(dbf_path)
        for rec in table:
            if str(rec.get("SUBBLKTYP")).strip() != subblk.SUBBLK_DB:
                continue
            n = subblk._int0(rec.get("MC5LEN"))
            ref, rm = rec.get("MC5CODE"), table.raw_memo
            if not ref or rm is None or n < 64 or n > MAX_TCON_DB_BYTES:
                continue
            try:
                data = (rm[int(ref)] or b"")[:n]
                nr = int(rec.get("BLKNUMBER"))
            except Exception:    # noqa: BLE001
                continue
            for d in parse_tcon_par(data, interface_ids):
                out.append(TconPar(db=nr, db_name=str(rec.get("BLOCKNAME") or "").strip(), **d))
    except Exception:            # noqa: BLE001
        pass
    out.sort(key=lambda t: (t.db, t.offset))
    return out


# --------------------------------------------------------------------------- NetPro eşleştirme

ST_OK = "tutarlı"
ST_NO_PEER = "karşı block yok"
ST_OTHER_PARTNER = "ID NetPro'da başka partnere gidiyor"
ST_NO_CONN = "ID NetPro'da yok"
ST_PEER_UNREAD = "karşı taraf block klasörü okunmadı"
ST_PEER_ID_OTHER = "karşı block ID'si NetPro'da başka partnere gidiyor"
# NetPro'da bu Local ID'li bağlantı var ama partner (modül / station / proje) adı kayıtta yok (unspecified bağlantı veya başka
# projedeki partner): partner bilinmediği için 'başka partnere gidiyor' çelişkisi kurulamaz, teyit edilir.
ST_PARTNER_UNKNOWN = "ID'nin NetPro bağlantısında partner adı yok"


@dataclass
class CommMatch:
    as_label: str
    fb: int
    fb_name: str
    db: int
    role: str
    id_param: str
    id: int
    r_id: int | None
    partner: str = ""              # NetPro'daki partner (station / modül adı)
    status: str = ""
    counterpart: str = ""          # 'AS03 DB1964 (FB210 REC_R, ID 0x0C)'
    detail: str = ""


def _fold(s) -> str:
    return str(s or "").strip().casefold()


def _opposite(role: str) -> str:
    return {"send": "recv", "recv": "send"}.get(role, "")


def match_with_netpro(instances_by_as: dict, netpro, station_of: dict | None = None) -> list[CommMatch]:
    """
    instances_by_as: {AS etiketi: [CommInstance]} (AS etiketi = NetPro station adı veya `station_of` ile eşlenen ad).
    Her (instance, ID slotu) için bir satır: ID -> NetPro Connection.local_id (aynı station) -> partner;
    partner AS'te karşı rolde, aynı R_ID'li block aranır. Boş ID (0) slotu atlanır. Sıra: AS etiketi, FB, DB, slot.
    """
    station_of = station_of or {}
    conns = getattr(netpro, "connections", None) or []
    by_station: dict[str, dict[int, list]] = {}
    for c in conns:
        if c.local_id is not None:
            by_station.setdefault(_fold(c.station), {}).setdefault(c.local_id, []).append(c)
    pc_names = {_fold(p.name) for p in (getattr(netpro, "pc_stations", None) or [])}
    owner_stations = set(by_station) - pc_names
    st_of = {label: station_of.get(label, label) for label in instances_by_as}
    label_by_station = {_fold(st): label for label, st in st_of.items()}

    def partner_of(station: str, cid: int):
        """(partner adı, AS etiketi | None, kayıt var mı)."""
        cs = by_station.get(_fold(station), {}).get(cid, [])
        if not cs:
            return "", None, False
        names = []
        for c in cs:
            for n in (c.partner_module, c.partner_station, c.partner_project):
                if n and n not in names:
                    names.append(n)
        for n in names:                                   # bilinen bir AS mi?
            if _fold(n) in label_by_station:
                return n, label_by_station[_fold(n)], True
        for c in cs:
            if c.partner_module:
                return c.partner_module, None, True
        return (names[0] if names else ""), None, True

    rows: list[CommMatch] = []
    for label in sorted(instances_by_as):
        for inst in sorted(instances_by_as[label], key=lambda i: (i.fb, i.db)):
            for slot in inst.ids:
                if not slot.id:
                    continue
                row = CommMatch(as_label=label, fb=inst.fb, fb_name=inst.fb_name, db=inst.db, role=inst.role,
                                id_param=slot.id_param, id=slot.id, r_id=slot.r_id)
                partner, plabel, found = partner_of(st_of[label], slot.id)
                row.partner = partner
                if not found:
                    row.status = ST_NO_CONN
                    row.detail = "NetPro'da bu Local ID'li bağlantı yok" if conns else "NetPro okunamadı"
                elif plabel is None and not partner:
                    row.status = ST_PARTNER_UNKNOWN
                    row.detail = "NetPro bağlantı kaydında partner adı yok"
                elif plabel is None:
                    if _fold(partner) in owner_stations:
                        row.status = ST_PEER_UNREAD
                    else:
                        row.status = ST_OTHER_PARTNER
                    row.detail = f"partner: {partner}"
                    if row.status == ST_OTHER_PARTNER:
                        _r_id_peer(row, inst, slot, label, instances_by_as, st_of, by_station)
                else:
                    _match_peer(row, inst, slot, plabel, label, instances_by_as, st_of, partner_of)
                rows.append(row)
    return rows


def _r_id_peer(row, inst, slot, label, instances_by_as, st_of, by_station) -> None:
    """ID NetPro'da AS dışı partnere gidiyor: aynı R_ID'li karşı rolde block, NetPro'da bu station ile bağlantısı olan başka bir AS'te
    varsa row.counterpart + detail'e 'muhtemel hedef' ve o AS-AS bağlantısının Local ID'si yazılır (durum değişmez; ÇIKARIM)."""
    want = _opposite(inst.role)
    if slot.r_id is None or not want:
        return
    mine = by_station.get(_fold(st_of[label]), {})
    for plabel in sorted(instances_by_as):
        if plabel == label:
            continue
        pst = _fold(st_of.get(plabel, plabel))
        ids = sorted({cid for cid, cs in mine.items() for c in cs if pst in (_fold(c.partner_station), _fold(c.partner_module))})
        if not ids:
            continue
        for peer in instances_by_as[plabel]:
            if peer.role != want:
                continue
            for ps in peer.ids:
                if ps.r_id is not None and ps.r_id == slot.r_id and ps.id:
                    row.counterpart = f"{plabel} DB{peer.db} (FB{peer.fb} {peer.fb_name}, ID 0x{ps.id:X})".replace("  ", " ")
                    row.detail = (f"partner: {row.partner}; R_ID {slot.r_id} karşı block {row.counterpart}; muhtemel hedef {plabel}, "
                                  f"NetPro'daki {label} -> {plabel} Local ID: " + ", ".join(f"0x{i:X}" for i in ids))
                    return


def _match_peer(row, inst, slot, plabel, label, instances_by_as, st_of, partner_of) -> None:
    want = _opposite(inst.role)
    cands, id_other = [], []
    for peer in instances_by_as.get(plabel, []):
        if want and peer.role and peer.role != want:
            continue
        for ps in peer.ids:
            if ps.r_id is None or ps.r_id != slot.r_id or not ps.id:
                continue
            back_name, back_label, back_found = partner_of(st_of[plabel], ps.id)
            if back_found and back_label != label:
                id_other.append((peer, ps, back_name))
            else:
                cands.append((peer, ps))
    if cands:
        peer, ps = cands[0]
        row.status = ST_OK
        row.counterpart = f"{plabel} DB{peer.db} (FB{peer.fb} {peer.fb_name}, ID 0x{ps.id:X})".replace("  ", " ")
    elif id_other:
        peer, ps, back = id_other[0]
        row.status = ST_PEER_ID_OTHER
        row.counterpart = f"{plabel} DB{peer.db} (FB{peer.fb} {peer.fb_name}, ID 0x{ps.id:X})"
        row.detail = f"karşı block ID'si {back or '?'} partnerine gidiyor"
    else:
        row.status = ST_NO_PEER
        row.detail = f"{plabel}'de R_ID {slot.r_id} için {'karşı rolde ' if want else ''}block bulunamadı"


def summary_lines(rows: list[CommMatch]) -> list[str]:
    """(AS, partner, durum) bazında özet: 'AS02 -> AS03: tutarlı (ID 0x0C; 1 send / 0 recv instance)'."""
    groups: dict = {}
    for r in rows:
        groups.setdefault((r.as_label, r.partner or "", r.status), []).append(r)
    out = []
    for (a, p, st), rs in sorted(groups.items()):
        ids = sorted({r.id for r in rs})
        send = len({r.db for r in rs if r.role == "send"})
        recv = len({r.db for r in rs if r.role == "recv"})
        other = len({r.db for r in rs if r.role not in ("send", "recv")})
        parts = [f"{send} send", f"{recv} recv"] + ([f"{other} rolü okunamadı"] if other else [])
        to = f" -> {p}" if p else ""                     # partner yok (ID NetPro'da yok / partner adı yok): ok yazılmaz
        out.append(f"{a}{to}: {st} (ID {', '.join(f'0x{i:X}' for i in ids)}; {' / '.join(parts)} instance)")
    return out
