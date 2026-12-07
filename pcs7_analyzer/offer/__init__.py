"""Teklif Excel'i (fiyatlama şablonu) doldurma paketi. FİYAT YOK: fiyat / maliyet / saatlik ücret okunmaz, yazılmaz.

- `xlsxread`: ortak xlsx okuyucu (gizli / fiyat sayfaları atlanır)
- `mlfb_lookup`: MLFB -> açıklama (CSV / xlsx / PDF best-effort; fiyat sütunu okunmaz)
- `rules`: backup Analysis -> teklif girdileri (`OfferInputs` = `pricing.PricingDraft`)
- `excel`: şablon doldurma / şablonsuz taslak / dayanak
- `eval`: aracın çıktısı ↔ gerçek teklif karşılaştırması
Uygulama gövdesi şimdilik `pcs7_analyzer.pricing` içinde; `rules` ve `excel` o modülün ilgili kısımlarını açar.
"""
