# FAZ 2 iyileştirme planı: teklif Excel'i (devir notu)

Güncelleme: 2026-12-13. Önce `docs/HANDOFF.md`, `docs/ACIK_ISLER.md` ve CLAUDE.md "Teklif Excel'i" bölümünü oku.
Kapsam kararları değişmez: fiyat/maliyet/kur/marj yok, halef tahmini yok ("halef belirlenemedi"), FAT/SAT/eğitim yok,
mühendislik saatini ekip hesaplar (Hours boş), teklif Excel'ine yeni sayfa eklenmez, PO yalnız yeni lisans yazılan durumda
paket kalemlerine çevrilir (2026-12-14, rezerv parametreli),
kullanıcı çıktısında belirsizlik dili yok (doğrulanmamış her şey "Teyit edilecek noktalar").

## Hedef
Araç, bir backup'tan ekibin teklif Excel'ini (şablon: v11 düzeni) olabildiğince eksiksiz ve doğru doldursun. Ölçüt:
**gerçek tekliflerle kapsama ve doğruluk**, görüş değil sayı. Şu an bir gerçek teklifle tek karşılaştırma yapıldı;
20-30 teklifle sistematik ölçüm yok. İyileştirme bu ölçüm üzerine kurulur.

## Ana fikir: ölçerek iyileştir (altın veri seti)
1. Kullanıcı 20-30 gerçek teklifi (doldurulmuş Excel) + her birinin backup'ını (varsa) yerel klasöre koyar.
   Müşteri verisi: repoya, `docs/`'a, teste, commit'e **girmez** (repo public; `tests/test_private_guard.py` geçmeli).
   Yerel klasör (öneri): `D:\Claude_Terminal\Calisma\teklif_set\` (gitignore'lu `Calisma/` altında).
2. `tools/teklif_degerlendir.py` + `offer/eval.py` her teklif için aracın doldurduğu ↔ gerçek teklif karşılaştırır.
   Bunu **toplu** (klasör) çalışacak, tek özet tablo üretecek şekilde genişlet (çıktı `Calisma\` altında, müşteri/fiyat yok).
3. Her turda özet tablo ile hata sınıfı sayısı çıkar; en sık sınıf önce düzeltilir; sayılar önceki turla karşılaştırılır.

## Ölçütler (eval çıktısı)
Kalem tipi bazında (upgrade lisans paketleri, OS/ES/Single/Client lisansı, PO, SFC Visu / OpenPCS 7 / Drive ES / PDM,
HW değişimi, Service Protect, Mühendislik satırları, Teknik Açıklamalar):
- **Kapsama:** gerçek teklifte olan kalemin kaçı araçta var (MLFB eşleşmesi).
- **Adet doğruluğu:** eşleşen kalemde adet tuttu mu; fark dağılımı.
- **Fazla kalem:** araçta olup teklifte olmayan (yanlış pozitif; müşteriye yanlış kalem yazmak eksik yazmaktan kötü).
- **Boş bırakılan:** neden (veri yok / kural yok / manuel kalem) etiketli.
- Teklif başına ve toplam özet; teklifleri sınıfa göre (tek AS, çoklu AS, redundant OS, V7→V10 vb.) kır.
Önemli: kapsama yüksek ama fazla kalem çoksa kural gevşek demektir; ikisi birlikte izlenir.

## Adımlar
**A. Veri ve ölçüm altyapısı**
- Toplu eval: klasördeki tüm `(teklif.xlsx, backup)` çiftleri; eşleme dosyası (`eslesme.csv`: teklif dosyası → backup yolu)
  yerelde, repoya girmez. Backup'ı olmayan teklif yalnız **kalem tipi dağılımı** için kullanılır (hangi kalemler sık).
- Hata sınıflandırması: `kural yok`, `veri okunmuyor`, `adet yanlış`, `yanlış kalem`, `manuel`, `şablon farkı`.
- Çıktı: tek `teklif_ozet.md` (tablo + en sık 10 hata); karşılaştırma önceki koşuyla (`--compare-to` benzeri).

**B. Yapı öğrenme (fiyatsız)**
- 20-30 teklifte hangi Proje/Ürün Listesi/Mühendislik/Diğer Maliyetler/Teknik Açıklamalar alanları sık dolu; kalem tipi
  frekansı; Description kalıpları (mühendislik satırı metni: parametreleri nasıl yazıyorlar). Sonuç yerel notta
  (`Calisma\teklif_yapi_notu.md`); genel kurallar (müşteri adı/fiyat yok) koda ve DECISIONS.md'ye.
- `mlfb_lookup`: tekliflerde geçip kataloğumuzda olmayan MLFB listesi çıkar (katalog tablosunu tamamlamak için; fiyat okunmaz).

**C. Kural iyileştirme (sıra eval'e göre; aday alanlar)**
1. Lisans paketi seçimi: kaynak sürüm → adımlar (`licenses.py`, `license_upgrades_V10.0.csv`); açık satır: PH/IS V8.x→V9.1,
   Single→Server ConversionPack, Web / PH/IS / Maintenance / SIDSI / remote service için katalog anahtarı, OPC UA.
2. Adet kuralları: server+standby, client, ES/Engineering, Single Station, redundant çift sayımı (`readiness.analysis_station_counts`
   tek kaynak); PO satırı (OS PO proje başına, AS RT PO MELDOM) teklifteki alanla hizalama.
3. HW değişimi: Released'ta olmayan modül kalemi (halefsiz → teyit), SCALANCE/SFP kapsam dışı kararı teklifte tutarlı mı.
4. Mühendislik Description parametreleri: ekibin yazdığı kalıpla birebir (sayılar: AS/OS, custom/SIS FB, sürüm farkı, sınıf).
5. Teknik Açıklamalar: Siemens / Müşteri / Kapsam Dışı otomatik maddeleri; tekliflerde hep geçen standart maddeler.
6. Service Protect, Diğer Maliyetler (yalnız teyitsiz add-on lisansı satırı) kuralı: teklifte gerçekte ne giriliyor.

**D. Müşteri isterleri formu (`isterler.py`)**
- 20-30 teklifte "hedef konfigürasyon" farkı sık nerede (OS mimarisi değişimi, yeni opsiyon, PC yenileme): form alanlarını
  bu frekansa göre sadeleştir / eksik alanı ekle. Boş cevap = formsuzla aynı çıktı (test) kuralı bozulmaz.
- Formu 2-3 gerçek proje üzerinde dolduran kullanıcı geri bildirimi → alan metni.

**E. Dayanak ve teyit**
- `teklif_dayanak.xlsx`: her kalem için backup kaynağı ve kural; teyit sayfası `confirm.consolidate` tek kaynağı. Kalemi
  neden yazdığı/yazmadığı kullanıcıya anlaşılır olmalı (Dayanak'ta "yazıldı / yazılmadı + neden").

## Kabul kriterleri (her tur sonunda)
- Toplu eval çalışır, özet tablo üretir; önceki turla fark görünür.
- Fazla kalem (yanlış pozitif) oranı artmadı; kapsama arttı veya sebebi açık.
- Şablon formülleri/stilleri bozulmadı (formül sayısı doldurma sonrası aynı), fiyat/maliyet hücresine yazılmadı.
- `py -3.13 -m pytest -q` yeşil, `--demo` qa 0 HATA, `test_private_guard` geçer.
- Yeni genel kural = sentetik test (müşteri verisi yok); gerçek teklif değerleri yalnız yerel.

## Çalışma kuralları (hatırlatma)
- Dosyaları yalnız Edit/Write ile yaz (Bash/Python ile yazma yasak; kod tarama hook'u yalnız onları tarar).
- Agent'lara dosya sahipliği yaz; iki agent aynı dosyayı düzenlemez. Her değişiklikten sonra `pcs7-reviewer`.
- Bitiş: commit → push → CI yeşil → exe'yi `D:\Claude_Terminal\PCS7Analyzer_exe`'ye kopyala → `docs/ACIK_ISLER.md`.
- Belirsizlikte tahmin yok: kullanıcıya sor. Kullanıcıdan istenecekler: teklif seti + backup eşlemesi, her tekliften
  "araç şunu hiç bilemez" dediği manuel kalemlerin listesi (eval'de `manuel` sınıfı; hedef dışı).

## İlerleme (2026-12-13)
Senaryo tabanlı tur. Müşteri verisi yok; sayılar yerel ölçümden, anonim.

**Yapı öğrenme (genel, anonim kalıplar; ~20 gerçek teklif, fiyat okunmadı):**
- Kalem tipi sıklığı (teklif sayısı): IPC-server 15, opsiyon yazılım 14, tam lisans 13, network 12, PO paketi 11, diğer 10,
  HW değişimi 8, upgrade lisans paketi 7, REDCONNECT-CP 6.
- "Yalnız upgrade" tekliflerinde lisans tarafı kademe başına upgrade paketleri; redundant OS server çiftinde 2 OS Server
  upgrade paketi yazılır, ayrıca Server Redundancy lisansı yazılmaz. PH varsa PH/IS upgrade paketi (V8 kaynakta V8.x→V9.0 +
  V9.x→V10.0). REDCONNECT / CP 1623 IPC spec'inden gelir (araç yazmaz).
- "Hedef konfig değişti" tekliflerinin çoğunda tam lisans (OS Client en sık; ES için ES Single Station veya AS/OS Engineering,
  ikisi de görülüyor), yeni redundant çift için Server Redundancy, PO paketleri (adet backup PO'sundan birebir değil), Web Server
  Basic + client paketi, yeni PH için PH Basic. SFC Visualization tam lisans adedi teklifler arasında farklı kuralla yazılıyor.
- Mühendislik satırları araçtaki aktivite listesiyle aynı yapıda; custom block satırında SIS ve PCS FB listeleri ayrı yazılıyor.

**Senaryo harness'i:** `tests/offer_scenarios.py` (sentetik backup üreticisi: 14 şekil — tek / çok AS, H / tek CPU, redundant
server, N client, single station, 1-2 ES, V7.1 / V8.0 / V8.1 / V8.2 / V9.0 / V9.1, PH, F-System + SIS FB, custom FB, saha arayüzü
halefi) × müşteri isteri varyantları (formsuz, tam lisans, tam + AS/OS Engineering, single→server/client, client artışı / azalışı,
Web server + PC yenileme, PH + Maintenance Station) = 58 varyant. Beklenen teklif kuralla (katalog ürün numarası + adet), araçtan
bağımsız. `tests/test_offer_scenarios.py` hepsini doğrular; `python tools/teklif_senaryo.py` özet tablo verir.
- Önce: beklenen 315 kalem, eşleşen 267, fazla 32, kural yok 48. Sonra: 315 / 315, adet 315, fazla 0.

**Kurallar (bu tur):** upgrade modunda Server Redundancy satırı yok (Dayanak bilgi + teyit); PH PC station → PH/IS upgrade
paketleri (tek PH: 1, birden çok: belirlenmedi), tam modda PH Basic; Web Server Basic = 1 (client paketlerini ekip seçer);
ister formuna `es_lisans_tipi` (boş = ES Single Station); tam modda SFC Visualization adedi yazılmaz (teyit); SIS FB tanımı
(yalnız F kategorili custom FB) ve saha arayüzü / ağ halefi ürün listesine girmez (kullanıcı kararları Q1 / Q3).

**Gerçek set ölçümü (5 çift):** formsuz: yalnız upgrade çifti değişmedi (upgrade paketleri 4/4, fazla 0); hedef konfig
çiftlerinde fazla 17 → 18 (PH upgrade paketi: müşteri yeni PH almış). Eşleme dosyasına opsiyonel `isterler` sütunu eklendi
(hedefi ister formuyla simüle eder): toplam kapsama %7 → %16, fazla 17 → 6, kural yok 36 → 24, adet tuttu %80 → %91.

**Ek tur (2026-12-14):** custom FB = yalnız Custom + şifreli Siemens dışı; PO paketleri yalnız tam mod / hedefte yeni OS
kurulumu (ihtiyaç × 1,2 − dahil PO, 100'e yukarı, 1000 + 100 paket). Harness'e PO senaryoları (4 şekil): önce 335 / 315 eşleşen,
kural yok 20; sonra 335 / 335. Gerçek set (ister formlu): PO paketi kapsama %0 → %50, adet tuttu %50; Word teklifli tam lisans
çiftinde 4 PO satırının 4'ü birebir. Yalnız upgrade çifti: değişmedi (fazla 0).

Kararlar (2026-12-14): PO rezervi %20 sabit (kaynak [1] 4.3 + FAQ 38855207 Dayanak'ta; minimum PO teyitte), 1000'e yuvarlama
ayarı yok. SFC Visualization (tam / hedef): adet yazılmaz, kanıt (SfcRtBase veya FB300 instance) varsa teyit + üst sınır
(client + single, [7] 6.3); ölçümde bilinçli 'kural yok'. Harness: S03 (SfcRtBase), S12 (yalnız FB300) senaryoları.

**Açık:** Version Cross Manager / Software Update Service
(hedef konfig tekliflerinde), F Systems upgrade paketi (kaynak F Systems sürümü backup'tan okunmuyor).

## Kullanıcıdan beklenenler
1. 20-30 teklif Excel'i (+ mümkünse backup'ları) → yerel `Calisma\teklif_set\`, eşleme `eslesme.csv`.
2. Her tekliften "bu kalem backup'tan çıkarılamaz" notu (manuel kalem sınıfı).
3. İlk toplu eval sonucundan sonra öncelik onayı (en sık hata sınıfı mı, en değerli kalem tipi mi).
