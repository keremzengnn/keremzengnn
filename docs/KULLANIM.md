# Kullanım kılavuzu

## 1. Kurulum
- **Exe:** GitHub Releases sayfasından `PCS7Analyzer-<sürüm>.exe` dosyasını indirip çift tıklayın (Python gerekmez).
- **Python:** Python 3.11+ kurun, repo klasöründe `Baslat.bat`'a çift tıklayın (ek paket yok).

## 2. Analiz
1. Pencerede **Backup klasörü…** veya **Backup .zip…** ile backup'ı seçin.
2. İlk seferde ad ve departman girin (hatırlanır).
3. **Analiz et**. Bitince `index.html` açılır; tüm çıktılara oradan gidilir.

## 3. Diğer işlemler
- **Sadece envanter:** değerlendirme yapmadan mevcut durumu (versiyon, library, hardware, OS) Excel'e döker.
- **Karşılaştır:** iki backup'ı karşılaştırır (saha ↔ ES, eski ↔ yeni).
- **Paketle:** analiz için gereken dosyaları küçük bir zip'e toplar. Paketler PH / chart adları ve tesis verisi içerir
  (`AMDBase.db`, `LOADREFS.LOG`); yalnız yetkili kanalla paylaşılır, repoya girmez.
- **Derin paket:** chart içeriği (adlar, yorumlar, çalışma grupları, F-ilgili) ve CPU verisi için ek dosyaları da alır; büyük ve uzundur
  (ek bütçe en çok 1,5 GB, dosya başına 256 MB; aşanlar manifest'te `not` sütununda yazılır). Adımlar:
  1. Backup'ı seçin, **Diğer** bölümünde **Derin paket** kutusunu işaretleyin.
  2. **Paketle (göndermek için)** düğmesine basın (komut satırı: `--collect --deep`). Bitince çıktı klasöründe `*_paket.zip` oluşur.
  3. Zip'i yalnız yetkili kanalla gönderin (müşteri verisi içerir; analiz araştırma amaçlı, paket bu sürümde yalnız veri toplar).
  - İsteğe bağlı ek bilgi (doğrulama / ground truth sağlar): SIMATIC Manager'da bir station için HW Config -> Station -> Export
    (.cfg, parametreler dahil) ve CPU Özellikleri ekran görüntüleri (Cycle/Clock memory, OB'ler; Interfaces DP / PN-IO).
- **Release kontrolü (geliştirici):** `python -m pcs7_analyzer release-check` sürüm (`__version__` = pyproject), CHANGELOG ilk başlığı ve demo analiz + QA (0 HATA) kontrolünü yapar; başarısızsa çıkış kodu 1. Backup + `--expected` verilirse `expected_local.json` regresyonu çalışır.

## 4. Teyit edilecek noktalar
Raporda ana tablo yalnızca dosyadan doğrulanan bulguları içerir. Backup'tan kesin sonuç çıkarılamayan konular
raporun sonunda **Teyit edilecek noktalar** başlığı altında toplanır. Bunlar sahada / müşteriyle kontrol edilmelidir.

## 5. Sorun bildir
Pencerede **Sorun bildir** düğmesi veya komut satırında `--support-bundle <çıktı klasörü>` ile destek paketi (zip) oluşturulur.
- **Pakette ne var:** yalnızca çıktı klasöründeki tanı dosyaları: `log.txt`, `unknown.log`, `yapi_tanisi.txt`,
  `blockmap_tanisi.txt`, `qa_report.md`, `envanter_ozet.json` (hangileri varsa) ve `_destek_paketi.txt` (açıklama).
  Rapor dosyaları (docx, xlsx, html, md), `findings.json`, `report_ir.json` ve backup dosyaları pakete girmez.
- **Maskelemenin kapsamı:** yalnızca mutlak dosya yolları maskelenir (son 3 seviye kalır, diğer klasör adları `<klasör>` olur).
  Hata izlerindeki `pcs7_analyzer` kaynak dosya yolları ve satır numaraları hata ayıklama için açık bırakılır.
- **Maskelenmeyen:** log içindeki serbest metin (müşteri, proje, station, OS adı gibi) maskelenmez. Paket
  müşteri adı içermeyeceğini **garanti etmez**.
- **Ne gönderilir:** göndermeden önce zip'i açıp içeriği kontrol edin; müşteri adı veya gizli bilgi görürseniz
  metni silin ya da paketi göndermeyin. Paketi yalnızca kurumun onaylı kanalıyla iletin.

## 5b. Teklif Excel'i (fiyatlama şablonu)
Analiz çıktısına `teklif_taslak.xlsx` ve `teklif_dayanak.xlsx` eklenir. **Fiyat, maliyet, saatlik ücret ve mühendislik saati yoktur**;
araç yalnız kalem listesini (MLFB / adet / açıklama), mühendislik aktivitelerini (Hours boş, analiz parametreleri Description'da) ve
teknik açıklamaları doldurur.
- **Şablon seçimi (her seferinde sorulmaz):** her analizde TEK dosya `teklif_taslak.xlsx` üretilir. Şablon sırası: `--template` > ayar
  `fiyatlama_sablon` (pencerede **Teklif şablonu…** ile bir kez seçilir) > exe / repo yanındaki (veya `sablon` alt klasöründeki) `Fiyatlama*_v*.xlsx` (birden fazlaysa en yeni
  tarihli, günlüğe yazılır) > şablonsuz taslak. Pencerede analizden sonra **Teklif Excel'ini doldur** tek tıkla aynı dosyayı yeniden üretir.
  Ek çıktı `teklif_proje.csv`: Proje sayfasının CSV dışa aktarımı biçimi (`;` ayraç, UTF-8 BOM, CRLF, 15 sütun; Position 0010, 0020 …).
- **Ürün kataloğu:** lisans MLFB'leri repo verisinde gömülü (`data/license_items_V10.0.csv`, `license_upgrades_V10.0.csv`); katalog dosyası
  seçilmez. **Şablon repoya / exe'ye gömülmez** (gizli sayfalarında fiyat verisi var): `Fiyatlama*_v*.xlsx` dosyasını exe'nin yanına ya da
  yanındaki `sablon` klasörüne koyun; pencerede durum etiketi "Şablon: <dosya> (otomatik)" veya "Şablon yok: exe yanına Fiyatlama*_v*.xlsx koyun" yazar.
- **Kendi şablonunuz:** `python -m pcs7_analyzer teklif <backup|zip> --template <şablon.xlsx> [-o klasör] [--customer ad]`
  (`fiyatlama` aynı komutun takma adı). Şablon kopyalanır; yalnız girdi hücreleri yazılır (Proje sayfası MLFB / adet / açıklama, Ürün Listesi D,
  Mühendislik B-C-D-E, Teknik Açıklamalar B-D-F veya Teklif Kapsamı B, Diğer Maliyetler B-E, Proje Teknik Çalışma). Formüller, fiyat sütunları ve
  gizli sayfalar olduğu gibi kalır, **yeni sayfa eklenmez**, açılışta yeniden hesaplanır. Teknik Açıklamalar 'Sıra No' boş ve formülsüzse doldurulur.
- **Şablon yoksa:** `teklif_taslak.xlsx` şablondaki sayfa adlarıyla (Proje, Ürün Listesi - Fiyatlama, Mühendislik, Diğer Maliyetler, Teknik Açıklamalar) yazılır.
- **teklif_dayanak.xlsx:** her kalemin nedeni + Finding ID, risk girdileri (Riskler sayfasına yüzde yazılmaz), PO sayıları (yalnız sayı), teyit edilecek noktalar.
- **Ayarlar:** `fiyatlama_teslim` (`online` varsayılan | `goods`), `fiyatlama_lisans_modu` (`upgrade` varsayılan | `tam`), `teklif_oneri_notlari` (`true` | `false`).
- Adedi bilinmeyen kalemde Adet boş kalır. Released Modules listesinde olmayan donanım: kaynaklı tek halef varsa (Released'ta aynı
  ürünün başka MLFB'si veya `data/hw_successors.csv`) halef MLFB'si yazılır, kaynak Dayanak'ta; yoksa MLFB yazılmaz ("halef belirlenemedi").
- Şablonda yer kalmayan satırlar uyarı olarak dayanak dosyasında listelenir. Şablonun kendi `#REF!` hataları düzeltilmez, uyarılır.
- Gerçek teklif ile karşılaştırma (geliştirici): `python tools/teklif_degerlendir.py <gerçek_teklif.xlsx> [--backup <klasör|zip>]` -> `offer_eval.md` (repoya girmez).

## 5c. Müşteri isterleri formu
Müşteriden gelen istekler standart bir Excel formuna işlenir; araç teklif taslağını, raporu ve teyit listesini buna göre üretir.
1. Boş form: `python -m pcs7_analyzer isterler-formu -o musteri_isterleri.xlsx` (pencerede **Boş ister formu oluştur**).
2. 'Isterler' sayfasında yalnız **Cevap** sütununu doldurun (seçimli alanlarda liste açılır). 'Mevcut lisanslar' sayfası `--manual` JSON'unun yerini alır (adet + sürüm, PO, PC station listesi).
3. Kullanım: `python -m pcs7_analyzer <backup> --isterler musteri_isterleri.xlsx` veya `... teklif <backup> --isterler ...`; pencerede **Müşteri isterleri…** (seçim yalnız o oturum için geçerli).
4. Boş bırakılan soru = backup'taki mevcut sistem aynen upgrade edilir; araç tahmin etmez. OS mimarisi / istasyon adetleri değişecekse 'Hedef konfigürasyon' bölümünde **OS mimarisi = değişecek** seçip hedef adetleri girin: upgrade paketi mevcut adedi geçmez, artan istasyon tam lisans olarak yazılır (Dayanak: mevcut (backup) → hedef (ister)).
5. Çıktı: teklif (lisans modu, lokasyon, OPC adedi, NTP, ekran revizyonu, müşteri sorumlulukları…), raporda "Müşteri isterleri" bölümü, ister ↔ backup farkları "Teyit edilecek noktalar"da. Kullanılan form çıktı klasörüne `musteri_isterleri_kullanilan.xlsx` olarak kopyalanır.
Formda fiyat, FAT / SAT ve eğitim alanı yoktur; saat hesabı ekipte kalır.

## 5d. Mock müşteri (programı denemek için sentetik backup)
Gerçek müşteri verisi olmadan programı uçtan uca denemek için (repo klasöründen, Python 3.11+):
1. Senaryo listesi: `python tools/mock_musteri.py --list` (18 senaryo: çok AS / H / tek CPU, redundant server + 20 client, PH / CAS, karışık library, F-System, AS-AS haberleşme, bozuk dosyalar, WinCC-only ...; tablo `docs/MOCK_SENARYOLAR.md`).
2. Backup üret: `python tools/mock_musteri.py -o D:\mock M02 M13` (`--zip` ile müşterinin gönderdiği gibi .zip de yazılır); her senaryo için `<ad>_ground_truth.json` (beklenen station / client / PO / custom FB / paket adetleri).
3. Programı bu klasör / zip ile normal kullanın (pencere veya `python -m pcs7_analyzer D:\mock\M02_red_srv_20_client`).
4. Tam kontrol: `python tools/mock_musteri.py -o D:\mock --run` (paketleme, paket = orijinal, QA, ground truth; sapma varsa listeler, çıkış kodu 1).

## 6. Uyarı: müşteri verisi
Müşteri backup'ı, rapor çıktıları ve destek paketleri müşteri verisi içerebilir. Bunları **repoya commit etmeyin,
e-postayla göndermeyin**; yalnızca kurumun onaylı kanallarıyla paylaşın.
