# Açık işler (tek liste)

Güncelleme: 2026-12-15 (organizatör taraması, HEAD `3cb2618`; son CI sonucu bu taramada doğrulanamadı: bilinmiyor). Bakım: `pcs7-organizer` agent'ı. Yapılınca satır silinmez, "Kapandı" bölümüne taşınır.
Müşteri verisi, fiyat ve gerçek proje adı bu dosyaya yazılmaz. Yeni oturum: önce `docs/HANDOFF.md`, sonra bu dosya.

## Durum (2026-12-07)
| Madde | Durum | Veri |
|---|---|---|
| 1 Proje kimliği | TAMAM | gerçek |
| 2 AS envanteri | TAMAM (PN / PC station / standart S7-400 örneği yok) | gerçek |
| 3 HW uyumluluk | TAMAM (Released V10.0 SP2 + V9.1 düşenler) | gerçek |
| 4 Block klasörleri | TAMAM | gerçek |
| 5 Riskli içerik | TAMAM (safety/standart OB ayrımı ve Drive ES kalıbı kaynaksız) | gerçek + sentetik |
| 6 Block ↔ AS eşleme | KISMİ (ID zinciri; H yedek CPU RELID 1315839 gözlem) | gerçek (kısmi) |
| 7 OS yapısı | KISMİ (rol SETTINGS.OM; Single Station lisans rolü ayrı; .mdf kullanıcı tablosu zinciri yeni, gerçek veride denenmedi) | karışık |
| 8 Tutarlılık | TAMAM (mantık) + 10 QA çelişki kontrolü | çoğu sentetik |
| 9 Özet / teyit | TAMAM | gerçek |
| FAZ 2 teklif Excel'i | KISMİ: kurallar, şablon doldurma, katalog MLFB tablosu (gömülü), müşteri isterleri formu; gerçek bir teklifle karşılaştırıldı (bkz. Kapandı); kapsama ölçümü (`tools/teklif_degerlendir.py`) yerelde koşulmadı | sentetik + 1 gerçek karşılaştırma |
| Ekip anketi | KISMİ (Drive ES, plant hierarchy, safety OB yok) | sentetik |
| PO | TAMAM, 2. teyit bekliyor | gerçek (2 proje) |

## Güncel açık işler (2026-12-15)
Kim bekliyor: K = kullanıcı, A = agent / geliştirici, D = dış (Siemens / müşteri). Bu bölüm aşağıdaki eski "Senden / Bende bekleyen" listelerinden yenidir; çelişirse bu geçerlidir.

| # | İş | Bekleyen | Neden | Sonraki somut adım |
|---|---|---|---|---|
| 1 | Plant Hierarchy okuyucusu | K, sonra A | `AMObjs/AMDBase.db` örneği + yeni paket yok; PH ağacı mevcut paketlerden çıkmıyor (`gap_ph_findings.md`) | K: C1 sonrası (`1786048`) yeni sürümle PH'li küçük projeyi `--collect` ile paketler. A: `AMDBase.db` şemasını probe ile çıkarır, okuyucu yazar |
| 2 | LOADREFS / LOADPROT.LOG chart listesi ayrıştırıcısı | K, sonra A | Dosyalar artık pakete giriyor ama ayrıştırıcı yok; format örneği görülmedi | K: yeni paketle örnek gönderir. A: maskeli probe çıktısından format çıkarır |
| 3 | CPU parametre eşlemesi (clock / OB85 / OB1 PIP; HW_CPU_PROPS) | K | `.cfg` export + aynı backup çifti yok (ideal: tek parametresi değişmiş iki kopya) | K: çifti gönderir. A: `cpu_param_probe` çıktısı ile eşler |
| 4 | Installed Software ve ALM lisans export'ları | K | Kullanıcı 2026-12-16'da gönderecek (dosya adları `installedsftwexport.csv`, `License keys.csv`). Lisans anahtarı / seri no repoya, teste, docs'a girmez | A: gelince yalnız yapıyı doğrular; gerçek değer fixture'a kopyalanmaz |
| 5 | Siemens block adı tanıma önerisi | K (karar) | APL / Basis `block_changes` listesiyle block adından Siemens tanıma önerildi; kod değişmedi, karar bekliyor | K: evet / hayır. Evetse A: `block_changes_V10.0SP2.csv` adlarından yalnız kaynaklı tanıma, author kalıbı önceliği korunur |
| 6 | ES üzerinde OS kuran projede OS durumu riski | A (+K teyit) | OS nesnesi ES PC'sinde: ES ↔ server ayrımı OS nesnesi kanıtına dayanıyor; kanıt yoksa ad kuralı (yanlış ES → server dönüşümü gerilemeye yol açmıştı) | A: bu şekilli ikinci gerçek örnekte `fark` ile bak; K: teklif çiftiyle doğrula |
| 7 | 'C-Library' teklif kalemi | K | Ürün adı bilinmiyor (`_SC` author'lu müşteri library'si olabilir); ürün adı uydurulmaz | K: kalemin ne olduğunu söyler; yoksa ekip manuel kalır |
| 8 | ES / PC rol kuralı sınırı: 'OS nesnesi olan ES adlı PC' | A (karar verildi, 2026-12-15) | Karar: OS nesnesi olan 'WinCC Appl.' PC server (DECISIONS). OS nesnesiz 'WinCC Appl.' için ad kuralı korunuyor. Gerçek projede yalnız bir şekil görüldü | A: yeni gerçek projede çatışma görülürse DECISIONS'a ekle |
| 9 | `kb.py` Ek C alakasız kaynaklar | A (Düşük) | Ek C'de alakasız doküman kaynağı listeleniyor | A: sıralama / süzme; öncelik düşük |
| 10 | Bir müşteri teklifi (gerçek çift) | K / D | Teklif gelmedi; ölçümde 'yalnız upgrade' çifti sayısı artmadı | K: teklifi + backup'ı yerele koyup `tools/teklif_degerlendir.py --set` ile ölçer. Kural: 'yalnız upgrade' çifti gerilememeli |
| 11 | Release tag `v1.1.0` + exe doğrulaması | K / A | `__version__` = pyproject = CHANGELOG ilk başlık = 1.1.0 (tutarlı). Tag, son CI ve `D:\Claude_Terminal\PCS7Analyzer_exe` içeriği bu ortamdan görülemiyor: bilinmiyor | A: `git tag` listesi boş; push + CI yeşil sonrası tag. K: exe klasöründeki dosya adı / sürüm `PCS7Analyzer-1.1.0.exe` mi kontrol eder |
| 12 | Ekran görüntüsü / Eigen araştırması notu | - (bilgi) | Eigen ajanı CFC içeriğini okuyor, biz okumuyoruz. DOTS ikili format açık değil; tersine çözme 2-4 hafta, sonuç belirsiz: ÖNERİLMEZ | Karar değişmedikçe iş yok (`ACIK_KAPATMA_PLANI.md` 'Yapılmayacaklar') |
| 13 | Müşteri adı sızıntısı (git geçmişi + `gap_*.md`) | K (karar) | `docs/gap_*.md` dosyaları artık P1…P7 ile maskeli (temizlendi); `3cb2618` ve `0d4d335` commit mesajlarında müşteri adı geçiyor (geçmiş, yeniden yazılmaz). Repo public. History rewrite kullanıcı onayı ister | K: commit mesajları için karar (yeniden yazma yapılmaz; sonraki mesajlarda nötr ad) |

## Eigen karşılaştırması (2026-12-15, 'Project understanding' demo çıktıları)
| Eigen bilgisi | Durum | Not |
|---|---|---|
| Multiproject üyeleri + rolleri + yol | Yapıldı | Envanter 'Projeler': Rol (Automation system / Engineering-OS / Master data library) + Yol; .s7l satırı eklendi |
| Rack MLFB, güç kaynağı | Yapıldı (veri okunduysa) | 'Hardware' sayfasında zaten vardı; 'Mevcut durum' HW satırına Rack / PS eklendi (hwtree / export'ta okunmuşsa) |
| CPU üzerindeki arayüzler (DP, PN-IO X5/X8, portlar) | Yapılamıyor | Arayüz submodule'leri hOmSave7'de MLFB / port adıyla okunmuyor; MLFB'den kesin çıkarım tablosu yok. Çözüm: CPU arayüz kayıtlarının (HATTRIB / HATTRME) çözümü, gerçek proje + `.cfg` çifti gerekir |
| 'Rack içinde ayrı IO kartı yok' | Yapılamıyor | Çıkarım 'modül yok' bilgisine dayanır; HW'si okunamayan station'da yanlış olur, yazılmadı |
| Plant hierarchy ağacı | Yapıldı (önceki tur) | `analyze.plant_hierarchies` + 'Plant hierarchy' sayfası |
| Chart sayımı: hiyerarşideki chart / SFC | Yapıldı | PH'den (klasörlere atanmış nesne); projede birden çok AS varsa AS'e bölünemez, proje satırı |
| Chart sayımı: '@' sistem chart'ı | Yapıldı | LOADREFS.LOG başlık yolu ile AS'e ada göre eşlenir; log yoksa yazılmaz |
| CPU'da çalışan toplam chart (Eigen: 29 = 8 sistem + 20 control module + APL runtime) | Kısmen | Sistem chart'ı + hiyerarşi chart'ı ayrı yazılıyor; 'control module' ayrımı (CM türü) yok: chart tipi AMDBase.db'de yok |
| Chart adı + yorum + işlev (blok sayısı) tablosu | Yapılamıyor | AMDBase.db'de chart adı yok (yalnız klasör ve nesne ID); DOTS ikili formatı açık değil (tersine çözme önerilmez, madde 12). LOADREFS'ten türeyen adlar kullanıcı chart'ı olarak yazılmadı |
| Çalışma bağlamı (OB32 1000 ms, OB100) | Yapılamıyor | Chart ↔ run sequence / OB grubu DOTS'ta; CPU parametre eşlemesi yok (madde 3) |
| F-ilgili chart (chart bazında) | Yapılamıyor | Chart içeriği okunmadığından chart bazında F bilgisi yok; AS bazında F-System block / F-capable CPU zaten raporda |

## Bu turda kapananlar (2026-12-14 / 15, `cd0b2ae` .. `3cb2618`)
- Mock müşteri uçtan uca turu (`cd0b2ae`): 18 sentetik senaryo, `tests/mock_customer.py`, 13 genel düzeltme.
- Boşluk kapatma (`9cb8baa`): S1 CFC / SFC sayaçları (runtime group, ACTION / TRANS, CHAIN_DB) · S2 IM_DRV bulgusu instance'a bağlı · S3 `chart_probe` / `cpu_param_probe` · P-B station → CPU ikinci yol (RELID 1315838) + station sürüm memo'su · C1 `collect` keşif dosyaları · D1 doküman.
- Karar turu (`0e40741`): rolü belirsiz OS → NetPro PC kanıtı, SEND_R / REC_R etiketi, OS'suz backup'ta ister hedefi tam lisans + teyit, STEP 7 sürümü station kaydından (düşük öncelik, fallback).
- Envanter (`90e0237`): semboller.xlsx Kaynak / eşleşen block klasörü sütunları; Block klasörleri sayfasından Program boyutu çıktı.
- Tanı (`97d3292`): adım adım ilerleme + süre, GEN log / s7extref şekil probe'ları.
- Paketle (`1786048`): `AMObjs/AMDBase.db` ≤ 64 MB ve `LOADREFS.LOG` / `LOADPROT.LOG` ≤ 16 MB pakete alınıyor.
- Çıktı denetimi düzeltmeleri (`0d4d335`): özet cümlesi ↔ Yüksek HW bulgusu, custom FB tek tanım, PC station modüllerine CP kuralı, COMM_ID_CONFLICT NetPro doğrulaması, teklif APL klasör sayısı.
- PC rol sayımı (`3cb2618`): OS nesnesi (HRELATI RELID 86) olan 'WinCC Appl.' ad ES olsa da server; Ref. PC'ler single station.
- `_SC` author / family = custom (kullanıcı teyitli; CLAUDE.md `d37c864`).
- Doküman düzeltmesi: "hOmSave7 rack/slot çözülmedi" notu eski idi; `hwtree.py` okuyor (.cfg ile doğrulanmış).

## Gerçek proje turu (2026-12-10)
- Dört paket analiz edildi, QA geçti; düzeltmeler genel (CLAUDE.md "Gerçek proje turu (2026-12-10)"). OS `.mdf` sayımları
  rapora bağlandı (`COUNT_TABLES` dolu; archive tag hâlâ Info.LicCount'tan).
- Açık: tag iç / dış ayrımı ·
  PW_USER kullanıcı / grup ayrımı · `--collect` exe komut satırından sessiz döner (pencereli exe), pencerede "Paketle" önerildi.

## Senden bekleyen (kullanıcı) — 2026-12-07 listesi, eski; güncel liste yukarıda
- **Yeni sürümle gerçek proje turu:** rapor/envanter/teklif + `yapi_tanisi.txt` → `.mdf` kullanıcı tablo adları (tag/alarm/archive/dil sayımı için `wincc_mdf.COUNT_TABLES`), ikili script (.bac/.pas) format probu, QA sonucu.
- **İster formu denemesi:** boş form (`isterler-formu`) ile bir projenin isterlerini doldurup teklif taslağını üretmek; geri bildirim.
- **Kapsama ölçümü (yerel):** `tools/teklif_degerlendir.py <gerçek teklif.xlsx> --backup <backup>`; çıktı repoya girmez.
- **Opsiyonel girdiler:** Drive ES örnek block author'ı · F manual bölümü (safety / standart OB ayrımı) · Basis / APL Readme ve Released V10.0 SP2 PDF (sayfa referansı için).
- **Kararlar:** FAZ 4 seçimi (kod yazılmaz).
- Temizlik: `D:\Claude_Terminal\Calisma\` altındaki müşteri verili çalışma klasörleri.

## Bende bekleyen (geliştirici / sonraki agent) — 2026-12-07 listesi, eski; güncel liste yukarıda
- **WinCC faz 2:** gerçek `.mdf` kullanıcı tablo adları görülünce `COUNT_TABLES` doldurulur (LIC_ARCHIVE_TAGS / OS_LANGUAGE kesinleşir); PDL içerik (ActiveX/CLSID: bir örnekte CLSID=24) ve ikili script formatı.
- **Teklif:** Single → Server dönüşümü için ConversionPack hesaplanmıyor (teyit); Logic Matrix Viewer adedi yalnız projede LM kullanımı varsa yazılır; Web / PH/IS / Maintenance / SIDSI / remote service için katalog anahtarı yok (ister cevabı yalnız Teknik madde + teyit); OPC UA kalemi yok.
- **Açık geliştirme:** Drive ES kalıbı · plant hierarchy okuyucu (yukarıda #1) · Safety Matrix proje tespiti · safety / standart OB kuralı (kaynak yok) · Basis/APL Readme + Released V10.0 SP2 sayfa eşlemesi.
- **Gerçek veriyle doğrulanacak:** NetPro subnet tipi 0x145101 ve ART/TYPE · WinCC bağlantı tipleri (OPC / IE) · RELID 1315839 · COMM_HIDDEN · LOCALID (bağlantı ID) · SETTINGS.OM ProjectType · `.mdf` allocation-unit zinciri.
- Envanter `.mdf`'leri analizden ayrı ikinci kez okur (önbellek yok); `.mdf` 256 MB'a kadar belleğe alınır.
- `log.txt` ve `compare` etiketleri mutlak yol taşıyor (destek paketi maskeli).
- Ajan kuralı: dosya yalnız Edit/Write ile; yeni dosya adlarında catalog / katalog / price / fiyat / offer_eval geçmez (.gitignore bunları yok sayar; bir kez CI kırıldı).

## Karar notları (2026-12-07)
- TCiR eşiği **V8.1** ([1] 4.3). Hedef sürüm yalnız V10.0 SP2. `v1.0.0` tag'i atılmıyor.
- Araç yalnız bildiğine (backup + katalog) göre karar verir: varsayılan mevcut sistemin aynen upgrade'i. Hedef konfigürasyon (single → server, yeni PC, sanallaştırma, yeni opsiyon) yalnız müşteri isterleri formundan gelir.
- Lisans: V8.1 / V8.2 için kademeli upgrade paketleri kullanılır; V9.1 SP2'den eski kurulumda yalnız PC yazılımı sıfırdan kurulur. Tam lisans, mevcut lisans geçersizse (seri no doğrulanamazsa) ister formundan seçilir. REDCONNECT / CP 1623 / IE General ürün listesine otomatik girmez (IPC spec'i ekipte).
- Teklif şablonu repoya gömülemez (gizli sayfalarda fiyat verisi): exe yanına veya `sablon` klasörüne bir kez konur, otomatik bulunur. Lisans MLFB'leri gömülü (`license_items_V10.0.csv`, Katalog ST PCS 7 2024, fiyatsız).

## Karar notları (geri bildirim turu, 2026-12-06)
- AS RT PO: ana kaynak MELDOM instance sayımı (driver ve `.s7l` hariç, proje toplamı); License Information ile bir projede birebir (371). TransferLog yalnız yedek; TransferLog 0 çıkan projelerde kesin sayılmaz. OS PO: `Info.LicCount`, OS projesi başına gösterilir.
- Hardware: submodule/interface/slot yok; Station · Tür · MLFB · Model · FW · Adet · V10.0 SP2. DP adresi çıktıdan kalktı (okuyucu kodda). Word AS tablosunda station başına V10.0 SP2 özeti; Tablo 1-6 numaraları değişmedi.
- "@" ile başlayan dosyalar standart; hiçbir yerde custom değil (OS fark listelerinden de çıkarıldı). AS STOP ifadesi ve "Farklı tarihli backup" bulgusu kaldırıldı.
- Backup yeterlilikten çıkarılanlar: PC hardware envanteri, arşiv, Logon, diagnostics, chart verisi, OS PC kopyası isteği, HW Config export eksik. Kalanlar: OS PC 3rd party yazılım (müşteri sorusu), Configuration Studio export.
- NetPro / PC station müşteriden istenmez, backup'tan okunur; okunamazsa teyit.

## Riskli / bilinen sınır
- Destek paketi maskelemesi yalnız mutlak yolları kapsar; serbest metin (proje/station adı) maskelenmez, kullanıcıya yazılı uyarı var.
- "3 hane = V10.0" author sürümü kullanıcı tarafından teyit edildi (2026-12-10): AdvLb100 = APL V10.0, DRIVR100 = Basis V10.0.
- OS PO: License Information ile backup arasında 1 fark görülen bir proje var (1059 / 1060); neden bilinmiyor.
- code.siemens.com taşıması şimdilik yok (FAZ 4 listesinde).

## Kapsam dışı kararlar (değişmez)
Fiyat/maliyet/kur/marj işlenmez · halef tahmini yok ("halef belirlenemedi") · FAT/SAT/eğitim kalemi yok · Kalkulasyon xlsm kapsam dışı · kullanıcı çıktısında belirsizlik dili yok (iç Confidence modeli kalır) · IP/MAC çıktıya girmez.

## Kapandı
- Bulut oturumu 2026-12-07 (`e5858db` … bu commit): CI düzeltmesi (`catalog.py` → `offer/mlfb_lookup.py`, `offer_eval.py` → `tools/teklif_degerlendir.py`) · katalogdan lisans MLFB tablosu `license_items_V10.0.csv` (192 satır, fiyatsız; teslim soneki sözlüğü `licenses.DELIVERY`; OS Server tam V10 MLFB; Server Redundancy V9→V10 upgrade paketi katalogda yok) · TCiR V8.1 · çelişki taraması (13 çelişki, 10 QA çelişki kontrolü; H sayımı tek kaynak) · gerçek teklif karşılaştırması (Single Station lisans rolü, Engineering adedi, client/SFC/F Systems/OPC kuralları, belirsiz sürüm 'V8.x') · aynı adlı AS ayrımı · WinCC `.mdf` allocation-unit zinciri + ikili script probu · müşteri isterleri formu (`isterler.py`, `isterler-formu`, `--isterler`, GUI; hedef konfigürasyon yalnız isterlerden) · V9.1 SP2 öncesi metin netleştirmesi.
- Müşteri geri bildirimi (`aff5aa6`): envanter notları sade, özel blok detayı gruplu, lisans paketleri MLFB ile, teyit listesi budandı (`confirm.prune`), H yedek CPU-station bağı (RELID 1315839), SETTINGS.OM OS rolü.
- Doküman kuralları (`0226afa`): Licenses V10.0 [7], Released V9.1 [8], FAQ 38855207 [9] kaynaklı OS_LIMITS, LIC_ARCHIVE_TAGS, LIC_PDM_TAGS, AS_MIN_PO_MEMORY, HW_CPU_PROPS, LIB_APL_BASIS_PAIR, HW_RELEASED_DROPPED, OS_LANGUAGE; `released_modules_V9.1.csv`, `min_po_by_memory.csv`; PH/IS kademe paketi (`licenses._step_rows`).
- Sayfa referansları (`deb412a`): `docrefs.py` + `data/doc_pages.json`; "s. NN" artık serbest.
- Ekip anketi (`119f447`): COMM_HIDDEN, PROJ_STANDARD (`an.project_class`), `required_setups.json` (Excel `Setup_Addon`), mevcut mimari özeti; Safety Matrix yalnız Installed Software'den.
- FAZ 2 başlangıcı (`119f447`, devam ediyor): `offer/` paketi (bkz. Bende bekleyen).
- Açık işler turu (2026-12-06): WinCC bağlantıları envanter sayfası + yapi_tanisi probu + uçtan uca test · OS rolü SETTINGS.OM (analyze, envanter, rapor) · `confirm.prune` rapora bağlı · yalnız-OS raporu güvencesi, Word hücre kesmesi, çift AS satırı, etiketsiz MLFB, durum etiketleri + 5 yeni QA kontrolü · NetPro ağ yapısı rapor/Excel'e bağlı (`an.net_structure`) · LICENSES metni `chain_text`'ten, yedekli server sayımı testli · çıktılarda yalnız backup adı, Installed Software / ALM kaynak adı · CEXTTYPE-only MLFB kanıt değil · reddedilen ağaç station'lı projede `.s7h` fallback · `release-check` öz-kontrol (`--self`) · H yedek CPU-station bağı.
- FAZ 0 (gitignore + guard testi) · FAZ 1A (belirsizlik dili) · FAZ 3 (v1.0.0, destek paketi, release-check, veri kalitesi).
- HW ağacı (hOmSave7), DP adresi okuyucu, PO okuyucu, Installed Software + ALM okuyucu, lisans upgrade zinciri (`ca1f153`).
- Önceki geri bildirim turu: envanter Hardware/Özel bloklar/Mevcut durum düzeni, rapor temizliği (AS STOP, "@", lisans kaynağı, backup yeterlilik), NetPro bağlantı listesi, OS PO proje başına, AS RT PO MELDOM.
