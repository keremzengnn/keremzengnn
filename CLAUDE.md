# PCS 7 Upgrade Analyzer

## Amaç
Bir SIMATIC PCS 7 proje backup'ını (STEP 7 V5.x tabanlı multiproject klasörü) **SIMATIC Manager açmadan**
offline okuyup upgrade ön değerlendirmesi için gereken bilgileri çıkaran bir CLI aracı.

Kullanıcının **kendi bilgisayarında** çalışır (backup 5+ GB, hiçbir yere yüklenmez). Girdi: klasör veya .zip.
```
python -m pcs7_analyzer                      # pencere (GUI)
python -m pcs7_analyzer <klasör|zip> [-o çıktı_klasörü] [--author ..] [--department ..] [--customer ..] [--discover] [--open]
python -m pcs7_analyzer --demo <klasör>      # sahte proje üret + analiz
```
Çıktı: rapor.docx (Word template'i ile) + rapor.html (Siemens renkleri) + rapor.md + rapor.json. Word template'i için aynı doküman modeli kullanılacak.
Dağıtım: `Baslat.bat` (Python 3.11+, ek paket yok: dbfread `_vendor/` altında) veya GitHub Actions'ın ürettiği
`PCS7Analyzer.exe` (`.github/workflows/windows.yml`, testler Windows'ta da koşar).

Kullanıcı: PCS 7 otomasyon mühendisi. Raporda Türkçe metin, İngilizce teknik terimler
(firewall, block, library, faceplate…) **çevrilmeden** kalır. Kısa, madde madde, gereksiz metin yok.

Devir teslim / çalışma şekli: `docs/HANDOFF.md` (yeni oturumda önce onu oku). Agent tanımları: `.claude/agents/`.

## Proje klasör yapısı (STEP 7 V5.x)
```
<Multiproject>/                 -> *.s7f (multiproject), alt projeler
<Proje>/
  *.s7p                         -> proje dosyası
  ombstx/offline/<8 hex>/       -> her S7 program'ın block klasörü
      SUBBLK.DBF + SUBBLK.DBT   -> block header'ları + memo (kod/interface)
      BAUSTEIN.DBF              -> block listesi
  hOmSave7/s7hstatx/*.s7h       -> HW Config (binary)
  hOmSave7/*/HOBJECT1.DBF, HATTRIB1.DBF… -> HW objeleri
  YDBs/                         -> symbol table'lar (SYMLIST.DBF)
  s7asrcom/, s7cfc/ …           -> source'lar, CFC
  <OS adı>/wincproj/<OS proje>/ -> WinCC OS projesi (*.mcp, GraCS/, ScriptLib/, ScriptAct/…)
  global/, xutils/ …
```
Aynı isimli dosyalar (SUBBLK.DBF vb.) her block klasöründe tekrar eder: **her zaman tam path ile çalış.**

## Doğrulanmış dosya formatı bilgisi (değiştirme, test ile koru)
**SUBBLK.DBF** (dbfread ile okunur, `char_decode_errors='ignore'`)
- **`encoding='latin1'` zorunlu.** dbfread language driver 0x00'da 'ascii' seçer; `char_decode_errors='ignore'` ile
  SSBPART memo'sundaki ≥0x80 byte'lar silinir ve FB numaraları bozulur (FB1990 -> FB7). Test ile korunuyor.
- Alanlar: `SUBBLKTYP, BLKNUMBER, BLOCKFNAME (family), BLOCKNAME, VERSION, USERNAME (author), BLKLANG, MC5CODE, SSBPART, ADDINFO`
- `SUBBLKTYP` (gerçek proje A kayıt sayıları + açık kaynak STEP 7 V5 okuyucusu ile güncellendi, 2026-10-24):
  ana (MC7/header) kayıtlar = S7 block tipi kodu: 00008 OB, 00010 DB, **00012 FC**, 00013 SFC, **00014 FB**, 00015 SFB.
  00004 / 00005 = FB / FC'nin **plaintext interface** kaydı (sadece offline oluşturulan block'larda; PLC'den yüklenen /
  korumalı block'ta yok). Sayım ana + interface kaydının birleşimi; isim/author önce interface kaydından, yoksa ana kayıttan.
  Alt kayıtlar (sayılmaz): 1 UDT, 3/7/9 OB/SFC/SFB interface, 6 DB yapısı, 17-22 yorum, 27/38 VAT, 66.
  Ana kayıtta `PASSWORD = 3` -> know-how protection (ÇIKARIM); `LOCDATALEN` = block'un kendi local data'sı.
- Gerçek projede görülen yanlış pozitifler (test ile korunuyor): `F_TRIG` F-System değil (IEC edge trigger);
  `ELEM_400`/`ELEM_300` sürüm değil; `AdvLibIL` = PCS 7 Industry Library (APL değil); header'sız TCON/TSEND/TRCV/
  P_SND_RK/PUT… = Siemens standart (isimden), custom değil; `@@*.pdl` sistem dosyası; arşivi olan "OS1" = server.
- STEP 7 DBF'lerinde mantıksal alan `\x00` olabilir (YDBs/SYMLISTS.DBF): `blockmap._TolerantParser`.
- `VERSION` tek byte: `0x30 -> 3.0` (high nibble major, low nibble minor).
- Author → library: `AdvLib81`=APL V8.1, `AdvLib82`=APL V8.2, `AdvLibLM`=Logic Matrix, `DRIVER81`=Basis Library V8.1,
  `ELEMENTA/ELEM_300/ELEM_400`=CFC ELEMENTA, `ES_MAP`=CFC'nin ürettiği FC/DB, `ES_SFC`=SFC system block,
  `COMM71`=eski PCS 7 Library V7.1, `F_SAFE13`=S7 F Failsafe Blocks V1_3, `SIEMENS`=Siemens add-on (Modbus TCP vb.).
  Diğer author'lar (ör. `BM`, `MANAR`, `UK`) = integratör/custom.
- **Author kalıpları genel (2026-11-16, `subblk.classify_author` regex):** `AdvLi?b\d{2,3}` (`AdvLib81/91`, **`AdvLb100`** = APL V10.0),
  `DRIV(ER|R)\d{2,3}` (`DRIVER81`, **`DRIVR100`**). Versiyon: 2 hane `91`→V9.1, 3 hane `100`→V10.0 (kullanıcı teyitli,
  2026-12-10). Tek kategori tanımı `subblk.block_category` (envanter, rapor, Excel, checks hepsi bunu kullanır): Siemens library block'u
  şifreli olsa da NORMAL, listelenmez (Modbus / haberleşme / Logic Matrix / SFC / F-System / V7.1 hariç); listelenenler: Custom
  (`data/known_integrators.json`: BM, MANAR, UK …), **Şifreli, tanınmayan author** (asıl risk), **Tanınmayan author** (custom
  sayılır; ayrı teyit maddesi üretilmez, 2026-12-10), Header'sız. Siemens sayılmayan / teyitsiz kodlar: `BTECN100`, `LibBCM`, `S7LibIL`, `IK_RTSYS`, `AdvLibMK`, `TEAMPA`.
  Aynı projede APL ≤V9.x + V10.0 → karışık versiyon + "proje kısmen V10'a geçmiş olabilir" ÇIKARIM.
- F-block'ların header'ı boştur (korumalı) → numara aralığı ve symbol table ile tanınır.
- **Instance → FB eşlemesi:** DB kaydının `SSBPART` memo'su: byte0 `0x0A`=FB instance / `0x0B`=SFB instance,
  byte1-2 little-endian FB numarası. DBT gerektirir. Saçma numaralar (≥ 8192) filtrelenir ve `unresolved_instances`'ta sayılır.
  Önceki saçma numaraların muhtemel sebebi yukarıdaki encoding hatası. SSBPART artık özel FieldParser ile HAM byte
  okunur (decode yok); MC5CODE/ADDINFO memo'ları hiç okunmaz (büyük DBT'de hız). DBT `subblk.RawMemoFile` ile ham okunur
  (dbfread memo okuyucusu kullanılmaz; akış, belleğe alma yok): memo bazında `FF FF` + int16 start + int32 uzunluk (header dahil)
  = dBASE IV -> uzunlukla; yoksa dBASE III -> `1A 1A`'ya kadar (tek 0x1A / 0x1F'de kesilmez). Block boyutu header ofset 20
  (DB4), header ofset 16 = 0x03 -> DB3/512. `SSBLEN` varsa memo ona kısaltılır. Açık kaynak STEP 7 V5 okuyucusu
  (DotNetSiemensPLCToolBoxLibrary ParseDBF.ReadMemoBlock) DB4 tarzı okur; gerçek DBT ile **teyit edilmedi** (`BlockFolder.memo_format`).
  SSBPART byte0 0x05 = global DB. Çözülemeyen nedenleri `unresolved_reasons` (boş memo / <3 byte / > 8191 / bilinmeyen byte0),
  `subblk.record_instance_issues`. DB3'te payload içindeki `1A 1A` biçim gereği memo sonudur (ör. FB6682).
- **Boş block klasörü:** DBF 834 byte, 0 kayıt. Normaldir (kullanılmayan program), hata değil.

**HW Config export (.cfg)**: latin1, CRLF. `RACK/DPSUBSYSTEM/IOSUBSYSTEM` satırları: `"<MLFB veya GSD>" "<FW>", "<isim>"`.
`USED_S7_VERSIONS` hex-encoded string: `5.5.4.x` = STEP 7 V5.5 SP4 → PCS 7 V8.1.
`CAPABLE_F_SAFETY "1"` = F-capable CPU. `PDM_PARAM "1"` = PDM ile parametrelenmiş cihaz.
- **Tuzak:** S7 F Configuration Pack kurulu olmayan PC'den alınan export'ta **F-I/O modülleri hiç görünmez.**
  Symbol table'da F-block veya block klasöründe F driver instance'ı varken HW'de F-modül yoksa uyarı ver.
- .cfg yoksa `.s7h` binary'sinden fallback: MLFB regex + sonraki string firmware (`scan_s7h`).

**Symbol table (.ASC)**: `126,` ile başlayan satırlar, isim ilk 24 karakter.

**WinCC**: `.mcp` içinde WinCC build (`V07.03.20.04` = WinCC 7.3). `GraCS/*.pdl` içinde `@` ile başlamayanlar custom picture,
`@PG_<Tip>_*.pdl` faceplate'ler, `@PCS7Typicals*.pdl` picture object template'leri (**`@` ile başlayan hiçbir dosya custom / standart dışı sayılmaz**; custom typicals kategorisi ve `OS_CUSTOM_TYPICALS` check'i yok), `ScriptLib/*.bmo` VBS modülleri,
`ScriptAct/*.bac` VBS global action'lar, `<bilgisayar adı>/PAS/*.pas` C action'lar (bilgisayar adı klasörü karşılaştırmada ihmal edilir).

## Yapılacak analizler (her biri raporda ayrı bölüm)
1. **Proje kimliği:** multiproject/proje listesi, PCS 7 / STEP 7 / WinCC versiyonu (kaynak göster: hangi dosyadan).
2. **AS envanteri:** her H/non-H station: CPU + FW, CP'ler, DP/PN slave'ler, GSD cihazlar, F-capable, PDM kullanımı.
3. **Hardware uyumluluk:** Released Modules listesine karşı eşleştirme. Liste markdown/PDF'ten çıkarılmış tablo olarak
   `data/released_modules_<versiyon>.csv` dosyasına konacak (MLFB, FW, durum). **Listede olmayanı "bulunamadı" diye raporla**,
   "uyumlu" deme (ör. H-Sync modülü 960-1AA06 listede yok).
4. **Block klasörleri:** her klasör için FB/FC/DB/OB sayısı, library versiyon dağılımı, **karışık versiyonlar**
   (aynı library'nin farklı author sürümleri), custom block listesi (numara, isim, family, author, dil), instance sayıları.
5. **Riskli içerik tespiti:** SFC, Logic Matrix, Modbus TCP, PCS 7 Library V7.1 block'ları, F-System,
   STL/SCL custom block'lar, header'sız block'lar, symbol'ü olup block'u olmayan (ve tersi) block'lar.
6. **Block klasörü ↔ AS eşlemesi:** **Çözülmemiş problem.** (Şu an: proje adı + SYMLIST FB seti Jaccard ≥ %50, heuristic.) Şimdiye kadar symbol table'daki FB listesi ile
   block klasörünün FB setini karşılaştırarak elle eşledik. Proje dosyalarında (S7CONTAI.DBF, BSTCNTOF.DBF, HOBJECT1.DBF,
   S7RESOFF.DBF …) doğrudan eşlemeyi bul; bulamazsan FB seti benzerliğiyle eşle ve raporda "heuristic" diye işaretle.
7. **OS yapısı:** server / standby / client / ES projeleri, custom picture sayısı, script'ler,
   F faceplate'leri (`@PG_SWC_MOS*`, `@PCS7Typicals_S7F*`), OPC konfigürasyonu.
8. **Tutarlılık (en önemli, önceki analizde gözden kaçtı):**
   - ES OS projesi ↔ OS server projesi: sadece birinde olanlar, boyut farkı olanlar, **hangisinin daha yeni olduğu** (mtime).
     Özellikle custom picture ve script'ler. "Server'da daha yeni" = online yapılmış, ES'e alınmamış değişiklik.
   - Client'lar arası: client'ları içerik imzasına göre grupla, grupları referansa göre diff'le.
   - Aynı projenin farklı tarihli backup'ları varsa: hangisi güncel.
9. **Özet ve açık konular:** tespit edilemeyen / teyit gereken her şey listelensin (ör. NetPro bağlantıları,
   PC station config, arşiv yapısı, 3rd party yazılımlar).

## Kurallar
- **Gerçek backup'ta çökme yok:** analiz (`analyze._stage`), envanter (`stage`) ve çıktı yazımı (`cli.run`) bölüm bölüm
  yalıtılmış; hata uyarı + `log.txt`'ye traceback. Keşifte okunamayan dosya uyarıdır. Windows'ta uzun path (`source.long_path`).
- BLKLANG kodu -> dil `parsers.subblk.lang_name` (1 STL, 2 LAD, 3 FBD, 4 SCL, 6 GRAPH; bilinmeyen "kod N").
- **Okuma sadece.** Proje klasörüne asla yazma. Geçici dosyalar için temp klasör kullan.
- Büyük dosyalar olacak (SUBBLK.DBT 400+ MB, DBF 70 MB): streaming oku, hepsini belleğe alma; ilerleme göster.
- Her bulgu kaynağını taşısın (dosya yolu). Emin olunmayan çıkarım `confidence: low` ile işaretlensin.
- Encoding: DBF/cfg latin1; Türkçe karakterler bozulabilir, çökme değil uyarı.
- Windows'ta çalışacak (Python 3.11+). Path'ler için `pathlib`, `\\` hardcode etme.
- Kontrol listesi (checks) tek yerde tanımlı olsun ki yenileri kolayca eklenebilsin: her check = id, başlık,
  fonksiyon, severity (Yüksek/Orta/Düşük), manual referansı (ör. "Software update V10.0 SP2, Bölüm 9.9.4").
  → `pcs7_analyzer/checks.py` `CHECKS`. Yeni kontrol = bir satır. `func=None` = planlandı, raporda "kontrol edilmedi".

## Test verisi
Müşteri backup'ı ve müşteriye özel beklenen değerler **repoya girmez (repo public).** Regression testleri
`tests/test_regression.py`: `PCS7_TEST_PROJECT=<klasör>` ve gitignore'daki `tests/regression/expected_local.json`
(şablon: `expected_example.json`) ile çalışır. Müşteri projesi kullanmadan önce veri kullanım kuralları teyit edilmeli.

## Heuristic'ler (gerçek projeyle teyit edilecek)
- SYMLIST.DBF alan adları (`_SKZ`, `_OPIEC`, `_KOMMENTAR`) anahtar kelimeyle eşleniyor.
- OS rolü proje adından (SRV/STBY/OSC/CLIENT…). ES ↔ server çifti: aynı isimli OS projesi, biri .s7p içinde, diğeri dışında.
- Aynı .s7p adı birden fazla yerde -> en yeni mtime'lı kopya analiz edilir, diğerleri analiz dışı (raporda not).
- WinCC build -> PCS 7 ailesi eşlemesi (7.3 -> V8.1 …) `confidence: low`.

## Manuel'den doğrulanan kurallar -> kontrol (yanlış bilgi vermemek için kaynaklı)
| Kural | Kaynak | Check |
|---|---|---|
| V7.1 SP4+ proje V10.0 SP2'ye update edilebilir | [1] 4.3 | rapor: Proje migration notu |
| Software (PC kurulumu): yalnız V9.1 SP2 ve V10.0 yerinde güncellenir; V9.1 SP2'den eski (V9.1, V9.1 SP1 dahil) kurulumlarda Windows ve PCS 7 V10.0 SP2 sıfırdan kurulur, proje upgrade edilir, lisanslar kademeli upgrade paketleriyle yükseltilir ("upgrade yapılamaz" denmez) | PCS 7 Readme 4.4.1.3; [1] 4.3 | `report.DIRECT_UPDATE_RULE` |
| V9.0 SP3+ proje AS library update'siz update edilebilir | [1] dokümantasyon tablosu | rapor: version_note |
| V10.0 SP2 faceplate'leri sadece APL V9.0.x / V9.1.x ile mixed operation | [1] 9.10.4 | LIB_APL_V8 |
| Logic Matrix: upgrade without new functionality desteklenmez | [1] 9.9.4 | LIB_LOGIC_MATRIX |
| SFC system block'ları (FB245/246/300, FC240…250) elle kopyalanır, complete compile zorunlu | [1] 9.5 | LIB_SFC |
| PCS 7 Library V7.1 kullanılacaksa ES: Library V7.1 SP3 Upd4, ES+OS: Faceplates V7.1 SP3 Upd1 | [1] 8.5 | LIB_PCS7_V71, LIB_STD_LIB |
| Standard block -> APL dönüşümü yeni konfigürasyon gerektirir | [1] 9.11 | LIB_STD_LIB |
| OB_DIAG / OR_M_16 / OR_M_32 master data'dan silinmeli | [1] 4.3 | LIB_MASTERDATA_DELETE |
| OS RT PO sayısı artabilir; lisans upgrade paketleri kademeli | [1] 4.3 | OS_PO_INCREASE, LICENSES |
| CAS desteklenmiyor, arşivi PH'ye aktarılamaz, .PCK silinmeli | [1] 4.2, 9.8 | CAS_PH |
| IM_DRV block'ları update öncesi system chart'tan taşınmalı | [1] 6.1 | IM_DRV |
| PCS 7 BOX RTX update edilemez | [1] 4.1 | HW_BOX_RTX (blocking) |
| Basis TCiR sadece CPU 410-5H >= V8.2; APL TCiR ≤V9.1 SP2 -> ≥V10 sadece 410-5H | Basis Readme 5.2, APL Readme 4.4 | HW_CPU410_FW_TCIR (roadmap: "Library update yöntemi (TCiR)"); eşik **V8.1** ([1] 4.3; kullanıcı kararı 2026-12-07). Hedef sürüm yalnız V10.0 SP2 (V9.1 hedefi yok); v1.0.0 tag'i atılmıyor |
| V10.0/SP1/SP2'de interface'i değişen block listesi | APL Readme 5.x, Basis Readme 6.x | LIB_INTERFACE (data/block_changes_V10.0SP2.csv) |
| PCS 7 V8.1 = STEP 7 V5.5 SP4 + WinCC V7.3 | PCS 7 Readme V8.1 SP1, Bölüm 5 | versiyon tespiti (diğer eşlemeler confidence low) |
| OS limitleri: server / server çifti ≤ 18, OS client ≤ 40, PO: OS server 12.000, single 8.500, AS 2.600 (V9.1 ile aynı) | [7] Licenses V10.0, 7.3 | OS_LIMITS |
| Archive tag: OS başına ≤ 80.000, WinCC Archive lisansları toplanır, PH'de de OS'ta gerekir | [7] 5.5 | LIC_ARCHIVE_TAGS (teyit) |
| PDM TAG lisansı; lisanssız PDM demo ≤ 4 cihaz; PDM Routing TAG: 10 / 20 / IE-PB link 10 | [7] 5.9, 5.11 | LIC_PDM_TAGS |
| Minimum PO belleğe göre (CPU 41x-5H code x data MB, 90…1.626) | FAQ 38855207 | AS_MIN_PO_MEMORY (bellek okunamaz: teyit), `data/min_po_by_memory.csv`, `licenses.min_po_for_memory` |
| Update sonrası CPU properties: Local Data boyutu, clock (In AS = As slave, On MPI = None), OB1 PIP, OB85 | [1] 9.3.3 | HW_CPU_PROPS (teyit) |
| APL yalnız Basis Library ile; interface değişen update'te tüm library'ler birlikte | [1] 8.7 | LIB_APL_BASIS_PAIR (teyit) |
| V9.1 listesinde olup V10.0 SP2 listesinde olmayan modül | [8] Released Modules V9.1 + [2] | HW_RELEASED_DROPPED, `data/released_modules_V9.1.csv` (`released_extract --layout`) |
| Asian text / Asian OS: USB hardlock; eklenen display dillerinde İngilizce mesaj metni | [1] 4.2, 9.5.3 | OS_LANGUAGE (teyit) |
| PH/IS lisans kademesi V8.x → V9.1: tam paket yoksa aynı from_version'dan daha düşük to_version paketi | Katalog ST PCS 7 2024 (16/30, 16/19) | `licenses._step_rows` |

Veri dosyası yeniden üretimi: `python tools/extract_block_changes.py --apl <AdvLib-Readme.md> --basis <BasLib-Readme.md> -o pcs7_analyzer/data/block_changes_V10.0SP2.csv`

## Word raporu
`word.py`: gömülü `data/report_template.dotx` (kullanıcı public olduğunu belirtti; thumbnail çıkarıldı) doldurulur. Kapak (TitleTopline/Title/TitleSubline),
header "Ad | Departman | Tarih", footer "Restricted | © Siemens yıl". İçerik `build_document(full=False)`: ÖZET, PROJE ENVANTERİ,
RİSKLER, Referanslar (müşteri raporu). HTML/MD `full=True`: + teklif öncesi açık konular + ekler (çalışma raporu).
Ayarlar (ad, departman, template yolu) `%APPDATA%/pcs7_analyzer/settings.json`.

## Hedef versiyon
Program **PCS 7 V10.0 SP2'ye özel** (`cli.TARGET`). Hangi versiyondan gelinirse gelinsin hedef budur; mevcut versiyona göre
değişen kısımlar: kademeli yol (`staged_path_from`), `version_note`, APL V8/V9 kontrolü. `--target` seçeneği yok.

## Released Modules
`data/released_modules_V10.0SP2.csv` gömülü (Released Modules V10.0 SP2 List Manual, A5E52547920-AD, Markdown'dan
`released_extract.extract_rows_markdown`). FW: `V6.x` joker, FW'siz satır = her FW. Aksesuarlar (6ES7 960-1AA… H-Sync)
listede yok -> `ACCESSORIES` notu, Düşük etki.

## Envanter modu (`inventory.py`, `--inventory`, pencerede "Envanter"; ayrı PCS7Envanter.exe kaldırıldı)
**Kullanıcının 1. önceliği: mevcut durum** (hardware, yazılım versiyonları, library'ler); analiz 2. aşama. Analiz modu da
aynı açık kaynaktan envanteri üretir (`--no-inventory` kapatır). İlk sayfa "Mevcut durum" (`_current_state`): diğer
sayfalardan özet, aynı isimli projenin eski kopyaları özet dışı (en yeni dosya tarihi). Değerlendirme yok; backup'taki her şey Excel'e (`xlsx.py`, bağımlılıksız yazıcı). Symbol table backup içinden
(`read_symlist_all`), HW backup içinden ham tarama (`.s7h` + `hOmSave7/*.DBF` içindeki MLFB/FW). hOmSave7 modül ağacı (rack/slot/modül/MLFB/FW)
`parsers/hwtree.py` ile okunur (HOBJECT1 + HRELATI1 + Global/S7hMetaData.umf; .cfg export ile doğrulandı). Açık: PN IO system kodu 1316787 ve
PN device number eşlemesi; CPU parametreleri (clock / OB85 / OB1 PIP) eşlenmedi. Yeni yapı için `yapi_tanisi.txt` (sadece şema, `mask_path` ile maskeli) istenir.
- **Kompakt envanter (kullanıcı isteği, 2026-10-24):** sayfalar `SHEET_ORDER`: Mevcut durum (≤ ~30 satır, station başına tek
  HW satırı; OS satırları rol bazlı gruplu, client'lar dosya isim seti imzasıyla), Hardware (export + .s7h taraması tek tablo;
  Kaynak / Dosya sütunu yok, .s7h adedi güvenilmezse boş), Block klasörleri (Proje | AS | Block sayısı "FB 45 · FC 32 · DB 3" |
  Library'ler "APL V9.1 – 57 block tipi" | Dikkat edilecek block; klasör yolu sheet notunda), Özel bloklar (`special_category` →
  `subblk.block_category`; Siemens library listelenmez; tanınmayan author'lar notta tek satır), OS projeleri (7 sütun: OS, Rol, Yer,
  Multiproject, WinCC build, Custom picture, Son değişiklik), Projeler, Uyarılar (varsa). `Vxx.00.00.00` tek aday = "build tespit
  edilemedi" (her yerde). Boş sayfa yazılmaz. xlsx: `Sheet.widths`, not satırı üstte. Semboller ayrı `semboller.xlsx`.
- **WinCC-only / Duplicator girdisi (2026-11-16):** kökte .mcp olan girdi (klasörün kendisi WinCC projesi) desteklenir
  (`OsProjectInfo.root_name`); ES ile eşleşmeyen OS kopyası "eşleşmedi, karşılaştırma yapılmadı" (`Analysis.unmatched_os_copies`,
  tam isim eşleşmesi, tahmin yok). Duplicator dosya yapısı bilinmiyor: `probes.wincc_probe` yapı prob'u `yapi_tanisi.txt`'ye girer.

## İstasyon sayıları (tek kaynak, 2026-12-09 gerçek proje turu)
- PC station uygulamaları: `hOmSave7/ccs7pcxx` OBJTYP 17895435 'WinCC Appl.', 17895442 'WinCC Appl. Ref.', 17895449 'Process
  Historian' → UNITID `s7hss30x` 'PC' → PC station (`netpro.PcStation.apps`). `readiness.pc_station_evidence`: ES (ad ES/ENG),
  OS (WinCC Appl./Ref., ES dışı), PH. Single-user OS projesi (ProjectType=1) + server/client yok → Single adedi = OS PC sayısı.
- `readiness.analysis_station_counts` rapor 'Mevcut mimari', envanter 'İstasyon sayıları', teklif açıklaması ve lisans için
  tek kaynak; QA `CONTRA_STATION_COUNTS`. Gösterim rolü `licenses.role_label` ('single station'). "H-AS'e bağlı OS PC" satırda
  yazılmaz (kullanıcı kararı), yalnız teklif Dayanak bilgi satırında açıklamalı.
- Roller belliyse backup'ta olmayan tür = 0 (bilinmiyor değil; ister hedef farkı bununla). Client olup server yoksa server bilinmiyor.
- **Station varlığı HOBJECT1'den** (OBJLEVEL 5 / `blockmap.STATION_TYPES` + S7 program zinciri), HW okunamasa da sayılır:
  `Station.kind == "hobject"` (cpus / inventory boş, `blockmap.mapped_stations`; ad + proje ile eşlenir, çift sayılmaz). Rapor / envanter /
  index AS sayısı `an.stations`'tan; 'Released listesinde' cümlesi yalnız HW'si okunanlar için, okunamayanlar "HW okunamadı" + Hardware teyit maddesi.
- `.s7h` adı = station ID (hex); station listesinde olmayan .s7h silinmiş station kaydı, sayılmaz (`blockmap.orphan_s7h`).
- NetPro "Partner backup'ta" sütunu (eski "Aynı proje" multiproject'te hep Hayır çıkıyordu).

## HW kesin / halef (2026-12-13, genel kurallar)
- 'HW kesin N/M' (`quality.station_sure`, envanter `index_page._scan_sure`): .cfg export, doğrulanmış hwtree, VE .s7h station'ı (dosya adı ID hex aynı klasörde HOBJECT1 station kaydına eşleniyor + CPU okundu). HW'si okunamayan (`hobject`) / eşlenemeyen .s7h kesin değil.
- Halef YALNIZ kaynaklı (`mlfb_info.successors`): Released'ta aynı ürünün başka MLFB varyantı (`near_released`) veya `data/hw_successors.csv` (mlfb, successor, kaynak; kaynak zorunlu, satır uydurulmaz). Yoksa 'halef belirlenemedi'. Tek halef = teklifte MLFB'li satır (`GROUP_HW_SUCC`, kaynak Dayanak'ta); 'Halef modül' teyidi yalnız halefsizler için.
- MLFB ailesi model adı yalnız MLFB yapısından kesin çıkıyorsa eklenir (tahmin yok); CP 340/341 (6ES7 34[01]) tür = CP.

## Kullanıcı geri bildirimi (2026-12-09 turu)
- İç prosedür yolu `analyze.STAGED_PATH`: **V8.2 SP1 → V9.1 SP2 → V10.0 SP2** (8.2.4 / V9.1 yazılmaz).
- `TECHN71` (DIG_MON, RATIO_P, STATEREP …) = PCS 7 Library V7.1; `RED_IO52` = Siemens Redundant IO library (custom değil).
  Library etiketi "PCS 7 Library V7.1" (COMM eki yok). Tanınmayan author'lu şifreli block kategorisi "Şifreli, tanınmayan author".
- Envanter sayfası "Bloklar" / "Blok detayı" ("özel" kelimesi yok). H station'ın yalnız OB içeren ikinci S7 programı listelenmez
  (envanter notu; rapor etiketi sade "AS01", boş program "(boş S7 program)").
- Etiketlerde "AS01 (As01 · 00000001)" parantezi yok; AS satırında SFC = o AS'in FB300 instance sayısı (OS chart sayısı yinelenmez).
- Opsiyon tablosu `SETUP_HEADERS` = Ürün | Mevcut sürüm | Teklifte (Adet yok); tanınmayan author'lar tek satır.
- Etki: `LIB_APL_V8` Düşük (rutin library update), `BLK_CUSTOM` Yüksek (en zor kalem).
- PC uygulamaları ada göre de tanınır: 'WinCC Appl. Client (Ref.)' -> client, 'WinCC Appl. (stby)' -> standby (kodları gerçek
  projede görülmedi). Server / client yapısında Server = 'WinCC Appl.' PC'leri, Client = client PC'leri (client projesi tek olsa da);
  '…CLNTES' = ES üzerindeki client (ES sayılır). Lisans sayımı da aynı kanıtla.
- PCS 7 sürümü önceliği: Installed Software > AS library author (APL, yoksa Basis) > STEP 7 (.cfg) > WinCC (Update Collection /
  ayrı yükseltme yanıltır). Kaynaklar farklıysa açık konu; yüksek güven yalnız iki farklı kaynak türü aynı sürümü gösterirse.
  WinCC V7.4 SP1 (build 07.04.01) = PCS 7 V9.0 (`analyze.wincc_family`). `probes.version_probe`: yapi_tanisi'nde proje dosyalarındaki
  sürüm yazıları (yeni kaynak bulmak için; tam backup'ta anlamlı).
- ES_SFC (SFC system) block'ları özel değil. HW model adı: Released listesi > HW Config adı (HOBJECT1.NAME / katalog) > MLFB ailesi
  (SCALANCE X, SFP, CFU PA eklendi). Aynı MLFB'nin FW'siz + FW'li aynı adetli satırı tek satır.
- Siemens author'ları (custom değil): `BASIS60/TECHN60/CHN60/COMM60` = PCS 7 Library V6.x, `DRVPCS7` = Drive ES PCS 7 library.
- `.mcp` uzantılı Access (Jet) / SQLite dosyası (STEP 7 projesinin 'u7' klasörü) WinCC projesi değil (`discovery._NOT_WINCC_MCP`).
- Sürüm düşük güvenle de gösterilir: "PCS 7 V9.0 (AS library sürümünden; kurulu sürüm teyit listesinde)"; envanter aynı öncelikle.
  .s7h envanterinde de aynı MLFB'nin FW'siz + FW'li aynı adetli kaydı tek. OS yapısı satırı server / client PC'lerini yazar.
- `fark` alt komutu (`outdiff.py`): iki çıktı klasörü / zip'i -> `cikti_farki.md/.json` (Mevcut durum, Station, OS, Block klasörü,
  Bulgu, Teklif, QA). Analizde `--compare-to <önceki çıktı>` revizyon.md'ye ek olarak cikti_farki.md de yazar.

## Gerçek proje turu (2026-12-10: dört paket, genel kurallar)
- OS `.mdf` sayımı (`wincc_mdf.COUNT_TABLES`, üç projede teyitli tablo adları): `MCPTVARIABLEDESC` tag, `MSMsgs` alarm,
  `TXTLanguages` dil, `MCPTCONNECTION` bağlantı, `PW_USER` User Administrator (kullanıcı + grup). Yalnız canlı kayıt
  (`TableInfo.live`; ghost / silinmiş sayılmaz: client'ta slot 4800, canlı 188). Rapor "WinCC veritabanı" bölümü. RT.mdf okunmaz.
- CPU kalıbı tek yerde `hw_view._CPU`: S7-400 / S7-300 + ET 200S/pro CPU (IM151-7/8, IM154-8).
- H station (`readiness.is_h_station`): H-Sync varsa H; HW Config station tipi biliniyorsa esas ('S7-400' station'daki
  410-5H tek CPU, kullanıcı teyitli); tip yoksa CPU MLFB kuralı.
- Klasör kontrolleri (`checks._folder_stations`) yalnız kendi station'ının CPU'suna bakar (aynı projede birden çok AS).
- PC station'ın S7 programı AS değil (`Analysis.as_folders`).
- Library'den sürüm: en çok block'u olan sürüm (teyitsiz V10 kodu dahil sayılır) teyitliyse aday; library projeleri hariç
  (`analyze._top_confirmed`, envanter aynı). V10 kodlu block + sürüm V10 değil -> açık konu. Sürüm başlığı gerçek kaynağı yazar
  (`pcs7_family_source`). İki projede WinCC 7.3 yanında AdvLb100 / DRIVR100 görüldü.
- **AdvLb100 = APL V10.0, DRIVR100 = Basis Library V10.0 (kullanıcı teyitli, 2026-12-10):** sürüm olarak gösterilir, teyit maddesi
  yok. V10 library sürümü proje sürümünü yalnız WinCC / STEP 7 V10'dan eski göstermiyorsa belirler (V10 block'ları eski projeye
  kopyalanmış / kısmi geçiş olabilir -> açık konu).
- Envanter `.s7h` satırı station adıyla (`blockmap.s7h_station_name`); ağaçtan okunan station tekrar sayılmaz.

## Readiness / güven / diagnostics
- `readiness.py`: `backup_coverage` (ne var / ne yok + analize etkisi; Var / Kısmen / Yok / VERİ YOK), `quote_inputs`
  (teklif girdileri, süre/fiyat yok), `findings_rows` (güven: high -> KANIT, low -> ÇIKARIM; ÇIKARIM sarı). HTML/MD full
  raporda + Excel `Backup_Yeterlilik`, `Teklif_Girdileri`, `Bulgular`. Word (müşteri raporu) referans müşteri raporu yapısında kalır;
  full rapordaki ek tablolar numarasız (Tablo 1-6 numaralandırması bozulmasın).
- `parsers/diag.py` (DIAGNOSTICS: SQL ERRORLOG, WinCC diagnose, event log CSV, evtx listesi, segment sayısı) ->
  `analyze._analyze_diag` (sadece ERRORLOG / diagnose / evtx varsa) -> rapor "Diagnostics (server fail)" + Excel `Diagnostics`.
  WinCC diagnose formatları gerçek örnekle teyit edilmedi (keyword sınıflandırma, ÇIKARIM).
- `mlfb_info.describe`: MLFB -> model (Released Modules açıklaması = KANIT; yoksa MLFB ailesi = çıkarım; bilinmiyorsa boş).
- Block klasörü etiketi `BlockFolderInfo.label`: "Proje", "Proje · S7 program k/n", "Lib (library)" (.s7l); hex path'te.
  Library projeleri `an.as_folders`'tan hariç (AS kontrollerine girmez), `LIB_MASTERDATA_DELETE` dahil tüm klasörlere bakar
  (tam isim: OB_DIAG / OR_M_16 / OR_M_32; OB_DIAG1 / OR_M_16C silinmez).
- Manual'dan teyitli ek kurallar: proje ≥ V7.1 SP4 (`PROJ_MIN_VERSION`, 4.3), F-library ≥ V1.3 + F-@ chart silinmez (9.5.17),
  desteklenen OS / SQL 2019 / Maintenance functions (4.3), sadece WinCC 3D design (9.6.1).

## Master prompt (PROMPT_BACKUP_ANALYZER_TEK_PARCA) karşılıkları
- Gerçek proje A turu (2026-10-24): zincir 15/15 program -> block klasörü; station yoksa CPU HOBJECT1.UNITID
  (H yedek CPU); SUBBLK MC5LEN = kod boyutu -> `BLK_FC_SIZE` (64 KB); ek alt kayıt kodları 24-26/64-67/70/71 bilinen;
  `parse_subblk` çalışma başına önbellek (`clear_cache`), analiz + envanter iki kez okumaz.
- Gerçek proje B turu (2026-10-24): `.mcp`'de 'V08.00.00.00' format dizisi + gerçek build 'V07.03.20.04' -> `discovery.pick_wincc_build`
  sıfır build'li diziyi ancak tek adaysa kullanır (yoksa PCS 7 V10.x diye yanlış tespit). `.s7l` içindeki OS = role
  "library" (OS PC kopyası değil). Karışık versiyon sadece gerçek sürümlerle (ELEMENTA/ELEM_400 değil). OS-only projede
  S7RESOFF yok uyarısı verilmez. yapi_tanisi'nde block author dağılımı (eski PCS 7 Library author'larını eşlemek için).
- Üçüncü proje turu (2026-10-24): 15 .mcp'nin hepsinde sadece 'V08.00.00.00' (block'lar APL V9.1) -> 'xx.00.00' build
  PCS 7 ailesi için hiç kullanılmaz (build hücresi boş kalır, "build tespit edilemedi" yazılmaz), analiz + envanter. Word risk tablosu konu başına
  `report.WORD_MAX_FINDINGS` bulgu, kalanı "+N bulgu daha (Excel 'Bulgular')".
- Kapsam: `docs/COVERAGE.md` (her madde YAPILDI / KISMİ / YAPILAMADI + neden), kararlar `docs/DECISIONS.md`.
- `blockmap.py`: ID zinciri hrs/S7RESOFF → linkhrs.lnk (01 60 11 00 + int16) → ombstx/offline/<ID:08X>; HRELATI1 RELID 16
  (CPU→program), TOBJTYP 1314972/1315656 (CPU→station); YDBs/YLNKLIST → SYMLISTS. Gerçek projede teyit edilmedi:
  KANIT sadece HW export station adı veya symbol table çapraz kontrolüyle. `blockmap_tanisi.txt` maskeli. Bkz. docs/blockmap_findings.md.
- `unknown.py` UnknownRecorder: `an.unknown` -> unknown.log, Excel `Analiz_Edilemeyenler`, HTML Ek D. Yeni okuma hatası = `_unk()`.
- `compare.py` (`cli compare A B`, pencerede "Karşılaştır"), `parsers/diag.py` (`cli diag`), `kb.py` (`cli kb build|search`,
  `settings.find_kb`, bulgu Kaynak sütununa "Doküman: …").
- `readiness.finding_status`: BLOCKER / RİSK / BİLGİ; kontrol edilemeyen = VERİ YOK; `findings.json`.
- Kurallar YAML değil `checks.py` (DECISIONS). Yeni: PROJ_MIN_VERSION, COMM_STD; symbol kontrolleri envanterde (`symbol_stats`).
- Gerçek müşteri backup'ı geliştirmede OKUNMAZ; sadece sentetik fixture (`_dbfwriter.write_project_links` vb.).

## Paketle (`collect.py`, `--collect`)
`needed(rel, size)` içeriği okunan dosyaları seçer (+ küçük keşif dosyaları, `_discovery_needed`: s7extref/*.xml, S7PPLOMX/layout, ES_GLOB|ES_LOC ENV/DOTS* ≤256 KB, AMDBase.dbn, XDBs/*.xdb, ES_LOC GEN logları; `AMObjs/AMDBase.db` ≤ 64 MB ve `LOADREFS.LOG` / `LOADPROT.LOG` ≤ 16 MB Plant Hierarchy / chart listesi çıkarımı için alınır; UNIT/DOTS alınmaz; probe okur); diğerleri `_pcs7_manifest.csv` (rel, size, mtime .3f, included).
Zip'te manifest varsa `open_source` -> `source.PackageSource` (entries manifest'ten) -> analiz/envanter orijinalle aynı
(`tests/test_collect.py`). Analiz yeni bir dosyanın İÇERİĞİNİ okumaya başlarsa `needed`'e eklenmeli, yoksa pakette eksik kalır.

## Ek prompt: WinCC / OS / alarm / arşiv / SFC / Logic Matrix / lisans
**Düzeltmeler (uyulmalı):**
- ENG (Eng alt projesindeki OS) SRV1'in master kopyası DEĞİL; ES üzerinde çalışan ayrı, tam OS (connection'lar `ASn_ES` / `ASn_SRV`).
  ENG↔SRV1 farkı "iki OS projesi ayrışmış" (`OsDiff.kind == "os_pair"`), online değişiklik yorumu yok; "reconciliation şart" yok.
  ES projesi ↔ OS PC'den alınmış kopya (`kind == "copy"`) ayrı karşılaştırmadır.
- Client grupları dosya **isim setine** göre (boyut farkı ayrıca `size_diff`). `*_Ref*` referans (client sayılmaz), `*_StBy` standby.
- Analizi yapan PC'nin yazılımı tesis versiyonu değildir; versiyon proje dosyalarından.
- Star import yok (test ediliyor); parse hataları yutulmaz, uyarı olarak loglanır (`list_os_project_from_csv`).

**Modüller:** `parsers/wincc_export.py` (Configuration Studio export: UTF-16 bölümler, DmConnection/DmTag/DmStructtag/ALG_Alarm,
connection sınıflandırma named/tcpip/opc + ProgID->üretici, `compare_exports`: aynı AS'e giden farklı adlı named connection eş sayılır),
`parsers/wincc.py` (`sfc_visualization` SfcRtBase/ChartLst, `archive_files`), `excel_report.py` (8 sayfa), `wincc_db.py`
(DENEYSEL .mdf şema tarayıcı: kopya + attach + şema + detach; gerçek SQL Server ile test edilmedi).
**Checks:** WINCC_DIFF, OPC_3RD_PARTY, OS_CONN_REDUNDANCY, SFC_VISU, ARCHIVES; LIB_LOGIC_MATRIX "kurulu, kullanılmıyor" ayrımı
(LM_Matrix/Cause/Effect/Node instance + WinCC `(?<![A-Za-z])LM_(Matrix|Cause|Effect|Node)`; `@PG_LM_*` kanıt değil).
**Girdi:** export'lar backup içinde otomatik bulunur (`discovery.wincc_exports`) veya `--exports <klasör>`; OS'e atama dosya adındaki
OS proje adıyla. Manuel girişler `--manual <json>` (şablon `data/manuel_giris_ornek.json`) veya pencerede (PO, PC station listesi).
**Çıktı:** rapor.xlsx 8 sayfa (Ozet, AS_Envanter, HW_Moduller, Custom_Blocklar, Instance_Sayilari, OS_WinCC, ENG_SRV1_Farklar,
Acik_Konular_Kaynak); Word'e Tablo 4 WinCC yapısı; HTML'e upgrade hazırlık listesi + manuel girişler.
**Müşteriye özel regression değerleri** (tag/alarm sayıları, chart sayıları…) repoya girmez: `tests/regression/expected_local.json`.
**Açık:** .mdf doğrudan okuma (şema bilinmiyor), compile OS wizard ayarlarının (area→OS) proje dosyasındaki yeri, PO tahmini.
**PO kuralları:** AS RT PO birincil kaynak = MELDOM instance toplamı (driver FB'ler ve .s7l library hariç, projeler toplamı, `po_count.as_po_meldom`); TransferLog yalnız MELDOM yoksa (0 = çıkarılamadı, sayılmaz), fark kullanıcıya gösterilmez. OS PO = OS projesi başına `Info.LicCount`. Bir projede PCS 7 License Information ile teyit edildi (AS RT PO = OS PO = MELDOM toplamı; TransferLog 1 düşük kaldı), bir projede TransferLog ile birebir.

## Rapor kalitesi (PROMPT_EK_RAPOR_KALITESI)
- IR = `report.build_document` doküman modeli; `report_ir.py` -> `report_ir.json` (schema_version, profile, input_hash
  (rel+boyut), sections, finding_ids, stats, omitted). `Table.row_ids` = satırın Finding ID'leri. Profil: `--profile`
  teklif / musteri (Word, full=False) / muhendis (full=True), `report_ir.PROFILES`.
- Her bulgu `fid` (F-001…, checks sıralaması deterministik), aksiyon + sorumlu `checks.ACTIONS` / `action_for`;
  aksiyonsuz BLOCKER/RİSK = QA HATA. Word risk tablosu: ilk cümle, ≤ `report.WORD_CELL_WORDS` kelime; tam metin HTML + Excel.
- Word: varsayım / ÇIKARIM / "teyit edilmeli" run'ları sarı highlight (`word.is_assumption`), hücre gölgesi değil.
- `qa.py` -> `qa_report.md` (`QA_CHECKS`, yeni kontrol = fonksiyon + listeye bir satır); `cli qa <klasör>` HATA'da çıkış 1.
  Yasak çeviriler `data/glossary.json` (JSON: bağımlılık yok).
- `--compare-to <önceki klasör>` -> `revision.py` -> `revizyon.md` (anahtar check_id + scope + title).
- `cli extract-style <ref.docx>` (`docx_style.py`, sadece yapı, maskeli), `cli learn --generated --edited`
  (`learn.py`, öneri JSON; config'e kullanıcı onayı olmadan yazılmaz). Anlatı (LLM) katmanı yok.

## Ekip aracı (final, 2026-10-24)
- Akış: pencerede backup seç → "Analiz et" (analiz + envanter) → `index.html` özet sayfası (`index_page.py`, sadece çıktı
  klasöründeki dosyalardan: rapor.json, findings.json, report_ir.json, envanter_ozet.json) açılır; tüm çıktılara link.
- `roadmap.py` -> `yol_haritasi.html/.md`: P0 teklif öncesi … P5 test; her adım Finding ID + sorumlu + kaynak
  (`genel prosedür (iç)` = ÇIKARIM). Yeni adım = `_phaseN` içinde bir `_from_checks` / `_generic` satırı.
- Ekip ayarları: `pcs7_analyzer_ayarlar.json` (exe yanında / repo kökü / `PCS7_ANALYZER_TEAM_SETTINGS`), kullanıcı
  ayarları `%APPDATA%` üstüne yazar; `save()` sadece kullanıcı dosyasına.
- Doküman arşivi: `kb build --root <zip|klasör>` (zip akışla, poppler yoksa yerleşik PDF okuyucu "metin kalitesi düşük",
  devam eden build, `kb_rapor.txt`), varsayılan db `%APPDATA%/pcs7_analyzer/kb.sqlite`; `kb digest` -> `kb_ozet_NN.md`
  parçaları + `kb_ozet_index.csv` (geliştiriciye: kurallara çevrilip `checks.py`'ye eklenir). Pencerede iki buton.
- XUTILS çağrı ağacı (`parsers/xutils.py`, ÇIKARIM): custom FB'yi çağıran FC/OB raporda, Excel ve envanterde.
- Sağlamlık: `scratchpad/fuzz/stress.py` benzeri 92 bozuk varyant; `cli.UsageError` sadece kullanıcı girdisi hatası,
  diğer hatalar log.txt'ye. Word metninde XML'e uygun olmayan karakterler `word._t`'de temizlenir.

## Teklif Excel'i (`offer/`, FAZ 2, devam ediyor)
`offer/` paketi: `xlsxread` (şablon okuma), `mlfb_lookup` (katalog dosyasından MLFB arama; dosya adında 'catalog/katalog/price/fiyat' geçemez: .gitignore + test_private_guard), `rules` (`OfferInputs`, tek kaynak), `excel` (yazıcı), `eval` (yerel değerlendirme).
Çıktı `teklif_taslak.xlsx` + `teklif_dayanak.xlsx` (eski ad `fiyatlama_taslak` kullanılmaz). Kullanıcı kararları:
- Teklif Excel'ine **yeni sayfa eklenmez**; veri Proje sayfasına (Ürün Listesi B/C formülle bağlıysa) veya formülsüzse doğrudan Ürün Listesi'ne yazılır.
- Mühendislik **saatini ekip hesaplar**: Hours boş; Description'a parametreler (AS/OS sayısı, sürüm farkı, proje sınıfı, custom/SIS FB, AS RT PO · OS PO); E sütununa anketten "Ekip referansı" öneri notu.
- PO paketleri (kullanıcı kararı 2026-12-14; eski 'PO paket adedine dönüştürülmez' kuralı KALKTI): yalnız yeni lisans yazılırken (tam mod /
  hedefte yeni OS kurulumu); ihtiyaç = PO × (1 + rezerv, varsayılan %20, ayar `teklif_po_rezerv`) − pakete dahil PO (ES Single Station 250,
  OS kurulum başına 100), 100'e yukarı, 1000'lik + 100'lük paket; OS PO kurulum başına; upgrade modunda PO satırı yok (`pricing._po_rows`).
  Lisans modu `upgrade` (varsayılan) / `tam`. Diğer Maliyetler'e yalnız teyitsiz add-on lisansı satırı.
- v11 şablon düzeni (Teknik Açıklamalar F = Kapsam Dışı; Riskler sayfasında yüzde yazılmaz). Fiyat yok, halef tahmini yok (yalnız kaynaklı halef: bkz. "HW kesin / halef"), FAT/SAT yok.
- Rapor hizalaması: lisans bölümü = teklif Ürün listesi satırları (`OfferInputs`), envanter Mevcut durum'a istasyon sayıları satırı, tek opsiyon/add-on tablosu.
- Ekip anketi kuralları: `COMM_HIDDEN`, `PROJ_STANDARD` (`an.project_class`), `data/required_setups.json` (Excel `Setup_Addon`); Safety Matrix yalnız Installed Software'den; Drive ES block kalıbı yok.
- Doküman sayfa referansı: `docrefs.py` + `data/doc_pages.json`; kaynakta "s. NN" serbest.

## Müşteri isterleri formu (`isterler.py`)
- Standart Excel formu program içinden üretilir (`isterler-formu -o`, pencerede "Boş ister formu oluştur"; repoya .xlsx girmez). `FIELDS` tek tanım; fiyat / FAT / SAT / eğitim alanı yok. `--isterler <form>` (analiz + `teklif`), pencerede "Müşteri isterleri…" (yalnız oturum, ayara kaydedilmez); kullanılan form çıktıya `musteri_isterleri_kullanilan.xlsx` kopyalanır.
- İlke: araç yalnız bildiğine (backup + katalog) göre karar verir, varsayılan = mevcut sistem aynen upgrade. Hedef konfigürasyon (`os_mimarisi = değişecek` + `hedef_*`), yeni opsiyon, PC yenileme YALNIZ formdan; cevap boşsa çıktı formsuzla aynı (test). Değişecekse: upgrade paketi `min(mevcut, hedef)`, artan istasyon tam lisans; Dayanak'ta "mevcut (backup) → hedef (ister)".
- Form 'Mevcut lisanslar' sayfası `--manual` JSON'unun yerine geçer (JSON dolu değerleri ezer). Cevaplanan konular teyitten düşer (`isterler.ANSWERED_DROPS`); ister ↔ backup farkları bulgu değil "Teyit edilecek noktalar" maddesi (`isterler.diff_items`, konu "İster farkı: …"). `an.isterler` düz attribute (rapor.json'a girmez).

## Belirsizlik dili
Kullanıcı çıktısında (rapor, Excel, HTML, Word) "KANIT / ÇIKARIM / heuristic / belirsiz" etiketi ve belirsizlik dili yok:
doğrulanmış bulgular ana tabloda, diğerleri sonda "Teyit edilecek noktalar" bölümünde. HANDOFF kural 5'teki KANIT / ÇIKARIM
ayrımı **dahili model** olarak kalır (`Confidence`, `confidence: low`); sadece kullanıcıya gösterilmez.

## Teyit listesi / gerçek proje turu (2026-12-10, genel kurallar)
- `confirm.consolidate` (rapor `confirm_items`, envanter `Inventory.confirm_view`, teklif Teyit sayfası aynı kaynak): aynı konunun maddeleri
  tek madde (`_CONCEPTS`: kurulu yazılım / lisans / sürüm, kısmi V10 geçişi, hardware, author'lar, halef …; AS listesi sonda),
  aksiyon sahibine göre gruplu (Müşteri / Siemens / Ekip; rapor Para + Bullets, Excel / envanter 'Sorumlu' sütunu). Birleştirme bilgiyi atmaz;
  'Açık konu' / 'Uyarı' konu adıyla birleşmez. Library OS (role == library) rol sorusu değildir. Yeni teyit türü = `_CONCEPTS`'e bir satır.
- 'Released Modules'ta bulunamadı' kalemleri türüne göre (`mlfb_info.hw_class`: CPU / CP / IM / I/O / saha cihazı arayüzü (CFU) / ağ):
  yalnız AS dışı türler (saha arayüzü, ağ) bulunamadıysa etki Düşük (`checks` `AS_SIDE_CLASSES`, kullanıcı kararı 2026-12-13);
  listede aynı ürünün başka MLFB varyantı varsa yazılır.
- Tutarlılık: library (.s7l) projesi OS migration hacmine, envanter 'Custom FB' toplamına ve WinCC build sayımına girmez (ayrı yazılır);
  envanter tanınmayan author kümesi = rapor (şifreli block dahil); PC station listesi backup'ta (NetPro) varsa 'eksik' yazılmaz.

## Denetim 2026-12-13 (genel kurallar)
- NetPro'da Local ID'li bağlantı var ama partner adı (modül / station / proje) yoksa `comm_params.ST_PARTNER_UNKNOWN`: COMM_ID_CONFLICT
  (Yüksek) kurulmaz, COMM_PEER_UNREAD teyit maddesi. Boş değer metne '?' olarak girmez; QA `PLACEHOLDER` tek başına '?' yakalar.
- 'Tüm modüller … Released Modules listesinde' cümlesi HW_F_EXPORT_MISSING varsa yazılmaz: "HW'de görünen modüllerin tümü …; F-I/O
  modülleri HW export'ta görünmüyor, bu kontrole girmedi" (`report._released_all_ok`).
- Proje sınıfı nedeni: `b.protected` = Siemens dışı şifreli block (integratör dahil) -> "know-how protected, Siemens dışı author'lu block".
- SUBBLK.DBT yoksa BLK_CUSTOM '[N inst.]' yazmaz. Kesik SUBBLK.DBF (header kayıt sayısı dosyaya sığmıyor) -> `truncated_records`,
  uyarı + unknown.log; BLK_UNUSED o klasörde susar (eksik instance DB 'yok' sayılmaz).
- HW_RELEASED_DROPPED (V9.1'de var, V10.0 SP2'de yok) HW_RELEASED ile aynı etki kuralını kullanır: yalnız saha arayüzü / ağ düştüyse Düşük.
- QA `CONTRA_AS_TOTAL`: toplam AS sayısı rapor 'Mevcut mimari' ↔ index.html ↔ teklif Mühendislik ('2 AS', H'siz satır dahil) aynı.
- Teklif doldurma: şablonun TÜM sayfalarındaki formüller (sayı + metin) doldurma sonrası aynı (`test_fill_keeps_every_formula_in_workbook`).
- Karar bekleyen (kod değişmedi): 'SIS FB' tanımı (F-System'li AS'in tüm custom FB'leri mi), DRIVER71 = Basis V7.1 mi PCS 7 Library
  V7.1 mi, kaynaklı halefin (ör. saha arayüzü) ürün listesine adetli girmesi, ES'in NetPro'da PC station'ı yokken ES 1 sayılması.

## FAZ 2 teklif kuralları (2026-12-14, senaryo turu; kullanıcı kararları)
- SIS FB = yalnız F-System kategorili custom FB (`pricing.fb_sets`). 'Custom FB' = yalnız integratör (Custom) + 'Şifreli, tanınmayan author';
  header'sız ve tanınmayan-author'lu FB'ler custom FB sayısına girmez (kullanıcı kararı 2026-12-14). Mühendislik satırları ve block listesi aynı
  kümeden sayılır (SIS + custom çakışmaz).
- Halef: saha arayüzü (CFU PA vb.) / ağ bileşeni halefi Ürün listesine girmez; Dayanak 'Halef (<tür>): MLFB' + teyit ('ekip seçer').
  AS-yan donanım (CPU / CP / IM / I/O) halefi MLFB'li satır kalır.
- Upgrade modunda redundant OS server çifti = 2 OS Server upgrade paketi, ayrı Server Redundancy satırı yok (Dayanak bilgi + teyit);
  tam modda Redundancy var. PH PC station'ı varsa PH/IS upgrade paketi (tam modda PH Basic). Web Server Basic adedi 1 (client paketlerini
  ekip seçer). Tam modda SFC Visualization adedi yazılmaz (teyit). İster formu `es_lisans_tipi` (ES Single Station / AS/OS Engineering);
  boş cevap = formsuz çıktı.
- Ölçüm: `tools/teklif_degerlendir.py --set` (gerçek çiftler, yerel) + `tools/teklif_senaryo.py` (14 sentetik şekil, repoda). Senaryo
  harness'i kuralların kendi şartnamesiyle tutarlılığını ölçer; gerçek doğruluk ölçüsü yalnız gerçek çiftlerdir (`eslesme.csv` isteğe bağlı
  `isterler` sütunu). 'Yalnız upgrade' çifti gerilememeli (upgrade paketleri birebir, fazla 0).

- `_SC` author / family kodlu block'lar (MOT_SC, VAL_SC, MEAS_SC …) = Siemens kaynaklı Standard Chemistry library'si, ama Basis / APL / Industry Library gibi genel standart değil, projeye özel (kullanıcı kararı K-2, 2026-12-16): müşteri / entegratör kodu sayılmaz, özel blok olarak listelenir / sayılır (`block_category` aynı), dahili köken `ORIGIN_SIEMENS_SPECIAL`; upgrade'de kaynağı / uyumluluğu ayrıca doğrulanır.
  Gerçek teklifteki 'C-LIBRARY UPGRADE' kalemi bu library'ye ait olabilir (hangi ürün olduğu bilinmiyor; ürün adı uydurulmaz).
  Siemens author / library kodlarının tam resmi listesi elde yok: tanıma `subblk.classify_author` kalıpları + `data/known_integrators.json`;
  dokümanlarda (APL / Basis Readme, katalog) ürün adları var, author kodu yok.

## Uçtan uca mock müşteri (2026-12-14)
- `tests/mock_customer.py` (Spec / AsSpec / OsSpec -> gerçek STEP 7 V5 yapısı + GroundTruth, `check_outputs`), 18 senaryo
  (`docs/MOCK_SENARYOLAR.md`); `tests/test_e2e_mock_customer.py`: paket = orijinal (`fark`), QA 0 hata, ground truth; `tools/mock_musteri.py`.
- Genel kurallar (bu tur): HW Config export station tipi 'STATION S7400 / S7400H / S7300' (`readiness.station_type_token`);
  .cfg station'ın projesi adla bulunamazsa HOBJECT1 station listesinden (tek eşleşme); blockmap CPU-station bağında station
  listesindeki TUNITID önce; `analyze._project_dir` = proje klasörü; custom / SIS FB tekilliği (tür, numara, header adı);
  symbol table F_ adı yalnız header'sız block'u F-System'e taşır; collect: wincproj dışı WinCC projesi (.mcp klasörü) içeriği pakete;
  rolü belirsiz OS envanterde de client (rapor ile aynı); ES PC station'ı OS projesi yokken de ES sayılır.

## Sürümleme
SemVer; tek kaynak `pcs7_analyzer/__init__.py` `__version__` (pyproject senkron). Her sürümde `CHANGELOG.md` (Keep a Changelog)
ilk başlığı aynı sürüm olmalı (`tests/test_version.py`). Release: `v<sürüm>` tag'i -> `windows.yml` `PCS7Analyzer-<sürüm>.exe` yayınlar.

## Çalışma şekli (ana oturum = yönetici)
- Ana oturum planlar ve dağıtır; kodun büyük kısmını agent'lar yazar (`.claude/agents/`): `pcs7-architect` (opus, plan),
  `pcs7-developer` / `pcs7-quick` (kod), `pcs7-explorer` (haiku, salt-okur arama), `pcs7-reviewer` (doğrulama),
  `pcs7-organizer` (açık iş takibi).
- Plan ve durum dosyada tutulur, sohbette değil: `docs/ROADMAP_v1.md`, `docs/ACIK_ISLER.md`, `docs/DECISIONS.md`.
- Paralel iş: her agent'a **dosya sahipliği** yaz (sahip olduğu / dokunmayacağı dosyalar); iki agent aynı dosyayı düzenlemez.
- Her kod değişikliğinden sonra `pcs7-reviewer`: tam test, demo QA, gerçek çıktıda yasak kalıp ve sızıntı taraması.
- Bitiş adımı: commit → push → CI yeşil → exe'yi `D:\Claude_Terminal\PCS7Analyzer_exe` klasörüne kopyala → `docs/ACIK_ISLER.md` güncelle.
- Agent'lar dosyayı yalnız Edit/Write ile değiştirir; kod tarama hook'u reddederse atlatılmaz, kullanıcıya bildirilir.
