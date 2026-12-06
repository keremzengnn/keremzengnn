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
- **Tag Management bağlantıları (WinCC) — YAPILDI, doğrulama dar:** `parsers/wincc_conn.py` OS `.mdf` sayfalarından (`MCPTCONNECTION` + `MCPTCHANNELUNIT`, SQL attach yok) bağlantı adı + kanal birimi okur (bağlantı satırı sabit alan int16 @6 = kanal birimi ID; kanal birimi satırı int16 @0 = ID, projeye göre değişir). Rapora (HTML/MD/Excel; Word'de yok) "WinCC bağlantıları" bölümü. Gerçek veride yalnız Named ×1 ve TCP/IP ×1 görüldü; OPC / Industrial Ethernet (II) gerçek veriyle görülmedi (sentetik testte var); Mp_pdcs'te bir bağlantının kanal ID'si (128) birim tablosunda yok → "diğer" + unknown. Sütun sayısı 12/14 dışı sürümlerde satır atlanır. Envanter workbook'una sayfa eklenmedi; `probes.wincc_conn_probe` yapi_tanisi'ye bağlı değil. Sonraki adım: farklı tiplerde çok bağlantılı bir OS projesiyle doğrulama, envantere sayfa, `analyze_source` uçtan uca test.
- **NetPro ağ yapısı:** `parsers/netze.py` `read_structure` (subnet tip + node sayısı) yazıldı, rapora BAĞLI DEĞİL. Subnet adı / S7-Subnet-ID çözülmedi; Ethernet 17 satır doğrulanamadı. S7 bağlantı listesi (`parsers/netpro.py`, `netpro_view.py`) rapora/envantere/Excel'e bağlı; ART/TYPE kodu anlamlandırılmadı (tabloda yok). Tip kodu 0x145101 (subnet) bilinmiyor.
- OS rolü entegrasyonu: `analyze` + `collect.needed` YAPILDI (`OsProject.role_source`; dosyadan yüksek güvenli rol addan üstün, standby/es/reference yalnız addan). Kalan: `inventory.py` (hâlâ `os_role(ad)`), rapor/lisans katmanında `role_source` kullanımı.
- `report.confirm_items`: `_extra_confirm` çıktısı `confirm.prune(an, items)` ile süzülmeli (tek satır; çağıran FC/OB, STEP 7 .cfg, zinciri tam S7 program maddeleri teyitten çıkar).
- Yalnız-OS raporunda yanlış güvence (boş OS tablosu, "engelleyici yok"), Word hücre kesmesi, çift AS satırları (Word Tablo 4), etiketsiz/ham MLFB kalemleri, durum etiketi tutarsızlığı, qa yeni kontroller.
- Lisans CSV: PH/IS V8.x→V9.1 satırı eksik; LICENSES metni `licenses.chain_text` ile birleşecek; yedekli OS server sayımı.
- 11 belge kaynaklı yeni kontrol (min PO bellek tablosu, OS limitleri vb.), Released Modules geçmişi, compat matrisi.
- `rapor.json` Installed Software kaynak dosya adı maskeleme; Nolt "ağaç yetersiz doğrulandı" uyarısına rağmen ağaçtan rapor (kod yolu gözden geçirilecek).
- Çıktılarda backup kök yolu (mutlak) `index.html`, `rapor.json`, `envanter_ozet.json`, yol haritasında duruyor (Kaynak sütunları temiz); istenirse klasör adına indirilir.
- `release-check` komutu repoda yok (CLAUDE.md/HANDOFF'ta anılıyor): ya eklenir ya dokümandan çıkarılır.
- Bash ile dosya yazan ajan ihlalleri bu turda iki kez görüldü (testler Edit ile yeniden uygulandı); ajan brief'lerinde "Bash/Python ile dosya yazma yasak" cümlesi kalmalı.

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
- FAZ 0 (gitignore + guard testi) · FAZ 1A (belirsizlik dili) · FAZ 3 (v1.0.0, destek paketi, release-check, veri kalitesi).
- HW ağacı (hOmSave7), DP adresi okuyucu, PO okuyucu, Installed Software + ALM okuyucu, lisans upgrade zinciri (`ca1f153`).
- Aksa turu: envanter Hardware/Özel bloklar/Mevcut durum düzeni, rapor temizliği (AS STOP, "@", lisans kaynağı, backup yeterlilik), NetPro bağlantı listesi, OS PO proje başına, AS RT PO MELDOM.
