"""
NetPro bağlantı tabloları (backup'tan, SIMATIC Manager / NetPro açmadan).

Dosya yapısı (gerçek projelerin şeması + sayımlarıyla gözlendi; anlamı belgelenmemiş alanlar ham tutulur):
- <proje>/CONN/VERBTAB.DBF            : ID = bağlantı tablosu no n, NAME ("Connections"), ANZVERB (bağlantı sayısı), ANZSTAT.
- <proje>/CONN/CO_<n>/HOMOVERB.DBF    : tablodaki bağlantılar (ID, NAME, TYPE, ART, EINSEITIG, LOCALID, LINKID ...).
- <proje>/CONN/CO_<n>/HOMTABV4.DBF    : aynı ID: UN_MODNAME, UN_RACKNO, UN_SLOTNO, UN_TNADR, PC_VNAME, PC_VFDNAME.
- <proje>/CONN/CO_<n>/HOMTABV5.DBF    : aynı ID: REMPRJNAME (partner proje), REMSSNAME (partner station), REMSTAT*, OPC alanları.
- <proje>/hOmSave7/<dir>/HRELATI1.DBF : RELID 52: S = bağlantı tablosunun sahibi (CPU / PC station bileşeni),
  T = (TOBJTYP 1331969, TOBJID = n). Sahipten HRELATI/UNITID zinciriyle station'a çıkılır (hwtree ile aynı kural).

Çıkarım yok: ART / TYPE kodlarının anlamı belgelenmemiştir; sayısal kod ve dağılım ham tutulur, etiket verilmez.
`local_project_same` (sıra önemli; GUID / REMPRJGUID KULLANILMAZ: gerçek projede hep dolu, 'farklı' sonucu veriyordu):
1) partner station adı aynı projenin hOmSave7 station adları arasında = aynı proje; 2) REMPRJNAME boş veya .s7p adına eşit =
aynı proje; 3) projenin station listesi okunmuş ve partner station adı listede yok = farklı proje; 4) diğer = None (belirsiz).
VERBTAB.ANZVERB ile HOMOVERB kayıt sayısı tutmazsa `unknown`'a yazılır (gerçek projelerde ANZVERB = 0 iken kayıt
bulunan tablolar görüldü).
Okuma sadece; bozuk DBF çökertmez.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from .. import blockmap as _bm
from .._vendor import dbfread
from . import hwtree

REL_CONN_OWNER = 52                 # HRELATI RELID: bağlantı tablosu sahibi (S) -> tablo (T)
OBJ_CONN_TABLE = 1331969            # VERBTAB.TYPE = HRELATI TOBJTYP (bağlantı tablosu)
REL_APP_OS = 86                     # HRELATI RELID: 'WinCC Appl.' (S) -> OS nesnesi (T); gerçek projelerde görüldü
OBJ_OS = 17895425                   # ... TOBJTYP = OS nesnesi (SIMATIC Manager'da WinCC Appl. altındaki 'OS')
_PC_STATION_FALLBACK = 1315651      # hw_codes.json station_types "PC station" (HATTRIB 'SIMATIC PC Station')


@dataclass
class Connection:
    station: str                    # tablonun sahibi station ('' = çözülemedi)
    name: str                       # HOMOVERB.NAME
    partner_project: str            # HOMTABV5.REMPRJNAME ('' = boş)
    partner_station: str            # HOMTABV5.REMSSNAME ('' = boş)
    local_project_same: bool | None  # aynı proje mi (None = belirsiz)
    type_code: int | None           # HOMOVERB.TYPE (anlamı belgelenmemiş, etiketlenmez)
    art_code: int | None            # HOMOVERB.ART (anlamı belgelenmemiş, etiketlenmez)
    source: str                     # HOMOVERB.DBF yolu (+ ID)
    project: str = ""               # proje klasörü (prefix)
    project_name: str = ""          # .s7p adı
    table_id: int | None = None     # CO_<n>
    partner_module: str = ""        # HOMTABV4.UN_MODNAME (ham)
    one_sided: int | None = None    # HOMOVERB.EINSEITIG (ham)
    station_type_code: int | None = None
    local_id: int | None = None     # HOMOVERB.LOCALID (STEP 7 'Local ID', W#16#xxxx); alan yoksa None
    partner_id: int | None = None   # partner ID alanı (PARTID / REMID ... adlı sayısal alan); alan yoksa None


# Partner ID için aranan alan adları (HOMOVERB / HOMTABV4 / HOMTABV5); standart şemada yoksa partner_id None kalır, değer üretilmez.
PARTNER_ID_FIELDS = ("PARTNERID", "PARTID", "PARTNER_ID", "REMOTEID", "REMLOCALID", "REMLOCID", "REMID", "REMPARTID", "PID")


def _first_int(rows: tuple, names: tuple) -> int | None:
    """Satırlarda (sırayla) verilen alan adlarından ilk sayısal değer; yoksa None."""
    for r in rows:
        for n in names:
            v = _int(r.get(n)) if r else None
            if v is not None:
                return v
    return None


@dataclass
class PcStation:
    project: str
    name: str
    type_code: int
    n_connection_tables: int = 0    # RELID 52 ile bu station'a bağlı CO tablosu sayısı
    source: str = ""
    apps: list = field(default_factory=list)   # PC uygulamaları: 'wincc', 'wincc_ref', 'standby', 'client', 'ph'
    # 'WinCC Appl.' altında OS nesnesi: True = var (server / single), False = yok (ES), None = projede bu bilgi okunamadı
    # (hiçbir 'WinCC Appl.' için OS ilişkisi yok -> tahmin yok, ad kuralı)
    os_obj: bool | None = None


@dataclass
class NetPro:
    connections: list = field(default_factory=list)
    pc_stations: list = field(default_factory=list)
    project_names: list = field(default_factory=list)       # backup'taki .s7p adları (partner backup'ta mı)
    per_station_counts: dict = field(default_factory=dict)   # {station: {tables, records, unique, anzverb}}
    art_dist: dict = field(default_factory=dict)             # {kod: adet} ham
    type_dist: dict = field(default_factory=dict)
    consistent: bool = True                                  # tüm tablolarda ANZVERB == kayıt sayısı
    notes: list = field(default_factory=list)


def _unk(unknown, path: str, reason: str, where: str = "", raw="") -> None:
    if unknown is not None:
        try:
            unknown.add("netpro", path, reason, where, raw)
        except Exception:                      # kayıt hatası analizi durdurmaz
            pass


def _s(v) -> str:
    return str(v or "").replace("\x00", "").strip()


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _rows(src, rel: str, unknown) -> list[dict] | None:
    """DBF -> satırlar (alan adları BÜYÜK). Okunamazsa None (+ unknown)."""
    try:
        t = dbfread.DBF(str(src.materialize(rel)), encoding="latin1", char_decode_errors="replace",
                        ignore_missing_memofile=True, parserclass=_bm._TolerantParser)
        return [{k.upper(): v for k, v in r.items()} for r in t]
    except Exception as e:                     # bozuk DBF: uyarı, çökme yok
        _unk(unknown, rel, f"DBF okunamadı: {type(e).__name__}", "", str(e)[:60])
        return None


_CO = re.compile(r"^(?:(.*)/)?conn/co_(\d+)/(homoverb|homtabv4|homtabv5)\.dbf$")
_VT = re.compile(r"^(?:(.*)/)?conn/verbtab\.dbf$")
_HS = re.compile(r"^(?:(.*)/)?homsave7/([^/]+)/hobject1\.dbf$")


# hOmSave7/ccs7pcxx HOBJECT1.OBJTYP -> PC uygulaması (gerçek projede görüldü: PC station içindeki 'WinCC Appl.',
# 'WinCC Appl. Ref.', 'Process Historian' nesneleri; UNITID -> s7hss30x 'PC' nesnesi -> UNITID -> PC station)
APP_KINDS = {17895435: "wincc", 17895442: "wincc_ref", 17895449: "ph"}
# Ad kalıpları (OBJTYP kodu bilinmeyen uygulamalar; SIMATIC Manager adları 'WinCC Appl. Client Ref.', 'WinCC Appl. (stby)' …).
# Sıra önemli: 'client' / 'stby' kalıpları genel 'wincc appl' kalıbından önce.
_APP_NAMES = ((r"wincc appl(ication|\.)? ?client", "client"), (r"wincc appl(ication|\.)? ?\(?(stby|standby)\)?", "standby"),
              (r"wincc appl(ication|\.)? ?ref", "wincc_ref"), (r"wincc appl", "wincc"), (r"process historian", "ph"))


def _app_kind(o: dict) -> str:
    name = _s(o.get("NAME")).casefold()
    for pat, v in _APP_NAMES[:2]:            # client / standby: ad koddan önce (kodları gerçek projede görülmedi)
        if re.match(pat, name):
            return v
    k = APP_KINDS.get(_int(o.get("OBJTYP")))
    if k:
        return k
    return next((v for pat, v in _APP_NAMES if re.match(pat, name)), "")


def _pc_code() -> int:
    for code, name in hwtree._names(hwtree._load_codes(), "station_types").items():
        if name == "PC station":
            return code
    return _PC_STATION_FALLBACK


class _Hw:
    """Bir projenin hOmSave7 nesneleri: sahip nesne -> station zinciri."""

    def __init__(self, src, prefix: str, dirs: dict[str, str], index: dict, unknown):
        self.objs: dict[tuple[int, int], dict] = {}
        self.rel_up: dict[tuple[int, int], tuple[int, int]] = {}
        self.rel_sub: dict[tuple[int, int], tuple[int, int]] = {}
        self.os_obj: set[tuple[int, int]] = set()                  # altında OS nesnesi olan uygulamalar
        self.owner: dict[int, tuple[tuple[int, int], str]] = {}     # tablo no -> ((OBJTYP, ID), HRELATI yolu)
        for d, rel in sorted(dirs.items()):
            for r in _rows(src, rel, unknown) or []:
                typ, oid = _int(r.get("OBJTYP")), _int(r.get("ID"))
                if typ is None or oid is None:
                    continue
                r["_rel"] = rel
                self.objs.setdefault((typ, oid), r)
            rrel = index.get((rel[:-len("HOBJECT1.DBF")] + "HRELATI1.DBF").lower())
            if not rrel:
                continue
            for r in _rows(src, rrel, unknown) or []:
                rid = _int(r.get("RELID"))
                t, i, st, si = (_int(r.get(k)) for k in ("TOBJTYP", "TOBJID", "SOBJTYP", "SOBJID"))
                if None in (t, i, st, si):
                    continue
                if rid in hwtree.REL_UP:
                    self.rel_up.setdefault((st, si), (t, i))
                elif rid == REL_APP_OS and t == OBJ_OS:
                    self.os_obj.add((st, si))                      # 'WinCC Appl.' -> altındaki OS nesnesi
                elif rid == hwtree.REL_MODULE_SUB:
                    self.rel_sub.setdefault((t, i), (st, si))
                elif rid == REL_CONN_OWNER and t == OBJ_CONN_TABLE:
                    self.owner.setdefault(i, ((st, si), rrel))

    def _parent(self, o: dict):
        k = (_int(o.get("OBJTYP")), _int(o.get("ID")))
        p = self.objs.get(self.rel_up.get(k))
        if p is None:
            p = self.objs.get((_int(o.get("UNITTYP")), _int(o.get("UNITID"))))
        if p is None:
            p = self.objs.get(self.rel_sub.get(k))
        return p

    def station_of(self, key) -> dict | None:
        """Nesneden zincirle OBJLEVEL 5 (station) nesnesine; çözülemezse None."""
        cur = self.objs.get(key)
        seen = set()
        while cur is not None:
            k = (_int(cur.get("OBJTYP")), _int(cur.get("ID")))
            if k in seen:
                return None
            seen.add(k)
            if _int(cur.get("OBJLEVEL")) == hwtree.LVL_STATION:
                return cur
            cur = self._parent(cur)
        return None


def read_netpro(src, unknown=None, project_dirs: list[str] | None = None) -> NetPro:
    """Backup içinden NetPro bağlantıları + PC station'lar. Her proje (hOmSave7/CONN klasörü çifti) yalıtılır."""
    out = NetPro()
    index = {e.rel.lower(): e.rel for e in src.entries}
    stems: dict[str, str] = {}                          # prefix -> .s7p adı
    for low, rel in index.items():
        if low.endswith(".s7p"):
            pre, _, fn = rel.rpartition("/")
            stems.setdefault(pre, fn[:-4])
    conn: dict[str, dict] = {}                          # prefix -> {"vt": rel, "co": {n: {dosya: rel}}}
    hw: dict[str, dict[str, str]] = {}
    for low, rel in index.items():
        m = _CO.match(low)
        if m:
            pre = rel[:len(m.group(1))] if m.group(1) else ""
            conn.setdefault(pre, {"vt": None, "co": {}})["co"].setdefault(int(m.group(2)), {})[m.group(3)] = rel
            continue
        m = _VT.match(low)
        if m:
            pre = rel[:len(m.group(1))] if m.group(1) else ""
            conn.setdefault(pre, {"vt": None, "co": {}})["vt"] = rel
            continue
        m = _HS.match(low)
        if m:
            pre = rel[:len(m.group(1))] if m.group(1) else ""
            hw.setdefault(pre, {})[m.group(2)] = rel
    out.project_names = sorted(set(stems.values()))
    pc_code = _pc_code()
    art, typ = Counter(), Counter()
    for prefix in sorted(set(conn) | set(hw)):
        if project_dirs is not None and prefix not in project_dirs:
            continue
        try:
            _project(src, prefix, conn.get(prefix), hw.get(prefix), index, stems.get(prefix, ""), pc_code, out, art, typ,
                     unknown)
        except Exception as e:                           # proje bazında yalıtım
            _unk(unknown, prefix or "-", f"NetPro okunamadı: {type(e).__name__}", "", str(e)[:60])
    out.art_dist, out.type_dist = dict(art), dict(typ)
    return out


def _project(src, prefix, conn, hwdirs, index, proj_name, pc_code, out: NetPro, art: Counter, typ: Counter, unknown) -> None:
    h = _Hw(src, prefix, hwdirs, index, unknown) if hwdirs else None
    # PC station'lar (hOmSave7 OBJLEVEL 5, station OBJTYP = "PC station")
    pcs: dict[tuple[int, int], PcStation] = {}
    wincc_apps: list[tuple[PcStation, bool]] = []
    if h is not None:
        for (t, i), o in h.objs.items():
            if _int(o.get("OBJLEVEL")) == hwtree.LVL_STATION and t == pc_code:
                pcs[(t, i)] = PcStation(prefix, _s(o.get("NAME")), t, 0, f"{o['_rel']}: ID {i}")
        for (t, i), o in h.objs.items():                 # PC uygulamaları -> station
            kind = _app_kind(o) if "/ccs7pcxx/" in o["_rel"].lower() else ""
            if not kind:
                continue
            st = h.station_of((t, i))
            if st is not None:
                pc = pcs.get((_int(st.get("OBJTYP")), _int(st.get("ID"))))
                if pc is not None:
                    pc.apps.append(kind)
                    if kind == "wincc":
                        wincc_apps.append((pc, (t, i) in h.os_obj))
        if any(has for _, has in wincc_apps):               # ilişki bu projede okunabiliyor: OS'siz 'WinCC Appl.' = ES
            for pc, has in wincc_apps:
                pc.os_obj = bool(has) or bool(pc.os_obj)
    if conn is None:
        out.pc_stations += sorted(pcs.values(), key=lambda p: p.name)
        return
    vt_rows: dict[int, dict] = {}
    if conn["vt"]:
        for r in _rows(src, conn["vt"], unknown) or []:
            n = _int(r.get("ID"))
            if n is not None:
                vt_rows[n] = r
    elif conn["co"]:
        _unk(unknown, prefix or "-", "VERBTAB.DBF yok: bağlantı sayısı doğrulanamadı", "CONN/VERBTAB.DBF")
    per_station: dict[str, dict] = {}
    local_stations = {_s(o.get("NAME")).lower() for o in (h.objs.values() if h is not None else [])
                      if _int(o.get("OBJLEVEL")) == hwtree.LVL_STATION and _s(o.get("NAME"))}
    for n in sorted(set(conn["co"]) | set(vt_rows)):
        files = conn["co"].get(n, {})
        if not files and not (_int(vt_rows.get(n, {}).get("ANZVERB")) or 0):
            continue                                       # bağlantısı olmayan boş tablo
        ho = None
        if "homoverb" in files:
            ho = _rows(src, files["homoverb"], unknown)
        v4 = {_int(r.get("ID")): r for r in (_rows(src, files["homtabv4"], unknown) or [])} if "homtabv4" in files else {}
        v5 = {_int(r.get("ID")): r for r in (_rows(src, files["homtabv5"], unknown) or [])} if "homtabv5" in files else {}
        # sahip -> station
        st_name, st_type = "", None
        if h is not None and n in h.owner:
            key, _rrel = h.owner[n]
            st = h.station_of(key)
            if st is not None:
                st_name, st_type = _s(st.get("NAME")), _int(st.get("OBJTYP"))
                pk = (st_type, _int(st.get("ID")))
                if pk in pcs:
                    pcs[pk].n_connection_tables += 1
            else:
                _unk(unknown, _rrel, "bağlantı tablosu sahibi station'a bağlanamadı", "RELID 52", n)
        elif ho:
            _unk(unknown, files["homoverb"], "bağlantı tablosunun sahibi (HRELATI RELID 52) bulunamadı", "CO_%d" % n, n)
        # tutarlılık: VERBTAB.ANZVERB ↔ HOMOVERB kayıt sayısı
        anz = _int(vt_rows[n].get("ANZVERB")) if n in vt_rows else None
        if ho is not None or "homoverb" not in files:
            cnt = len(ho or [])
            if anz is not None and anz != cnt:
                out.consistent = False
                _unk(unknown, conn["vt"] or files.get("homoverb", prefix or "-"),
                     "VERBTAB.ANZVERB ile HOMOVERB kayıt sayısı tutmuyor", f"CO_{n}", f"ANZVERB={anz} kayıt={cnt}")
            elif anz is None and n not in vt_rows and cnt:
                _unk(unknown, files["homoverb"], "VERBTAB satırı yok: bağlantı sayısı doğrulanamadı", f"CO_{n}", cnt)
        # (HOMOVERB okunamadıysa tutarlılık hükmü verilmez)
        station_key = st_name or "-"                      # '-' = sahip station çözülemedi
        d = per_station.setdefault(station_key, {"tables": 0, "records": 0, "anzverb": 0, "_keys": set(), "project": prefix})
        d["tables"] += 1
        d["anzverb"] += anz or 0
        for r in ho or []:
            rid = _int(r.get("ID"))
            r4, r5 = v4.get(rid, {}), v5.get(rid, {})
            rp = _s(r5.get("REMPRJNAME"))
            ps = _s(r5.get("REMSSNAME"))
            if ps and ps.lower() in local_stations:
                same = True
            elif not rp or (proj_name and rp.lower() == proj_name.lower()):
                same = True
            elif ps and local_stations:
                same = False
            else:
                same = None
            c = Connection(
                station=st_name, name=_s(r.get("NAME")), partner_project=rp, partner_station=_s(r5.get("REMSSNAME")),
                local_project_same=same, type_code=_int(r.get("TYPE")), art_code=_int(r.get("ART")),
                source=f"{files['homoverb']}: ID {rid}", project=prefix, project_name=proj_name, table_id=n,
                partner_module=_s(r4.get("UN_MODNAME")), one_sided=_int(r.get("EINSEITIG")), station_type_code=st_type,
                local_id=_first_int((r,), ("LOCALID", "LOKID", "LID")),
                partner_id=_first_int((r, r5, r4), PARTNER_ID_FIELDS))
            if rid not in v4 and "homtabv4" in files or rid not in v5 and "homtabv5" in files:
                _unk(unknown, files["homoverb"], "HOMOVERB ID'si HOMTABV4/V5'te yok (partner bilgisi eksik)", f"CO_{n}", rid)
            out.connections.append(c)
            art[c.art_code] += 1
            typ[c.type_code] += 1
            d = per_station[station_key]
            d["records"] += 1
            d["_keys"].add((c.name.lower(), c.partner_project.lower(), c.partner_station.lower()))
    for k, d in per_station.items():
        d["unique"] = len(d.pop("_keys"))
        out.per_station_counts[k if k not in out.per_station_counts else f"{k} [{prefix}]"] = d
    out.pc_stations += sorted(pcs.values(), key=lambda p: p.name)


__all__ = ["APP_KINDS", "Connection", "PcStation", "NetPro", "read_netpro", "REL_CONN_OWNER", "OBJ_CONN_TABLE"]
