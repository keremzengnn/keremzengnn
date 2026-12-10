"""Sentetik SUBBLK fixture'ı: haberleşme FB'si (ID / R_ID), multi-instance ve instance DB veri byte'ları. Müşteri verisi yok."""
from __future__ import annotations

import struct
from pathlib import Path

from pcs7_analyzer._dbfwriter import SUBBLK_FIELDS, block, write_dbf

FIELDS = SUBBLK_FIELDS + [("TIMESTAMP1", "C", 6), ("SSBLEN", "N", 6)]

SND_IFACE = """
VAR_INPUT
  ID_0 { S7_edit := 'para' }: WORD ;	//ID0
  R_ID0 : DWORD ;	//R_ID0
  EN : BOOL  := TRUE;	//enable
  ID_1 : WORD ;	//ID1
  R_ID1 : DWORD ;	//R_ID1
  DATA : ARRAY  [1 .. 10 ] OF
  BYTE ;
END_VAR
VAR_OUTPUT
  QERR : BOOL ;
END_VAR
VAR
  BS0 : FB 12;
  BS1 : FB 12;
  TON_0 : SFB 4;	//timer
END_VAR
"""
RCV_IFACE = SND_IFACE.replace("BS0 : FB 12;", "BR0 : FB 13;").replace("BS1 : FB 12;", "BR1 : FB 13;")
SEND_R_IFACE = """
VAR_INPUT
  ID { S7_edit := 'para' }: WORD ;
  R_ID { S7_edit := 'para' }: DWORD ;
  COM : BOOL  := TRUE;
  FAST : BOOL ;
  EDC_MIN : INT  := 1;
END_VAR
"""


def inst_data(id0: int, rid: int, id1: int | None = None) -> bytes:
    """SND/RCV instance DB verisi: ID_0@0, R_ID0@2, EN@6.0, ID_1@8, R_ID1@10 (S7 hizalama)."""
    return (struct.pack(">HIBx", id0, rid, 1) + struct.pack(">HI", id1 if id1 is not None else 0, rid)) + b"\x00" * 20


def send_r_data(id_: int, rid: int) -> bytes:
    return struct.pack(">HIBBh", id_, rid, 1, 0, 1)


def ts(days: int, ms: int = 1000) -> bytes:
    return struct.pack(">IH", ms, days)


def rec(typ, nr, name="", author="", mc5: bytes | None = None, mc5len=None, ssb=None, stamp=None, family=""):
    r = block(typ, nr, family=family, name=name, author=author, ssb=ssb)
    r["MC5CODE"] = mc5
    r["MC5LEN"] = len(mc5) if mc5len is None and mc5 else mc5len
    r["TIMESTAMP1"] = stamp or b""
    return r


def build_as(folder: Path, *, snd_name="XSND", rcv_name="XRCV", instances=(), with_iface=True) -> Path:
    """instances: [(db no, 'snd'|'rcv'|'send_r'|'rec_r', ID, R_ID)] -> SUBBLK.DBF (+ DBT). Dönüş: DBF yolu."""
    folder.mkdir(parents=True, exist_ok=True)
    fbs = {"snd": (127, snd_name, SND_IFACE), "rcv": (126, rcv_name, RCV_IFACE),
           "send_r": (209, "SEND_R", SEND_R_IFACE), "rec_r": (210, "REC_R", SEND_R_IFACE)}
    rows = [rec("00014", 12, "BSEND", "SIMATIC", mc5len=100), rec("00014", 13, "BRCV", "SIMATIC", mc5len=100),
            rec("00008", 1, "OB1", mc5len=50, stamp=ts(8000)), rec("00012", 5, mc5len=70, stamp=ts(8100))]
    for kind, (nr, name, iface) in fbs.items():
        rows.append(rec("00014", nr, name, "IISINOC", mc5len=3000, stamp=ts(9000)))
        if with_iface:
            rows.append(rec("00004", nr, name, "IISINOC", mc5=iface.encode("latin1")))
    for db, kind, id_, rid in instances:
        nr = fbs[kind][0]
        data = send_r_data(id_, rid) if kind in ("send_r", "rec_r") else inst_data(id_, rid, id_ + 1 if id_ else 0)
        rows.append(rec("00010", db, "INSTANCE", mc5=data, ssb=bytes([0x0A, nr & 255, nr >> 8, 0, 5]), stamp=ts(9500)))
    dbf = folder / "SUBBLK.DBF"
    write_dbf(dbf, FIELDS, rows, memo="db4")
    return dbf
