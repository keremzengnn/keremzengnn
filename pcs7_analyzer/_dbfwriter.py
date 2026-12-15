"""
Test ve demo için minimal dBase III/IV (+ .DBT memo) yazıcı.

Gerçek SUBBLK.DBF'nin alan adlarını taklit eder; STEP 7'nin kullandığı tam dBase varyantı
(DB3 vs DB4 memo) gerçek dosyayla teyit edilmeli, bu yüzden testler iki varyantla da çalışır.
"""
from __future__ import annotations

import struct
from pathlib import Path

SUBBLK_FIELDS = [
    ("SUBBLKTYP", "C", 5), ("BLKNUMBER", "C", 5), ("BLOCKFNAME", "C", 24), ("BLOCKNAME", "C", 24),
    ("VERSION", "N", 3), ("USERNAME", "C", 8), ("BLKLANG", "C", 5),
    ("MC5CODE", "M", 10), ("SSBPART", "M", 10), ("ADDINFO", "M", 10),
    ("PASSWORD", "N", 11), ("LOCDATALEN", "N", 5), ("MC5LEN", "N", 11),     # gerçek SUBBLK.DBF'te de var
]


def write_dbf(path: Path, fields, records, *, memo: str | None = "db4", language_driver: int = 0x00,
              memo_block_size: int = 512) -> None:
    """
    records: list[dict]. Memo alanlarına bytes verilir (None = boş).
    memo: 'db3' (0x83, 1A 1A sonlandırıcı, DBT header ofset 16 = 0x03) veya 'db4' (0x8B; memo block'u
    FF FF 08 00 + int32 uzunluk (header dahil); DBT header ofset 20 = block boyutu) veya None (DBT yazma).
    memo_block_size: sadece db4 (db3'te sabit 512).
    """
    path = Path(path)
    has_memo = any(t == "M" for _, t, _ in fields)
    version = {"db3": 0x83, "db4": 0x8B}.get(memo, 0x03) if has_memo else 0x03
    memo_blocks: list[bytes] = []
    bs = memo_block_size if memo == "db4" else 512
    first_block = -(-512 // bs)          # DBT header 512 byte; ilk memo block'u header'dan sonra

    def memo_ref(data: bytes | None) -> bytes:
        if not data or memo is None:
            return b" " * 10
        if memo == "db3":
            raw = data + b"\x1a\x1a"
        else:
            raw = b"\xff\xff\x08\x00" + struct.pack("<I", len(data) + 8) + data
        raw += b"\x00" * (-len(raw) % bs)
        index = first_block + sum(len(b) // bs for b in memo_blocks)
        memo_blocks.append(raw)
        return str(index).rjust(10).encode()

    rec_len = 1 + sum(l for _, _, l in fields)
    hdr_len = 32 + 32 * len(fields) + 1
    body = b""
    for r in records:
        row = b" "
        for name, typ, length in fields:
            v = r.get(name)
            if typ == "M":
                row += memo_ref(v)
            elif typ == "N":
                row += (b"" if v is None else str(v).encode()).rjust(length)
            else:
                row += (v if isinstance(v, bytes) else str(v or "").encode("latin1")).ljust(length)[:length]
        body += row

    header = struct.pack("<B3BIHH", version, 26, 9, 24, len(records), hdr_len, rec_len)
    header += b"\x00" * 17 + bytes([language_driver]) + b"\x00\x00"
    for name, typ, length in fields:
        header += name.encode().ljust(11, b"\x00") + typ.encode() + b"\x00" * 4 + bytes([length, 0]) + b"\x00" * 14
    header += b"\x0d"
    path.write_bytes(header + body + b"\x1a")

    if has_memo and memo is not None:
        next_free = first_block + sum(len(b) // bs for b in memo_blocks)
        dbt_header = bytearray(struct.pack("<I", next_free) + b"\x00" * 508)
        if memo == "db3":
            dbt_header[16] = 0x03
        else:
            dbt_header[20:22] = struct.pack("<H", bs)
        dbt_header += b"\x00" * (first_block * bs - len(dbt_header))
        path.with_suffix(".DBT").write_bytes(dbt_header + b"".join(memo_blocks))


def fb_instance(fb: int) -> bytes:
    """SSBPART: 0x0A + FB no (LE) + devamı (interface verisi taklidi)."""
    return bytes([0x0A, fb & 0xFF, fb >> 8]) + b"\x00\x05IDB"


def sfb_instance(sfb: int) -> bytes:
    return bytes([0x0B, sfb & 0xFF, sfb >> 8]) + b"\x00\x05IDB"


def block(typ: str, nr: int, family: str = "", name: str = "", version: int | None = 0x10,
          author: str = "", lang: str = "00004", ssb: bytes | None = None) -> dict:
    return {"SUBBLKTYP": typ, "BLKNUMBER": f"{nr:05d}", "BLOCKFNAME": family, "BLOCKNAME": name,
            "VERSION": version, "USERNAME": author, "BLKLANG": lang, "SSBPART": ssb}


def write_project_links(proj: Path, programs: list[dict]) -> None:
    """
    Test / demo: STEP 7 V5 proje ID zinciri dosyaları (bkz. blockmap.py).
    programs: [{"id", "name", "folder_id", "cpu_id", "cpu_name", "station_id", "station_name", "station_type"(OBJTYP),
                "sym_id"(ops.), "cpu_dir"(ops., varsayılan s7hk41ax)}]
    """
    proj = Path(proj)
    (proj / "hrs").mkdir(parents=True, exist_ok=True)
    lnk = b""
    res = []
    for p in programs:
        off = len(lnk)
        rec = b"\x00" * 16 + b"\x04\x20\x11\x00\x00" + b"\x00" * 7 + b"\x01\x60\x11\x00" + struct.pack("<H", p["folder_id"])
        lnk += rec.ljust(0x200, b"\x00")
        res.append({"ID": p["id"], "NAME": p["name"], "RSRVD4_L": off})
    write_dbf(proj / "hrs" / "S7RESOFF.DBF", [("ID", "N", 10), ("NAME", "C", 24), ("RSRVD4_L", "N", 10)], res)
    (proj / "hrs" / "linkhrs.lnk").write_bytes(lnk)
    st = proj / "hOmSave7" / "s7hstatx"
    st.mkdir(parents=True, exist_ok=True)
    stations = {p["station_id"]: (p["station_name"], p.get("station_type", 1315650)) for p in programs}
    write_dbf(st / "HOBJECT1.DBF", [("ID", "N", 10), ("NAME", "C", 24), ("OBJTYP", "N", 10), ("UNITID", "N", 10)],
              [{"ID": k, "NAME": n, "OBJTYP": t, "UNITID": k} for k, (n, t) in stations.items()])
    by_dir: dict = {}
    for p in programs:
        by_dir.setdefault(p.get("cpu_dir", "s7hk41ax"), []).append(p)
    for d, ps in by_dir.items():
        cd = proj / "hOmSave7" / d
        cd.mkdir(parents=True, exist_ok=True)
        write_dbf(cd / "HOBJECT1.DBF", [("ID", "N", 10), ("NAME", "C", 24), ("SUBSTATN", "N", 5), ("MODULN", "N", 5)],
                  [{"ID": p["cpu_id"], "NAME": p["cpu_name"], "SUBSTATN": 0, "MODULN": 3} for p in ps])
        rel_fields = [("SOBJID", "N", 10), ("SOBJTYP", "N", 10), ("RELID", "N", 10), ("TOBJID", "N", 10),
                      ("TOBJTYP", "N", 10), ("TUNITID", "N", 10), ("TUNITTYP", "N", 10)]
        rows = []
        for p in ps:
            rows.append({"SOBJID": p["cpu_id"], "SOBJTYP": 1, "RELID": 16, "TOBJID": p["id"], "TOBJTYP": 2,
                         "TUNITID": 0, "TUNITTYP": 0})
            rows.append({"SOBJID": p["cpu_id"], "SOBJTYP": 1, "RELID": 1, "TOBJID": 0, "TOBJTYP": 1314972,
                         "TUNITID": p["station_id"], "TUNITTYP": 0})
        write_dbf(cd / "HRELATI1.DBF", rel_fields, rows)
    syms = [p for p in programs if p.get("sym_id")]
    if syms:
        yd = proj / "YDBs"
        yd.mkdir(parents=True, exist_ok=True)
        write_dbf(yd / "YLNKLIST.DBF", [("TOI", "N", 10), ("SOI", "N", 10)],
                  [{"TOI": p["id"], "SOI": p["sym_id"]} for p in syms])
        write_dbf(yd / "SYMLISTS.DBF", [("_ID", "N", 10), ("_UNAME", "C", 24), ("_DBPATH", "C", 24)],
                  [{"_ID": p["sym_id"], "_UNAME": "Symbols", "_DBPATH": str(p["sym_id"])} for p in syms])


XUTILS_CT_FIELDS = [("ID", "C", 10), ("BLTYPEDAD", "C", 2), ("BLNBDAD", "C", 5), ("BLTYPESON", "C", 2),
                    ("BLNBSON", "C", 5), ("OPTYPE", "C", 2), ("LANGDAD", "C", 2)] + \
                   [(f"LANGSPEC{i}", "C", 8) for i in range(1, 6)]
XUTILS_BS_FIELDS = [("ID", "N", 10), ("BLOCKTYPE", "C", 2), ("BLOCKNB", "C", 5), ("LANGUAGE", "C", 2),
                    ("TIMESTAMP", "C", 6), ("LOCDATALEN", "C", 8), ("LANGSPEC1", "C", 8), ("LANGSPEC2", "C", 8)]
XUTILS_LINK_FIELDS = [(n, "N", 10) for n in ("SOT", "SOI", "TUT", "TUI", "TOT", "TOI", "RID")]


def write_xutils(proj: Path, set_no: int, calls: list[tuple], blocks: list[tuple], *, toi: int | None = None,
                 name: str = "", xr_records: int = 0) -> Path:
    """
    Test / demo: <proj>/XUTILS/<set_no>/ cross-reference seti (bkz. parsers/xutils.py).
    calls: [(dad tip kodu, dad no, son tip kodu, son no, OPTYPE)] (tekrar = birden çok kayıt);
    blocks: [(tip kodu, no, dil kodu)]; toi: CTL/BSL/XRL00001 link tablosu TOI (None = yazılmaz).
    """
    d = Path(proj) / "XUTILS" / str(set_no)
    d.mkdir(parents=True, exist_ok=True)
    write_dbf(d / "CT000001.DBF", XUTILS_CT_FIELDS,
              [{"ID": i + 1, "BLTYPEDAD": dt, "BLNBDAD": dn, "BLTYPESON": st, "BLNBSON": sn, "OPTYPE": op,
                "LANGDAD": 4} for i, (dt, dn, st, sn, op) in enumerate(calls)], memo=None)
    write_dbf(d / "BS000001.DBF", XUTILS_BS_FIELDS,
              [{"ID": i + 1, "BLOCKTYPE": t, "BLOCKNB": n, "LANGUAGE": lg, "TIMESTAMP": "", "LOCDATALEN": 0}
               for i, (t, n, lg) in enumerate(blocks)], memo=None)
    if toi is not None:
        for f in ("CTL00001.DBF", "BSL00001.DBF", "XRL00001.DBF"):
            write_dbf(d / f, XUTILS_LINK_FIELDS, [{"SOT": 1, "SOI": set_no, "TUT": 0, "TUI": 0, "TOT": 2,
                                                   "TOI": toi, "RID": 1}], memo=None)
    if xr_records:
        write_dbf(d / "XR000001.DBF", [("ID", "C", 10), ("OPERAND", "C", 24)],
                  [{"ID": i, "OPERAND": f"M{i}.0"} for i in range(xr_records)], memo=None)
    ov = Path(proj) / "XUTILS" / "CT112001.DBF"
    rows = []
    if ov.exists():
        from ._vendor import dbfread
        rows = [dict(r) for r in dbfread.DBF(str(ov), encoding="latin1")]
    rows.append({"ID": set_no, "NAME": name, "CRDATE1": "", "CRDATE2": "", "VERSION": 1, "LASTID": len(calls)})
    write_dbf(ov, [("ID", "N", 10), ("NAME", "C", 40), ("CRDATE1", "C", 8), ("CRDATE2", "C", 8),
                   ("VERSION", "N", 5), ("LASTID", "N", 10)], rows, memo=None)
    return d


# ---------------------------------------------------------------------------------------------------------------
# Sentetik H station hOmSave7 fixture'ı (prob / envanter testleri). OBJTYP kodları ve alan şeması gerçek veriden
# kanıtlı DEĞİL: sadece prob'un okuduğu alan adlarını taklit eder (HOBJECT1 / HRELATI1 / HATTRIB1 / HATTRME1 / HATTARY1).
# ---------------------------------------------------------------------------------------------------------------
HW_OBJ_STATION, HW_OBJ_RACK, HW_OBJ_PS, HW_OBJ_CPU = 1315650, 1327104, 1327105, 1327361
HW_OBJ_IF, HW_OBJ_DPSYS, HW_OBJ_HEAD, HW_OBJ_SM, HW_OBJ_PN = 1327362, 1327106, 1327367, 1327108, 1327368
HW_CT_ATTR = 4098        # HATTRIB ATTRIID: katalog anahtarı (gerçek şema; eski 111577 FW varsayımı yanlıştı)
HW_HOBJECT_FIELDS = [("ID", "N", 10), ("OBJTYP", "N", 10), ("UNITID", "N", 10), ("UNITTYP", "N", 10), ("NAME", "C", 80),
                     ("EXTOBJT", "N", 10), ("CEXTTYPE", "C", 100), ("DPSUBSN", "N", 5), ("SUBSTATN", "N", 5),
                     ("MODULN", "N", 5), ("SUBMODN", "N", 5), ("OBJLEVEL", "N", 5)]
HW_HRELATI_FIELDS = [("SOBJID", "N", 10), ("SOBJTYP", "N", 10), ("RELID", "N", 10), ("TOBJID", "N", 10),
                     ("TOBJTYP", "N", 10), ("TUNITID", "N", 10), ("TUNITTYP", "N", 10)]
HW_HATTRIB_FIELDS = [("IDA", "N", 10), ("ATTRIID", "N", 10), ("ATTFORMAT", "N", 5), ("LONGVALUE", "N", 10),
                     ("STRINGVAL", "C", 100), ("CATNAME", "C", 20)]


def write_hw_station(proj: Path, *, station_id: int = 1, station_name: str = "STATION_A",
                     cpu_mlfb: str = "6ES7 414-5HM06-0AB0", cpu_fw: str = "V6.0",
                     im_mlfb: str = "6ES7 153-2BA02-0XB0", im_fw: str = "V3.2",
                     sm_mlfb: str = "6ES7 321-1BH02-0AA0", pn_mlfb: str = "6ES7 155-5AA01-0AB0",
                     gsd: str = "SIEM8047.GSD", memo: str | None = "db4", with_memo_files: bool = True) -> dict:
    """
    <proj>/hOmSave7/{s7hstatx,s7hk41ax}: H station için 2 rack, PS@1, CPU@3 (OBJTYP/RELID 1327361), IF submodule,
    DP master system, ET 200M slave (IM@2, SM@4..11), GSD slave (CEXTTYPE = GSD dosya adı), PN device.
    Gerçek şema: CEXTTYPE MLFB TAŞIMAZ (MLFB / FW Global/S7hMetaData.umf kataloğundan, bkz. write_hw_tree_project); nesne başına
    FW alanı yoktur. HATTRME1 (MEMOARRAYM) / HATTARY1 (MEMOAARRAY) memo'ları parametre verisi gibi metin içerir (MLFB / FW değil;
    gerçek .DBT, with_memo_files=False -> DBT yok). mlfb / fw parametreleri yalnız memo metnine girer (test sızıntı kontrolü).
    Döner: {"cpu_id", "im_id", "sm_ids", "gsd_id", "pn_id", "station_id", "cpu_dir", "memo_texts"}.
    """
    proj = Path(proj)
    stx = proj / "hOmSave7" / "s7hstatx"
    cd = proj / "hOmSave7" / "s7hk41ax"
    stx.mkdir(parents=True, exist_ok=True)
    cd.mkdir(parents=True, exist_ok=True)

    def ho(i, typ, name, *, ct="", dp=0, sub=0, mod=0, smod=0, lvl=2):
        return {"ID": i, "OBJTYP": typ, "UNITID": station_id, "UNITTYP": 5, "NAME": name, "EXTOBJT": 0, "CEXTTYPE": ct,
                "DPSUBSN": dp, "SUBSTATN": sub, "MODULN": mod, "SUBMODN": smod, "OBJLEVEL": lvl}

    base = station_id * 1000
    ids = {"rack0": base + 1, "rack1": base + 2, "ps": base + 3, "cpu": base + 4, "if": base + 5, "dpsys": base + 6,
           "im": base + 10, "gsd": base + 30, "pn": base + 40}
    sm_ids = [base + 11 + k for k in range(8)]
    rows = [ho(ids["rack0"], HW_OBJ_RACK, "RACK_0", sub=0), ho(ids["rack1"], HW_OBJ_RACK, "RACK_1", sub=1),
            ho(ids["ps"], HW_OBJ_PS, "PS", mod=1),
            ho(ids["cpu"], HW_OBJ_CPU, "CPU", mod=3),
            ho(ids["if"], HW_OBJ_IF, "IF", mod=3, smod=1, lvl=3),
            ho(ids["dpsys"], HW_OBJ_DPSYS, "DP_MASTER_SYSTEM", dp=1),
            ho(ids["im"], HW_OBJ_HEAD, "IM", dp=1, sub=3, mod=2)]
    rows += [ho(i, HW_OBJ_SM, f"SM{k + 4}", dp=1, sub=3, mod=4 + k) for k, i in enumerate(sm_ids)]
    rows += [ho(ids["gsd"], HW_OBJ_HEAD, "GSD_SLAVE", ct=gsd, dp=1, sub=5),
             ho(ids["pn"], HW_OBJ_PN, "PN_DEVICE", dp=100, sub=1)]
    write_dbf(stx / "HOBJECT1.DBF", HW_HOBJECT_FIELDS,
              [{"ID": station_id, "OBJTYP": HW_OBJ_STATION, "UNITID": station_id, "UNITTYP": 5, "NAME": station_name,
                "EXTOBJT": 0, "CEXTTYPE": "", "DPSUBSN": 0, "SUBSTATN": 0, "MODULN": 0, "SUBMODN": 0, "OBJLEVEL": 1}],
              memo=None)
    write_dbf(cd / "HOBJECT1.DBF", HW_HOBJECT_FIELDS, rows, memo=None)

    def rel(s, st, rid, t, tt, tu=0):
        return {"SOBJID": s, "SOBJTYP": st, "RELID": rid, "TOBJID": t, "TOBJTYP": tt, "TUNITID": tu, "TUNITTYP": 0}

    rels = [rel(ids["cpu"], HW_OBJ_CPU, 16, ids["cpu"], HW_OBJ_CPU, station_id),
            rel(ids["im"], HW_OBJ_HEAD, 16, ids["im"], HW_OBJ_HEAD, station_id),
            rel(ids["gsd"], HW_OBJ_HEAD, 16, ids["gsd"], HW_OBJ_HEAD, station_id),
            rel(ids["rack0"], HW_OBJ_RACK, 1, ids["ps"], HW_OBJ_PS), rel(ids["rack0"], HW_OBJ_RACK, 1, ids["cpu"], HW_OBJ_CPU),
            rel(ids["cpu"], HW_OBJ_CPU, 1, ids["if"], HW_OBJ_IF), rel(ids["dpsys"], HW_OBJ_DPSYS, 1, ids["im"], HW_OBJ_HEAD)]
    rels += [rel(ids["im"], HW_OBJ_HEAD, 1, i, HW_OBJ_SM) for i in sm_ids]
    write_dbf(cd / "HRELATI1.DBF", HW_HRELATI_FIELDS, rels, memo=None)

    write_dbf(cd / "HATTRIB1.DBF", HW_HATTRIB_FIELDS,
              [{"IDA": ids["cpu"], "ATTRIID": HW_CT_ATTR, "ATTFORMAT": 3, "LONGVALUE": 0, "STRINGVAL": "_S7H_CPU_CT~", "CATNAME": ""},
               {"IDA": ids["im"], "ATTRIID": HW_CT_ATTR, "ATTFORMAT": 3, "LONGVALUE": 0, "STRINGVAL": "_S7H_IM_CT~", "CATNAME": ""}],
              memo=None)

    texts = {"cpu": f"PARAMDATA CPU\r\n{cpu_fw}", "im": f"PARAMDATA IM\r\n{im_fw}", "sm": "PARAMDATA SM\r\n"}
    mm = memo if with_memo_files else None
    write_dbf(cd / "HATTRME1.DBF", [("IDM", "N", 10), ("ATTRIIDM", "N", 10), ("MEMOARRAYM", "M", 10)],
              [{"IDM": ids["cpu"], "ATTRIIDM": 7, "MEMOARRAYM": texts["cpu"].encode("latin1")},
               {"IDM": ids["im"], "ATTRIIDM": 7, "MEMOARRAYM": texts["im"].encode("latin1")}], memo=mm)
    write_dbf(cd / "HATTARY1.DBF", [("IDY", "N", 10), ("ATTRIIDY", "N", 10), ("MEMOAARRAY", "M", 10)],
              [{"IDY": i, "ATTRIIDY": 9, "MEMOAARRAY": texts["sm"].encode("latin1")} for i in sm_ids], memo=mm)
    return {"cpu_id": ids["cpu"], "im_id": ids["im"], "sm_ids": sm_ids, "gsd_id": ids["gsd"], "pn_id": ids["pn"],
            "station_id": station_id, "cpu_dir": cd, "memo_texts": texts}


def write_meldom(proj: Path, rows: list[tuple] | None = None, records: list[dict] | None = None) -> Path:
    """
    Test: <proj>/MELDOM.DBF. Gerçek şemanın çekirdek alanları: OBJTYPE (17960961 instance / 17960962 mesaj),
    OBJID, PAROI (mesajın bağlı olduğu instance OBJID), PARTYPN ('FB1806' / 'SFB35'), ATYPE, SUBCOUNT.
    rows: eski basit biçim (ID, SUBCOUNT, ATYPE). records: gerçek şemada dict listesi (eksik alan 0 / '').
    """
    proj = Path(proj)
    proj.mkdir(parents=True, exist_ok=True)
    if records is None:
        rows = rows if rows is not None else [(1, 40, "1"), (2, 25, "1"), (3, 5, "2")]
        records = [{"ID": a, "OBJID": a, "SUBCOUNT": b, "ATYPE": c} for a, b, c in rows]
    fields = [("ID", "N", 10), ("OBJTYPE", "N", 11), ("OBJID", "N", 11), ("PAROI", "N", 11),
              ("SUBCOUNT", "N", 10), ("ATYPE", "C", 33), ("PARTYPN", "C", 9)]
    full = [{"ID": r.get("ID", r.get("OBJID", 0)), "OBJTYPE": r.get("OBJTYPE", 0), "OBJID": r.get("OBJID", 0),
             "PAROI": r.get("PAROI", 0), "SUBCOUNT": r.get("SUBCOUNT", 0), "ATYPE": r.get("ATYPE", ""),
             "PARTYPN": r.get("PARTYPN", "")} for r in records]
    write_dbf(proj / "MELDOM.DBF", fields, full, memo=None)
    return proj / "MELDOM.DBF"


def write_textom(proj: Path, s7vers: list[str] | None = None) -> Path:
    """Test: <proj>/TEXTOM.DBF (S7VERS alanı)."""
    proj = Path(proj)
    proj.mkdir(parents=True, exist_ok=True)
    vals = s7vers if s7vers is not None else ["V5.5+SP4", "V5.5+SP4"]
    write_dbf(proj / "TEXTOM.DBF", [("ID", "N", 10), ("S7VERS", "C", 24)],
              [{"ID": i, "S7VERS": v} for i, v in enumerate(vals, 1)], memo=None)
    return proj / "TEXTOM.DBF"


# ---------------------------------------------------------------------------------------------------------------
# Gerçek hOmSave7 şemasına uygun sentetik donanım ağacı (parsers/hwtree.py testleri). Şema + kodlar H-system test projesinin
# cfg export'u ile doğrulanmıştır (data/hw_codes.json); MLFB'ler Siemens kataloğundandır, müşteri verisi yok.
# ---------------------------------------------------------------------------------------------------------------
HWT_HOBJECT = [("ID", "N", 10), ("OBJTYP", "N", 10), ("UNITID", "N", 10), ("UNITTYP", "N", 10), ("NAME", "C", 24),
               ("EXTOBJT", "N", 10), ("CEXTTYPE", "C", 40), ("LASTID", "N", 10), ("RSLOCK", "N", 10), ("USLOCK", "N", 10),
               ("UXLOCK", "N", 10), ("DPSUBSN", "N", 10), ("SUBSTATN", "N", 10), ("MODULN", "N", 10), ("SUBMODN", "N", 10),
               ("OBJLEVEL", "N", 10)]


def write_hw_tree_project(proj: Path, *, station_name: str = "STATION_A", with_catalog: bool = True,
                          catalog_mlfb_ambiguous: bool = False, garbage_unitid: bool = True) -> dict:
    """
    <proj>/hOmSave7/<dir>/{HOBJECT1,HRELATI1,HATTRIB1}.DBF + <proj>/Global/S7hMetaData.umf.
    H station (ID 7): 2 rack, PS@1, CPU@2 (+H-Sync subslot 3), DP master system, ET 200M slave (IM@2, DI32@4),
    GSD slave (arayüz@2, modül@4 -> cfg slot 1, devam modülü@5 -> slot 2). garbage_unitid: UNITID/UNITTYP mevcut olmayan nesneyi
    gösterir (gerçek projede de görüldü), üst nesne HRELATI'den çözülmeli. catalog_mlfb_ambiguous: DI32 için aynı ObjType'ta iki
    MLFB (CT kısaltması yok -> MLFB boş kalmalı). Döner: beklenen {(station, subsys, rack, slave, slot, subslot): mlfb/gsd/ct}.
    """
    proj = Path(proj)
    hs = proj / "hOmSave7"
    objs: dict[str, list[dict]] = {}
    rels: dict[str, list[dict]] = {}
    attrs: dict[str, list[dict]] = {}

    def ho(d, i, typ, name, lvl, *, u=(0, 0), cext="", dp=0, sub=0, mod=0, smod=0, ct=None):
        if garbage_unitid and d not in ("s7hstatx", "s7hss30x", "s7hdpssx"):
            u = (99, 99999)
        objs.setdefault(d, []).append({"ID": i, "OBJTYP": typ, "UNITID": u[0], "UNITTYP": u[1], "NAME": name, "EXTOBJT": 0,
                                       "CEXTTYPE": cext, "DPSUBSN": dp, "SUBSTATN": sub, "MODULN": mod, "SUBMODN": smod,
                                       "OBJLEVEL": lvl})
        if ct:
            attrs.setdefault(d, []).append({"IDA": i, "ATTRIID": 4098, "ATTFORMAT": 3, "LONGVALUE": None,
                                            "STRINGVAL": ct + "\x00", "CATNAME": ""})

    def rel(d, s, st, rid, t, tt):
        rels.setdefault(d, []).append({"SOBJID": s, "SOBJTYP": st, "RELID": rid, "TOBJID": t, "TOBJTYP": tt,
                                       "TUNITID": 0, "TUNITTYP": 0})

    ho("s7hstatx", 7, 1315650, station_name, 5, u=(1326, 1122305), dp=-1, sub=-1, mod=-1, smod=-1)
    for rid, n in ((12, 0), (14, 1)):
        ho("s7hss30x", rid, 1315656, "UR2-H", 3, u=(7, 1315650), sub=n)
        rel("s7hss30x", rid, 1315656, 1315819, 7, 1315650)
        ho("s7hk40ax", n + 1, 2363915, "PS 407 4A", 2, u=(rid, 1315656), sub=n, mod=1)
        rel("s7hk40ax", n + 1, 2363915, 1315827, rid, 1315656)
        ho("s7hk41ax", rid + 2, 2366220, "CPU 410-5H", 2, u=(rid, 1315656), sub=n, mod=2)
        rel("s7hk41ax", rid + 2, 2366220, 1315827, rid, 1315656)
        ho("s7hk96ax", n * 2 + 1, 2364989, "H Sync module", 1, u=(12 + n, 2364955), sub=n, mod=2, smod=3)
        rel("s7hk41ax", rid + 2, 2366220, 1315830, n * 2 + 1, 2364989)
    ho("s7hdpssx", 3, 1314971, "DP master system", 4, u=(7, 1315650), dp=22)
    rel("s7hdpssx", 3, 1314971, 1315825, 7, 1315650)
    ho("s7hsl7ax", 1, 2365085, "IM 153-2", 3, u=(3, 1314971), dp=22, sub=1)
    rel("s7hsl7ax", 1, 2365085, 1315833, 3, 1314971)
    ho("s7hk15ax", 1, 2365086, "IM 153-2", 2, u=(1, 2365085), dp=22, sub=1, mod=2)
    rel("s7hk15ax", 1, 2365086, 1315827, 1, 2365085)
    ho("s7hk32ax", 1, 1314826, "DI32", 2, u=(1, 2365085), dp=22, sub=1, mod=4,
       ct=None if catalog_mlfb_ambiguous else "_S7H_6ES7_321_1BL00_0AA~")
    rel("s7hk32ax", 1, 1314826, 1315827, 1, 2365085)
    ho("s7hslntx", 5, 1314988, "GSD Slave", 3, u=(3, 1314971), cext="ABC_0001.GSD", dp=22, sub=2)
    rel("s7hslntx", 5, 1314988, 1315833, 3, 1314971)
    for i, mod, cext in ((6, 2, "ABC_0001.GSD"), (7, 4, "ABC_0001.GSD\\Module X"), (8, 5, "ABC_0001.GSD")):
        ho("s7hslntx", i, 1315030 if mod == 2 else 1314995, "M", 2, u=(5, 1314988), cext=cext, dp=22, sub=2, mod=mod)
        rel("s7hslntx", i, 1315030 if mod == 2 else 1314995, 1315827, 5, 1314988)
    for d, rows in objs.items():
        (hs / d).mkdir(parents=True, exist_ok=True)
        write_dbf(hs / d / "HOBJECT1.DBF", HWT_HOBJECT, rows, memo=None)
    for d, rows in rels.items():
        write_dbf(hs / d / "HRELATI1.DBF", HW_HRELATI_FIELDS, rows, memo=None)
    for d, rows in attrs.items():
        write_dbf(hs / d / "HATTRIB1.DBF", HW_HATTRIB_FIELDS, rows, memo=None)
    if with_catalog:
        secs = [("_S7H_RACK400_H_CT", 1315656, "6ES7 400-2JA00-0AA0", "", "UR2-H"),
                ("_S7H_HSP_6ES7_407_0DA02_0AA0_CT", 2363915, "6ES7 407-0DA02-0AA0", "", "PS 407 4A"),
                ("S7H_HSP_6ES7_410_5HX08_0AB0_FW830_CT", 2366220, "6ES7 410-5HX08-0AB0", "V8.3", "CPU 410-5H"),
                ("_S7H_HSP_6ES7_960_1AA06_0XA0_CT", 2364989, "6ES7 960-1AA06-0XA0", "", "H-Sync-Modul"),
                ("_S7H_HSP_ET200M_153_2BA10_R6_CT", 2365085, "6ES7 153-2BA10-0XB0", "", "IM 153-2 R6"),
                ("_S7H_HSP_ET200M_153_2BA10_R6_ETER_CT", 2365086, "6ES7 153-2BA10-0XB0", "", ""),
                ("_S7H_6ES7_321_1BL00_0AA0_CT", 1314826, "6ES7 321-1BL00-0AA0", "", "DI32xDC24V")]
        if catalog_mlfb_ambiguous:
            secs.append(("_S7H_6ES7_321_1BL01_0AA0_CT", 1314826, "6ES7 321-1BL01-0AA0", "", "DI32xDC24V"))
        lines = []
        for name, t, mlfb, fw, short in secs:
            lines += [f"[{name}]", f"ObjType={t}", "CLASS_PROPERTIES=0"]
            if fw:
                lines.append(f"FW_VERSION={fw}")
            lines += [f"MLFB={mlfb}"] + ([f"SHORTNAME={short}"] if short else []) + ["server=X.DLL"]
        g = proj / "Global"
        g.mkdir(parents=True, exist_ok=True)
        (g / "S7hMetaData.umf").write_bytes(("\r\n".join(lines) + "\r\n").encode("latin1"))
    return {"station": station_name, "cpu_mlfb": "6ES7 410-5HX08-0AB0", "cpu_fw": "V8.3", "im_mlfb": "6ES7 153-2BA10-0XB0",
            "di_mlfb": "6ES7 321-1BL00-0AA0", "gsd": "ABC_0001.GSD", "gsd_module": "Module X"}


# ---------------------------------------------------------------------------------------------------------------
# NetPro bağlantı tabloları (parsers/netpro.py testleri): CONN/VERBTAB + CONN/CO_n/{HOMOVERB,HOMTABV4,HOMTABV5} +
# hOmSave7 (station / rack / CPU nesneleri, RELID 52 = tablo sahibi). Alan adları gerçek şemadan; değerler uydurma.
# ---------------------------------------------------------------------------------------------------------------
NP_VERBTAB = [("ID", "N", 11), ("TYPE", "N", 11), ("VERSION", "N", 11), ("NAME", "C", 24), ("MAXVERB", "N", 11),
              ("ANZVERB", "N", 11), ("ANZSTAT", "N", 11), ("LINKID", "N", 11)]
NP_HOMOVERB = [("ID", "N", 11), ("TYPE", "N", 11), ("NAME", "C", 24), ("ART", "N", 3), ("AUFBAU", "N", 3), ("MELDUNG", "N", 3),
               ("LFDNR", "N", 5), ("SDBNR", "N", 5), ("EINSEITIG", "N", 3), ("VISIBLE", "N", 3), ("COMMENT", "C", 254),
               ("LOCALID", "N", 11), ("LINKID", "N", 11)]
NP_HOMTABV4 = [("ID", "N", 11), ("TYPE", "N", 11), ("UN_MODNAME", "C", 25), ("UN_RACKNO", "N", 5), ("UN_SLOTNO", "N", 5),
               ("UN_TNADR", "C", 32), ("PC_VNAME", "C", 32), ("PC_VFDNAME", "C", 32)]
NP_HOMTABV5 = [("ID", "N", 11), ("TYPE", "N", 11), ("REMPRJGUID", "C", 39), ("REMPRJNAME", "C", 25), ("REMSSNAME", "C", 11),
               ("REMSTATUTP", "N", 11), ("REMSTATUID", "N", 11), ("REMCONNID", "N", 11), ("PROJECTCOM", "N", 3)]
NP_OBJ_CONN_TABLE = 1331969
NP_OBJ_PCSTATION = 1315651
NP_OBJ_H_STATION = 1315650


def write_netpro_project(proj: Path, stations: list[dict], *, project_name: str = "PROJ_A",
                         anz_override: dict | None = None, skip_v5: bool = False, corrupt: tuple = (),
                         subnets: list | None = None) -> dict:
    """
    <proj>/<project_name>.s7p + <proj>/hOmSave7/{s7hstatx,s7hss30x,s7hk41ax,ccs7pcxx}/{HOBJECT1,HRELATI1}.DBF +
    <proj>/CONN/VERBTAB.DBF + <proj>/CONN/CO_<n>/{HOMOVERB,HOMTABV4,HOMTABV5}.DBF.
    stations: [{"name", "type" (station OBJTYP, ops. H = 1315650; PC station = 1315651), "tables": [[conn, ...], ...],
      "apps" (ops., PC station: ccs7pcxx OBJTYP listesi, ör. 17895442 = WinCC Appl. Ref.), "os_obj" (ops.: WinCC Appl. altında OS nesnesi)}]
      conn = {"name", "partner_project"(ops.), "partner_station"(ops.), "partner_module"(ops.), "type"(ops.), "art"(ops.),
              "aufbau"(ops., HOMOVERB.AUFBAU), "partner_object"(ops., HOMTABV5.REMPRJGUID), "partner_id"(ops., REMCONNID)}
      Her "tables" öğesi bir CO tablosudur (H station için iki CPU = iki tablo). Tablo no 1'den sıralı verilir.
      "ifaces" (ops.) + subnets: S7Netze/S7NONFGX.tab/.lnk (bkz. `_write_netze`).
    anz_override: {tablo no: VERBTAB.ANZVERB} (tutarsızlık testi). skip_v5: HOMTABV5.DBF yazma. corrupt: ("homoverb", n) ->
    o tablonun dosyasını bozuk yaz. Döner: {"tables": {n: station adı}, "total": kayıt sayısı, "project_name"}.
    """
    proj = Path(proj)
    proj.mkdir(parents=True, exist_ok=True)
    (proj / f"{project_name}.s7p").write_bytes(b"")
    hs = proj / "hOmSave7"
    objs: dict[str, list[dict]] = {}
    rels: dict[str, list[dict]] = {}

    def ho(d, i, typ, name, lvl, u=(99, 99999)):
        objs.setdefault(d, []).append({"ID": i, "OBJTYP": typ, "UNITID": u[0], "UNITTYP": u[1], "NAME": name, "EXTOBJT": 0,
                                       "CEXTTYPE": "", "DPSUBSN": 0, "SUBSTATN": 0, "MODULN": 0, "SUBMODN": 0,
                                       "OBJLEVEL": lvl})

    def rel(d, s, st, rid, t, tt):
        rels.setdefault(d, []).append({"SOBJID": s, "SOBJTYP": st, "RELID": rid, "TOBJID": t, "TOBJTYP": tt,
                                       "TUNITID": 0, "TUNITTYP": 0})

    tables: dict[int, list] = {}
    owners: dict[int, str] = {}
    station_tables: dict[int, list] = {}          # station sırası -> [(tablo no, conns)]
    n = 0
    for si, st in enumerate(stations, 1):
        typ = st.get("type", NP_OBJ_H_STATION)
        ho("s7hstatx", si, typ, st["name"], 5, u=(si, typ))
        if typ == NP_OBJ_PCSTATION:
            comp_dir, comp_typ = "ccs7pcxx", 17895435
        else:
            comp_dir, comp_typ = "s7hk41ax", 2366220
            ho("s7hss30x", 100 + si, 1315656, "UR", 3)
            rel("s7hss30x", 100 + si, 1315656, 1315819, si, typ)
        if typ == NP_OBJ_PCSTATION and st.get("apps"):     # gerçek yapı: uygulama -> s7hss30x 'PC' -> PC station
            ho("s7hss30x", 200 + si, 1315657, "PC", 3, u=(si, typ))
            for ai, code in enumerate(st["apps"]):
                ho("ccs7pcxx", 300 + si * 10 + ai, code, {17895442: "WinCC Appl. Ref.", 17895449: "Process Historian"}
                   .get(code, "WinCC Appl."), 2, u=(200 + si, 1315657))
                if code == 17895435 and st.get("os_obj"):          # 'WinCC Appl.' altında OS nesnesi: RELID 86 -> 17895425
                    rel("ccs7pcxx", 300 + si * 10 + ai, code, 86, 900 + si, 17895425)
        for ti, conns in enumerate(st.get("tables", [])):
            n += 1
            cid = si * 10 + ti
            ho(comp_dir, cid, comp_typ, f"COMP{cid}", 2, u=(si, typ) if typ == NP_OBJ_PCSTATION else (99, 99999))
            if typ != NP_OBJ_PCSTATION:
                rel(comp_dir, cid, comp_typ, 1315827, 100 + si, 1315656)    # modül -> rack -> station (UNITID geçersiz)
            rel(comp_dir, cid, comp_typ, 52, n, NP_OBJ_CONN_TABLE)
            tables[n] = conns
            owners[n] = st["name"]
            station_tables.setdefault(si, []).append((n, conns))
    for d, rows in objs.items():
        (hs / d).mkdir(parents=True, exist_ok=True)
        write_dbf(hs / d / "HOBJECT1.DBF", HWT_HOBJECT, rows, memo=None)
    for d, rows in rels.items():
        write_dbf(hs / d / "HRELATI1.DBF", HW_HRELATI_FIELDS, rows, memo=None)
    conn = proj / "CONN"
    conn.mkdir(parents=True, exist_ok=True)
    anz_override = anz_override or {}
    vt = [{"ID": k, "TYPE": NP_OBJ_CONN_TABLE, "NAME": "Connections", "MAXVERB": 64,
           "ANZVERB": anz_override.get(k, len(c)), "ANZSTAT": 0, "LINKID": 512 * k} for k, c in tables.items()]
    write_dbf(conn / "VERBTAB.DBF", NP_VERBTAB, vt, memo=None)
    total = 0
    for k, conns in tables.items():
        if not conns:
            continue
        d = conn / f"CO_{k}"
        d.mkdir(parents=True, exist_ok=True)
        if ("homoverb", k) in corrupt:
            (d / "HOMOVERB.DBF").write_bytes(b"\x03garbage")
        else:
            write_dbf(d / "HOMOVERB.DBF", NP_HOMOVERB,
                      [{"ID": i, "TYPE": c.get("type", 1332289), "NAME": c["name"], "ART": c.get("art", 0),
                        "AUFBAU": c.get("aufbau", 0),
                        "MELDUNG": 0, "LFDNR": 16 + i, "SDBNR": 700 + i, "EINSEITIG": 0, "VISIBLE": 1, "COMMENT": "",
                        "LOCALID": i, "LINKID": 512 * i} for i, c in enumerate(conns, 1)], memo=None)
        write_dbf(d / "HOMTABV4.DBF", NP_HOMTABV4,
                  [{"ID": i, "TYPE": 1332225, "UN_MODNAME": c.get("partner_module", ""), "UN_RACKNO": 0, "UN_SLOTNO": 3,
                    "UN_TNADR": "", "PC_VNAME": "", "PC_VFDNAME": ""} for i, c in enumerate(conns, 1)], memo=None)
        if not skip_v5:
            write_dbf(d / "HOMTABV5.DBF", NP_HOMTABV5,
                      [{"ID": i, "TYPE": 1332225, "REMPRJNAME": c.get("partner_project", ""),
                        "REMSSNAME": c.get("partner_station", ""), "REMSTATUTP": 0, "REMSTATUID": 0,
                        "REMPRJGUID": c.get("partner_object", ""), "REMCONNID": c.get("partner_id"),
                        "PROJECTCOM": 1 if c.get("partner_project") else 0} for i, c in enumerate(conns, 1)], memo=None)
        total += len(conns)
    if subnets is not None or any(st.get("ifaces") for st in stations):
        _write_netze(proj, stations, subnets or [], station_tables, objs, rels, ho, rel)
        for d, rows in objs.items():                          # arayüz nesneleri eklendi: hOmSave7 yeniden yazılır
            (hs / d).mkdir(parents=True, exist_ok=True)
            write_dbf(hs / d / "HOBJECT1.DBF", HWT_HOBJECT, rows, memo=None)
        for d, rows in rels.items():
            write_dbf(hs / d / "HRELATI1.DBF", HW_HRELATI_FIELDS, rows, memo=None)
    return {"tables": owners, "total": total, "project_name": project_name}


# S7Netze (S7NONFGX.tab / .lnk) sentetik yazıcı: parsers/netpro.py + parsers/netze.py'nin okuduğu biçim (başlık + attribute +
# 512 byte lnk sayfası). Değerler uydurma; IP / MAC yazılmaz.
NZ_SUB_CODE = {"MPI": 1, "PB": 2, "ETH": 3}
NZ_TYPE_NAME = {"MPI": "MPI", "PB": "PROFIBUS", "ETH": "Industrial Ethernet"}


def _nz_attr(aid: int, texts: tuple) -> bytes:
    b = struct.pack("<II", aid, aid) + b"\x00\x01\x00\x01\x00\x00" + b"\x00" * 5
    for t in texts:
        raw = t.encode("latin1")
        b += bytes([len(raw)]) + raw
    return b + b"\x00" * 7


def _write_netze(proj: Path, stations: list[dict], subnets: list[dict], station_tables: dict, objs, rels, ho, rel) -> None:
    """subnets: [{"id", "kind" ('ETH'|'PB'|'MPI'), "name", "mp_name"(ops.), "type_name"(ops.: tip metni; çelişki testi)}].
    station "ifaces": [{"name", "module"(ops.: arayüz bir modülün alt nesnesi), "kind", "subnet"(subnet id | None),
    "conns": [(station içi tablo sırası 0.., bağlantı sırası 1..)], "slave"(ops.: DP slave head altında -> listelenmez),
    "no_station_link"(ops.)}]. Her arayüz bir node + bir lnk sayfası."""
    tab = bytearray(b"S7NZ" + b"\x00" * 24)
    lnk = bytearray(b"\x00" * 512)
    for s in subnets:
        code = NZ_SUB_CODE[s["kind"]]
        tab += bytes([code]) + b"\x51\x14\x00" + struct.pack("<I", s["id"]) + b"\x00" * 8 + b"\x01\x20\x11\x00" + b"\x53" + b"\x00" * 20
        tab += _nz_attr(0x1002, (s.get("type_name", NZ_TYPE_NAME[s["kind"]]), "NewType", "NewType"))
        tab += _nz_attr(0x1001, (s["name"], s["name"], s["name"]))
        if s.get("mp_name") is not None:
            tab += _nz_attr(0xA010, (s.get("mp_name", ""), s.get("mp_name", ""), ""))
    node_id, obj_id = 1000, 500
    for si, st in enumerate(stations, 1):
        typ = st.get("type", NP_OBJ_H_STATION)
        is_pc = typ == NP_OBJ_PCSTATION
        if is_pc and st.get("ifaces") and not any(o["ID"] == 200 + si for o in objs.get("s7hss30x", [])):
            ho("s7hss30x", 200 + si, 1315657, "PC", 3, u=(si, typ))
        rack = (200 + si, 1315657) if is_pc else (100 + si, 1315656)
        for f in st.get("ifaces", []):
            obj_id += 1
            if f.get("slave"):                          # DP master system (OBJLEVEL 4) -> slave head -> arayüz
                ho("s7hdpssx", obj_id, 1314971, "DP master system", 4)
                rel("s7hdpssx", obj_id, 1314971, 1315825, si, typ)
                ho("s7hsl7ax", obj_id, 2365085, "IM head", 3)
                rel("s7hsl7ax", obj_id, 2365085, 1315833, obj_id, 1314971)
                ho("s7hk15ax", obj_id, 2365086, f["name"], 2)
                rel("s7hk15ax", obj_id, 2365086, 1315827, obj_id, 2365085)
                unit, iface = (2365085, obj_id), (2365086, obj_id)
            elif f.get("module"):
                ho("s7hk41ax", obj_id, 2366221, f["module"], 2)
                rel("s7hk41ax", obj_id, 2366221, 1315827, rack[0], rack[1])
                ho("s7hkdmax", obj_id, 2363509, f["name"], 1)
                rel("s7hkdmax", obj_id, 2363509, 1315831, obj_id, 2366221)
                unit, iface = (2366221, obj_id), (2363509, obj_id)
            else:
                ho("s7wb53ax", obj_id, 1338015, f["name"], 2)
                rel("s7wb53ax", obj_id, 1338015, 1315827, rack[0], rack[1])
                unit, iface = (rack[1], rack[0]), (1338015, obj_id)
            links = [(unit[0], unit[1], iface[0], iface[1], 65, 4)]
            if not f.get("no_station_link"):
                links.append((1122305, 1, typ, si, 11, 1))
            if f.get("subnet") is not None:
                links.append((0, 0, 1331458 if f["kind"] == "PB" else 1331459, f["subnet"], 9, 4))
            tabs = station_tables.get(si, [])
            for ti, ci in f.get("conns", []):
                tno, conns = tabs[ti]
                links.append((NP_OBJ_CONN_TABLE, tno, conns[ci - 1].get("type", 1332289), ci, 109, 4))
            node_id += 1
            page = len(lnk)
            lnk += struct.pack("<4I", page, 0, len(links), 0) + b"".join(struct.pack("<6I", *e) for e in links)
            lnk += b"\x00" * (page + 512 - len(lnk))
            tab += (bytes([{"MPI": 1, "PB": 2, "ETH": 3}[f["kind"]]]) + b"\x52\x14\x00" + struct.pack("<I", node_id)
                    + b"\x00" * 8 + b"\x01\x20\x11\x00" + struct.pack("<II", 1, 0) + b"\x00" + struct.pack("<I", page // 256)
                    + b"\x00" * 24)
    d = proj / "S7Netze"
    d.mkdir(parents=True, exist_ok=True)
    (d / "S7NONFGX.tab").write_bytes(bytes(tab))
    (d / "S7NONFGX.lnk").write_bytes(bytes(lnk))
