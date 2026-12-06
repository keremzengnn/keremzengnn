"""NetPro bağlantıları: kullanıcıya görünen tablo ve teyit maddeleri (rapor HTML/MD, Excel, envanter ortak).

Tablo: Station · Bağlantı adı · Partner (station / proje) · Aynı proje. ART / TYPE kodları gösterilmez (anlamı belgelenmemiş).
PC station listesi ana tabloda yok: 'PC station' etiketi doğrulanmadığı için yalnız teyit maddesinde.
"""
from __future__ import annotations

HEADERS = ["Station", "Bağlantı adı", "Partner (station / proje)", "Aynı proje"]
SOURCE_NOTE = "Kaynak: CONN/CO_*/HOMOVERB.DBF, HOMTABV4.DBF, HOMTABV5.DBF; bağlantı sayacı: CONN/VERBTAB.DBF."
LIST_MAX = 12            # teyit maddesinde gösterilen ad sayısı


def _same(v) -> str:
    return "-" if v is None else ("Evet" if v else "Hayır")


def _partner(c) -> str:
    st, pr = c.partner_station, c.partner_project
    return " / ".join(x for x in (st, pr) if x) or "-"


def rows(netpro) -> list[list[str]]:
    """Bağlantı satırları (station, ad, partner, aynı proje); aynı bağlantı birden çok tabloda ise tek satır."""
    if netpro is None:
        return []
    seen: set = set()
    out: list[list[str]] = []
    for c in netpro.connections:
        key = (c.project, c.station.lower(), c.name.lower(), c.partner_station.lower(), c.partner_project.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append([c.station or "-", c.name or "-", _partner(c), _same(c.local_project_same)])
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
                    f"{len(unknown_same)} bağlantıda partner proje adı doluyken yerel proje adı okunamadı, 'Aynı proje' sütunu '-' bırakıldı; "
                    "partner projeyi NetPro'da doğrula.", "CONN/CO_*/HOMTABV5.DBF"))
    if netpro.pc_stations:
        out.append(("PC station",
                    f"Backup'ta PC station olarak etiketlenen {len(netpro.pc_stations)} nesne okundu "
                    f"({_names(p.name for p in netpro.pc_stations)}); station türlerini HW Config / NetPro'da doğrula.",
                    "hOmSave7/*/HOBJECT1.DBF"))
    return out
