# Kararlar (DECISIONS)

Master prompt'taki [DANIŞ] maddeleri ve diğer mimari kararlar. Her karar: tarih, karar, gerekçe, alternatif.

## 2026-10-24 — Mevcut mimari korunur (prompt'taki `modules/`, `io/`, `report/` klasör düzenine taşınmaz)
- **Karar:** Paket düzeni aynı kalır (`analyze.py` + `parsers/` + `checks.py` + `report.py` + yeni modüller kökte).
- **Gerekçe:** 190+ test, GUI, 2 exe ve paketleme bu düzene bağlı; taşıma davranış değiştirmeden risk getirir. Prompt'taki
  modüllerin karşılıkları: inventory → `inventory.py` + `readiness.backup_coverage`; project/blocks/hwconfig/symbols →
  `parsers/*` + `analyze.py`; blockmap → `blockmap.py`; os_wincc → `parsers/wincc*.py`; sfc_f_lm → `parsers/wincc.py`
  + `checks.py`; readiness → `readiness.py` + `checks.py`; compare → `compare.py`; diag → `parsers/diag.py`; kb → `kb.py`;
  findings → `model.py` (+ `readiness.finding_status/findings_json`); unknown → `unknown.py`.
- **Alternatif:** Tam yeniden düzenleme — yalnızca isim değişikliği getirir, kullanıcıya fayda yok.

## 2026-10-24 — Katman ayrımı (extract / assess / report): kısmi
- **Karar:** Tek yönlü akış korunur: `analyze_source` (extract + kurallar) → `rapor.json` (tüm Analysis, deterministik) →
  `findings.json` (durum, güven, assumption) → Excel / Word / HTML. `rapor.json` = extract çıktısı; ayrı `cli extract|assess`
  komutu yok.
- **Gerekçe:** Yanlış bulguda kaynağı ayırmak için `rapor.json` (ham değer + kaynak yol) ve `findings.json` yeterli; ayrı
  JSON şemaları ve yeniden yükleme katmanı bakım maliyeti getirir.
- **Alternatif:** `extract/*.json` + `schema_version` + `assess` komutu. İhtiyaç olursa `rapor.json`'dan türetilebilir.

## 2026-10-24 — Kural tabanı YAML yerine Python (`checks.py` CHECKS)
- **Karar:** Kurallar `checks.py` içinde tek listede (id, konu, severity, manual referansı, fonksiyon). YAML yok.
- **Gerekçe:** Dağıtım "Python + standart kütüphane" (Baslat.bat, ek paket yok); PyYAML gerekir. Kuralların çoğu sürüm
  karşılaştırması / koleksiyon taraması (predicate) — YAML'da zaten Python fonksiyonuna referans olurdu. Yeni kural = bir satır
  + bir fonksiyon. Manual'dan doğrulanmamış kural güven ÇIKARIM ile işaretlenir (raporda sarı).
- **Alternatif:** `rules/V10.0SP2.yaml` + predicate kütüphanesi. Yeni hedef sürüm gerektiğinde değerlendirilecek.

## 2026-10-24 — UnknownRecorder
- **Karar:** `unknown.py`; analiz edilemeyen her şey (okunamayan dosya, tanınmayan SUBBLKTYP, çözülemeyen instance, blockmap
  zincir boşluğu, okunmayan evtx, tamamlanamayan analiz bölümü) modül + tam yol + neden ile kaydedilir → `unknown.log`, Excel
  `Analiz_Edilemeyenler`, HTML Ek D. Uyarılar listesi de korunur.
- **Gerekçe:** "Sessiz except yok" kuralı; kullanıcı neyin analiz edilmediğini tek yerde görür.

## 2026-10-24 — blockmap: ID zinciri + çapraz kontrol
- **Karar:** Block klasörü ↔ AS eşlemesi önce STEP 7 V5 proje ID zinciriyle (bkz. `docs/blockmap_findings.md`), olmazsa
  eski heuristic (proje adı / symbol FB seti). Zincir tam ve HW export station adı veya symbol table ile tutarlıysa KANIT,
  aksi halde ÇIKARIM.
- **Gerekçe:** Zincir açık kaynak STEP 7 V5 proje okuyucusundaki yapıdan öğrenildi (kod kopyalanmadı, LGPL); gerçek müşteri
  projesiyle henüz teyit edilmedi. Kullanıcı `blockmap_tanisi.txt` (isimler maskeli) paylaşınca teyit edilecek.
- **Alternatif:** Sadece FB seti benzerliği (eski yöntem) — çok program'lı projelerde belirsiz.

## 2026-10-24 — KB: SQLite FTS5, pdftotext opsiyonel, model yok
- **Karar:** `kb.py`; `.md/.txt` doğrudan, `.pdf` pdftotext varsa. Sadece referans verir, risk kararı vermez.
- **Gerekçe:** Şirket PC'sinde poppler olmayabilir; kullanıcının manual'ların Markdown dönüşümleri var. FTS5 Python'un
  sqlite3'ünde mevcut.

## 2026-10-24 — Geliştirmede gerçek müşteri backup'ı okunmaz
- **Karar:** Sadece sentetik fixture (`demo.py`, `_dbfwriter.py`). Gerçek backup'ı kullanıcı çalıştırır; geliştiriciye yalnızca
  maskeli tanı dosyaları (`yapi_tanisi.txt`, `blockmap_tanisi.txt`) ve özet gelir.

## 2026-10-24 — Rapor kalitesi: Report IR = mevcut doküman modeli (ayrı select/compose katmanı yok)
- **Karar:** İçerik kararları `report.build_document` içinde kalır (bölümler, tablolar, gruplama, Finding ID bağları
  `Table.row_ids`). Renderer'lar (HTML / MD / Word, Excel `findings_rows`) sadece biçimler. `report_ir.py` bu modeli
  `report_ir.json`'a serileştirir: `schema_version`, `profile`, `input_hash` (kaynak indeksinin rel + boyut sha256'sı, içerik
  okunmaz), `sections`, `finding_ids`, `stats`, `omitted` (rapora girmeyen her bulgu + neden). `generated_at` dışında
  deterministik (anahtarlar sıralı).
- **Gerekçe:** Doküman modeli zaten IR (renderer'dan bağımsız blok listesi); ayrı compose katmanı yeniden yazımı test edilmiş
  rapor yapısını (Word Tablo 1-6) bozar, fayda getirmez. İçerik / biçim hatası ayrımı IR ↔ çıktı karşılaştırmasıyla yapılır (QA).
- **Alternatif:** Prompt'taki select/compose → IR → render zinciri; IR'dan geri okuyan renderer'lar. Profil sayısı artarsa.

## 2026-10-24 — Profiller, kalıplar, sözlük: YAML yok (Python dict / JSON)
- **Karar:** Profiller `report_ir.PROFILES` (teklif / musteri -> Word müşteri raporu `full=False`, muhendis -> HTML tam rapor
  `full=True`). Aksiyon kalıpları `checks.ACTIONS` (check_id -> (aksiyon, sorumlu)) + `action_for`; `phrases.yaml` yok.
  Terim sözlüğü `data/glossary.json` (keep_english, forbidden_translations, abbreviations).
- **Gerekçe:** Kurallarla aynı (bkz. "Kural tabanı YAML yerine Python"): standart kütüphane, PyYAML yok. Aksiyon check'in
  yanında tanımlı -> aksiyonsuz BLOCKER/RİSK QA'da yakalanır.
- **Açık:** devreye_alma / troubleshoot profilleri tanımlanmadı (içerik kullanıcıyla netleşmeli). Profil şu an sadece doküman
  modunu seçer; bölüm sırası / limit / sütun seçimi profil verisi değil.

## 2026-10-24 — Sayı ve tarih biçimi
- **Karar:** Rapor metninde (Word / HTML / MD) binlik ayırıcı Türkçe nokta (`1.234`); Excel `#,##0` (görünüm Excel'in yerel
  ayarına göre, Türkçe Excel'de nokta). Tarih `GG.AA.YYYY`; makine çıktıları (JSON, log, IR `generated_at`) ISO kalır.
- **Uygulama:** `pcs7_analyzer/fmt.py` tek yer: `fmt_num` (tam sayı -> `1.234`; ondalıklı / metin olduğu gibi), `fmt_date`
  (`GG.AA.YYYY`), `fmt_month` (`AA.YYYY`, chart / arşiv aralıkları). checks / report (MD / HTML header, Tablo 4) / readiness /
  word (header) / excel_report metin hücreleri bunu kullanır. `ReportMeta.date` ISO veri olarak kalır, sadece görüntüde
  biçimlenir (footer yılı ISO'dan). JSON / IR / findings.json / log / Excel sayısal hücreler değişmedi. Ondalıklı değerler
  (`30.0 KB`, `V8.1`, oran `2.5`) binlik sayı değil, dokunulmaz. COVERAGE R4.3 YAPILDI; `tests/test_fmt.py`.
- **Gerekçe:** Okuyucu Türk mühendis / müşteri; Siemens TR dokümanları Türkçe biçimi kullanır.

## 2026-10-24 — Word: highlight, tablo düzeni, Finding ID
- **Karar:** VARSAYIM / ÇIKARIM metni run seviyesinde sarı highlight (`word.is_assumption` işaretleri), hücre gölgesi değil.
  Risk tablosunda Finding ID + "Aksiyon (sorumlu)" sütunu. Tablolarda başlık satırı tekrar (`tblHeader`), satır bölünmez
  (`cantSplit`). Excel `Bulgular` aynı ID'yi taşır (`readiness.FINDINGS_COLUMNS`): Word satırından Excel ayrıntısına ID ile gidilir.

## 2026-10-24 — QA kapısı ve sınırları
- **Karar:** `qa.py` `QA_CHECKS` (yeni kontrol = fonksiyon + satır), `python -m pcs7_analyzer qa <klasör>` -> `qa_report.md`,
  HATA varsa çıkış kodu 1. Sayılar tek kaynaktan: IR `stats` = `findings.json` = Excel `Bulgular` durum sayıları.
- **Yapılmayanlar:** "Finding ID'si olmayan rakam cümlesi" kontrolü yok (başlık, açıklama, envanter cümlelerinde gürültü);
  Excel formülleri yeniden hesaplanmaz (LibreOffice yok, xlsx yazıcı önbellek değeri yazar; QA önbelleğe bakar); görsel kontrol
  (R9, docx -> PDF) yok: pipeline'da Word / LibreOffice yok, sayfa düzenini kullanıcı Word'de kontrol eder.

## 2026-10-24 — Revizyon, learn, referans stil
- **Karar:** `--compare-to <önceki klasör>` -> `revision.py` önceki `findings.json` ile fark -> `revizyon.md` + IR `revision`.
  Anahtar `check_id + scope + title` (Finding ID sıralamaya bağlı, anahtar olamaz). `learn` (`learn.py`) elle düzeltilmiş
  Word ile üretileni yapısal karşılaştırır -> `style_suggestions.json`; hiçbir öneri otomatik uygulanmaz.
  Referans rapor: `extract-style` (`docx_style.py`) sadece yapı çıkarır (başlık ağacı, tablo sütunları, stiller, highlight,
  kelime sayıları), metin maskeli; müşteri içeriği geliştiriciye gelmez.

## 2026-10-24 — LLM anlatı katmanı (R11) yapılmadı
- **Karar:** `--narrative` yok; tüm metin kalıplardan üretilir.
- **Gerekçe:** Araç offline çalışır, backup verisi bilgisayardan çıkmaz; katman prompt'ta da varsayılan kapalı ve sadece "cila".
  Rapor bu katman olmadan eksiksiz. Gerekirse IT kararı ve maskelenmiş IR özetiyle ayrı modül olarak eklenir.

## 2026-11-16 — HW_BOX_RTX kapsamı daraltıldı, HW_AS_RTX eklendi; Released Modules CSV'ye props sütunu eklenmedi
- **Karar:** `HW_BOX_RTX` (blocking) sadece station metninde "BOX RTX" geçenler. WinLC / WinAC RTX (BOX yazmayan) için yeni
  `HW_AS_RTX` (Orta, ÇIKARIM, blocking değil).
- **Gerekçe:** Software update V10.0 SP2 manual'ı 4.1 sadece "SIMATIC PCS 7 BOX RTX update edilemez (WinAC RTX yeni Windows'u
  desteklemiyor)" der; 9.3.4 ise "PCS 7 AS RTX" için HW Config'te AS versiyonu 3.3 veya eskiyse WinLC RTX V4.6+'ya geçiş adımları
  verir (ön koşul PC'de WinAC RTX >= V4.6). Manual "AS RTX = BOX RTX" eşlemesini yazmıyor; eski kod üçünü de blocking sayıyordu
  (yanlış pozitif riski). BOX RTX / AS RTX ayrımı müşteriden teyit edilir (ACTIONS).
- **Released Modules CSV:** `discontinued` bilgisi zaten `status` sütununda ("discontinued MM/YY"; `HwMatch.discontinued`).
  F/C/R/T `props` sütunu (P = PROFINET released, SM, Y) eklenmedi: extractor'ın bu sütunları okuduğu teyit edilmedi, `HW_PN_NOT_RELEASED`
  kuralı backlog'da. Mevcut okuyucuyu bozmamak için CSV şeması değişmedi.
- **Faceplate kuralı teyidi:** ps7sw 9.10.4: V10.0 SP2 faceplate'leri sadece APL V9.0.x ve V9.1.x block'larıyla mixed operation.
  4.3: bir OS birden fazla AS'ye atanmışsa her AS için sadece APL >= V9.0.x (yeni `LIB_APL_MULTI_AS`, atama okunamadığı için ÇIKARIM).

## 2026-11-16 — Durum etiketleri sadeleştirildi, Word hücre bütçesi, referans numaraları
- **Karar:** Özet tablosu durum etiketleri dörde indi: Uygun / Dikkat / Aksiyon gerekli / Kontrol edilmedi. Eski "Detaylı İnceleme" ve
  "Değiştirilmeli" artık "Aksiyon gerekli" (yüksek renk); "Teyit edilmeli" = "Dikkat". Bilerek yapıldı: tutarsız etiketler müşteri
  raporunda kafa karıştırıyordu.
- **Word (müşteri raporu):** hücreler ≤ 25 kelime (`_wcap`); tam metin HTML + Excel 'Bulgular'. Konu başına gösterilen bulgu en kötü
  severity'ye göre seçilir (Yüksek bulgu "+N daha" içinde kalmaz).
- **Referanslar:** [4] Software update V9.1, [5] APL Readme V10.0 SP2, [6] Software update V8.1 dönemi (A5E32786218-AB). Yeni
  check'ler bu numaralara bağlı (`checks.APL_README`, `OLD_UPD`).
- **LIB_RESERVED_NUMBERS:** header'sız / author'sız FB245/246/300 = ÇIKARIM (Siemens standart block yanlış pozitifi riski).

## FAZ 1A (2026-11-16): belirsizlik dili yok
- Kullanıcıya görünen çıktıda (rapor html/md/docx/xlsx, envanter, index, yol haritası) "çıkarım / aday / teyit edilmeli / heuristic /
  ham tarama / ?" yok. Doğrulanmış bulgu (`Finding.verified`, confidence HIGH) ana tablolara girer; diğerleri `confirm.collect(an)` ile
  sonda tek "Teyit edilecek noktalar" bölümüne (xlsx: `Teyit_Edilecekler`, envanter: `Teyit edilecekler`) aksiyon cümlesiyle gider.
- Dahili model (`Confidence`, findings.json `confidence`, yapi_tanisi, unknown.log) kalır. `qa.forbidden_words` yasak kalıbı denetler
  (`confirm.FORBIDDEN`, teyit bölümü hariç). HANDOFF kural 5'teki KANIT/ÇIKARIM ifadesi yalnız dahili modeli anlatır.
- LOW + blocking bulgu (örn. sürüm belirsiz) ana karar cümlesinden düşer; teyit maddesi "Olası engelleyici: …" diye başlar.

## 2026-12-06 — Doküman sayfa referansı serbest
- **Karar:** Kaynak gösteriminde "s. NN" artık serbest (eski yasak kalktı). Sayfa numarası `docrefs.py` + `data/doc_pages.json` bölüm→sayfa eşlemesinden gelir ([1] 106, [7] 31, [8] 174 bölüm); eşlemesi olmayan kaynakta yalnız bölüm yazılır, sayfa uydurulmaz.

## 2026-12-06 — FAZ 2 teklif Excel'i: kullanıcı kararları
- **Yeni sayfa yok:** teklif Excel'ine sayfa eklenmez. Veri Proje sayfasına (Ürün Listesi B/C formülle bağlıysa) veya formülsüzse doğrudan Ürün Listesi'ne yazılır. Gerekçe: ekip şablonu olduğu gibi kullanıyor, formüller bozulmasın.
- **Saat ekipte:** mühendislik saatini ekip hesaplar. Hours boş kalır; Description'a parametreler (AS/OS sayısı, sürüm farkı, proje sınıfı, custom/SIS FB, AS RT PO · OS PO) yazılır; E sütununa anketten "Ekip referansı" öneri notu. Araç saat/adam-gün tahmini üretmez.
- ~~**PO → paket adedi reddedildi**~~ (2026-12-14'te kaldırıldı, bkz. "2026-12-14 — PO paketleri"): eski karar: PO sayısı lisans paketi adedine dönüştürülmez.
- **Lisans modu:** `upgrade` (varsayılan) / `tam`. Diğer Maliyetler'e yalnız teyitsiz add-on lisansı satırı. v11 şablon düzeni (Teknik Açıklamalar F = Kapsam Dışı; Riskler sayfasında yüzde yazılmaz).
- **Rapor hizalaması (onaylandı):** lisans bölümü = teklif Ürün listesi satırları (tek kaynak `OfferInputs`); envanter Mevcut durum'a istasyon sayıları satırı; tek opsiyon/add-on tablosu.
- Değişmeyenler: fiyat yok, halef tahmini yok, FAT/SAT yok.

## 2026-12-13 — Toplu teklif ölçümü (`teklif_degerlendir.py --set`)
- **Girdi:** klasörde `eslesme.csv` (teklif, backup, kapsam; göreli yollar; backup boş olabilir). Backup başına tek analiz (önbellek); backup'sız teklif yalnız kalem-tipi dağılımına girer. Çıktı `ozet.md` + `ozet.json`.
- **Anonimleştirme:** teklifler "T1, T2…" (csv sırası); dosya / müşteri adı ve fiyat çıktıya girmez, eşleme yalnız `eslesme.csv`'de. Hata satırlarında yalnız MLFB + kalem tipi.
- **Kapsam etiketi:** `yalniz_upgrade | hedef_konfig_degisti | bilinmiyor`; özet "tümü" ve "yalniz_upgrade" ayrı verilir (hedef değişen teklifler upgrade kapsamasını bozmasın). Kapsama ve fazla kalem yan yana.
- **Hata sınıfları:** `kural yok` (eksik, manuel olmayan tip), `manuel` (eksik; IPC-server / network / HW değişimi / diğer), `adet yanlış`, `yanlış kalem / fazla` (araçta var, teklifte yok), `veri okunmuyor` (backup / analiz hatası). `--compare-to` önceki ozet.json ile tip bazında kapsama / fazla farkı.

## 2026-12-13 — HW kesin ve halef (kullanıcı kararı: testler doğruysa kabul)
- **HW kesin:** .cfg export, doğrulanmış hOmSave7 ağacı VE .s7h station'ı (dosya adı = ID hex, aynı klasörde HOBJECT1 station kaydına eşleniyor + CPU okundu; `quality.station_sure`, envanterde `index_page._scan_sure`). HW'si okunamayan (`hobject`) ve eşlenemeyen .s7h kesin değil; kesin ≤ station sayısı.
- **Halef:** yalnız kaynaklı: Released listesinde aynı ürünün (aynı açıklama) başka MLFB'si veya `data/hw_successors.csv` (kaynak sütunu zorunlu, kaynaksız satır okunmaz). İkisi de yoksa "halef belirlenemedi" (tahmin yok). Tek halef = teklifte MLFB'li satır (grup "Donanım (halef)", Dayanak'ta kaynak); birden çok aday = MLFB'siz satır + "Halef seçimi" teyidi; 'Halef modül' teyidi yalnız halefsizler için.
- **Cihaz teşhisi:** MLFB ailesi adı yalnız MLFB yapısından kesin çıkıyorsa (ET 200S/SP elektronik modül DI/DO/AI/AO, IM 151-1/-3, 41x-3 F/E/X); CP 340/341 (6ES7 34[01]) tür = CP.

## 2026-12-13 — Teklif: kullanıcı kararları Q1-Q4 ve senaryo turu kuralları
- **Q1 SIS FB:** SIS FB = Siemens dışı (custom) FB'lerden yalnız F-System kategorisi olanlar (F-library author'ı / F block adı);
  F-System'li AS'teki diğer custom FB'ler custom FB sayılır. Tek kaynak `pricing.fb_sets` (tekil, çakışmasız); mühendislik
  'proje upgrade' / 'block değişimi' sayıları ve custom block kontrol listesi aynı kümeden.
- **Q2:** DRIVER71 = Basis Library V7.1 (değişmedi). **Q4:** ES'in NetPro'da PC station'ı yokken ES 1 sayımı değişmedi.
- **Q3 halef:** saha cihazı arayüzü (CFU PA vb.) / ağ bileşeni halefi bulunsa da ürün listesine adetli satır yazılmaz; Dayanak
  'Halef (<tür>): <MLFB>' bilgi satırı + teyit ('Halef: X (kaynak); ekip seçer'). AS-yan donanım halefi eskisi gibi MLFB'li satır.
- **Server Redundancy (upgrade modu):** redundant çift server + standby adedinde OS Server upgrade paketiyle karşılanır (katalog
  s. 16/5; gerçek 'yalnız upgrade' kalıbı); ayrı Redundancy satırı yalnız tam lisans modunda / yeni çiftte.
- **PH:** HW Config'te tek Process Historian PC station'ı = PH/IS upgrade paketi 1 (V8 kaynakta katalogdaki V8.x→V9.0 paketi);
  birden çok PH = adet belirlenmedi. Tam modda PH Basic Package. İster 'PH / IS' yalnız backup'ta PH yoksa yeni PH satırı.
- **Web Server:** Basic = 1; Web client lisansı kümülatif paket (1 / 5 / 10): ekip seçer (paket adedine dönüştürülmez).
- **İster formu `es_lisans_tipi`:** tam lisans / yeni ES için ES Single Station (boş) veya AS/OS Engineering; boş = eski davranış.
- **SFC Visualization (tam):** adet yazılmaz (gerçek tekliflerde dağılım kuralı tutarsız); teyit maddesi.
- **Veri:** `license_items_V10.0.csv`'de mevcut 6 katalog satırına anahtar verildi (web_server, ph_basic, maintenance_station);
  yeni MLFB eklenmedi.
- **Ölçüm (2026-12-14 ek):** custom FB tanımı daraltıldı (aşağı), PO paketleri (aşağı).

## 2026-12-14 — Custom FB tanımı (kullanıcı kararı)
- 'custom FB' = yalnız integratör (Custom) + şifreli Siemens dışı (Şifreli, tanınmayan author) FB'ler. Header'sız ve tanınmayan
  author'lu FB'ler bu sayıya ve teklif custom block listesine girmez (analiz / envanterde kendi kategorisinde kalır). SIS FB
  (F-System kategorisi) ayrı, çakışmasız. Tek kaynak `pricing.fb_sets`.

## 2026-12-14 — PO paketleri (kullanıcı kararı; eski 'PO → paket adedi reddedildi' kararının yerine)
- **Karar:** AS RT PO / OS PO ihtiyacı teklifte PO paketi kalemleri olarak yazılır (`pricing._po_rows`; MLFB'ler
  `license_items_V10.0.csv` rt_as_po100/1000, rt_os_po100/1000; yeni MLFB eklenmedi).
- **Ne zaman:** yalnız yeni lisans yazılan durumda: tam lisans modu (AS + tüm OS kurulumları) veya hedef konfigürasyonda yeni OS
  kurulumu (yalnız yeni server / single kurulumlarının OS PO'su). Upgrade modunda mevcut kurulum için PO satırı yok: PO lisans
  MLFB'leri sürüm içermez ve 'yalnız upgrade' teklifinde PO satırı yok.
- **Kural:** ihtiyaç = backup PO × (1 + rezerv) − pakete dahil PO (ES Single Station 250 AS; OS Server / Single / Redundancy
  kurulum başına 100 OS), 100'e yukarı; 1000'lik paketler tam bölüm, kalan 100'lük. OS PO kurulum başına (server, standby,
  single her biri; değer = OS projesi başına en büyük OS PO); AS RT PO floating (toplam). Rezerv varsayılan %20 (ayar
  `teklif_po_rezerv`); Dayanak'ta hesap satırı + 'PO paketi rezervi' teyit maddesi.
- **Kanıt (anonim, 4 gerçek çift):** tam lisanslı bir teklifte AS 1000×1 + 100×2 ve OS (redundant çift) kurulum başına
  1000 + 100 birebir; bir hedef teklifinde OS 4 kurulum × 4×1000 birebir, AS toplamı 4100'e karşı 5000 (1000'e yuvarlanmış);
  bir başka hedef teklifinde AS (ES Single Station 250 dahil) 4×100 birebir, OS 6×100'e karşı 9×100. Yalnız upgrade teklifinde
  PO satırı yok (araç da yazmıyor). Rezerv / yuvarlama ekipte değişebiliyor: parametre + teyit.
- **Rezerv %20 (kullanıcı kararı, 2026-12-14):** mevcut PO'nun %20 fazlası; V10'a çıkınca AS / OS PO artabilir ([1] Software
  update V10.0 SP2, 4.3; FAQ 38855207). Mantık: ihtiyaç = max(PO × 1,2, CPU belleğine göre minimum PO); bellek backup'tan
  okunmadığı için minimum PO yalnız teyit maddesi (AS_MIN_PO_MEMORY ile tutarlı, kod davranışı değişmez). 1000'e yuvarlama ayarı
  yok (100'lük paketlerle tamamlanır). Hedefte yalnız client artışı olan tekliflerdeki ek PO paketi: kural yok, teyit.

## 2026-12-14 — SFC Visualization adedi yazılmaz (tam / hedef konfig)
- [7] Licenses V10.0, 6.3 (OS client tablosu): SFC Visualization isteğe bağlı, SFC'yi görüntüleyen OS client başına lisans.
  Backup'ta SfcRtBase yalnız server projesinde olur; hangi client'ın SFC gösterdiği çıkmaz (gerçek tekliflerde adet client
  sayısının alt kümesi). Tam / hedef konfigte ürün satırı yok; SFC kanıtı (SfcRtBase dolu veya AS'te FB300 instance) varsa
  teyit + Dayanak üst sınırı (client + single). Upgrade modunda kural aynı (Client/SFC upgrade paketi). Ölçümde 'kural yok'.
- **Ölçüm:** `eslesme.csv` opsiyonel `isterler` sütunu (ister formu; 'Mevcut lisanslar' sayfası manuel girişe uygulanır).

## 2026-12-14/15 — Karar turu ve PC rol kuralları (kullanıcı kararları; `0e40741`, `3cb2618`, `d37c864`)
- **Rolü belirsiz OS:** NetPro'daki PC station kanıtıyla atanır (`analyze` / `readiness`); kanıt yoksa rol değişmez (belirsiz kalır, teyit); kanıtla atanan rol 'belirsiz OS' teyidine girmez (`apply_role_evidence`, `role_evidence`).
- **Ref. PC'ler:** 'WinCC Appl. Ref.' server kanıtı varsa single station; 'Ref = client' kuralı yok.
- **ES / server ayrımı:** OS nesnesi (HRELATI RELID 86 → `PcStation.os_obj`) kanıtı ad kuralından üstündür: OS nesnesi olan 'WinCC Appl.' PC adı ES olsa da server;
  OS nesnesi olmayan 'WinCC Appl.' için ad kuralı korunur (yanlış ES → server dönüşümü bir gerçek projede gerilemeye yol açtı). Sayım tek kanıttan: `readiness.pc_station_evidence`, `licenses.counts_from_analysis`.
- **`_SC` author / family** (MOT_SC, VAL_SC, MEAS_SC …) = müşteri / integratör library'si, custom (kullanıcı teyitli 2026-12-15). Gerçek tekliflerdeki 'C-Library' kaleminin hangi ürün olduğu bilinmiyor; ürün adı uydurulmaz.
- **SEND_R / REC_R etiketi:** 'COMM71' öneki yalnız author'ı gerçekten COMM71 olan block'a yazılır; Basis library'li SEND_R / REC_R 'SEND_R/REC_R' olarak kalır.
- **OS'suz backup'ta ister hedefi:** `os_mimarisi = değişecek` ama backup'ta OS yoksa mevcut OS adedi 0 kabul edilir (`isterler.backup_has_no_os`), hedef adetlerin tamamı yeni kurulum (tam lisans) yazılır + 'OS yapısı' teyit maddesi; manuel girilen mevcut lisans önceliklidir.
- **STEP 7 sürümü station kaydından** (s7hstatx/HATTRME1 memo 111853; `.cfg` yoksa) yalnız düşük güvenli fallback, tek başına 'iki kaynak' teyidi sayılmaz; PCS 7 sürüm önceliği değişmedi (Installed Software > AS library > STEP 7 .cfg > WinCC).
- **Logic Matrix Viewer adedi:** projede karşılığı yoksa (LM kullanımı yok / adet 0 veya bilinmiyor) paket listelenmez; adet yazılmaz, yalnız teyit (`licenses.build_view`).
- **Sütun kaldırmaları (kullanıcı isteği, `90e0237`):** envanter Block klasörleri sayfasından 'Program boyutu' çıktı; `semboller.xlsx`'e 'Kaynak' ve eşleşen block klasörü sütunları geldi.
- **Boşluk kapatma kararları:** chart içeriği (DOTS) tersine çözülmez; CFC / SFC kullanıcıya 'chart sayısı' değil 'runtime group' olarak yazılır; CPU belleği DBF'lerde yok (SUBBLK MC5LEN yöntemi doğru); IM_DRV bulgusu block adına değil instance'a bağlıdır (FB var, instance 0 → bulgu yok); hOmSave7 modül ağacı çözülmüş sayılır (`hwtree.py`).
- **Ölçüm kuralı:** yalnız upgrade çifti gerilememeli; hedef konfigürasyonu değişen çiftlerde düşük kapsama araç hatası sayılmaz.
- **Bekleyen karar:** Siemens block adı tanıma (APL / Basis `block_changes` listesiyle, yalnız kaynaklı) önerisi; kullanıcı yanıtı yok, kod değişmedi.

## 2026-12-15 — Denetim turu 2 (kontrol / rapor / teklif)
- `LIB_APL_V8` etkisi: aynı AS için `LIB_APL_MULTI_AS` (OS birden çok AS'e bağlı) kanıtı varsa çok-AS kısıtının etkisi (Yüksek) kullanılır; çok-AS projede Düşük -> Yüksek sapması bilinçli (iki check aynı olguya farklı şiddet vermesin). Eşitleme hatası artık sessiz değil, `an.warnings`'e yazılır.
- `BLK_CUSTOM` başlığı kategori ayırır: 'N custom FB (+ K SIS FB) + M header'sız / tanınmayan author'lu block'; custom FB sayısı `pricing.fb_sets` ile aynı kümedir, birden çok AS'te toplam AS'ler arası tekil (`analyze.custom_fb_count`).
- `report._released_all_ok`: 'Tüm modüller … Released listesinde' yalnız tüm station'ların HW'si kesinse (`quality.station_sure`); aksi halde 'Kesin okunan station'ların modüllerinin tümü …'.
- `report.project_line`: sınıf ('Standart dışı') ÖZET'te her zaman görünür (teklif / Ek ile aynı), nedenler yalnız doğrulanmışsa yazılır.
- Log'daki 'N uyarı' sayısı Ek B satırlarıyla aynıdır (`report.visible_warnings`); unknown.log'daki okuma uyarıları ayrı satırda.
- Teklif: PO paketi 'mevcut' adedi `isterler.existing_counts` (tam lisans satırıyla aynı); tam modda Logic Matrix Viewer yazılır; Safety Matrix kanıtı yalnız `an.global_features` (Installed Software); REDCONNECT / CP 1623 bilgi adedi ES dahil; PH > 1 için adet teyidi; `mlfb_info.near_released` yalnız daha yeni (son grubu büyük) varyantı halef sayar.

## 2026-12-15 — Plant Hierarchy bağlandı (AMObjs/AMDBase.db)
- `analyze._analyze_plant_hierarchy` -> `an.plant_hierarchies` {proje: `PlantHierarchy.summary()` + root_names / charts / sfc / source}; yalnız AS projeleri
  (block klasörü olan, library değil: `analyze.as_project_dirs`); OS-only projenin AMDBase.db'si okunmaz, library (.s7l) okunmaz (`an.plant_hier_libraries` notu).
  Okunamayan dosya uyarı + unknown.log; güven düşük (ağaç doğrulanamadı) unknown.log. Envanter aynı okuyucuyu kullanır (`analyze.collect_plant_hierarchies`).
- Envanter: 'Plant hierarchy' sayfası (ağaç, ≤ 300 düğüm / proje; güven düşükse düz liste) + 'Mevcut durum' tek satır. Rapor: 'Mevcut mimari' satırı, tam raporda proje sınıfı yanında bilgi cümlesi.
- **Bekleyen karar: plant hierarchy ölçütü eşiği kullanıcı kararı bekliyor.** Mevcut `PROJECT_CLASS_*` kurallarında PH ölçütü yok; eşik uydurulmadı. `project_class.metrics['plant_hierarchy_nodes']` yalnız bilgi, sınıfı etkilemez.
- Chart / SFC sayıları 'klasöre atanmış nesne' sayısıdır (chart adı AMDBase.db'de yok); LOADREFS 'derlenmiş chart adayı' ile aynı sayı değildir.

## 2026-12-15 — Eigen çıktılarına hizalama ve ENG7 kararı (kullanıcı kararı)
- **ENG7 kararı:** ad ne olursa olsun altında OS nesnesi olan 'WinCC Appl.' PC = SERVER (SIMATIC Manager'da 'WinCC Application' altında OS açılabiliyorsa). Mevcut davranış zaten böyle (OS nesnesi kanıtı ad kuralından üstün); kod değişmedi. Mock S22 notu güncellendi.
- **Projeler sayfası:** 'Rol' (Automation system = dolu block klasörü olan .s7p; Engineering-OS = içinde OS projesi olan .s7p; Master data library = .s7l) ve 'Yol' sütunları; .s7l satırları 'Library' türüyle eklendi. Mevcut sütunlar değişmedi.
- **Chart sayımı (AS başına), iki sayı karıştırılmaz:** kullanıcı chart + SFC sayısı yalnız Plant Hierarchy'den (klasörlere atanmış nesne; yalnız yapısı doğrulanmış hiyerarşi), '@' sistem chart sayısı yalnız LOADREFS.LOG'dan (`analyze.collect_loadrefs_system_charts`; başlık `proje\station\CPU\S7 program\Charts` ada göre AS'e eşlenir). LOADREFS kullanıcı chart adayı sayısı chart diye yazılmaz. PH yoksa chart sayısı yazılmaz (runtime group hücresi 'CFC / SFC' sütununda kalır). Hiyerarşi projeye bağlı olduğundan projede birden çok AS varsa AS'e bölünmez: proje satırı. Tek kaynak `analyze.chart_count_rows`; envanter ('Block klasörleri' > Chart sütunu, 'Mevcut durum' > Chart satırı) ve rapor 'Mevcut mimari' > Chart aynı yardımcıyı kullanır.
- **Mevcut durum HW satırı:** rack ve güç kaynağı (HW ağacı / export'ta okunduysa) eklendi. CPU üzerindeki arayüzler (DP / PN-IO portları) yazılmaz: hOmSave7 ağacında arayüz submodule'leri MLFB / port adıyla okunmuyor, MLFB'den kesin çıkarım tablosu yok.

## 2026-12-15 — Archive tag paketi ve Modbus sayfası (kullanıcı kararı)
- **Archive tag paketi:** katalog `archive_1500` (6ES7658-2EA00-2YH0 online / 2YB0 goods, Katalog ST PCS 7 2024 s. 5/9) en küçük paket. Kural: kurulum başına `ceil(OS archive tag / 1500)`; OS archive tag = Info.LicCount `ArchiveTags + ArchiveLongTimeTags` (OS projesi başına en büyük), rezerv yok; kurulum sayısı PO kuralıyla aynı. Yalnız yeni lisans yazılırken (tam mod / hedefte yeni OS kurulumu) `pricing._archive_rows`. Upgrade modunda ürün satırı yok (katalogda Archive upgrade paketi yok, MLFB sürümsüz: PO gibi, çıkarım); Dayanak bilgi + teyit ('mevcut archive lisans adedi bilinmiyor'). Gözlem: tek gerçek çift (backup 2596 tag, 4 kurulum -> 8 × 1500) formülle birebir; veri noktası tek, hedef tag artışı ekibin kararı (teyitte). 5 000 / 10 000 / 30 000 paketleri yazılmaz (birleştirmeyi ekip seçer).
- **Doğruluk turu 3 (2026-12-15, 'bilinmiyor' ≠ uyumlu / yok / kullanılmıyor; PROMPT_KAPSAM §6 a-e):** (1) `MatchStatus.LISTED_FW_UNKNOWN`: MLFB listede, listede yalnız FW'li satırlar var, gerçek FW boş -> 'listede' değil; `hw_released` ayrı Düşük teyit maddesi ("N modülün firmware'i okunamadı, HW Config'ten teyit edin"), `_released_all_ok` "FW'si okunan modüllerin tümü …; N modülün FW'si okunamadı", FW'si bilinmeyen varsa "Değişim gerekmiyor." yazılmaz. Listede FW'siz satır varsa FW'siz de 'listede' kalır. (2) `readiness.folder_read_gaps`: SFC / F-System / Logic Matrix 'yok' yalnız tüm dolu AS klasörleri sağlıklı okunduysa (hata / DBT yok / kesik yok, en az bir klasör); F-System için HW export'ta F-I/O görünmüyorsa (HW_F_EXPORT_MISSING) veya HW'de F-I/O var ama F-block yoksa 'tespit edilmedi'. (3) BLK_UNUSED: plaintext interface kaydı olmayan FB'si olan klasörde (`fb_no_interface` > 0) bulgu LOW + teyit, başlık "Instance DB'si bulunamayan block'lar", metinde 'kullanılmıyor' yok; interface'i tam klasörde eski davranış. (4) PDM: export'suz station varsa 'export'u olan station'larda tespit edilmedi (N station'ın HW export'u yok)'; `_lm_status`: 'kurulu, kullanılmıyor' yalnız export'lar tüm server / es / single OS projelerini kapsıyorsa (standby / client / reference hariç). Yanlış pozitif yok: §6 f, g, j kodda zaten uyumlu, dokunulmadı.
- **Modbus sayfası (envanter):** 'Modbus' (AS | Block | Bağlantı | Instance sayısı), yalnız Modbus block'u olan AS'ler; Bağlantı = block klasöründeki TCON_PAR DB'lerinden IP:port (DB düzeyinde, block'a atanmaz; ayrı satır). Eski `_modbus_detail` (çağrılmıyordu) `_modbus_connections` / `_modbus_sheet` ile değişti. IP / port müşteri verisi: yalnız kullanıcının yerel Excel'inde, testlerde 192.0.2.x.

## 2026-12-15: 11 / 13 sütunlu MCPTCONNECTION okunur
`wincc_conn.parse_mdf` tablo adıyla okur (11–14 sütun). Daha önce görünmeyen OPC bağlantıları artık `analyze.opc_in_use` ve
OpenPCS 7 opsiyon satırına giriyor; bir gerçek teklif çiftinde 1 fazla satır çıktı (gerçek teklifte OPC kalemi yok). Kanıt gerçek
konfigürasyondan olduğu için kural korundu, ölçüm tabanı `out_new6` oldu; fark Dayanak'ta teyit maddesi olarak kalır.

## 2026-12-16: Kullanıcı kararları K-2, K-3, PN IO system, baud kodu 2 (DEVIR §4)
- **K-2 `_SC` library:** Siemens kaynaklı Standard Chemistry; Basis / APL / Industry Library gibi genel standart DEĞİL, projeye özel.
  Müşteri / entegratör kodu sayılmaz (dahili köken `ORIGIN_SIEMENS_SPECIAL`); özel blok olarak listelenir ve sayılır, upgrade'de kaynağı /
  uyumluluğu ayrıca doğrulanır. Önceki "müşteri / integratör, custom" notunun yerine geçer.
- **K-3 `.s7h` firmware:** Released eşleşmesinde kullanılmaz, yalnız çapraz kontrol (mevcut davranış korunur).
- **PN IO system kodu:** doğrulanmış sayılır (`data/hw_codes.json` `profinet_io_system.confirmed = true`); hw_view PN yolu açılır.
- **Baud kodu 2 (45,45 kbps):** kullanılmaz; yalnız teyitli kodlar (4 / 6 / 9 ve .cfg ile doğrulananlar) baud olarak yazılır, diğerleri
  'veri yok' / teyit edilecek nokta.
- **Test altyapısı:** 260 karakteri aşan yol (mock M12) yalnız uzun path desteği açık makinede üretilir (`tests/mock_customer._long_paths_ok`);
  kapalı Windows'ta uzun klasör adı atlanır, Türkçe karakter / boşluk / iç içe zip kalır.

## 2026-12-17: Siemens sürüm / uyumluluk verisi repoya girmez (karar: kullanıcı)
`pcs7_analyzer/data/pcs7_version_rules.json` (Version Reference XML + compatibility list + upgrade PDF atıfları) `.gitignore`'dadır;
public repoda Siemens tablosu tutulmaz. Her makinede `tools/extract_version_rules.py --xml <Version_Reference.xml> --xlsx <compatibility-list.xlsx>
-o pcs7_analyzer/data/pcs7_version_rules.json` ile yerelde üretilir. Dosya yoksa `version_rules.rules()` boş kural döner (araç çalışır,
karşılaştırma yapılmaz = 'doküman lazım'); veriye bağlı testler `needs_data` ile atlanır. Kaynak dosyalar bu makinede
`D:\Claude_Terminal\siemens_docs\`, doküman KB'si `D:\Claude_Terminal\siemens_docs_all\` kökünden kurulur (`kb build --root` HER ZAMAN tüm
arşivi kapsayan kökle çalıştırılır: kökte olmayan dokümanlar KB'den silinir). Açık: kılavuz 'V9.1 öncesi doğrudan yükseltilemez' der,
`analyze.STAGED_PATH` (V8.2 SP1 → V9.1 SP2 → V10.0 SP2) ile arasında gerilim var; karar bekliyor.
