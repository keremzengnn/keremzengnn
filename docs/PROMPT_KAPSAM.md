# Siemens iç AI promptu ↔ araç kapsamı (PROMPT_KAPSAM)

Tarih: 2026-12-15 · HEAD `3cb2618` üzerinde salt-okur tarama (kod değişmedi). Kaynak: kullanıcının verdiği "PCS 7 migration /
upgrade analiz mühendisi" promptu (75 bölüm + 0A–0AT backup forensic locator), hedef PCS 7 V10.0 SP2. Müşteri verisi yok.
İlgili: `docs/COVERAGE.md` (master prompt matrisi), `docs/ACIK_ISLER.md`, `docs/DECISIONS.md`.

**Durum:** YAPILDI / KISMEN / YOK. **Backup'ta okunabilir mi:** EVET / KISMEN / HAYIR + neden sınıfı.
**Neden sınıfları (prompt):** A beklenen ama bulunamadı · B bulundu, parser anlamıyor · C kısmen çıkarıldı · D normalde proje
backup'ında saklanmaz · E online PLC gerekir · F OS server (çalışan PC) gerekir · G ES yazılım envanteri gerekir · H ALM gerekir ·
I müşteri dokümanı gerekir · J 3. parti üretici verisi gerekir.
**Öncelik** = upgrade teklif doğruluğuna etki. **İş:** S (≤ 1 gün) / M (2–4 gün) / L (≥ 1 hafta veya gerçek veri bekler).

## 1. Bölüm bölüm karşılaştırma (0–75)

| # | Prompt ne istiyor | Durum | Nerede | Eksik | Backup'ta? | Dış girdi | Önc. | İş |
|---|---|---|---|---|---|---|---|---|
| 0 | Backup forensics, FOUND / PARTIAL / MISSING / NOT PARSABLE | KISMEN | `readiness.backup_coverage` (Var / Kısmen / Yok / VERİ YOK), `discovery.markers`, `unknown.py`, `quality.py`, `probes.py` | Alt sistem bazında "bulundu ≠ parse edildi" ayrımı yok; neden sınıfı yok; CFC / NetPro / PH / PC station satırı yok (bkz. §2) | EVET | - | Yüksek | M |
| 1 | PCS 7 sürümü, çoklu gösterge, çelişki | YAPILDI | `analyze._versions`, `pcs7_family_source`, öncelik Installed SW > library > STEP 7 > WinCC; çelişki açık konu | Step7Bas.ver / S7NONFGX.tab sürüm alanı yok (COVERAGE #6) | KISMEN (G) | Installed Software export | Orta | S |
| 2 | Multiproject / proje yapısı, orphan, boş S7 program, çift proje | YAPILDI | `discovery`, envanter 'Projeler', aynı .s7p en yeni mtime, `blockmap.orphan_s7h`, "(boş S7 program)" | Multiproject'e bağlı olmayan .s7p için ayrı "orphan proje" etiketi yok | EVET | - | Düşük | S |
| 3 | AS envanteri (CPU, FW, H / F, CP, rack, PS, I/O) | YAPILDI | `parsers/hwtree.py`, `hwconfig.py`, `hw_view.py`, envanter 'Hardware', rapor Tablo 'AS envanteri' | CPU arayüz submodule'leri (X5 / X8, portlar) okunmuyor | KISMEN (B) | .cfg + backup çifti | Orta | M |
| 4 | Released Modules: SUPPORTED / RESTRICTIONS / DISCONTINUED / NOT LISTED / NOT SUPPORTED / FW UNKNOWN / MANUAL | KISMEN | `released_modules.MatchStatus` (listede / listede, FW listede yok / bulunamadı), HW_RELEASED, HW_RELEASED_DROPPED, HW_DISCONTINUED, `ACCESSORIES` | **FW okunamayan modül 'listede' sayılıyor** (`match(fw="")` -> LISTED, bkz. §5-a); RESTRICTIONS (not sütunu) ayrı durum değil | EVET + I (SIOS Excel) | - | Yüksek | S |
| 5 | CPU özel: FW, bellek, local data, bağlantı sayısı, TCiR, complete download | KISMEN | HW_CPU410_FW_TCIR, HW_CPU_PRE_0499, HW_CPU_EXT_DRIVER_FW, HW_CPU_INT_PN, HW_CPU_PROPS (teyit), AS_MIN_PO_MEMORY (teyit) | CPU parametreleri (bellek, local data ayarı, clock, OB85, bağlantı kaynağı) eşlenmedi (ACIK #3) | KISMEN (B) | .cfg + aynı backup çifti | Orta | M |
| 6 | CPU_RT / local data / bellek | KISMEN | `subblk` LOCDATALEN (rapor "Local data"), HW_CPU_RT_SFC78, BLK_FC_SIZE (MC5LEN) | Priority class toplamı, CPU'daki local data ayarı VERİ YOK | KISMEN (B, E) | HW Config / online CPU | Orta | M |
| 7 | Block envanteri (tip, boyut, local data, know-how, kaynak, instance) | YAPILDI | `parsers/subblk.py`, envanter 'Block klasörleri' / 'Bloklar', BLK_KNOW_HOW, BLK_FC_SIZE | Kaynak var mı yalnız klasör düzeyinde (block bazında yok) | EVET | - | Düşük | S |
| 8 | Custom block: author, kaynak, know-how, CFC kullanımı | KISMEN | BLK_CUSTOM, `subblk.block_category`, `known_integrators.json`, `parsers/xutils.py` (çağıran FC/OB), `pricing.fb_sets` | Block bazında source eşleşmesi (s7asrcom adı ↔ FB); CFC içinde kullanan chart (DOTS kapalı) | KISMEN (B) | Custom source'lar (müşteri) | Yüksek | M |
| 9 | Library analizi (APL, Basis, V7.1, ELEMENTA, SFC, Red IO, Industry, Drive ES, Modbus, F, müşteri lib), karışık sürüm | YAPILDI | `subblk.classify_author`, LIB_MIXED_VERSIONS, envanter 'Bloklar' | Drive ES kalıbı yok, Industry Library sürümü, resmi author kodu listesi yok | KISMEN (I) | Drive ES örnek author | Orta | S |
| 10 | Interface değişiklikleri (Update Block Types / Compile / Download / TCiR) | YAPILDI | LIB_INTERFACE + `data/block_changes_V10.0SP2.csv` | Download etkisi ile bağlanmıyor (bkz. #63) | EVET | - | Orta | S |
| 11 | Legacy PCS 7 Library (BASIS71 CHN71 COMM71 TECHN71 DRIVER71) | YAPILDI | LIB_PCS7_V71, LIB_LEGACY_AUTHOR, LIB_STD_LIB | DRIVER71 sınıfı karar bekliyor (CLAUDE.md "Karar bekleyen") | EVET | Kullanıcı kararı | Orta | S |
| 12 | APL migrasyonu, faceplate mixed operation | YAPILDI | LIB_APL_V8, LIB_APL_MULTI_AS, LIB_APL_BASIS_PAIR | - | EVET | - | - | - |
| 13 | Channel / driver block'ları (MOD_*, RACK, SUBNET, PS, OB_DIAG, OR_M_*) | KISMEN | LIB_MASTERDATA_DELETE, IM_DRV, BLK_PA_CPU_MANUAL, driver instance sayıları | Driver generator / complete compile etkisi AS başına özet yok | EVET | - | Düşük | S |
| 14 | Master data library (obsolete, silinecek) | KISMEN | `.s7l` keşfi, LIB_MASTERDATA_DELETE (tüm klasörler) | Master data ↔ her AS offline block klasörü tip / sürüm karşılaştırması yok | EVET | - | Orta | M |
| 15 | SFC (FB245/246/300, FC240–250, SFC Visualization) | YAPILDI | LIB_SFC, LIB_RESERVED_NUMBERS, SFC_VISU, FB300 instance, SfcRtBase/ChartLst | "SFC yok" metni kapsamsız (bkz. §5-b) | EVET | - | Orta | S |
| 16 | CFC (chart sayısı, custom / driver block kullanan chart) | KISMEN | runtime group (ES_MAP), Plant hierarchy chart sayısı, LOADREFS '@' system chart | Chart adı / içeriği / custom block kullanan chart (DOTS ikili; tersine çözme önerilmez, ACIK #12) | KISMEN (B) | - | Orta | L |
| 17 | Haberleşme block'ları (R_ID, IP, port, TSAP, rol) | KISMEN | COMM_STD, `parsers/comm_params.py` (ID / R_ID), Modbus TCON_PAR (IP / port, envanter 'Modbus') | TSAP, client / server rolü, genel TCON parametreleri | KISMEN (B) | - | Orta | M |
| 18 | NetPro (tür, ID çakışması, eksik / proje dışı partner) | YAPILDI | `parsers/netpro.py`, `netpro_view.py`, COMM_ID_CONFLICT, COMM_PEER_MISMATCH / UNREAD, COMM_HIDDEN | UDP / ISO-on-TCP türleri gerçek veride teyitsiz (subnet tipi 0x145101) | EVET | - | Orta | S |
| 19 | PROFIBUS (master, baud, slave, DP adresi) | KISMEN | `parsers/netze.py` (TS_ADR, 207/207 doğrulandı), hwtree slave | DP adresi çıktıdan kaldırıldı (karar 12-06); baud / master system no yok | KISMEN (B) | - | Düşük | S |
| 20 | PROFINET (controller, device, IP, topoloji) | KISMEN | HW_CPU_INT_PN, HW_ET200SP_IM, hwtree PN modülleri | PN IO system kodu 1316787 / device number açık; IP çıktıya girmez (karar); topoloji yok | KISMEN (B) | - | Düşük | M |
| 21 | GSD / GSDML (3. parti) | YAPILDI | HW_GSD_3RD_PARTY, `Station.gsd` | GSD dosyasının backup'ta olup olmadığı (S7Data\GSD) raporlanmıyor | KISMEN (D, J) | Üretici V10 uyumu | Orta | S |
| 22 | IM / ET 200 (MLFB, FW) | YAPILDI | hwtree + Released eşleşmesi, HW_ET200SP_IM | - | EVET | - | - | - |
| 23 | Redundant I/O | KISMEN | `RED_IO52` author tanıma (library) | HW'den redundant modül çifti çıkarımı yok | KISMEN (B) | - | Düşük | M |
| 24 | F-System (kanıtsız "F yok" deme) | KISMEN | LIB_F_SYSTEM, HW_F_EXPORT_MISSING, `f_driver_instances`, symbol F_ | `quote_inputs` "F-System: yok" kapsamsız (§5-b); F-monitoring time / şifre VERİ YOK | KISMEN (D, I) | F şifresi, F parametreleri | Yüksek | S |
| 25 | PDM (tag sayısı) | KISMEN | `.cfg` PDM_PARAM, LIC_PDM_TAGS | hwtree yolunda PDM bilgisi yok; "PDM: kullanılmıyor" kapsamsız (§5-c); cihaz sayısı yok | KISMEN (B, G) | PDM cihaz listesi | Orta | S |
| 26 | Add-on'lar (Modbus, Industry, Drive ES, TeleControl, PowerControl, CEMAT, APG, MS, LM, OpenPCS 7, Web) | KISMEN | `required_setups.json`, LIB_MODBUS_TCP, LIB_LOGIC_MATRIX, Installed SW kuralları | TeleControl / PowerControl / CEMAT / APG / MS / OpenPCS 7 kalıbı yok | KISMEN (G) | Installed Software | Orta | M |
| 27 | OS mimarisi (single / server / redundant / client / web / PH / IS / MS) | YAPILDI | `parsers/wincc_role.py` (SETTINGS.OM), `readiness.pc_station_evidence`, `analysis_station_counts` | Web / IS / MS rolü PC station uygulama kodundan tanınmıyor | KISMEN (B) | - | Orta | S |
| 28 | OS sürümü (WinCC build, CCMigrator) | YAPILDI | `discovery.pick_wincc_build`, OS_MIGRATION_VOLUME | - | EVET | - | - | - |
| 29 | OS Project Editor (yeniden çalıştırma) | KISMEN | TRANSFER.LOG compile seçenekleri (rapor Ek A) | OS Project Editor ayarları (layout, area) okunmuyor | KISMEN (B) | - | Düşük | M |
| 30 | PDL: toplam / sistem / custom / üretilen / değiştirilmiş standart / template | KISMEN | `parsers/wincc.py` sınıflama (custom / system / faceplate / f_faceplate / typicals) | "Üretilen" (PH area picture) ve "değiştirilmiş standart" ayrımı yok | KISMEN (B) | - | Orta | M |
| 31 | Proje dili / PDL dili / text library | KISMEN | OS_LANGUAGE, `wincc_alg` dil tabloları, TXTLanguages | ES proje dili, PDL dili okunmuyor | KISMEN (B) | - | Düşük | S |
| 32 | Faceplate'ler, @Template / @PCS7Typicals / TemplateControl.cfg | KISMEN | `@PG_*`, F faceplate, typicals sınıfı | Custom faceplate ayrımı, TemplateControl.cfg varlık kontrolü | EVET | - | Orta | S |
| 33 | Block icon / picture object regenerate | KISMEN | `roadmap._phase4` genel adım | `PCS7BlockIconMigration.cfg / .txt` varlık kontrolü yok | EVET | - | Düşük | S |
| 34 | OS script (C, VBS, picture script, .fct, DLL / OCX; 0 = tespit edilmedi) | KISMEN | `parsers/wincc_scripts.py`, WINCC_SCRIPT_RISK, rapor Ek A 'Script' sütunu | PDL içine gömülü action sayılmıyor; DLL / OCX (CLSID) yok; '0' gösterimi "yok" gibi okunuyor | KISMEN (B) | - | Orta | M |
| 35 | OS tag'leri | KISMEN | `wincc_export`, `wincc_mdf` MCPTVARIABLEDESC | İç / dış tag ayrımı | KISMEN (C) | - | Orta | S |
| 36 | Alarm Logging (sınıf, öncelik, Smart Alarm Hiding, MsgLock) | KISMEN | MSMsgs sayısı, ALG_Alarm | Sınıf / öncelik / SAH yok | KISMEN (B) | - | Düşük | M |
| 37 | Tag Logging / arşivler | KISMEN | ARCHIVES, `wincc.archive_files`, `wincc_alg` Tlg | Arşiv taşınma kararı yalnız aksiyon | KISMEN (D) | Müşteri kararı | Düşük | S |
| 38 | Archive tag lisansı | YAPILDI | LIC_ARCHIVE_TAGS (Info.LicCount / Tlg) | INSTALLED karşılaştırması ALM'ye bağlı | KISMEN (H) | ALM | Orta | - |
| 39 | Process Historian | KISMEN | PH PC station (NetPro), CAS_PH, coverage satırı | Sürüm / DB / tarihsel veri | HAYIR (F, G) | PH sürümü | Orta | S |
| 40 | Information Server | KISMEN | Yalnız müşteri sorusu (`report` BATCH / RC / IS) | Tespit yok | HAYIR (F, G) | Müşteri | Düşük | S |
| 41 | OS redundancy, ENG ↔ server kopyası | YAPILDI | CONS_ES_SERVER, WINCC_DIFF, `OsDiff.kind` os_pair / copy | - | EVET (server kopyası varsa) | OS PC kopyası | - | - |
| 42 | Lifebeat Monitoring | YOK | Coverage satırı (VERİ YOK) | Konfigürasyon okunmuyor | KISMEN (B) | - | Düşük | S |
| 43 | OPC / OpenPCS 7 | YAPILDI | OS_OPC, OPC_3RD_PARTY, ProgID -> üretici | OpenPCS 7 PC station tanıma yok | EVET | - | Orta | S |
| 44 | Web Option | KISMEN | Teklif: ister formundan Web Server | Backup'ta Web Navigator / Web UX izi aranmıyor | KISMEN (B) | İster | Düşük | S |
| 45 | Kullanıcı yönetimi (şifre yazma) | KISMEN | PW_USER sayısı (`wincc_mdf`); şifre okunmaz | Kullanıcı / grup ayrımı | KISMEN (C) | - | Düşük | S |
| 46 | Zaman senkronizasyonu | YOK | Coverage satırı (VERİ YOK) | CPU / CP / NetPro time-of-day / WinCC Time Sync okunmuyor | KISMEN (B) | - | Orta | M |
| 47 | PC station rolleri (ES, OS, PH, IS, Web, BATCH, RC, MS, OpenPCS 7) | KISMEN | `netpro.PcStation.apps` (WinCC Appl. / Ref. / PH) | BATCH / RC / MS / OpenPCS 7 / Web / IS uygulama kodları; ENGINEERED vs INSTALLED ayrımı | KISMEN (B, G) | Installed SW | Orta | M |
| 48 | Kurulu SIMATIC yazılımı | KISMEN | `parsers/installed_sw.py` (export varsa), `installed_sw_rules.json` | Export yoksa VERİ YOK (doğru) | HAYIR (G) | Installed Software export | Yüksek | - |
| 49 | OS / SQL uyumu | KISMEN | Rapor genel metni [1, 4.3] | Gerçek OS / SQL sürümü | HAYIR (G, F) | Müşteri | Orta | S |
| 50 | PC donanımı | YOK | Kapsam dışı (IPC spec ekipte) | - | HAYIR (D, I) | Müşteri | Düşük | - |
| 51 | Ağ adaptörü (power saving) | YOK | - | Saha doğrulama maddesi yok | HAYIR (F) | Saha | Düşük | S |
| 52 | Sanallaştırma | KISMEN | İster formu | - | HAYIR (I) | İster | Düşük | - |
| 53 | Siber güvenlik ("IEC 62443 uyumlu" deme) | YOK | - | Teyit maddesi yok (çelişki yok: araç bu iddiayı da yazmıyor) | HAYIR (I) | Müşteri | Düşük | S |
| 54 | Lisans envanteri REQUIRED vs INSTALLED | KISMEN | `licenses.build_view`, `parsers/alm_keys.py`, ister 'Mevcut lisanslar', teklif `OfferInputs` | INSTALLED yalnız ALM export / form ile | HAYIR (H) | ALM 'License keys' | Yüksek | S |
| 55 | AS RT PO | YAPILDI | `po_count.as_po_meldom` | 2. projede teyit bekliyor | EVET | - | - | - |
| 56 | OS RT PO | YAPILDI | `Info.LicCount` | - | EVET | - | - | - |
| 57 | Condition Monitoring / özel PO ağırlığı | YOK | - | - | HAYIR (I) | - | Düşük | - |
| 58 | Minimum PO (CPU belleği) | KISMEN | AS_MIN_PO_MEMORY, `min_po_by_memory.csv` | CPU bellek konfigürasyonu okunmuyor | KISMEN (B) | HW Config | Düşük | M |
| 59 | Lisans upgrade zinciri | YAPILDI | `licenses` zincir, `_step_rows`, `license_upgrades_V10.0.csv` | - | - | - | - | - |
| 60 | Migrasyon yolu (Siemens izinli vs ekip kademeli) | YAPILDI | `staged_path_from`, `version_note`, `analyze.STAGED_PATH`, roadmap `INTERNAL` = genel prosedür (iç) | - | - | - | - | - |
| 61 | Update vs clean install (rol bazında) | KISMEN | `report.DIRECT_UPDATE_RULE` | Rol bazında (ES / OS / PH) tablo yok | - | - | Orta | S |
| 62 | Compile sırası | KISMEN | `roadmap.py` P1–P5 | NetPro compile, picture object generation, save / reorganize adımları eksik | - | - | Düşük | S |
| 63 | Download etkisi (NO / CHANGES-ONLY / COMPLETE / STOP / TCiR / MANUAL) | YOK | `roadmap._phase5` tek genel cümle | AS başına sınıf (H, 410-5H FW, LIB_INTERFACE, F, SFC) | EVET (girdiler) | - | Yüksek | M |
| 64 | ES vs online AS tutarlılığı | YOK | Coverage satırı 'ES compile log' VERİ YOK | LOADPROT.LOG zaman damgası kullanılmıyor | HAYIR (E) | Online karşılaştırma | Orta | S |
| 65 | ENG vs runtime OS tutarlılığı | YAPILDI | CONS_ES_SERVER (copy), CONS_CLIENTS | Server kopyası yoksa F | KISMEN (F) | OS PC kopyası | - | - |
| 66 | Müşteriden istenecek veri listesi | KISMEN | `confirm.consolidate` (Müşteri grubu), isterler formu, coverage VERİ YOK, roadmap P0 | Tek liste (ne / nereden / neden / hangi kararı etkiler) yok | - | - | Yüksek | S |
| 67 | Dry-run test planı | KISMEN | `roadmap._phase5`, ACTIONS'taki "dry-run" | Test case listesi (AS / OS / F / haberleşme) yok | - | - | Orta | S |
| 68 | Saha doğrulama planı | KISMEN | Teyit maddeleri, roadmap FAT/SAT listesi | Ayrı saha listesi (kurulu SW, ağ adaptörü, online AS, OS server kopyası) yok | - | - | Orta | S |
| 69 | Risk sınıfları (BLOCKER HIGH MEDIUM LOW INFORMATION NOT VERIFIED) | KISMEN | `finding_status` BLOCKER / RİSK / BİLGİ / VERİ YOK + Severity Y / O / D; doğrulanamayan -> Teyit | NOT VERIFIED = Teyit listesi (eşdeğer); HIGH / MEDIUM RİSK'te birleşik | - | - | Düşük | S |
| 70 | Güven HIGH / MEDIUM / LOW / VERİ YOK | KISMEN | `model.Confidence` HIGH / LOW (ikili) | MEDIUM yok (§7) | - | - | Orta | M |
| 71 | Kaynak izlenebilirliği | YAPILDI | `Finding.sources`, Check `manual`, `docrefs.py` sayfa | - | - | - | - | - |
| 72 | Birincil Siemens kaynakları | YAPILDI | `report.REFERENCES` [1]–[9] | - | - | - | - | - |
| 73 | Rapor formatı (47 bölüm) | KISMEN (bilinçli) | `report.build_document` ÖZET / ENVANTER / RİSKLER + full ekler | CLAUDE.md "kısa" ilkesi: 47 bölüm alınmaz | - | - | Düşük | - |
| 74 | Final hüküm + 6 bağımsız boyut | KISMEN | `report.decision` (4 sonuç), `_summary_rows` | Software / license / site readiness boyutu ve INSUFFICIENT DATA yok (§6) | - | - | Yüksek | M |
| 75 | Kritik davranış listesi | KISMEN | `confirm.FORBIDDEN`, `qa.py` | 5 somut çelişki (§5) | - | - | Yüksek | S |

## 2. 0A–0AT forensic locator grupları

| Grup | Prompt ne istiyor | Durum | Nerede | Eksik | Backup'ta? | Önc. | İş |
|---|---|---|---|---|---|---|---|
| Kayıt şeması (INFORMATION … EXTERNAL_DATA_REQUIRED) | Her bilgi için beklenen / bulunan yol, yöntem, güven, dış girdi | KISMEN | `Finding.sources`, `unknown.py`, `rapor.json` | EXPECTED_PATH / EXTRACTION_METHOD alanı yok | EVET | Orta | M |
| Backup haritası | Multiproject kökü, kardeş projeler, master data, library | YAPILDI | `discovery`, envanter 'Projeler' (rol + yol) | - | EVET | - | - |
| Arama basamakları + isimlere bağlanmama | Arşiv → MP → proje → AS → DB'ler → wincproj → yardımcı | YAPILDI | `source.py` (zip / iç içe), tam path, ID zinciri `blockmap` | - | EVET | - | - |
| DBF / DBT / s7h sürüme duyarlı keşif | Şema inceleme, çapraz kontrol | YAPILDI | `_TolerantParser`, `probes.py`, `yapi_tanisi.txt`, `blockmap_tanisi.txt` | - | EVET | - | - |
| Derlenmiş block ≠ kaynak (COMPILED / SOURCE / LANGUAGE / KNOW_HOW) | Block bazında dört alan | KISMEN | BLKLANG, PASSWORD = 3, klasör source marker | SOURCE_PRESENT block bazında yok | KISMEN (B) | Yüksek | M |
| Symbol table (YDB) | SYMLIST, çapraz kontrol | YAPILDI | `parsers/symbols.py`, BLK_SYMBOL_MISMATCH, semboller.xlsx | Kullanılmayan sembol (COVERAGE #21) | KISMEN (B) | Düşük | - |
| CFC / SFC chart DB'leri (EXISTS vs İÇERİK) | Boş parse ≠ boş chart | KISMEN | runtime group, PH, LOADREFS | İçerik PARTIAL değil, hiç (DOTS) | KISMEN (B) | Orta | L |
| SFC instance CFC içinde | Standalone SFC yok ≠ SFC yok | KISMEN | FB300 instance (SUBBLK) | "SFC: yok" metni (§5-b) | EVET | Orta | S |
| Master data ↔ AS offline karşılaştırma | Tip / sürüm farkı | YOK | - | Karşılaştırma fonksiyonu | EVET | Orta | M |
| HW ağacı Station > Rack > Slot > Module > Submodule > Interface | FW çözülemezse VERİ YOK | KISMEN | `hwtree.py` (submodule / interface yok, karar 12-06) | FW boş = "listede" (§5-a) | KISMEN (B) | Yüksek | S |
| DP adresi slot'tan türetilmez | - | YAPILDI | `netze.py` TS_ADR (türetme yok) | Çıktıda yok (karar) | EVET | - | - |
| PROFINET mantıksal vs fiziksel topoloji | Ayrı | YOK | - | Topoloji | KISMEN (B, F) | Düşük | L |
| NetPro tüm alt projelerde korelasyon | Çapraz bağlantı | YAPILDI | `netpro_view` 'Partner backup'ta' | - | EVET | - | - |
| GSD / GSDML backup'ta olmayabilir | S7Data\GSD | KISMEN | GSD cihaz tipi | Dosya varlığı | KISMEN (D) | Düşük | S |
| PDM proje verisi vs kurulu PDM / lisans / EDD | Ayrı | KISMEN | PDM_PARAM, LIC_PDM_TAGS | Kurulu PDM / EDD | HAYIR (G, J) | Orta | S |
| wincproj / *.mcp (rol yalnız MCP'den değil) | Her biri | YAPILDI | SETTINGS.OM + NetPro PC kanıtı + ad (son çare) | - | EVET | - | - |
| GraCS\*.pdl ayrımı | Her pdl custom değil | YAPILDI | `@` kuralı, `wincc.py` sınıfları | PCS7CustomPictures / üretilen ayrımı | EVET | Orta | S |
| WScripts\PCS7BlockIconMigration | Varlık | YOK | - | Varlık satırı | EVET | Düşük | S |
| library\*.fct vs \aplib | Proje fonksiyonu vs standart | KISMEN | `wincc_scripts` (Library/*.fct) | aplib ayrımı | EVET | Düşük | S |
| Pas\*.pas global / bilgisayar-özel | - | YAPILDI | `<bilgisayar>/PAS/*.pas`, bilgisayar adı ihmal | - | EVET | - | - |
| VBS: dosya + PDL gömülü (gömülü NOT VERIFIED) | - | KISMEN | .bmo / .bac | Gömülü action | KISMEN (B) | Orta | M |
| Tag / alarm / arşiv DB (okunamıyorsa COUNT = VERİ YOK) | - | YAPILDI | `wincc_mdf` (canlı kayıt), `wincc_alg`, export | RT.mdf okunmaz (doğru) | KISMEN | - | - |
| ArchiveManager vs runtime arşiv | Runtime yok = BEKLENEN | KISMEN | ARCHIVES (segment varsa) | "Beklenen yokluk" (D) dili yok | KISMEN (D) | Düşük | S |
| PH / IS | İstasyon yapılandırması vs sürüm / DB | KISMEN | PH PC station | Sürüm, DB | HAYIR (F, G) | Orta | - |
| PC station ENGINEERED vs ACTUAL INSTALLED | İki rol ayrı | KISMEN | Engineered (NetPro) var | Installed (Installed SW) eşlemesi yok | KISMEN (G) | Orta | M |
| Kurulu yazılım / Windows / SQL / ALM | Dış girdi | KISMEN | `installed_sw.py`, `alm_keys.py` | - | HAYIR (G, H) | Yüksek | - |
| Proje dili / CSV-XLS export | Opsiyonel | KISMEN | OS_LANGUAGE | ES dili | KISMEN | Düşük | S |
| Plant Hierarchy (dosya klasörü PH değil) | - | KISMEN | `parsers/plant_hierarchy.py` (AMDBase.db) | Gerçek ikinci örnek (ACIK #1) | EVET | Orta | L |
| CMT / control module (açık kanıt) | - | YOK | - | Tip / instance kanıtı (AMDBase'de tip yok) | KISMEN (B) | Düşük | L |
| BATCH (*.sbb / *.sbx), Route Control (CSV) | Ayrı backup | YOK | Yalnız müşteri sorusu | Dosya varlık işareti | KISMEN (D) | Orta | S |
| Library sınıflandırma (STANDARD / ADD-ON / CUSTOMER / INTEGRATOR / UNKNOWN) | - | YAPILDI | `block_category` (Custom, Şifreli tanınmayan, Tanınmayan, Header'sız, `_SC`) | ADD-ON / CUSTOMER ayrı etiket değil | EVET | Düşük | S |
| Custom block kaynak izi sırası | - | KISMEN | author -> known_integrators -> XUTILS | Source dosyası adımı | KISMEN (B) | Yüksek | M |
| Kanıt önceliği 1–6 | - | KISMEN | Sürüm önceliği, HW kesin (`quality.station_sure`) | Genel kural olarak kodda değil | - | Düşük | - |
| Her VERİ YOK'ta neden sınıfı A–J | - | YOK | - | §3 | - | Yüksek | M |
| Backup türleri karıştırılmaz | - | KISMEN | Library OS (role library), OS-only girdi, Duplicator (`unmatched_os_copies`), diag ayrı | OS server imajı / PH / BATCH / PC imajı tür etiketi yok | KISMEN | Orta | S |
| BACKUP FORENSIC COVERAGE tablosu raporun başında | - | KISMEN | 'Backup içeriği ve yeterlilik' (full rapor, katlı) | §2.1 | - | Yüksek | M |

### 2.1 BACKUP FORENSIC COVERAGE ↔ `readiness.backup_coverage`

Bugünkü tablo: `[kontrol, Var / Kısmen / Yok / VERİ YOK, kanıt, analize etkisi]`. Prompt sütunları: ALT SİSTEM | BEKLENEN KONUM |
BULUNDU | PARSE EDİLDİ | GÜVEN | EKSİK VERİ | DIŞ GİRDİ GEREKLİ. Fark: bulundu ve parse edildi tek sütunda; beklenen konum, güven
ve dış girdi sütunu yok; birçok alt sistemin satırı yok (bilgi analizde var ama tabloya bağlanmamış).

| Alt sistem | Beklenen konum | Bulundu (bugün) | Parse (bugün) | Güven (dahili) | Eksik veri | Dış girdi | `backup_coverage`'da |
|---|---|---|---|---|---|---|---|
| AS HW | `.cfg`, `hOmSave7/*`, `.s7h` | Üretiliyor | Üretiliyor (`quality.station_sure`) | Var (HW kesin N/M) | Submodule, CPU parametresi | .cfg | Yalnız hiç yoksa satır |
| Block'lar | `ombstx/offline/*/SUBBLK.*` | Üretiliyor | Üretiliyor (DBT yok / kesik ayrı) | Var | Block bazında source | - | Var |
| Symbol table | `YDBs/SYMLIST*.DBF`, `.asc` | Üretiliyor | Üretiliyor | Var | - | - | Var |
| Source | `s7asrcom/`, AWL / SCL | Üretiliyor (marker) | Üretilmiyor (eşleme yok) | - | Block ↔ source | Custom source | Var (yalnız adet) |
| CFC | `s7cfc/`, ES_MAP, `LOADREFS.LOG` | Üretiliyor (marker) | Kısmen (runtime group, '@' chart) | Var | İçerik (DOTS) | - | **Yok** |
| SFC | SUBBLK FB300, SfcRtBase | Üretiliyor | Üretiliyor | Var | - | - | **Yok** (quote_inputs'ta) |
| NetPro | `CONN/VERBTAB.DBF`, S7Netze | Üretiliyor | Üretiliyor | Var | UDP / ISO teyit | - | Yalnız okunamazsa satır |
| PROFIBUS | S7Netze `TS_ADR` | Üretiliyor | Üretiliyor (çıktıda yok) | Var | Baud | - | **Yok** |
| PROFINET | hOmSave7 PN | Kısmen | Kısmen (1316787 açık) | Düşük | Device no, topoloji | - | **Yok** |
| GSD | Station GSD, `S7Data\GSD` | Cihaz: evet, dosya: hayır | Cihaz tipi | Var | GSD dosyası | Üretici | **Yok** |
| PDM | `.cfg` PDM_PARAM | Yalnız .cfg yolunda | Kısmen | Var / yok | hwtree yolu, cihaz sayısı | PDM listesi | **Yok** |
| wincproj / .mcp | `wincproj/<OS>/` | Üretiliyor | Üretiliyor (rol kaynağı ile) | Var | - | - | Var |
| PDL | `GraCS/*.pdl` | Üretiliyor | Sınıf | Var | Gömülü script | - | Var |
| Script | `ScriptLib`, `ScriptAct`, `PAS`, `Library` | Üretiliyor | Sayı + risk kalıbı | Var | Gömülü, DLL / OCX | - | **Yok** |
| Tag / alarm / arşiv DB | `<OS>.mdf`, `Alg.mdf`, `Tlg.mdf`, export | Üretiliyor | Üretiliyor (canlı kayıt) | Düşük (tablo adı çözümü) | İç / dış tag | Config Studio export | Var (.mdf + export) |
| Plant Hierarchy | `AMObjs/AMDBase.db` | Üretiliyor | Kısmen | Düşük | Gerçek 2. örnek | - | **Yok** |
| Process Historian | NetPro PH PC | Üretiliyor | Rol | Var | Sürüm / DB | PH sürümü | Var (Kısmen / VERİ YOK) |
| PC station | `hOmSave7/ccs7pcxx`, `s7hss30x` | Üretiliyor | Uygulama listesi | Var | BATCH / RC / MS / Web kodu | Installed SW | **Yok** (yalnız NetPro okunamazsa) |
| Kurulu yazılım | Installed Software export | Dış girdi varsa | `installed_sw.py` | Var | - | G | Var (VERİ YOK) |
| Windows / SQL | PC | Hayır | - | - | Tamamı | G / F | **Yok** |
| ALM lisans | 'License keys' export | Dış girdi varsa | `alm_keys.py` | Var | - | H | Var (Lisans satırı) |
| Runtime arşiv | OS server ArchiveManager | Segment varsa | Segment sayısı | Var | "Yokluk beklenen" dili | F | **Yok** |
| BATCH | `*.sbb` / `*.sbx` | Hayır | - | - | Varlık işareti | Müşteri | **Yok** |
| Route Control | RC CSV / proje | Hayır | - | - | Varlık işareti | Müşteri | **Yok** |
| Master data library | `.s7l` | Üretiliyor | Block klasörü | Var | AS ile karşılaştırma | - | Var |
| CPU local data / parametre | hOmSave7 HATTRIB | Hayır (çözülmedi) | - | - | Tamamı | .cfg çifti | Var (VERİ YOK) |
| Time sync / Lifebeat | NetPro, CPU, WinCC | Hayır | - | - | Tamamı | - | Var (VERİ YOK) |
| Compile log (ES ↔ AS) | `LOADPROT.LOG`, GEN log | Pakete giriyor | Hayır | - | Zaman damgası | E | Var (VERİ YOK) |

## 3. Her VERİ YOK'a neden sınıfı (A–J): değişmesi gereken kod noktaları (yalnız liste)

1. `readiness.py`: tek tanım `REASON_CLASSES = {"A": …, …, "J": …}`; `backup_coverage.row()` ve `rows.append([...VERI_YOK...])`
   satırlarına 5. eleman `reason`; `_extra_coverage` satırlarına sabit sınıf (Compatibility Tool → G, lisans → H, PH / IS → F+G,
   ES yazılım → G, time sync → B, lifebeat → B, compile log → E, local data → B/E, F parametresi → D/I).
2. `readiness.quote_inputs`: `VERI_YOK` değerli satırlara aynı sınıf (Tag / alarm → A veya B; PO → B/H).
3. `checks.py`: `NotChecked(msg, reason="A")` (sınıf alanı); `run_checks` `an.not_checked`'e sınıfı ekler. Geriye uyum için
   tuple 2'li kalır, sınıf ayrı `an.not_checked_reason: dict[check_id, str]` (tüketenler: `report._summary_rows` `nc`,
   `roadmap._phase0`, `readiness.findings_rows` / `findings_json`, `confirm._not_checked_items`, `qa`, `report_ir` stats, `revision`).
4. `unknown.py` `UnknownRecorder.add`: varsayılan sınıf B (okundu, anlaşılmadı) / C (kısmi); `unknown.log` + Excel
   `Analiz_Edilemeyenler` sınıf sütunu.
5. `confirm.ConfirmItem`: dahili `reason` alanı; `consolidate` birleştirirken sınıfları birleştirir (gösterilmez, §7).
6. `readiness.findings_json` ve `rapor.json`: `reason_class` alanı (dahili çıktı).
7. `quality.py`: VERİ YOK sayısı sınıf bazında (D / E / F / G / H = "backup'ta zaten olmaz", A / B / C = "araç / backup eksik").
8. `qa.py`: yeni kontrol `REASON_MISSING` (her VERİ YOK'un sınıfı var mı); sınıf harfi kullanıcı metnine sızmasın.
9. `excel_report.py` 'Backup_Yeterlilik': "Dış girdi" sütunu (sınıftan türetilmiş düz metin: "online CPU", "ALM", "müşteri dokümanı"),
   harf kodu değil.

## 4. Müşteri veri listesi (66) ve saha doğrulama planı (68): bugün elimizde olan

- **Var:** `confirm.collect` + `consolidate` (sorumlu Müşteri / Siemens / Ekip gruplu, rapor + envanter + teklif aynı kaynak),
  `readiness.backup_coverage` VERİ YOK satırları, `readiness.quote_inputs` eksikleri, `roadmap._phase0` ("Eksik veri" / "Teklif
  girdisi" / "Kontrol edilemedi" adımları), `isterler.py` formu (Mevcut lisanslar, hedef konfigürasyon), `checks.ACTIONS`
  (sorumlu Müşteri olanlar), `report` BATCH / RC / IS sorusu, `--manual` şablonu.
- **Eksik:** Tek "İstenecek veri" listesi: madde | dosya / export adı | nereden alınır (ör. SIMATIC Manager > Help > About >
  Display > Export; ALM > Export; HW Config > Station > Export) | etkilediği karar (teklif kalemi / check_id) | zorunlu mu.
  Bugün bu bilgi üç yere dağılmış (coverage, confirm, roadmap P0) ve "nereden alınır" yalnız birkaç ACTIONS cümlesinde.
- **Saha doğrulama (68):** ayrı plan yok. Roadmap P5 FAT / SAT listesi + teyit maddeleri içinde dağınık. Eksik saha maddeleri:
  kurulu SW sürümü, ağ adaptörü power saving, online AS ↔ ES karşılaştırması (compile / download zamanı), OS server'daki çalışan
  proje ↔ ES projesi, Windows / SQL, sanallaştırma, PH / IS sürümü, 3. parti yazılım (Compatibility Tool).
- **Öneri:** `confirm.py`'ye `data_requests(an)` görünümü (yeni okuma yok; coverage + confirm + not_checked birleşimi, sahibi
  Müşteri olanlar) ve `site_checks(an)` (sabit saha listesi + analizden koşullu maddeler); rapor.xlsx'e iki sayfa (teklif
  Excel'ine sayfa eklenmez kuralı yalnız teklif şablonu için).

## 5. Risk / güven / final hüküm (69 / 70 / 74): bugünkü durum

- **Hüküm:** `report.decision` dört sonuç: "upgrade edilemez" (blocking bulgu) / "versiyon tespit edilemedi" / "AS verisi yok,
  yalnız OS" / "upgrade edilebilir, zorluklar var" / "upgrade edilebilir". Boyut ayrımı yalnız `_summary_rows` tablosunda
  (Proje migration, AS hardware, AS block / library, F-System, AS opsiyonları, Custom block'lar, OS projeleri, client, OPC, arşiv)
  durum etiketleri Uygun / Dikkat / Aksiyon gerekli / Kontrol edilmedi.
- **Prompt eşlemesi:** READY = "upgrade edilebilir"; READY WITH ENGINEERING ACTIONS ≈ "zorluklar var"; READY WITH HARDWARE CHANGES
  ≈ HW_RELEASED Yüksek dalı (aynı başlık altında); CONDITIONAL yok; NOT READY = blocking; INSUFFICIENT DATA ≈ "versiyon tespit
  edilemedi" / "AS verisi yok" (kısmen).
- **Eksik boyutlar:** Software (kurulu SW, clean install / update, OS / SQL), License (REQUIRED vs INSTALLED; bugün yalnız teklif
  bölümünde), Site readiness (PC, ağ, sanallaştırma, saha). OS migration boyutu satırlara dağılmış, tek satır değil.
- **Öneri:** `Check`'e `dim` alanı (project / hardware / software / os / license / site); yeni `verdict.py` her boyut için
  durum = en kötü bulgu + o boyutta VERİ YOK varsa "Kontrol edilmedi"; genel hüküm = boyutların birleşimi (CONDITIONAL = blocking yok
  ama Yüksek + VERİ YOK aynı boyutta). Kullanıcı metninde Türkçe etiket (Hazır / Mühendislik aksiyonuyla hazır / Donanım değişimiyle
  hazır / Koşullu / Hazır değil / Veri yetersiz).

## 6. "Asla yapma" (75) ↔ bugünkü kod: çelişkiler

| # | Kural | Kod noktası | Bugünkü davranış | Düzeltme önerisi |
|---|---|---|---|---|
| a | FW bilinmiyorsa "uyumlu" deme (FIRMWARE UNKNOWN) | `released_modules.ReleasedModules.match` (`if not fw … return LISTED`), `checks.hw_released` (`bad` yalnız "bulunamadı" / "FW"), `report._released_all_ok` + `_summary_rows` "Değişim gerekmiyor." | FW'si okunamayan modül, listede FW kısıtı olsa da 'listede' sayılır; özet "Tüm modüller … listesinde. Değişim gerekmiyor." diyebilir. `analyze` `fw_status="FW okunamadı"` hesaplıyor ama check kullanmıyor | `MatchStatus.LISTED_FW_UNKNOWN` (listede FW'li satır var, gerçek FW boş); hw_released bunları LOW + teyit maddesi ("FW'yi HW Config'ten oku"); `_released_all_ok` "FW'si okunan modüllerin tümü …" |
| b | Tespit edilmedi ≠ kullanılmıyor; F yok deme | `readiness.quote_inputs` SFC "yok", F-System "yok", Logic Matrix "yok / kullanılmıyor" | Okunamayan / DBT'siz / kesik klasör varken de "yok" | Değer "tespit edilmedi (okunan N/M S7 program)"; tüm proses AS klasörü dolu + DBT var + kesik değilse "yok". F için ek şart: symbol table okundu |
| c | Tespit edilmedi ≠ kullanılmıyor | `report.py` ~789 `architecture_items`: "PDM: kullanılmıyor (tüm HW export'larında PDM_PARAM 0)" | `.cfg`'siz station'lar (hwtree / .s7h) hiç bakılmadan genel "kullanılmıyor" | "HW export'u olan N station'da PDM ile parametrelenmiş cihaz yok; M station'da kontrol edilmedi"; export'suz station varsa teyit maddesi |
| d | Tespit edilmedi ≠ kullanılmıyor | `analyze._lm_status` (`elif an.wincc: status = "kurulu, kullanılmıyor"`) | Herhangi bir OS'in export'u varsa (tüm server'ların değil) LM "kullanılmıyor" kesinleşir | Şart: export'u olan OS projeleri tüm server / single projelerini kapsıyor; aksi halde mevcut "kesinleşmez" durumu |
| e | Standalone DB yok ≠ kullanılmıyor (multi-instance) | `checks.blk_unused` (başlık "Kullanılmayan block'lar"), `analyze` `unused_library_fbs`, `subblk.effective_instances` | Multi-instance yalnız plaintext interface kaydı (SUBBLKTYP 00004) olan çağıran FB'lerde aranır; korumalı / PLC'den yüklenmiş çağıran FB'lerde aranamaz, CFC compile edilmemişse DB yoktur. Başlık yine "Kullanılmayan" | Başlık "Instance'ı bulunamayan FB'ler"; klasörde interface kaydı olmayan FB sayısı > 0 ise bulgu LOW + teyit ("multi-instance kontrolü N FB'de yapılamadı"); detayda "kullanılmıyor" kelimesi yok |
| f | Bulunamadı ≠ desteklenmiyor (ad kalıbı) | `checks.cas_ph` ad kalıbı dalı: "CAS V10'da desteklenmiyor" | Zaten LOW + teyit: kullanıcı ana metnine girmez. Çelişki yok, not | - |
| g | ES WinCC projesi ≠ çalışan server | `OsDiff.kind` os_pair / copy | Uyumlu (ENG ayrı tam OS) | - |
| h | Backup ≠ online PLC | Hiçbir metin online durumu iddia etmiyor; coverage 'ES compile log' VERİ YOK | Uyumlu; ama hüküm cümlesi online farkı hiç anmıyor | §5 Site readiness boyutuna "online AS ↔ ES teyit edilmedi" |
| i | 0 script = tespit edilmedi | Rapor Ek A 'Script' sütunu `str(len(o.scripts))` | "0" gösterilir; PDL gömülü script sayılmadığı yazılmaz | Sütun başlığı "Script dosyası"; sheet notu "PDL içi script sayılmaz" |
| j | Discontinued ≠ uyumsuz | HW_DISCONTINUED Düşük, "upgrade kapsamında değişim gerekmez" | Uyumlu | - |

## 7. Belirsizlik dili yasağı ↔ promptun VERİ YOK / Güven istekleri

**Çelişki:** CLAUDE.md "Belirsizlik dili" ve DECISIONS FAZ 1A: kullanıcı çıktısında (rapor, Excel, HTML, Word, envanter, index,
yol haritası) KANIT / ÇIKARIM / heuristic / belirsiz etiketi yok; doğrulanmamış her şey "Teyit edilecek noktalar"a gider. Prompt
ise her satırda Güven HIGH / MEDIUM / LOW ve VERİ YOK + neden sınıfı ister. Dahili model de ikili (`Confidence` HIGH / LOW), MEDIUM yok.

**Bugün zaten izin verilenler:** durum kelimeleri Var / Kısmen / Yok / VERİ YOK (`readiness`), Excel 'Bulgular'dan Güven sütunu
çıkarılıyor (`excel_report.py` ~493, `report.py` ~2001), ÇIKARIM yalnız `findings.json`.

**Öneri (kullanıcı kararı gerekir, CLAUDE.md değişikliği onaysız yapılmaz):**
1. Dahili model genişler: `Confidence` HIGH / MEDIUM / LOW (MEDIUM = iki dolaylı kaynak uyumlu ya da gözlenmiş ama belgesiz kural,
   ör. SETTINGS.OM rolü); `verified` yalnız HIGH kalır (kullanıcı çıktısı değişmez). Neden sınıfı (A–J) dahili alan.
2. Güven ve neden sınıfı yalnız dahili / makine çıktılarında: `findings.json`, `rapor.json`, yeni `forensic_coverage.json`,
   `yapi_tanisi.txt`, `unknown.log`.
3. Kullanıcı çıktısında etiket yerine **sütun anlamı**: 'Backup_Yeterlilik'e "Bulundu", "Okundu", "Dış girdi" sütunları (düz metin:
   "online CPU gerekir", "ALM export'u", "müşteri dokümanı"). Bunlar belirsizlik etiketi değil, veri kaynağı bilgisidir; FORBIDDEN
   kalıbına girmez.
4. (Seçenek, yalnız onayla) `muhendis` profilinde (HTML full) katlı "Ek E: Forensic coverage (iç)" Güven sütunuyla. Bu, FAZ 1A
   kararının profil bazlı istisnası olur; onay yoksa yalnız 2 + 3 uygulanır.

## 8. Önerilen sıra (en yüksek getirili 10 iş)

Paralel paketlerde aynı dosyayı iki agent düzenlemez. "Sahip" = düzenleyebileceği dosyalar; listelenmeyen her dosya dokunulmaz.

| Sıra | İş | Getiri | Sahip dosyalar | Dokunmaz | Bağımlılık | Kabul kriteri / test | İş |
|---|---|---|---|---|---|---|---|
| 1 | FW bilinmeyen modül 'listede' sayılmasın (§6-a) | HW özetinin yanlış "değişim gerekmiyor" demesi kalkar | `released_modules.py`, `checks.py` (yalnız `hw_released`), `tests/test_released*.py` / `test_checks.py` | `report.py`, `analyze.py` | - | FW'siz MLFB, listede FW'li satır varsa yeni durum; LOW bulgu + teyit; mevcut testler yeşil | S |
| 2 | "yok" → kapsamlı "tespit edilmedi" (§6-b, c) | F / SFC / LM / PDM yanlış negatif teklif girdisi kalkar | `readiness.py` (`quote_inputs`), `report.py` (`architecture_items` PDM satırı, `_released_all_ok` 1'in metni) | `checks.py`, `analyze.py` | 1 bitmeli (`_released_all_ok`) | Okunamayan klasörlü fixture'da "yok" yazılmaz; QA 0 hata | S |
| 3 | LM ve BLK_UNUSED multi-instance kapsamı (§6-d, e) | "Kullanılmıyor" hükümleri kanıta bağlanır | `analyze.py` (`_lm_status`, `unused_library_fbs`), `checks.py` (`blk_unused`), `parsers/subblk.py` (interface'siz FB sayısı) | `readiness.py`, `report.py` | 1 (`checks.py` sırayla) | Interface'siz çağıran FB'li fixture'da BLK_UNUSED LOW + teyit; başlıkta "Kullanılmayan" yok | S |
| 4 | Neden sınıfı A–J (dahili) (§3) | Her VERİ YOK'un "backup'ta zaten olmaz" mı "araç eksik" mi olduğu ölçülür | `readiness.py`, `unknown.py`, `quality.py`, `qa.py` (yeni kontrol), `model.py` | `checks.py` (NotChecked sınıfı 5'te), `report.py` | 2 (`readiness.py`) | Her VERİ YOK satırında sınıf; kullanıcı metninde harf kodu yok (QA) | M |
| 5 | NotChecked sınıfı + `not_checked_reason` | Kontrol edilemeyenlerin nedeni | `checks.py` (`NotChecked`, `run_checks`), `roadmap.py` (`_phase0`) | `readiness.py` | 3, 4 | findings.json `reason_class`; eski tuple tüketicileri değişmeden çalışır | S |
| 6 | Forensic coverage satırları (§2.1 "Yok" işaretliler: CFC, SFC, PROFIBUS, PDM, script, PH tree, PC station, runtime arşiv, BATCH / RC) + "Bulundu / Okundu / Dış girdi" sütunları | Promptun çekirdek tablosu; teklif öncesi eksik veri görünür | `readiness.py` (`backup_coverage`), `discovery.py` (yalnız `.sbb` / `.sbx` / RC marker), `excel_report.py` (Backup_Yeterlilik sütunları) | `report.py` (bölüm zaten `_readiness_section`'dan çizer) | 4 | Satır başına 7 sütun; demo + mock müşteri QA 0 hata; `collect.needed` yeni içerik okumadığı için değişmez | M |
| 7 | Müşteri veri listesi + saha doğrulama planı (§4) | Bölüm 66 / 68 tek yerde; teklif öncesi istek e-postası doğrudan çıkar | `confirm.py` (`data_requests`, `site_checks`), `excel_report.py` (iki sayfa; 6 ile aynı dosya: 6'dan sonra) | `readiness.py`, `report.py` | 6 | Her madde: ne / nereden / neden / check_id; Teyit listesiyle tekrar yok (consolidate anahtarı) | S |
| 8 | Final hüküm boyutları (§5) | Project / HW / Software / OS / License / Site ayrı durum; CONDITIONAL / INSUFFICIENT DATA | yeni `verdict.py`, `checks.py` (`Check.dim`), `report.py` (`decision`, `_summary_rows` tüketimi), `index_page.py` | `readiness.py`, `confirm.py` | 3, 5 (checks.py), 6 (VERİ YOK boyutu) | Her boyutun durumu en kötü bulgu / VERİ YOK'tan; QA `CONTRA_*` çelişki kontrolü yeşil; Word Tablo 1-6 numarası bozulmaz | M |
| 9 | Download etkisi AS başına (§63) | Kesinti planı ve teklif mühendislik notu | `roadmap.py` (yeni `download_impact(an)`), `report.py` Ek A tablosu (8'den sonra) | `checks.py` | 8 | AS başına NO / CHANGES-ONLY / COMPLETE / STOP / TCiR / MANUAL; dayanak check_id; iç kural = genel prosedür (iç) | M |
| 10 | Master data ↔ AS block klasörü karşılaştırması (§14) | Library update hacmi ve karışık sürüm kaynağı netleşir | `analyze.py` (yeni karşılaştırma), `checks.py` (yeni `LIB_MASTERDATA_DIFF`, tek satır), `tests/test_masterdata*.py` | `report.py` (bulgu standart yoldan gelir) | 3 (`analyze.py`, `checks.py`) | .s7l + 2 AS fixture: tipi / sürümü farklı block listelenir; .s7l yoksa NotChecked sınıf A | M |

Sonraya (gerçek veri bekler, L): CFC içeriği (DOTS, önerilmez), CPU parametre eşlemesi (ACIK #3), block bazında source izi
(s7asrcom yapısı gerçek örnekle), Plant Hierarchy 2. örnek (ACIK #1), PDL gömülü script, PROFINET topoloji.
