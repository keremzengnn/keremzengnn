"""
Donanım ağacı (HW export .cfg OLMADAN): hOmSave7/<dir>/HOBJECT1 + HRELATI'den station -> rack -> slot -> modül.

KANITLI kurallar (gerçek H-system test projesi + HW Config export'u ile satır satır doğrulandı, bkz. data/hw_codes.json):
- Nesne anahtarı (OBJTYP, ID); ID tek başına benzersiz DEĞİL. Üst nesne = (UNITTYP, UNITID).
- OBJLEVEL: 5 station, 4 subsystem (DP master / PROFINET IO), 3 rack veya DP slave head, 2 modül, 1 submodule, 0 dahili.
- Merkezi modül: SUBSTATN = rack, MODULN = slot, SUBMODN = subslot. DP slave modülü: SUBSTATN = slave sıra no (DP adresi DEĞİL),
  MODULN = slot, DPSUBSN != 0.
- MLFB + firmware: nesnenin OBJTYP'si = Global/S7hMetaData.umf'teki `ObjType=` (aynı bölümde MLFB=, FW_VERSION=). Nesne
  bazında MLFB / FW alanı DBF'lerde YOKTUR (CEXTTYPE boş); HATTRIB ATTRIID 4098 sadece 24 karakterlik kısaltılmış katalog anahtarıdır.
- Eşit adetli / belirsiz katalog adayında MLFB boş bırakılır (tahmin yok) ve `confirm` doldurulur.

CPU parametreleri (bkz. docs/hw_params_findings.md): `CPU_CONFIRMED_FIELDS` .cfg ile doğrulandı (HW_CPU_PROPS karar verir);
diğer alanlar / PN device no teyitsiz (rapora girmez):
- CPU parametreleri: HATTRME1 memo 110717 = TLV (`<toplam uzunluk u8><tag u8><payload>`, sondaki en çok 1 byte artık) ve 111139;
  `parse_cpu_params` -> `CpuParams` (`HwNode.cpu_params`, yalnız merkezi CPU modülü).
- PN IO system (OBJTYP 1316787): `HwNode.pn_io_system` = DPSUBSN + 46 (cfg IOSUBSYSTEM 100 / 101 ile görüldü), `pn_device_no` = SUBSTATN
  (= memo 111396 u32 LE; 252 / 252 head'de eşit), `pn_net_linked` = S7Netze Ethernet node'u head'e bağlı (bağımsız kanıt). `subsys` 'PN'
  (kullanıcı kararı 2026-12-16: `profinet_io_system.confirmed` = true; hw_view PN yolu açık).
- DP baud: head -> S7Netze node -> subnet (`HwNode.dp_subnet`, `dp_baud`, `dp_baud_conf`).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import blockmap as _bm
from .._vendor import dbfread

_DATA = Path(__file__).resolve().parent.parent / "data" / "hw_codes.json"
_MLFB = re.compile(r"^[0-9][A-Z]{2}[0-9] [0-9]{3}-[0-9A-Z?]{5}-[0-9A-Z]{4}$")
_GSD = re.compile(r"\.(GSD|GSE|GSG|GSX)$", re.I)
CT_ATTR = 4098                       # HATTRIB ATTRIID: katalog anahtarı (24 karaktere kısaltılmış, '~' ile biter)
LVL_STATION, LVL_SUBSYS, LVL_HEAD, LVL_MODULE, LVL_SUB = 5, 4, 3, 2, 1
REL_MODULE_SUB = 1315830             # HRELATI RELID: modül (S) -> submodule (T)
# çocuk (S) -> üst (T): 1315827 modül->rack/slave head, 1315831 submodule->modül, 1315819 rack->station,
# 1315833 slave head->DP master system, 1315825 DP master system->station (gerçek proje A'da cfg ile doğrulandı)
REL_UP = frozenset({1315827, 1315831, 1315819, 1315833, 1315825})
PN_SYSTEM_OFFSET = 46                # PN IO system no = DPSUBSN + 46 (DP master system: DPSUBSN - 21)
ATTR_CPU_CYCLE, ATTR_CPU_LOCAL = 110717, 111139      # HATTRME1 ATTRIIDM: CPU parametre memo'ları (low)
_CPU_DIRS = ("s7hk41ax", "s7hk31ax")
# CpuParams alanlarından HW Config .cfg ile doğrulananlar (110717 tag 2 + tag 13); diğerleri teyitsiz (karar vermez, çıktıya girmez)
CPU_CONFIRMED_FIELDS = ("cycle_monitor_ms", "comm_load_pct", "cyclic_ob")
_CPU_MLFB = re.compile(r"^6ES7 ?(31[2-9]|41[0-9]|15[14])-")


@dataclass
class HwNode:
    project: str
    station: str
    station_type: str
    subsys: str                  # central | DP | PN
    address: str                 # DP adresi / PN device no; çözülemezse '' (slave sıra no `slave`)
    rack: int | None
    slot: int | None
    subslot: int | None
    objtyp: int
    family: str                  # katalogdaki kısa ad (SHORTNAME / HSP_NAME)
    mlfb: str
    mlfb_src: str                # catalog | catalog+ct | cexttype | ''
    fw: str
    fw_src: str                  # catalog | not_in_config (katalogda FW_VERSION yok: HW Config FW tutmaz) | ''
    gsd: str
    confidence: str              # high | low
    source: str
    ct: str = ""                 # katalog bölüm adı (MLFB'si olmayan submodule'lerde cfg'deki "MLFB" alanı bununla aynıdır)
    slave: int | None = None     # DP slave sıra no (SUBSTATN)
    role: str = ""               # rack | head | module | submodule
    confirm: str = ""
    obj_id: int = 0
    dp_system: int | None = None   # DP master system no (cfg DPSUBSYSTEM no) = DPSUBSN - 21
    address_src: str = ""          # adresin kaynağı (S7Netze dosyası: node)
    address_conf: str = ""         # high | '' (okunamadıysa address da boş)
    head_key: tuple | None = None  # DP slave head (OBJTYP, ID); slave'in modülleri head'in adresini taşır
    name: str = ""                 # HW Config'teki nesne adı (HOBJECT1.NAME; ör. 'XC206-2SFP', PN cihaz adı olabilir)
    cpu_params: "CpuParams | None" = None   # yalnız merkezi CPU modülü; low güven, çıktıya bağlı DEĞİL
    pn_io_system: int | None = None  # PN IO system no (DPSUBSN + 46); subsys '?' iken de dolar (low)
    pn_device_no: int | None = None  # PN device no adayı = SUBSTATN (low)
    pn_net_linked: bool | None = None  # head'e S7Netze Ethernet node'u bağlı mı (None = S7Netze okunamadı)
    dp_subnet: int | None = None   # DP head'in bağlı olduğu S7Netze subnet id
    dp_baud: str = ""              # '1.5 Mbit/s' (subnet Baudrate; low)
    dp_baud_conf: str = ""         # '' | 'low'
    # Dahili FW doğrulama (.s7h komşu dize çapraz kontrolü; _crosscheck_s7h doldurur). Bilerek ANNOTATION'SUZ: dataclass alanı değil,
    # asdict / rapor.json'a girmez. fw / fw_src / eşleşme davranışı değişmez.
    fw_source = ""          # 'hwtree' | 'hwtree+s7h' | 's7h komşu dize' (hwtree'de FW yok, yalnız .s7h) | ''
    fw_confirmed = False    # hwtree FW'si aynı station'ın .s7h komşu dizeleri arasında var
    fw_conflict = ""        # hwtree FW'si .s7h'dekilerden farklı: 'hwtree V6.0 / s7h V5.0'
    fw_s7h = ""             # .s7h'de okunan FW (tek değerse; birden çoksa '/' ile)


@dataclass
class CpuParams:
    """CPU nesnesinin HATTRME1 parametre memo'larından (HW Config 'Cycle/Clock memory', 'Local Data', 'Cyclic interrupts' sekmeleri).
    HW Config .cfg ile doğrulananlar `CPU_CONFIRMED_FIELDS` (cycle_monitor_ms, comm_load_pct, cyclic_ob öncelik / aralık / faz);
    diğer alanlar teyitsiz (111139 alanları bir CPU'da .cfg ile ÇELİŞTİ: çıktıya / karara girmez). None = memo'da yok / makul aralık dışı."""
    cycle_monitor_ms: int | None = None       # memo 110717 tag 2: scan cycle monitoring time (u16 BE; 150 / 6000 fabrika değerleri)
    comm_load_pct: int | None = None          # tag 2: cycle load from communication %
    diag_buffer: int | None = None            # tag 3: diagnostic buffer giriş sayısı (u16 LE)
    local_data_kb: tuple = ()                 # tag 4: öncelik sınıfı 1..N local data (u16 LE; birim KB, ÇIKARIM)
    cyclic_ob: dict = field(default_factory=dict)   # tag 13: {OB no (30..38): (öncelik | None, aralık ms, faz ms)}; aralık 0 olanlar yok
    local_data_total: int | None = None       # memo 111139: toplam local data byte (u32 BE)
    pii_bytes: int | None = None              # 111139: process image input boyutu (u16 BE)
    piq_bytes: int | None = None              # 111139: process image output boyutu (u16 BE)
    source: str = ""
    confidence: str = "low"


def _load_codes() -> dict:
    try:
        return json.loads(_DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _confirmed(codes: dict, section: str) -> dict[int, str]:
    return {int(e["code"]): e["name"] for e in codes.get(section, []) if e.get("confirmed") and str(e.get("code", "")).isdigit()}


def _names(codes: dict, section: str) -> dict[int, str]:
    """Doğrulanmış olsun olmasın tüm kodların adı (güven ayrıca confirmed kümesinden gelir)."""
    return {int(e["code"]): e["name"] for e in codes.get(section, []) if str(e.get("code", "")).isdigit()}


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _s(v) -> str:
    return str(v or "").replace("\x00", "").strip()


def _unk(unknown, path: str, reason: str, where: str = "", raw="") -> None:
    if unknown is not None:
        try:
            unknown.add("hwtree", path, reason, where, raw)
        except Exception:                      # kayıt hatası analizi durdurmaz
            pass


def _rows(src, rel: str, unknown) -> list[dict]:
    try:
        t = dbfread.DBF(str(src.materialize(rel)), encoding="latin1", char_decode_errors="replace",
                        ignore_missing_memofile=True, parserclass=_bm._TolerantParser)
        return [{k.upper(): v for k, v in r.items()} for r in t]
    except Exception as e:                     # bozuk DBF: uyarı, çökme yok
        _unk(unknown, rel, f"DBF okunamadı: {type(e).__name__}", "", str(e)[:60])
        return []


def parse_umf(text: str) -> dict[int, list[dict]]:
    """S7hMetaData.umf -> {ObjType: [{section, mlfb, fw, short, hsp}]} (sadece ObjType'ı olan bölümler)."""
    out: dict[int, list[dict]] = {}
    cur: dict | None = None
    for ln in text.split("\n"):
        ln = ln.rstrip("\r")
        if ln.startswith("[") and ln.endswith("]"):
            cur = {"section": ln[1:-1], "mlfb": "", "fw": "", "short": "", "hsp": "", "_t": None}
            continue
        if cur is None or "=" not in ln:
            continue
        k, v = ln.split("=", 1)
        if k == "ObjType" and cur["_t"] is None:
            t = _int(v)
            if t is not None:
                cur["_t"] = t
                out.setdefault(t, []).append(cur)
        elif k == "MLFB" and not cur["mlfb"]:
            cur["mlfb"] = v.strip()
        elif k == "FW_VERSION" and not cur["fw"]:
            cur["fw"] = v.strip()
        elif k == "SHORTNAME" and not cur["short"]:
            cur["short"] = v.strip()
        elif k == "HSP_NAME" and not cur["hsp"]:
            cur["hsp"] = v.strip()
    return out


def _find_catalog(src, prefix: str, index: dict) -> str | None:
    for cand in (f"{prefix}/global/s7hmetadata.umf" if prefix else "global/s7hmetadata.umf",):
        if cand in index:
            return index[cand]
    for low, rel in index.items():                      # başka proje / multiproject Global'ı
        if low.endswith("/global/s7hmetadata.umf") or low == "global/s7hmetadata.umf":
            return rel
    return None


_UMF_CACHE_ATTR = "_hwtree_umf"


def _catalog(src, rel: str | None, unknown) -> dict[int, list[dict]]:
    if not rel:
        return {}
    cache = getattr(src, _UMF_CACHE_ATTR, None)
    if cache is None:
        cache = {}
        try:
            setattr(src, _UMF_CACHE_ATTR, cache)
        except Exception:
            pass
    if rel in cache:
        return cache[rel]
    try:
        text = src.materialize(rel).read_bytes().decode("latin1")
        cache[rel] = parse_umf(text)
    except Exception as e:
        _unk(unknown, rel, f"katalog okunamadı: {type(e).__name__}", "", str(e)[:60])
        cache[rel] = {}
    return cache[rel]


def _fw_text(v: str) -> str:
    return v if re.fullmatch(r"V\d+(\.\d+)*", v) else ""


def _resolve(cands: list[dict], ct_prefix: str) -> tuple[dict | None, str, str]:
    """(aday, mlfb_src, confirm). Aynı MLFB'ye varan adaylar belirsizlik sayılmaz; farklıysa CT kısaltması elemek için kullanılır."""
    if not cands:
        return None, "", ""

    def distinct(cs):
        return {(c["mlfb"], c["fw"]) for c in cs}

    if len(distinct(cands)) == 1:
        return cands[0], "catalog", ""
    if ct_prefix:
        narrowed = [c for c in cands if c["section"].startswith(ct_prefix)]
        if narrowed and len(distinct(narrowed)) == 1:
            return narrowed[0], "catalog+ct", ""
        pool = narrowed or cands
    else:
        pool = cands
    mlfbs = {c["mlfb"] for c in pool}
    if len(mlfbs) == 1:                                   # MLFB tek, FW belirsiz
        c = dict(pool[0])
        c["fw"] = ""
        return c, "catalog+ct" if ct_prefix else "catalog", "firmware belirsiz (katalogda birden çok aday)"
    return None, "", f"katalogda {len(pool)} aday var (MLFB ayrışmıyor)"


def build_hw_tree(src, unknown=None, project_dirs: list[str] | None = None) -> list[HwNode]:
    """Backup içinden donanım ağacı. HW export gerekmez. Dönen liste station -> rack/head -> slot sırasında."""
    codes = _load_codes()
    station_types = _confirmed(codes, "station_types")
    station_names = _names(codes, "station_types")
    index = {e.rel.lower(): e.rel for e in src.entries}
    nodes: list[HwNode] = []
    projects: dict[str, dict[str, str]] = {}            # prefix -> {dir_lower: HOBJECT1 rel}
    for low, rel in index.items():
        m = re.match(r"^(?:(.*)/)?homsave7/([^/]+)/hobject1\.dbf$", low)
        if m:
            projects.setdefault(rel[:len(m.group(1))] if m.group(1) else "", {})[m.group(2)] = rel
    for prefix in sorted(projects):
        if project_dirs is not None and prefix not in project_dirs:
            continue
        try:
            nodes += _build_project(src, prefix, projects[prefix], index, codes, station_types, station_names, unknown)
        except Exception as e:                           # proje bazında yalıtım
            _unk(unknown, prefix or "-", f"donanım ağacı kurulamadı: {type(e).__name__}", "", str(e)[:60])
    return nodes


def _build_project(src, prefix, dirs, index, codes, station_types, station_names, unknown) -> list[HwNode]:
    objs: dict[tuple[int, int], dict] = {}
    for d, rel in sorted(dirs.items()):
        for r in _rows(src, rel, unknown):
            typ, oid = _int(r.get("OBJTYP")), _int(r.get("ID"))
            if typ is None or oid is None:
                _unk(unknown, rel, "OBJTYP/ID okunamadı", "OBJTYP,ID", (r.get("OBJTYP"), r.get("ID")))
                continue
            r["_dir"], r["_rel"] = d, rel
            objs.setdefault((typ, oid), r)
    # katalog anahtarı (HATTRIB 4098) -> {(dir, ID): kısaltılmış ct}
    ct_key: dict[tuple[str, int], str] = {}
    for d, rel in dirs.items():
        arel = rel[:-len("HOBJECT1.DBF")] + "HATTRIB1.DBF"
        arel = index.get(arel.lower())
        if not arel:
            continue
        for r in _rows(src, arel, unknown):
            if _int(r.get("ATTRIID")) == CT_ATTR and _int(r.get("IDA")) is not None:
                ct_key[(d, _int(r["IDA"]))] = _s(r.get("STRINGVAL"))
    cat_rel = _find_catalog(src, prefix, index)
    catalog = _catalog(src, cat_rel, unknown)
    if not catalog:
        _unk(unknown, prefix or "-", "Global/S7hMetaData.umf yok: MLFB / firmware çözülemez", "ObjType -> MLFB")

    # HRELATI: üst nesne bağlantısı. UNITID/UNITTYP bazı projelerde mevcut bir nesneye işaret etmez (gerçek proje B: PS/CPU UNITTYP 2363691),
    # bu yüzden ilişki (RELID) öncelikli; UNITID zinciri ve 1315830 (modül -> submodule, H-Sync) yedek.
    rel_up: dict[tuple[int, int], tuple[int, int]] = {}
    rel_sub: dict[tuple[int, int], tuple[int, int]] = {}
    for d, rel in dirs.items():
        rrel = index.get((rel[:-len("HOBJECT1.DBF")] + "HRELATI1.DBF").lower())
        if not rrel:
            continue
        for r in _rows(src, rrel, unknown):
            rid = _int(r.get("RELID"))
            t, i, st, si = (_int(r.get(k)) for k in ("TOBJTYP", "TOBJID", "SOBJTYP", "SOBJID"))
            if None in (t, i, st, si):
                continue
            if rid in REL_UP:
                rel_up.setdefault((st, si), (t, i))
            elif rid == REL_MODULE_SUB:
                rel_sub.setdefault((t, i), (st, si))

    def parent(o):
        k = (_int(o.get("OBJTYP")), _int(o.get("ID")))
        p = objs.get(rel_up.get(k))
        if p is None:
            p = objs.get((_int(o.get("UNITTYP")), _int(o.get("UNITID"))))
        if p is None:
            p = objs.get(rel_sub.get(k))
        return p

    def chain(o):
        seen, out = set(), []
        cur = o
        while cur is not None:
            k = (_int(cur["OBJTYP"]), _int(cur["ID"]))
            if k in seen:
                _unk(unknown, cur["_rel"], "döngüsel UNITID zinciri", "UNITID/UNITTYP", k)
                return out, True
            seen.add(k)
            out.append(cur)
            cur = parent(cur)
        return out, False

    nodes: list[HwNode] = []
    warned_st: set[int] = set()
    warned_typ: set[int] = set()
    for o in sorted(objs.values(), key=lambda r: (_int(r.get("OBJLEVEL")) or 0, _int(r["ID"]))):
        lvl = _int(o.get("OBJLEVEL"))
        if lvl not in (LVL_HEAD, LVL_MODULE, LVL_SUB):
            if lvl not in (0, LVL_STATION, LVL_SUBSYS, None):
                _unk(unknown, o["_rel"], "bilinmeyen OBJLEVEL", "OBJLEVEL", lvl)
            continue
        ch, cyc = chain(o)
        top = ch[-1] if ch else o
        top_lvl = _int(top.get("OBJLEVEL"))
        if top_lvl != LVL_STATION:
            _unk(unknown, o["_rel"], "nesne station'a bağlanamadı", "UNITID/UNITTYP", (o.get("UNITID"), o.get("UNITTYP")))
            continue
        styp = _int(top["OBJTYP"])
        st_known = styp in station_types
        if not st_known and styp not in warned_st:
            warned_st.add(styp)
            _unk(unknown, top["_rel"], "doğrulanmamış station OBJTYP", "OBJTYP", styp)
        levels = [(_int(c.get("OBJLEVEL")), c) for c in ch]
        sub = next((c for l, c in levels if l == LVL_SUBSYS), None)
        rack_or_head = next((c for l, c in levels if l == LVL_HEAD), None)
        if sub is not None:
            subsys = "DP" if _int(sub["OBJTYP"]) == _code(codes, "dp_master_system") else \
                     "PN" if _int(sub["OBJTYP"]) == _code(codes, "profinet_io_system") else ""
            if not subsys:
                _unk(unknown, sub["_rel"], "bilinmeyen subsystem OBJTYP", "OBJTYP", sub["OBJTYP"])
                subsys = "?"
        else:
            subsys = "central"
        substatn, moduln, submodn = (_int(o.get(k)) for k in ("SUBSTATN", "MODULN", "SUBMODN"))
        role = {LVL_HEAD: "rack" if subsys == "central" else "head", LVL_MODULE: "module", LVL_SUB: "submodule"}[lvl]
        typ, oid = _int(o["OBJTYP"]), _int(o["ID"])
        cands = catalog.get(typ, [])
        ctk = ct_key.get((o["_dir"], oid), "")
        ctp = ctk[:-1] if ctk.endswith("~") else ctk
        cand, msrc, confirm = _resolve(cands, ctp)
        mlfb = fw = family = ct = ""
        fw_src = ""
        if cand:
            ct = cand["section"]
            family = cand["short"] or cand["hsp"]
            if _MLFB.match(cand["mlfb"]):
                mlfb = cand["mlfb"]
            elif cand["mlfb"] and cand["mlfb"] not in ("----",):
                family = family or cand["mlfb"]
            fw = _fw_text(cand["fw"])
            fw_src = "catalog" if fw else ""
            if mlfb and not (cand["fw"] or "").strip() and not confirm:
                fw_src = "not_in_config"       # katalog bölümünde FW_VERSION yok (ör. IM 153-2): HW Config bu modül için FW tutmaz
        pn_sys = None                            # PN IO system no: DPSUBSN + 46 (cfg IOSUBSYSTEM 100 / 101 görüldü; device ağacı cfg'siz)
        if sub is not None and _int(sub["OBJTYP"]) == _code(codes, "profinet_io_system", confirmed_only=False):
            d_sub = _int(sub.get("DPSUBSN"))
            pn_sys = d_sub + PN_SYSTEM_OFFSET if d_sub is not None and d_sub > 0 else None
        gsd = ""
        gsd_cont = False
        cext = _s(o.get("CEXTTYPE"))
        gsd_file, _, gsd_mod = cext.partition("\\")
        if gsd_file and _GSD.search(gsd_file):
            gsd = gsd_file
            if lvl == LVL_MODULE and not gsd_mod:
                gsd_cont = True
            family = family or gsd_mod
        elif catalog and not cands and typ not in warned_typ:
            warned_typ.add(typ)
            _unk(unknown, o["_rel"], "OBJTYP katalogda yok", "OBJTYP", typ)
        elif cext and _MLFB.match(cext.upper()) and not mlfb:      # sentetik / eski biçim: ÇIKARIM
            # Katalogla doğrulanmadı: MLFB alanına (envanter / Released kontrolü) girmez, yalnız teyit notu olur.
            confirm = confirm or f"MLFB yalnız CEXTTYPE'tan okundu, katalogla doğrulanmadı ({cext})"
        # slave sıra no / adres
        slave = substatn if subsys in ("DP", "PN") and substatn is not None and substatn >= 0 else None
        rack_no = substatn if subsys == "central" and substatn is not None and substatn >= 0 else None
        slot = None if lvl == LVL_HEAD else (moduln if moduln is not None and moduln >= 0 else None)
        if gsd and lvl == LVL_MODULE and slot is not None:        # GSD slave: MODULN 2 = arayüz (cfg'de satır yok), MODULN 4.. = slot 1..
            if slot < 4:
                continue
            slot -= 3
        subslot = submodn if submodn is not None and submodn > 0 else None
        full = (lvl == LVL_HEAD or slot is not None) and (rack_no is not None or slave is not None)
        ident = (bool(mlfb or (ct and role == "submodule")) and msrc in ("catalog", "catalog+ct")) or bool(gsd)
        high = ident and full and st_known and not cyc and not confirm and subsys in ("central", "DP")
        nodes.append(HwNode(
            project=prefix, station=_s(top.get("NAME")), station_type=station_names.get(styp, f"kod {styp}"),
            subsys=subsys, address="", rack=rack_no, slot=slot, subslot=subslot, objtyp=typ, family=family, mlfb=mlfb,
            mlfb_src=msrc if (mlfb or ct) else "", fw=fw, fw_src=fw_src, gsd=gsd, confidence="high" if high else "low",
            source=f"{o['_rel']}: ID {oid}", ct=ct, slave=slave, role=role, confirm=confirm, obj_id=oid,
            dp_system=(_int(o.get("DPSUBSN")) - 21) if subsys == "DP" and (_int(o.get("DPSUBSN")) or 0) > 21 else None,
            head_key=(_int(rack_or_head["OBJTYP"]), _int(rack_or_head["ID"])) if subsys == "DP" and rack_or_head is not None else None,
            name=_s(o.get("NAME")), pn_io_system=pn_sys, pn_device_no=substatn if pn_sys is not None and substatn is not None and substatn >= 0 else None))
        if gsd_cont:
            nodes[-1].family = "-->"
    prev: dict[tuple, str] = {}
    for n in sorted((n for n in nodes if n.gsd and n.role == "module"), key=lambda n: (n.station, n.dp_system or 0, n.slave or 0, n.slot or 0)):
        key = (n.station, n.dp_system, n.slave)
        if n.family == "-->":
            n.family = "--> " + prev.get(key, "")
        else:
            prev[key] = n.family
    _crosscheck_s7h(src, prefix, nodes, objs, index, unknown)
    _bind_addresses(src, prefix, nodes, objs, codes, unknown)
    try:
        _bind_cpu_params(src, nodes, index, unknown)
    except Exception as e:                                   # CPU parametreleri ağacı bozmaz
        _unk(unknown, prefix or "-", f"CPU parametreleri okunamadı: {type(e).__name__}", "", str(e)[:60])
    nodes.sort(key=lambda n: (n.station, {"central": 0, "DP": 1, "PN": 2}.get(n.subsys, 3), -1 if n.rack is None else n.rack,
                              -1 if n.slave is None else n.slave, -1 if n.slot is None else n.slot,
                              -1 if n.subslot is None else n.subslot))
    return nodes


def _code(codes: dict, key: str, confirmed_only: bool = True) -> int | None:
    e = codes.get("structure", {}).get(key)
    return int(e["code"]) if e and (e.get("confirmed") or not confirmed_only) else None


def _bind_addresses(src, prefix, nodes, objs, codes, unknown) -> None:
    """DP slave head ve altındaki modüllere DP adresi (S7Netze TS_ADR). Kural hw_codes.json 'ts_adr' (cfg ile doğrulandı).
    Yalnız confidence high adres yazılır; aksi boş. Hiçbir şey okunamazsa ağaç değişmez."""
    rule = codes.get("address_rules", {}).get("ts_adr", {})
    want_addr = bool(rule.get("confirmed")) and any(n.head_key for n in nodes)
    want_pn = any(n.pn_io_system is not None and n.role == "head" for n in nodes)
    if not (want_addr or want_pn):
        return
    try:
        from .netze import ROLE_HW_IF, hw_addresses, read_structure
        st = read_structure(src, prefix, unknown)
        net = st.nodes
        if not net:
            return
        addrs = hw_addresses(net, objs, unknown) if want_addr else {}
        subs = {s.subnet_id: s for s in st.subnets}
        linked = {(e[0], e[1]) for nd in net if nd.kind == "ETH" and nd.link_ok for e in nd.links if e[4] == ROLE_HW_IF}
    except Exception as e:                                   # adres okuma ağacı bozmaz
        _unk(unknown, prefix or "-", f"DP adresi okunamadı: {type(e).__name__}", "", str(e)[:60])
        return
    for n in nodes:
        a = addrs.get(n.head_key) if n.head_key else None
        if a is not None and a.confidence == "high" and n.subsys == "DP":
            n.address, n.address_src, n.address_conf = str(a.value), a.source, "high"
            sn = subs.get(a.subnet) if a.subnet is not None else None
            if sn is not None and sn.baud_kbps is not None:        # baud: .cfg referansı yok -> low
                n.dp_subnet, n.dp_baud, n.dp_baud_conf = sn.subnet_id, sn.baud_label, sn.baud_conf
        if n.pn_io_system is not None and n.role == "head":
            n.pn_net_linked = (n.objtyp, n.obj_id) in linked


def mark_fw_source(n: HwNode, s7h_fws: set[str]) -> None:
    """Dahili FW kaynağı işareti: hwtree FW'sini aynı station'ın .s7h komşu dizeleriyle karşılaştırır. n.fw / n.fw_src DEĞİŞMEZ
    (Released eşleşmesi aynı kalır). .s7h FW'si MLFB'den hemen sonraki dizedir (komşu değerden çıkarım): tek başına kanıt değil."""
    n.fw_confirmed, n.fw_conflict, n.fw_s7h = False, "", "/".join(sorted(s7h_fws))
    if n.fw:
        n.fw_source = "hwtree"
        if s7h_fws:
            if n.fw in s7h_fws:
                n.fw_confirmed, n.fw_source = True, "hwtree+s7h"
            else:
                n.fw_conflict = f"hwtree {n.fw} / s7h {n.fw_s7h}"
    else:
        n.fw_source = "s7h komşu dize" if s7h_fws else ""


def _crosscheck_s7h(src, prefix, nodes, objs, index, unknown) -> None:
    """Ağaçtaki MLFB kümesi, station'ın .s7h binary taramasında yoksa o station düşük güven (çelişki)."""
    from .hwconfig import scan_s7h
    by_station: dict[str, list[HwNode]] = {}
    for n in nodes:
        by_station.setdefault(n.station, []).append(n)
    for o in objs.values():
        if _int(o.get("OBJLEVEL")) != LVL_STATION or _s(o.get("NAME")) not in by_station:
            continue
        sid = _int(o["ID"])
        base = f"{prefix}/" if prefix else ""
        rel = index.get(f"{base}homsave7/s7hstatx/{sid:x}.s7h".lower())
        if not rel:
            continue
        try:
            found: dict[str, int] = {}
            fws: dict[str, set[str]] = {}
            for (m, _fw), c in scan_s7h(src.materialize(rel)).items():
                found[m.replace(" ", "")] = found.get(m.replace(" ", ""), 0) + c
                if _fw:
                    fws.setdefault(m.replace(" ", ""), set()).add(_fw)
        except Exception as e:
            _unk(unknown, rel, f".s7h okunamadı: {type(e).__name__}", "", str(e)[:60])
            continue
        if not found:
            continue
        for n in by_station[_s(o.get("NAME"))]:
            mark_fw_source(n, fws.get(n.mlfb.replace(" ", ""), set()))
        mine: dict[str, int] = {}
        for n in by_station[_s(o.get("NAME"))]:
            if n.mlfb and n.role != "rack":                 # rack MLFB'si .s7h string'lerinde yok (gerçek proje A'da doğrulandı)
                mine[n.mlfb.replace(" ", "")] = mine.get(n.mlfb.replace(" ", ""), 0) + 1
        # s7h taraması cfg'ye göre ±1-2 sapabilir (Y-Link IM'leri): yalnız hiç yoksa / belirgin az ise çelişki say
        bad = [m for m, c in mine.items() if found.get(m, 0) == 0 or c > found.get(m, 0) + max(2, c // 10)]
        if bad:
            for n in by_station[_s(o.get("NAME"))]:
                n.confidence = "low"
                n.confirm = n.confirm or f".s7h taramasıyla çelişiyor ({len(bad)} MLFB .s7h'de eksik / az)"
            _unk(unknown, rel, "ağaç .s7h taramasıyla çelişiyor", "MLFB", len(bad))


def _tlv(b: bytes) -> dict[int, bytes] | None:
    """Memo 110717: `<toplam uzunluk u8><tag u8><payload>` zinciri. Zincir sonda en çok 1 artık byte ile bitmezse None (yapı tanınmadı).
    Aynı tag birden çok kez varsa ilki alınır."""
    out: dict[int, bytes] = {}
    i = 0
    while i + 2 <= len(b):
        ln, tag = b[i], b[i + 1]
        if ln < 2 or i + ln > len(b):
            break
        out.setdefault(tag, b[i + 2:i + ln])
        i += ln
    return out if out and len(b) - i <= 1 else None


def parse_cpu_params(cycle_memo: bytes | None, local_memo: bytes | None, source: str = "") -> CpuParams | None:
    """Memo 110717 / 111139 -> CpuParams. Tanınmayan yapıda / aralık dışı değerde alan None (tahmin yok); hiç alan çıkmazsa None."""
    p = CpuParams(source=source)
    tags = _tlv(bytes(cycle_memo)) if cycle_memo else None
    if tags:
        t2 = tags.get(2, b"")
        if len(t2) >= 4:
            load, mon = t2[0], int.from_bytes(t2[2:4], "big")
            p.comm_load_pct = load if 1 <= load <= 100 else None
            p.cycle_monitor_ms = mon if 1 <= mon <= 60000 else None
        t3 = tags.get(3, b"")
        if len(t3) >= 2:
            d = int.from_bytes(t3[:2], "little")
            p.diag_buffer = d if 1 <= d <= 4096 else None
        t4 = tags.get(4, b"")
        if t4 and len(t4) % 2 == 0:
            p.local_data_kb = tuple(int.from_bytes(t4[k:k + 2], "little") for k in range(0, len(t4), 2))
        t13 = tags.get(13, b"")
        if t13 and len(t13) % 6 == 0:
            for k in range(len(t13) // 6):
                prio, mid, iv, ph = t13[6 * k], t13[6 * k + 1], int.from_bytes(t13[6 * k + 2:6 * k + 4], "big"), int.from_bytes(t13[6 * k + 4:6 * k + 6], "big")
                if mid == 0 and iv > 0:
                    p.cyclic_ob[30 + k] = (prio or None, iv, ph)
    lm = bytes(local_memo) if local_memo else b""
    if len(lm) >= 10 and lm[:2] == b"\x16\x13":
        tot = int.from_bytes(lm[2:6], "big")
        p.local_data_total = tot if 0 < tot <= 1 << 24 else None
        pii, piq = int.from_bytes(lm[6:8], "big"), int.from_bytes(lm[8:10], "big")
        p.pii_bytes, p.piq_bytes = (pii or None), (piq or None)
    found = (p.cycle_monitor_ms, p.comm_load_pct, p.diag_buffer, p.local_data_total, p.pii_bytes, p.piq_bytes)
    return p if any(v is not None for v in found) or p.local_data_kb or p.cyclic_ob else None


def _bind_cpu_params(src, nodes, index, unknown) -> None:
    """Merkezi CPU modüllerine `cpu_params` (HATTRME1 memo 110717 / 111139, IDM == nesne ID). Dosya / memo yoksa dokunmaz."""
    cpus: dict[str, list[HwNode]] = {}
    for n in nodes:
        if n.role != "module" or n.subsys != "central":
            continue
        hrel = n.source.split(": ID")[0]
        # MLFB çözülemeyen CPU (ör. V4.0 CPU kataloğu yok): CPU nesne dizininden (s7hk41ax / s7hk31ax) tanınır; memo yoksa atlanır
        if (n.mlfb and _CPU_MLFB.match(n.mlfb)) or (not n.mlfb and hrel.replace("\\", "/").split("/")[-2].lower() in _CPU_DIRS):
            cpus.setdefault(hrel, []).append(n)
    mat = getattr(src, "materialize_with_memo", src.materialize)
    for hrel, group in cpus.items():
        arel = index.get((hrel[:-len("HOBJECT1.DBF")] + "HATTRME1.DBF").lower())
        if not arel:
            continue
        want = {n.obj_id for n in group}
        memos: dict[int, dict[int, bytes]] = {}
        try:
            t = _bm._RawMemoDBF(str(mat(arel)), encoding="latin1", char_decode_errors="replace",
                                ignore_missing_memofile=True, parserclass=_bm._RawMemoParser)
            for r in t:
                idm, aid = _int(r.get("IDM")), _int(r.get("ATTRIIDM"))
                if idm in want and aid in (ATTR_CPU_CYCLE, ATTR_CPU_LOCAL):
                    memos.setdefault(idm, {})[aid] = r.get("MEMOARRAYM")
        except Exception as e:                               # bozuk HATTRME1: uyarı, çökme yok
            _unk(unknown, arel, f"CPU parametre memo'su okunamadı: {type(e).__name__}", "", str(e)[:60])
            continue
        for n in group:
            m = memos.get(n.obj_id, {})
            # 111139 (local data / PII / PIQ) bir 417-4H V4.0 CPU'da .cfg ile ÇELİŞTİ: düğüme bağlanmaz (inventory 'Local data' = '-')
            n.cpu_params = parse_cpu_params(m.get(ATTR_CPU_CYCLE), None,
                                            f"{arel}: ATTRIIDM {ATTR_CPU_CYCLE} / {ATTR_CPU_LOCAL}, IDM {n.obj_id}")
            if m and n.cpu_params is None:
                _unk(unknown, arel, "CPU parametre memo'su tanınmadı", "ATTRIIDM", sorted(m))


def tree_summary(nodes: list[HwNode]) -> dict:
    """Kısa özet: {station: {'modules': n, 'high': n, 'low': n}}."""
    out: dict[str, dict] = {}
    for n in nodes:
        d = out.setdefault(n.station, {"nodes": 0, "high": 0, "low": 0, "mlfb": 0})
        d["nodes"] += 1
        d["high" if n.confidence == "high" else "low"] += 1
        d["mlfb"] += 1 if n.mlfb else 0
    return out


__all__ = ["HwNode", "CpuParams", "build_hw_tree", "parse_umf", "parse_cpu_params", "tree_summary"]
