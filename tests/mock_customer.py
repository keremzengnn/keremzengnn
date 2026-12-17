"""Uçtan uca mock müşteri: parametreli SENTETİK PCS 7 backup üreticisi + GROUND TRUTH.

Müşteri verisi yok: tüm adlar genel (MP_<senaryo>, AS01, OS_SRV1, OSC01, ES01 ...). Diske gerçek STEP 7 V5 klasör yapısını
yazar (dosya formatları `pcs7_analyzer/_dbfwriter.py` ile; CLAUDE.md 'Proje klasör yapısı'):
  <MP>/<MP>.s7f, <proje>/<proje>.s7p, ombstx/offline/<hex>/SUBBLK.DBF + DBT, hOmSave7/{s7hstatx,s7hss30x,s7hk41ax,ccs7pcxx}
  HOBJECT1 / HRELATI1 (station, rack, CPU, PC station uygulamaları), s7hstatx/<ID hex>.s7h, hrs/S7RESOFF + linkhrs.lnk (block
  klasörü -> CPU -> station zinciri), CONN/VERBTAB + CO_n (NetPro, Local ID), YDBs symbol table, MELDOM (AS RT PO),
  <OS proje>/wincproj/<OS>/ (.mcp, GraCS, ScriptLib, ScriptAct, <PC>/PAS, winccom/SETTINGS.OM, Info.LicCount, SfcRtBase,
  ArchiveManager segmentleri, CAS .PCK), library (.s7l) projesi, OS PC kopyaları, eski tarihli kopya, HW Config export (.cfg).

`build(root, spec) -> (backup yolu, GroundTruth)`. Senaryolar `SCENARIOS` (parametre kombinasyonu); katalog `catalog_md()`.
Ground truth üreticinin KENDİ girdisinden hesaplanır (aracın kodunu taklit etmez); karşılaştırma `tests/test_e2e_mock_customer.py`.
"""
from __future__ import annotations

import csv
import os
import shutil
import struct
import time
import zipfile
from dataclasses import dataclass, field, replace
from pathlib import Path

from pcs7_analyzer._dbfwriter import (HW_HRELATI_FIELDS, HWT_HOBJECT, NP_HOMOVERB, NP_HOMTABV4, NP_HOMTABV5, NP_VERBTAB,
                                      SUBBLK_FIELDS, block, fb_instance, write_dbf, write_meldom)

FIELDS = SUBBLK_FIELDS + [("TIMESTAMP1", "C", 6), ("SSBLEN", "N", 6)]
FB, FC, OB, DB = "00004", "00005", "00008", "00010"
FB_MAIN = "00014"
DAY = 86400.0
T0 = time.mktime((2024, 3, 1, 12, 0, 0, 0, 0, -1))

APL = {"V7.1": "AdvLib71", "V8.0": "AdvLib80", "V8.1": "AdvLib81", "V8.2": "AdvLib82", "V9.0": "AdvLib90",
       "V9.1": "AdvLib91", "V10.0": "AdvLb100"}
BASIS = {"V7.1": "DRIVER71", "V8.0": "DRIVER80", "V8.1": "DRIVER81", "V8.2": "DRIVER82", "V9.0": "DRIVER90",
         "V9.1": "DRIVER91", "V10.0": "DRIVR100"}
WINCC_BUILD = {"V7.1": "V07.00.03.01", "V8.0": "V07.02.00.03", "V8.1": "V07.03.20.04", "V8.2": "V07.04.00.02",
               "V9.0": "V07.04.01.03", "V9.1": "V07.05.01.02"}

# CPU türü -> (MLFB, FW, ad, cfg station tipi, HOBJECT1 station OBJTYP, H)
CPUS = {
    "h410": ("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H", "S7400H", 1315650, True),
    "h414": ("6ES7 414-5HM06-0AB0", "V6.0", "CPU 414-5H", "S7400H", 1315650, True),
    "s410": ("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H", "S7400", 1314970, False),     # tek CPU 410-5H: H sayılmaz
    "s414": ("6ES7 414-3EM07-0AB0", "V7.0", "CPU 414-3 PN/DP", "S7400", 1314970, False),
    "s300": ("6ES7 315-2EH14-0AB0", "V3.2", "CPU 315-2 PN/DP", "S7300", 1314969, False),
    "et200s": ("6ES7 151-8AB01-0AB0", "V3.2", "IM151-8 PN/DP CPU", "S7300", 1314969, False),
}
HSYNC = "6ES7 960-1AA06-0XA0"                 # aksesuar: Released listesinde yok (ACCESSORIES notu)
CP443 = ("6GK7 443-1EX30-0XE0", "V3.0", "CP 443-1")
CFU_PA = ("6ES7 655-5PX11-0XX0", "V1.0", "CFU PA")       # V9.1 listesinde var, V10.0 SP2'de yok (aynı ürünün varyantı var)
IM351 = ("6ES7 351-3AA23-0AB0", "", "IM 351")            # hiçbir listede yok
F_DI = ("6ES7 326-1BK02-0AB0", "", "F-DI 24xDC24V")      # F-I/O: 'F Configuration Pack yok' export'unda görünmez
APP_WINCC, APP_REF, APP_PH = 17895435, 17895442, 17895449
ST_PC = 1315651


# ---------------------------------------------------------------------------------------------------------------------
# Şartname
# ---------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Comm:
    """AS-AS haberleşme instance'ı: kind send_r / rec_r, NetPro Local ID = id, partner = NetPro partner station ('' = adsız)."""
    kind: str
    id: int
    r_id: int
    partner: str
    netpro: bool = True             # False: NetPro'da bu Local ID'li bağlantı yok


@dataclass(frozen=True)
class AsSpec:
    name: str
    cpu: str = "h410"
    hw: str = "cfg"                 # cfg | s7h | none (HW okunamaz: yalnız HOBJECT1 station kaydı)
    project: str = ""               # STEP 7 proje adı (boş = station adı)
    apl: str = "V9.1"
    basis: str = ""                 # boş = apl ile aynı
    apl_extra: tuple = ()           # aynı AS'te başka APL sürümleri (karışık sürüm), ör. ("V10.0",)
    v71: int = 0                    # PCS 7 Library V7.1 (COMM71 / TECHN71) block sayısı
    custom: tuple = ()              # ((integratör author, FB sayısı), ...)
    custom_protected: int = 0       # integratör author'lu şifreli FB (custom)
    unknown: int = 0                # tanınmayan author (şifresiz): custom FB sayısına girmez
    unknown_protected: int = 0      # 'Şifreli, tanınmayan author' (custom FB)
    headerless: int = 0
    sis: int = 0                    # Siemens dışı F_ FB (SIS FB)
    f_system: bool = False          # F_SAFE13 block + F-capable CPU; F-I/O HW export'ta YOK
    f_io_in_hw: bool = False        # F-I/O modülü cfg'de görünür
    modbus: bool = False
    sfc_fb300: int = 0
    lm: str = ""                    # "" | used | unused (Logic Matrix)
    as_po: int = 0                  # MELDOM mesajlı instance (AS RT PO)
    modules: tuple = ()             # cfg / .s7h ek modülleri ((mlfb, fw, ad), ...)
    comm: tuple = ()                # (Comm, ...)
    with_dbt: bool = True
    ob_program: bool = False        # H station: ikinci CPU'da yalnız OB içeren ikinci S7 programı (AS sayılmaz)


@dataclass(frozen=True)
class PcSpec:
    """Elle tanımlı PC station (NetPro / HOBJECT1): apps = 'appl' (WinCC Appl.) | 'ref' (WinCC Appl. Ref.) | 'ph' (Process Historian);
    os_obj: 'WinCC Appl.' altında OS nesnesi (HRELATI RELID 86 -> 17895425 = server / single kanıtı)."""
    name: str
    apps: tuple = ("appl",)
    os_obj: bool = False


_PC_APPS = {"appl": (APP_WINCC, "WinCC Appl."), "ref": (APP_REF, "WinCC Appl. Ref."), "ph": (APP_PH, "Process Historian")}


@dataclass(frozen=True)
class OsSpec:
    servers: int = 0
    redundant: bool = False
    clients: int = 0
    client_groups: int = 1          # client'lar kaç farklı dosya-isim setinde (1 = hepsi aynı)
    singles: int = 0
    os_po: int = 0                  # Info.LicCount (server / single proje başına)
    sfc_visu: bool = False
    archive: bool = False           # ArchiveManager segmentleri
    cas: bool = False               # CAS .PCK paketi + CAS projesi adı
    pc_copy: bool = False           # OS server PC'sinden alınmış kopya (ES dışı)
    pc_copy_diff: bool = True       # kopyada yeni / eski / yalnız-birinde picture ve script
    wincc_build: str = ""           # boş = sürümden
    unknown_name: int = 0           # rolü addan belirlenemeyen OS projesi (OS_PLANTn)


@dataclass(frozen=True)
class Spec:
    name: str
    version: str = "V9.1"           # proje PCS 7 sürümü (WinCC build + ana library)
    as_list: tuple = ()
    os: OsSpec = OsSpec()
    es: int = 1                     # ES PC station sayısı (NetPro)
    ph: int = 0                     # Process Historian PC station
    library: bool = False           # .s7l library projesi (AS / OS sayımına girmez)
    old_copy: bool = False          # aynı AS projesinin eski tarihli kopyası
    wincc_only: bool = False        # yalnız WinCC proje klasörü (Duplicator / OS PC'den alınmış)
    corrupt: tuple = ()             # "subblk_trunc", "dbt_missing", "hobject_garbage", "cfg_garbage", "mcp_empty"
    orphan_s7h: bool = False        # silinmiş station'ın .s7h'si
    nested_zip: bool = False        # bir AS projesi iç zip olarak
    odd_names: bool = False         # Türkçe karakter + boşluk + uzun yol
    multi_station_project: bool = False   # tüm AS'ler tek STEP 7 projesinde
    note: str = ""                  # katalog açıklaması
    pcs: tuple = ()                 # PcSpec: dolu ise otomatik PC station listesi (es / servers / clients / ph) yerine bu yazılır
    expect_counts: tuple = ()       # pcs ile birlikte: beklenen istasyon sayıları ((anahtar, adet), ...); gerçek yapıdan, spec alanlarından değil


# ---------------------------------------------------------------------------------------------------------------------
# Ground truth
# ---------------------------------------------------------------------------------------------------------------------
@dataclass
class GroundTruth:
    scenario: str
    version: str
    as_names: list = field(default_factory=list)          # proses AS station adları
    h_stations: list = field(default_factory=list)
    cpus: dict = field(default_factory=dict)              # {station: (MLFB, FW)} (HW okunabilenler)
    hw_unread: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)            # es / server / standby / client / single / ph
    as_po: int = 0
    os_po: int = 0
    custom_fb: int = 0                                    # integratör + şifreli tanınmayan (custom FB tanımı)
    sis_fb: int = 0
    integrators: list = field(default_factory=list)
    unknown_authors: list = field(default_factory=list)
    apl_versions: list = field(default_factory=list)
    not_released: list = field(default_factory=list)      # Released V10.0 SP2'de MLFB'si hiç olmayan HW (aksesuar hariç)
    comm: dict = field(default_factory=dict)              # {"ok": n, "conflict": n, "unknown": n, "no_conn": n}
    features: list = field(default_factory=list)          # f_system, modbus, sfc, lm_used, lm_unused, v71, v10, cas, archive
    f_io_missing: bool = False
    upgrade_packages: dict = field(default_factory=dict)  # {MLFB: adet} (upgrade modu, form yok)
    os_projects_es: int = 0
    client_groups: int = 0
    pc_copy: bool = False
    old_copy: bool = False
    wincc_only: bool = False
    custom_keys: set = field(default_factory=set)         # (FB no, ad): tekil custom FB (AS kopyası bir kez)
    sis_keys: set = field(default_factory=set)


# ---------------------------------------------------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------------------------------------------------
def _file(root: Path, rel: str, data: bytes = b"x", mtime: float = T0) -> Path:
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    os.utime(p, (mtime, mtime))
    return p


def _touch_tree(root: Path, mtime: float) -> None:
    for p in Path(root).rglob("*"):
        if p.is_file():
            os.utime(p, (mtime, mtime))


SEND_R_IFACE = b"""
VAR_INPUT
  ID { S7_edit := 'para' }: WORD ;
  R_ID { S7_edit := 'para' }: DWORD ;
  COM : BOOL  := TRUE;
END_VAR
"""


def _rec(typ, nr, family="", name="", version=0x10, author="", lang="00004", ssb=None, **kw) -> dict:
    r = block(typ, nr, family, name, version, author, lang, ssb)
    r.update(kw)
    return r


# ---------------------------------------------------------------------------------------------------------------------
# AS (block klasörü)
# ---------------------------------------------------------------------------------------------------------------------
def _as_blocks(a: AsSpec, version: str) -> tuple[list[dict], dict]:
    """SUBBLK kayıtları + bu AS'in ground truth katkısı."""
    gt = {"custom": set(), "sis": set(), "integrators": set(), "unknown": set(), "apl": set(), "features": set()}
    apl_v, basis_v = a.apl, a.basis or a.apl
    recs: list[dict] = []
    inst: dict[int, int] = {}
    if apl_v:
        for k, n in enumerate(("MonAnL", "MotL", "VlvL", "PIDConL")):
            recs.append(_rec(FB, 1800 + k, "APL", n, author=APL[apl_v]))
            inst[1800 + k] = 2
        gt["apl"].add(apl_v)
    for j, v in enumerate(a.apl_extra):
        recs.append(_rec(FB, 1850 + j, "APL", f"Intlk{j}", author=APL[v]))
        inst[1850 + j] = 1
        gt["apl"].add(v)
        if v == "V10.0":
            gt["features"].add("v10")
    if basis_v:
        recs += [_rec(FC, 275 + k, "CONVERT", n, author=BASIS[basis_v]) for k, n in enumerate(("CH_AI", "CH_DI"))]
        if basis_v == "V10.0":
            gt["features"].add("v10")
    for k in range(a.v71):
        recs.append(_rec(FB, 1100 + k, "TECHN", f"DIG_MON{k}" if k else "DIG_MON", author="TECHN71"))
        inst[1100 + k] = 1
        gt["features"].add("v71")
    nr = 2000
    for author, n in a.custom:
        for _ in range(n):
            recs.append(_rec(FB, nr, "CTRL", f"USR_{author}_{nr}", author=author))
            inst[nr] = 2
            gt["custom"].add((nr, f"USR_{author}_{nr}"))
            nr += 1
        gt["integrators"].add(author)
    for _ in range(a.custom_protected):
        author = a.custom[0][0] if a.custom else "BM"
        recs.append(_rec(FB_MAIN, nr, "CTRL", f"PROT_{nr}", author=author, PASSWORD=3))
        inst[nr] = 1
        gt["custom"].add((nr, f"PROT_{nr}"))
        nr += 1
        gt["integrators"].add(author)
    for k in range(a.unknown):
        recs.append(_rec(FB, 3500 + k, "XCTL", f"XCTRL{k}", author="ZZOTHER"))
        inst[3500 + k] = 1
        gt["unknown"].add("ZZOTHER")
    for k in range(a.unknown_protected):
        recs.append(_rec(FB_MAIN, 3600 + k, "XPRT", f"XPROT{k}", author="ZZPROT", PASSWORD=3))
        inst[3600 + k] = 1
        gt["custom"].add((3600 + k, f"XPROT{k}"))
        gt["unknown"].add("ZZPROT")
    for k in range(a.headerless):
        recs.append(_rec(FB, 4000 + k, "", "", None, "", lang="00001"))
        inst[4000 + k] = 1
    for k in range(a.sis):
        recs.append(_rec(FB, 3000 + k, "SAFE", f"F_USR{k}", author="ZZSAFE"))
        inst[3000 + k] = 1
        gt["sis"].add((3000 + k, f"F_USR{k}"))
        gt["unknown"].add("ZZSAFE")
    if a.f_system:
        recs.append(_rec(FC, 300, "F_LIB", "F_CTRL", 0x13, "F_SAFE13"))
        gt["features"].add("f_system")
    if a.modbus:
        recs.append(_rec(FB, 1990, "MODBUS", "MODBUSPN", author="SIEMENS"))
        inst[1990] = 1
        gt["features"].add("modbus")
    if a.sfc_fb300:
        recs.append(_rec(FB, 300, "SFC", "SFC_FB", 0x71, "ES_SFC"))
        inst[300] = a.sfc_fb300
        gt["features"].add("sfc")
    if a.lm:
        recs += [_rec(FB, 1700, "AdvLibLM", "LM_Matrix", author="AdvLibLM"),
                 _rec(FB, 1701, "AdvLibLM", "LM_Cause", author="AdvLibLM")]
        if a.lm == "used":
            inst[1700] = 1
            inst[1701] = 2
        gt["features"].add(f"lm_{a.lm}")
    recs += [_rec(OB, 1, "", "CYC_INT", None, ""), _rec(OB, 35, "", "", None, ""), _rec(OB, 100, "", "", None, ""),
             _rec(FC, 1, "", "", author="ES_MAP"), _rec("00012", 1, "", "", author="ES_MAP", MC5LEN=12000, LOCDATALEN=120)]
    dbn = 100
    for fb, n in sorted(inst.items()):
        for _ in range(n):
            recs.append(_rec(DB, dbn, ssb=fb_instance(fb)))
            dbn += 1
    if a.comm:
        sr = basis_v and BASIS[basis_v] or "DRIVER91"
        recs += [_rec(FB_MAIN, 209, "COMM", "SEND_R", author=sr, MC5LEN=3000),
                 _rec(FB, 209, "COMM", "SEND_R", author=sr, MC5CODE=SEND_R_IFACE),
                 _rec(FB_MAIN, 210, "COMM", "REC_R", author=sr, MC5LEN=3000),
                 _rec(FB, 210, "COMM", "REC_R", author=sr, MC5CODE=SEND_R_IFACE)]
        db = 900
        for c in a.comm:
            fbn = 209 if c.kind == "send_r" else 210
            recs.append(_rec(DB, db, "", "INSTANCE", MC5CODE=struct.pack(">HIBBh", c.id, c.r_id, 1, 0, 1),
                             ssb=bytes([0x0A, fbn & 255, fbn >> 8, 0, 5])))
            db += 1
    return recs, gt


def _cfg(a: AsSpec) -> bytes:
    mlfb, fw, cname, st_type, _, h = CPUS[a.cpu]
    lines = ['FILEVERSION "3.2"', f'STATION {st_type} , "{a.name}"', 'SUBNET INDUSTRIAL_ETHERNET , "Plant bus"',
             'RACK 0, "6ES7 400-2JA00-0AA0", "UR2"' if not st_type.startswith("S73") else 'RACK 0, "6ES7 390-1AE80-0AA0", "Rail"',
             f'RACK 0, SLOT 3, "{mlfb}" "{fw}", "{cname}"']
    if h:
        lines += [f'RACK 0, SLOT 3, SUBSLOT 1, SUBMODULE 1, "{HSYNC}", "H-Sync"',
                  f'RACK 0, SLOT 3, SUBSLOT 1, SUBMODULE 2, "{HSYNC}", "H-Sync"']
    if a.cpu.startswith(("h", "s4")):
        lines.append(f'RACK 0, SLOT 5, "{CP443[0]}" "{CP443[1]}", "{CP443[2]}"')
    lines += ["CPU_ATTRIBUTES", f'  CAPABLE_F_SAFETY "{1 if a.f_system else 0}"']
    for k, (m, mfw, n) in enumerate(a.modules):
        lines.append(f'IOSUBSYSTEM 100, IOADDRESS {5 + k}, "{m}"' + (f' "{mfw}"' if mfw else "") + f', "{n}"')
    if a.f_system and a.f_io_in_hw:
        lines.append(f'DPSUBSYSTEM 1, DPADDRESS 9, SLOT 4, "{F_DI[0]}", "{F_DI[2]}"')
    return ("\r\n".join(lines) + "\r\n").encode("latin1")


def _s7h(a: AsSpec) -> bytes:
    mlfb, fw, *_ = CPUS[a.cpu]
    out = b"\x00\x01S7H\x00"
    for m, f in [(mlfb, fw), CP443[:2]] + [(m, f) for m, f, _ in a.modules]:
        out += m.encode() + b"\x00" + (f.encode() + b"\x00" if f else b"\x02\x03")
    return out


def _write_hom(proj: Path, stations: list[dict], *, garbage: bool = False) -> None:
    """Bir STEP 7 projesinin hOmSave7 + hrs + CONN + YDBs dosyaları (blockmap ID zinciri + NetPro aynı nesnelerle).
    stations: [{"id", "name", "typ", "cpus": [cpu_id], "program": {"id", "folder"} | None, "s7h": bytes | None,
                "apps": [(kod, ad)], "conns": [Comm]}]"""
    hs = proj / "hOmSave7"
    objs: dict[str, list[dict]] = {}
    rels: dict[str, list[dict]] = {}

    def ho(d, i, typ, name, lvl, u=(0, 0)):
        objs.setdefault(d, []).append({"ID": i, "OBJTYP": typ, "UNITID": u[0], "UNITTYP": u[1], "NAME": name, "EXTOBJT": 0,
                                       "CEXTTYPE": "", "DPSUBSN": 0, "SUBSTATN": 0, "MODULN": 3 if lvl == 2 else 0,
                                       "SUBMODN": 0, "OBJLEVEL": lvl})

    def rel(d, s, st, rid, t, tt, tu=0):
        rels.setdefault(d, []).append({"SOBJID": s, "SOBJTYP": st, "RELID": rid, "TOBJID": t, "TOBJTYP": tt,
                                       "TUNITID": tu, "TUNITTYP": 0})

    lnk = b""
    res, ylnk, syml = [], [], []
    tables: list[tuple[str, list]] = []
    for st in stations:
        sid, typ = st["id"], st["typ"]
        ho("s7hstatx", sid, typ, st["name"], 5, u=(1326, 1122305))          # station -> proje nesnesi (gerçek şema)
        if st.get("s7h") is not None:
            _file(proj, f"hOmSave7/s7hstatx/{sid:x}.s7h", st["s7h"])
        rack = 100 + sid
        if typ == ST_PC:
            ho("s7hss30x", rack, 1315657, "PC", 3, u=(sid, typ))
            for ai, (code, name) in enumerate(st.get("apps", [])):
                ho("ccs7pcxx", 300 + sid * 10 + ai, code, name, 2, u=(rack, 1315657))
                if code == APP_WINCC and st.get("os_obj"):          # altında OS nesnesi: RELID 86 -> 17895425 (server / single kanıtı)
                    rel("ccs7pcxx", 300 + sid * 10 + ai, code, 86, 900 + sid, 17895425)
            continue
        ho("s7hss30x", rack, 1315656, "UR2", 3)
        rel("s7hss30x", rack, 1315656, 1315819, sid, typ)
        for k, cid in enumerate(st["cpus"]):
            ho("s7hk41ax", cid, 2366220, f"CPU {k + 1}", 2, u=(99, 99999))
            rel("s7hk41ax", cid, 2366220, 1315827, rack, 1315656)
            rel("s7hk41ax", cid, 2366220, 1, 0, 1314972, sid)
        progs = [st["program"]] if st.get("program") else []
        if st.get("program2"):                    # H station'ın ikinci CPU'sundaki (yalnız OB'li) S7 programı
            progs.append(st["program2"])
        for k, prog in enumerate(progs):
            cid = st["cpus"][min(k, len(st["cpus"]) - 1)]
            rel("s7hk41ax", cid, 2366220, 16, prog["id"], 2)
            off = len(lnk)
            r = b"\x00" * 16 + b"\x04\x20\x11\x00\x00" + b"\x00" * 7 + b"\x01\x60\x11\x00" + struct.pack("<H", prog["folder"])
            lnk += r.ljust(0x200, b"\x00")
            res.append({"ID": prog["id"], "NAME": f"S7 Program({prog['id']})", "RSRVD4_L": off})
            ylnk.append({"TOI": prog["id"], "SOI": prog["id"]})
            syml.append({"_ID": prog["id"], "_UNAME": "Symbols", "_DBPATH": str(prog["id"])})
        if st.get("conns"):
            tables.append((st["name"], list(st["conns"])))
            rel("s7hk41ax", st["cpus"][0], 2366220, 52, len(tables), 1331969)
    for d, rows in objs.items():
        (hs / d).mkdir(parents=True, exist_ok=True)
        write_dbf(hs / d / "HOBJECT1.DBF", HWT_HOBJECT, rows, memo=None)
    for d, rows in rels.items():
        write_dbf(hs / d / "HRELATI1.DBF", HW_HRELATI_FIELDS, rows, memo=None)
    if garbage:                                   # kesik / bozuk station listesi
        p = hs / "s7hstatx" / "HOBJECT1.DBF"
        p.write_bytes(p.read_bytes()[:200])
    if res:
        (proj / "hrs").mkdir(parents=True, exist_ok=True)
        write_dbf(proj / "hrs" / "S7RESOFF.DBF", [("ID", "N", 10), ("NAME", "C", 24), ("RSRVD4_L", "N", 10)], res)
        (proj / "hrs" / "linkhrs.lnk").write_bytes(lnk)
        (proj / "YDBs").mkdir(parents=True, exist_ok=True)
        write_dbf(proj / "YDBs" / "YLNKLIST.DBF", [("TOI", "N", 10), ("SOI", "N", 10)], ylnk)
        write_dbf(proj / "YDBs" / "SYMLISTS.DBF", [("_ID", "N", 10), ("_UNAME", "C", 24), ("_DBPATH", "C", 24)], syml)
    if tables:
        conn = proj / "CONN"
        conn.mkdir(parents=True, exist_ok=True)
        write_dbf(conn / "VERBTAB.DBF", NP_VERBTAB,
                  [{"ID": k, "TYPE": 1331969, "NAME": "Connections", "MAXVERB": 64, "ANZVERB": sum(1 for c in cs if c.netpro),
                    "ANZSTAT": 0, "LINKID": 512 * k} for k, (_, cs) in enumerate(tables, 1)], memo=None)
        for k, (_, cs) in enumerate(tables, 1):
            cs = [c for c in cs if c.netpro]
            d = conn / f"CO_{k}"
            d.mkdir(parents=True, exist_ok=True)
            write_dbf(d / "HOMOVERB.DBF", NP_HOMOVERB,
                      [{"ID": i, "TYPE": 1332289, "NAME": f"S7 connection_{i}", "ART": 0, "AUFBAU": 0, "MELDUNG": 0,
                        "LFDNR": 16 + i, "SDBNR": 700 + i, "EINSEITIG": 0, "VISIBLE": 1, "COMMENT": "",
                        "LOCALID": c.id, "LINKID": 512 * i} for i, c in enumerate(cs, 1)], memo=None)
            write_dbf(d / "HOMTABV4.DBF", NP_HOMTABV4,
                      [{"ID": i, "TYPE": 1332225, "UN_MODNAME": "", "UN_RACKNO": 0, "UN_SLOTNO": 3, "UN_TNADR": "",
                        "PC_VNAME": "", "PC_VFDNAME": ""} for i, c in enumerate(cs, 1)], memo=None)
            write_dbf(d / "HOMTABV5.DBF", NP_HOMTABV5,
                      [{"ID": i, "TYPE": 1332225, "REMPRJNAME": "", "REMSSNAME": c.partner, "REMSTATUTP": 0,
                        "REMSTATUID": 0, "PROJECTCOM": 0} for i, c in enumerate(cs, 1)], memo=None)


def _write_as_project(bk: Path, mp: str, proj_name: str, members: list[tuple[int, AsSpec]], spec: Spec,
                      exports: Path, gt: GroundTruth) -> None:
    proj = bk / mp / proj_name
    _file(proj, f"{proj_name}.s7p", b"s7p")
    stations = []
    for i, a in members:
        recs, g = _as_blocks(a, spec.version)
        folder = 0x10 + i
        d = proj / "ombstx" / "offline" / f"{folder:08X}"
        d.mkdir(parents=True, exist_ok=True)
        write_dbf(d / "SUBBLK.DBF", FIELDS, recs, memo="db4")
        if not a.with_dbt:
            (d / "SUBBLK.DBT").unlink()
        if "subblk_trunc" in spec.corrupt and i == 1:          # yalnız ilk AS'in SUBBLK.DBF'i kesik
            p = d / "SUBBLK.DBF"
            p.write_bytes(p.read_bytes()[:-400])
        syms = [{"_SKZ": r["BLOCKNAME"], "_OPIEC": f"FB {int(r['BLKNUMBER']):5d}", "_DATATYP": "", "_KOMMENTAR": ""}
                for r in recs if r["SUBBLKTYP"] == FB and r["BLOCKNAME"]]
        (proj / "YDBs" / str(40 + i)).mkdir(parents=True, exist_ok=True)      # _DBPATH = S7 program ID (YLNKLIST)
        write_dbf(proj / "YDBs" / str(40 + i) / "SYMLIST.DBF",
                  [("_SKZ", "C", 24), ("_OPIEC", "C", 12), ("_DATATYP", "C", 10), ("_KOMMENTAR", "C", 80)], syms, memo=None)
        if a.as_po:
            recs_m = []
            for k in range(1, a.as_po + 1):
                recs_m += [{"OBJTYPE": 17960961, "OBJID": i * 100000 + k, "PARTYPN": "FB1800"},
                           {"OBJTYPE": 17960962, "OBJID": i * 100000 + 50000 + k, "PAROI": i * 100000 + k,
                            "ATYPE": "alarm_8p"}]
            write_meldom(proj / "meldeom" if len(members) == 1 else proj / f"meldeom{i}", records=recs_m)
        mlfb, fw, _, _, typ, h = CPUS[a.cpu]
        if a.hw == "cfg":
            _file(exports, f"{a.name}.cfg", _cfg(a))
        stations.append({"id": 0x20 + i, "name": a.name, "typ": typ, "cpus": [500 + 2 * i] + ([501 + 2 * i] if h else []),
                         "program": {"id": 40 + i, "folder": folder}, "s7h": _s7h(a) if a.hw == "s7h" else None,
                         "conns": a.comm,
                         "program2": {"id": 60 + i, "folder": 0x80 + i} if a.ob_program and h else None})
        if a.ob_program and h:
            d2 = proj / "ombstx" / "offline" / f"{0x80 + i:08X}"
            d2.mkdir(parents=True, exist_ok=True)
            write_dbf(d2 / "SUBBLK.DBF", FIELDS, [_rec(OB, n, "", "", None, "") for n in (1, 35, 72, 80, 100)], memo="db4")
        # ground truth
        gt.as_names.append(a.name)
        if h:
            gt.h_stations.append(a.name)
        if a.hw in ("cfg", "s7h"):
            gt.cpus[a.name] = (mlfb, fw)
        else:
            gt.hw_unread.append(a.name)
        gt.as_po += a.as_po
        gt.custom_keys |= g["custom"]
        gt.sis_keys |= g["sis"]
        gt.custom_fb, gt.sis_fb = len(gt.custom_keys), len(gt.sis_keys)
        gt.integrators = sorted(set(gt.integrators) | g["integrators"])
        gt.unknown_authors = sorted(set(gt.unknown_authors) | g["unknown"])
        gt.apl_versions = sorted(set(gt.apl_versions) | g["apl"])
        gt.features = sorted(set(gt.features) | g["features"])
        if a.f_system and not a.f_io_in_hw and a.hw == "cfg":
            gt.f_io_missing = True
        if a.hw in ("cfg", "s7h"):
            for m in [mlfb] + [m for m, _, _ in a.modules]:
                if not _in_released(m) and m not in gt.not_released:
                    gt.not_released.append(m)
        for c in a.comm:
            key = ("no_conn" if not c.netpro else "unknown" if not c.partner else
                   "ok" if any(x.name == c.partner for _, x in members) or c.partner in _all_as(spec) else "conflict")
            gt.comm[key] = gt.comm.get(key, 0) + 1
    if spec.orphan_s7h:
        _file(proj, "hOmSave7/s7hstatx/7f.s7h", _s7h(AsSpec("DELETED", cpu="s414")))
    _write_hom(proj, stations, garbage="hobject_garbage" in spec.corrupt)


def _all_as(spec: Spec) -> set:
    return {a.name for a in spec.as_list}


_RELEASED: set | None = None


def _in_released(mlfb: str) -> bool:
    global _RELEASED
    if _RELEASED is None:
        p = Path(__file__).resolve().parent.parent / "pcs7_analyzer" / "data" / "released_modules_V10.0SP2.csv"
        with p.open(encoding="utf-8", newline="") as f:
            _RELEASED = {r["mlfb"].replace(" ", "").upper() for r in csv.DictReader(ln for ln in f if not ln.startswith("#"))}
    return mlfb.replace(" ", "").upper() in _RELEASED


# ---------------------------------------------------------------------------------------------------------------------
# OS (WinCC)
# ---------------------------------------------------------------------------------------------------------------------
STD_PICS = ["Overview.pdl", "Area_A.pdl", "@PG_MotL.pdl", "@PG_VlvL.pdl", "@PCS7TypicalsAPL.pdl"]


def _os(root: Path, rel: str, name: str, build: str, *, pics=STD_PICS, po=0, single=False, sfc=False, archive=False,
        cas=False, extra: dict | None = None, mtime: float = T0, pc="ESPC") -> None:
    _file(root, f"{rel}/{name}.mcp", b"\x00WinCC\x00V08.00.00.00\x00" + build.encode() + b"\x00", mtime)
    _file(root, f"{rel}/{name}.MDF", b"\x00" * 64, mtime)
    for p in pics:
        _file(root, f"{rel}/GraCS/{p}", f"pdl {p}".encode(), mtime)
    _file(root, f"{rel}/ScriptLib/Module1.bmo", b"vbs", mtime)
    _file(root, f"{rel}/ScriptAct/Global1.bac", b"vbs", mtime)
    _file(root, f"{rel}/{pc}/PAS/Action1.pas", b"c", mtime)
    if po:
        _file(root, f"{rel}/Info.LicCount", f"ProcessObjects: {po}\r\n".encode(), mtime)
    if single:
        _file(root, f"{rel}/winccom/SETTINGS.OM", b"[Properties]\r\nProjectType=1\r\n[SymbolicName]\r\nName=OS\r\n", mtime)
    if sfc:
        _file(root, f"{rel}/SfcRtBase/ChartLst", b"V701.CH_A.1500000000.CH_A.0.0.chart.0\r\n", mtime)
    if archive:
        for k in range(3):
            _file(root, f"{rel}/ArchiveManager/TagLogging/{name}_TLG_F_2023010{k + 1}0000.mdf", b"\x00" * 100, mtime)
            _file(root, f"{rel}/ArchiveManager/AlarmLogging/{name}_ALG_2023010{k + 1}0000.mdf", b"\x00" * 100, mtime)
    if cas:
        _file(root, f"{rel}/{name}_cas_data.pck", b"pck", mtime)
    for k, (data, mt) in (extra or {}).items():
        _file(root, f"{rel}/{k}", data, mt)


def _write_os(bk: Path, mp: str, spec: Spec, gt: GroundTruth) -> None:
    o = spec.os
    build = o.wincc_build or WINCC_BUILD.get(spec.version, "V07.05.01.00")
    n_es_os = 0
    if o.servers or o.singles:
        _file(bk, f"{mp}/OS_SRV/OS_SRV.s7p", b"s7p")
    wp = f"{mp}/OS_SRV/wincproj"
    for k in range(1, o.servers + 1):
        _os(bk, f"{wp}/OS_SRV{k}", f"OS_SRV{k}", build, po=o.os_po, sfc=o.sfc_visu and k == 1, archive=o.archive,
            cas=o.cas and k == 1, extra={"GraCS/Tank_1.pdl": (b"es", T0), "GraCS/Tank_2.pdl": (b"es v2", T0 + 5 * DAY)})
        n_es_os += 1
        if o.redundant:
            _os(bk, f"{wp}/OS_SRV{k}_StBy", f"OS_SRV{k}_StBy", build, pics=["Overview.pdl"])
            n_es_os += 1
    for k in range(1, o.singles + 1):
        _os(bk, f"{wp}/OS_SS{k}", f"OS_SS{k}", build, po=o.os_po, single=True, sfc=o.sfc_visu and k == 1 and not o.servers,
            archive=o.archive)
        n_es_os += 1
    if o.clients:
        _file(bk, f"{mp}/OS_CLT/OS_CLT.s7p", b"s7p")
        per = max(1, o.clients // max(1, o.client_groups))
        for k in range(1, o.clients + 1):
            g = min((k - 1) // per, o.client_groups - 1)
            pics = ["@PG_MotL.pdl", "@PG_VlvL.pdl"] + [f"Grp{g}_{j}.pdl" for j in range(g)]
            _os(bk, f"{mp}/OS_CLT/wincproj/OSC{k:02d}", f"OSC{k:02d}", build, pics=pics)
            n_es_os += 1
    for k in range(1, o.unknown_name + 1):
        _file(bk, f"{mp}/OS_CLT/OS_CLT.s7p", b"s7p")
        _os(bk, f"{mp}/OS_CLT/wincproj/OS_PLANT{k}", f"OS_PLANT{k}", build, pics=["@PG_MotL.pdl"])
        n_es_os += 1
    if o.cas:
        _file(bk, f"{mp}/CAS01/CAS01.s7p", b"s7p")
        gt.features = sorted(set(gt.features) | {"cas"})
    if o.archive:
        gt.features = sorted(set(gt.features) | {"archive"})
    if o.pc_copy and o.servers:
        extra = {"GraCS/Tank_1.pdl": (b"server'da degisti", T0 + 30 * DAY), "GraCS/Tank_2.pdl": (b"es", T0)}
        if o.pc_copy_diff:
            extra.update({"GraCS/Only_Server.pdl": (b"yalniz server", T0 + 30 * DAY),
                          "ScriptAct/Global_srv.bac": (b"yalniz server", T0 + 30 * DAY)})
        _os(bk, "PC_KOPYALARI/SRV1/wincproj/OS_SRV1", "OS_SRV1", build, po=o.os_po, extra=extra, pc="SRV1PC")
        gt.pc_copy = True
    gt.os_projects_es = n_es_os
    gt.client_groups = min(o.client_groups, o.clients) if o.clients else 0
    gt.os_po = o.os_po if (o.servers or o.singles) and o.os_po else 0


# ---------------------------------------------------------------------------------------------------------------------
# Ana üretici
# ---------------------------------------------------------------------------------------------------------------------
def _long_paths_ok() -> bool:
    """Windows'ta 260 karakterden uzun yol (LongPathsEnabled=1) açık mı; Windows dışı her zaman açık sayılır."""
    if os.name != "nt":
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
            return winreg.QueryValueEx(k, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


def build(root: Path, spec: Spec) -> tuple[Path, GroundTruth]:
    """root altında sentetik backup; (backup yolu, ground truth). Var olan klasör silinip yeniden yazılır."""
    root = Path(root)
    top = spec.name if not spec.odd_names else f"{spec.name} Müşteri Yedeği ŞĞÜİÖÇ"
    bk = root / top
    if bk.exists():
        shutil.rmtree(bk)
    bk.mkdir(parents=True)
    gt = GroundTruth(spec.name, spec.version, old_copy=spec.old_copy, wincc_only=spec.wincc_only)
    mp = f"MP_{spec.name}"[:24]
    if spec.odd_names:
        # 260 karakteri aşan yol yalnız uzun path desteği açık makinede (CI / Linux) üretilir; kapalı Windows'ta uzun klasör
        # adı atlanır (Türkçe karakter + boşluk kalır)
        mp = f"{mp}/Proje Dosyaları" + (f"/{'Çok_Uzun_Klasör_Adı_' * 6}" if _long_paths_ok() else "")
    if spec.wincc_only:
        o = spec.os
        build_ = o.wincc_build or WINCC_BUILD.get(spec.version, "V07.05.01.00")
        _os(bk, "OS_SRV1", "OS_SRV1", build_, po=o.os_po)
        gt.counts = {"server": 1}
        gt.os_po = o.os_po
        return bk, gt
    _file(bk, f"{mp}/{mp.rsplit('/', 1)[-1][:24]}.s7f", b"s7f")
    exports = bk / "HW_exports"
    if spec.multi_station_project:
        _write_as_project(bk, mp, "AS_PROJ", list(enumerate(spec.as_list, 1)), spec, exports, gt)
    else:
        for i, a in enumerate(spec.as_list, 1):
            _write_as_project(bk, mp, a.project or a.name, [(i, a)], spec, exports, gt)
    _write_os(bk, mp, spec, gt)
    # PC station'lar (ES / OS / PH) NetPro'da: OS_SRV projesinde (yoksa ayrı PCST projesi)
    pcs = []
    for k, pc in enumerate(spec.pcs, 1):
        pcs.append({"id": 0x400 + k, "name": pc.name, "typ": ST_PC, "apps": [_PC_APPS[a] for a in pc.apps], "os_obj": pc.os_obj})
    for k in range(1, 1 + (0 if spec.pcs else spec.es)):
        pcs.append({"id": 0x60 + k, "name": f"ES{k:02d}", "typ": ST_PC, "apps": [(APP_WINCC, "WinCC Appl.")]})
    o = spec.os
    for k in range(1, 1 + (0 if spec.pcs else o.servers)):
        pcs.append({"id": 0x70 + k, "name": f"OSSRV{k}", "typ": ST_PC, "apps": [(APP_WINCC, "WinCC Appl.")]})
        if o.redundant:
            pcs.append({"id": 0x78 + k, "name": f"OSSRV{k}B", "typ": ST_PC, "apps": [(APP_WINCC, "WinCC Appl. (stby)")]})
    for k in range(1, 1 + (0 if spec.pcs else o.clients)):
        pcs.append({"id": 0x100 + k, "name": f"OSCLT{k:02d}", "typ": ST_PC, "apps": [(0, "WinCC Appl. Client (Ref.)")]})
    for k in range(1, 1 + (0 if spec.pcs else o.singles)):
        pcs.append({"id": 0x200 + k, "name": f"OSSS{k}", "typ": ST_PC, "apps": [(APP_WINCC, "WinCC Appl.")]})
    for k in range(1, 1 + (0 if spec.pcs else spec.ph)):
        pcs.append({"id": 0x300 + k, "name": f"PH{k:02d}", "typ": ST_PC, "apps": [(APP_PH, "Process Historian")]})
    pc_proj = bk / mp / ("OS_SRV" if (o.servers or o.singles) else "PCST")
    if not (o.servers or o.singles):
        _file(pc_proj, "PCST.s7p", b"s7p")
    _write_hom(pc_proj, pcs)
    gt.counts = {"es": spec.es, "server": o.servers, "standby": o.servers if o.redundant else 0,
                 "client": o.clients + o.unknown_name, "single": o.singles, "ph": spec.ph}
    if spec.expect_counts:
        gt.counts = {"es": 0, "server": 0, "standby": 0, "client": 0, "single": 0, "ph": 0, **dict(spec.expect_counts)}
    gt.upgrade_packages = expected_upgrade(spec)
    if o.unknown_name:                         # rolü addan belirlenemeyen OS: client + teyit, client paket adedi boş (manuel)
        for k in ("V8", "V9"):
            if UPG[(k, "os_client")] in gt.upgrade_packages:
                gt.upgrade_packages[UPG[(k, "os_client")]] = None
    if spec.library:
        lib = bk / mp / "PLANT_LIB"
        _file(lib, "PLANT_LIB.s7l", b"s7l")
        recs, _ = _as_blocks(AsSpec("LIB", apl=spec.version, custom=(("BM", 3),)), spec.version)
        recs += [_rec(FB, 72, "DIAG", "OB_DIAG", author="DRIVER" + spec.version[1] + spec.version[3]),
                 _rec(FB, 74, "DIAG", "OR_M_16", author="DRIVER" + spec.version[1] + spec.version[3])]
        gt.features = sorted(set(gt.features) | {"masterdata"})
        write_dbf(_file(lib, "ombstx/offline/00000099/SUBBLK.DBF"), FIELDS, recs, memo="db4")
        _os(bk, f"{mp}/PLANT_LIB/wincproj/LIB_OS", "LIB_OS", WINCC_BUILD.get(spec.version, "V07.05.01.00"))
    if spec.old_copy and spec.as_list:
        a = spec.as_list[0]
        src = bk / mp / (a.project or a.name if not spec.multi_station_project else "AS_PROJ")
        dst = bk / "ESKI_YEDEK_2022" / mp.split("/")[0] / src.name
        shutil.copytree(src, dst)
        _touch_tree(dst, T0 - 400 * DAY)
    if "dbt_missing" in spec.corrupt:
        for p in (bk / mp).rglob("SUBBLK.DBT"):
            p.unlink()
            break
    if "cfg_garbage" in spec.corrupt:
        _file(exports, "BROKEN.cfg", b"\x00\xff" * 64 + b"STATION garbage")
    if "mcp_empty" in spec.corrupt:            # 0 byte .mcp'li client projesi (kesik kopya): rol addan, build okunamaz
        _file(bk, f"{mp}/OS_CLT/wincproj/OSC99/OSC99.mcp", b"")
        gt.counts["client"] += 1
        for k in ("V8", "V9"):
            if gt.upgrade_packages.get(UPG[(k, "os_client")]) is not None:
                gt.upgrade_packages[UPG[(k, "os_client")]] += 1
    if spec.nested_zip and len(spec.as_list) > 1:
        a = spec.as_list[-1]
        src = bk / mp / (a.project or a.name)
        if src.is_dir():
            inner = bk / mp / f"{src.name}.zip"
            with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(src.rglob("*")):
                    if p.is_file():
                        zf.write(p, (Path(src.name) / p.relative_to(src)).as_posix())
            shutil.rmtree(src)
    gt.as_names = sorted(gt.as_names)
    return bk, gt


def zip_backup(bk: Path, dest: Path | None = None) -> Path:
    """Müşterinin gönderdiği gibi: backup klasörü -> .zip (klasör adı zip içinde kök)."""
    dest = Path(dest) if dest else bk.with_name(bk.name + ".zip")
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(bk.rglob("*")):
            if p.is_file():
                zf.write(p, (Path(bk.name) / p.relative_to(bk)).as_posix())
    return dest


# ---------------------------------------------------------------------------------------------------------------------
# Beklenen upgrade paketleri (katalog ürün numaraları; tests/offer_scenarios.py kuralıyla aynı)
# ---------------------------------------------------------------------------------------------------------------------
UPG = {("V8", "es"): "6ES7651-5AX68-0YK5", ("V9", "es"): "6ES7651-5AX78-0YK5",
       ("V8", "os_server"): "6ES7652-5BX68-0YK0", ("V9", "os_server"): "6ES7652-5BX78-0YK0",
       ("V8", "os_single"): "6ES7652-5AX68-0YK0", ("V9", "os_single"): "6ES7652-5AX78-0YK0",
       ("V8", "os_client"): "6ES7652-5CX68-0YK5", ("V9", "os_client"): "6ES7652-5CX78-0YK5",
       ("V8", "ph"): "6ES7652-7AX58-2YK0", ("V9", "ph"): "6ES7652-7AX78-2YK0"}


def expected_upgrade(spec: Spec) -> dict:
    if spec.wincc_only:
        return {}
    o = spec.os
    cur = {"es": spec.es, "os_server": o.servers * (2 if o.redundant else 1), "os_single": o.singles, "os_client": o.clients,
           "ph": min(spec.ph, 1) if spec.ph == 1 else 0}
    if spec.expect_counts:                      # elle PC station yapısı: sayılar yapıdan (Spec.expect_counts), OsSpec'ten değil
        c = dict(spec.expect_counts)
        cur = {"es": c.get("es", 0), "os_server": c.get("server", 0) + c.get("standby", 0), "os_single": c.get("single", 0),
               "os_client": c.get("client", 0), "ph": min(c.get("ph", 0), 1)}
    out: dict = {}
    for st in {"V8": ["V8", "V9"], "V9": ["V9"]}.get(spec.version[:2], []):
        for k, n in cur.items():
            if n:
                out[UPG[(st, k)]] = out.get(UPG[(st, k)], 0) + n
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Senaryolar (anonim; gerçek projelerde görülen düzensizliklerin taklidi)
# ---------------------------------------------------------------------------------------------------------------------
BM, MANAR, UK = "BM", "MANAR", "UK"
C = Comm

SCENARIOS: tuple[Spec, ...] = (
    Spec("M01_cok_as_karma", "V9.1", note="2 H çift + tek CPU 410-5H (S7-400 station) + S7-300 + ET 200S CPU; AS-AS tutarlı",
         as_list=(AsSpec("AS01", "h410", custom=((BM, 3),), as_po=40, comm=(C("send_r", 1, 1, "AS02"),)),
                  AsSpec("AS02", "h414", comm=(C("rec_r", 1, 1, "AS01"),)),
                  AsSpec("AS03", "s410"), AsSpec("AS04", "s300", apl="", custom=((UK, 2),)),
                  AsSpec("AS05", "et200s", apl="", basis="V9.1")),
         os=OsSpec(servers=1, redundant=True, clients=3, os_po=40), es=1),
    Spec("M02_red_srv_20_client", "V8.2", note="redundant server + standby + 20 client (3 içerik grubu) + SFC Visu",
         as_list=(AsSpec("AS01", "h410", apl="V8.2", sfc_fb300=12, as_po=300),
                  AsSpec("AS02", "h410", apl="V8.2", as_po=200)),
         os=OsSpec(servers=1, redundant=True, clients=20, client_groups=3, os_po=500, sfc_visu=True), es=2),
    Spec("M03_ph_arsiv_cas", "V8.1", note="PH + archive segmentleri + CAS .PCK / CAS projesi",
         as_list=(AsSpec("AS01", "h414", apl="V8.1"),),
         os=OsSpec(servers=1, redundant=True, clients=2, archive=True, cas=True), es=1, ph=1),
    Spec("M04_karisik_library", "V8.1", note="V7.1 library + APL V8.1/V9.1 karışık + V10 kodlu (AdvLb100 / DRIVR100) block",
         as_list=(AsSpec("AS01", "h410", apl="V8.1", apl_extra=("V9.1", "V10.0"), basis="V10.0", v71=2),
                  AsSpec("AS02", "s414", apl="V8.1", v71=1)),
         os=OsSpec(singles=1), es=1),
    Spec("M05_fsys_modbus_sfc_lm", "V9.0", note="F-System (F-I/O export'ta yok) + Modbus + SFC + Logic Matrix kurulu, kullanılmıyor",
         as_list=(AsSpec("AS01", "h410", apl="V9.0", f_system=True, sis=2, modbus=True, sfc_fb300=4, lm="unused"),
                  AsSpec("AS02", "h410", apl="V9.0", lm="used")),
         os=OsSpec(servers=1, clients=2), es=1),
    Spec("M06_integrator_karmasi", "V9.1", note="3 integratör + şifreli + header'sız + tanınmayan author",
         as_list=(AsSpec("AS01", "h410", custom=((BM, 4), (MANAR, 2)), custom_protected=1, unknown=2, unknown_protected=2,
                         headerless=2),
                  AsSpec("AS02", "h410", custom=((UK, 3),), headerless=1)),
         os=OsSpec(servers=1, clients=1), es=1),
    Spec("M07_as_as_haberlesme", "V9.1", note="SEND_R / REC_R: tutarlı + ID başka partnere (çakışma) + partner adsız + NetPro'da yok",
         as_list=(AsSpec("AS01", "h410", comm=(C("send_r", 1, 1, "AS02"), C("send_r", 2, 2, "OSPC9"), C("send_r", 3, 3, ""),
                                                C("send_r", 4, 4, "AS02", netpro=False))),
                  AsSpec("AS02", "h410", comm=(C("rec_r", 1, 1, "AS01"),))),
         os=OsSpec(servers=1, clients=1), es=1),
    Spec("M08_hw_eksik_orphan", "V9.1", note="bir station'ın HW'si okunamaz (yalnız HOBJECT1) + orphan .s7h + .s7h'li station",
         as_list=(AsSpec("AS01", "h410"), AsSpec("AS02", "h410", hw="none"), AsSpec("AS03", "s414", hw="s7h")),
         os=OsSpec(singles=2), es=1, orphan_s7h=True),
    Spec("M09_iki_tarihli_kopya", "V9.0", note="aynı AS projesinin eski tarihli kopyası + library (.s7l) projesi",
         as_list=(AsSpec("AS01", "h410", apl="V9.0", custom=((BM, 2),)),),
         os=OsSpec(servers=1, clients=2), es=1, old_copy=True, library=True),
    Spec("M10_wincc_only", "V9.1", note="yalnız WinCC proje klasörü (Duplicator / OS PC'den)", wincc_only=True,
         os=OsSpec(servers=1, os_po=800)),
    Spec("M11_kismi_bozuk", "V8.2", note="kesik SUBBLK.DBF + DBT yok + bozuk .cfg + boş .mcp",
         as_list=(AsSpec("AS01", "h410", apl="V8.2", custom=((BM, 2),)), AsSpec("AS02", "h410", apl="V8.2")),
         os=OsSpec(servers=1, clients=2, unknown_name=1), es=1,
         corrupt=("subblk_trunc", "dbt_missing", "cfg_garbage", "mcp_empty")),
    Spec("M12_tuhaf_yollar", "V9.1", note="Türkçe karakterli / boşluklu / uzun yol + iç içe zip'li AS projesi",
         as_list=(AsSpec("AS01", "h410", custom=((BM, 1),)), AsSpec("AS02", "h410", custom=((BM, 1),))),
         os=OsSpec(servers=1, clients=1), es=1, odd_names=True, nested_zip=True),
    Spec("M13_es_srv_farki", "V9.1", note="ES OS ↔ server PC kopyası: yeni / eski mtime, yalnız birinde picture / script",
         as_list=(AsSpec("AS01", "h410"),),
         os=OsSpec(servers=1, redundant=True, clients=4, client_groups=2, pc_copy=True, os_po=1200), es=1),
    Spec("M14_cok_istasyon_tek_proje", "V8.2", note="tüm AS'ler tek STEP 7 projesinde + CFU PA (V10'da düştü) + IM 351",
         as_list=(AsSpec("AS01", "h410", apl="V8.2", modules=(CFU_PA,)), AsSpec("AS02", "h410", apl="V8.2", modules=(IM351,)),
                  AsSpec("AS03", "s414", apl="V8.2")),
         os=OsSpec(servers=2, redundant=True, clients=6), es=2, multi_station_project=True),
    Spec("M15_h_ob_programi", "V9.1", note="H station'ın ikinci CPU'sunda yalnız OB'li ikinci S7 programı (AS sayılmaz)",
         as_list=(AsSpec("AS01", "h410", ob_program=True, custom=((BM, 1),)), AsSpec("AS02", "h414", ob_program=True)),
         os=OsSpec(servers=1, redundant=True, clients=2), es=1),
    Spec("M16_yalniz_es", "V9.0", note="OS projesi yok, yalnız ES PC station (AS engineering backup'ı)",
         as_list=(AsSpec("AS01", "s414", apl="V9.0"),), os=OsSpec(), es=1),
    Spec("M17_eski_v71_single_arsiv", "V7.1", note="PCS 7 V7.1 proje: single station + archive; upgrade paketi zinciri yok",
         as_list=(AsSpec("AS01", "h414", apl="V7.1", v71=2),), os=OsSpec(singles=1, archive=True), es=1),
    Spec("M18_buyuk_os", "V9.1", note="2 redundant server çifti + 24 client (4 grup) + 2 ES + PH + master data library",
         as_list=(AsSpec("AS01", "h410", as_po=900), AsSpec("AS02", "h410", as_po=700), AsSpec("AS03", "h410")),
         os=OsSpec(servers=2, redundant=True, clients=24, client_groups=4, os_po=1600), es=2, ph=1, library=True),
    # --- PC station yapıları (gerçek projelerde görülen düzensizliklerin sentetik taklidi; adlar uydurma) ---
    Spec("S19_os_nesneli_server_9ref", "V9.1", es=0, ph=1,
         note="OS nesneli server ('ENG' adlı 'WinCC Appl.' + OS nesnesi: ad ES gibi, server) + ES ('WinCC Appl.', OS nesnesi yok) + 9 Ref. single + PH",
         as_list=(AsSpec("AS01", "h410"),), os=OsSpec(singles=1, os_po=150),
         pcs=(PcSpec("ENG_PCA", ("appl",), os_obj=True), PcSpec("ES_PCB", ("appl",)),
              *(PcSpec(f"PCC{i:02d}", ("ref",)) for i in range(1, 10)), PcSpec("PCPH", ("ph",))),
         expect_counts=(("es", 1), ("server", 1), ("single", 9), ("ph", 1))),
    Spec("S20_iki_server_pc_biri_nesnesiz", "V9.1", es=0,
         note="iki 'WinCC Appl.' PC'si (ad ES değil): biri OS nesneli, biri OS nesnesiz; ikisi de server tarafı, ES NetPro'da yok (varsayılan 1)",
         as_list=(AsSpec("AS01", "h410"),), os=OsSpec(servers=1, os_po=200),
         pcs=(PcSpec("PCA", ("appl",), os_obj=True), PcSpec("PCB", ("appl",))),
         expect_counts=(("es", 1), ("server", 2))),
    Spec("S22_es_uzerinde_os", "V9.1", es=0,
         note="ES üzerinde çalışan OS: ES adlı PC altında OS nesnesi, başka ES PC yok; mevcut kural server sayar (ES varsayılan 1). "
              "Karar verildi: OS nesnesi olan PC server",
         as_list=(AsSpec("AS01", "h410"),), os=OsSpec(servers=1, os_po=200),
         pcs=(PcSpec("ES_PCA", ("appl",), os_obj=True),),
         expect_counts=(("es", 1), ("server", 1))),
)


# ---------------------------------------------------------------------------------------------------------------------
# Çıktı ↔ ground truth
# ---------------------------------------------------------------------------------------------------------------------
_COMM_KIND = {"tutarlı": "ok", "ID NetPro'da başka partnere gidiyor": "conflict",
              "ID'nin NetPro bağlantısında partner adı yok": "unknown", "ID NetPro'da yok": "no_conn"}
_FEATURE_CHECK = {"modbus": "LIB_MODBUS_TCP", "sfc": "LIB_SFC", "lm_used": "LIB_LOGIC_MATRIX", "lm_unused": "LIB_LOGIC_MATRIX",
                  "v71": "LIB_PCS7_V71", "cas": "CAS_PH", "f_system": "LIB_F_SYSTEM", "archive": "ARCHIVES",
                  "masterdata": "LIB_MASTERDATA_DELETE"}


def read_outputs(out: Path) -> dict:
    """Çıktı klasöründen karşılaştırmada kullanılan değerler (yalnız çıktı dosyaları okunur)."""
    import io
    import json
    import re
    from types import SimpleNamespace as N

    from pcs7_analyzer.offer.xlsxread import read_xlsx
    from pcs7_analyzer.readiness import STATION_KEYS, is_h_station
    out = Path(out)
    rep = json.loads((out / "rapor.json").read_text(encoding="utf-8"))
    inv = json.loads((out / "envanter_ozet.json").read_text(encoding="utf-8")) if (out / "envanter_ozet.json").exists() else {}
    fnd = json.loads((out / "findings.json").read_text(encoding="utf-8")) if (out / "findings.json").exists() else []
    state = {(r[0], r[1]): r[2] for r in inv.get("current_state") or [] if len(r) >= 3}
    counts = {}
    txt = state.get(("Genel", "İstasyon sayıları"), "")
    for key, label in STATION_KEYS:
        m = re.search(rf"(?:^|· ){re.escape(label)} (\d+)", txt)
        counts[key] = int(m.group(1)) if m else 0
    st = [s for s in rep.get("stations") or [] if (s.get("as_kind") or "proses") == "proses"]
    stations = {s["name"]: s for s in st}
    h = sorted(n for n, s in stations.items()
               if is_h_station(N(h_sync=s.get("h_sync", 0), station_text=s.get("station_text", ""), kind=s.get("kind", ""),
                                 cpus=[tuple(c) for c in s.get("cpus") or []])))
    offer = {}
    p = out / "teklif_proje.csv"
    if p.exists():
        rows = list(csv.reader(io.StringIO(p.read_text(encoding="utf-8-sig")), delimiter=";"))
        hdr = next((i for i, r in enumerate(rows) if r and r[0] == "Position"), None)
        for r in rows[(hdr or 0) + 1:]:
            if len(r) > 4 and r[3]:
                offer[r[3].replace(" ", "")] = int(r[4]) if r[4].strip().isdigit() else None
    eng = []
    if (out / "teklif_taslak.xlsx").exists():
        eng = [" ".join(c for c in r if c) for r in read_xlsx(out / "teklif_taslak.xlsx").get("Mühendislik", [])]

    def num(pat):
        for line in eng:
            m = re.search(pat, line)
            if m:
                return int(m.group(1))
        return 0
    apl = state.get(("Library", "APL"), "")
    return {"rep": rep, "state": state, "counts": counts, "stations": stations, "h": h, "findings": fnd,
            "check_ids": sorted({f.get("check_id") for f in fnd}), "offer": offer, "eng": eng,
            "custom_fb": num(r"custom FB (\d+)"), "sis_fb": num(r"SIS FB (\d+)"),
            "apl_versions": sorted(set(re.findall(r"(V\d+\.\d+): \d+ block", apl))),
            "comm": {k: sum(1 for m in rep.get("comm_matches") or [] if _COMM_KIND.get(m.get("status")) == k)
                     for k in ("ok", "conflict", "unknown", "no_conn")},
            "po": rep.get("po") or {}}


def check_outputs(out: Path, gt: GroundTruth) -> list[str]:
    """Ground truth'tan sapmalar ('alan: beklenen ↔ araç'); boş liste = tutarlı."""
    o = read_outputs(out)
    bad = []

    def eq(name, exp, got):
        if exp != got:
            bad.append(f"{name}: beklenen {exp} ↔ araç {got}")
    if gt.wincc_only:
        eq("OS PO", gt.os_po or None, o["po"].get("os_po"))
        return bad
    eq("AS listesi", gt.as_names, sorted(o["stations"]))
    eq("H station", sorted(gt.h_stations), o["h"])
    for n, (mlfb, fw) in gt.cpus.items():
        s = o["stations"].get(n)
        got = tuple((s or {}).get("cpus", [["", ""]])[0][:2]) if s and s.get("cpus") else None
        eq(f"CPU {n}", (mlfb, fw), got)
    eq("HW okunamayan", sorted(gt.hw_unread), sorted(n for n, s in o["stations"].items() if s.get("kind") == "hobject"))
    for k, v in gt.counts.items():
        eq(f"istasyon {k}", v, o["counts"].get(k, 0))
    eq("AS RT PO", gt.as_po or None, o["po"].get("as_po_meldom"))
    eq("OS PO", gt.os_po or None, o["po"].get("os_po"))
    eq("custom FB", gt.custom_fb, o["custom_fb"])
    eq("SIS FB", gt.sis_fb, o["sis_fb"])
    eq("APL sürümleri", gt.apl_versions, o["apl_versions"])
    rel_txt = " ".join(f.get("detail", "") for f in o["findings"] if str(f.get("check_id", "")).startswith("HW_RELEASED"))
    for m in gt.not_released:
        if m not in rel_txt:
            bad.append(f"Released'ta yok: {m} bulguda yok")
    for k in ("ok", "conflict", "unknown", "no_conn"):
        eq(f"haberleşme {k}", gt.comm.get(k, 0), o["comm"][k])
    if gt.comm.get("conflict") and "COMM_ID_CONFLICT" not in o["check_ids"]:
        bad.append("COMM_ID_CONFLICT bulgusu yok")
    for feat in gt.features:
        cid = _FEATURE_CHECK.get(feat)
        if cid and cid not in o["check_ids"]:
            bad.append(f"{feat}: {cid} bulgusu yok")
    if gt.f_io_missing and "HW_F_EXPORT_MISSING" not in o["check_ids"]:
        bad.append("F-I/O export'ta yok: HW_F_EXPORT_MISSING bulgusu yok")
    for m, q in gt.upgrade_packages.items():
        eq(f"upgrade paketi {m}", q, o["offer"].get(m, "yok"))
    for m in o["offer"]:
        if m in UPG.values() and m not in gt.upgrade_packages:
            bad.append(f"fazla upgrade paketi {m} ({o['offer'][m]})")
    return bad


def by_name(name: str) -> Spec:
    for s in SCENARIOS:
        if s.name == name or s.name.split("_", 1)[0] == name:
            return s
    raise KeyError(name)


def catalog_md() -> str:
    L = ["| Senaryo | Sürüm | AS | OS | Neyi sınıyor |", "|---|---|---|---|---|"]
    for s in SCENARIOS:
        o = s.os
        osd = "WinCC-only" if s.wincc_only else " · ".join(x for x in (
            f"server {o.servers}" + (" (red.)" if o.redundant else "") if o.servers else "",
            f"single {o.singles}" if o.singles else "", f"client {o.clients}" if o.clients else "",
            f"ES {s.es}", f"PH {s.ph}" if s.ph else "") if x)
        L.append(f"| {s.name} | {s.version} | {len(s.as_list)} ({', '.join(a.cpu for a in s.as_list)}) | {osd} | {s.note} |")
    return "\n".join(L) + "\n"


__all__ = ["AsSpec", "Comm", "GroundTruth", "OsSpec", "PcSpec", "SCENARIOS", "Spec", "build", "by_name", "catalog_md",
           "expected_upgrade", "replace", "zip_backup"]
