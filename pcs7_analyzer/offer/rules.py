"""Backup Analysis -> teklif girdileri: `OfferInputs` (= `pricing.PricingDraft`). Gövde şimdilik pricing.py'de.

Kararlı API (rapor ve Excel lisans / kalem bölümleri bundan beslenir):

    oi = build_offer_inputs(an, settings, customer)          # settings: pcs7_analyzer.settings.load()
    oi.items          -> list[Product]  # kalem listesi (tek kaynak)
        .mlfb         str    MLFB (boş = repoda yok / halef belirlenemedi; MLFB asla uydurulmaz)
        .qty          int|None  adet (None = bilinmiyor; tahmin yok)
        .desc         str    ürün açıklaması
        .item_group   str    'Lisans upgrade V8.x→V9.1', 'Yazılım', 'Donanım (halef belirlenemedi)', 'Lisans (tam)'
        .kind         str    kalem tipi (offer.eval.TYPES: upgrade lisans paketi / tam lisans / opsiyon yazılım / ...)
        .reason       str    neden (Dayanak)
        .finding_ids  list[str]  ilgili Finding ID'ler
    oi.engineering    -> list[EngRow]   (type, hours = HEP None: saati ekip girer, desc = açıklama + analiz parametreleri, note)
    oi.technical      -> Technical (siemens[], customer[], out_of_scope[])
    oi.other_costs    -> [(type, provider, text, qty|None, neden)]
    oi.confirm        -> [(konu, aksiyon)]   tek 'Teyit edilecek noktalar' listesi
    oi.po_notes       -> ['AS RT PO: n', 'OS PO: n']  yalnız bilgi (PO paket adedi hesaplanmaz)
    oi.risk_inputs    -> PCS7 risk kalemine girdi olabilecek BLOCKER / RİSK bulguları (yüzde yazılmaz)

FİYAT, saatlik ücret, saat hesabı ve PO paket adedi YOKTUR.
"""
from __future__ import annotations

from ..pricing import EngRow, PricingDraft as OfferInputs, Product, Technical, build_draft

build_offer_inputs = build_draft

__all__ = ["OfferInputs", "Product", "EngRow", "Technical", "build_draft", "build_offer_inputs"]
