"""FAZ 1: kullanıcıya görünen çıktılarda belirsizlik dili yok.

Ana tablolar yalnız doğrulanmış bilgiyi taşır. Doğrulanamayan her şey çıktının sonunda tek "Teyit edilecek noktalar"
bölümünde, aksiyon cümlesi olarak durur. Dahili güven modeli (`Confidence`) ve geliştirici tanı dosyaları (yapi_tanisi,
blockmap_tanisi, unknown.log, log.txt, findings.json'daki `confidence`) bu kuraldan muaftır.

Sözleşme (render katmanları buna dayanır):
- `ConfirmItem`: konu + aksiyon cümlesi (+ nerede).
- `collect(an)`: Analysis'ten teyit maddeleri (analiz tarafı doldurur).
- `HEADING`: bölüm / sayfa başlığı. Yasak kalıp kontrolü (`qa`) bu bölümü hariç tutar.
- `FORBIDDEN`: teyit bölümü dışında kullanıcı çıktısında geçmeyecek kalıplar (tek tanım; qa bunu kullanır).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

HEADING = "Teyit edilecek noktalar"      # HTML / MD / Word başlığı ve index.html bağlantı metni
SHEET_ANALYSIS = "Teyit_Edilecekler"     # rapor.xlsx sayfası
SHEET_INVENTORY = "Teyit edilecekler"    # envanter.xlsx sayfası

FORBIDDEN = re.compile(
    r"çıkarım|\baday\b|teyit edilmeli|teyit edilecek(?! noktalar)|heuristic|ham tarama|tahmini|"
    r"\(çıkarım\)|güven\s*:\s*(low|düşük)|\w\?(?=[\s,;)]|$)|"
    r"AS STOP|\[metin kalitesi düşük\]|\[farklı sürüm\]",
    re.IGNORECASE,
)


OWNER_CUSTOMER, OWNER_SIEMENS, OWNER_TEAM = "Müşteri", "Siemens", "Ekip"
OWNERS = (OWNER_CUSTOMER, OWNER_SIEMENS, OWNER_TEAM)      # gösterim sırası


@dataclass(frozen=True)
class ConfirmItem:
    topic: str          # kısa konu (ör. "OS projeleri", "AS 1 donanım")
    action: str         # aksiyon cümlesi: ne yapılacak / kimden istenecek
    where: str = ""     # isteğe bağlı: dosya / sayfa / varlık adı
    owner: str = ""     # aksiyon sahibi (OWNERS); `consolidate` doldurur
    key: str = ""       # konu anahtarı (rapor / envanter / teklif aynı konuyu aynı anahtarla sayar)


def is_clean(text: str) -> bool:
    """Kullanıcıya görünen metinde yasak kalıp yok mu (teyit bölümü dışında)."""
    return FORBIDDEN.search(text or "") is None


def _fix(text: str) -> str:
    """Cümleyi temizle: çift boşluk, sondaki nokta eksikliği."""
    t = " ".join((text or "").split())
    return t if not t or t[-1] in ".!" else t + "."


def _finding_items(an) -> list[ConfirmItem]:
    """Doğrulanamayan (LOW) bulgular: aksiyon = confirm_action, yoksa check aksiyonu, yoksa genel kontrol cümlesi."""
    from .checks import action_for
    from .readiness import unverified_findings
    out = []
    for f in unverified_findings(an):
        topic = f.title + (f" · {f.scope}" if f.scope else "")
        act = f.confirm_action or action_for(f.check_id)[0] or f"{topic} için bulguyu kaynak dosyada kontrol et ve doğrula"
        where = f.sources[0] if f.sources else ""
        out.append(ConfirmItem(topic, _fix(act), where))
    return out


def _not_checked_items(an) -> list[ConfirmItem]:
    from .checks import get_check
    out = []
    for cid, why in an.not_checked:
        if why.startswith("hata:") or "implement edilmedi" in why:      # dahili durum: kullanıcıya aksiyon değil
            continue
        try:
            title = get_check(cid).title
        except KeyError:
            title = cid
        out.append(ConfirmItem(f"Kontrol edilemedi: {title}",
                               _fix(f"{why}; bu veriyi iste ve analizi tekrarla"), cid))
    return out


def _situation_items(an) -> list[ConfirmItem]:
    """Bulgu olmayan belirsizlikler: sürüm, eşleme, OS rolü / kopya, HW export."""
    from .model import Confidence
    out = []
    if an.pcs7_family is None and (an.discovery.projects or an.os_projects):
        out.append(ConfirmItem("PCS 7 sürümü", "Mevcut PCS 7 sürümünü SIMATIC Manager proje özelliklerinden veya Installed Software export'undan teyit et.",
                               "proje dosyaları"))
    elif an.pcs7_family and an.pcs7_family_confidence != Confidence.HIGH.value:
        out.append(ConfirmItem("PCS 7 sürümü", f"PCS 7 sürümünü ({an.pcs7_family}) SIMATIC Manager proje özelliklerinden veya Installed Software export'undan teyit et.",
                               "proje dosyaları"))
    unread = sorted(s.name for s in getattr(an, "stations", []) or [] if getattr(s, "hw_unread", False))
    if unread:     # station HOBJECT1'den biliniyor (sayıya girer), HW verisi yok
        out.append(ConfirmItem("Hardware", f"{len(unread)} station'ın HW'si backup'ta okunamadı (.s7h yok): "
                               f"{', '.join(unread[:8])}" + (f" (+{len(unread) - 8})" if len(unread) > 8 else "")
                               + ". HW Config export'unu (.cfg) veya hOmSave7/s7hstatx altındaki s7h dosyalarını iste.",
                               "hOmSave7/s7hstatx"))
    from .quality import is_filled, is_ob_only
    # Eşleme ancak ID zinciri (S7 program -> CPU -> station) kurulamadıysa sorulur; zincir tam ise çözülmüştür
    unsure = [b for b in an.as_folders if is_filled(b) and b.mapping_confidence != Confidence.HIGH.value
              and not str(getattr(b, "mapping", "")).startswith("ID zinciri")]
    weak = sorted({b.as_label for b in unsure if not is_ob_only(b)})
    weak_ob = sorted({b.as_label for b in unsure if is_ob_only(b)})
    if weak_ob:
        out.append(ConfirmItem("Yalnız OB içeren block klasörleri",
                               "Yalnız OB içeren klasörlerin AS'e ait olduğunu HW Config / NetPro'dan doğrula: "
                               f"{', '.join(weak_ob[:8])}" + (f" (+{len(weak_ob) - 8})." if len(weak_ob) > 8 else "."), "ombstx"))
    if weak:
        out.append(ConfirmItem("Block klasörü ↔ AS eşlemesi",
                               f"Block klasörlerinin AS'e ait olduğunu HW Config / NetPro'dan doğrula: {', '.join(weak[:8])}"
                               + (f" (+{len(weak) - 8})." if len(weak) > 8 else "."), "ombstx"))
    # library projesindeki OS (role == "library") rolü belli: master data, soru yok
    noted = sorted({f"{o.info.name} ({o.role_note})" for o in an.os_projects if o.role_note and o.role != "library"})
    if noted:
        out.append(ConfirmItem("OS rolleri", f"Şu OS projelerinin rolünü müşteriden teyit et: {'; '.join(noted[:6])}.", "wincproj"))
    # Rolü dosyadan (SETTINGS.OM) veya addan belirlenebilen OS için soru yok: yalnız belirlenemeyenler (role_note) sorulur
    return out


_CALLERS_TOPIC = re.compile(r"\b(FB|FC)\d+\b")


def is_plain_action(an, it: ConfirmItem) -> bool:
    """Teyit değil, düz aksiyon / çözülmüş bilgi mi? (Aksiyon tablosunda zaten var ya da kaynaktan doğrulanmış.)

    - Custom block'ta "Çağıran FC/OB'leri ... kaynak kodda kontrol et; recompile sonrası fonksiyon testi yap" (aksiyon).
    - "STEP 7 (ASxx) sürümü ... doğrula": değer HW Config export'undan (.cfg) okunmuşsa kesin.
    - "S7 program ... CPU / station eşlemesini doğrula": ID zinciri tam (station bulundu) ise çözülmüş.
    """
    if it.action.startswith("Çağıran FC/OB'leri") and _CALLERS_TOPIC.search(it.topic):
        return True
    if it.topic.startswith("STEP 7 (") and it.where.lower().endswith(".cfg"):
        return True
    if it.topic.startswith("S7 program ") and getattr(an, "blockmap", None) is not None and it.where:
        lk = an.blockmap.for_folder(it.where)
        return lk is not None and lk.station_id is not None
    return False


def prune(an, items) -> list[ConfirmItem]:
    """`is_plain_action` maddelerini ayıklar (rapor katmanı maddeleri için; `report.confirm_items` çağırır)."""
    return [i for i in items if not is_plain_action(an, i)]


def collect(an) -> list[ConfirmItem]:
    """Analysis'ten teyit maddeleri; deterministik sıra, (topic, action) tekrarsız. Boş liste = teyit edilecek nokta yok.

    Kaynaklar: doğrulanamayan (LOW) bulgular, kontrol edilemeyen check'ler, bulgu olmayan belirsizlikler
    (sürüm / eşleme / OS rolü / eşleşmeyen kopya / HW export) ve `an.open_items`.
    """
    items = (_finding_items(an) + _not_checked_items(an) + _situation_items(an)
             + [ConfirmItem("Açık konu", _fix(x), "") for x in an.open_items])
    seen, out = set(), []
    for it in prune(an, items):
        key = (it.topic, it.action)
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


# ---------------------------------------------------------------------------
# Birleştirme (consolidate): aynı konunun maddeleri tek madde, aksiyon sahibine göre gruplu
# ---------------------------------------------------------------------------
# Kullanıcı isteği (2026-12-10): 'Teyit edilecek noktalar' 20 maddeye çıkıyor, okunmuyor. Kurallar:
# (a) aynı konunun maddeleri (birden çok AS, rapor + envanter + teklif tekrarı) tek madde, AS listesi sonda;
# (b) aynı anlama gelen madde tek; (c) ana tabloda zaten yazan / çözülmüş bilgi sorulmaz (`is_plain_action`, library OS rolü);
# (d) madde başına kısa aksiyon cümlesi; (e) müşteriden istenecek veri kaybolmaz (merge = bilgi birleştirir, atmaz).
# `collect` ham liste verir; render katmanları (rapor / envanter / teklif) `consolidate` çağırır.

_SENT = re.compile(r"(?<=[a-zçğıöşü0-9)])\.\s+(?=[A-ZÇĞİÖŞÜ])")
_GENERIC_TOPICS = {"Açık konu", "Uyarı", "Backup yapısı"}      # her biri ayrı bir konu: konu adıyla birleştirilmez


def _sentences(text: str) -> list[str]:
    return [x.strip().rstrip(".") for x in _SENT.split((text or "").strip()) if x.strip()]


def _join_actions(actions) -> str:
    """Cümleleri tekrarsız birleştirir (bilgi kaybolmaz)."""
    seen, out = set(), []
    for a in actions:
        for s in _sentences(a):
            if s.lower() not in seen:
                seen.add(s.lower())
                out.append(s)
    return _fix(". ".join(out))


def _scope(topic: str) -> tuple[str, str]:
    base, _, sc = topic.partition(" · ")
    return base, sc


def _first_where(items) -> str:
    return next((i.where for i in items if i.where), "")


def _uniq(seq) -> list:
    return list(dict.fromkeys(x for x in seq if x))


def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _scope_list(names, n: int = 12) -> str:
    names = sorted(dict.fromkeys(names), key=_natural)
    return ", ".join(names[:n]) + (f" (+{len(names) - n})" if len(names) > n else "")


def _scoped_merge(items: list[ConfirmItem], topic: str, key: str, owner: str) -> ConfirmItem:
    """Aynı cümle her AS için tekrarlanıyorsa tek cümle + AS listesi; farklıysa cümleler birleşir."""
    scopes = [_scope(i.topic)[1] for i in items]
    if all(scopes):
        norm: dict[str, list[str]] = {}
        for i, sc in zip(items, scopes):
            norm.setdefault(i.action.replace(sc, "{}"), []).append(sc)
        names = _scope_list(scopes)
        if len(norm) == 1:
            act = next(iter(norm))
            act = act.replace("{}", names) if "{}" in act else f"{_fix(act).rstrip('.')}. AS: {names}."
            return ConfirmItem(topic, _fix(act), _first_where(items), owner, key)
        acts = [a.replace("{}", "").lstrip(": ").strip() for a in norm]
        return ConfirmItem(topic, _fix(_join_actions(acts).rstrip(".") + f". AS: {names}."), _first_where(items), owner, key)
    return ConfirmItem(topic, _join_actions(i.action for i in items), _first_where(items), owner, key)


def _merge_default(items, topic, key, owner):
    if len(items) == 1:
        i = items[0]
        sc = _scope(i.topic)[1]
        act = i.action[len(sc) + 2:] if sc and i.action.startswith(f"{sc}: ") else i.action     # konu zaten ' · AS01' taşıyor
        if act is not i.action:
            act = ("İ" if act[:1] == "i" else act[:1].upper()) + act[1:]
        return ConfirmItem(i.topic, act, i.where, owner, key)
    return _scoped_merge(items, topic, key, owner)


def _b_sw_license(items, topic, key, owner):
    """Kurulu yazılım / sürüm / lisans: aynı üç kaynak (Installed Software, ALM License keys, PCS 7 License Information)
    istenir; hangi bilgilerin bunlarla doğrulanacağı tek cümlede."""
    topics = [i.topic for i in items]
    src: list[str] = []
    clause = []
    for i in items:
        head = i.action.split(":", 1)[0]
        if i.topic in ("Açık konu", "Yazılım / lisans") and "verilmedi" in head:     # 'X export'u verilmedi / Y export'u verilmedi: ...'
            if re.search(r"Installed Software[^/]*verilmedi", head):
                src.append("Installed Software")
            if re.search(r"ALM[^/]*verilmedi", head):
                src.append("ALM License keys")
        else:
            clause.append(i.action)
    ctext = " ".join(clause)
    if "Installed Software" in ctext:
        src.append("Installed Software")
    if re.search(r"\bALM\b", ctext):
        src.append("ALM License keys")
    if "License Information" in ctext:
        src.append("PCS 7 License Information")
    order = ["Installed Software", "ALM License keys", "PCS 7 License Information"]
    src = [s for s in order if s in src]
    ver = [t for t in topics if t in ("PCS 7 sürümü", "PCS 7 versiyonu", "WinCC versiyonu")]
    fam = next((m.group(1) for i in items if i.topic == "PCS 7 sürümü"
                for m in [re.search(r"\((V\d[\d.]*)\)", i.action)] if m), "")
    what = []
    if ver or "Installed Software" in src:
        what.append("kurulu STEP 7 / CFC / SFC / WinCC / PCS 7 sürümü" + (f" (backup'tan {fam} görünüyor)" if fam else ""))
    if "ALM License keys" in src or any("lisans" in t.lower() for t in topics):
        what.append("mevcut lisanslar")
    if any(t.startswith("OS PO") for t in topics):
        what.append("OS PO sayısı")
    if any(t.startswith("SFC Visualization") for t in topics):
        what.append("SFC Visualization lisans adedi")
    if any(t.startswith("Add-on") for t in topics):
        what.append("add-on (Modbus TCP vb.) lisans durumu")
    what = _uniq(what)
    if src:
        act = (", ".join(src[:-1]) + " ve " + src[-1] if len(src) > 1 else src[0]) + " çıktısını iste"
        if what:
            act += f"; {', '.join(what[:-1]) + ' ve ' + what[-1] if len(what) > 1 else what[0]} bunlarla doğrulanır"
    else:
        act = f"{', '.join(what) or 'Mevcut sürüm ve lisans bilgisini'} müşteriden iste"
    return ConfirmItem(topic, _fix(act), _first_where(items), owner, key)


def _b_authors(items, topic, key, owner):
    codes, scopes = [], []
    for i in items:
        m = re.search(r"\(([^()]+)\)", i.action)
        if m and re.search(r"author", i.action, re.I):
            codes += [c.strip() for c in m.group(1).split(",") if c.strip()]
        m2 = re.search(r"AS:\s*(.+?)\.?$", i.action)
        if m2:
            scopes += [c.strip() for c in m2.group(1).split(",") if c.strip()]
    if not codes:
        return _merge_default(items, topic, key, owner)
    codes = sorted(dict.fromkeys(codes))
    act = (f"Author kodlarının ({', '.join(codes[:10])}{f' +{len(codes) - 10}' if len(codes) > 10 else ''}) integratör mi "
           "Siemens add-on mu olduğunu müşteriden doğrula")
    if scopes:
        act += f". AS: {_scope_list(scopes)}"
    return ConfirmItem(topic, _fix(act), _first_where(items), owner, key)


def _b_halef(items, topic, key, owner):
    mlfb = [re.sub(r"^Halef:\s*", "", i.topic) for i in items]
    more = f" +{len(mlfb) - 8}" if len(mlfb) > 8 else ""
    return ConfirmItem(topic, _fix(f"Released Modules listesinde olmayan MLFB'ler için ({', '.join(mlfb[:8])}{more}) halef modülü "
                                   "Siemens'ten teyit al; yeni MLFB teklife eklenmedi"), _first_where(items), owner, key)


def _b_team_fill(items, topic, key, owner):
    parts = []
    if any(i.topic == "PO paketleri" for i in items):
        parts.append("PO paket seçimi ve adedi (PO sayıları Dayanak'ta)")
    if any(i.topic == "Yolculuk" for i in items):
        parts.append("yolculuk satırı (müşteri lokasyonu ve kişi sayısı)")
    return ConfirmItem(topic, _fix(f"{' ve '.join(parts)} ekip tarafından doldurulur"), _first_where(items), owner, key)


def _b_longest(items, topic, key, owner):
    """Aynı konunun farklı ifadeleri: en bilgili cümle kalır, AS listesi eklenir."""
    best = max(items, key=lambda i: len(i.action))
    scopes = [_scope(i.topic)[1] for i in items if _scope(i.topic)[1]]
    act = best.action
    if scopes and "AS:" not in act:
        act = _fix(act).rstrip(".") + f". AS: {_scope_list(scopes)}."
    return ConfirmItem(topic, _fix(act), _first_where(items), owner, key)


def _b_join(items, topic, key, owner):
    if len(items) == 1:
        i = items[0]
        return ConfirmItem(topic, i.action, i.where, owner, key)
    return ConfirmItem(topic, _join_actions(i.action for i in items), _first_where(items), owner, key)


@dataclass(frozen=True)
class _Concept:
    key: str
    topic: str                  # birleşmiş maddenin konusu
    owner: str
    test: object                # (ConfirmItem) -> bool
    build: object = _merge_default


def _topic_is(*names):
    return lambda i: _scope(i.topic)[0] in names


def _topic_re(pat: str):
    rx = re.compile(pat)
    return lambda i: rx.search(_scope(i.topic)[0]) is not None


_PARTIAL_V10 = re.compile(r"kısmen V10|kısmi V10|V10 library block")
_MISSING_SW = re.compile(r"(Installed Software|ALM)[^:]* export'u verilmedi")
_SW_TOPICS = ("PCS 7 sürümü", "PCS 7 versiyonu", "WinCC versiyonu", "Yazılım / lisans", "Mevcut lisanslar",
              "SFC Visualization lisansı", "Lisans: upgrade paketi / tam lisans", "Add-on lisansı")

_CONCEPTS: tuple[_Concept, ...] = (
    _Concept("partial_v10", "Kısmi V10 geçişi", OWNER_CUSTOMER,
             lambda i: _scope(i.topic)[0] == "Karışık library versiyonları" or bool(_PARTIAL_V10.search(i.action)), _b_longest),
    _Concept("sw_license", "Kurulu yazılım ve lisans bilgisi", OWNER_CUSTOMER,
             lambda i: (_scope(i.topic)[0] in _SW_TOPICS or i.topic.startswith("OS PO")
                        or (i.topic == "Açık konu" and bool(_MISSING_SW.search(i.action)))), _b_sw_license),
    _Concept("hardware", "Hardware", OWNER_TEAM,
             lambda i: i.topic == "Hardware" or (i.topic == "Açık konu" and "HW ağacında doğrulanamayan" in i.action), _b_join),
    _Concept("f_io_export", "F-I/O HW export", OWNER_CUSTOMER, _topic_is("F-I/O HW export")),
    _Concept("authors", "Block author'ları", OWNER_CUSTOMER, _topic_is("Block author'ları"), _b_authors),
    _Concept("know_how", "Know-how protection", OWNER_CUSTOMER, _topic_is("Know-how protection")),
    _Concept("min_po", "Minimum PO (bellek)", OWNER_TEAM, _topic_re(r"^Minimum PO")),
    _Concept("xref", "Çağıran block'lar", OWNER_TEAM, _topic_is("Çağıran block'lar"), _b_join),
    _Concept("netpro_counter", "NetPro bağlantı sayacı", OWNER_TEAM, _topic_is("NetPro bağlantı sayacı"), _b_join),
    _Concept("os_roles", "OS rolleri", OWNER_CUSTOMER, _topic_is("OS rolleri")),
    _Concept("os_language", "OS / PC dili", OWNER_CUSTOMER, _topic_is("OS / PC dili")),
    _Concept("halef", "Halef modül", OWNER_SIEMENS, _topic_re(r"^Halef:"), _b_halef),
    _Concept("team_fill", "Teklif satırları (ekip)", OWNER_TEAM, lambda i: i.topic in ("PO paketleri", "Yolculuk"), _b_team_fill),
    _Concept("pc_renewal", "PC yenileme", OWNER_CUSTOMER, _topic_is("PC yenileme")),
    _Concept("f_systems", "S7 F Systems", OWNER_SIEMENS, _topic_is("S7 F Systems")),
    _Concept("cfc_chart_count", "Chart sayısı", OWNER_TEAM, _topic_is("Chart sayısı"), _b_join),
)

_OWNER_SIEMENS = re.compile(r"Siemens'ten|Siemens desteğ|Siemens'e\b|SIOS|Compatibility Tool", re.I)
_OWNER_CUSTOMER = re.compile(r"müşteri|proje sahibi|iste\b|istenmeli|verilmedi", re.I)


def owner_of(it: ConfirmItem) -> str:
    """Aksiyon sahibi: açık ifade (Siemens'ten / müşteriden) yoksa Ekip (kendi kontrolü)."""
    if it.owner in OWNERS:
        return it.owner
    t = f"{it.topic} {it.action}"
    if _OWNER_SIEMENS.search(t) and not re.search(r"müşteri", t, re.I):
        return OWNER_SIEMENS
    return OWNER_CUSTOMER if _OWNER_CUSTOMER.search(t) else OWNER_TEAM


def consolidate(items) -> list[ConfirmItem]:
    """Teyit maddelerini konuya göre birleştirir ve aksiyon sahibine göre sıralar (Müşteri, Siemens, Ekip; her grupta ilk
    görülme sırası). Aynı konunun maddeleri tek madde, AS'ler sonda listelenir; hiçbir madde bilgisini kaybetmez.
    Girdi `ConfirmItem` veya (konu, aksiyon[, nerede]) demeti olabilir."""
    norm: list[ConfirmItem] = []
    for it in items:
        if isinstance(it, ConfirmItem):
            norm.append(it)
        else:
            t = tuple(it)
            norm.append(ConfirmItem(t[0], t[1], t[2] if len(t) > 2 else ""))
    groups: dict[str, list[ConfirmItem]] = {}
    meta: dict[str, _Concept | None] = {}
    for it in norm:
        c = next((x for x in _CONCEPTS if x.test(it)), None)
        if c is not None:
            key = c.key
        else:
            base = _scope(it.topic)[0]
            key = f"{base}|{it.action}" if base in _GENERIC_TOPICS else f"topic:{base}"
        groups.setdefault(key, []).append(it)
        meta.setdefault(key, c)
    out: list[ConfirmItem] = []
    for key, grp in groups.items():
        c = meta[key]
        if c is not None:
            out.append(c.build(grp, c.topic, c.key, c.owner))
            continue
        built = _merge_default(grp, _scope(grp[0].topic)[0], key, "")
        out.append(ConfirmItem(built.topic, built.action, built.where, owner_of(built), key))
    order = {o: n for n, o in enumerate(OWNERS)}
    return sorted(out, key=lambda i: order.get(i.owner, len(order)))        # sort kararlı: grup içi sıra korunur


def group_by_owner(items) -> list[tuple[str, list[ConfirmItem]]]:
    """[(sahip, maddeler)], OWNERS sırasıyla; boş grup yok. Madde sahibi boşsa `owner_of`."""
    by: dict[str, list[ConfirmItem]] = {}
    for i in items:
        by.setdefault(i.owner if i.owner in OWNERS else owner_of(i), []).append(i)
    return [(o, by[o]) for o in OWNERS if o in by]


# ---------------------------------------------------------------------------
# Müşteriden istenecek veri + saha doğrulama planı (backup kapsamı tablosundan; yeni okuma yok)
# ---------------------------------------------------------------------------
# Teyit listesinden (`consolidate`) farkı: teyit listesi analizin belirsiz kaldığı noktaları, bu iki liste dışarıdan gelecek
# veriyi (nereden alınacağıyla) ve sahada yapılacak kontrolleri verir. Kaynak: `readiness.coverage_table` + `cov_facts`.
DATA_COLUMNS = ["Veri", "Neden gerekli", "Nereden alınır", "Sorumlu"]
SITE_COLUMNS = ["Kontrol", "Nerede", "Neden", "Sorumlu"]
DATA_HEADING = "Müşteriden istenecek veri"
SITE_HEADING = "Saha doğrulama planı"
SHEET_DATA = "Istenecek_Veri"
SHEET_SITE = "Saha_Dogrulama"
SHEET_DATA_INV = "İstenecek veri"
SHEET_SITE_INV = "Saha doğrulama"


# Müşteri girdi matrisi (tam sütunlar): Veri | Neden gerekli | Backup sağlar mı | Nereden alınır | Sorumlu | Sağlanmazsa etkisi.
# `row()` / DATA_COLUMNS (4 sütun) mevcut tüketiciler için aynen kalır; tam matris `row_full()` ile (P2-8 tüketiciyi bağlar).
DATA_COLUMNS_FULL = ["Veri", "Neden gerekli", "Backup sağlar mı", "Nereden alınır", "Sorumlu", "Sağlanmazsa etkisi"]
# CONFIGURED vs ACTUAL firmware: backup yalnız proje (yapılandırılmış) FW'yi taşır; rapor / Excel bu cümleyi kullanır.
FW_CONFIGURED_NOTE = "proje (yapılandırılmış) FW; gerçek FW doğrulanmadı → saha kontrolü"


@dataclass(frozen=True)
class DataRequest:
    key: str
    item: str          # istenecek veri / dosya
    why: str           # neden gerekli (düz Türkçe)
    source: str        # nereden alınır
    owner: str = OWNER_CUSTOMER
    backup_can: str = ""   # backup sağlar mı: "Evet" / "Hayır: ..." / "Kısmen: ..."
    impact: str = ""       # sağlanmazsa etkisi

    def row(self) -> list[str]:
        return [self.item, self.why, self.source, self.owner]

    def row_full(self) -> list[str]:
        return [self.item, self.why, self.backup_can, self.source, self.owner, self.impact]


@dataclass(frozen=True)
class SiteCheck:
    key: str
    item: str
    where: str
    why: str
    owner: str = OWNER_TEAM

    def row(self) -> list[str]:
        return [self.item, self.where, self.why, self.owner]


# anahtar -> (backup sağlar mı, sağlanmazsa etkisi). Her DataRequest anahtarı burada olmalı (test_data_requests).
_MATRIX: dict[str, tuple[str, str]] = {
    "project": ("Evet: bu girdi backup'ın kendisidir", "Analiz yapılamaz; hiçbir bölüm üretilmez"),
    "hw": ("Kısmen: hOmSave7 / .s7h taraması var; F-I/O modülleri ve parametreler eksik kalabilir",
           "Modül listesi eksik; Released Modules eşleştirmesi ve F-I/O kontrolü yapılamaz"),
    "netpro": ("Kısmen: S7Netze okunur; eksik veya bozuksa bağlantı partner'ları çözülemez",
               "Haberleşme ve PC station rolleri doğrulanamaz; OS rol dağılımı varsayıma kalır"),
    "blocks": ("Evet, ombstx klasörü eksiksizse", "Block / library sürümü, custom block ve instance sayıları çıkarılamaz"),
    "symbol": ("Kısmen: YDBs içindeki symbol table okunur", "Block klasörü ↔ AS eşlemesi ve header'sız block isimleri doğrulanamaz"),
    "os": ("Evet, wincproj klasörleri backup'ta ise", "OS karşılaştırması, picture / script envanteri ve OS PO sayımı yapılamaz"),
    "mdf": ("Hayır: .mdf doğrudan okunmaz", "Tag, alarm ve connection sayıları ile 3. parti OPC tespiti eksik kalır"),
    "ph": ("Hayır: PH sürümü backup'ta bulunmaz", "PH yükseltme sırası ve desteklenen güncelleme yolu belirlenemez"),
    "sw": ("Hayır: kurulu yazılım PC'dedir, proje dosyasında değil",
           "Mevcut PCS 7 sürümü proje dosyalarından çıkarılır; kurulum yöntemi ve lisans upgrade paketleri kesinleşmez"),
    "alm": ("Hayır: lisans anahtarları ALM'dedir", "Mevcut lisans adetleri bilinmez; upgrade paketi adetleri hesaplanamaz"),
    "po": ("Kısmen: MELDOM instance toplamı backup'tan hesaplanır; lisans ekranı değeri değil",
           "PO paketi ve archive tag lisansı ihtiyacı kesinleşmez"),
    "compat": ("Hayır: PC yazılımları backup'ta yok", "3. parti / add-on uyumsuzluğu fark edilmez; yükseltme sırasında durabilir"),
    "cpu": ("Kısmen: CPU parametreleri HW Config binary'sinde, tam okunmuyor",
            "Local data yetersizliği ve OB1 PIP / OB85 ayarları download sırasında ortaya çıkar"),
    "batch_rc": ("Hayır: BATCH / Route Control ayrı projedir", "Ürün yükseltme yolu ve lisans kalemleri eksik kalır"),
    "archive_move": ("Hayır: runtime arşiv backup'ta yok", "Arşiv taşıma ve PH aktarım planı yapılamaz; veri kaybı riski"),
    "gsd": ("Hayır: GSD / GSDML dosyaları cihaz üreticisindedir", "3. parti cihazlar V10 ES'te tanımlanamaz; HW Config açılmayabilir"),
    "hardening": ("Hayır: PC ve ağ security ayarları backup'ta yok",
                  "Yükseltmede korunacak security ayarları bilinmez; yükseltme sonrası haberleşme / erişim kopabilir"),
    "fsys": ("Kısmen: F-block'lar okunur; şifre ve F parametreleri okunmaz",
             "Update Block Types / compile durur; safety acceptance planlanamaz"),
    "fw_actual": ("Hayır: backup proje (yapılandırılmış) FW'yi taşır; AS'teki gerçek FW online okunur",
                  "Released Modules uyumu proje FW'sine göre değerlendirilir; gerçek FW farklıysa CPU / modül yükseltmesi atlanabilir"),
    "fw_s7h": ("Kısmen: .s7h taraması firmware'i komşu dizeden verir; modülle eşleşmesi doğrulanmadı",
               "Firmware yanlış eşleşmişse Released Modules sonucu hatalı çıkar; CPU / modül yükseltmesi atlanabilir"),
    "dp_pn": ("Kısmen: HW Config okunamayan station'larda DP / PN slave listesi çıkarılamaz",
              "Saha cihazları ve ET 200 modülleri uyumluluk kontrolüne girmez"),
    "custom_src": ("Hayır: kaynak (.awl / .scl) bulunamadı; yalnız compile edilmiş block var",
                   "Custom block'lar yeniden compile edilemez; hedef sürümde interface değişirse düzeltme yapılamaz"),
    "media": ("Hayır: kurulum medyası backup'ta yok", "Temiz kurulum / yerinde update planlanamaz; kurulum gecikir"),
    "downtime": ("Hayır: izinli duruş ve CPU STOP bilgisi proje dosyasında yok",
                 "Download sınıfı (complete / TCiR) uygulanabilirliği ve bakım penceresi belirlenemez"),
    "netdraw": ("Kısmen: NetPro bağlantıları var; fiziksel ağ topolojisi yok",
                "Switch / firewall / segment ayrımı bilinmez; ağ kaynaklı kopmalar öngörülemez"),
    "edd": ("Hayır: EDD / PDM cihaz tanımları backup'ta yok", "PDM ile parametrelenen cihazlar V10 PDM'de açılamayabilir"),
    "time_src": ("Hayır: saat kaynağı yapılandırması okunmadı", "Time master ve V5 uyumlu mod kararı verilemez; zaman damgası kayması riski"),
}


def _with_matrix(r: DataRequest) -> DataRequest:
    if r.backup_can and r.impact:
        return r
    can, imp = _MATRIX.get(r.key, ("", ""))
    return replace(r, backup_can=r.backup_can or can, impact=r.impact or imp)


def data_requests(o) -> list[DataRequest]:
    """Backup'ta olmayan / okunamayan ve dışarıdan alınması gereken veri (neden + nereden alınır + backup sağlar mı +
    sağlanmazsa etkisi). `o`: Analysis veya Inventory."""
    return [_with_matrix(r) for r in _data_requests(o)]


def _data_requests(o) -> list[DataRequest]:
    from .readiness import VAR, cov_facts, coverage_table
    f = cov_facts(o)
    st = {r.key: r for r in coverage_table(o)}
    out: list[DataRequest] = []

    def need(key: str) -> bool:
        r = st.get(key)
        return r is not None and r.status != VAR

    if need("project"):
        out.append(DataRequest("project", "STEP 7 projesi / multiproject backup'ı", "Proje yapısı, AS listesi ve block analizi bu backup'tan yapılır",
                               "SIMATIC Manager'da multiproject'i archive / retrieve edilebilir biçimde (zip) alın"))
    if need("hw"):
        out.append(DataRequest("hw", "HW Config export'u (.cfg), her station için",
                               "CPU / modül MLFB ve firmware bilgisi Released Modules listesiyle eşleştirilir; F-I/O modülleri yalnız export'ta görünür",
                               "HW Config > Station > Export (S7 F Configuration Pack kurulu PC'den)"))
    if need("netpro"):
        out.append(DataRequest("netpro", "NetPro bağlantı listesi ve PC station konfigürasyonu",
                               "Bağlantı partner'ları, PC station uygulamaları ve OS rolleri buradan okunur",
                               "SIMATIC Manager'da multiproject'i retrieve edip NetPro'dan export; S7Netze klasörü eksiksiz alınmalı"))
    if need("blocks"):
        out.append(DataRequest("blocks", "Block klasörleri (ombstx/offline altında SUBBLK.DBF ve SUBBLK.DBT)",
                               "Block / library sürümü ve instance sayısı analizi yapılır",
                               "STEP 7 projesinin tam backup'ı (ombstx klasörü dahil)"))
    if need("symbol"):
        out.append(DataRequest("symbol", "Symbol table export'u (.asc / .sdf)",
                               "Block klasörü ↔ AS eşlemesi ve header'sız block isimleri doğrulanır", "Symbol Editor'den export"))
    if need("os"):
        out.append(DataRequest("os", "OS projeleri (wincproj klasörleri: server, standby, client, ES)",
                               "Picture, script, OPC ve OS karşılaştırması yapılır", "Her OS PC'sinden wincproj klasörü kopyası"))
    if need("mdf") and f["os_n"] and not f["wincc_exports"]:
        out.append(DataRequest("mdf", "WinCC Configuration Studio export'u (tag / alarm / connection)",
                               "Tag, alarm ve connection sayıları ile 3. parti OPC tespiti için; .mdf doğrudan okunamıyorsa tek yol",
                               "WinCC Configuration Studio > Tag Management / Alarm Logging > Export (her OS projesi için)"))
    if need("ph"):
        why = ("Desteklenen güncelleme yolu PH sürümüne bağlı; PH, OS server'lardan önce yükseltilir"
               if f["ph_pcs"] else "PH / Information Server varsa sürüm ve OS yükseltme yolu etkilenir")
        out.append(DataRequest("ph", "Process Historian / Information Server sürümü ve update seviyesi (yoksa 'yok' bilgisi)", why,
                               "PH PC'sindeki SIMATIC Installed Software listesi veya müşteri bilgisi"))
    if not f["sw"]:
        out.append(DataRequest("sw", "Installed Software export'u (ES, OS server / client, PH PC'leri)",
                               "Kurulu PCS 7 / STEP 7 / WinCC / library sürümleri backup'tan okunamaz; yükseltme yolu ve teklif kalemleri buna bağlı",
                               "Her PC'de SIMATIC Installed Software Information > Export"))
    if not f["alm"]:
        out.append(DataRequest("alm", "ALM 'License keys' export'u", "Mevcut lisanslar upgrade paketi adetlerini belirler",
                               "Automation License Manager > Export (her lisans PC'si)"))
    if not (f["po"] or f["has_manual_lic"]):
        out.append(DataRequest("po", "PCS 7 License Information (AS RT PO, OS PO, archive tag)",
                               "PO paketi ve archive tag lisansı ihtiyacı hesaplanır", "ES'te PCS 7 License Information; OS'te lisans ekranı"))
    out.append(DataRequest("compat", "Compatibility Tool çıktısı (tesis PC'leri)",
                           "3. parti / add-on yazılımların hedef sürümle uyumu başka yoldan görülemez",
                           "Siemens Compatibility Tool, her ES / OS / PH PC'sinde çalıştırılır"))
    if f["as_n"] or f["folders_full"]:
        out.append(DataRequest("cpu", "CPU parametreleri (local data boyutu, saat modu, OB1 PIP, OB85)",
                               "Update sonrası CPU properties kontrolü; download'da local data yetersizliği öngörülemez",
                               "HW Config > CPU properties (offline proje veya export)"))
        out.append(DataRequest("batch_rc", "BATCH / Route Control kullanımı (var / yok, sürüm)",
                               "Bu ürünlerin proje dosyaları ayrı backup'tadır; kullanım upgrade yolunu ve lisansı etkiler",
                               "Müşteri bilgisi; varsa ayrı BATCH / Route Control backup'ı"))
    if f["os_n"] or f["archive_files"]:
        out.append(DataRequest("archive_move", "Arşivlerin taşınıp taşınmayacağı kararı (WinCC / Process Historian arşivleri)",
                               "Runtime arşiv proje backup'ında bulunmaz; arşiv taşıma ve PH aktarım planı bu karara bağlıdır",
                               "Müşteri; arşiv hacmi ve saklama süresi OS server / PH PC'den"))
    if (f["gsd_devices"] or f["gsd_files"]) and (need("gsd") or need("gsdml")):
        out.append(DataRequest("gsd", "GSD / GSDML dosyaları (HW Config'te kullanılan 3. parti cihazlar)",
                               "Cihaz tanımı dosyası backup'ta yok; hedef sürümde cihaz ↔ üretici uyumu bu dosyalarla doğrulanır",
                               "Cihaz üreticisi veya ES PC'sinin kurulu GSD klasörü"))
    out.append(DataRequest("hardening", "Cyber security / hardening durumu (Windows hesap / firewall / USB / uzaktan erişim ayarları, "
                           "uygulanan security standardı ve kuralları)",
                           "Backup PC ve ağ security ayarlarını içermez; bu bilgiyle yükseltmede korunacak ayarlar belirlenir "
                           "(backup'tan standart uyumu söylenemez, yalnız müşteriden bilgi istenir)",
                           "Müşteri BT / OT sorumlusu; ES, OS server ve PH PC'lerinde yerinde kontrol"))
    if f["f_system"]:
        out.append(DataRequest("fsys", "F-System bilgileri (F program şifresi, F-monitoring time, S7 F Systems / Safety Matrix sürümü)",
                               "Update Block Types / compile'da F program şifresi sorulur; F-monitoring time switchover süresinden uzun olmalı",
                               "Müşteri / safety sorumlusu; HW Config F parametreleri"))
    has_as = bool(f["as_n"] or f["folders_full"])
    if has_as:
        out.append(DataRequest("fw_actual", "Online CPU ve modül firmware listesi (gerçek FW, her AS için)",
                               "Backup'taki değer " + FW_CONFIGURED_NOTE + "; Released Modules uyumu gerçek FW'ye göre kesinleşir",
                               "SIMATIC Manager > Accessible Nodes / Module Information veya HW Config online (Ekip + Müşteri erişimi)",
                               OWNER_CUSTOMER))
    if f.get("fw_s7h_only"):
        out.append(DataRequest("fw_s7h", f"Firmware: yalnız .s7h komşu dizeden okundu ({f['fw_s7h_only']} modül)",
                               "HW Config ağacında bu modüllerin firmware alanı yok; değer .s7h dosyasındaki komşu metinden alındı, "
                               "Released Modules eşleşmesi bu değere göre yapıldı",
                               "HW Config export (.cfg) veya online Module Information"))
    if f["as_n"] and (not f["hw_read"] or f["hw_unread"]):
        out.append(DataRequest("dp_pn", "DP / PN slave ve ET 200 cihaz listesi (HW Config okunamayan station'lar)",
                               "HW Config okunamadığı için saha cihazları uyumluluk kontrolüne giremedi",
                               "Müşteri; HW Config export (.cfg) veya station listesi"))
    if has_as and not f["src_files"]:
        out.append(DataRequest("custom_src", "Custom block ve custom library kaynakları (.awl / .scl / library projesi)",
                               "Backup'ta kaynak dosya yok; custom block'ların yeniden compile edilmesi ve interface değişiklikleri için kaynak gerekir",
                               "Müşteri / integratör; kaynak (source) klasörü veya ayrı library projesi"))
    if has_as or f["os_n"]:
        out.append(DataRequest("media", "Kurulum medyası ve lisans dosyaları (Windows, SQL Server, PCS 7 V10.0 SP2, library'ler)",
                               "Temiz kurulum gereken rollerde (ES, OS server, PH) medya ve sürüm uyumu önceden hazır olmalı",
                               "Müşteri; Siemens indirme (SIOS) hesabı ve lisans sahibi"))
        out.append(DataRequest("netdraw", "Ağ topolojisi çizimi (Plant bus / Terminal bus, switch, firewall, IP planı)",
                               "Segment ayrımı, redundancy bağlantıları ve yükseltme sırasında kopacak hatlar buradan görülür",
                               "Müşteri BT / OT sorumlusu; mevcut ağ dokümantasyonu"))
    if has_as:
        out.append(DataRequest("downtime", "İzinli duruş süresi ve CPU STOP izni (AS bazında)",
                               "Complete download CPU STOP gerektirir; TCiR yalnız uygun CPU / FW'de mümkündür",
                               "Müşteri üretim / bakım sorumlusu"))
    if f["pdm_n"]:
        out.append(DataRequest("edd", "PDM cihaz tanım dosyaları (EDD) ve cihaz listesi",
                               "PDM ile parametrelenen cihazlar hedef PDM sürümünde bu tanımlarla açılır",
                               "Cihaz üreticisi veya mevcut PDM kurulumunun EDD klasörü"))
    if not f["time_sync_os"]:
        out.append(DataRequest("time_src", "Saat senkronizasyonu kaynağı (NTP / time master, NetPro time-of-day modu)",
                               "Backup'tan saat kaynağı okunamadı; yükseltme sonrası mod ve master korunmalı",
                               "Müşteri; NTP sunucusu ve time master AS / PC bilgisi"))
    return out


def site_checks(o) -> list[SiteCheck]:
    """Sahada (online) yapılacak kontroller: sabit liste + analizden koşullu maddeler. Sorumlu: Ekip (erişim Müşteri)."""
    from .readiness import cov_facts
    f = cov_facts(o)
    out: list[SiteCheck] = []
    if not f["sw"]:
        out.append(SiteCheck("sw", "Kurulu yazılım sürümleri (STEP 7, CFC, SFC, Basis / APL, PDM, F Systems)", "ES ve OS PC'leri",
                             "Installed Software export'u gelmediyse sürümler yerinde okunur (SIMATIC Version View)"))
    out += [
        SiteCheck("win_sql", "Windows ve SQL Server sürümü / service pack", "ES, OS server, PH PC'leri",
                  "Hedef sürümde desteklenen OS / SQL kombinasyonu ve sıfırdan kurulum gerekip gerekmediği buna bağlı"),
        SiteCheck("virt", "Sanallaştırma (sanal makine / fiziksel PC)", "ES, OS server, client PC'leri",
                  "Sanal ortamda lisans ve kurulum koşulları farklıdır"),
        SiteCheck("nic", "Ağ adaptörü power saving ayarları", "OS server ve ES PC'leri",
                  "Yükseltme sonrası haberleşme kopmalarını önlemek için kapalı olmalı"),
    ]
    if f["as_n"] or f["folders_full"]:
        out.append(SiteCheck("online_as", "Online AS ↔ ES karşılaştırması (son compile / download zamanı)", "Her AS (online) ve ES",
                             "Offline proje = online AS eşitliği backup'tan doğrulanamaz: AS'teki program ES projesiyle aynı mı sahada görülür"))
        out.append(SiteCheck("readback", "AS'ten geri okunan güncel parametreler", "Her AS (online)",
                             "Backup parametrelerin AS'te çalışan değerleri olduğunu göstermez; güncel değerler AS'ten okunur"))
        out.append(SiteCheck("fw_actual", "CPU ve modüllerin gerçek firmware sürümü (online)", "Her AS: Module Information / HW Config online",
                             "Backup " + FW_CONFIGURED_NOTE + "; Released Modules uyumu gerçek FW ile kesinleşir"))
        out.append(SiteCheck("redundancy", "H-system redundancy durumu (master / reserve, sync, son switchover)", "H AS'ler (online)",
                             "Redundancy durumu backup'ta yok; TCiR ve sıralı download yalnız sağlıklı redundant çiftte uygulanır"))
        out.append(SiteCheck("cpu_stop", "CPU STOP izni ve izinli duruş süresi", "Her AS; üretim / bakım sorumlusu",
                             "Complete download CPU STOP gerektirir; izin yoksa download sınıfı değişir", OWNER_CUSTOMER))
        out.append(SiteCheck("topology", "Ağ topolojisi (Plant bus / Terminal bus, switch, segment, firewall)", "ES, AS CP'leri, switch'ler",
                             "Backup'ta fiziksel topoloji yok; yükseltmede kopacak hatlar ve erişim yolu buradan belirlenir"))
        if not f["hw_read"] or f["hw_unread"]:
            out.append(SiteCheck("dp_pn", "DP / PN slave ve ET 200 cihaz listesi (gerçek)", "HW Config online / Accessible Nodes",
                                 "HW Config backup'tan okunamadığı için saha cihazları sahada listelenir"))
        out.append(SiteCheck("cpu", "CPU local data, saat modu, OB1 PIP ve OB85 ayarları", "HW Config CPU properties (online / offline)",
                             "Update sonrası bu ayarlar kontrol edilir; download'da local data yetersizliği sahada görülür"))
    if f["os_n"]:
        out.append(SiteCheck("os_run", "OS server'da çalışan proje ↔ ES projesi", "OS server PC'leri",
                             "Online yapılan değişiklik ES'e alınmamış olabilir; backup çalışan projeyi göstermeyebilir"))
        out.append(SiteCheck("lifebeat", "Lifebeat Monitoring / OPC DA Server", "OS server ve client PC'leri",
                             "OS rolü başına beklenen lifebeat / OPC DA yapılandırması backup'ta okunmaz"))
        out.append(SiteCheck("os_pair", "OS server çifti ve redundancy durumu (master / standby, senkron, partner)", "OS server PC'leri",
                             "Çiftin gerçek durumu backup'ta yok; sıralı download ve switchover yalnız senkron çiftte uygulanır"))
        out.append(SiteCheck("runtime_arch", "Runtime arşiv hacmi ve saklama süresi (WinCC arşivleri, PH aktarımı)", "OS server ve PH PC'leri",
                             "Runtime arşiv backup'ta yok; arşiv taşıma ve disk ihtiyacı bu bilgiye bağlı"))
    if f["os_n"] or f["pc_n"]:
        out.append(SiteCheck("pc_roles", "Gerçek PC station rolleri (ES, OS server / standby / client, PH) ve bilgisayar adları", "Tüm PC'ler",
                             "Backup'taki rol dağılımı proje yapılandırmasıdır; sahadaki gerçek rol ve PC sayısı yerinde doğrulanır"))
    if not f["alm"]:
        out.append(SiteCheck("alm", "Kurulu lisanslar (ALM License keys, PO ve archive tag)", "ES, OS server, PH PC'leri",
                             "ALM export gelmediyse lisanslar sahada okunur; upgrade paketi adetleri buna bağlı", OWNER_TEAM))
    out.append(SiteCheck("disk", "Disk boş alanı ve yedekleme alanı (ES, OS server, PH)", "ES, OS server, PH PC'leri",
                         "Yükseltme ve migration geçici dosyaları ile arşiv taşıma için yeterli alan gerekir"))
    out.append(SiteCheck("custom_drv", "Custom driver ve 3. parti haberleşme sürücüleri (OPC, seri, özel kart sürücüleri)", "ES ve OS PC'leri",
                         "Sürücüler backup'ta yok; hedef Windows / PCS 7 sürümü ile uyumsuz sürücü haberleşmeyi keser"))
    out.append(SiteCheck("av", "Antivirüs ve security yapılandırması (whitelisting, firewall, USB, uzaktan erişim)", "ES, OS server, PH PC'leri",
                         "Kurulum ve compile sırasında antivirüs / whitelisting kuralları engel olabilir; ayarlar backup'ta yok",
                         OWNER_CUSTOMER))
    out.append(SiteCheck("maint", "Bakım penceresi ve geri dönüş planı", "Müşteri üretim / bakım sorumlusu",
                         "Download ve OS geçişi için uygun pencere yoksa uygulama sırası değişir", OWNER_CUSTOMER))
    out.append(SiteCheck("time", "Time synchronization (NTP / time master, NetPro time-of-day modu, WinCC Time Sync)", "ES / OS CP'leri, NetPro",
                         "V5 uyumlu mod kullanımı ve saat kaynağı (NTP dahil) backup'tan okunmaz"))
    if f["ph_pcs"]:
        out.append(SiteCheck("ph", "Process Historian / Information Server sürümü ve update seviyesi", "PH PC'leri",
                             "PH sürümü backup'ta yok; OS server'lardan önce yükseltilir"))
    out.append(SiteCheck("third", "3. parti yazılımlar (Compatibility Tool sonucu)", "Tüm ES / OS / PH PC'leri",
                         "Hedef sürümle uyumsuz 3. parti yazılım yükseltmeyi durdurabilir"))
    if f["f_system"]:
        out.append(SiteCheck("fsys", "F-System: F program şifresi ve F-monitoring time", "F-CPU'lar, safety sorumlusu",
                             "Update Block Types / compile sırasında şifre sorulur; switchover süresi F-monitoring time'dan kısa olmalı",
                             OWNER_CUSTOMER))
    return out
