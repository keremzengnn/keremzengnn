# Açık işler (tek liste)

Güncelleme: 2026-12-07 (durum analizi eklendi; HEAD `93b3f0e`, CI kırmızı, bkz. "Durum analizi"). Bakım: `pcs7-organizer` agent'ı. Yapılınca satır silinmez, "Kapandı" bölümüne taşınır.
Müşteri verisi, fiyat ve gerçek proje adı bu dosyaya yazılmaz. Yeni oturum: önce `docs/HANDOFF.md`, sonra bu dosya.

## Durum analizi (2026-12-07, organizer; kod değişmedi)
**Gerçek durum:** HEAD `93b3f0e` (bu dosyadaki "son commit 119f447" eski). Sürüm 1.0.0 (`__init__` = pyproject = CHANGELOG ilk başlık); `v1.0.0` tag'i YOK; CHANGELOG'da 1.0.0 sonrası iş (HW ağacı, PO, lisans, NetPro, doküman kuralları, offer/) yazılmamış. exe klasörü (D:\...\PCS7Analyzer_exe) bu ortamdan görülemez: bilinmiyor.
**CI kırmızı:** `119f447`'den sonraki 5 commit'in hepsi `failure` (son: `93b3f0e`). Kök neden: `offer/catalog.py` `.gitignore`'daki `*catalog*` yüzünden hiç commit edilmedi; HEAD'de `tests/test_pricing.py` `from . import catalog` ile toplama hatası veriyor (temiz checkout'ta doğrulandı). Çalışma ağacı çözümü (commit'siz): `offer/mlfb_lookup.py` (untracked) + `data/license_items_V10.0.csv` (untracked) + `pricing.py`/`offer/*` değişiklikleri + `tools/teklif_degerlendir.py` (untracked) + iki eski CSV silinmiş. Çalışma ağacında test: 886 geçti, 1 kaldı (`test_pricing.py::test_full_mode_os_server_catalog`, `_no_standby` sonrası beklenmeyen MLFB). Yani: commit edilebilir durumda değil; önce o test düzelir, sonra tek commit.
**Hedef maddeleri (CLAUDE.md 1-9, FAZ 2, anket):**
| Madde | Durum | Neden | Veri |
|---|---|---|---|
| 1 Proje kimliği | TAMAM | multiproject/proje/versiyon + kaynak dosya | gerçek (3+ proje turu) |
| 2 AS envanteri | TAMAM (kısmen gerçek) | HW ağacı hOmSave7 + cfg + .s7h; PN/PC station/standart S7-400 örneği yok | gerçek (test projesi + 3 cfg) |
| 3 HW uyumluluk | TAMAM | Released V10.0 SP2 + V9.1 düşenler; V9.0/9.0SP1/9.1SP2 geçmişi yok | gerçek HW ile, liste sentetik değil |
| 4 Block klasörleri | TAMAM | subblk, kategori, instance | gerçek (A/B/C) |
| 5 Riskli içerik | TAMAM | checks.py 63 kontrol, `func=None` yok; safety/standart OB ayrımı ve Drive ES kalıbı kaynaksız | gerçek+sentetik |
| 6 Block ↔ AS eşleme | KISMİ | ID zinciri bir projede 15/15; H yedek CPU RELID 1315839 maskeli tanıdan gözlem | gerçek (kısmi) |
| 7 OS yapısı | KISMİ | rol SETTINGS.OM + ad; OPC/IE bağlantı tipleri sadece sentetik; .mdf okuyucu deneysel | karışık |
| 8 Tutarlılık | TAMAM (mantık) | ES↔server, client grupları, compare; Duplicator yapısı bilinmiyor | büyük ölçüde sentetik |
| 9 Özet/açık konular | TAMAM | Teyit edilecek noktalar, veri kalitesi, yeterlilik | gerçek |
| FAZ 2 teklif Excel'i | KISMİ | kural + şablon doldurma var; rapor hizalaması yapıldı (`eb04077`); gerçek teklifle `offer_eval` hiç koşmadı; CI kırık | sentetik |
| Ekip anketi (COMM_HIDDEN, PROJ_STANDARD, setup/add-on) | KISMİ | kodlandı; Drive ES, plant hierarchy, safety/standart OB, Safety Matrix proje tespiti YOK | sentetik |
| PO (AS RT / OS) | TAMAM, 2. teyit bekliyor | MELDOM kuralı bir projede License Information ile birebir; 1 projede 1059/1060 farkı nedensiz | gerçek (2 proje) |
**Gerçek backup ile teyitsiz kritik varsayımlar (önem sırası):** (1) NetPro subnet tip 0x145101 + ART/TYPE kodları; (2) WinCC bağlantı tipleri (OPC / Industrial Ethernet) + `.mdf` Tag Management tablo/sayfa okuyucusu (`wincc_mdf`, SQL ile test yok); (3) `RELID 1315839` H yedek CPU-station; (4) `report.unique_stations` çift AS kök nedeni; (5) SETTINGS.OM ProjectType rol alanı; (6) COMM_HIDDEN; (7) "3 hane = V10.0" author çıkarımı; (8) DBT dBASE III/IV; (9) .bmo/.bac/.pas düz metin varsayımı (`wincc_scripts`, yeni, ilk gerçek turda bakılmadı) ve PDL yapı prob'u; (10) XUTILS OPTYPE, WinCC diagnose, Duplicator yapısı, `LOCALID` (HW bağlantı tablosu, yalnız sentetik yazıcıda).
**Doküman tutarsızlıkları:** CLAUDE.md "Teklif Excel'i" ve HANDOFF §3 `offer/catalog` yazıyor, gerçek ad `mlfb_lookup` (`catalog` adı .gitignore ile çakıştı). HANDOFF veri listesinde `teklif_kalemleri_V10.0.csv`, `full_licenses_V10.0.csv` var; çalışma ağacında `license_items_V10.0.csv`'ye taşındı. HANDOFF "~726 test / ~444 test" eski (şimdi 889 test). HANDOFF/ACIK_ISLER "son commit 119f447" eski. CLAUDE.md "excel_report 8 sayfa" ve tablo adları sonradan genişlemiş olabilir (kontrol edilmedi). `git status --ignored pcs7_analyzer tests tools`: yalnız `__pycache__` ignore, kaynak dosya ignore edilmemiş; fakat 3 kaynak/veri dosyası untracked (yukarıda).
**Önerilen sonraki 5 iş (değer/efor):** (1) kalan 1 testi düzelt, tek commit + push, CI yeşil (efor düşük, değer çok yüksek: 5 commit'tir CI kırık) · (2) `v1.0.0` tag + CHANGELOG 1.1.0 girdisi + exe'yi D:\ klasörüne koyma (düşük/yüksek) · (3) kullanıcıyla `offer_eval` yerel koşusu, kapsama yüzdesi (orta/yüksek) · (4) taze yapi_tanisi/blockmap_tanisi/log turu: NetPro, WinCC bağlantı, script, RELID teyidi (kullanıcı eforu düşük, değer yüksek) · (5) TCiR eşik kararı (kullanıcı, 1 satır) + HANDOFF/CLAUDE.md eski adların düzeltilmesi (düşük/orta).

## Senden bekleyen (kullanıcı)
- **Yerel çalıştırma:** Son geri bildirim turundaki müşteri backup'ı ile `offer_eval` (teklif taslağı kapsama ölçümü, yerelde; çıktı repoya girmez).
- **Opsiyonel girdiler:** KG_STPCS7 katalog PDF (MLFB açıklamaları için) · Drive ES örnek block author'ı (kalıp çıkarmak için) · F manual bölümü (safety / standart OB ayrımı kuralı için kaynak yok).
- **Kararlar:** HW_CPU410_FW_TCIR eşiği ([1] 4.3 FW ≥ V8.1 mi, Readme V8.2 mi) · FAZ 4 öneri listesinden seçim (kod yazılmaz) · `v1.0.0` tag'i (`__version__` hook yüzünden elle düzenlenir; v1.0.1 bırakıldı). FAZ 2 kapsamı onaylandı (kararlar DECISIONS.md'de), kod ilerliyor.
- **Girdiler (acil değil):**
  - Taze raporlar, yeni exe ile: H + ET 200M, PN, çok projeli/S7-300, yalnız OS (yapi_tanisi, blockmap_tanisi, log.txt).
  - HW Config `.cfg` export'ları: PN station, standart (H olmayan) S7-400, PC station, IM firmware'i görünen örnek.
  - Tek zip: backup + installedsftwexport.csv + License keys.csv (uçtan uca test).
  - Mp_pdcs'te License Information'daki AS RT PO değeri (MELDOM kuralının ikinci doğrulaması).
  - NetPro: bağlantı tablosu ekran görüntüsü (ART/TYPE kodlarını anlamlandırmak için) ve Mp_pdcs'te Plant-Ethernet'e bağlı 3 projenin adı (Ethernet 17 satır doğrulaması).
  - WinCC bağlantı türü (named / Industrial Ethernet) için: birden fazla bağlantılı bir OS projesinin `yapi_tanisi` probu (aşağıda) veya ham `.mdf` satırlarına bakmaya izin.
- `D:\Claude_Terminal\Calisma\` altındaki müşteri verili çalışma klasörleri silinmeli (`hwdisc`, `osrole`, `po_nolt`, `arch_pdf`, `lic`, `lic2`, `out`, `scr`, `rev`, `rev2`, `art`, `netz2`, `wcc_conn`, `dev5demo`, `dev8demo`).

## Bende bekleyen (geliştirici / sonraki agent)
- **FAZ 2 (teklif Excel'i) devam ediyor:** `pcs7_analyzer/offer/` (xlsxread, catalog, rules/OfferInputs, excel, eval) + `teklif_taslak.xlsx` / `teklif_dayanak.xlsx`; çalışma ağacında `pricing.py`, `offer/rules.py`, `settings.py`, `data/pricing_texts.json`, `tests/test_pricing.py` değişiklikleri commit'siz (başka agent). Sıradaki: supervisor değerlendirmesi (rapor hizalaması: lisans bölümü = teklif Ürün listesi satırları, istasyon sayıları satırı, tek opsiyon/add-on tablosu), sonra gerçek backup ile `offer_eval` (yerel).
- **Açık geliştirme:** Drive ES kalıbı (örnek author yok) · plant hierarchy okuyucu · Safety Matrix proje tespiti (şimdilik yalnız Installed Software) · safety / standart OB ayrımı kuralı (kaynak yok, uydurulmaz) · Basis/APL Readme + Released Modules V10.0 SP2 sayfa eşlemesi (`data/doc_pages.json` şu an [1] 106, [7] 31, [8] 174 bölüm) · TCiR eşik kararı (yukarıda, kullanıcı).
- **Gerçek backup ile doğrulanacak (ek):** COMM_HIDDEN, NetPro, WinCC bağlantı tipleri; teklif eval gerçek backup ile.
- **Doküman kaynağı (2026-12-06 turu):** eklendi — OS_LIMITS, LIC_ARCHIVE_TAGS, LIC_PDM_TAGS, AS_MIN_PO_MEMORY (+ `min_po_by_memory.csv`), HW_CPU_PROPS (CPU_RT yerine genel Local Data kuralı), LIB_APL_BASIS_PAIR, OS_LANGUAGE (Asian text), HW_RELEASED_DROPPED (+ `released_modules_V9.1.csv`). PH/IS V8.x→V9.1 lisans kademesi V8.x→V9.0 paketiyle kapandı. **Hâlâ dokümanda yok (kural uydurulmaz):** CPU 410 NTP / saat senkronizasyonu (CPU 410'a özel kural yok; yalnız [1] 9.3.3 CPU clock ayarı ve 9.4.1 network adapter time-of-day mode), Condition Monitoring PO ağırlığı, CPU_RT'ye özel local data, Türkçe dil ayarı, IM 153-4 PN FW (Released Modules'ta FW V4.x; HW_RELEASED zaten FW'ye bakar), CP 443-5 / ET 200pro (V10.0 SP2 listesinde duruyor, V9.1'den düşmedi), Basis library alt sınırı (Basis / APL Readme gerekir). Kalan: Released Modules V9.0 SP1 / V9.0 / V9.1 SP2 geçmişi, compat matrisi, Condition Monitoring için Licenses/Maintenance Station dokümanı.
- **TCiR FW tutarsızlığı (kaynaklar arası):** [1] 4.3 "CPU 410-5H FW ≥ V8.1" ve library ≥ V8.1 diyor, HW_CPU410_FW_TCIR (Basis Readme 5.2 / APL Readme 4.4) FW < V8.2 işaretliyor. Karar: hangi eşiğin kullanılacağı (kullanıcı).
- **Gerçek veriyle doğrulanacak:** WinCC bağlantı tipleri (OPC / Industrial Ethernet yalnız sentetik), NetPro subnet tip kodu 0x145101 ve ART/TYPE kodları, `RELID 1315839` H yedek CPU-station bağı (maskeli tanıdan gözlem), SETTINGS.OM rolü, `report.unique_stations` çift AS tekilleştirmesi (kök neden analyze'da teyit edilmedi).
- Envanter `.mdf`'leri analizden ayrı ikinci kez okur (önbellek yok); envanterde çözülemeyen kanal birimi unknown'a gitmiyor.
- `log.txt` ve `compare` etiketleri hâlâ mutlak yol taşıyor (destek paketi maskeli).
- Teyit listesinde aksiyon niteliğindeki LOW bulgular (FC 64 KB, know-how protection, AS-AS haberleşme): doğrulanmış bulguya çevrilip risk tablosuna alınması kullanıcı kararı.
- Ajan kuralı: dosya yalnız Edit/Write ile; brief'lerde "Bash/Python ile dosya yazma yasak" cümlesi kalmalı (bu turda yine 2 ihlal oldu).

## Karar notları (geri bildirim turu, 2026-12-06)
- AS RT PO: ana kaynak MELDOM instance sayımı (driver ve `.s7l` hariç, proje toplamı); License Information ile bir projede birebir (371). TransferLog yalnız yedek; TransferLog 0 çıkan projelerde kesin sayılmaz. OS PO: `Info.LicCount`, OS projesi başına gösterilir.
- Hardware: submodule/interface/slot yok; Station · Tür · MLFB · Model · FW · Adet · V10.0 SP2. DP adresi çıktıdan kalktı (okuyucu kodda). Word AS tablosunda station başına V10.0 SP2 özeti; Tablo 1-6 numaraları değişmedi.
- "@" ile başlayan dosyalar standart; hiçbir yerde custom değil (OS fark listelerinden de çıkarıldı). AS STOP ifadesi ve "Farklı tarihli backup" bulgusu kaldırıldı.
- Backup yeterlilikten çıkarılanlar: PC hardware envanteri, arşiv, Logon, diagnostics, chart verisi, OS PC kopyası isteği, HW Config export eksik. Kalanlar: OS PC 3rd party yazılım (müşteri sorusu), Configuration Studio export.
- NetPro / PC station müşteriden istenmez, backup'tan okunur; okunamazsa teyit.

## Riskli / bilinen sınır
- Destek paketi maskelemesi yalnız mutlak yolları kapsar; serbest metin (proje/station adı) maskelenmez, kullanıcıya yazılı uyarı var.
- "3 hane = V10.0" author sürüm çıkarımı gerçek veriyle teyitsiz.
- OS PO: License Information ile backup arasında 1 fark görülen bir proje var (1059 / 1060); neden bilinmiyor.
- code.siemens.com taşıması şimdilik yok (FAZ 4 listesinde).

## Kapsam dışı kararlar (değişmez)
Fiyat/maliyet/kur/marj işlenmez · halef tahmini yok ("halef belirlenemedi") · FAT/SAT/eğitim kalemi yok · Kalkulasyon xlsm kapsam dışı · kullanıcı çıktısında belirsizlik dili yok (iç Confidence modeli kalır) · IP/MAC çıktıya girmez.

## Kapandı
- Müşteri geri bildirimi (`aff5aa6`): envanter notları sade, özel blok detayı gruplu, lisans paketleri MLFB ile, teyit listesi budandı (`confirm.prune`), H yedek CPU-station bağı (RELID 1315839), SETTINGS.OM OS rolü.
- Doküman kuralları (`0226afa`): Licenses V10.0 [7], Released V9.1 [8], FAQ 38855207 [9] kaynaklı OS_LIMITS, LIC_ARCHIVE_TAGS, LIC_PDM_TAGS, AS_MIN_PO_MEMORY, HW_CPU_PROPS, LIB_APL_BASIS_PAIR, HW_RELEASED_DROPPED, OS_LANGUAGE; `released_modules_V9.1.csv`, `min_po_by_memory.csv`; PH/IS kademe paketi (`licenses._step_rows`).
- Sayfa referansları (`deb412a`): `docrefs.py` + `data/doc_pages.json`; "s. NN" artık serbest.
- Ekip anketi (`119f447`): COMM_HIDDEN, PROJ_STANDARD (`an.project_class`), `required_setups.json` (Excel `Setup_Addon`), mevcut mimari özeti; Safety Matrix yalnız Installed Software'den.
- FAZ 2 başlangıcı (`119f447`, devam ediyor): `offer/` paketi (bkz. Bende bekleyen).
- Açık işler turu (2026-12-06): WinCC bağlantıları envanter sayfası + yapi_tanisi probu + uçtan uca test · OS rolü SETTINGS.OM (analyze, envanter, rapor) · `confirm.prune` rapora bağlı · yalnız-OS raporu güvencesi, Word hücre kesmesi, çift AS satırı, etiketsiz MLFB, durum etiketleri + 5 yeni QA kontrolü · NetPro ağ yapısı rapor/Excel'e bağlı (`an.net_structure`) · LICENSES metni `chain_text`'ten, yedekli server sayımı testli · çıktılarda yalnız backup adı, Installed Software / ALM kaynak adı · CEXTTYPE-only MLFB kanıt değil · reddedilen ağaç station'lı projede `.s7h` fallback · `release-check` öz-kontrol (`--self`) · H yedek CPU-station bağı.
- FAZ 0 (gitignore + guard testi) · FAZ 1A (belirsizlik dili) · FAZ 3 (v1.0.0, destek paketi, release-check, veri kalitesi).
- HW ağacı (hOmSave7), DP adresi okuyucu, PO okuyucu, Installed Software + ALM okuyucu, lisans upgrade zinciri (`ca1f153`).
- Önceki geri bildirim turu: envanter Hardware/Özel bloklar/Mevcut durum düzeni, rapor temizliği (AS STOP, "@", lisans kaynağı, backup yeterlilik), NetPro bağlantı listesi, OS PO proje başına, AS RT PO MELDOM.
