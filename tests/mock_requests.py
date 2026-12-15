"""Mock müşteri ISTEKLERI: `mock_customer.SCENARIOS` her Spec'i için sentetik 'Müşteri isterleri' formu cevapları + beklenen sonuç.

Yalnız sentetik veri (müşteri adı / fiyat / katalog yok). Form dosyası program içinden üretilir (`isterler.write_form`, temp klasör;
repoya .xlsx girmez) ve `isterler.read_form` ile okunur: gerçek akış (form -> Isterler -> teklif / teyit).

Beklenti kaynakları (kod taklit edilmez; kural CLAUDE.md 'Müşteri isterleri formu' + 'FAZ 2 teklif kuralları'):
- teklif kalemleri: `offer_scenarios.expected` (kuralla tanımlı; Spec -> Shape dönüşümü `shape()`); `offer="rule"`.
- 'serbest' = beklenti yazılmadı (alan None / boş tuple): kural koddan kanıtlanamıyor, davranış yalnız hata vermemeli.
- teyit maddesi: `isterler.diff_items` konu adı ('İster farkı: <konu>'); yalnız ister cevabından tek başına çıkan konular zorunlu
  (backup içeriğine bağlı olanlar yalnız o içerik kesin olduğunda: ör. F-System).

Tür (`kind`): bos | upgrade | hedef | opsiyon | celiski.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import mock_customer as mc
import offer_scenarios as osc
from pcs7_analyzer.isterler import CHANGE, KEEP

KINDS = ("bos", "upgrade", "hedef", "opsiyon", "celiski")


@dataclass(frozen=True)
class Req:
    name: str                                   # <senaryo>/<tür>_<ad>
    scenario: str                               # mock_customer.Spec.name
    kind: str
    answers: dict                               # form 'Cevap' sütunu (alan id -> değer)
    same_as_blank: bool = False                 # teklif kalemleri formsuzla aynı olmalı
    offer: str = ""                             # "rule" = osc.expected ile birebir; "" = serbest
    teyit_has: tuple = ()                       # diff_items konu soneki (İster farkı: <x>) zorunlu
    teyit_not: tuple = ()                       # bulunmamalı
    warn_has: tuple = ()                        # Isterler.warnings içinde geçmesi gereken metin
    plan: dict = field(default_factory=dict)    # {anahtar: hedef adet} target_plan'da görünmesi gerekenler (mevcut = spec sayısı)
    note: str = ""


def shape(spec: mc.Spec) -> osc.Shape:
    o = spec.os
    return osc.Shape(spec.name, spec.version, n_as=len(spec.as_list), servers=o.servers, redundant=o.redundant, clients=o.clients,
                     singles=o.singles, es=spec.es, ph=bool(spec.ph), as_po=sum(a.as_po for a in spec.as_list), os_po=o.os_po)


def current_counts(spec: mc.Spec) -> dict:
    o = spec.os
    return {"es": spec.es, "os_server": o.servers * (2 if o.redundant else 1), "os_single": o.singles, "os_client": o.clients}


def _target_answers(spec: mc.Spec) -> tuple[dict, str]:
    """Şekle uygun gerçekçi hedef değişimi: (cevaplar, açıklama)."""
    o = spec.os
    if o.clients:
        return ({"os_mimarisi": CHANGE, "hedef_os_client_adet": o.clients + 3}, "client artışı (+3)")
    if not o.servers:
        return ({"os_mimarisi": CHANGE, "hedef_os_single_adet": 0, "hedef_os_server_adet": 2, "hedef_server_redundant": True,
                 "hedef_os_client_adet": 2}, "single -> redundant server çifti + 2 client")
    return ({"os_mimarisi": CHANGE, "hedef_os_server_adet": o.servers * 2, "hedef_server_redundant": True},
            "server -> redundant çift")


def requests_for(spec: mc.Spec) -> list[Req]:
    n = spec.name
    cur = current_counts(spec)
    no_offer = spec.wincc_only                      # WinCC-only: AS / ES yok, upgrade paketi beklentisi yok (mock expected_upgrade = {})
    rule = "" if no_offer else "rule"
    # Rolü addan çıkmayan OS (M11 unknown_name): client adedi manuel (tool qty None) -> adetli beklenti yazılmaz (serbest).
    if spec.os.unknown_name:
        rule = ""
    # OS projesi hiç yok (M16): mevcut OS adedi 0 kabul edilir, hedef adetlerin tamamı yeni kurulum (tam lisans); teyit 'OS yapısı'.
    no_os = not (spec.os.servers or spec.os.singles or spec.os.clients) and not no_offer
    out = [
        Req(f"{n}/bos_form", n, "bos", {}, same_as_blank=True,
            note="(a) hiç cevap yok: çıktı formsuzla aynı"),
        Req(f"{n}/upgrade_yalniz", n, "upgrade",
            {"lisans_modu": "upgrade", "lisans_seri_no_var": True, "lisans_teslim": "online", "backup_guncel": True,
             "lokasyon": "Şehir"},
            same_as_blank=True, offer=rule, teyit_not=("Backup", "Lisans seri no"),
            note="(b) yalnız upgrade: açık upgrade modu = varsayılan; kalemler formsuzla aynı"),
    ]
    tgt, desc = _target_answers(spec)
    plan = {k: v for k, v in ((k, tgt.get(f)) for k, f in
                              (("es", "hedef_es_adet"), ("os_server", "hedef_os_server_adet"),
                               ("os_single", "hedef_os_single_adet"), ("os_client", "hedef_os_client_adet"))) if v is not None}
    out.append(Req(f"{n}/hedef_degisim", n, "hedef", tgt, offer=rule,
                   teyit_has=("OS yapısı",) if no_os else (),
                   plan={} if (no_offer or spec.os.unknown_name) else plan,
                   note=f"(c) hedef konfigürasyon: {desc}"))
    out.append(Req(f"{n}/hedef_ph_ekleme", n, "hedef", {"ph_is": True}, offer=rule,
                   note="(c) PH / IS ekleme (hedef adet yok, mimari değişmiyor); backup'ta PH varsa ek satır yok"))
    out.append(Req(f"{n}/opsiyon_web_ms", n, "opsiyon", {"web_server": True, "maintenance_station": True, "pc_yenileme": False},
                   offer=rule, note="(d) yeni opsiyon: Web server Basic (adet 1) + Maintenance Station RT (adet backup'tan bilinmez)"))
    out.append(Req(f"{n}/opsiyon_tam_asos", n, "opsiyon", {"lisans_modu": "tam", "es_lisans_tipi": "AS/OS Engineering"},
                   offer=rule, note="(d) tam lisans + ES lisans tipi AS/OS Engineering (PO'ya ES payı yok)"))
    out += [
        Req(f"{n}/celiski_formal", n, "celiski",
            {"backup_guncel": False, "lisans_seri_no_var": False, "ipc_baglanti": "karar verilmedi", "sanallastirma": True},
            offer=rule, teyit_has=("Backup", "Lisans seri no", "IPC bağlantı", "Sanallaştırma"),
            note="(e) ister durumu: güncel olmayan backup, seri no yok (upgrade modu), IPC kararsız, sanallaştırma"),
        Req(f"{n}/celiski_tam_seri_yok", n, "celiski", {"lisans_modu": "tam", "lisans_seri_no_var": False},
            offer=rule, teyit_not=("Lisans seri no",),
            note="(e) tam lisansta seri no yokluğu çelişki değil (diff_items yalnız upgrade modunda sorar)"),
        Req(f"{n}/celiski_mimari_adetsiz", n, "celiski", {"os_mimarisi": CHANGE}, same_as_blank=True,
            teyit_has=("Hedef konfigürasyon",),
            note="(e) 'değişecek' ama hedef adet yok: hedef adet iste; teklif formsuzla aynı (tahmin yok)"),
        Req(f"{n}/celiski_adet_ama_korunur", n, "celiski", {"os_mimarisi": KEEP, "hedef_os_client_adet": 99},
            same_as_blank=True, warn_has=("yok sayıldı",),
            note="(e) hedef adet girilmiş ama mimari korunur: adet yok sayılır, uyarı, teklif formsuzla aynı"),
    ]
    if any(a.f_system for a in spec.as_list):
        out.append(Req(f"{n}/celiski_safety", n, "celiski", {"safety_degisikligi": False}, offer=rule, teyit_has=("Safety",),
                       note="(e) isterde safety değişikliği yok ama backup'ta F-System var"))
    return out


# Elle PC station yapılı senaryolar (Spec.pcs: S19+) istek / teklif şeklinden bağımsız ölçülür (PC rolleri e2e testinde)
REQUESTS: tuple[Req, ...] = tuple(r for s in mc.SCENARIOS if not s.pcs for r in requests_for(s))


def expected_offer(req: Req, spec: mc.Spec) -> dict | None:
    """osc.expected (kural) sözlüğü; req.offer boşsa None (serbest)."""
    if req.offer != "rule":
        return None
    return osc.expected(shape(spec), osc.Variant(req.name, dict(req.answers)))


def summary_md() -> str:
    L = ["| İstek | Tür | Cevaplar | Beklenti |", "|---|---|---|---|"]
    for r in REQUESTS:
        exp = [x for x in ("formsuzla aynı" if r.same_as_blank else "", "teklif=kural" if r.offer else "",
                           f"teyit {', '.join(r.teyit_has)}" if r.teyit_has else "",
                           f"teyit yok {', '.join(r.teyit_not)}" if r.teyit_not else "") if x]
        L.append(f"| {r.name} | {r.kind} | {r.answers or '-'} | {'; '.join(exp) or 'serbest'} |")
    return "\n".join(L) + "\n"
