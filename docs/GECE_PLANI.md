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

### Prompt checklist paketleri (2026-12-16; ayrıntı `docs/PROMPT_KAPSAM.md` §5, liste `docs/PROMPT_CHECKLIST.md`)

Dosya sahipliği ayrık: aynı anda koşan iki paket aynı dosyayı düzenlemez. Her paket: tam pytest + demo QA 0 HATA + mock e2e + `pcs7-reviewer`, sonra commit; ardından checklist satırları koda bakılarak güncellenir.

| # | Paket | Sahip dosyalar | Test | İş | Durum |
|---|---|---|---|---|---|
| 10 | PK-2 Çıktı davranış korumaları + genel hüküm (34, 74, 0AT, R2–R4, R7, R10, R11, R17, R18, R23, R24) | `report.py`, `excel_report.py`, `qa.py`, `index_page.py` | `tests/test_behavior_guards.py` | M | sırada (1.) |
| 11 | PK-1 Forensic kapsam tamamlama (0, 0A, 0AP–0AS, 0O, 0P, 0Z, 0AA, 0AK, 0AL, 2, 21, 37, 53, 66, R26) | `readiness.py`, `discovery.py`, `unknown.py`, `quality.py`, `confirm.py`, `cli.py` (yalnız JSON yazımı) | `tests/test_forensic_coverage.py` | M | sırada (10 ile paralel) |
| 12 | PK-6 Prosedür: compile sırası, dry-run planı, rol bazında update / clean install, DL_NO + HW değişimi = MANUAL (61, 62, 67, 13, R13) | `roadmap.py` | `tests/test_roadmap_procedure.py` | S–M | sırada (10, 11 ile paralel) |
| 13 | PK-4 OS detayından bulgu (29–32, 35, 36, 42, 44–46, 0T–0V, 0AH) | `checks.py`, `parsers/os_detail.py` | `tests/test_os_checks.py` | M | sırada (10–12 ile paralel) |
| 14 | PK-3 ES tarafı kanıt: LOADPROT bağlama (64), s7asrcom source ↔ FB (7, 8, 0G, 0AN) | `analyze.py`, `parsers/loadrefs.py`, yeni `parsers/s7sources.py`, `probes.py`, `collect.py`, `inventory.py` | `tests/test_loadprot_wiring.py`, `tests/test_s7sources.py` | M (source L) | sırada (paralel; source kısmı gerçek yapı bekler) |
| 15 | PK-7 HW derinliği (3, 5, 6, 17–20, 23, 25, 27, 47, 58, 0K–0M, 0Q, 0AD) | `parsers/hwtree.py`, `parsers/netze.py`, `parsers/netpro.py`, `hw_view.py`, `data/hw_codes.json` | `tests/test_hw_depth.py` | L | gerçek .cfg + backup çifti / yeni paket bekler (ACIK #3) |
| 16 | Karar bekleyen: 70 Confidence MEDIUM (bulgu modeli), DRIVER71 sınıfı, download MANUAL kombinasyonları | - | - | - | kullanıcıda |
| PK-1..PK-4, PK-6 | Forensic kapsam (29 alt sistem, forensic_coverage.json), çıktı korumaları + hüküm, OS_ check'leri, LOADPROT bağlama, compile / dry-run / kurulum tabloları | YAPILDI (checklist durumları güncellenecek); PK-7 (HW derinliği) gerçek .cfg + backup çifti bekliyor |
