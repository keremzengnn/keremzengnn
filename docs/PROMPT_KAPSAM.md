# Siemens iç AI promptu ↔ araç kapsamı (PROMPT_KAPSAM)

Tarih: 2026-12-16 · HEAD `36b0eec` üzerinde salt-okur doğrulama (kod değişmedi). İlk sürüm 2026-12-15 (`3cb2618`); bu sürüm her
maddeyi bugünkü koda / teste bakarak yeniden işaretler. Kaynak: kullanıcının verdiği "PCS 7 migration / upgrade analiz mühendisi"
promptu (bölüm 0–75 + 0A–0AT backup forensic locator), hedef PCS 7 V10.0 SP2. Müşteri verisi yok.
Kısa liste: `docs/PROMPT_CHECKLIST.md`. Paket kuyruğu: `docs/GECE_PLANI.md` (#10–#16). İlgili: `docs/COVERAGE.md`, `docs/ACIK_ISLER.md`.

**Durum:** YAPILDI (backup'tan okunabilen kısmı kodda + testte) / KISMEN / YOK / KAPSAM DIŞI (bilinçli, neden yazılı).
**Neden sınıfı (kalan kısım için, prompt 0AR):** A beklenen ama bulunamadı · B bulundu, okuyucu anlamıyor · C kısmen çıkarıldı ·
D normalde proje backup'ında yok · E online PLC · F çalışan OS server / PC · G ES / PC yazılım envanteri · H ALM · I müşteri dokümanı ·
J 3. parti üretici. **A / B / C = backup'tan okunabilir, iş bizde; D–J = dış veri gerekir** (araç yalnız "istenecek veri" /
"saha doğrulama" maddesi üretir). **Paket** = §5'teki PK-n.

## 0. Önceki sürümden bu yana kapanan maddeler (koda bakılarak teyit)

| Madde | Kapanış | Kanıt (kod / test) |
|---|---|---|
| 4 / §6-a FW bilinmeyen modül 'listede' sayılmaz | `9f7cfad` | `released_modules.MatchStatus.LISTED_FW_UNKNOWN`, `checks.hw_released` (fw_unknown LOW + teyit), `report._released_all_ok`; `test_match_fw_unknown_not_listed`, `test_hw_released_fw_unknown_separate_low_finding`, `test_released_all_ok_not_claimed_with_fw_unknown` |
| 15 / 24 / §6-b SFC / F / LM "yok" yalnız tüm klasörler sağlıklıysa | `9f7cfad` | `readiness.folder_read_gaps`, `quote_inputs`; `test_folder_read_gaps` (quote_inputs metni için doğrudan test yok → PK-2) |
| §6-c PDM "kullanılmıyor" kapsamı | `9f7cfad` | `report._version_bullets` ("export'u olan station'larda tespit edilmedi; N station'da kontrol edilmedi"); test yok → PK-2 |
| §6-d Logic Matrix "kullanılmıyor" | `9f7cfad` | `analyze._lm_status` (export'lar tüm server / single / ES projelerini kapsamalı); `test_lm_status_needs_full_export_coverage` |
| §6-e BLK_UNUSED multi-instance | `9f7cfad` | `analyze.fb_without_interface`, `checks.blk_unused` LOW + teyit, başlık "Instance DB'si bulunamayan block'lar"; `test_blk_unused_soft_when_interface_missing`, `test_fb_without_interface_counts_only_non_siemens` |
| 55 / 56 / 38 AS / OS PO, archive tag envanterde | `dbd1e3a` | envanter 'Mevcut durum'; `test_current_state_license_po_single_source`, `test_po_summary_line_unread_and_per_project` |
| 27–46 OS detayı (PDL, script, gömülü action, dil, time sync, picture tree, lifebeat, web, kullanıcı, alarm, arşiv) | `9f7cfad` + `dbd1e3a` | `parsers/os_detail.py`, envanter 'OS detayı'; `tests/test_os_detail.py`, `tests/test_os_inventory.py` (yalnız envanter; rapor / check'e bağlı değil → PK-4) |
| 0 / 0AT kapsam tablosu, 0AR neden sınıfı (dahili) | `5a2c326` | `readiness.coverage_table` (12 alt sistem), `CoverageRow.reason`, `REASON_CLASSES`, `classify_reason`, findings.json `reason_class`; QA `qa_coverage_table`; `tests/test_coverage_table.py` |
| 66 İstenecek veri, 68 saha planı | `5a2c326` | `confirm.data_requests`, `confirm.site_checks`, rapor + Excel `Istenecek_Veri` / `Saha_Dogrulama` + envanter; `test_data_requests_and_site_checks`, `test_excel_sheets_and_inventory_agree` |
| 63 Download etkisi AS başına | `36b0eec` | `roadmap.download_impact` (NO / CHANGES / COMPLETE / TCiR / MANUAL; STOP hiçbir kurala atanmaz); `tests/test_download_impact.py` (20 test) |
| 14 / 0J Master data ↔ AS | `36b0eec` | `checks.lib_masterdata_diff` (`LIB_MASTERDATA_DIFF`), `analyze.masterdata_diff`; `tests/test_masterdata_diff.py` |
| 74 6 boyutlu hüküm | `36b0eec` (kısmen) | `report.readiness_dimensions`, `dimension_of`, `_dim_state` (full rapor 'Hazırlık boyutları'); `test_dimension_mapping`, `test_dimensions_states`, `test_dimensions_in_demo_report_without_uncertainty_labels` |

## 1. Bölüm bölüm (0–75)

Kanıt sütununda önce fonksiyon / check, sonra test. "Kalan" = YAPILDI dışı kısım; sınıf = neden sınıfı.

| # | Prompt | Durum | Kanıt | Kalan (sınıf) | Paket |
|---|---|---|---|---|---|
| 0 | Backup forensics FOUND / PARTIAL / MISSING / NOT PARSABLE | KISMEN | `readiness.coverage_table`, `backup_coverage`, `unknown.py`; `test_table_shape_and_language`, `test_missing_netpro_changes_row` | 12 alt sistem var; SFC, source, PROFIBUS, PROFINET, GSD / GSDML, PDM, script, PC station, runtime arşiv, BATCH / RC, master data, CPU parametresi, time sync / lifebeat, compile log satırı yok (A / C) | PK-1 |
| 1 | PCS 7 sürümü, çoklu gösterge, çelişki | YAPILDI | `analyze._versions`, `pcs7_family_source`, `probes.version_probe`; `test_pcs7_conflict_no_guess`, `test_v10_author_confirmed_but_not_family_when_others_older`, `test_station_record_gives_family_low_confidence` | Kurulu sürüm teyidi (G) | - |
| 2 | Multiproject / proje yapısı, orphan, boş program, çift proje | YAPILDI | `discovery`, aynı .s7p en yeni mtime, `blockmap.orphan_s7h`, "(boş S7 program)"; `tests/test_discovery.py` | MP'ye bağlı olmayan .s7p'ye ayrı etiket yok (A, Düşük) | PK-1 |
| 3 | AS envanteri | KISMEN | `parsers/hwtree.py`, `hwconfig.py`, `hw_view.py`, envanter 'Arayüzler' (NetPro station arayüzleri); `tests/test_hwtree.py`, `test_hw_integration.py` | CPU arayüz submodule'leri (X5 / X8, port) (B, gerçek örnek) | PK-7 |
| 4 | Released Modules durumları | YAPILDI | `MatchStatus` (listede / FW listede yok / FW okunamadı / bulunamadı), HW_RELEASED, HW_RELEASED_DROPPED, HW_DISCONTINUED, `ACCESSORIES`; `test_match_fw_unknown_not_listed` | RESTRICTIONS (not sütunu) ayrı durum değil (C, Düşük) | - |
| 5 | CPU özel (FW, bellek, local data, bağlantı, TCiR, complete download) | KISMEN | HW_CPU410_FW_TCIR, HW_CPU_PRE_0499, HW_CPU_EXT_DRIVER_FW, HW_CPU_INT_PN, HW_CPU_PROPS (teyit), `download_impact`; `test_cpu410_fw_tcir` | CPU parametreleri (bellek, local data, clock, OB85) eşlenmedi: .cfg + aynı backup çifti gerekir (B, ACIK #3) | PK-7 (veri bekler) |
| 6 | CPU_RT / local data / bellek | KISMEN | `subblk` LOCDATALEN, HW_CPU_RT_SFC78, BLK_FC_SIZE | CPU'daki local data ayarı (B), priority class toplamı (E) | PK-7 (veri bekler) |
| 7 | Block envanteri | YAPILDI | `parsers/subblk.py`, envanter 'Bloklar' / 'Blok detayı', BLK_KNOW_HOW, BLK_FC_SIZE; `tests/test_subblk.py`, `test_subblk_memo.py` | Block bazında kaynak var mı (B) | PK-3 |
| 8 | Custom block (author, kaynak, know-how, CFC kullanımı) | KISMEN | BLK_CUSTOM, `subblk.block_category`, `known_integrators.json`, `parsers/xutils.py`, `pricing.fb_sets`; `tests/test_custom_fb_count.py`, `test_xutils.py` | s7asrcom source ↔ FB eşlemesi (B); CFC içinde kullanan chart (B, DOTS: önerilmez) | PK-3 |
| 9 | Library analizi, karışık sürüm | YAPILDI | `subblk.classify_author`, LIB_MIXED_VERSIONS, `DRVPCS7` / `AdvLibIL` / `RED_IO52` tanıma; `tests/test_siemens_authors.py` | Resmi author kodu listesi yok (I) | - |
| 10 | Interface değişiklikleri | YAPILDI | LIB_INTERFACE + `data/block_changes_V10.0SP2.csv`, download etkisine bağlı (`download_impact`) | - | - |
| 11 | Legacy PCS 7 Library | YAPILDI | LIB_PCS7_V71, LIB_LEGACY_AUTHOR, LIB_STD_LIB | DRIVER71 sınıfı kullanıcı kararı bekliyor (I) | - |
| 12 | APL migrasyonu | YAPILDI | LIB_APL_V8, LIB_APL_MULTI_AS, LIB_APL_BASIS_PAIR; `test_apl_v8_severity_follows_multi_as_rule` | - | - |
| 13 | Channel / driver block'ları | KISMEN | LIB_MASTERDATA_DELETE, IM_DRV, BLK_PA_CPU_MANUAL; `tests/test_im_drv_instance.py` | Driver generator / complete compile etkisi AS özetinde ayrı satır değil (C, Düşük) | PK-6 |
| 14 | Master data library | YAPILDI | LIB_MASTERDATA_DELETE, LIB_MASTERDATA_DIFF; `test_version_diff_and_apl_only_listed`, `test_missing_library_is_not_checked_class_a` | - | - |
| 15 | SFC | YAPILDI | LIB_SFC, LIB_RESERVED_NUMBERS, SFC_VISU, FB300 instance, SfcRtBase / ChartLst, "yok" yalnız sağlıklı okumada; `test_sfc_is_complete_with_manual_source` | SFC chart içeriği (B, L) | - |
| 16 | CFC | KISMEN | runtime group (ES_MAP), PH chart sayısı, LOADREFS chart listesi (`analyze` ~1864); `tests/test_loadrefs.py`, `test_chart_counters.py` | Chart içeriği / custom block kullanan chart (B, DOTS: tersine çözme önerilmez, ACIK #12) | KAPSAM DIŞI (karar) |
| 17 | Haberleşme block'ları | KISMEN | COMM_STD, `parsers/comm_params.py` (ID / R_ID, rol, TCON_PAR IP / port / tür); `tests/test_comm_params.py` | TSAP, genel TCON rolü (B) | PK-7 |
| 18 | NetPro | YAPILDI | `parsers/netpro.py`, `netpro_view` (Tür / Aktif / Subnet yalnız doğrulanmış kodla), COMM_ID_CONFLICT, COMM_PEER_*, COMM_HIDDEN; `tests/test_netpro*.py` | UDP / ISO-on-TCP tür kodu gerçek veride görülmedi (B) | PK-7 |
| 19 | PROFIBUS | KISMEN | `parsers/netze.py` TS_ADR (türetme yok, çıktıya girmez: karar); `test_no_moduln2_interface_no_address`, `test_conflicting_values_empty` | Baud / master system no (B) | PK-7 |
| 20 | PROFINET | KISMEN | HW_CPU_INT_PN, HW_ET200SP_IM, hwtree PN modülleri | IO system kodu 1316787 / device no (B); topoloji (B / F) | PK-7 |
| 21 | GSD / GSDML | KISMEN | HW_GSD_3RD_PARTY, `Station.gsd`, discovery `.gsd/.gse` marker | GSD dosyası varlığı rapora / kapsama girmiyor (A); GSDML (.xml) marker yok (A); V10 uyumu (J) | PK-1 |
| 22 | IM / ET 200 | YAPILDI | hwtree + Released eşleşmesi, HW_ET200SP_IM | - | - |
| 23 | Redundant I/O | KISMEN | `RED_IO52` author (library) | HW'den redundant modül çifti (B) | PK-7 |
| 24 | F-System (kanıtsız "F yok" deme) | YAPILDI | LIB_F_SYSTEM, HW_F_EXPORT_MISSING, `f_driver_instances`, `quote_inputs` kapsamlı "tespit edilmedi", QA `qa_contra_fsystem`; `test_f_system_blocks_tcir_but_not_complete` | F şifresi / F-monitoring time (D / I: `data_requests` fsys) | - |
| 25 | PDM | KISMEN | `.cfg` PDM_PARAM, LIC_PDM_TAGS, kapsamlı PDM cümlesi; `test_parse_cfg_pdm_and_non_f`, `test_pdm_tags` | hwtree yolunda PDM yok (B); kurulu PDM / EDD (G / J) | PK-7 |
| 26 | Add-on'lar | KISMEN | `data/required_setups.json` (APL, Basis, Industry, LM, Modbus, F, SFC, PDM, OPC, Safety Matrix), LIB_MODBUS_TCP, LIB_LOGIC_MATRIX; `test_required_setups_from_authors_features_and_installed` | TeleControl / PowerControl / CEMAT / APG kalıbı (kaynaklı author kodu yok: I / G) | - |
| 27 | OS mimarisi | KISMEN | `parsers/wincc_role.py`, `readiness.pc_station_evidence`, `analysis_station_counts`; `tests/test_pc_stations.py`, `test_role_consistency.py` | Web / IS / MS / BATCH / RC PC station uygulama kodu (B, gerçek örnek) | PK-7 |
| 28 | OS sürümü | YAPILDI | `discovery.pick_wincc_build`, OS_MIGRATION_VOLUME, os_detail `saved_with`; `tests/test_mcp_signature.py` | - | - |
| 29 | OS Project Editor | KISMEN | TRANSFER.LOG compile seçenekleri, os_detail `ssm_config` varlığı | SSM/Ssm.cfg biçimi çözülmedi (B) | PK-4 |
| 30 | PDL sınıfları | KISMEN | `parsers/wincc.py` + os_detail `pdl` (total / system / standard / custom / faceplate / typicals, boyut, son kaydeden sürüm); `test_os_detail_full_folder` | "Üretilen" (PH area) ve "değiştirilmiş standart" ayrımı (B) | PK-4 |
| 31 | Proje / PDL dili | KISMEN | os_detail `languages`, `default_language`, `alarm_languages`, OS_LANGUAGE | ES (STEP 7) proje dili (B); rapor / check'e bağlı değil | PK-4 |
| 32 | Faceplate'ler, TemplateControl.cfg | KISMEN | os_detail `faceplates` (apl / f / lm / sfc / custom: `apply_custom_faceplates`); `test_custom_faceplate_exact_match` | TemplateControl.cfg varlık kontrolü (A) | PK-4 |
| 33 | Block icon / picture object | YAPILDI | os_detail `block_icon_migration` (WScripts/PCS7BlockIconMigration.*), roadmap `_phase4` "OS design ve picture object update" | - | - |
| 34 | OS script'leri (0 = tespit edilmedi) | KISMEN | `parsers/wincc_scripts.py`, WINCC_SCRIPT_RISK, os_detail `scripts` + `embedded` (PDL içi C / VBS, OLE akış boyutu); `test_pdl_info_reads_size_actions_and_version` | Rapor Ek A / Excel 'Script' sütunu hâlâ `len(o.scripts)`: PDL gömülü action'ı saymaz, "0" yok gibi okunur (C); DLL / OCX yalnız mdf probe'da (B) | PK-2 |
| 35 | OS tag'leri | KISMEN | `wincc_export`, `wincc_mdf` MCPTVARIABLEDESC (canlı kayıt); `test_real_table_names_mapped_and_live_rows_used` | İç / dış tag ayrımı (C) | PK-4 |
| 36 | Alarm Logging | KISMEN | os_detail `alarm` (class / type / group / block / message) | Öncelik, Smart Alarm Hiding, MsgLock (B) | PK-4 |
| 37 | Tag Logging / arşiv | KISMEN | ARCHIVES, `wincc.archive_files`, os_detail `archive` (PDE#ARCHIVES, cycle, archive tag, user archive) | "Arşivler taşınacak mı" müşteri sorusu `data_requests`'te yok (I); runtime veri (D) | PK-1 |
| 38 | Archive tag lisansı | YAPILDI | LIC_ARCHIVE_TAGS, envanter 'Mevcut durum' | INSTALLED karşılaştırması (H) | - |
| 39 | Process Historian | KISMEN | PH PC station (NetPro), CAS_PH, coverage 'Process Historian', `data_requests` ph | Sürüm / DB / tarihsel veri (F / G) | - |
| 40 | Information Server | KISMEN | `report` BATCH / RC / IS sorusu, `data_requests` ph | Tespit (F / G) | - |
| 41 | OS redundancy, ENG ↔ server | YAPILDI | CONS_ES_SERVER, WINCC_DIFF, `OsDiff.kind`; `test_eng_srv1_is_not_master_copy` | Server kopyası yoksa (F) | - |
| 42 | Lifebeat | KISMEN | os_detail `options.lifebeat` (LBM_INFO var / yok, PARTIAL), `site_checks` lifebeat | İzlenen cihaz listesi (B) | PK-4 |
| 43 | OPC / OpenPCS 7 | YAPILDI | OS_OPC, OPC_3RD_PARTY, `analyze._OPC_PC_RE` (OpenPCS 7 PC station adı), os_detail `opc_ua_config` | - | - |
| 44 | Web Option | KISMEN | os_detail `web_navigator` varlığı (envanter); teklif: ister formu | Rapor / check'e bağlı değil (C) | PK-4 |
| 45 | Kullanıcı yönetimi | KISMEN | os_detail `users` (PW_USER / PW_AREA / PW_PERM sayısı; şifre okunmaz) | Kullanıcı / grup ayrımı (C) | PK-4 |
| 46 | Zaman senkronizasyonu | KISMEN | os_detail `time_sync` (WinCC TimeSyncGeneral / Devices), `site_checks` time | CPU / CP / NetPro time-of-day (B) | PK-4 (WinCC), PK-7 (AS) |
| 47 | PC station rolleri | KISMEN | `netpro.PcStation.apps` (WinCC Appl. / Ref. / PH + ada göre client / standby) | BATCH / RC / MS / Web / IS kodları (B); ENGINEERED ↔ INSTALLED eşlemesi (G) | PK-7 |
| 48 | Kurulu SIMATIC yazılımı | KISMEN | `parsers/installed_sw.py`, `data_requests` sw; `test_no_export_means_none` | Export yoksa VERİ YOK (G, doğru davranış) | - |
| 49 | OS / SQL uyumu | KISMEN | `site_checks` win_sql, rapor genel metni [1, 4.3] | Gerçek sürüm (G / F) | - |
| 50 | PC donanımı | KAPSAM DIŞI | IPC spec ekipte | (D / I) | - |
| 51 | Ağ adaptörü power saving | YAPILDI | `site_checks` nic | Değer sahada (F) | - |
| 52 | Sanallaştırma | YAPILDI | `site_checks` virt, ister formu | Değer sahada / müşteride (I) | - |
| 53 | Siber güvenlik (IEC 62443 uyumlu deme) | YOK | Kod bu iddiayı yazmıyor; ama ne teyit maddesi ne QA koruması var | Hardening durumu (I); QA yasak kalıbı + saha / veri maddesi | PK-2, PK-1 |
| 54 | Lisans REQUIRED vs INSTALLED | KISMEN | `licenses.build_view`, `parsers/alm_keys.py`, ister 'Mevcut lisanslar', `data_requests` alm | INSTALLED yalnız ALM export / form (H) | - |
| 55 | AS RT PO | YAPILDI | `po_count.as_po_meldom`, envanter | 2. projede teyit (gerçek veri) | - |
| 56 | OS RT PO | YAPILDI | `Info.LicCount`, envanter | - | - |
| 57 | Condition Monitoring / özel PO | YOK | - | Ağırlık tablosu ve CM library kanıtı (I) | - |
| 58 | Minimum PO (bellek) | KISMEN | AS_MIN_PO_MEMORY (teyit), `min_po_by_memory.csv` | CPU bellek konfigürasyonu (B, ACIK #3) | PK-7 (veri bekler) |
| 59 | Lisans upgrade zinciri | YAPILDI | `licenses._step_rows`, `license_upgrades_V10.0.csv`; `tests/test_licenses_chain.py` | - | - |
| 60 | Migrasyon yolu (Siemens vs iç) | YAPILDI | `staged_path_from`, `version_note`, `analyze.STAGED_PATH`, roadmap `INTERNAL` | - | - |
| 61 | Update vs clean install (rol bazında) | KISMEN | `report.DIRECT_UPDATE_RULE`, roadmap `_phase1` "ES / OS PC'ler: temiz kurulum" | ES / OS server / client / PH rol tablosu yok (C) | PK-6 |
| 62 | Compile sırası (12 adım) | KISMEN | roadmap P1–P5 | NetPro compile, OS Project Editor, picture object generation, save / reorganize adımı yok (C) | PK-6 |
| 63 | Download etkisi | YAPILDI | `roadmap.download_impact`, rapor Ek tablosu; `tests/test_download_impact.py` | DL_NO HW değişimi / CPU FW bulgusuna bakmıyor (§3 R13); SFC + 410-5H ve F kombinasyonları MANUAL (karar bekliyor) | PK-6 |
| 64 | ES vs online AS | KISMEN | `site_checks` online_as; `parsers/loadrefs.parse_loadprot` var ama hiçbir yerde çağrılmıyor | ES tarafı son yükleme tarihi (LOADPROT.LOG) analize bağlı değil (C); online karşılaştırma (E) | PK-3 |
| 65 | ENG vs runtime OS | YAPILDI | CONS_ES_SERVER (copy), CONS_CLIENTS, `site_checks` os_run | Server kopyası yoksa (F) | - |
| 66 | Müşteriden istenecek veri | YAPILDI | `confirm.data_requests`; `test_data_requests_and_site_checks` | BATCH / RC / arşiv taşıma / siber güvenlik satırları eksik | PK-1 |
| 67 | Dry-run test planı | KISMEN | roadmap `_phase5` (FAT / SAT listesi), ACTIONS "dry-run" | AS / OS / F / haberleşme test case tablosu yok (C) | PK-6 |
| 68 | Saha doğrulama planı | YAPILDI | `confirm.site_checks`; `test_data_requests_and_site_checks` | - | - |
| 69 | Risk sınıfları | KISMEN | `readiness.finding_status` BLOCKER / RİSK / BİLGİ / VERİ YOK + Severity Y / O / D; NOT VERIFIED = Teyit listesi | HIGH / MEDIUM RİSK'te birleşik (eşdeğer, Düşük) | - |
| 70 | Güven HIGH / MEDIUM / LOW | KISMEN | `model.Confidence` HIGH / LOW; `CoverageRow.internal_conf` high / medium / low (yalnız kapsam satırı) | Bulgu modelinde MEDIUM yok: kullanıcı kararı (§6) | karar |
| 71 | Kaynak izlenebilirliği | YAPILDI | `Finding.sources`, Check `manual`, `docrefs.py`; QA `qa_source_paths` | - | - |
| 72 | Birincil Siemens kaynakları | YAPILDI | `report.REFERENCES` | - | - |
| 73 | Rapor formatı (47 bölüm) | KAPSAM DIŞI | `report.build_document` (Word müşteri yapısı) | CLAUDE.md "kısa" ilkesi; 47 bölüm alınmaz | - |
| 74 | Final hüküm + 6 boyut | KISMEN | `report.decision` (genel, 4 sonuç) + `readiness_dimensions` (6 boyut, yalnız full rapor) | Genel hüküm boyutlardan türemiyor (CONDITIONAL / INSUFFICIENT DATA genelde yok); rapor.json / index'te boyut yok (C) | PK-2 |
| 75 | Kritik davranış listesi | KISMEN | `confirm.FORBIDDEN`, `qa.py` QA_CHECKS + §3 testleri | §3'te "test yok / kod yok" satırları | PK-2, PK-6 |

## 2. 0A–0AT forensic locator (tek tek)

| Kod | Konu | Durum | Kanıt | Kalan (sınıf) | Paket |
|---|---|---|---|---|---|
| 0A | Kayıt şeması (INFORMATION … EXTERNAL_DATA_REQUIRED) | KISMEN | `CoverageRow` (expected / found / read / missing / external + dahili reason / conf) | FOUND_PATH, EXTRACTION_METHOD alanı yok; `coverage_json` tanımlı ama hiçbir dosyaya yazılmıyor (C) | PK-1 |
| 0B | Beklenen multiproject yapısı | YAPILDI | `discovery` (s7f / s7p / library / wincproj); `tests/test_discovery.py` | - | - |
| 0C | Arama stratejisi | YAPILDI | `source.py` (zip / iç içe / paket), tam path | - | - |
| 0D | STEP 7 proje verisi (sürüme duyarlı) | YAPILDI | `blockmap._TolerantParser`, `probes.py`, `yapi_tanisi.txt` | - | - |
| 0E | Block storage | YAPILDI | `parsers/subblk.py` (RawMemoFile, DB3 / DB4); `test_subblk_memo.py` | - | - |
| 0F | Symbol table | YAPILDI | `parsers/symbols.py`, BLK_SYMBOL_MISMATCH; `tests/test_symbols.py` | Kullanılmayan sembol (B, Düşük) | - |
| 0G | S7 source dosyaları | KISMEN | discovery marker `s7asrcom` / `.awl` / `.scl` (adet) | Block ↔ source eşleşmesi (B) | PK-3 |
| 0H | CFC verisi | KISMEN | ES_MAP runtime group, LOADREFS, PH chart sayısı | İçerik (B, DOTS önerilmez) | KAPSAM DIŞI (karar) |
| 0I | SFC verisi | YAPILDI | FB300 instance, SfcRtBase / ChartLst, "yok" koruması | Chart içeriği (B, L) | - |
| 0J | Master data library | YAPILDI | LIB_MASTERDATA_DIFF / DELETE; `tests/test_masterdata_diff.py` | - | - |
| 0K | HW Config ağacı, FW çözülemezse VERİ YOK | KISMEN | `hwtree.py` (station / rack / slot / modül), `LISTED_FW_UNKNOWN` | Submodule / interface (B) | PK-7 |
| 0L | PROFIBUS DP | KISMEN | `netze.py` TS_ADR (slot'tan türetmez) | Baud, master system (B) | PK-7 |
| 0M | PROFINET | KISMEN | hwtree PN modülleri | Device no, 1316787, topoloji (B / F) | PK-7 |
| 0N | NetPro | YAPILDI | `netpro.py`, 'Partner backup'ta'; `test_netpro_integration.py` | - | - |
| 0O | GSD dosyaları | KISMEN | `.gsd/.gse/.gsg` marker (discovery), GSD cihaz tipi | Kapsam satırı yok (A); S7Data\GSD backup'ta olmaz (D) | PK-1 |
| 0P | GSDML dosyaları | YOK | - | GSDML-*.xml marker + kapsam satırı (A) | PK-1 |
| 0Q | PDM | KISMEN | PDM_PARAM (.cfg), LIC_PDM_TAGS | hwtree PDM (B); kurulu PDM / EDD (G / J) | PK-7 |
| 0R | Entegre OS projesi konumu | YAPILDI | `discovery.os_projects`, `unmatched_os_copies`; `tests/test_os_only.py` | - | - |
| 0S | WinCC MCP | YAPILDI | `pick_wincc_build`, `_NOT_WINCC_MCP`, `wincc_role` | - | - |
| 0T | PDL | KISMEN | `@` kuralı, os_detail `pdl` | PCS7CustomPictures / üretilen ayrımı (B) | PK-4 |
| 0U | Block icon / template migration dosyaları | KISMEN | os_detail `block_icon_migration` | TemplateControl.cfg varlığı (A) | PK-4 |
| 0V | WinCC C fonksiyonları (library\*.fct vs aplib) | KISMEN | os_detail `scripts.c_function`, `wincc_scripts` | aplib ayrımı (B) | PK-4 |
| 0W | Global / bilgisayar-özel C action | YAPILDI | os_detail `STANDARD_PAS` (std / custom), bilgisayar adı ihmal | - | - |
| 0X | VBS (dosya + PDL gömülü) | KISMEN | os_detail `embedded` (OLE akış boyutu), `vbs_module` / `vbs_action` | Rapor Ek A sütunu gömülüyü yansıtmıyor (C) | PK-2 |
| 0Y | Tag / alarm / arşiv DB (okunamazsa sayı yok) | YAPILDI | `wincc_mdf` (canlı kayıt); `test_scan_not_validated_gives_no_counts`, `test_checks_use_counts_only_when_read` | - | - |
| 0Z | ArchiveManager konfigürasyonu | KISMEN | os_detail `archive`, ARCHIVES | Kapsam satırı yok (A) | PK-1 |
| 0AA | Runtime arşiv (yokluk BEKLENEN) | KISMEN | ARCHIVES (segment varsa) | "Beklenen yokluk" satırı (D) | PK-1 |
| 0AB | Process Historian | KISMEN | PH PC station, coverage 'Process Historian' | Sürüm / DB (F / G) | - |
| 0AC | Information Server | KISMEN | Müşteri sorusu | Tespit (F / G) | - |
| 0AD | PC station: ENGINEERED vs INSTALLED | KISMEN | NetPro PC station uygulamaları | INSTALLED eşlemesi (G); BATCH / RC / MS / Web kodları (B) | PK-7 |
| 0AE | Kurulu yazılım | KISMEN | `installed_sw.py` | Dış girdi (G) | - |
| 0AF | Windows / SQL | YAPILDI (saha maddesi) | `site_checks` win_sql | Değer (G / F) | - |
| 0AG | Lisanslar | KISMEN | `alm_keys.py` | Dış girdi (H) | - |
| 0AH | Proje dili / çok dilli metin | KISMEN | os_detail diller | ES proje dili (B) | PK-4 |
| 0AI | Plant Hierarchy | KISMEN | `parsers/plant_hierarchy.py` (AMDBase.db); `tests/test_plant_hierarchy.py` | 2. gerçek örnek (ACIK #1) | - |
| 0AJ | CMT / control module | YOK | - | Tip / instance kanıtı (B, L) | - |
| 0AK | BATCH (*.sbb / *.sbx) | YOK | `data_requests` batch_rc (yalnız soru) | Dosya marker + kapsam satırı (A) | PK-1 |
| 0AL | Route Control | YOK | Aynı soru | Marker (A; RC proje dosya adı kalıbı kaynakla teyit edilmeli) | PK-1 |
| 0AM | Müşteri library sınıflandırma | YAPILDI | `block_category`, `known_integrators.json`, `_SC` kuralı | ADD-ON / CUSTOMER ayrı etiket değil (Düşük) | - |
| 0AN | Custom block kaynak izi | KISMEN | author → integrators → XUTILS | Source dosyası adımı (B) | PK-3 |
| 0AO | Kanıt önceliği | KISMEN | Sürüm önceliği (`analyze._versions`), HW kesin (`quality.station_sure`) | Genel kural değil (Düşük) | - |
| 0AP | Dosya sistemi arama kuralı + makine okunur backup haritası | KISMEN | rapor.json `discovery` (projects / libraries / os_projects / block_folders / markers) | `backup_map` bölümleri (scripts, graphics, archive_configuration, batch / rc, unknown_files) yok (C) | PK-1 |
| 0AQ | Source-of-truth matrisi | KISMEN | Kapsam tablosu "Dış girdi gerekir mi" | Alt sistem satırları eksik (PK-1 ile kapanır) | PK-1 |
| 0AR | Her VERİ YOK'ta neden sınıfı | KISMEN | `CoverageRow.reason`, `classify_reason`, findings.json `reason_class`, os_detail `FieldStatus.reason_class` | `unknown.log` / Excel 'Analiz_Edilemeyenler', `quality.py` sınıf sayımı yok; QA `REASON_MISSING` yok (C) | PK-1 |
| 0AS | Backup türleri karıştırılmaz | KISMEN | Library OS (role library), OS-only girdi, Duplicator, diag; `test_unmatched_copy_is_partial_not_var` | Girdi türü etiketi (proje / MP / OS-only / library / diag / PC imajı) yok (C) | PK-1 |
| 0AT | Coverage tablosu sonuçlardan ÖNCE | KISMEN | `_readiness_section` (full rapor, sonda, katlı) | Tablo uyumluluk sonuçlarından önce değil; Word'de yok (C) | PK-2 |

## 3. Kritik davranış kuralları (75 + prompt içindeki "Never" cümleleri) ↔ test

Kapsam: **Kod** = davranış kodda var; **Test** = davranışı kilitleyen test; **QA** = çıktı metninde koruma (`qa.py` / `confirm.FORBIDDEN`).

| # | Kural | Kod | Test | QA / FORBIDDEN | Açık | Paket |
|---|---|---|---|---|---|---|
| R1 | Eksik değer uydurma | halef yalnız kaynaklı (`mlfb_info.successors`), boş değer '?' olmaz | `test_successor_csv_requires_source`, `test_successor_none_keeps_belirlenemedi` | `qa_placeholders` (PLACEHOLDER) | - | - |
| R2 | Bulunamadı ≠ desteklenmiyor | HW_RELEASED "bulunamadı, teyit"; CAS ad kalıbı LOW | `test_unlisted_module_no_forbidden_wording` | - | Genel QA kalıbı yok ("bulunamadı" + "desteklenmiyor" aynı cümlede) | PK-2 |
| R3 | Tespit edilmedi ≠ kullanılmıyor | `folder_read_gaps`, `_lm_status`, PDM kapsam cümlesi | `test_folder_read_gaps`, `test_lm_status_needs_full_export_coverage` | `qa_contra_logic_matrix`, `qa_contra_fsystem` | `quote_inputs` SFC / F / LM metni ve PDM cümlesi için doğrudan test yok | PK-2 |
| R4 | Discontinued ≠ uyumsuz | HW_DISCONTINUED Düşük, "hâlâ desteklenir" | `tests/test_checks_rules.py` (yalnız adet) | - | Şiddet / metin testi yok | PK-2 |
| R5 | Halef var diye değişim gerekmez | Halef yalnız Released'ta yoksa; saha arayüzü halefi ürün listesine girmez | `test_field_interface_successor_not_product_line`, `test_halef_rows_not_in_out_of_scope` | - | - | - |
| R6 | Standalone DB yok ≠ kullanılmıyor | `effective_instances`, `fb_without_interface`, BLK_UNUSED LOW | `test_blk_unused_soft_when_interface_missing`, `test_package_missing_dbt_warns_no_false_unused`, `test_multi_instance_effective_count_is_per_block` | - | - | - |
| R7 | Backup ≠ online PLC | `site_checks` online_as; Saha boyutu "Veri yetersiz" | `test_data_requests_and_site_checks`, `test_dimensions_states` | - | "AS'te yüklü / online" iddiası için QA kalıbı yok (Düşük) | PK-2 |
| R8 | ES WinCC ≠ çalışan server | `OsDiff.kind` os_pair / copy, `site_checks` os_run | `test_eng_srv1_is_not_master_copy` | - | - | - |
| R9 | Installed SW backup'tan kurulamaz | Software boyutu VERİ YOK, `data_requests` sw | `test_required_setups_without_installed_list_and_safety_matrix_not_guessed`, `test_no_export_means_none` | - | - | - |
| R10 | PROFIBUS adresi uydurma | TS_ADR doğrulanmadıysa boş; çıktıya girmez | `test_no_moduln2_interface_no_address`, `test_conflicting_values_empty`, `test_unvalidated_linkref_page_gives_no_address` | - | Çıktıda "DP adres" sütunu olmadığına negatif test yok | PK-2 |
| R11 | PROFINET topolojisi uydurma | Topoloji üretilmiyor | - | - | Negatif test yok (çıktıda topoloji / port bağlantısı yok) | PK-2 |
| R12 | Tag / alarm / archive tag / lisans tahmini yok | `wincc_mdf` doğrulanmadıysa sayı yok; PO okunamadı = 0 sayılmaz | `test_scan_not_validated_gives_no_counts`, `test_checks_use_counts_only_when_read`, `test_po_summary_line_unread_and_per_project` | - | - | - |
| R13 | CPU / library / interface / download doğrulanmadan "stop-free" deme | `download_impact` (STOP atanmaz, kaynaksız = MANUAL) | `test_mock_rows_complete_sourced_and_no_stop`, `test_unsourced_cpu_combinations_are_manual`, `test_410_fw_below_threshold_is_complete` | `confirm.FORBIDDEN` "AS STOP" | DL_NO HW_RELEASED / HW_CPU_* / CPU FW değişimini hesaba katmıyor; "kesintisiz" kalıbı QA'da yok | PK-6, PK-2 |
| R14 | Siemens şartı ile iç pratik karışmaz | roadmap `INTERNAL` = "genel prosedür (iç)", download kaynak sütunu | `test_no_library_is_no_with_internal_source`, `tests/test_roadmap.py` | - | - | - |
| R15 | Belirsizliği gizleme | Teyit listesi (`confirm.consolidate`), VERİ YOK | `tests/test_confirm_consolidate.py` | `qa_omitted_blocker`, `qa_contra_confirm_count` | - | - |
| R16 | VERİ YOK / müşteri girdisi açıkça yazılır | Kapsam tablosu, `data_requests` | `test_table_shape_and_language`, `test_qa_coverage_table_detects_inconsistency` | `qa_coverage_table` | - | - |
| R17 | "IEC 62443 uyumlu" deme (53) | Kod yazmıyor | - | - | QA yasak kalıbı yok | PK-2 |
| R18 | FW bilinmeyen modül "uyumlu / değişim gerekmiyor" sayılmaz (4) | `LISTED_FW_UNKNOWN`, `_summary_rows` | `test_match_fw_unknown_not_listed`, `test_released_all_ok_not_claimed_with_fw_unknown` | - | QA çelişki kontrolü yok (FW okunamadı + "Değişim gerekmiyor") | PK-2 |
| R19 | CPU 410 var diye TCiR varsayılmaz (5) | `_cpu_state` (H + FW ≥ V8.1) | `test_cpu410_fw_tcir`, `test_sfc_with_tcir_candidate_is_manual` | - | - | - |
| R20 | Farklı AS tek satıra katlanmaz (3) | station başına satır | `test_duplicate_as_word` | `qa_duplicate_as` | - | - |
| R21 | Haberleşme partneri varsayılmaz (17) | `comm_params.ST_PARTNER_UNKNOWN` | `tests/test_comm_params.py`, `test_comm_integration.py` | `qa_placeholders` ('?') | - | - |
| R22 | Eksik export = kullanılmıyor değildir (0) | LM / PDM kapsam kuralı | `test_lm_status_needs_full_export_coverage` | `qa_contra_logic_matrix` | PDM testi yok (R3 ile) | PK-2 |
| R23 | 0 script = tespit edilmedi (34) | os_detail notu "0 = dosya sisteminde tespit edilmedi" | - | - | Rapor Ek A / Excel 'Script' sütunu düz sayı | PK-2 |
| R24 | Windows çalışıyor diye platform desteklenir denmez (52) | Kod iddia etmiyor | - | - | QA kalıbı yok (Düşük) | PK-2 |
| R25 | Lisans adedi uydurma (54) | Lisans yalnız kanıttan / formdan; PO paketi formülü kaynaklı | `tests/test_licenses.py`, `test_offer_scenarios.py` | `qa_contra_station_counts` | - | - |
| R26 | Backup türleri karıştırılmaz (0AS) | OS-only, library OS, Duplicator | `test_unmatched_copy_is_partial_not_var` | `qa_os_only_assurance` | Girdi türü etiketi yok | PK-1 |
| R27 | Düzey 5–6 kanıt 1–3'ü ezmez (0AO) | Sürüm önceliği, `pick_wincc_build` | `test_v10_author_confirmed_but_not_family_when_others_older`, `test_pcs7_conflict_no_guess` | - | - | - |
| R28 | Kullanıcı çıktısında güven / neden etiketi yok (CLAUDE.md) | `CoverageRow.user_row` | `test_dimensions_in_demo_report_without_uncertainty_labels`, `test_os_detail_sheet_plain_status_and_no_internal_labels` | `confirm.FORBIDDEN`, `qa_forbidden_words`, `qa_coverage_table` | - | - |

**Özet:** 28 kuraldan 15'i test + kod ile kilitli; 13'ünde test, QA koruması veya kod eksik (R2, R3, R4, R7, R10, R11, R13, R17,
R18, R22, R23, R24 → PK-2 / PK-6; R26 → PK-1).

## 4. Kalanların ayrımı

**Backup'tan okunabilir (A / B / C) — iş bizde:**

| Konu | Sınıf | Gerçek örnek gerekir mi | Paket |
|---|---|---|---|
| Kapsam satırları (SFC, source, PROFIBUS, PROFINET, GSD / GSDML, PDM, script, PC station, arşiv, BATCH / RC, master data, CPU param, time sync, compile log) | A / C | Hayır (mevcut olgulardan) | PK-1 |
| forensic_coverage.json + backup_map, girdi türü etiketi, unknown.log / quality neden sınıfı | C | Hayır | PK-1 |
| Rapor 'Script' sütunu, kapsam tablosunun yeri, genel hüküm boyutlardan, QA korumaları | C | Hayır | PK-2 |
| LOADPROT.LOG bağlama (ES son yükleme), block ↔ source izi (s7asrcom) | C / B | Source: evet (yapı probe ile) | PK-3 |
| OS detayından bulgu: time sync, lifebeat, web, gömülü script, TemplateControl.cfg, aplib, üretilen picture, tag iç / dış, alarm öncelik | A / B / C | Kısmen (SSM, aplib) | PK-4 |
| Compile sırası, dry-run test planı, rol bazında update / clean install, DL_NO düzeltmesi | C | Hayır | PK-6 |
| CPU submodule / param, PB baud / master, PN device no, redundant I/O, PDM hwtree, TSAP, PC app kodları (BATCH / RC / MS / Web / IS), UDP / ISO tür kodu | B | **Evet** (.cfg + aynı backup çifti / yeni örnek) | PK-7 |
| CFC içeriği (DOTS), CMT | B | Evet; tersine çözme önerilmez | KAPSAM DIŞI (karar) |

**Dış veri gerekir (D–J) — araç yalnız istenecek veri / saha maddesi üretir (çoğu zaten var):** kurulu yazılım (G: `data_requests` sw),
ALM lisansı (H: alm), PH / IS sürümü (F / G: ph), Windows / SQL (G / F: `site_checks` win_sql), online AS (E: online_as), OS server
çalışan proje (F: os_run), F şifresi / F-monitoring (D / I: fsys), runtime arşiv verisi (D), GSD dosyası / üretici uyumu (D / J),
PDM kurulu sürüm / EDD (G / J), CM / özel PO ağırlıkları (I), siber güvenlik hardening (I), PC donanımı (D / I, kapsam dışı),
3. parti yazılım (G: compat). **Eksik madde:** siber güvenlik (I) ve arşiv taşıma kararı (I) için `data_requests` satırı → PK-1.

## 5. Paket planı (öncelik sırası; iki paket aynı dosyaya dokunmaz)

Ortak kurallar: stdlib; müşteri verisi teste / docs'a girmez (sentetik fixture: `_dbfwriter`, `tests/mock_customer.py`); kullanıcı
çıktısında harf kodu / KANIT / ÇIKARIM yok; yeni check = `checks.CHECKS`'e bir satır + `ACTIONS`; analiz yeni dosya İÇERİĞİ okursa
`collect.needed` güncellenir; her paket sonunda tam pytest + demo QA 0 HATA + mock müşteri e2e. Bitince `pcs7-reviewer`.

| PK | Hedef (madde) | Sahip dosyalar | Dokunmaz | Test (yeni dosya) | Kabul kriteri | İş | Paralel |
|---|---|---|---|---|---|---|---|
| PK-1 | Forensic kapsam tamamlama: 0, 0A, 0AP, 0AQ, 0AR, 0AS, 0O, 0P, 0Z, 0AA, 0AK, 0AL, 2, 21, 37, 53, 66 | `readiness.py` (`coverage_table`, `cov_facts`, `coverage_json`), `discovery.py` (`_MARKER_EXT` / `_MARKER_DIRS`: GSDML xml, .sbb / .sbx, girdi türü `input_kind`), `unknown.py` (neden sınıfı), `quality.py`, `confirm.py` (`data_requests` / `site_checks` yeni satırlar), `cli.py` (yalnız `forensic_coverage.json` + `backup_map.json` yazımı) | `report.py`, `excel_report.py`, `qa.py`, `checks.py`, `analyze.py`, `inventory.py` | `tests/test_forensic_coverage.py` | Kapsam tablosunda ≥ 24 alt sistem satırı (her biri Bulundu / Okundu / Eksik / Dış girdi); her non-Var satırda dahili sınıf; JSON'lar yazılıyor ve müşteri adı / yol içermiyor (`mask_path`); unknown.log satırında sınıf; `qa_coverage_table` yeşil; envanter = rapor | M | PK-2, PK-3, PK-4, PK-6 ile paralel |
| PK-2 | Çıktı davranış korumaları + genel hüküm: 34 / R23, 74, 0AT, R2–R4, R7, R10, R11, R13 (metin), R17, R18, R24 | `report.py` (Ek A 'Script dosyası' + gömülü action notu; kapsam özeti 'Hazırlık boyutları' öncesine; `overall_verdict` boyutlardan: Hazır / Mühendislik aksiyonuyla / Donanım değişimiyle / Koşullu / Hazır değil / Veri yetersiz; rapor.json `dimensions`), `excel_report.py` (OS_WinCC 'Script' başlığı + not), `qa.py` (yeni: `qa_claims` 62443 / kesintisiz / "Windows destekli", `qa_contra_fw_unknown`, `qa_contra_not_found_unsupported`), `index_page.py` (boyut satırı) | `readiness.py`, `confirm.py`, `checks.py`, `roadmap.py`, `analyze.py` | `tests/test_behavior_guards.py` (R2, R3 quote_inputs + PDM, R4, R10, R11, R17, R18, R23, R24 negatif / pozitif) | Word yapısı (Tablo 1–6) değişmez; genel hüküm `decision()` ile çelişmez (blocking = Hazır değil); QA yeni kontroller demo + mock'ta 0 HATA, bozuk fixture'da HATA | M | Paralel (PK-1'in eklediği satırları tablo zaten genel çizer) |
| PK-3 | ES tarafı kanıt: 64 (LOADPROT son yükleme / hata sayısı, AS başına), 7 / 8 / 0G / 0AN (s7asrcom source ↔ FB: önce yapı probe'u, ad eşleşmesi yalnız kanıtla) | `analyze.py` (`_analyze_loadprot`, `_analyze_sources`; `an.loadprot`, `BlockFolderResult.source_fbs`), `parsers/loadrefs.py`, yeni `parsers/s7sources.py`, `probes.py` (source yapı prob'u), `collect.py` (`needed`), `inventory.py` (Bloklar 'Source' sütunu) | `readiness.py`, `report.py`, `checks.py`, `confirm.py`, `roadmap.py` | `tests/test_loadprot_wiring.py`, `tests/test_s7sources.py` | LOADPROT tarih aralığı / hata sayısı analizde ve envanterde; paket = orijinal (`fark`); source eşleşmesi yalnız ad + tip birebir ise, aksi boş; BLK_CUSTOM source var / yok sayısı | M (source: L, gerçek yapı bekler) | Paralel; PK-1 `an.loadprot` alanını `getattr` ile okur (sözleşme: dict {as_label: {first, last, errors}}) |
| PK-4 | OS detayından bulgu: 29, 30, 32, 35, 36, 42, 44, 45, 46 (WinCC), 0T, 0U, 0V, 0AH | `checks.py` (yeni tek satırlık check'ler: `OS_TIME_SYNC`, `OS_LIFEBEAT`, `OS_WEB_OPTION`, `OS_EMBEDDED_SCRIPT`, `OS_TEMPLATE_CONTROL`; `OS_` öneki → `dimension_of` os) + `ACTIONS`, `parsers/os_detail.py` (TemplateControl.cfg, aplib, üretilen picture = picture tree'de PH area adı, tag iç / dış) | `report.py`, `readiness.py`, `roadmap.py`, `analyze.py`, `inventory.py` | `tests/test_os_checks.py` | Her check kaynaklı manual bölümü veya `-`; kanıt yoksa NotChecked (bulgu değil); envanter 'OS detayı' ile aynı sayılar; mevcut os_detail testleri yeşil | M | Paralel |
| PK-6 | Prosedür: 61, 62, 67, 13, R13 | `roadmap.py` (compile sırası 12 adım, `dry_run_plan(an)` AS / OS / F / haberleşme test case tablosu, `install_mode_rows(an)` ES / OS server / client / PH, `download_impact` DL_NO yalnız HW_RELEASED / HW_CPU_* / HW_CPU410_FW_TCIR bulgusu yoksa, aksi MANUAL) | `report.py`, `checks.py`, `readiness.py` | `tests/test_roadmap_procedure.py` (+ `test_download_impact.py`'ye ek test yok, yeni dosyada) | Her adım Siemens kaynaklı ya da "genel prosedür (iç)"; DL_NO + HW değişimi kombinasyonu MANUAL; yol_haritasi.html'de iki yeni tablo; mevcut download testleri yeşil | S–M | Paralel |
| PK-7 | HW derinliği (gerçek veri bekler): 3, 5, 6, 17 TSAP, 18 tür kodu, 19, 20, 23, 25, 27 / 47 app kodları, 58, 0K, 0L, 0M, 0Q, 0AD | `parsers/hwtree.py`, `parsers/netze.py`, `parsers/netpro.py` (`APP_KINDS`), `hw_view.py`, `data/hw_codes.json`, `probes.py`'ye dokunmaz (PK-3'te) → kendi `tools/hw_probe_*.py` | PK-1…PK-6 dosyaları | `tests/test_hw_depth.py` (sentetik, kod gerçek örnekte doğrulandıktan sonra) | Her yeni kod `hw_codes.json`'da "doğrulandı" kaydıyla; doğrulanmamış kod çıktıya girmez | L | Gerçek .cfg + backup çifti / yeni paket gelene kadar başlamaz (ACIK #3) |

Sıra önerisi: PK-2 (R-açıkları, en yüksek getiri, S–M) ∥ PK-1 ∥ PK-6 ∥ PK-4 → PK-3 → PK-7 (veri gelince).

## 6. Belirsizlik dili ↔ promptun güven istekleri (karar bekliyor)

CLAUDE.md "Belirsizlik dili": kullanıcı çıktısında KANIT / ÇIKARIM / güven etiketi yok; doğrulanmamış her şey "Teyit edilecek noktalar"a.
Prompt her satırda HIGH / MEDIUM / LOW + VERİ YOK sınıfı ister. Bugün: güven ve sınıf yalnız dahili (`CoverageRow.internal()`,
findings.json `reason_class`, os_detail `FieldStatus`); kullanıcı tablosunda "Bulundu / Okundu / Dış girdi" düz metin (etiket değil).
`model.Confidence` hâlâ ikili (HIGH / LOW); MEDIUM'u bulgu modeline almak kullanıcı kararı ister (FAZ 1A istisnası). PK-1 yalnız dahili
JSON'u genişletir, kullanıcı metni değişmez.
