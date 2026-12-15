# OS (WinCC) tarafı: backup'ta ne var, ne okunabiliyor (2026-12-15)

Kapsam: kullanıcının "envanterde OS tarafı zayıf" isteği için **araştırma + okuyucu**. Envantere / rapora bağlama bu turda YOK.
Okuyucu: `pcs7_analyzer/parsers/os_detail.py` (`os_detail(src, os_project) -> OsDetail`), test: `tests/test_os_detail.py`
(tamamen uydurma OLE / .mdf fixture). Kaynak: 9 gerçek paket (burada **P1..P9**, maskeli), yalnız salt-okur; aşağıda sadece
sayı ve Siemens şema adı var (picture / tag / PC / proje adı yok).

## Önemli kısıt: paketlerde PDL içeriği yok
`--collect` paketi GraCS'ten yalnız ilk 3 custom PDL'nin ilk 256 KB'ını alır; diğer PDL'ler manifest satırıdır. Bu yüzden
gerçek paketlerde PDL içeriğine dayalı her şey (çözünürlük, gömülü action, kaydeden sürüm) **örnek** düzeyindedir
(status PARTIAL / C). Tam backup klasöründe / zip'inde okuyucu tüm custom PDL'leri okur (PDL başına ≤ 4 MB, OS başına
≤ 256 MB bütçe, küçükten büyüğe). Gerçek custom PDL boyutları: medyan < 1 MB, en büyük ~65 MB (bütçe dışı kalan sayılır).

## Madde madde durum

| # | Bilgi | Nerede | Okunuyor mu | Durum / sınıf |
|---|---|---|---|---|
| 1 | PDL sayıları (toplam / sistem `@@` / faceplate `@PG_` / typicals / custom) ve boyutları | `GraCS/*.pdl` dosya listesi | Evet (liste yeter) | FOUND |
| 2a | Picture boyutu (genişlik x yükseklik) | PDL (OLE) `Contents` akışı başı: GUID + `FF FE FF` + uzunluk + UTF-16 ad + 2 x int32 0 + **int32 genişlik + int32 yükseklik** | Evet, PDL içeriği varsa | Pakette PARTIAL (C); tam backup FOUND |
| 2b | Monitör / ekran düzeni (OS Project Editor) | `SSM/Ssm.cfg` (9-175 KB), `SSM/Projecteditor.txt` (1-3 MB) | Hayır: pakete girmiyor, biçim görülmedi | NOT_PARSABLE (B) |
| 2c | Startup picture, runtime pencere ayarı | .mdf'te yeri bulunamadı (MCPTMACHINE yalnız bilgisayar adı taşıyor) | Hayır | NOT_PARSABLE (B) |
| 3 | Bağlantılar (named / TCP/IP / Industrial Ethernet / OPC / S7-1200-1500 / System Info) | ana `.mdf` `MCPTCONNECTION` + `MCPTCHANNELUNIT` | Evet | FOUND; çözülemeyen kanal varsa PARTIAL (C) |
| 4a | Proje dilleri + varsayılan dil | `.mdf` `TXTLanguages` (LCID @0), `CC_Prj_Options` `HMIProject.DefaultLanguage` | Evet | FOUND |
| 4b | Alarm metin dilleri | `<os>Alg.mdf` `AlgCSData<KOD>` (`wincc_alg.read_alg`) | Evet (dosya varsa) | FOUND |
| 4c | Picture metin dilleri | PDL `Contents` içi | Hayır | NOT_PARSABLE (B) |
| 5a | Script dosyaları: C action (`<PC>/Pas/*.pas`), proje fonksiyonu (`Library/*.fct`), VBS modül / action | dosya listesi | Evet | FOUND |
| 5b | Standart / custom ayrımı | 8/8 pakette görülen standart adlar: Pas `autoload, checkifopen, checklevel, dojobasync, langchg`; Library `ap_pbib.h, apdefap.h` | Evet (ad listesi) | FOUND (listede olmayan = custom) |
| 5c | PDL içi gömülü action | PDL OLE akışları: `AP_INPROC_PCODE` > 4 bayt = C action; `Events` / `Scripting` > 0 = VBS | Akış boyutundan (ÇIKARIM) | Pakette PARTIAL (C): **sayı yazılmaz, "doğrulanamadı (n/m)"**; tam backup FOUND |
| 6a | OS time synchronization | `.mdf` `TimeSyncGeneral` (anahtar/değer: Deactivated, 3rdPartySync, UsesTimeReceivingUtility, ErrorInterval), `TimeSyncDevices` (erişim noktası türü IE / LAN) | Evet | FOUND; tablo yoksa PARTIAL (C) "editör kaydedilmemiş olabilir" |
| 6b | AS tarafı saat (CPU NTP / CP time-of-day) | HW parametre memo'ları | Hayır (CPU parametreleri eşlenmedi) | NOT_PARSABLE (B) |
| 7 | Picture tree ↔ Plant Hierarchy | `.mdf` `TM_Hierarchie` (seq, nesne, ebeveyn + PDL adı) ↔ `AMObjs/AMDBase.db` picture nesneleri | Evet, sayı karşılaştırması | FOUND (PH yoksa C) |
| 8a | Faceplate PDL'leri | `@PG_*` adları | Evet; sınıf yalnız kesin önekten (APL `@PG_APL_`, F `@PG_SWC_MOS`/`@PG_F_`, LM `@PG_LM_`, SFC `@PG_@SFC`) | FOUND; diğerleri "other" + block tipi önek listesi |
| 8b | Block icon migration | `WScripts/PCS7BlockIconMigration.cfg` varlığı | Evet (varlık) | PARTIAL (C) |
| 9 | Alarm Logging / Tag Logging / arşiv / rapor | `.mdf` `MSClass`, `MSType`, `MSMsgGroup`, `MSBlock`, `MSMsgs`; `PDE#ARCHIVES`, `PDE#TIMES`; `UA#Archive`; `PRT#JOBS`; `<os>Tlg.mdf` `Archive` (archive tag) | Evet (satır sayısı) | FOUND |
| 10a | User Administrator | `.mdf` `PW_USER` (kullanıcı + grup), `PW_AREA`, `PW_PERM` | Evet (sayı; şifre okunmaz) | FOUND |
| 10b | Lifebeat | `.mdf` `LBM_INFO` (1 kayıt) | Varlık; izlenen cihaz listesi çözülmedi | PARTIAL (C) |
| 10c | Web Navigator / OPC UA / OPC DA / Redundancy | `WebNavigator/ProjectData.xml`, `OPC/UAServer/OpcUaServerWinCC.xml`, `OPC/DataAccess/SOPCSRVR.ini`, `Redundancy/Data.CS` | Varlık | PARTIAL (C); **OpcUaServerWinCC.xml her projede var (kullanım kanıtı değil)** |
| 10d | Runtime başlangıç listesi | `.mdf` `MCPTSTARTUNIT` (exe adları) | Evet (liste); etkin bayrağı ÇIKARIM, kullanılmadı | FOUND |
| — | PDL'yi son kaydeden WinCC sürümü | PDL `SummaryInformation` prop 6 "Saved with Version: …" satırları | Evet (PDL içeriği varsa) | Pakette örnek |

## Biçim notları (yeni)
- **PDL = OLE compound file.** Görülen akışlar: `Contents`, `\x05SummaryInformation` (prop 2 'WinCC-Graphics-Document',
  prop 6 sürüm geçmişi, prop 17 thumbnail), `DynamicsStream`, `AP_INPROC_ADMIN/PCODE/SCODE`, `Events` (yalnız VBS'li
  picture'larda), `Scripting` (nadir), `FaceplateSummary` (12 B), `XrefSummary`, `APBlobStreamV2`, VBA proje akışları
  (`_VBA_PROJECT`, `dir`, `ThisDocument` 997 B sabit).
- Boş action değerleri: `AP_INPROC_ADMIN` 12 B, `PCODE` 4 B, `SCODE` 4 B, `DynamicsStream` 4 B.
- **Dosya geneli metin taraması yanıltır:** OLE'nin boş sektörlerinde silinmiş eski kod kalıyor (bir örnekte akışlarda
  hiç kod yokken dosyada 125 'Dim / End Sub' izi). Okuyucu yalnız akış dizinini kullanır.
- 256 KB kesik PDL'de dizin sektörü bazen dosyanın sonundadır (1/27 örnekte dizin yok; 4/27'de dizin kısmi): o PDL "unknown".
- Picture boyutları (örnek, maskeli): 1920x847 (5 paket), 1680x839 (1), 1280x825 (1). Bunlar **picture boyutu**dur
  (OS Project Editor'ün çalışma alanı), monitör çözünürlüğü değil; monitör = genişlik ile tutarlı (1920 / 1680 / 1280).
- PCS 7 OS'te picture tree pictures = PH'deki OS picture nesneleri: P2'de `TM_Hierarchie` 32 picture = OS projesi
  AMDBase.db 32 picture bağlantısı (birebir). PH **düğüm adı** ile picture adı eşleşmesi 0/73 (adlar farklı tutuluyor) →
  ad bazlı oran ölçüt değil; ölçüt sayı + "custom picture'ın ne kadarı ağaçta". "PH'ye uyulmuş" hükmü verilmez.
- `TM_Hierarchie` yalnız server / single projelerinde var (client'ta yok).
- `MCPTCONNECTION` sütun sayısı sürüme göre 11 / 12 / 13 / 14: okuyucu tabloyu adıyla okur (sütun sayısından bağımsız).
  Mevcut `wincc_conn.parse_mdf` 12 / 14 dışını görmüyor (13 sütunlu projede bağlantı 0 çıkıyor) — bkz. öneriler.
- Kanal birimi adları: `Named Connections`, `TCP/IP`, `Industrial Ethernet`, `OPC Groups (OPCHN Unit #1)`, `OMS+`
  (S7-1200/1500 kanalı), `System Info`, `Internal Tag` (sayılmaz).

## Gerçek paketlerde ölçüm (maskeli; OS1..n paket içi sıra)
| Paket | OS | PDL top / custom | Boyut (örnek) | Gömülü action | Bağlantı | Diller | Time sync | Picture tree | Archive tag |
|---|---|---|---|---|---|---|---|---|---|
| P1 | 1 | 3 / 3 (kısmi zip) | 1920x847: 1 | doğrulanamadı (2/3) | named 3, tcpip 1 | 5 | IE 1 | 89 (2 GraCS'te: kısmi zip) | 2625 |
| P2 | 1 | 1480 / 47 | 1920x847: 1 | doğrulanamadı (2/47) | named 1 | 6 | IE 1 | 32, custom 32/47, PH 32 | 518 |
| P3 | 1 | 1513 / 86 | 1920x847: 2 | doğrulanamadı (1/86) | opc 11, named 2, S7-1500 7 | 5 | IE 1 | 81, custom 81/86 | — |
| P3 | 2 | 1420 / 0 | — | — | 0 | 5 | LAN 1 | yok (client) | — |
| P4 | 2 | 709 / 171 | 1280x825: 1 | doğrulanamadı (3/171) | named 3, system info 1 | 5 | LAN 1 | 39, custom 39/171 | — |
| P5 | 1 | 1178 / 111 | 1680x839: 2 | doğrulanamadı (1/111) | named 1, tcpip 1, S7-1500 1 | 6 | tablo yok | 15, custom 15/111 | 178 |
| P6 | 2 | 676 / 17 | 1920x847: 1 | doğrulanamadı (1/17) | opc 2, named 1 | 5 | tablo yok | 13, custom 13/17 | — |
| P7 | 1 | 582 / 13 | — | 1/3 incelendi | tcpip 1 | 5 | tablo yok | 13, custom 13/13 | 52 |

Süre: OS başına 0,1-2 s (paket); en büyük ana .mdf 367 MB.

## Okuyucu API'si
```python
from pcs7_analyzer.parsers.os_detail import os_detail
det = os_detail(src, os_project)          # os_project: OsProjectInfo veya OS klasörünün göreli yolu
det.pdl, det.resolution, det.embedded, det.scripts, det.connections, det.languages, det.default_language,
det.alarm_languages, det.time_sync, det.picture_tree, det.faceplates, det.alarm, det.archive, det.users,
det.options, det.startup_apps, det.saved_with
det.status["<alan>"]  -> FieldStatus(status FOUND|PARTIAL|NOT_PARSABLE|NOT_IN_BACKUP, reason_class A-J, note)
det.summary_rows()    -> [(Konu, Değer, Durum)]   # envanter için hazır, ad içermez
```
Parametreler: `ph` (PlantHierarchy; verilmezse ES projesindeki `AMObjs/AMDBase.db` okunur), `pdl_head`, `pdl_budget`, `max_mdf`.
Hata yalıtımı: PDL / script / opsiyon / .mdf / PH bölümleri ayrı; hata `det.notes`'a ("mdf: okunamadı (Tür)").

## Envantere önerilen düzen (bağlama ayrı iş)
- "OS projeleri" sayfasına sütun: `Custom picture`, `Picture boyutu` (en sık), `Diller` (sayı), `Bağlantı` (named / TCP/IP / OPC
  sayıları), `Time sync` (aktif IE / LAN, yok), `Picture tree` (n, custom k/m), `Custom script` (C action + fct + VBS toplamı).
- Yeni sayfa "OS detayı" (OS başına satır blokları, `summary_rows()`): Konu | Değer | Durum. Durum sütununda yalnız
  FOUND dışı satırlar kısa notla ("pakette PDL içeriği yok" vb.); KANIT / ÇIKARIM etiketi gösterilmez (CLAUDE.md
  "Belirsizlik dili"): FOUND olmayanlar "Teyit edilecek noktalar"a.
- `faceplates["types"]` ↔ custom FB header adları kesişimi = custom faceplate (bağlamada yapılabilir, kesin eşleşme).

## Kalan eksikler / öneriler
1. **Paketle (`collect.needed`)** şunları almıyor; eklenirse okuma genişler: `SSM/Ssm.cfg` (≤ 256 KB, ekran düzeni),
   `WScripts/PCS7BlockIconMigration.cfg`, `WebNavigator/ProjectData.xml`, `PASS/UserAdmin.ini` (küçük). PDL'ler için
   tamamı yerine **ilk 64 KB + dizin** yeterli değil (dizin / Contents dosya sonunda olabilir): ya tüm custom PDL'ler
   (P2'de 112 MB, P4'te 391 MB) ya da paketlemede ayrıştırılmış özet (`pdl_info` sonucu) manifest'e yazılmalı (öneri: ikincisi).
2. `wincc_conn.parse_mdf` 11 / 13 sütunlu `MCPTCONNECTION`'ı atlıyor (P2, P3 bağlantıları 0). Öneri: `os_detail._connections`
   (tablo adıyla) analizde de kullanılsın; mevcut davranış değişeceği için ayrı paket + test.
3. `Ssm.cfg` biçimi: kullanıcıdan bir örneğin yalnız şeması (anahtar adları) veya `yapi_tanisi` prob'u.
4. Startup picture / runtime pencere ayarı: Computer Properties > Graphics Runtime ekran görüntüsü (kullanıcıdan, I).
5. Time sync master / slave modu (`TimeSyncDevices` int @4: 1 / 2) eşlenmedi: WinCC 'Time Synchronization' ekran görüntüsü.
6. AS saat senkronizasyonu (CPU / CP time-of-day, NTP): HW parametre memo'ları eşlenmedi (B).
7. Lifebeat izlenen cihaz listesi: `LBM_INFO` sabit alanları (6 + 8 kimlik) çözülmedi; Lifebeat Monitoring ekran görüntüsü.
8. Picture metin dilleri ve PDL içi tag / faceplate referansı (`XrefSummary`, `.mdf` `XrefReference` 440k satır) bu turda yok.
