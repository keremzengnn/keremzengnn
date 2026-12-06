# Açık işler (tek liste)

Güncelleme: 2026-11-16. Bakım: `pcs7-organizer` agent'ı. Yapılınca satır silinmez, "Kapandı" bölümüne taşınır.
Müşteri verisi, fiyat ve gerçek proje adı bu dosyaya yazılmaz.

## Senden bekleyen
- **FAZ 1B girdisi:** hOmSave7 rack/slot çözümü için gerçek backup'tan maskeli `yapi_tanisi.txt` (zaten üretiliyor, hangi klasörün gönderileceğini seç). Gerçek çıktılarda donanım "kesin" oranı 0 görünüyor; asıl neden bu.
- **FAZ 2 onayı:** teklif Excel'ini doldurma kodu yazılmadan önce açık onay (kapsam: fiyat/maliyet yok, şablon formülleri bozulmaz).
- **FAZ 4 listesi:** öneri maddelerinden seçim (kod yazılmaz).
- **Tag kararı:** `v1.0.0` tag'i (release yayını dış etkili, onayınla atılır).

## Senden bekleyen (2026-12-06, ca1f153 sonrası)
- Yeni exe ile taze raporlar: H + ET 200M, PN, çok projeli/S7-300, yalnız OS (yapi_tanisi, blockmap_tanisi, log.txt ile).
- HW Config .cfg export'ları: PN station, standart S7-400 (H olmayan), PC station, IM firmware'i görünen bir örnek.
- Tek zip: backup + installedsftwexport.csv + License keys.csv (uçtan uca test).
- Aynı anda alınmış taze zip + License Information ekran görüntüsü (PO doğrulaması; eski backup için 371 teyitli).
- ps7lic V10.0 SP2 sürümü (varsa), SP2 dönemi katalog (V7.1 → V8.2 paketi).
- `Calisma\` altındaki müşteri verili çalışma klasörlerinin silinmesi.

## Bende bekleyen
- OS rolü entegrasyonu (`wincc_role.read_role` -> analyze/inventory/rapor/lisans; `collect.needed` SETTINGS.OM).
- Yalnız-OS raporunda yanlış güvence (boş OS tablosu, "engelleyici yok"), Word hücre kesmesi, çift AS satırları, durum etiketi tutarsızlığı, qa yeni kontroller.
- Lisans CSV: PH/IS V8.x→V9.1 satırı eksik; LICENSES metni `licenses.chain_text` ile birleşecek; yedekli OS server sayımı.
- 11 belge kaynaklı yeni kontrol (min PO bellek tablosu, OS limitleri vb.), Released Modules geçmişi, compat matrisi.
- `rapor.json` Installed Software kaynak dosya adı maskeleme; eski "HW Config export'unu iste" confirm maddesi.
- Reviewer notları: B3 (Word Tablo 4 çift satır), B4 (etiketsiz/ham MLFB kalemleri), B6 (Nolt "ağaç yetersiz doğrulandı" uyarısı ile ağaçtan rapor).
- Son exe: ca1f153 (CI yeşil), `PCS7Analyzer_exe` klasörüne kopyalandı.

## Riskli / bilinen sınır
- Destek paketi maskelemesi yalnız mutlak yolları kapsar; serbest metin (proje/station adı) maskelenmez, kullanıcıya yazılı uyarı var.
- "3 hane = V10.0" author sürüm çıkarımı gerçek veriyle teyitsiz.
- code.siemens.com taşıması şimdilik yok (FAZ 4 listesinde).

## Kapsam dışı kararlar (değişmez)
Fiyat/maliyet/kur/marj işlenmez · halef tahmini yok ("halef belirlenemedi") · FAT/SAT/eğitim kalemi yok · Kalkulasyon xlsm kapsam dışı.

## Kapandı
- FAZ 0 (gitignore + guard testi) · FAZ 1A (belirsizlik dili) · FAZ 3 (v1.0.0, destek paketi, release-check, veri kalitesi).
