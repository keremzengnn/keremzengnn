# Changelog

Biçim: [Keep a Changelog](https://keepachangelog.com/tr/1.1.0/), sürümleme: [SemVer](https://semver.org/lang/tr/).
Sürüm tek kaynağı `pcs7_analyzer/__init__.py` (`__version__`).

## [1.1.0] - 2026-12-10

### Eklendi
- `--collect` küçük keşif dosyalarını da paketler (s7extref, S7PPLOMX, ENV/DOTS*, AMDBase.dbn, XDBs, ES_LOC GEN logları; PH / chart keşfi için).
- OS proje veritabanı (.mdf) sayıları: WinCC tag, alarm, text library dili, bağlantı, User Administrator kaydı (silinmiş kayıtlar hariç).
- Paket sınırı ana OS .mdf için 512 MB.

### Değişti
- Teyit listesi birleştirildi ve aksiyon sahibine göre gruplandı (Müşteri / Siemens / Ekip); aynı konunun maddeleri tek madde.
- Released Modules'ta bulunamayan kalemler türüne göre (CPU / CP / IM / saha cihazı arayüzü / ağ) gruplanıyor.

### Düzeltildi
- Library projesi OS migration hacmine, envanter 'Custom FB' toplamına ve WinCC build sayımına girmiyor.
- ET 200S / ET 200pro CPU'ları CPU sayılıyor; H station tespiti HW Config station tipini esas alıyor (tek CPU 410-5H H sayılmıyor).
- Block klasörü kontrolleri yalnız kendi station'ının CPU'suna bakıyor; PC station S7 programı AS sayılmıyor.
- Library'den sürüm tespiti eski sürümden kalan birkaç block'tan etkilenmiyor; sürüm satırı gerçek kaynağı yazıyor.
- Envanterde .s7h donanım satırları station adıyla, tekrar sayım yok; NetPro partner metni.

## [1.0.0] - 2026-11-16

### Eklendi
- Backup (klasör veya .zip) SIMATIC Manager açmadan, salt okunur analiz: proje kimliği, PCS 7 / STEP 7 / WinCC versiyonu,
  AS envanteri (CPU + firmware, CP, slave), block klasörleri, library versiyonları, OS projeleri.
- Hedef PCS 7 V10.0 SP2 için kaynaklı kontroller (Released Modules, library, SFC, Logic Matrix, F-System, CAS/PH vb.),
  yol haritası ve müşteri / mühendis raporu (Word, HTML, Markdown, JSON, Excel).
- Envanter modu: değerlendirme yapmadan mevcut durumu Excel'e döker.
- Karşılaştırma (iki backup, ES ↔ OS), paketleme (`--collect`), doküman arşivi (KB), QA raporu.
- WinCC-only girdi desteği.

### Değişti
- Raporlarda belirsizlik dili kaldırıldı: doğrulanmış bulgular ana tabloda, diğerleri sonda
  "Teyit edilecek noktalar" bölümünde toplanır.
- Block kategorisi ve Siemens library author tanıma genel kalıplarla çalışır.

### Güvenlik
- Müşteri verisi, fiyat ve katalog dosyaları için `.gitignore` korumaları ve repo koruma testi.
