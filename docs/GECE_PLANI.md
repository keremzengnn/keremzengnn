# Gece planı (2026-12-15 → 16): kesintiye dayanıklı iş kuyruğu

İlke: küçük, doğrulanmış adımlar. Her adım bitince (tam pytest + demo QA + gerçek paket QA + T2 ölçümü + sızıntı taraması) commit + push. Kullanım limiti dolarsa ajanlar durur; sonraki uyanışta bu dosyadaki ilk bitmemiş madde sürdürülür. Yarım iş commit edilmez.
Ajan kuralları: dosya sahipliği ayrı; yalnız Edit / Write; ortak ağaçta git stash / checkout / restore / reset YASAK; müşteri verisi repoya girmez.

| # | İş | Durum |
|---|---|---|
| 1 | NetPro görünümü: Excel ve HW sayfasına bağlama (Tür / Aktif / Subnet / arayüzler), `checks.py` partner_station düzeltmesi | ajan çalışıyor |
| 2 | NetPro çizimi NetPro gibi: bus çizgileri (Ethernet / PROFIBUS), CP kartından bus'a kablo, IPC CP / IE General'dan bus'a, tıklayınca bağlantılar aşağı açılır | sırada |
| 3 | Envanter 'Mevcut durum': AS RT PO, OS RT PO, archive tag sayıları | sırada |
| 4 | Envanter OS tarafı derinleştirme: ekran / çözünürlük, bağlantı türü, dil, custom script (C / VBS / PDL gömülü), time sync, picture tree ↔ plant hierarchy, faceplate sürümleri | araştırma sırada |
| 5 | Siemens iç AI promptu (75 bölüm + 0A–0AT forensic) karşılaştırması: kapsam matrisi `docs/PROMPT_KAPSAM.md`; eksikleri kapat | sırada |
| 6 | 'BACKUP FORENSIC COVERAGE' tablosu (alt sistem / beklenen konum / bulundu / parse / güven / eksik / dış girdi) + her 'VERİ YOK' için neden sınıfı A–J | 5'ten sonra |
| 7 | Müşteriden istenecek veri listesi (66) ve saha doğrulama planı (68) çıktıları | 6'dan sonra |
| 8 | Yeni exe / derin paket CI kontrolü (kullanıcı) | kullanıcıda |

Kaynak: `siemens_prompt_ozet.md` (scratchpad), kullanıcının verdiği iç AI promptu.
