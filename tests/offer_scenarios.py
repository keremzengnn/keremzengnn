"""Teklif senaryo harness'i: SENTETİK backup üreticisi + müşteri isteri varyantları + KURALLA tanımlı beklenen teklif.

Müşteri verisi yok: proje / station / PC adları genel (MP_SCN, AS01, OS_SRV1, OSC01 ...). Beklenen kalemler kodu
taklit etmez; teklif pratiğinden çıkarılan GENEL kurallarla (docs/FAZ2_IYILESTIRME_PLANI.md 'İlerleme (2026-12-13)') ve
Siemens katalog ürün numaralarıyla (online teslim) yazılır:

- Upgrade modu (varsayılan, form yok): kaynak sürüm -> kademeler (V8.x: V8.x→V9.1 + V9.x→V10.0; V9.x: V9.x→V10.0;
  V7.1: paket yok). Her kademede ES adedi kadar Engineering, server + standby adedi kadar OS Server, single adedi kadar
  OS Single Station, client adedi kadar OS Client/SFC Visu upgrade paketi; Process Historian PC'si varsa PH/IS upgrade
  paketi (V8.x kademesinde katalogdaki V8.x→V9.0 paketi). Redundant çift için ayrı Server Redundancy lisansı YOK.
- Tam lisans modu (ister: lisans_modu = tam): ES Single Station (veya ister: AS/OS Engineering), redundant çift başına
  Server Redundancy, kalan server OS Server, Single, Client tam lisansı; PH varsa PH Basic Package.
- Hedef konfigürasyon (ister: os_mimarisi = değişecek): upgrade paketi min(mevcut, hedef); artan istasyon tam lisans.
- Donanım: halefi olmayan modül MLFB'siz satır (ölçüme girmez); saha arayüzü / ağ bileşeni halefi ürün listesine girmez.

`evaluate()` -> senaryo başına kapsama / adet / fazla + fark sınıfları (kural yok / adet yanlış / fazla / veri yok).
"""
from __future__ import annotations

import csv
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from pcs7_analyzer._dbfwriter import (NP_OBJ_PCSTATION, SUBBLK_FIELDS, block, fb_instance, write_dbf, write_meldom,
                                      write_netpro_project)

MELDOM_INST, MELDOM_MSG = 17960961, 17960962       # MELDOM.DBF OBJTYPE: instance / mesaj

FB, FC = "00004", "00005"
T0 = time.mktime((2024, 3, 1, 12, 0, 0, 0, 0, -1))
APL_AUTHOR = {"V7.1": "AdvLib71", "V8.0": "AdvLib80", "V8.1": "AdvLib81", "V8.2": "AdvLib82", "V9.0": "AdvLib90",
              "V9.1": "AdvLib91"}
BASIS_AUTHOR = {"V7.1": "DRIVER71", "V8.0": "DRIVER80", "V8.1": "DRIVER81", "V8.2": "DRIVER82", "V9.0": "DRIVER90",
                "V9.1": "DRIVER91"}
CPU_H = ("6ES7 410-5HX08-0AB0", "V8.2", "CPU 410-5H")            # Released Modules V10.0 SP2 listesinde
CPU_S = ("6ES7 414-3EM07-0AB0", "V7.0", "CPU 414-3 PN/DP")       # Released Modules V10.0 SP2 listesinde
CFU_PA = "6ES7 655-5PX11-0XX0"                                   # listede yok; aynı ürünün başka varyantı listede (halef)


@dataclass(frozen=True)
class Shape:
    """Sentetik proje şekli."""
    name: str
    version: str                    # V7.1 / V8.0 / V8.1 / V9.0 / V9.1 (APL + Basis author'ından)
    n_as: int = 1
    h: bool = True
    servers: int = 0                # server PC (standby hariç)
    redundant: bool = False         # her server için bir standby (OS_SRVn_StBy)
    clients: int = 0
    singles: int = 0
    es: int = 1
    ph: bool = False
    f_system: bool = False
    custom: int = 0                 # integratör (BM) FB sayısı
    sis: int = 0                    # Siemens dışı F-System FB sayısı (SIS FB)
    cfu: bool = False               # saha arayüzü (CFU PA) listede yok, halefi Released'ta aynı ürün
    others: int = 0                 # header'sız + tanınmayan author'lu FB çifti sayısı (custom FB sayısına GİRMEZ)
    as_po: int = 0                  # AS RT PO (MELDOM mesajlı instance; AS01 projesinde)
    os_po: int = 0                  # OS PO (Info.LicCount; her server / single OS projesinde)
    archive: int = 0                # OS archive tag (Info.LicCount ArchiveTags; her server / single OS projesinde)
    sfc_os: bool = False            # SfcRtBase/ChartLst dolu (ilk server / single OS projesinde)
    sfc_fb300: int = 0              # AS01'de SFC instance (FB300) sayısı


@dataclass
class Variant:
    """Müşteri isteri varyantı: ister formu cevapları (boş = formsuz)."""
    name: str
    answers: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------------------------------------------------
# Senaryolar (en az 12 şekil; her biri formsuz + 2-3 ister varyantı)
# ---------------------------------------------------------------------------------------------------------------------
SHAPES: tuple[Shape, ...] = (
    Shape("S01_tek_as_single_v81", "V8.1", singles=1),
    Shape("S02_tek_as_2single_v82_sis", "V8.2", singles=2, f_system=True, sis=2, custom=1),
    Shape("S03_red_srv_client_v91", "V9.1", n_as=2, servers=1, redundant=True, clients=4, as_po=932, os_po=931,
          sfc_os=True),
    Shape("S04_red_srv_client_ph_v81", "V8.1", n_as=3, servers=1, redundant=True, clients=8, ph=True, as_po=2150, os_po=1900),
    Shape("S05_srv_client_tekcpu_v90", "V9.0", n_as=1, h=False, servers=1, clients=2),
    Shape("S06_v71_single", "V7.1", singles=1, h=False),
    Shape("S07_v80_srv_client", "V8.0", servers=1, clients=3, custom=4),
    Shape("S08_cok_as_cok_es_v91", "V9.1", n_as=4, servers=2, redundant=True, clients=10, es=2),
    Shape("S09_single_ph_v90", "V9.0", singles=1, ph=True, as_po=541, os_po=541),
    Shape("S10_f_system_custom_v81", "V8.1", n_as=2, servers=1, redundant=True, clients=2, f_system=True, sis=3, custom=5,
          others=1),
    Shape("S11_cfu_halef_v91", "V9.1", servers=1, clients=1, cfu=True),
    Shape("S12_buyuk_h_v82", "V8.2", n_as=5, servers=1, redundant=True, clients=14, sfc_fb300=66),
    Shape("S13_iki_es_single_v81", "V8.1", singles=3, es=2, as_po=380, os_po=60),
    Shape("S14_srv_tek_v91_tekcpu", "V9.1", h=False, servers=1),
    Shape("S15_archive_single_v91", "V9.1", singles=2, as_po=541, os_po=541, archive=2596),
)

UPGRADE_ONLY = Variant("formsuz")


def variants(s: Shape) -> list[Variant]:
    out = [UPGRADE_ONLY, Variant("tam_lisans", {"lisans_modu": "tam"})]
    if s.singles and not s.servers:     # single -> server / client mimarisi (sık görülen hedef değişimi)
        out.append(Variant("hedef_srv_client", {"os_mimarisi": "değişecek", "hedef_os_single_adet": 0,
                                                "hedef_os_server_adet": 2, "hedef_server_redundant": True,
                                                "hedef_os_client_adet": 2}))
    if s.clients:
        out.append(Variant("hedef_client_artis", {"os_mimarisi": "değişecek", "hedef_os_client_adet": s.clients + 2}))
        out.append(Variant("hedef_client_azalis", {"os_mimarisi": "değişecek", "hedef_os_client_adet": max(s.clients - 1, 0)}))
    out.append(Variant("opsiyon_web_pc", {"web_server": True, "pc_yenileme": True}))
    if s.redundant or s.ph:
        out.append(Variant("tam_asos", {"lisans_modu": "tam", "es_lisans_tipi": "AS/OS Engineering"}))
    if s.singles or s.ph:
        out.append(Variant("opsiyon_ph_ms", {"ph_is": True, "maintenance_station": True}))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Sentetik backup
# ---------------------------------------------------------------------------------------------------------------------
def _file(root: Path, rel: str, data: bytes = b"x") -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    os.utime(p, (T0, T0))
    return p


def _cfg(station: str, h: bool, cfu: bool) -> bytes:
    mlfb, fw, name = CPU_H if h else CPU_S
    lines = ['FILEVERSION "3.2"', f'STATION {"S7400H" if h else "S7400"} , "{station}"',
             'SUBNET INDUSTRIAL_ETHERNET , "Plant bus"', 'RACK 0, "6ES7 400-2JA00-0AA0", "UR2"',
             f'RACK 0, SLOT 3, "{mlfb}" "{fw}", "{name}"']
    if cfu:
        lines.append(f'IOSUBSYSTEM 100, IOADDRESS 5, "{CFU_PA}" "V1.0", "CFU PA"')
    return ("\r\n".join(lines) + "\r\n").encode("latin1")


def _as(root: Path, mp: str, i: int, s: Shape) -> None:
    apl, basis = APL_AUTHOR[s.version], BASIS_AUTHOR[s.version]
    recs = [block(FB, 1800 + k, "APL", n, 0x10, apl) for k, n in enumerate(("MonAnL", "MotL", "VlvL", "PIDConL"))]
    recs += [block(FC, 275 + k, "CONVERT", n, 0x10, basis) for k, n in enumerate(("CH_AI", "CH_DI"))]
    recs += [block(FB, 2000 + k, "CTRL", f"USR_CTRL{k}", 0x10, "BM") for k in range(s.custom)]
    recs += [block(FB, 3000 + k, "SAFE", f"F_USR{k}", 0x10, "ZZSAFE") for k in range(s.sis)]
    if s.f_system:
        recs.append(block(FC, 300, "F_LIB", "F_CTRL", 0x13, "F_SAFE13"))
    for k in range(s.others):     # header'sız + tanınmayan author'lu (şifresiz): custom FB sayısına girmez
        recs += [block(FB, 4000 + 2 * k, "", "", None, ""), block(FB, 4001 + 2 * k, "XCTL", f"XCTRL{k}", 0x10, "ZZOTHER")]
    dbn = 100
    if s.sfc_fb300 and i == 1:
        recs.append(block(FB, 300, "SFC", "SFC_FB", 0x71, "ES_SFC"))
        for _ in range(s.sfc_fb300):
            recs.append(block("00010", dbn, "", "", ssb=fb_instance(300)))
            dbn += 1
    for fb in [1800, 1801, 1802] + [2000 + k for k in range(s.custom)]:
        for _ in range(2):
            recs.append(block("00010", dbn, "", "", ssb=fb_instance(fb)))
            dbn += 1
    d = f"{mp}/AS{i:02d}/ombstx/offline/{i:08X}"
    write_dbf(_file(root, f"{d}/SUBBLK.DBF"), SUBBLK_FIELDS, recs, memo="db4")
    _file(root, f"{mp}/AS{i:02d}/AS{i:02d}.s7p", b"s7p")
    _file(root, f"exports/AS{i:02d}.cfg", _cfg(f"AS{i:02d}", s.h, s.cfu and i == 1))
    if s.as_po and i == 1:           # AS RT PO: MELDOM mesajlı (driver olmayan) instance sayısı
        recs_m = []
        for k in range(1, s.as_po + 1):
            recs_m += [{"OBJTYPE": MELDOM_INST, "OBJID": k, "PARTYPN": "FB1800"},
                       {"OBJTYPE": MELDOM_MSG, "OBJID": 100000 + k, "PAROI": k, "ATYPE": "alarm_8p"}]
        write_meldom(root / mp / f"AS{i:02d}" / "meldeom", records=recs_m)


def _os(root: Path, rel: str, name: str, single: bool = False, po: int = 0, sfc: bool = False, archive: int = 0) -> None:
    _file(root, f"{rel}/{name}.mcp", b"\x00WinCC\x00V08.00.00.00\x00")
    if sfc:                          # SFC görselleştirme verisi (yalnız server / single projesinde olur)
        _file(root, f"{rel}/SfcRtBase/ChartLst", b"V701.CH_A.1500000000.CH_A.0.0.chart.0\r\n")
    _file(root, f"{rel}/GraCS/Overview.pdl", b"pdl")
    if po or archive:                # OS PO / archive tag: WinCC Info.LicCount (OS projesi başına)
        txt = (f"ProcessObjects: {po}\r\n" if po else "") + (f"ArchiveTags: {archive}\r\n" if archive else "")
        _file(root, f"{rel}/Info.LicCount", txt.encode())
    if single:
        _file(root, f"{rel}/winccom/SETTINGS.OM", b"[Properties]\r\nProjectType=1\r\n[SymbolicName]\r\nName=OS\r\n")


def build(root: Path, s: Shape) -> Path:
    """root altında sentetik backup klasörü; backup kökünü döndürür."""
    bk = Path(root) / s.name
    mp = "MP_SCN"
    _file(bk, f"{mp}/{mp}.s7f", b"s7f")
    for i in range(1, s.n_as + 1):
        _as(bk, mp, i, s)
    _file(bk, f"{mp}/OS/OS.s7p", b"s7p")
    wp = f"{mp}/OS/wincproj"
    for k in range(1, s.servers + 1):
        _os(bk, f"{wp}/OS_SRV{k}", f"OS_SRV{k}", po=s.os_po, sfc=s.sfc_os and k == 1, archive=s.archive)
        if s.redundant:
            _os(bk, f"{wp}/OS_SRV{k}_StBy", f"OS_SRV{k}_StBy")
    for k in range(1, s.clients + 1):            # client başına bir OS projesi (rol addan: OSCnn)
        _os(bk, f"{wp}/OSC{k:02d}", f"OSC{k:02d}")
    for k in range(1, s.singles + 1):
        _os(bk, f"{wp}/OS_SS{k}", f"OS_SS{k}", single=True, po=s.os_po, sfc=s.sfc_os and k == 1 and not s.servers,
            archive=s.archive)
    pcs = [{"name": f"ES{k:02d}", "type": NP_OBJ_PCSTATION, "apps": [17895435]} for k in range(1, s.es + 1)]
    if s.ph:
        pcs.append({"name": "PH01", "type": NP_OBJ_PCSTATION, "apps": [17895449]})
    if s.es > 1 or s.ph:                         # PC station kanıtı (HW Config): ES / Process Historian
        write_netpro_project(bk / mp / "PCST", pcs, project_name="PCST")
    return bk


def analyze(bk: Path):
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.source import open_source
    with open_source(bk, lambda m: None) as src:
        return analyze_source(src, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


def isterler(answers: dict):
    from pcs7_analyzer.isterler import Isterler
    return Isterler(values=dict(answers), source="senaryo") if answers else Isterler()


def tool_items(an, v: Variant) -> list[tuple[str, int | None]]:
    from pcs7_analyzer.pricing import build_draft
    d = build_draft(an, {}, isterler=isterler(v.answers))
    return [(p.mlfb.replace(" ", ""), p.qty) for p in d.products if p.mlfb]


# ---------------------------------------------------------------------------------------------------------------------
# Beklenen teklif (KURAL) — Siemens katalog ürün numaraları (online teslim)
# ---------------------------------------------------------------------------------------------------------------------
UPG = {  # (kademe, istasyon) -> MLFB
    ("V8", "es"): "6ES7651-5AX68-0YK5", ("V9", "es"): "6ES7651-5AX78-0YK5",
    ("V8", "os_server"): "6ES7652-5BX68-0YK0", ("V9", "os_server"): "6ES7652-5BX78-0YK0",
    ("V8", "os_single"): "6ES7652-5AX68-0YK0", ("V9", "os_single"): "6ES7652-5AX78-0YK0",
    ("V8", "os_client"): "6ES7652-5CX68-0YK5", ("V9", "os_client"): "6ES7652-5CX78-0YK5",
    ("V8", "ph"): "6ES7652-7AX58-2YK0", ("V9", "ph"): "6ES7652-7AX78-2YK0",
}
FULL = {"es": "6ES7651-5AA78-0YH0", "es_asos": "6ES7658-5AX78-0YH5", "os_server": "6ES7658-2BA78-0YH0",
        "os_redundancy": "6ES7652-3BA78-2YH0", "os_single": "6ES7658-2AA78-0YH0", "os_client": "6ES7658-2CX78-0YH5",
        "ph": "6ES7652-7BX78-2YH0", "web_basic": "6ES7658-2GX78-2YH0", "ms_rt": "6ES7658-7GB78-0YH0"}


def counts(s: Shape) -> dict[str, int]:
    return {"es": s.es, "os_server": s.servers * (2 if s.redundant else 1), "os_single": s.singles, "os_client": s.clients,
            "ph": 1 if s.ph else 0, "pairs": s.servers if s.redundant else 0}


def expected(s: Shape, v: Variant) -> dict[str, int | None]:
    """{MLFB: adet} — yalnız kuralla kanıtlanan kalemler (tahmin yok)."""
    a = v.answers
    cur = counts(s)
    out: dict[str, int | None] = {}

    def add(m, q):
        if q:
            out[m] = (out.get(m) or 0) + q
    steps = {"V8": ["V8", "V9"], "V9": ["V9"]}.get(s.version[:2], [])
    tgt = dict(cur)
    if a.get("os_mimarisi") == "değişecek":
        for k, f in (("es", "hedef_es_adet"), ("os_server", "hedef_os_server_adet"), ("os_single", "hedef_os_single_adet"),
                     ("os_client", "hedef_os_client_adet")):
            if f in a:
                tgt[k] = a[f]
    if a.get("lisans_modu") == "tam":
        add(FULL["es_asos"] if a.get("es_lisans_tipi") == "AS/OS Engineering" else FULL["es"], tgt["es"])
        pairs = tgt["os_server"] // 2 if (a.get("hedef_server_redundant") if "hedef_os_server_adet" in a else s.redundant) else 0
        add(FULL["os_redundancy"], pairs)
        add(FULL["os_server"], tgt["os_server"] - 2 * pairs)
        add(FULL["os_single"], tgt["os_single"])
        add(FULL["os_client"], tgt["os_client"])
        add(FULL["ph"], cur["ph"])
    else:
        for st in steps:
            for k in ("es", "os_server", "os_single", "os_client"):
                add(UPG[(st, k)], min(cur[k], tgt[k]))
            add(UPG[(st, "ph")], cur["ph"])
        for k in ("es", "os_server", "os_single", "os_client"):          # hedef > mevcut: yeni istasyon tam lisans
            diff = tgt[k] - cur[k]
            if diff <= 0:
                continue
            if k == "os_server" and a.get("hedef_server_redundant"):
                pairs = min(max(tgt[k] // 2 - cur["pairs"], 0), diff // 2)
                add(FULL["os_redundancy"], pairs)
                diff -= 2 * pairs
            add(FULL[k], diff)
    if a.get("web_server"):
        add(FULL["web_basic"], 1)              # Web Server Basic sunucu başına 1; client paketleri ekip seçer (satır yok)
    if a.get("ph_is") and not s.ph:
        add(FULL["ph"], 1)                     # yeni Process Historian (backup'ta PH varsa mevcut PH'nin satırı yeter)
    if a.get("maintenance_station"):
        out[FULL["ms_rt"]] = None              # Maintenance Station Runtime Basic: adet (asset) backup'tan bilinmez
    # PO paketleri: yalnız yeni lisans yazılan durumda (tam mod: AS + tüm OS kurulumları; upgrade + hedef: yeni OS kurulumları).
    # ihtiyaç = PO × 1.2 − pakete dahil (ES Single Station 250 AS; OS kurulum başına 100), 100'e yukarı; 1000'lik + 100'lük.
    tam = a.get("lisans_modu") == "tam"
    if tam and s.as_po:
        inc = 250 * tgt["es"] if a.get("es_lisans_tipi") != "AS/OS Engineering" else 0
        k1000, k100 = _packs(s.as_po * 1.2 - inc)
        add(PO["as1000"], k1000)
        add(PO["as100"], k100)
    n_inst = (tgt["os_server"] + tgt["os_single"]) if tam else sum(
        max(tgt[k] - cur[k], 0) for k in ("os_server", "os_single"))
    if s.os_po and n_inst:
        k1000, k100 = _packs(s.os_po * 1.2 - 100)
        add(PO["os1000"], k1000 * n_inst)
        add(PO["os100"], k100 * n_inst)
    if s.archive and n_inst:                   # Archive tag: kurulum başına ceil(tag / 1500) × 1500'lük paket (rezerv yok)
        add(ARCHIVE_1500, -(-s.archive // 1500) * n_inst)
    return out


ARCHIVE_1500 = "6ES7658-2EA00-2YH0"


PO = {"as1000": "6ES7653-2BB00-0XH5", "as100": "6ES7653-2BA00-0XH5", "os1000": "6ES7658-2XB00-0XH0",
      "os100": "6ES7658-2XA00-0XH0"}


def _packs(need: float) -> tuple[int, int]:
    import math
    n100 = max(0, math.ceil(need / 100 - 1e-9))
    return n100 // 10, n100 % 10


# ---------------------------------------------------------------------------------------------------------------------
# Karşılaştırma
# ---------------------------------------------------------------------------------------------------------------------
def _repo_mlfbs() -> set[str]:
    here = Path(__file__).resolve().parent.parent / "pcs7_analyzer" / "data"
    out = set()
    for fn in ("license_items_V10.0.csv", "license_upgrades_V10.0.csv"):
        with (here / fn).open(encoding="utf-8", newline="") as f:
            lines = (ln for ln in f if not ln.startswith("#"))
            out |= {r["mlfb"].replace(" ", "") for r in csv.DictReader(lines) if r.get("mlfb")}
    return out


def compare(tool: list[tuple[str, int | None]], exp: dict[str, int | None]) -> dict:
    agg: dict[str, int | None] = {}
    for m, q in tool:
        agg[m] = (agg.get(m) or 0) + q if q is not None else agg.get(m)
    repo = _repo_mlfbs()
    diffs = []
    hit = qty_ok = 0
    for m, q in exp.items():
        if m not in agg:
            diffs.append(("veri yok" if m not in repo else "kural yok", m, q, None))
        else:
            hit += 1
            if agg[m] == q:
                qty_ok += 1
            else:
                diffs.append(("adet yanlış", m, q, agg[m]))
    for m, q in agg.items():
        if m not in exp:
            diffs.append(("fazla", m, None, q))
    return {"beklenen": len(exp), "eşleşen": hit, "adet_tuttu": qty_ok, "fazla": sum(1 for d in diffs if d[0] == "fazla"),
            "farklar": diffs}


def evaluate(tmp: Path, shapes=SHAPES) -> list[dict]:
    rows = []
    for s in shapes:
        an = analyze(build(tmp, s))
        for v in variants(s):
            r = compare(tool_items(an, v), expected(s, v))
            r.update(senaryo=s.name, varyant=v.name)
            rows.append(r)
    return rows


def summary_md(rows: list[dict]) -> str:
    L = ["| Senaryo | Varyant | Beklenen | Eşleşen | Adet tuttu | Fazla | Farklar |", "|---|---|---|---|---|---|---|"]
    tot = Counter()
    cls = Counter()
    for r in rows:
        L.append(f"| {r['senaryo']} | {r['varyant']} | {r['beklenen']} | {r['eşleşen']} | {r['adet_tuttu']} | {r['fazla']} | "
                 + ("; ".join(f"{c}: {m} (beklenen {e}, araç {t})" for c, m, e, t in r["farklar"]) or "-") + " |")
        for k in ("beklenen", "eşleşen", "adet_tuttu", "fazla"):
            tot[k] += r[k]
        cls.update(c for c, *_ in r["farklar"])
    L += ["", f"Toplam: beklenen {tot['beklenen']}, eşleşen {tot['eşleşen']}, adet tuttu {tot['adet_tuttu']}, fazla {tot['fazla']}; "
          "fark sınıfları: " + (", ".join(f"{k} {v}" for k, v in sorted(cls.items())) or "yok")]
    return "\n".join(L) + "\n"
