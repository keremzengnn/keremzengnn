"""Sentetik S7Netze/S7NONFGX.tab + .lnk yazıcı (gerçek biçimin doğrulanan alt kümesi; müşteri verisi YOK)."""
from __future__ import annotations

import struct
from pathlib import Path

PB, ETH = 0x145202, 0x145203


def node_bytes(kind: str, nid: int, ref: int, ts: int | None = None, ip: str | None = None, decoys: bool = True) -> bytes:
    """Node başlığı + payload. TS_ADR: adı + 01 00 bittikten 8 byte sonra değer (etrafı farklı 'tuzak' byte'larla)."""
    b = b"\x01\x80" + struct.pack("<I", PB if kind == "DP" else ETH) + struct.pack("<I", nid) + b"\x00" * 8
    b += struct.pack("<I", 1122305) + struct.pack("<I", 77) + struct.pack("<I", 0) + b"\x00" + struct.pack("<I", ref)
    b += b"\x00" * 6
    if ts is not None:
        pre = b"\x11" if decoys else b"\x00"
        b += b"TS_ADR\x01\x00" + b"\x00" * 8 + bytes([ts]) + (b"\x55\x66" if decoys else b"\x00\x00") + b"\x00" * 4 + pre
    if ip is not None:
        b += b"\xe2\x0f\x00\x00\xe2\x0f\x00\x00\x00" + b"\x08" + ip.encode("ascii") + b"\x00" * 4
    return b + b"\x00" * 8


def page_bytes(offset: int, entries: list[tuple], *, count: int | None = None, first: int | None = None) -> bytes:
    words = [offset if first is None else first, 0, len(entries) if count is None else count, 0]
    for e in entries:
        words += list(e)
    words += [0] * (128 - len(words))
    return struct.pack("<128I", *words[:128])


def subnet_bytes(kind, sid: int) -> bytes:
    """Subnet başlığı (tip 0x1451xx). kind: 'PB' | 'ETH' | ham alt tip byte'ı (int, bilinmeyen tip için)."""
    low = {"PB": 2, "ETH": 3}.get(kind, kind)
    b = bytes([low]) + b"\x51\x14\x00" + struct.pack("<I", sid) + b"\x00" * 8 + b"\x01\x20\x11\x00" + struct.pack("<I", 149)
    return b + b"\x00" * 24 + b"Industrial Ethernet\x00" + b"\x00" * 8


def write_netze(proj: Path, nodes: list[dict], pages: dict[int, list[tuple]] | None = None, *, bad_first: set | None = None,
                count_override: dict | None = None, subnets: list[dict] | None = None) -> Path:
    """nodes: [{kind, id, ref, ts?, ip?}]. pages: {linkref(çift): [(unittyp, unitid, objtyp, objid, rol, x)]}.
    bad_first: bozuk ilk-word'lü sayfalar; count_override: {linkref: sahte girdi sayısı}."""
    d = Path(proj) / "S7Netze"
    d.mkdir(parents=True, exist_ok=True)
    (d / "S7NONFGX.tab").write_bytes(b"\x00" * 16 + b"".join(subnet_bytes(s["kind"], s["id"]) for s in (subnets or [])) + b"".join(
        node_bytes(n["kind"], n["id"], n["ref"], n.get("ts"), n.get("ip")) for n in nodes))
    size = (max(pages) * 256 + 512) if pages else 512
    buf = bytearray(size)
    for ref, ents in (pages or {}).items():
        off = ref * 256
        buf[off:off + 512] = page_bytes(off, ents, count=(count_override or {}).get(ref), first=(off + 256) if ref in (bad_first or ()) else None)
    (d / "S7NONFGX.lnk").write_bytes(bytes(buf))
    (d / "S7NONFGX.id").write_bytes(b"\x00" * 8)
    return d
