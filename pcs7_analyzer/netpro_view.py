"""NetPro bağlantıları: kullanıcıya görünen tablo ve teyit maddeleri (rapor HTML/MD, Excel, envanter ortak).

Tablo: Station · Bağlantı adı · ID (Local ID [→ Partner ID], 'W#16#xxxx') · Partner (station / proje) · Partner backup'ta (partner projesi
backup'taki bir .s7p; multiproject içindeki bağlantılar "Evet", backup dışındaki partner "Hayır").
ART kodu gösterilmez. TYPE yalnız data/hw_codes.json "netpro" içinde doğrulanmış koduysa 'Tür' olarak yazılır
('S7 connection fault-tolerant' / 'S7 connection'); Aktif (AUFBAU), Subnet (S7Netze) ve Partner ID (REMCONNID) de yalnız
doğrulanmış alandan (değer üretilmez). Ek sütunlar `rows(np, extended=True)` + `ext_headers(np)` ile; HEADERS 5 sütun kalır.
Partner: NetPro düzeni doğrulanmışsa station = HOMTABV4.UN_MODNAME (`partner_station_of`), NetPro biçimi `partner_netpro`.
Station arayüz / subnet bağları: `interface_rows`, `interface_summary` (HW sayfası / çizim).
PC station listesi ana tabloda yok: 'PC station' etiketi doğrulanmadığı için yalnız teyit maddesinde.
"""
from __future__ import annotations

HEADERS = ["Station", "Bağlantı adı", "ID", "Partner (station / proje)", "Partner backup'ta"]
SOURCE_NOTE = "Kaynak: CONN/CO_*/HOMOVERB.DBF, HOMTABV4.DBF, HOMTABV5.DBF; bağlantı sayacı: CONN/VERBTAB.DBF."
LIST_MAX = 12            # teyit maddesinde gösterilen ad sayısı


STRUCT_HEADERS = ["Proje", "Ağ tipi", "Subnet", "Node"]
UNKNOWN_MODULE = "netze"
UNKNOWN_REASON = "bilinmeyen subnet tipi"


def _structures(obj) -> list[tuple[str, object]]:
    """`an.net_structure`: NetStructure | {proje: NetStructure} | [(proje, NetStructure)] -> [(proje, NetStructure)]."""
    if obj is None:
        return []
    if isinstance(obj, dict):
        return [(str(k), v) for k, v in obj.items() if v is not None]
    if isinstance(obj, (list, tuple)):
        return [(str(p), s) for p, s in obj if s is not None]
    return [("", obj)]


def record_unknown(obj, unknown) -> int:
    """Çözülemeyen subnet tip kodları (kind 'OTHER', örn. 0x145101) -> unknown kaydı. Tekrar çağrılırsa aynı kayıt eklenmez.
    Dönüş: eklenen kayıt sayısı."""
    if unknown is None:
        return 0
    n = 0
    for _, s in _structures(obj):
        for x in getattr(s, "subnets", []):
            if x.kind != "OTHER":
                continue
            path = (x.source or getattr(s, "source", "") or "-").rsplit(": subnet", 1)[0] or "-"
            raw = f"0x{x.raw_type:06X}"
            if any(e.module == UNKNOWN_MODULE and e.path == path and e.reason == UNKNOWN_REASON and e.raw == raw
                   and e.where == f"subnet {x.subnet_id}" for e in unknown.entries):
                continue
            unknown.add(UNKNOWN_MODULE, path, UNKNOWN_REASON, f"subnet {x.subnet_id}", raw)
            n += 1
    return n


def structure_rows(obj) -> list[list]:
    """Kısa ağ yapısı tablosu: Proje · Ağ tipi · Subnet sayısı · Node sayısı. Yalnız tipi çözülen subnet'ler
    (çözülemeyenler `record_unknown` ile unknown kaydına gider). Subnet adı / IP yok."""
    out: list[list] = []
    for proj, s in _structures(obj):
        agg: dict[str, list[int]] = {}
        for x in getattr(s, "subnets", []):
            if x.kind == "OTHER":
                continue
            a = agg.setdefault(x.type_name, [0, 0])
            a[0] += 1
            a[1] += x.node_count
        for typ, (ns, nn) in sorted(agg.items()):
            out.append([proj or "-", typ, ns, nn])
    return out


def collect_structure(src, project_dirs, unknown=None) -> dict:
    """analyze için: proje klasörü başına `parsers.netze.read_structure`; boş / okunamayan projeler alınmaz,
    çözülemeyen tip kodları unknown'a yazılır. Dönüş {proje klasörü: NetStructure} (boşsa {})."""
    from .parsers.netze import read_structure
    out: dict = {}
    for pd in project_dirs:
        try:
            s = read_structure(src, pd, unknown)
        except Exception as e:  # noqa: BLE001 - ağ yapısı okunamazsa analiz durmaz
            if unknown is not None:
                unknown.add(UNKNOWN_MODULE, pd or "-", f"ağ yapısı okunamadı ({type(e).__name__})")
            continue
        if s.subnets:
            out[pd.rsplit("/", 1)[-1] or "-"] = s
    record_unknown(out, unknown)
    return out


def _same(v) -> str:
    return "-" if v is None else ("Evet" if v else "Hayır")


def partner_station_of(c) -> str:
    """Partner station adı: NetPro düzeni doğrulanmışsa (partner_object dolu) HOMTABV4.UN_MODNAME, yoksa eski alan."""
    return str(getattr(c, "partner_station_name", "") or getattr(c, "partner_station", "") or "")


def _partner(c) -> str:
    st, pr = partner_station_of(c), c.partner_project
    txt = " / ".join(x for x in (st, pr) if x)
    if not txt and getattr(c, "local_project_same", None) is True:
        return "aynı proje (station adı NetPro'da yok)"
    return txt or "-"


def partner_netpro(c) -> str:
    """NetPro 'Partner' sütunu biçimi: 'proje / station / uygulama veya CPU' (H CPU çifti iki parça). Doğrulanmış alan yoksa
    `_partner` ile aynı."""
    obj = str(getattr(c, "partner_object", "") or "")
    st = str(getattr(c, "partner_station_name", "") or "")
    if not obj or not st:
        return _partner(c)
    parts = [c.partner_project, st] + [p.strip() for p in obj.split("/") if p.strip()]
    return " / ".join(p for p in parts if p)


def type_text(c) -> str:
    return str(getattr(c, "conn_type_name", "") or "")


def active_text(c) -> str:
    a = getattr(c, "active", None)
    return "" if a is None else ("Evet" if a else "Hayır")


def subnet_text(c) -> str:
    return str(getattr(c, "subnet", "") or "")


def _key(c) -> tuple:
    return (c.project, c.station.lower(), c.name.lower(), partner_station_of(c).lower(), c.partner_project.lower(),
            getattr(c, "local_id", None))


_MERGE = ("conn_type_name", "active", "subnet", "subnet_kind", "partner_id", "partner_object", "partner_station_name")


def unique(conns) -> list:
    """Aynı bağlantı (H CPU'larının iki tablosu gibi) tek kayıt; ilk kayıtta boş kalan doğrulanmış alanlar (subnet …) diğer
    kopyadan tamamlanır (yeni nesne; kaynak listesi değişmez)."""
    import copy
    out: dict = {}
    for c in conns:
        k = _key(c)
        if k not in out:
            out[k] = c
            continue
        cur = out[k]
        miss = [f for f in _MERGE if getattr(cur, f, None) in (None, "") and getattr(c, f, None) not in (None, "")]
        if miss:
            cur = copy.copy(cur)
            for f in miss:
                setattr(cur, f, getattr(c, f))
            out[k] = cur
    return list(out.values())


def _hex(v) -> str:
    return "" if v is None or v < 0 else f"W#16#{v:04X}"


def id_text(c) -> str:
    """STEP 7 gösterimi: 'W#16#0001' (local ID) ya da 'W#16#0001 → W#16#0002' (local → partner ID); ID okunamadıysa ''."""
    loc, par = _hex(getattr(c, "local_id", None)), _hex(getattr(c, "partner_id", None))
    return f"{loc} → {par}" if loc and par else loc or par


def _in_backup(c, names: set) -> str:
    """Partner backup'ta: aynı proje ya da partner proje adı backup'taki bir .s7p -> Evet; partner proje adı dolu ve
    backup'ta yok -> Hayır; okunamadı -> '-'."""
    if c.local_project_same is True or (c.partner_project and c.partner_project.casefold() in names):
        return "Evet"
    if c.partner_project and names:
        return "Hayır"
    return _same(c.local_project_same)


def ext_headers(netpro) -> list[str]:
    """Doğrulanmış NetPro alanlarından verisi olan ek sütunlar (Tür / Aktif / Subnet); veri yoksa []."""
    if netpro is None:
        return []
    conns = list(getattr(netpro, "connections", None) or [])
    return [h for h, fn in EXT_FIELDS if any(fn(c) for c in conns)]


EXT_FIELDS = (("Tür", type_text), ("Aktif", active_text), ("Subnet", subnet_text))
EXT_HEADERS = [h for h, _ in EXT_FIELDS]


def rows(netpro, extended: bool = False) -> list[list[str]]:
    """Bağlantı satırları (station, ad, ID, partner, aynı proje); aynı bağlantı birden çok tabloda ise tek satır.
    extended=True: sona `ext_headers(netpro)` sütunları eklenir (başlık: HEADERS + ext_headers(netpro))."""
    if netpro is None:
        return []
    names = {str(n).casefold() for n in (getattr(netpro, "project_names", None) or [])}
    ext = [fn for h, fn in EXT_FIELDS if h in ext_headers(netpro)] if extended else []
    out: list[list[str]] = []
    for c in unique(netpro.connections):
        out.append([c.station or "-", c.name or "-", id_text(c), _partner(c), _in_backup(c, names)] + [fn(c) for fn in ext])
    out.sort(key=lambda r: (r[0].lower(), r[1].lower()))
    return out


IFACE_HEADERS = ["Station", "Modül", "Arayüz", "Subnet", "Subnet tipi"]
_KIND_TEXT = {"ETH": "Industrial Ethernet", "PB": "PROFIBUS", "MPI": "MPI"}


def _iface_subnet(i) -> str:
    """'Ad' ya da multiproject adı farklıysa 'Ad (Ethernet-wide(1))'; bağlı değilse 'bağlı değil'."""
    if i.subnet_id is None:
        return "bağlı değil"
    if not i.subnet:
        return ""
    return f"{i.subnet} ({i.mp_subnet})" if i.mp_subnet and i.mp_subnet != i.subnet else i.subnet


def interface_rows(netpro) -> list[list[str]]:
    """Station modüllerinin subnet bağları (HW sayfası için): Station · Modül · Arayüz · Subnet · Subnet tipi.
    Kaynak S7Netze (lnk rol 65 / 9 / 11); DP slave / IO device arayüzleri yok. IP / MAC / adres yazılmaz."""
    if netpro is None:
        return []
    out = []
    for i in getattr(netpro, "interfaces", None) or []:
        out.append([i.station, i.module, i.interface or "-", _iface_subnet(i) or "-", _KIND_TEXT.get(i.kind, i.kind or "-")])
    out.sort(key=lambda r: (r[0].casefold(), r[1].casefold(), r[2].casefold()))
    return out


def interface_summary(netpro, station: str, limit: int = 6) -> str:
    """Station kutusu / HW satırı için kısa özet: 'CP_A: NetA · CPU_A DP: PROFIBUS(1)'; yalnız subnet'e
    bağlı arayüzler. Veri yoksa ''."""
    if netpro is None or not hasattr(netpro, "station_interfaces"):
        return ""
    parts = []
    for i in netpro.station_interfaces(station):
        if i.subnet_id is None or not i.subnet:
            continue
        lab = f"{i.module} {i.interface}" if i.interface else i.module
        t = f"{lab}: {i.subnet}"
        if t not in parts:
            parts.append(t)
    s = " · ".join(parts[:limit])
    return s + (f" (+{len(parts) - limit})" if len(parts) > limit else "")


def _names(items) -> str:
    items = sorted({str(i) for i in items})
    s = ", ".join(items[:LIST_MAX])
    return s + (f" (+{len(items) - LIST_MAX})" if len(items) > LIST_MAX else "")


def confirm_items(netpro) -> list[tuple[str, str, str]]:
    """[(konu, aksiyon, nerede)] -> 'Teyit edilecek noktalar'. Belirsizlik dili yok: ne yapılacağı yazılır."""
    if netpro is None:
        return []
    out: list[tuple[str, str, str]] = []
    zero = [s for s, d in netpro.per_station_counts.items() if d.get("anzverb", 0) == 0 and d.get("records", 0) > 0]
    other = [s for s, d in netpro.per_station_counts.items()
             if d.get("anzverb", 0) != 0 and d.get("anzverb", 0) != d.get("records", 0)]
    if zero:
        out.append(("NetPro bağlantı sayacı",
                    f"{len(zero)} station'ın bağlantı tablosunda sayaç 0 görünüyor, kayıtlar listelendi: {_names(zero)}. "
                    "Bağlantı sayısını NetPro'da karşılaştır.", "CONN/VERBTAB.DBF"))
    if other:
        out.append(("NetPro bağlantı sayacı",
                    f"{len(other)} station'da bağlantı sayacı ile kayıt sayısı farklı, kayıtlar listelendi: {_names(other)}. "
                    "Bağlantı sayısını NetPro'da karşılaştır.", "CONN/VERBTAB.DBF"))
    unresolved = [c for c in netpro.connections if not c.station]
    if unresolved:
        out.append(("NetPro bağlantı sahibi",
                    f"{len({(c.project, c.table_id) for c in unresolved})} bağlantı tablosunun sahibi station bulunamadı "
                    f"({len(unresolved)} bağlantı '-' station altında listelendi); station adlarını NetPro'da doğrula.",
                    "hOmSave7/*/HRELATI1.DBF"))
    unknown_same = [c for c in netpro.connections if c.local_project_same is None]
    if unknown_same:
        out.append(("NetPro partner projesi",
                    f"{len(unknown_same)} bağlantıda partner proje adı doluyken yerel proje adı okunamadı, 'Partner backup\'ta' sütunu '-' bırakıldı; "
                    "partner projeyi NetPro'da doğrula.", "CONN/CO_*/HOMTABV5.DBF"))
    unread = [p.name for p in netpro.pc_stations if not (getattr(p, "apps", None) or [])]
    if unread:     # uygulaması okunan PC'nin rolü belli (istasyon sayılarına girdi); yalnız okunamayanlar teyit edilir
        out.append(("PC station",
                    f"{len(unread)} PC station'ın uygulaması (WinCC Appl. / Client / PH …) HW Config'ten okunamadı: "
                    f"{_names(unread)}. Rolünü ve istasyon sayısına girip girmediğini NetPro'da doğrula.",
                    "hOmSave7/*/HOBJECT1.DBF"))
    return out
