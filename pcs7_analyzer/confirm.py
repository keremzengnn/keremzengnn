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
from dataclasses import dataclass

HEADING = "Teyit edilecek noktalar"      # HTML / MD / Word başlığı ve index.html bağlantı metni
SHEET_ANALYSIS = "Teyit_Edilecekler"     # rapor.xlsx sayfası
SHEET_INVENTORY = "Teyit edilecekler"    # envanter.xlsx sayfası

FORBIDDEN = re.compile(
    r"çıkarım|\baday\b|teyit edilmeli|teyit edilecek(?! noktalar)|heuristic|ham tarama|tahmini|"
    r"\(çıkarım\)|güven\s*:\s*(low|düşük)|\w\?(?=[\s,;)]|$)|"
    r"AS STOP|\bs\. ?\d+\b|\[metin kalitesi düşük\]|\[farklı sürüm\]",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ConfirmItem:
    topic: str          # kısa konu (ör. "OS projeleri", "AS 1 donanım")
    action: str         # aksiyon cümlesi: ne yapılacak / kimden istenecek
    where: str = ""     # isteğe bağlı: dosya / sayfa / varlık adı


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
    noted = sorted({f"{o.info.name} ({o.role_note})" for o in an.os_projects if o.role_note})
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
