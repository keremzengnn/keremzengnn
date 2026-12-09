"""NetPro bağlantıları: kullanıcıya görünen tablo ve teyit maddeleri (rapor HTML/MD, Excel, envanter ortak).

Tablo: Station · Bağlantı adı · ID (Local ID [→ Partner ID], 'W#16#xxxx') · Partner (station / proje) · Partner backup'ta (partner projesi
backup'taki bir .s7p; multiproject içindeki bağlantılar "Evet", backup dışındaki partner "Hayır").
ART / TYPE kodları gösterilmez (anlamı belgelenmemiş). Partner ID yalnız dosyada alan varsa yazılır (değer üretilmez).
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


def _partner(c) -> str:
    st, pr = c.partner_station, c.partner_project
    return " / ".join(x for x in (st, pr) if x) or "-"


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


def rows(netpro) -> list[list[str]]:
    """Bağlantı satırları (station, ad, ID, partner, aynı proje); aynı bağlantı birden çok tabloda ise tek satır."""
    if netpro is None:
        return []
    names = {str(n).casefold() for n in (getattr(netpro, "project_names", None) or [])}
    seen: set = set()
    out: list[list[str]] = []
    for c in netpro.connections:
        key = (c.project, c.station.lower(), c.name.lower(), c.partner_station.lower(), c.partner_project.lower(),
               getattr(c, "local_id", None))
        if key in seen:
            continue
        seen.add(key)
        out.append([c.station or "-", c.name or "-", id_text(c), _partner(c), _in_backup(c, names)])
    out.sort(key=lambda r: (r[0].lower(), r[1].lower()))
    return out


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
    if netpro.pc_stations:
        labels = {"wincc": "WinCC Appl.", "wincc_ref": "WinCC Appl. Ref.", "ph": "Process Historian"}
        by_app: dict[str, list[str]] = {}
        for p in netpro.pc_stations:
            for a in sorted(set(getattr(p, "apps", None) or [])) or ["-"]:
                by_app.setdefault(labels.get(a, "uygulama okunamadı"), []).append(p.name)
        apps = "; ".join(f"{k}: {_names(v)}" for k, v in sorted(by_app.items()))
        out.append(("PC station",
                    f"HW Config'te {len(netpro.pc_stations)} PC station var ({apps}); ES / OS / PH rollerini ve PC "
                    "sayısını NetPro'da doğrula.", "hOmSave7/*/HOBJECT1.DBF"))
    return out
