# Gece planı (2026-12-15 → 16): kesintiye dayanıklı iş kuyruğu

İlke: küçük, doğrulanmış adımlar. Her adım bitince (tam pytest + demo QA + gerçek paket QA + T2 ölçümü + sızıntı taraması) commit + push. Kullanım limiti dolarsa ajanlar durur; sonraki uyanışta bu dosyadaki ilk bitmemiş madde sürdürülür. Yarım iş commit edilmez.
Ajan kuralları: dosya sahipliği ayrı; yalnız Edit / Write; ortak ağaçta git stash / checkout / restore / reset YASAK; müşteri verisi repoya girmez.

| # | İş | Durum |
|---|---|---|
| 1 | NetPro görünümü: Excel ve HW sayfasına bağlama (Tür / Aktif / Subnet / arayüzler), `checks.py` partner_station düzeltmesi | YAPILDI (9f7cfad) |
| 2 | NetPro çizimi NetPro gibi: bus çizgileri, CP kartından bus'a kablo, tıklayınca aşağı açılan tablo | YAPILDI (9f7cfad) |
| 3 | Envanter 'Mevcut durum': AS RT PO, OS RT PO, archive tag sayıları | YAPILDI |
| 4 | Envanter OS tarafı: okuyucu `parsers/os_detail.py` YAPILDI (9f7cfad); envantere bağlama (OS projeleri sütunları + 'OS detayı' sayfası), wincc_conn 11 / 13 sütun düzeltmesi | YAPILDI |
| 5 | Siemens iç AI promptu kapsam matrisi `docs/PROMPT_KAPSAM.md` YAPILDI; doğruluk düzeltmeleri 1–4 (FW bilinmeyen modül, 'yok' kapsamı, BLK_UNUSED, PDM / LM) YAPILDI (9f7cfad) | eksikler sırada (6–10) |
| 6 | 'BACKUP FORENSIC COVERAGE' tablosu (alt sistem / beklenen konum / bulundu / parse / güven / eksik / dış girdi) + her 'VERİ YOK' için neden sınıfı A–J | YAPILDI (tablo + istenecek veri + saha planı; neden sınıfı metinden türetiliyor) |
| 7 | Müşteriden istenecek veri listesi (66) ve saha doğrulama planı (68) çıktıları | YAPILDI |
| 8 | Yeni exe / derin paket CI kontrolü (kullanıcı) | kullanıcıda |

Kaynak: `siemens_prompt_ozet.md` (scratchpad), kullanıcının verdiği iç AI promptu.
| 9 | Download etkisi (AS başına), `LIB_MASTERDATA_DIFF`, 6 boyutlu hazırlık özeti | YAPILDI; SFC + 410-5H H-system ve F-System kombinasyonları kaynaksız = MANUAL (karar bekliyor) |
