# Siemens iç AI promptu ↔ araç kapsamı (PROMPT_KAPSAM)

Tarih: 2026-12-16 · HEAD `8d7d91f` (+ PK-1b etiketi, çalışma ağacında). Önceki pass `100da74`; bu sürüm 2, 13, 32, 35, 42, 44, 45, 53, 64, 66,
74, 75 / R13, 0U, 0AP, 0AR, 0AS maddelerini koda ve teste bakarak yeniden işaretler (kanıt: fonksiyon / check adı ve test adı).
Tam `pytest` yeşil (1753 geçti, 2 atlandı).
Kaynak: kullanıcının verdiği "PCS 7 migration / upgrade analiz mühendisi" promptu (bölüm 0–75 + 0A–0AT backup forensic locator), hedef
PCS 7 V10.0 SP2. Müşteri verisi yok.
Kısa liste: `docs/PROMPT_CHECKLIST.md`. Paket kuyruğu: `docs/GECE_PLANI.md` (#10–#16). İlgili: `docs/COVERAGE.md`, `docs/ACIK_ISLER.md`.

**Durum:** YAPILDI (backup'tan okunabilen kısmı kodda + testte) / KISMEN / YOK / KAPSAM DIŞI (bilinçli, neden yazılı).
**Neden sınıfı (kalan kısım için, prompt 0AR):** A beklenen ama bulunamadı · B bulundu, okuyucu anlamıyor · C kısmen çıkarıldı ·
D normalde proje backup'ında yok · E online PLC · F çalışan OS server / PC · G ES / PC yazılım envanteri · H ALM · I müşteri dokümanı ·
J 3. parti üretici. **A / C = backup'tan okunabilir, iş bizde (araçla kapanabilir: §6 (a)); B = gerçek örnek gerekir; D–J = dış veri
gerekir** (araç yalnız "istenecek veri" / "saha doğrulama" maddesi üretir). **Paket** = §5'teki PK-n.

## 0. Önceki sürümden bu yana kapanan maddeler (koda bakılarak teyit)

| Madde | Kapanış | Kanıt (kod / test) |
|---|---|---|
| 4 / §6-a FW bilinmeyen modül 'listede' sayılmaz | `9f7cfad` | `released_modules.MatchStatus.LISTED_FW_UNKNOWN`, `checks.hw_released` (fw_unknown LOW + teyit), `report._released_all_ok`; `test_match_fw_unknown_not_listed`, `test_hw_released_fw_unknown_separate_low_finding`, `test_released_all_ok_not_claimed_with_fw_unknown` |
| 15 / 24 / §6-b SFC / F / LM "yok" yalnız tüm klasörler sağlıklıysa | `9f7cfad` | `readiness.folder_read_gaps`, `quote_inputs`; `test_quote_inputs_absence_claimed_only_with_healthy_folders` (SFC / F-System / LM; `100da74` ile eklendi) |
| §6-c PDM "kullanılmıyor" kapsamı | `9f7cfad` | `report._version_bullets`; `test_pdm_unused_claim_needs_export_coverage` (`100da74`) |
| §6-d Logic Matrix "kullanılmıyor" | `9f7cfad` | `analyze._lm_status` (export'lar tüm server / single / ES projelerini kapsamalı); `test_lm_status_needs_full_export_coverage` |
| §6-e BLK_UNUSED multi-instance | `9f7cfad` | `analyze.fb_without_interface`, `checks.blk_unused` LOW + teyit; `test_blk_unused_soft_when_interface_missing`, `test_fb_without_interface_counts_only_non_siemens` |
| 55 / 56 / 38 AS / OS PO, archive tag envanterde | `dbd1e3a` | envanter 'Mevcut durum'; `test_current_state_license_po_single_source`, `test_po_summary_line_unread_and_per_project` |
| 27–46 OS detayı (PDL, script, gömülü action, dil, time sync, picture tree, lifebeat, web, kullanıcı, alarm, arşiv) | `9f7cfad` + `dbd1e3a` + `100da74` | `parsers/os_detail.py`, envanter 'OS detayı'; 5 OS check (`checks.py`: OS_PICTURE_TREE_PH, OS_TIME_SYNC, OS_CUSTOM_PDL_SCRIPT, OS_LANG_MISMATCH, OS_CONN_TYPES); `tests/test_os_detail.py`, `tests/test_os_checks.py` |
| 0 / 0AT kapsam tablosu, 0AR neden sınıfı (dahili) | `5a2c326` + `100da74` | `readiness.coverage_table` (29 alt sistem), `_forensic_rows`, `CoverageRow.reason`, `REASON_CLASSES`, `classify_reason`; QA `qa_coverage_table`; `tests/test_coverage_table.py`, `tests/test_forensic_coverage.py` |
| 0 / 0A / 0O / 0P / 0Z / 0AA / 0AK / 0AL / 0AQ / 0AS / 21 forensic kapsam satırları (PK-1) | `100da74` | `readiness.forensic_coverage` → `forensic_coverage.json` (cli yazar); discovery marker'ları `gsdml`, `batch` (.sbb / .sbx), `routecontrol`, `loadprot`; `input_kind_of`; `test_at_least_24_subsystems_with_internal_class`, `test_forensic_json_shape_and_privacy`, `test_markers_gsdml_batch_rc_loadprot`, `test_input_kinds_by_reason` |
| 66 İstenecek veri, 68 saha planı | `5a2c326` + `100da74` | `confirm.data_requests` (batch_rc, archive_move yeni), `confirm.site_checks`; `test_data_requests_and_site_checks`, `test_data_requests_new_rows` |
| 63 Download etkisi AS başına | `36b0eec` + `100da74` | `roadmap.download_impact` (NO / CHANGES / COMPLETE / TCiR / MANUAL; STOP hiçbir kurala atanmaz); DL_NO yalnız HW bulgusu yoksa (`_HW_CHANGE_CHECKS`, `hw_hits` → MANUAL); `tests/test_download_impact.py` |
| 14 / 0J Master data ↔ AS | `36b0eec` | `checks.lib_masterdata_diff` (`LIB_MASTERDATA_DIFF`), `analyze.masterdata_diff`; `tests/test_masterdata_diff.py` |
| 74 6 boyutlu hüküm | `36b0eec` + `100da74` (kısmen) | `report.readiness_dimensions`, `dimension_of`, `verdict_state` (boyutlardan en kötü durum); rapor.json / index 'readiness'; `test_verdict_*`, `test_rapor_json_and_index_carry_dimensions` |
| R2–R4, R7, R10, R11, R17, R18, R23, R24, 34: çıktı korumaları (PK-2) | `100da74` | `report.os_script_summary` (Ek A / Excel 'Script': gömülü action + 'okunamadı'), `verdict_state`, `qa.qa_claims` (R4 / R7 / R17 / R24), `qa_contra_not_found_unsupported` (R2), `qa_contra_fw_unknown` (R18); `tests/test_behavior_guards.py` |
| 64 LOADPROT bağlama (PK-3, analiz + envanter) | `100da74` | `analyze.collect_loadprot` → `an.loadprot` (`loadprot_by_label`); envanter 'Yükleme' satırı; `probes.source_probe` (s7asrcom yapı prob'u); `tests/test_loadprot_wiring.py` |
| 61 / 62 / 67 PC kurulum, compile sırası, dry-run (PK-6) | `100da74` | `roadmap.install_mode_rows`, `compile_sequence` (12 adım), `dry_run_plan` (AS / OS / F / haberleşme); yol_haritasi.html'de üç tablo; `tests/test_roadmap_procedure.py` |
| 2 / 13 / 32 / 44 / 45 / 53 / 66 / 74 / 75 / 0U / 0AP / 0AR / 0AS (PK-1 / 2 / 4 / 6 kalanı) | `8d7d91f` + PK-1b | MP dışı proje etiketi (`discovery.project_label` → `report._as_rows` MP sütunu + `_version_bullets`, envanter 'Projeler' Multiproject sütunu); `driver_compile_lines`; OS_TEMPLATE_CONTROL / OS_WEB_OPTION / OS_USER_ADMIN (+ OS_TAG_KIND, OS_LIFEBEAT); `data_requests` 'hardening'; `_decision_base(an, state)`; `qa.py` R13 kalıbı; `readiness.backup_map`; `qa_reason_missing`; 'Analiz_Edilemeyenler'; `BACKUP_KINDS` | `test_standalone_project_label`, `test_report_standalone.py`, `test_appendix_has_driver_and_loadprot_lines_only_when_data`, `test_os_checks.py`, `test_cyber_row_has_no_compliance_claim`, `test_verdict_*`, `test_r13_*`, `test_backup_map_sections_and_privacy`, `test_qa_reason_missing`, `test_pc_image_kind_and_label_set` |

## 1. Bölüm bölüm (0–75)

Kanıt sütununda önce fonksiyon / check, sonra test. "Kalan" = YAPILDI dışı kısım; sınıf = neden sınıfı.

| # | Prompt | Durum | Kanıt | Kalan (sınıf) | Paket |
|---|---|---|---|---|---|
| 0 | Backup forensics FOUND / PARTIAL / MISSING / NOT PARSABLE | YAPILDI | `readiness.coverage_table` (29 satır), `_forensic_rows`, `backup_coverage`, `forensic_coverage.json`, `unknown.py` (`[sınıf: …]`); `test_forensic_coverage.py`, `test_table_shape_and_language`, `test_missing_netpro_changes_row` | Satırlar tam; 'Kısmen' satırlarının kalanı ilgili alt sistem maddelerinde (5, 6, 17, …) | - |
| 1 | PCS 7 sürümü, çoklu gösterge, çelişki | YAPILDI | `analyze._versions`, `pcs7_family_source`, `probes.version_probe`; `test_pcs7_conflict_no_guess`, `test_v10_author_confirmed_but_not_family_when_others_older`, `test_station_record_gives_family_low_confidence` | Kurulu sürüm teyidi (G) | (b) dış |
| 2 | Multiproject / proje yapısı, orphan, boş program, çift proje | YAPILDI | `discovery`, aynı .s7p en yeni mtime, `blockmap.orphan_s7h`, "(boş S7 program)"; `discovery.standalone_projects` / `project_label` → rapor AS envanteri MP sütunu + 'Proje bilgileri' maddesi, envanter 'Projeler'; eski kopyalar (`an.stale_dirs`) hariç; `tests/test_discovery.py`, `test_standalone_project_label`, `test_report_standalone.py` | MP üyeliği .s7f içeriğinden okunmuyor (klasör içerme kuralı; biçim bilinmiyor) | - |
| 3 | AS envanteri | KISMEN | `parsers/hwtree.py`, `hwconfig.py`, `hw_view.py`, envanter 'Arayüzler'; `tests/test_hwtree.py`, `test_hw_integration.py` | CPU arayüz submodule'leri (X5 / X8, port) (B, gerçek örnek) | (b) gerçek örnek |
| 4 | Released Modules durumları | YAPILDI | `MatchStatus` (listede / FW listede yok / FW okunamadı / bulunamadı), HW_RELEASED, HW_RELEASED_DROPPED, HW_DISCONTINUED, `ACCESSORIES`; `test_match_fw_unknown_not_listed` | RESTRICTIONS (not sütunu) ayrı durum değil (C, Düşük) | karar (Düşük) |
| 5 | CPU özel (FW, bellek, local data, bağlantı, TCiR, complete download) | KISMEN | HW_CPU410_FW_TCIR, HW_CPU_PRE_0499, HW_CPU_EXT_DRIVER_FW, HW_CPU_INT_PN, HW_CPU_PROPS (teyit), `download_impact`; `test_cpu410_fw_tcir` | CPU parametreleri (bellek, local data, clock, OB85) eşlenmedi: .cfg + aynı backup çifti gerekir (B, ACIK #3) | (b) gerçek örnek |
| 6 | CPU_RT / local data / bellek | KISMEN | `subblk` LOCDATALEN, HW_CPU_RT_SFC78, BLK_FC_SIZE | CPU'daki local data ayarı (B), priority class toplamı (E) | (b) gerçek örnek; E dış |
| 7 | Block envanteri | YAPILDI | `parsers/subblk.py`, envanter 'Bloklar' / 'Blok detayı', BLK_KNOW_HOW, BLK_FC_SIZE; `tests/test_subblk.py`, `test_subblk_memo.py` | Block bazında kaynak var mı (B; `source_fbs` yok) | (b) gerçek örnek |
| 8 | Custom block (author, kaynak, know-how, CFC kullanımı) | KISMEN | BLK_CUSTOM, `subblk.block_category`, `known_integrators.json`, `parsers/xutils.py`, `pricing.fb_sets`; `tests/test_custom_fb_count.py`, `test_xutils.py` | s7asrcom source ↔ FB eşlemesi (B; `parsers/s7sources.py` yok); CFC içinde kullanan chart (B, DOTS: önerilmez) | (b) gerçek örnek |
| 9 | Library analizi, karışık sürüm | YAPILDI | `subblk.classify_author`, LIB_MIXED_VERSIONS, `DRVPCS7` / `AdvLibIL` / `RED_IO52` tanıma; `tests/test_siemens_authors.py` | Resmi author kodu listesi yok (I) | (b) dış |
| 10 | Interface değişiklikleri | YAPILDI | LIB_INTERFACE + `data/block_changes_V10.0SP2.csv`, download etkisine bağlı (`download_impact`) | - | - |
| 11 | Legacy PCS 7 Library | YAPILDI | LIB_PCS7_V71, LIB_LEGACY_AUTHOR, LIB_STD_LIB | DRIVER71 sınıfı kullanıcı kararı bekliyor (I) | (b) karar |
| 12 | APL migrasyonu | YAPILDI | LIB_APL_V8, LIB_APL_MULTI_AS, LIB_APL_BASIS_PAIR; `test_apl_v8_severity_follows_multi_as_rule` | - | - |
| 13 | Channel / driver block'ları | YAPILDI | LIB_MASTERDATA_DELETE, IM_DRV, BLK_PA_CPU_MANUAL; `tests/test_im_drv_instance.py`; `compile_sequence` adım 6 "Generate module drivers"; `report.driver_compile_lines` (Ek A 'Driver generator / complete compile etkisi'); `test_appendix_has_driver_and_loadprot_lines_only_when_data` | - | - |
| 14 | Master data library | YAPILDI | LIB_MASTERDATA_DELETE, LIB_MASTERDATA_DIFF; `test_version_diff_and_apl_only_listed`, `test_missing_library_is_not_checked_class_a` | - | - |
| 15 | SFC | YAPILDI | LIB_SFC, LIB_RESERVED_NUMBERS, SFC_VISU, FB300 instance, SfcRtBase / ChartLst, "yok" yalnız sağlıklı okumada; `test_sfc_is_complete_with_manual_source` | SFC chart içeriği (B, L) | (b) gerçek örnek |
| 16 | CFC | KISMEN | runtime group (ES_MAP), PH chart sayısı, LOADREFS chart listesi; `tests/test_loadrefs.py`, `test_chart_counters.py` | Chart içeriği / custom block kullanan chart (B, DOTS: tersine çözme önerilmez, ACIK #12) | KAPSAM DIŞI (karar) |
| 17 | Haberleşme block'ları | KISMEN | COMM_STD, `parsers/comm_params.py` (ID / R_ID, rol, TCON_PAR IP / port / tür); `tests/test_comm_params.py` | TSAP, genel TCON rolü (B) | (b) gerçek örnek |
| 18 | NetPro | YAPILDI | `parsers/netpro.py`, `netpro_view`, COMM_ID_CONFLICT, COMM_PEER_*, COMM_HIDDEN; `tests/test_netpro*.py` | UDP / ISO-on-TCP tür kodu gerçek veride görülmedi (B) | (b) gerçek örnek |
| 19 | PROFIBUS | KISMEN | `parsers/netze.py` TS_ADR (türetme yok, çıktıya girmez: karar); `test_no_moduln2_interface_no_address`, `test_conflicting_values_empty` | Baud / master system no (B) | (b) gerçek örnek |
| 20 | PROFINET | KISMEN | HW_CPU_INT_PN, HW_ET200SP_IM, hwtree PN modülleri | IO system kodu 1316787 / device no (B); topoloji (B / F) | (b) gerçek örnek |
| 21 | GSD / GSDML | YAPILDI | HW_GSD_3RD_PARTY, `Station.gsd`, discovery `.gsd/.gse` marker, kapsam satırları `gsd` / `gsdml` (`_forensic_rows`) | V10 uyumu (J) | (b) dış (J) |
| 22 | IM / ET 200 | YAPILDI | hwtree + Released eşleşmesi, HW_ET200SP_IM | - | - |
| 23 | Redundant I/O | KISMEN | `RED_IO52` author (library) | HW'den redundant modül çifti (B) | (b) gerçek örnek |
| 24 | F-System (kanıtsız "F yok" deme) | YAPILDI | LIB_F_SYSTEM, HW_F_EXPORT_MISSING, `f_driver_instances`, `quote_inputs`, QA `qa_contra_fsystem`; `test_f_system_blocks_tcir_but_not_complete`, `test_quote_inputs_absence_claimed_only_with_healthy_folders` | F şifresi / F-monitoring time (D / I: `data_requests` fsys) | (b) dış (D / I) |
| 25 | PDM | KISMEN | `.cfg` PDM_PARAM, LIC_PDM_TAGS, kapsamlı PDM cümlesi; `test_parse_cfg_pdm_and_non_f`, `test_pdm_tags`, `test_pdm_unused_claim_needs_export_coverage` | hwtree yolunda PDM yok (B); kurulu PDM / EDD (G / J) | (b) gerçek örnek; dış |
| 26 | Add-on'lar | KISMEN | `data/required_setups.json`, LIB_MODBUS_TCP, LIB_LOGIC_MATRIX; `test_required_setups_from_authors_features_and_installed` | TeleControl / PowerControl / CEMAT / APG kalıbı (kaynaklı author kodu yok: I / G) | (b) dış (I / G) |
| 27 | OS mimarisi | KISMEN | `parsers/wincc_role.py`, `readiness.pc_station_evidence`, `analysis_station_counts`; `tests/test_pc_stations.py`, `test_role_consistency.py` | Web / IS / MS / BATCH / RC PC station uygulama kodu (B, gerçek örnek) | (b) gerçek örnek |
| 28 | OS sürümü | YAPILDI | `discovery.pick_wincc_build`, OS_MIGRATION_VOLUME, os_detail `saved_with`; `tests/test_mcp_signature.py` | - | - |
| 29 | OS Project Editor | KISMEN | TRANSFER.LOG compile seçenekleri, os_detail `ssm_config` varlığı | SSM/Ssm.cfg biçimi çözülmedi (B) | (b) gerçek örnek |
| 30 | PDL sınıfları | KISMEN | `parsers/wincc.py` + os_detail `pdl` (total / system / standard / custom / faceplate / typicals, boyut, son kaydeden sürüm); `test_os_detail_full_folder` | "Üretilen" (PH area) ve "değiştirilmiş standart" ayrımı (B) | (b) gerçek örnek |
| 31 | Proje / PDL dili | KISMEN | os_detail `languages`, `default_language`, `alarm_languages`, OS_LANGUAGE, OS_LANG_MISMATCH | ES (STEP 7) proje dili (B) | (b) gerçek örnek |
| 32 | Faceplate'ler, TemplateControl.cfg | YAPILDI | os_detail `faceplates` (apl / f / lm / sfc / custom: `apply_custom_faceplates`), OS_TEMPLATE_CONTROL (varlık; kanıt yoksa bulgu yok); `test_custom_faceplate_exact_match`, `test_template_control_presence_only` | - | - |
| 33 | Block icon / picture object | YAPILDI | os_detail `block_icon_migration` (WScripts/PCS7BlockIconMigration.*), roadmap `_phase4` | - | - |
| 34 | OS script'leri (0 = tespit edilmedi) | YAPILDI | `parsers/wincc_scripts.py`, WINCC_SCRIPT_RISK, os_detail `scripts` + `embedded`; `os_script_summary` (Ek A / Excel 'Script': gömülü action sayılır, okunamayan 'okunamadı'); `test_script_cell_counts_embedded_pdl_actions`, `test_script_cell_unread_and_missing_summary_are_stated`, `test_script_columns_are_not_bare_numbers` | DLL / OCX yalnız mdf probe'da (B) | (b) gerçek örnek |
| 35 | OS tag'leri | KISMEN | `wincc_export`, `wincc_mdf` MCPTVARIABLEDESC (canlı kayıt); `test_real_table_names_mapped_and_live_rows_used`; OS_TAG_KIND (iç / dış sayısı yalnız okunduysa, aksi NotChecked): `test_tag_kind_not_checked_until_split_read` | `MCPTVARIABLEDESC` bağlantı sütunundan iç / dış ayrımı okuyucuda yok (B, gerçek örnek) | (b) gerçek örnek |
| 36 | Alarm Logging | KISMEN | os_detail `alarm` (class / type / group / block / message) | Öncelik, Smart Alarm Hiding, MsgLock (B) | (b) gerçek örnek |
| 37 | Tag Logging / arşiv | YAPILDI | ARCHIVES, `wincc.archive_files`, os_detail `archive`, kapsam satırları `archive_cfg` / `runtime_archive`, `data_requests` `archive_move` | Runtime veri (D) | (b) dış (D) |
| 38 | Archive tag lisansı | YAPILDI | LIC_ARCHIVE_TAGS, envanter 'Mevcut durum' | INSTALLED karşılaştırması (H) | (b) dış (H) |
| 39 | Process Historian | KISMEN | PH PC station (NetPro), CAS_PH, coverage 'Process Historian', `data_requests` ph | Sürüm / DB / tarihsel veri (F / G) | (b) dış (F / G) |
| 40 | Information Server | KISMEN | `report` BATCH / RC / IS sorusu, `data_requests` ph | Tespit (F / G) | (b) dış (F / G) |
| 41 | OS redundancy, ENG ↔ server | YAPILDI | CONS_ES_SERVER, WINCC_DIFF, `OsDiff.kind`; `test_eng_srv1_is_not_master_copy` | Server kopyası yoksa (F) | (b) dış (F) |
| 42 | Lifebeat | KISMEN | os_detail `options.lifebeat` (LBM_INFO var / yok, PARTIAL), `site_checks` lifebeat; OS_LIFEBEAT (var / yok / okunamadı): `test_lifebeat_present_absent_unread` | İzlenen cihaz listesi okunmuyor (B) | (b) gerçek örnek |
| 43 | OPC / OpenPCS 7 | YAPILDI | OS_OPC, OPC_3RD_PARTY, `analyze._OPC_PC_RE`, os_detail `opc_ua_config`; OS_CONN_TYPES | - | - |
| 44 | Web Option | YAPILDI | os_detail `web_navigator`, OS_WEB_OPTION (iz ↔ ister formu `web_server`); `test_web_option_vs_isterler` | - | - |
| 45 | Kullanıcı yönetimi | YAPILDI | os_detail `users` (PW_USER / PW_AREA / PW_PERM sayısı; şifre okunmaz), OS_USER_ADMIN (kullanıcı / grup ayrımı okunduysa); `test_user_admin_counts_no_password` | - | - |
| 46 | Zaman senkronizasyonu | KISMEN | os_detail `time_sync`, OS_TIME_SYNC (WinCC kısmı), `site_checks` time | CPU / CP / NetPro time-of-day (B) | (b) gerçek örnek (AS, PK-7) |
| 47 | PC station rolleri | KISMEN | `netpro.PcStation.apps` (WinCC Appl. / Ref. / PH + ada göre client / standby) | BATCH / RC / MS / Web / IS kodları (B); ENGINEERED ↔ INSTALLED eşlemesi (G) | (b) gerçek örnek; dış (G) |
| 48 | Kurulu SIMATIC yazılımı | KISMEN | `parsers/installed_sw.py`, `data_requests` sw; `test_no_export_means_none` | Export yoksa VERİ YOK (G, doğru davranış) | (b) dış (G) |
| 49 | OS / SQL uyumu | KISMEN | `site_checks` win_sql, rapor genel metni [1, 4.3] | Gerçek sürüm (G / F) | (b) dış (G / F) |
| 50 | PC donanımı | KAPSAM DIŞI | IPC spec ekipte | (D / I) | - |
| 51 | Ağ adaptörü power saving | YAPILDI | `site_checks` nic | Değer sahada (F) | (b) dış (F) |
| 52 | Sanallaştırma | YAPILDI | `site_checks` virt, ister formu | Değer sahada / müşteride (I) | (b) dış (I) |
| 53 | Siber güvenlik (IEC 62443 uyumlu deme) | YAPILDI | QA R17 kalıbı (`qa_claims`, `CLAIM_R17`) + test; `confirm.data_requests` 'hardening' satırı (uyum iddiası yok); `test_cyber_row_has_no_compliance_claim` | İçerik: hardening durumu (I) | (b) dış (I) |
| 54 | Lisans REQUIRED vs INSTALLED | KISMEN | `licenses.build_view`, `parsers/alm_keys.py`, ister 'Mevcut lisanslar', `data_requests` alm | INSTALLED yalnız ALM export / form (H) | (b) dış (H) |
| 55 | AS RT PO | YAPILDI | `po_count.as_po_meldom`, envanter | 2. projede teyit (gerçek veri) | (b) gerçek örnek |
| 56 | OS RT PO | YAPILDI | `Info.LicCount`, envanter | - | - |
| 57 | Condition Monitoring / özel PO | YOK | - | Ağırlık tablosu ve CM library kanıtı (I) | (b) dış (I) |
| 58 | Minimum PO (bellek) | KISMEN | AS_MIN_PO_MEMORY (teyit), `min_po_by_memory.csv` | CPU bellek konfigürasyonu (B, ACIK #3) | (b) gerçek örnek |
| 59 | Lisans upgrade zinciri | YAPILDI | `licenses._step_rows`, `license_upgrades_V10.0.csv`; `tests/test_licenses_chain.py` | - | - |
| 60 | Migrasyon yolu (Siemens vs iç) | YAPILDI | `staged_path_from`, `version_note`, `analyze.STAGED_PATH`, roadmap `INTERNAL` | - | - |
| 61 | Update vs clean install (rol bazında) | YAPILDI | `install_mode_rows` (ES / OS server / OS client / PH; `DIRECT_UPDATE_RULE`), `test_install_mode_rows` (`tests/test_roadmap_procedure.py`) | - | - |
| 62 | Compile sırası (12 adım) | YAPILDI | `roadmap.compile_sequence` (12 adım; NetPro, HW, OS Project Editor, picture object, save / reorganize dahil; sıra iç prosedür, kaynaklı kısımlar Readme); `test_compile_sequence_has_twelve_steps_with_sources`, `test_compile_sequence_marks_inapplicable_steps` | - | - |
| 63 | Download etkisi | YAPILDI | `roadmap.download_impact` (DL_NO yalnız HW bulgusu yoksa; HW bulgusu varsa MANUAL), rapor Ek tablosu; `tests/test_download_impact.py` | SFC + 410-5H ve F kombinasyonları MANUAL (kaynaklı kural yok: karar) | (b) karar |
| 64 | ES vs online AS | KISMEN | `site_checks` online_as; `an.loadprot` (`collect_loadprot` → `loadprot_by_label`, envanter 'Yükleme'); `report.es_last_download_line` (Ek A 'ES son yükleme (log)', yargı yok); `tests/test_loadprot_wiring.py`, `test_appendix_has_driver_and_loadprot_lines_only_when_data` | Online AS ile karşılaştırma (E); check bilinçli yok (log tarihi ≠ AS durumu) | (b) dış (E) |
| 65 | ENG vs runtime OS | YAPILDI | CONS_ES_SERVER (copy), CONS_CLIENTS, `site_checks` os_run | Server kopyası yoksa (F) | (b) dış (F) |
| 66 | Müşteriden istenecek veri | YAPILDI | `confirm.data_requests` (batch_rc, archive_move, hardening); `test_data_requests_and_site_checks`, `test_data_requests_new_rows`, `test_cyber_row_has_no_compliance_claim` | Siber içerik müşteriden (I) | - |
| 67 | Dry-run test planı | YAPILDI | `roadmap.dry_run_plan` (AS / OS / F / haberleşme; yalnız bulgudan türeyen veya iç prosedür case'leri); `test_dry_run_plan_only_from_findings_or_internal` | - | - |
| 68 | Saha doğrulama planı | YAPILDI | `confirm.site_checks`; `test_data_requests_and_site_checks` | - | - |
| 69 | Risk sınıfları | KISMEN | `readiness.finding_status` BLOCKER / RİSK / BİLGİ / VERİ YOK + Severity Y / O / D; NOT VERIFIED = Teyit listesi | HIGH / MEDIUM RİSK'te birleşik (eşdeğer, Düşük) | (b) karar |
| 70 | Güven HIGH / MEDIUM / LOW | KISMEN | `model.Confidence` HIGH / LOW; `CoverageRow.internal_conf` high / medium / low (yalnız kapsam satırı) | Bulgu modelinde MEDIUM yok: kullanıcı kararı (§7) | (b) karar |
| 71 | Kaynak izlenebilirliği | YAPILDI | `Finding.sources`, Check `manual`, `docrefs.py`; QA `qa_source_paths` | - | - |
| 72 | Birincil Siemens kaynakları | YAPILDI | `report.REFERENCES` | - | - |
| 73 | Rapor formatı (47 bölüm) | KAPSAM DIŞI | `report.build_document` (Word müşteri yapısı) | CLAUDE.md "kısa" ilkesi; 47 bölüm alınmaz | - |
| 74 | Final hüküm + 6 boyut | YAPILDI | `report.decision` → `verdict_state` (boyutlardan en kötü durum) → `_decision_base(an, state)` (başlık boyut durumundan; Veri yetersiz / Koşullu notu), `readiness_dimensions` (6 boyut, full rapor; rapor.json / index 'readiness'); `test_verdict_ready_and_title`, `test_verdict_conditional_is_appended_not_hidden`, `test_verdict_no_data_when_nothing_assessable` | - | - |
| 75 | Kritik davranış listesi | YAPILDI | `confirm.FORBIDDEN`, `qa.py` QA_CHECKS (R13 kalıbı dahil) + §3 testleri (`tests/test_behavior_guards.py`); 28 / 28 kural kilitli | - | - |

## 2. 0A–0AT forensic locator (tek tek)

| Kod | Konu | Durum | Kanıt | Kalan (sınıf) | Paket |
|---|---|---|---|---|---|
| 0A | Kayıt şeması (INFORMATION … EXTERNAL_DATA_REQUIRED) | YAPILDI | `CoverageRow.internal()` (found_path ilk 3 maskeli yol, extraction_method, input_kind, reason_class, confidence), `forensic_coverage.json`; `test_forensic_json_shape_and_privacy` | - | - |
| 0B | Beklenen multiproject yapısı | YAPILDI | `discovery` (s7f / s7p / library / wincproj); `tests/test_discovery.py` | - | - |
| 0C | Arama stratejisi | YAPILDI | `source.py` (zip / iç içe / paket), tam path | - | - |
| 0D | STEP 7 proje verisi (sürüme duyarlı) | YAPILDI | `blockmap._TolerantParser`, `probes.py`, `yapi_tanisi.txt` | - | - |
| 0E | Block storage | YAPILDI | `parsers/subblk.py` (RawMemoFile, DB3 / DB4); `test_subblk_memo.py` | - | - |
| 0F | Symbol table | YAPILDI | `parsers/symbols.py`, BLK_SYMBOL_MISMATCH; `tests/test_symbols.py` | Kullanılmayan sembol (B, Düşük) | (b) gerçek örnek |
| 0G | S7 source dosyaları | KISMEN | discovery marker `s7asrcom` / `.awl` / `.scl` (adet), `probes.source_probe` (yapı prob'u) | Block ↔ source eşleşmesi (B) | (b) gerçek örnek |
| 0H | CFC verisi | KISMEN | ES_MAP runtime group, LOADREFS, PH chart sayısı | İçerik (B, DOTS önerilmez) | KAPSAM DIŞI (karar) |
| 0I | SFC verisi | YAPILDI | FB300 instance, SfcRtBase / ChartLst, "yok" koruması | Chart içeriği (B, L) | (b) gerçek örnek |
| 0J | Master data library | YAPILDI | LIB_MASTERDATA_DIFF / DELETE; `tests/test_masterdata_diff.py` | - | - |
| 0K | HW Config ağacı, FW çözülemezse VERİ YOK | KISMEN | `hwtree.py` (station / rack / slot / modül), `LISTED_FW_UNKNOWN` | Submodule / interface (B) | (b) gerçek örnek |
| 0L | PROFIBUS DP | KISMEN | `netze.py` TS_ADR (slot'tan türetmez) | Baud, master system (B) | (b) gerçek örnek |
| 0M | PROFINET | KISMEN | hwtree PN modülleri | Device no, 1316787, topoloji (B / F) | (b) gerçek örnek |
| 0N | NetPro | YAPILDI | `netpro.py`, 'Partner backup'ta'; `test_netpro_integration.py` | - | - |
| 0O | GSD dosyaları | YAPILDI | `gsd` kapsam satırı, `.gsd/.gse/.gsg` marker, GSD cihaz tipi | S7Data\GSD backup'ta olmaz (D); V10 uyumu (J) | (b) dış (D / J) |
| 0P | GSDML dosyaları | YAPILDI | `gsdml` marker (`_markers`), kapsam satırı `gsdml` (Yok / Bulundu) | - | - |
| 0Q | PDM | KISMEN | PDM_PARAM (.cfg), LIC_PDM_TAGS | hwtree PDM (B); kurulu PDM / EDD (G / J) | (b) gerçek örnek; dış |
| 0R | Entegre OS projesi konumu | YAPILDI | `discovery.os_projects`, `unmatched_os_copies`; `tests/test_os_only.py` | - | - |
| 0S | WinCC MCP | YAPILDI | `pick_wincc_build`, `_NOT_WINCC_MCP`, `wincc_role` | - | - |
| 0T | PDL | KISMEN | `@` kuralı, os_detail `pdl` | PCS7CustomPictures / üretilen ayrımı (B) | (b) gerçek örnek |
| 0U | Block icon / template migration dosyaları | YAPILDI | os_detail `block_icon_migration`, OS_TEMPLATE_CONTROL (TemplateControl.cfg / PCS7BlockIconMigration.cfg varlığı); `test_template_control_presence_only` | - | - |
| 0V | WinCC C fonksiyonları (library\*.fct vs aplib) | KISMEN | os_detail `scripts.c_function`, `wincc_scripts` | aplib ayrımı (B) | (b) gerçek örnek |
| 0W | Global / bilgisayar-özel C action | YAPILDI | os_detail `STANDARD_PAS` (std / custom), bilgisayar adı ihmal | - | - |
| 0X | VBS (dosya + PDL gömülü) | YAPILDI | os_detail `embedded`, `vbs_module` / `vbs_action`; `os_script_summary` (Ek A ve Excel gömülü sayılır); OS_CUSTOM_PDL_SCRIPT | - | - |
| 0Y | Tag / alarm / arşiv DB (okunamazsa sayı yok) | YAPILDI | `wincc_mdf` (canlı kayıt); `test_scan_not_validated_gives_no_counts`, `test_checks_use_counts_only_when_read` | - | - |
| 0Z | ArchiveManager konfigürasyonu | YAPILDI | os_detail `archive`, kapsam satırı `archive_cfg` | - | - |
| 0AA | Runtime arşiv (yokluk BEKLENEN) | YAPILDI | ARCHIVES (segment varsa), kapsam satırı `runtime_archive` (D sınıfı) | - | - |
| 0AB | Process Historian | KISMEN | PH PC station, coverage 'Process Historian' | Sürüm / DB (F / G) | (b) dış (F / G) |
| 0AC | Information Server | KISMEN | Müşteri sorusu (BATCH / RC / IS) | Tespit (F / G) | (b) dış (F / G) |
| 0AD | PC station: ENGINEERED vs INSTALLED | KISMEN | NetPro PC station uygulamaları | INSTALLED eşlemesi (G); BATCH / RC / MS / Web kodları (B) | (b) gerçek örnek; dış (G) |
| 0AE | Kurulu yazılım | KISMEN | `installed_sw.py` | Dış girdi (G) | (b) dış (G) |
| 0AF | Windows / SQL | YAPILDI (saha maddesi) | `site_checks` win_sql | Değer (G / F) | (b) dış (G / F) |
| 0AG | Lisanslar | KISMEN | `alm_keys.py` | Dış girdi (H) | (b) dış (H) |
| 0AH | Proje dili / çok dilli metin | KISMEN | os_detail diller, OS_LANG_MISMATCH | ES proje dili (B) | (b) gerçek örnek |
| 0AI | Plant Hierarchy | KISMEN | `parsers/plant_hierarchy.py` (AMDBase.db); `tests/test_plant_hierarchy.py` | 2. gerçek örnek (ACIK #1) | (b) gerçek örnek |
| 0AJ | CMT / control module | YOK | - | Tip / instance kanıtı (B, L) | (b) gerçek örnek |
| 0AK | BATCH (*.sbb / *.sbx) | YAPILDI | `batch` marker (.sbb / .sbx), kapsam satırı `batch`, `data_requests` batch_rc | - | - |
| 0AL | Route Control | KISMEN | `routecontrol` klasör marker, kapsam satırı `route_control` | RC proje dosya adı kalıbı kaynakla teyit edilmedi (B) | (b) gerçek örnek |
| 0AM | Müşteri library sınıflandırma | YAPILDI | `block_category`, `known_integrators.json`, `_SC` kuralı | ADD-ON / CUSTOMER ayrı etiket değil (Düşük) | karar (Düşük) |
| 0AN | Custom block kaynak izi | KISMEN | author → integrators → XUTILS | Source dosyası adımı (B); `source_fbs` yok | (b) gerçek örnek |
| 0AO | Kanıt önceliği | KISMEN | Sürüm önceliği (`analyze._versions`), HW kesin (`quality.station_sure`) | Genel kural değil (Düşük) | (b) karar |
| 0AP | Dosya sistemi arama kuralı + makine okunur backup haritası | YAPILDI | rapor.json `discovery`; `forensic_coverage.json`; `readiness.backup_map` → `backup_map.json` (scripts, graphics, archive_configuration, batch_rc, unknown_files, backup_kinds, projects; dahili, maskeli); `test_backup_map_sections_and_privacy` | - | - |
| 0AQ | Source-of-truth matrisi | YAPILDI | Kapsam tablosu 29 satır + "Dış girdi" sütunu (`coverage_user_rows`) | - | - |
| 0AR | Her VERİ YOK'ta neden sınıfı | KISMEN | `CoverageRow.reason`, `classify_reason`, findings.json `reason_class`, unknown.log satırında `[sınıf: …]`, `quality.reason_class_counts`; QA `REASON_MISSING` (`qa.qa_reason_missing`: VERİ YOK / Yok satırında neden zorunlu); Excel 'Analiz_Edilemeyenler' (`excel_report`, yalnız unknown kaydı varsa); `test_qa_reason_missing`, `test_backup_map_sections_and_privacy` | - | - |
| 0AS | Backup türleri karıştırılmaz | YAPILDI | Library OS (role library), OS-only girdi, Duplicator, `input_kind` (backup / export / customer / online); etiket kümesi `readiness.BACKUP_KINDS` (project / multiproject / os_only / library / diagnostics / pc_image / export_only) + `DiscoveryResult.input_kinds`; `test_input_kind_os_only`, `test_unmatched_copy_is_partial_not_var`, `test_pc_image_kind_and_label_set` | - | - |
| 0AT | Coverage tablosu sonuçlardan ÖNCE | YAPILDI | full raporda 'Backup kapsamı (alt sistem bazında)' 'Hazırlık boyutları' ve 'Tablo 1'den önce; `test_coverage_table_precedes_results_in_full_report` | Word'de yok (müşteri yapısı) | - |

## 3. Kritik davranış kuralları (75 + prompt içindeki "Never" cümleleri) ↔ test

Kapsam: **Kod** = davranış kodda var; **Test** = davranışı kilitleyen test; **QA** = çıktı metninde koruma (`qa.py` / `confirm.FORBIDDEN`).

| # | Kural | Kod | Test | QA / FORBIDDEN | Açık | Paket |
|---|---|---|---|---|---|---|
| R1 | Eksik değer uydurma | halef yalnız kaynaklı (`mlfb_info.successors`), boş değer '?' olmaz | `test_successor_csv_requires_source`, `test_successor_none_keeps_belirlenemedi` | `qa_placeholders` (PLACEHOLDER) | - | - |
| R2 | Bulunamadı ≠ desteklenmiyor | HW_RELEASED "bulunamadı, teyit"; CAS ad kalıbı LOW | `test_unlisted_module_no_forbidden_wording`, `test_forbidden_claims_are_caught` (CONTRA_NOT_FOUND_UNSUPPORTED) | `qa_contra_not_found_unsupported` | - | - |
| R3 | Tespit edilmedi ≠ kullanılmıyor | `folder_read_gaps`, `_lm_status`, PDM kapsam cümlesi | `test_folder_read_gaps`, `test_lm_status_needs_full_export_coverage`, `test_quote_inputs_absence_claimed_only_with_healthy_folders` (SFC / F / LM), `test_pdm_unused_claim_needs_export_coverage` | `qa_contra_logic_matrix`, `qa_contra_fsystem` | - | - |
| R4 | Discontinued ≠ uyumsuz | HW_DISCONTINUED Düşük, "hâlâ desteklenir" | `test_discontinued_is_low_and_still_supported`, `test_forbidden_claims_are_caught` (CLAIM_R4) | `qa_claims` (CLAIM_R4) | - | - |
| R5 | Halef var diye değişim gerekmez | Halef yalnız Released'ta yoksa; saha arayüzü halefi ürün listesine girmez | `test_field_interface_successor_not_product_line`, `test_halef_rows_not_in_out_of_scope` | - | - | - |
| R6 | Standalone DB yok ≠ kullanılmıyor | `effective_instances`, `fb_without_interface`, BLK_UNUSED LOW | `test_blk_unused_soft_when_interface_missing`, `test_package_missing_dbt_warns_no_false_unused`, `test_multi_instance_effective_count_is_per_block` | - | - | - |
| R7 | Backup ≠ online PLC | `site_checks` online_as; Saha boyutu "Veri yetersiz" | `test_data_requests_and_site_checks`, `test_dimensions_states`, `test_forbidden_claims_are_caught` (CLAIM_R7) | `qa_claims` (CLAIM_R7) | - | - |
| R8 | ES WinCC ≠ çalışan server | `OsDiff.kind` os_pair / copy, `site_checks` os_run | `test_eng_srv1_is_not_master_copy` | - | - | - |
| R9 | Installed SW backup'tan kurulamaz | Software boyutu VERİ YOK, `data_requests` sw | `test_required_setups_without_installed_list_and_safety_matrix_not_guessed`, `test_no_export_means_none` | - | - | - |
| R10 | PROFIBUS adresi uydurma | TS_ADR doğrulanmadıysa boş; çıktıya girmez | `test_no_moduln2_interface_no_address`, `test_conflicting_values_empty`, `test_no_profibus_address_or_profinet_topology_in_outputs` | - | - | - |
| R11 | PROFINET topolojisi uydurma | Topoloji üretilmiyor | `test_no_profibus_address_or_profinet_topology_in_outputs` | - | - | - |
| R12 | Tag / alarm / archive tag / lisans tahmini yok | `wincc_mdf` doğrulanmadıysa sayı yok; PO okunamadı = 0 sayılmaz | `test_scan_not_validated_gives_no_counts`, `test_checks_use_counts_only_when_read`, `test_po_summary_line_unread_and_per_project` | - | - | - |
| R13 | CPU / library / interface / download doğrulanmadan "stop-free" deme | `download_impact` (STOP atanmaz, kaynaksız = MANUAL; HW bulgusu olan AS DL_NO almaz) | `test_mock_rows_complete_sourced_and_no_stop`, `test_unsourced_cpu_combinations_are_manual`, `test_410_fw_below_threshold_is_complete`, `test_r13_stop_free_claims_are_caught`, `test_r13_legit_texts_not_flagged`, `test_demo_outputs_have_no_r13_claim` | `confirm.FORBIDDEN` "AS STOP"; `qa_claims` R13 ("kesintisiz" / "stop-free" / "AS STOP olmadan") | - | - |
| R14 | Siemens şartı ile iç pratik karışmaz | roadmap `INTERNAL` = "genel prosedür (iç)", download kaynak sütunu | `test_no_library_is_no_with_internal_source`, `tests/test_roadmap.py` | - | - | - |
| R15 | Belirsizliği gizleme | Teyit listesi (`confirm.consolidate`), VERİ YOK | `tests/test_confirm_consolidate.py` | `qa_omitted_blocker`, `qa_contra_confirm_count` | - | - |
| R16 | VERİ YOK / müşteri girdisi açıkça yazılır | Kapsam tablosu, `data_requests` | `test_table_shape_and_language`, `test_qa_coverage_table_detects_inconsistency` | `qa_coverage_table` | - | - |
| R17 | "IEC 62443 uyumlu" deme (53) | Kod yazmıyor | `test_forbidden_claims_are_caught` (CLAIM_R17) | `qa_claims` (CLAIM_R17) | - | - |
| R18 | FW bilinmeyen modül "uyumlu / değişim gerekmiyor" sayılmaz (4) | `LISTED_FW_UNKNOWN`, `_summary_rows` | `test_match_fw_unknown_not_listed`, `test_released_all_ok_not_claimed_with_fw_unknown`, `test_forbidden_claims_are_caught` (CONTRA_FW_UNKNOWN) | `qa_contra_fw_unknown` | - | - |
| R19 | CPU 410 var diye TCiR varsayılmaz (5) | `_cpu_state` (H + FW ≥ V8.1) | `test_cpu410_fw_tcir`, `test_sfc_with_tcir_candidate_is_manual` | - | - | - |
| R20 | Farklı AS tek satıra katlanmaz (3) | station başına satır | `test_duplicate_as_word` | `qa_duplicate_as` | - | - |
| R21 | Haberleşme partneri varsayılmaz (17) | `comm_params.ST_PARTNER_UNKNOWN` | `tests/test_comm_params.py`, `test_comm_integration.py` | `qa_placeholders` ('?') | - | - |
| R22 | Eksik export = kullanılmıyor değildir (0) | LM / PDM kapsam kuralı | `test_lm_status_needs_full_export_coverage`, `test_pdm_unused_claim_needs_export_coverage` | `qa_contra_logic_matrix` | - | - |
| R23 | 0 script = tespit edilmedi (34) | `os_script_summary` ('okunamadı' / gömülü sayılır) | `test_script_cell_counts_embedded_pdl_actions`, `test_script_cell_unread_and_missing_summary_are_stated` | Ek A / Excel 'Script' | - | - |
| R24 | Windows çalışıyor diye platform desteklenir denmez (52) | Kod iddia etmiyor | `test_forbidden_claims_are_caught` (CLAIM_R24) | `qa_claims` (CLAIM_R24) | - | - |
| R25 | Lisans adedi uydurma (54) | Lisans yalnız kanıttan / formdan; PO paketi formülü kaynaklı | `tests/test_licenses.py`, `test_offer_scenarios.py` | `qa_contra_station_counts` | - | - |
| R26 | Backup türleri karıştırılmaz (0AS) | OS-only, library OS, Duplicator, `input_kind` etiketi | `test_unmatched_copy_is_partial_not_var`, `test_input_kind_label_in_appendix_b`, `test_input_kind_os_only` | `qa_os_only_assurance` | - (etiket kümesi ayrı satır: 0AS) | - |
| R27 | Düzey 5–6 kanıt 1–3'ü ezmez (0AO) | Sürüm önceliği, `pick_wincc_build` | `test_v10_author_confirmed_but_not_family_when_others_older`, `test_pcs7_conflict_no_guess` | - | - | - |
| R28 | Kullanıcı çıktısında güven / neden etiketi yok (CLAUDE.md) | `CoverageRow.user_row` | `test_dimensions_in_demo_report_without_uncertainty_labels`, `test_os_detail_sheet_plain_status_and_no_internal_labels` | `confirm.FORBIDDEN`, `qa_forbidden_words`, `qa_coverage_table` | - | - |

**Özet:** 28 kuralın 28'i kod + test (ve gerektiğinde QA) ile kilitli (R13: DL_NO HW bulgusuna bakar + "kesintisiz" QA kalıbı). R26'nın etiket
kümesi 0AS'te `BACKUP_KINDS` ile tamam.

## 4. Kalanların ayrımı (özet; ayrıntı §6)

Bu bölüm 2026-12-16 (`8d7d91f` + PK-1b) durumuna göre yeniden yazıldı. Kapsam satırlarının tamamı (29) kodda; kalanlar §6'da iki gruba ayrılı.
Önceki (a) konuları (`backup_map`, MP dışı .s7p etiketi, `REASON_MISSING`, etiket kümesi, siber satırı, hüküm başlığı, R13 QA, LOADPROT rapor satırı,
OS check'leri, driver / complete compile satırı) kodda ve testte kapandı; araçla kapanacak konu kalmadı.

| Konu | Sınıf | Gerçek örnek gerekir mi | Paket |
|---|---|---|---|
| İç / dış tag ve lifebeat cihaz listesi okuma (check var, okuyucu yok) | B | **Evet** (`MCPTVARIABLEDESC` bağlantı sütunu, `LBM_INFO` içeriği) | PK-4 (b) |
| Block ↔ source (`s7asrcom`), `source_fbs` | B | **Evet** (s7asrcom biçimi, yapı probe'u ile) | PK-3 (b) |
| CPU submodule / param, PB baud / master, PN device no, redundant I/O, PDM hwtree, TSAP, PC app kodları, UDP / ISO tür kodu, SSM, üretilen picture, alarm öncelik | B | **Evet** (.cfg + aynı backup çifti / yeni örnek) | PK-7 (b) |
| CFC içeriği (DOTS), CMT | B | Evet; tersine çözme önerilmez | KAPSAM DIŞI (karar) |

**Dış veri gerekir (D–J):** kurulu yazılım (G), ALM lisansı (H), PH / IS sürümü (F / G), Windows / SQL (G / F), online AS (E), OS server
çalışan proje (F), F şifresi / F-monitoring (D / I), runtime arşiv verisi (D), GSD dosyası / üretici uyumu (D / J), PDM kurulu sürüm / EDD (G / J),
CM / özel PO ağırlıkları (I), siber güvenlik hardening (I), PC donanımı (D / I, kapsam dışı), 3. parti yazılım (G: compat).
Araç bunlar için yalnız "istenecek veri" / "saha doğrulama" maddesi üretir ve bu maddeler `data_requests` / `site_checks`'te var.

## 5. Paket planı (öncelik sırası; iki paket aynı dosyaya dokunmaz)

Ortak kurallar: stdlib; müşteri verisi teste / docs'a girmez (sentetik fixture: `_dbfwriter`, `tests/mock_customer.py`); kullanıcı
çıktısında harf kodu / KANIT / ÇIKARIM yok; yeni check = `checks.CHECKS`'e bir satır + `ACTIONS`; analiz yeni dosya İÇERİĞİ okursa
`collect.needed` güncellenir; her paket sonunda tam pytest + demo QA 0 HATA + mock müşteri e2e. Bitince `pcs7-reviewer`.

Plan (2026-12-15 / 16 ilk hali; paket durumu §5b'de). Hedef, sahip dosyalar ve kabul kriterleri aşağıdaki gibi kalır.

| PK | Hedef (madde) | Sahip dosyalar | Dokunmaz | Test (yeni dosya) | Kabul kriteri | İş | Paralel |
|---|---|---|---|---|---|---|---|
| PK-1 | Forensic kapsam tamamlama: 0, 0A, 0AP, 0AQ, 0AR, 0AS, 0O, 0P, 0Z, 0AA, 0AK, 0AL, 2, 21, 37, 53, 66 | `readiness.py` (`coverage_table`, `cov_facts`, `coverage_json`), `discovery.py` (`_MARKER_EXT` / `_MARKER_DIRS`: GSDML xml, .sbb / .sbx, girdi türü `input_kind`), `unknown.py` (neden sınıfı), `quality.py`, `confirm.py` (`data_requests` / `site_checks` yeni satırlar), `cli.py` (yalnız `forensic_coverage.json` + `backup_map.json` yazımı) | `report.py`, `excel_report.py`, `qa.py`, `checks.py`, `analyze.py`, `inventory.py` | `tests/test_forensic_coverage.py` | Kapsam tablosunda ≥ 24 alt sistem satırı (her biri Bulundu / Okundu / Eksik / Dış girdi); her non-Var satırda dahili sınıf; JSON'lar yazılıyor ve müşteri adı / yol içermiyor (`mask_path`); unknown.log satırında sınıf; `qa_coverage_table` yeşil; envanter = rapor | M | PK-2, PK-3, PK-4, PK-6 ile paralel |
| PK-2 | Çıktı davranış korumaları + genel hüküm: 34 / R23, 74, 0AT, R2–R4, R7, R10, R11, R13 (metin), R17, R18, R24 | `report.py` (Ek A 'Script dosyası' + gömülü action notu; kapsam özeti 'Hazırlık boyutları' öncesine; `overall_verdict` boyutlardan: Hazır / Mühendislik aksiyonuyla / Donanım değişimiyle / Koşullu / Hazır değil / Veri yetersiz; rapor.json `dimensions`), `excel_report.py` (OS_WinCC 'Script' başlığı + not), `qa.py` (yeni: `qa_claims` 62443 / kesintisiz / "Windows destekli", `qa_contra_fw_unknown`, `qa_contra_not_found_unsupported`), `index_page.py` (boyut satırı) | `readiness.py`, `confirm.py`, `checks.py`, `roadmap.py`, `analyze.py` | `tests/test_behavior_guards.py` (R2, R3 quote_inputs + PDM, R4, R10, R11, R17, R18, R23, R24 negatif / pozitif) | Word yapısı (Tablo 1–6) değişmez; genel hüküm `decision()` ile çelişmez (blocking = Hazır değil); QA yeni kontroller demo + mock'ta 0 HATA, bozuk fixture'da HATA | M | Paralel (PK-1'in eklediği satırları tablo zaten genel çizer) |
| PK-3 | ES tarafı kanıt: 64 (LOADPROT son yükleme / hata sayısı, AS başına), 7 / 8 / 0G / 0AN (s7asrcom source ↔ FB: önce yapı probe'u, ad eşleşmesi yalnız kanıtla) | `analyze.py` (`_analyze_loadprot`, `_analyze_sources`; `an.loadprot`, `BlockFolderResult.source_fbs`), `parsers/loadrefs.py`, yeni `parsers/s7sources.py`, `probes.py` (source yapı prob'u), `collect.py` (`needed`), `inventory.py` (Bloklar 'Source' sütunu) | `readiness.py`, `report.py`, `checks.py`, `confirm.py`, `roadmap.py` | `tests/test_loadprot_wiring.py`, `tests/test_s7sources.py` | LOADPROT tarih aralığı / hata sayısı analizde ve envanterde; paket = orijinal (`fark`); source eşleşmesi yalnız ad + tip birebir ise, aksi boş; BLK_CUSTOM source var / yok sayısı | M (source: L, gerçek yapı bekler) | Paralel; PK-1 `an.loadprot` alanını `getattr` ile okur (sözleşme: dict {as_label: {first, last, errors}}) |
| PK-4 | OS detayından bulgu: 29, 30, 32, 35, 36, 42, 44, 45, 46 (WinCC), 0T, 0U, 0V, 0AH | `checks.py` (yeni tek satırlık check'ler: `OS_TIME_SYNC`, `OS_LIFEBEAT`, `OS_WEB_OPTION`, `OS_EMBEDDED_SCRIPT`, `OS_TEMPLATE_CONTROL`; `OS_` öneki → `dimension_of` os) + `ACTIONS`, `parsers/os_detail.py` (TemplateControl.cfg, aplib, üretilen picture = picture tree'de PH area adı, tag iç / dış) | `report.py`, `readiness.py`, `roadmap.py`, `analyze.py`, `inventory.py` | `tests/test_os_checks.py` | Her check kaynaklı manual bölümü veya `-`; kanıt yoksa NotChecked (bulgu değil); envanter 'OS detayı' ile aynı sayılar; mevcut os_detail testleri yeşil | M | Paralel |
| PK-6 | Prosedür: 61, 62, 67, 13, R13 | `roadmap.py` (compile sırası 12 adım, `dry_run_plan(an)` AS / OS / F / haberleşme test case tablosu, `install_mode_rows(an)` ES / OS server / client / PH, `download_impact` DL_NO yalnız HW_RELEASED / HW_CPU_* / HW_CPU410_FW_TCIR bulgusu yoksa, aksi MANUAL) | `report.py`, `checks.py`, `readiness.py` | `tests/test_roadmap_procedure.py` (+ `test_download_impact.py`'ye ek test yok, yeni dosyada) | Her adım Siemens kaynaklı ya da "genel prosedür (iç)"; DL_NO + HW değişimi kombinasyonu MANUAL; yol_haritasi.html'de iki yeni tablo; mevcut download testleri yeşil | S–M | Paralel |
| PK-7 | HW derinliği (gerçek veri bekler): 3, 5, 6, 17 TSAP, 18 tür kodu, 19, 20, 23, 25, 27 / 47 app kodları, 58, 0K, 0L, 0M, 0Q, 0AD | `parsers/hwtree.py`, `parsers/netze.py`, `parsers/netpro.py` (`APP_KINDS`), `hw_view.py`, `data/hw_codes.json`, `probes.py`'ye dokunmaz (PK-3'te) → kendi `tools/hw_probe_*.py` | PK-1…PK-6 dosyaları | `tests/test_hw_depth.py` (sentetik, kod gerçek örnekte doğrulandıktan sonra) | Her yeni kod `hw_codes.json`'da "doğrulandı" kaydıyla; doğrulanmamış kod çıktıya girmez | L | Gerçek .cfg + backup çifti / yeni paket gelene kadar başlamaz (ACIK #3) |

PK-5 planda tanımlı değil (numara boş bırakılmış).

Sıra önerisi: PK-2 (R-açıkları, en yüksek getiri, S–M) ∥ PK-1 ∥ PK-6 ∥ PK-4 → PK-3 → PK-7 (veri gelince).

## 5b. Paket durumu (`8d7d91f` + PK-1b)

| Paket | Durum | Kanıt | Açık (a) araçla kapanır | Açık (b) gerçek örnek / dış / karar |
|---|---|---|---|---|
| PK-1 | Tamam: 29 alt sistem satırı, `forensic_coverage.json`, `backup_map.json`, discovery marker'ları, `data_requests` batch_rc / archive_move / hardening, QA `REASON_MISSING`, 'Analiz_Edilemeyenler', `BACKUP_KINDS`, MP dışı proje etiketi (PK-1b) | `readiness.py`, `qa.py`, `excel_report.py`, `report.py`, `inventory._projects`, `test_forensic_coverage.py`, `test_backup_map.py`, `test_report_standalone.py` | - | siber içerik (I), runtime arşiv (D) |
| PK-2 | Tamam: Ek A 'Script', `verdict_state` + `_decision_base(an, state)`, `qa_claims` (R4 / R7 / R13 / R17 / R24), `qa_contra_not_found_unsupported` (R2), `qa_contra_fw_unknown` (R18) | `report.py`, `qa.py`, `test_behavior_guards.py` | - | - |
| PK-3 | Kısmen: `an.loadprot` (analiz + envanter 'Yükleme' + Ek A 'ES son yükleme (log)'), `probes.source_probe` | `analyze.collect_loadprot`, `report.es_last_download_line`, `test_loadprot_wiring.py` | - | `parsers/s7sources.py` ve `source_fbs` yok (7, 8, 0G, 0AN): s7asrcom biçimi gerçek örnekte doğrulanmalı; online karşılaştırma (E) |
| PK-4 | 10 check: OS_PICTURE_TREE_PH, OS_TIME_SYNC, OS_CUSTOM_PDL_SCRIPT, OS_LANG_MISMATCH, OS_CONN_TYPES, OS_TEMPLATE_CONTROL, OS_TAG_KIND, OS_LIFEBEAT, OS_WEB_OPTION, OS_USER_ADMIN (OS_EMBEDDED_SCRIPT ayrı kurulmadı: OS_CUSTOM_PDL_SCRIPT kapsıyor) | `checks.py`, `test_os_checks.py` | - | 35 / 42 okuma (iç / dış tag, lifebeat cihaz listesi), 29 (SSM), 30 (üretilen), 31 / 0AH (ES dili), 36 (alarm öncelik), 46 (AS time-of-day), 0T, 0V |
| PK-5 | Planda tanımlı değil | - | - | - |
| PK-6 | Tamam: `compile_sequence` (12 adım), `dry_run_plan`, `install_mode_rows`, DL_NO HW düzeltmesi, `driver_compile_lines` | `roadmap.py`, `report.py`, `test_roadmap_procedure.py`, `test_download_impact.py` | - | SFC + 410-5H ve F kombinasyonları için kaynaklı kural (karar) |
| PK-7 | Başlamadı | - | - | Gerçek .cfg + aynı backup çifti / yeni paket (ACIK #3) |

## 6. Kalan maddeler: iki grup

**(a) Araçla hâlâ kapanabilir** (backup'tan okunur, gerçek örnek ya da karar gerekmez):

- Yok. Önceki (a) listesi (2, 13, 32, 44, 45, 53, 66, 74, 75 / R13, 0U, 0AP, 0AR, 0AS, 64 rapor satırı) kodda ve testte kapandı.
  35 (OS_TAG_KIND) ve 42 (OS_LIFEBEAT) check'leri var; okuyucunun gerçek `.mdf` örneğiyle genişletilmesi (b) grubunda.

**(b) Dış veri / gerçek örnek / kullanıcı kararı**:

- Gerçek örnek (B): 3, 5, 6, 7, 8, 15, 17, 18, 19, 20, 23, 25, 27, 29, 30, 31, 34 (DLL / OCX), 35 (iç / dış tag okuma), 36, 42 (lifebeat cihaz listesi), 46 (AS), 47, 58; 0F, 0G, 0K, 0L, 0M, 0Q, 0T, 0V, 0AD, 0AH, 0AI, 0AJ, 0AL, 0AN; PK-3 `s7sources` ve PK-7 (.cfg + backup çifti).
- Dış veri (D–J): 1 (G), 9 (I), 21 (J), 24 (D / I), 26 (I / G), 37 (D), 38 (H), 39, 40 (F / G), 41 / 65 (F), 48 (G), 49 (G / F), 51 (F), 52 (I), 53 içerik (I), 54 (H), 57 (I), 64 online (E), 6 priority class (E), 0AB, 0AC (F / G), 0AE (G), 0AF (G / F), 0AG (H), 0O (D / J), 0Q (G / J).
- Kullanıcı kararı: 4 (RESTRICTIONS not sütunu, Düşük), 11 (DRIVER71 sınıfı), 16 / 0H (CFC içeriği: KAPSAM DIŞI), 63 (SFC + 410-5H ve F kombinasyonlarında kaynaklı kural), 69 (HIGH / MEDIUM birleşik), 70 (bulgu modeline MEDIUM), 0AM (ADD-ON / CUSTOMER etiketi), 0AO (kanıt önceliği genel kural).
- KAPSAM DIŞI (bilinçli): 50 (PC donanımı, IPC spec ekipte), 73 (47 bölüm raporu).

## 7. Belirsizlik dili ↔ promptun güven istekleri (karar bekliyor)

CLAUDE.md "Belirsizlik dili": kullanıcı çıktısında KANIT / ÇIKARIM / güven etiketi yok; doğrulanmamış her şey "Teyit edilecek noktalar"a.
Prompt her satırda HIGH / MEDIUM / LOW + VERİ YOK sınıfı ister. Bugün: güven ve sınıf yalnız dahili (`CoverageRow.internal()`,
findings.json `reason_class`, unknown.log `[sınıf: …]`, forensic_coverage.json, os_detail `FieldStatus`); kullanıcı tablosunda "Bulundu / Okundu /
Dış girdi" düz metin (etiket değil). `model.Confidence` hâlâ ikili (HIGH / LOW); MEDIUM'u bulgu modeline almak kullanıcı kararı ister
(FAZ 1A istisnası). PK-1 yalnız dahili JSON'u genişletir, kullanıcı metni değişmez.
