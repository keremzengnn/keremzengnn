# Açık işler (tek liste)

Güncelleme: 2026-12-06 (Aksa turu sonrası). Bakım: `pcs7-organizer` agent'ı. Yapılınca satır silinmez, "Kapandı" bölümüne taşınır.
Müşteri verisi, fiyat ve gerçek proje adı bu dosyaya yazılmaz. Yeni oturum: önce `docs/HANDOFF.md`, sonra bu dosya.

## Senden bekleyen (kullanıcı)
- **Kararlar:** FAZ 2 (teklif Excel'ini doldurma; kod yazılmadan açık onay, fiyat/maliyet yok) · FAZ 4 öneri listesinden seçim (kod yazılmaz) · `v1.0.0` tag'i (`__version__` hook yüzünden elle düzenlenir; v1.0.1 bırakıldı).
- **Girdiler (acil değil):**
  - Taze raporlar, yeni exe ile: H + ET 200M, PN, çok projeli/S7-300, yalnız OS (yapi_tanisi, blockmap_tanisi, log.txt).
  - HW Config `.cfg` export'ları: PN station, standart (H olmayan) S7-400, PC station, IM firmware'i görünen örnek.
  - Tek zip: backup + installedsftwexport.csv + License keys.csv (uçtan uca test).
  - Mp_pdcs'te License Information'daki AS RT PO değeri (MELDOM kuralının ikinci doğrulaması).
  - NetPro: bağlantı tablosu ekran görüntüsü (ART/TYPE kodlarını anlamlandırmak için) ve Mp_pdcs'te Plant-Ethernet'e bağlı 3 projenin adı (Ethernet 17 satır doğrulaması).
  - WinCC bağlantı türü (named / Industrial Ethernet) için: birden fazla bağlantılı bir OS projesinin `yapi_tanisi` probu (aşağıda) veya ham `.mdf` satırlarına bakmaya izin.
- `D:\Claude_Terminal\Calisma\` altındaki müşteri verili çalışma klasörleri silinmeli (`hwdisc`, `osrole`, `po_nolt`, `arch_pdf`, `lic`, `lic2`, `out`, `scr`, `rev`, `rev2`, `art`, `netz2`, `wcc_conn`, `dev5demo`, `dev8demo`).

## Bende bekleyen (geliştirici / sonraki agent)
- **Doküman kaynağı (2026-12-06 turu):** eklendi — OS_LIMITS, LIC_ARCHIVE_TAGS, LIC_PDM_TAGS, AS_MIN_PO_MEMORY (+ `min_po_by_memory.csv`), HW_CPU_PROPS (CPU_RT yerine genel Local Data kuralı), LIB_APL_BASIS_PAIR, OS_LANGUAGE (Asian text), HW_RELEASED_DROPPED (+ `released_modules_V9.1.csv`). PH/IS V8.x→V9.1 lisans kademesi V8.x→V9.0 paketiyle kapandı. **Hâlâ dokümanda yok (kural uydurulmaz):** CPU 410 NTP / saat senkronizasyonu (CPU 410'a özel kural yok; yalnız [1] 9.3.3 CPU clock ayarı ve 9.4.1 network adapter time-of-day mode), Condition Monitoring PO ağırlığı, CPU_RT'ye özel local data, Türkçe dil ayarı, IM 153-4 PN FW (Released Modules'ta FW V4.x; HW_RELEASED zaten FW'ye bakar), CP 443-5 / ET 200pro (V10.0 SP2 listesinde duruyor, V9.1'den düşmedi), Basis library alt sınırı (Basis / APL Readme gerekir). Kalan: Released Modules V9.0 SP1 / V9.0 / V9.1 SP2 geçmişi, compat matrisi, Condition Monitoring için Licenses/Maintenance Station dokümanı.
- **TCiR FW tutarsızlığı (kaynaklar arası):** [1] 4.3 "CPU 410-5H FW ≥ V8.1" ve library ≥ V8.1 diyor, HW_CPU410_FW_TCIR (Basis Readme 5.2 / APL Readme 4.4) FW < V8.2 işaretliyor. Karar: hangi eşiğin kullanılacağı (kullanıcı).
- **Gerçek veriyle doğrulanacak:** WinCC bağlantı tipleri (OPC / Industrial Ethernet yalnız sentetik), NetPro subnet tip kodu 0x145101 ve ART/TYPE kodları, `RELID 1315839` H yedek CPU-station bağı (maskeli tanıdan gözlem), SETTINGS.OM rolü, `report.unique_stations` çift AS tekilleştirmesi (kök neden analyze'da teyit edilmedi).
- Envanter `.mdf`'leri analizden ayrı ikinci kez okur (önbellek yok); envanterde çözülemeyen kanal birimi unknown'a gitmiyor.
- `log.txt` ve `compare` etiketleri hâlâ mutlak yol taşıyor (destek paketi maskeli).
- Teyit listesinde aksiyon niteliğindeki LOW bulgular (FC 64 KB, know-how protection, AS-AS haberleşme): doğrulanmış bulguya çevrilip risk tablosuna alınması kullanıcı kararı.
- Ajan kuralı: dosya yalnız Edit/Write ile; brief'lerde "Bash/Python ile dosya yazma yasak" cümlesi kalmalı (bu turda yine 2 ihlal oldu).

## Karar notları (Aksa turu, 2026-12-06)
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
- Açık işler turu (2026-12-06): WinCC bağlantıları envanter sayfası + yapi_tanisi probu + uçtan uca test · OS rolü SETTINGS.OM (analyze, envanter, rapor) · `confirm.prune` rapora bağlı · yalnız-OS raporu güvencesi, Word hücre kesmesi, çift AS satırı, etiketsiz MLFB, durum etiketleri + 5 yeni QA kontrolü · NetPro ağ yapısı rapor/Excel'e bağlı (`an.net_structure`) · LICENSES metni `chain_text`'ten, yedekli server sayımı testli · çıktılarda yalnız backup adı, Installed Software / ALM kaynak adı · CEXTTYPE-only MLFB kanıt değil · reddedilen ağaç station'lı projede `.s7h` fallback · `release-check` öz-kontrol (`--self`) · H yedek CPU-station bağı.
- FAZ 0 (gitignore + guard testi) · FAZ 1A (belirsizlik dili) · FAZ 3 (v1.0.0, destek paketi, release-check, veri kalitesi).
- HW ağacı (hOmSave7), DP adresi okuyucu, PO okuyucu, Installed Software + ALM okuyucu, lisans upgrade zinciri (`ca1f153`).
- Aksa turu: envanter Hardware/Özel bloklar/Mevcut durum düzeni, rapor temizliği (AS STOP, "@", lisans kaynağı, backup yeterlilik), NetPro bağlantı listesi, OS PO proje başına, AS RT PO MELDOM.
