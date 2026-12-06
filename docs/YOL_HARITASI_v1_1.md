# Yol haritası v1.1: upgrade kararına götüren çıktı

Güncelleme: 2026-12-06. Durum takibi: `docs/ACIK_ISLER.md`. Kapsam kararları değişmez (fiyat yok, halef tahmini yok, FAT/SAT yok, hedef V10.0 SP2, çıktı Türkçe, doğrulanmayan her şey sonda "Teyit edilecek noktalar").

## Hedef (aracın cevaplaması gereken sorular)
1. Mevcut durum: PCS 7 / STEP 7 / WinCC sürümü, kurulu yazılım ve library sürümleri, CPU modeli ve firmware.
2. Donanım: station → rack → slot → MLFB/FW, dağıtık I/O (ET 200M, DP/PN); V10.0 SP2'de desteklenmeyen veya firmware güncellemesi gereken modüller.
3. Upgrade yolu: kaynak sürümden V10.0 SP2'ye kademeler ve her kademede gereken lisans paketleri (MLFB).
4. Mevcut PO (AS RT PO, OS PO) ve lisans ihtiyacı.

## Durum (2026-12-06)
| Paket | Durum |
|---|---|
| Rapor temizliği, belirsizlik dili, kalite paydası, envanter çapraz kontrolü | Yapıldı (`0146701`) |
| Lisans zinciri + MLFB tablosu (`licenses.py`, `license_upgrades_V10.0.csv`) | Yapıldı (`0a07401`); rapora bağlama sürüyor |
| Zip girdilerde HW memo okuma düzeltmesi, prob turu 2 | Yapıldı (`0a07401`) |
| HW ağacı ayrıştırıcısı (`parsers/hwtree.py`) | Sürüyor, tamamlandı: kullanıcının test projesi ve 3 cfg export ile doğrulandı (%95-100) |
| Mevcut lisans manuel girişi, Lisans_Upgrade sayfası, V9.1 SP2 metin düzeltmesi | Sürüyor |
| PO hesabı (OS: Info.LicCount, AS: TransferLog/MELDOM) | Okuyucu yapıldı; rapora bağlama sırada |
| Yeni raporların denetimi (docx/xlsx/html) | Sürüyor |
| Belgelerden yeni kontroller (adım 5): OS_LIMITS, archive/PDM tag, min PO, CPU props, APL-Basis çifti, OS dili | Yapıldı (`0226afa`); dokümanda olmayanlar (CPU 410 NTP, CM PO ağırlığı, CPU_RT, Türkçe dil, Basis alt sınırı) eklenmedi |
| Released Modules geçmişi (adım 6) | Kısmen: V9.1 listesi (`HW_RELEASED_DROPPED`); V9.0 SP1 / V9.0 / V9.1 SP2 bekliyor |
| Doküman sayfa referansları (`docrefs.py`) | Yapıldı (`deb412a`); Basis/APL Readme ve Released V10.0 SP2 eşlemesi açık |
| Ekip anketi kuralları (COMM_HIDDEN, PROJ_STANDARD, required_setups) | Yapıldı (`119f447`) |
| FAZ 2 teklif Excel'i (`offer/`) | Sürüyor; rapor hizalaması (lisans bölümü = Ürün listesi, istasyon sayıları satırı) supervisor'da; sonra yerel `offer_eval` |

## Sıra (her adımdan sonra pcs7-reviewer: tam test + demo QA + gerçek çıktıda yasak kalıp ve sızıntı taraması)
1. **HW ağacı** → entegrasyon (`inventory.py` Hardware sayfası, "Mevcut durum" station satırı, Released Modules karşılaştırması ağaçtan).
2. **Lisans çıktısı** (Excel + HTML/MD mühendis raporu) ve mevcut lisans girişi.
3. **Yazılım sürümleri** modülü (`swversion.py`): WinCC + APL author + `TEXTOM.S7VERS` + `S7CONTAI` alanları + `.mdf`; kanıtları birleştirir, çelişkiyi listeler.
4. **PO**: doğrulanmış sayım kuralı (`parsers/po_count.py`) + girdi sayımları; kesin değil ise ana tabloya girmez.
5. **Belgelerden çıkan yeni kontroller** (kaynaklı): OS limitleri, Türkçe dil ayarı, IM 153-4 PN FW, CPU 410 NTP, CP 443-5/ET 200pro, Condition Monitoring PO ağırlığı, CPU_RT local data, Basis library alt sınırı, archive tag, PDM tag.
6. **Released Modules geçmişi** (V9.1 SP2, V9.1, V9.0 SP1, V9.0 PDF'leri): "eski listede var, V10.0 SP2'de yok" bilgisi.
7. Yazılım uyumluluk matrisi (compat xlsx): ürün + sürüm √/x; boş hücre uyumlu sayılmaz.

## Kullanıcıdan beklenenler
- Yeni exe ile prob çıktıları (yapi_tanisi, blockmap_tanisi, log) farklı tiplerden.
- Gerçek bir projede License Information değerleri (PO kalibrasyonu için ikinci doğrulama).
- Müşteri PC'lerinden Installed Software listesi (SQL/opsiyon/sürüm).
- ps7lic V10.0 SP2 sürümü ve FAQ 38855207 eki (minimum PO).
- Güncel katalog (SP2 dönemi), V7.1 → V8.2 paketi için.
- FAZ 2 (teklif Excel'i) onayı, FAZ 4 seçimi.

## Prompt'lardan uygulanmayanlar (kullanıcı onayı: 2026-12-06)
İngilizce durum etiketleri · çıktıda CONFIRMED/INFERENCE/UNVERIFIED ayrımı · 16 bölümlü rapor yapısı · her bulguya URL/Entry ID · FAT/SAT içeren faz planı. Gerekçe: Türkçe, kompakt çıktı; offline çalışma; uydurma kaynak riski.
