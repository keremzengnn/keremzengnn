# Siemens prompt checklist (kısa)

Tarih 2026-12-17, HEAD `1f9e669` (Dalga 1-3 birleşik; durumlar koda / teste bakılarak yeniden doğrulandı, her kanıt sembolü kodda arandı; v2'de yeni / farklı maddeler `docs/PROMPT_V2_CHECKLIST.md`'de). Ayrıntı ve gerekçe: `docs/PROMPT_KAPSAM.md` (§1 bölümler, §2 locator, §3 davranış kuralları, §5 / §5b paketler, §6 kalan maddeler).
Durum: YAPILDI / KISMEN / YOK / KAPSAM DIŞI. 'Bekliyor' sütunu: KISMEN / YOK satırında kalan iş; `(b)` = gerçek örnek, dış veri (D–J) veya karar; `doküman lazım: …` = Siemens kaynağı yok. YAPILDI satırında `(b)` yalnız ek bilgidir.
Güncelleme kuralı: paket kapanınca ilgili satır koda / teste bakılarak değiştirilir, tahminle değil; kanıt sembolü kodda yoksa durum yükselmez. Sayım satırı `tests/test_checklist_counts.py` ile tablodan kilitlidir.

**Sayım:** 0–75: YAPILDI 46 · KISMEN 27 · YOK 1 · KAPSAM DIŞI 2 (76 madde). 0A–0AT: YAPILDI 27 · KISMEN 18 · YOK 1 (46 kod). Davranış kuralı: 28 / 28 kilitli.
Dalga 1-3 sonrası doğrulama (HEAD `1f9e669`): v1 satırlarının durumu değişmedi; kapanan işler (CFC / SCT export okuyucuları, BATCH izi, PH ağacı 'okunamadı' durumu, yeni backup türleri, `NotChecked.reason_class`) ilgili satırların kanıt sütununa eklendi. Önceki turda YAPILDI'ya geçen: 2, 13, 32, 44, 45, 53, 66, 69, 70, 74, 75, 0U, 0AP, 0AR, 0AS. KISMEN kalan 35 / 42 / 64: check ya da satır var, kalan kısım gerçek örnek / dış veri.
v1 KISMEN satırlarının tümünde kalan kısım dış veri (D–J), gerçek örnek (B), Siemens kaynağı ya da karar; v1 için araçla kapanacak (a) madde kalmadı. Eski (a) listesindeki P2-2 (`forensics.py`, `backup_graph.py`), P2-6 (`source_trace.py`) ve P2-7 (`hwtree._crosscheck_s7h`) kodda ve testte; durumları v2 listesinde.

## Bölümler 0–75

| # | Durum | Kanıt | Bekliyor |
|---|---|---|---|
| 0 | YAPILDI | `readiness.coverage_table` (29 alt sistem), `forensic_coverage.json`; `test_forensic_coverage.py` | - |
| 1 | YAPILDI | `analyze._versions`, `test_pcs7_conflict_no_guess` | (b) dış (G) |
| 2 | YAPILDI | `discovery.standalone_projects` / `project_label`, `report._as_rows` + `_version_bullets`, envanter `_projects`; `test_standalone_project_label`, `test_report_standalone.py` | - |
| 3 | KISMEN | `hwtree.py`, envanter 'Arayüzler', `test_hwtree.py` | (b) gerçek örnek (CPU arayüz submodule) |
| 4 | YAPILDI | `MatchStatus.LISTED_FW_UNKNOWN`, `test_match_fw_unknown_not_listed` | karar (RESTRICTIONS not sütunu, Düşük) |
| 5 | KISMEN | HW_CPU410_FW_TCIR, HW_CPU_PROPS (teyit), `download_impact`, `test_cpu410_fw_tcir` | (b) gerçek örnek (.cfg + backup çifti) |
| 6 | KISMEN | LOCDATALEN, HW_CPU_RT_SFC78, hwtree CPU parametreleri (local data, scan cycle monitoring, comm load, cyclic interrupt; envanter 'CPU parametreleri'), `test_hwtree_params.py` | (b) gerçek örnek (CPU local data referans değeri); priority class (dış E) |
| 7 | YAPILDI | `parsers/subblk.py`, `test_subblk_memo.py` | (b) block bazında kaynak (gerçek örnek) |
| 8 | KISMEN | BLK_CUSTOM, `xutils.py`, `test_custom_fb_count.py` | (b) source ↔ FB eşlemesi (gerçek örnek) |
| 9 | YAPILDI | `classify_author`, `test_siemens_authors.py` | (b) dış (I) resmi author listesi |
| 10 | YAPILDI | LIB_INTERFACE + `block_changes_V10.0SP2.csv` | - |
| 11 | YAPILDI | LIB_PCS7_V71, LIB_LEGACY_AUTHOR | (b) karar (DRIVER71) |
| 12 | YAPILDI | LIB_APL_V8 / MULTI_AS / BASIS_PAIR | - |
| 13 | YAPILDI | LIB_MASTERDATA_DELETE, IM_DRV, `compile_sequence` adım 6, `report.driver_compile_lines` (Ek A); `test_appendix_has_driver_and_loadprot_lines_only_when_data` | - |
| 14 | YAPILDI | LIB_MASTERDATA_DIFF, `tests/test_masterdata_diff.py` | - |
| 15 | YAPILDI | LIB_SFC, SFC_VISU, `folder_read_gaps` | (b) gerçek örnek (SFC chart içeriği) |
| 16 | KISMEN | ES_MAP, LOADREFS, `test_loadrefs.py`; `parsers/cfc_charts.py` (DOTS02 chart listesi: CFC / SFC / sistem, PH eşleşmesi, chart başına custom block), envanter 'Chart kayıtları (ES)' (tek chart sayısı kaynağı) + 'Chart özeti'; `test_cfc_charts.py`, `test_chart_wiring.py`; müşteri CFC export CSV'si verilirse `parsers/cfc_export.py` (chart / block / block type sayıları), `report.source_cmt_lines`; `test_cfc_export.py`, `test_cmt_wiring.py` | chart içeriği (bağlantı / parametre, `UNIT/DOTS*`) KAPSAM DIŞI (karar); export dosyası gelmeyen projede içerik okunmaz (dış veri: CFC export) |
| 17 | KISMEN | `comm_params.py`, `test_comm_params.py` | (b) gerçek örnek (TSAP) |
| 18 | YAPILDI | `netpro.py`, COMM_ID_CONFLICT, `test_netpro*.py` | (b) gerçek örnek (UDP / ISO kodu) |
| 19 | KISMEN | `netze.py` TS_ADR + PROFIBUS baud (envanter 'CPU parametreleri'), `test_no_moduln2_interface_no_address`, `test_hwtree_params.py` | (b) gerçek örnek (baud kodu 2 teyidi / master system) |
| 20 | KISMEN | HW_CPU_INT_PN, hwtree PN | (b) gerçek örnek (IO system kodu, device no, topoloji) |
| 21 | YAPILDI | HW_GSD_3RD_PARTY, `gsd` / `gsdml` kapsam satırları, `.gsd` marker | (b) dış (J) V10 uyumu |
| 22 | YAPILDI | hwtree + Released, HW_ET200SP_IM | - |
| 23 | KISMEN | `RED_IO52` author | (b) gerçek örnek (redundant modül çifti) |
| 24 | YAPILDI | LIB_F_SYSTEM, HW_F_EXPORT_MISSING, `qa_contra_fsystem` | (b) dış (D / I: F şifresi, F-monitoring) |
| 25 | KISMEN | PDM_PARAM, LIC_PDM_TAGS, `test_parse_cfg_pdm_and_non_f` | (b) gerçek örnek (hwtree PDM); dış (G / J) kurulu PDM / EDD |
| 26 | KISMEN | `required_setups.json`, `test_required_setups_from_authors_features_and_installed` | (b) dış (I / G) |
| 27 | KISMEN | `wincc_role.py`, `pc_station_evidence`, `test_pc_stations.py` | (b) gerçek örnek (BATCH / RC / MS / Web / IS kodları) |
| 28 | YAPILDI | `pick_wincc_build`, `test_mcp_signature.py` | - |
| 29 | KISMEN | TRANSFER.LOG, os_detail `ssm_config` | (b) gerçek örnek (SSM / Ssm.cfg biçimi) |
| 30 | KISMEN | os_detail `pdl`, `test_os_detail_full_folder` | (b) gerçek örnek ("üretilen" / değiştirilmiş standart) |
| 31 | KISMEN | os_detail `languages`, OS_LANGUAGE, OS_LANG_MISMATCH | (b) gerçek örnek (ES proje dili) |
| 32 | YAPILDI | os_detail `faceplates`, OS_TEMPLATE_CONTROL; `test_custom_faceplate_exact_match`, `test_template_control_presence_only` | - |
| 33 | YAPILDI | os_detail `block_icon_migration`, roadmap `_phase4` | - |
| 34 | YAPILDI | `os_script_summary` (Ek A / Excel 'Script'), os_detail `embedded`, OS_CUSTOM_PDL_SCRIPT, `test_script_cell_counts_embedded_pdl_actions` | (b) gerçek örnek (DLL / OCX) |
| 35 | KISMEN | `wincc_mdf`, OS_TAG_KIND (iç / dış sayısı yalnız okunduysa, yoksa NotChecked); `test_real_table_names_mapped_and_live_rows_used`, `test_tag_kind_not_checked_until_split_read` | (b) gerçek örnek (MCPTVARIABLEDESC bağlantı sütunu; iç / dış ayrımı okuyucuda yok) |
| 36 | KISMEN | os_detail `alarm` | (b) gerçek örnek (öncelik, Smart Alarm Hiding, MsgLock) |
| 37 | YAPILDI | ARCHIVES, os_detail `archive`, satırlar `archive_cfg` / `runtime_archive`, `archive_move` | (b) dış (D) runtime arşiv verisi |
| 38 | YAPILDI | LIC_ARCHIVE_TAGS, envanter 'Mevcut durum' | (b) dış (H) INSTALLED |
| 39 | KISMEN | PH PC station (NetPro), CAS_PH, `data_requests` ph | (b) dış (F / G) |
| 40 | KISMEN | `report` BATCH / RC / IS sorusu, `data_requests` ph | (b) dış (F / G) |
| 41 | YAPILDI | CONS_ES_SERVER, WINCC_DIFF, `test_eng_srv1_is_not_master_copy` | (b) dış (F) server kopyası |
| 42 | KISMEN | os_detail `options.lifebeat`, OS_LIFEBEAT, `site_checks` lifebeat; `test_lifebeat_present_absent_unread` | (b) gerçek örnek (izlenen cihaz listesi okunmuyor) |
| 43 | YAPILDI | OS_OPC, OPC_3RD_PARTY, `_OPC_PC_RE` | - |
| 44 | YAPILDI | os_detail `web_navigator`, OS_WEB_OPTION (ister formu ile karşılaştırma); `test_web_option_vs_isterler` | - |
| 45 | YAPILDI | os_detail `users`, OS_USER_ADMIN (kullanıcı / grup / area / yetki sayısı, şifre okunmaz); `test_user_admin_counts_no_password` | - |
| 46 | KISMEN | os_detail `time_sync`, OS_TIME_SYNC (WinCC kısmı) | (b) AS / CPU time-of-day (PK-7 veri bekler) |
| 47 | KISMEN | `netpro.PcStation.apps` | (b) gerçek örnek (BATCH / RC / MS / Web / IS); dış (G) ENGINEERED ↔ INSTALLED |
| 48 | KISMEN | `parsers/installed_sw.py`, `test_no_export_means_none` | (b) dış (G) |
| 49 | KISMEN | `site_checks` win_sql | (b) dış (G / F) |
| 50 | KAPSAM DIŞI | IPC spec ekipte | - |
| 51 | YAPILDI | `site_checks` nic | (b) dış (F) değer |
| 52 | YAPILDI | `site_checks` virt, ister formu | (b) dış (I) değer |
| 53 | YAPILDI | R17 QA kalıbı (`qa_claims`), `confirm.data_requests` 'hardening' satırı; `test_cyber_row_has_no_compliance_claim` | (b) dış (I) hardening içeriği |
| 54 | KISMEN | `licenses.build_view`, `parsers/alm_keys.py` | (b) dış (H) |
| 55 | YAPILDI | `po_count.as_po_meldom`, `test_po_summary_line_unread_and_per_project` | (b) gerçek örnek (2. proje teyidi) |
| 56 | YAPILDI | `Info.LicCount` | - |
| 57 | YOK | - | (b) dış (I) |
| 58 | KISMEN | AS_MIN_PO_MEMORY, `min_po_by_memory.csv` | (b) gerçek örnek (CPU bellek) |
| 59 | YAPILDI | `licenses._step_rows`, `test_licenses_chain.py` | - |
| 60 | YAPILDI | `staged_path_from`, roadmap `INTERNAL` | - |
| 61 | YAPILDI | `install_mode_rows` (ES / OS server / client / PH), `report.DIRECT_UPDATE_RULE`, `tests/test_roadmap_procedure.py` | - |
| 62 | YAPILDI | `compile_sequence` (12 adım; sıra iç prosedür, kaynaklı kısımlar Readme) | - |
| 63 | YAPILDI | `roadmap.download_impact` (DL_NO yalnız HW bulgusu yoksa; HW bulgusu varsa MANUAL), `tests/test_download_impact.py` | (b) karar: SFC + 410-5H ve F kombinasyonu için kaynaklı kural |
| 64 | KISMEN | `site_checks` online_as; `an.loadprot` (envanter 'Yükleme'), `report.es_last_download_line` (Ek A); `test_loadprot_wiring.py`, `test_appendix_has_driver_and_loadprot_lines_only_when_data` | online karşılaştırma (b) dış (E); check yok (yargı yok, bilinçli) |
| 65 | YAPILDI | CONS_ES_SERVER copy, CONS_CLIENTS | (b) dış (F) server kopyası |
| 66 | YAPILDI | `confirm.data_requests` (batch_rc, archive_move, hardening); `test_data_requests_new_rows`, `test_cyber_row_has_no_compliance_claim` | - |
| 67 | YAPILDI | `dry_run_plan` (AS / OS / F / haberleşme; yalnız bulgudan veya iç prosedür) | - |
| 68 | YAPILDI | `confirm.site_checks`, `test_data_requests_and_site_checks` | - |
| 69 | YAPILDI | `finding_status` + Severity; dahili `readiness.risk_of` (BLOCKER / HIGH / MEDIUM / LOW / INFORMATION / NOT VERIFIED) -> `findings.json`; `test_finding_model.py` | - |
| 70 | YAPILDI | `Confidence` HIGH / LOW; `readiness.confidence_level_of` (HIGH / MEDIUM / LOW / NOT VERIFIABLE) yalnız `findings.json` / `forensic_coverage.json`; kullanıcıya gösterilmez (K-1 onayı bekler) | karar K-1 (gösterim) |
| 71 | YAPILDI | `Finding.sources`, `qa_source_paths` | - |
| 72 | YAPILDI | `report.REFERENCES` | - |
| 73 | KAPSAM DIŞI | CLAUDE.md "kısa" ilkesi | - |
| 74 | YAPILDI | `readiness_dimensions`, `verdict_state` → `_decision_base(an, state)` (başlık boyut durumundan), rapor.json / index 'readiness'; `test_verdict_ready_and_title`, `test_verdict_conditional_is_appended_not_hidden`, `test_verdict_no_data_when_nothing_assessable` | - |
| 75 | YAPILDI | `qa_claims` (R13 dahil), `qa_contra_*`, `confirm.FORBIDDEN`; `test_r13_stop_free_claims_are_caught`, `test_demo_outputs_have_no_r13_claim`, `tests/test_behavior_guards.py` | - |

## Locator 0A–0AT

| Kod | Durum | Kanıt | Bekliyor |
|---|---|---|---|
| 0A | YAPILDI | `CoverageRow.internal()` (found_path, extraction_method, input_kind), `forensic_coverage.json` | - |
| 0B | YAPILDI | `discovery` | - |
| 0C | YAPILDI | `source.py` | - |
| 0D | YAPILDI | `_TolerantParser`, `probes.py` | - |
| 0E | YAPILDI | `subblk.RawMemoFile` | - |
| 0F | YAPILDI | `symbols.py`, `test_symbols.py` | (b) gerçek örnek (kullanılmayan sembol, Düşük) |
| 0G | KISMEN | discovery marker `s7asrcom`, `probes.source_probe`, `parsers/s7sources.py` + `analyze.collect_sources` (source listesi: STL / SCL sayısı; envanter 'S7 source (STL / SCL)'), `parsers/source_trace.trace_blocks` (isim + tür uyumu, 8 adımlı arama), `test_s7sources.py`, `test_source_trace.py` | (b) gerçek örnek (block ↔ source eşlemesi) |
| 0H | KISMEN | ES_MAP, LOADREFS, `cfc_charts` (DOTS02 chart listesi), `parsers/cfc_export.py` (CFC export CSV), `parsers/sct_overview.py` (MP_Overview / CFC_HWC_data); `test_cfc_export.py`, `test_sct_overview.py` | chart içeriği KAPSAM DIŞI (karar); export gelmeyen projede okunmaz (dış veri: CFC export) |
| 0I | YAPILDI | FB300, SfcRtBase | - |
| 0J | YAPILDI | LIB_MASTERDATA_DIFF | - |
| 0K | KISMEN | `hwtree.py`, `LISTED_FW_UNKNOWN` | (b) gerçek örnek (submodule / interface) |
| 0L | KISMEN | `netze.py` TS_ADR + PROFIBUS baud | (b) gerçek örnek (baud kodu 2 teyidi, master system) |
| 0M | KISMEN | hwtree PN modülleri | (b) gerçek örnek (device no, topoloji) |
| 0N | YAPILDI | `netpro.py`, `test_netpro_integration.py` | - |
| 0O | YAPILDI | `gsd` / `gsdml` kapsam satırları, `.gsd/.gse/.gsg` marker | (b) dış (D / J) |
| 0P | YAPILDI | `gsdml` marker, kapsam satırı `gsdml` | - |
| 0Q | KISMEN | PDM_PARAM, LIC_PDM_TAGS | (b) gerçek örnek (hwtree PDM); dış (G / J) |
| 0R | YAPILDI | `discovery.os_projects`, `unmatched_os_copies` | - |
| 0S | YAPILDI | `pick_wincc_build`, `wincc_role` | - |
| 0T | KISMEN | os_detail `pdl` | (b) gerçek örnek (PCS7CustomPictures / üretilen) |
| 0U | YAPILDI | `block_icon_migration`, OS_TEMPLATE_CONTROL (TemplateControl.cfg / PCS7BlockIconMigration.cfg varlığı); `test_template_control_presence_only` | - |
| 0V | KISMEN | `scripts.c_function`, `wincc_scripts` | (b) gerçek örnek (aplib ayrımı) |
| 0W | YAPILDI | `STANDARD_PAS` | - |
| 0X | YAPILDI | os_detail `embedded`, `os_script_summary`, OS_CUSTOM_PDL_SCRIPT | - |
| 0Y | YAPILDI | `wincc_mdf`, `test_scan_not_validated_gives_no_counts` | - |
| 0Z | YAPILDI | os_detail `archive`, satır `archive_cfg` | - |
| 0AA | YAPILDI | ARCHIVES, satır `runtime_archive` (beklenen yokluk: D) | - |
| 0AB | KISMEN | PH PC station, coverage 'Process Historian', `readiness` 'ph' satırı (PH ağacı okundu / okunamadı ayrımı); `test_readiness_ph_unread_vs_read` | (b) dış (F / G); doküman lazım: PH backup biçimi |
| 0AC | KISMEN | Müşteri sorusu (BATCH / RC / IS) | (b) dış (F / G) |
| 0AD | KISMEN | NetPro PC station uygulamaları | (b) gerçek örnek (app kodları); dış (G) INSTALLED |
| 0AE | KISMEN | `installed_sw.py` | (b) dış (G) |
| 0AF | YAPILDI | `site_checks` win_sql (saha maddesi) | (b) dış (G / F) değer |
| 0AG | KISMEN | `alm_keys.py` | (b) dış (H) |
| 0AH | KISMEN | os_detail diller, OS_LANG_MISMATCH | (b) gerçek örnek (ES proje dili) |
| 0AI | KISMEN | `parsers/plant_hierarchy.py`, `test_plant_hierarchy.py` | (b) gerçek örnek (2. örnek, ACIK #1) |
| 0AJ | YOK | - (CFC export block type sayıları CMT sayılmaz: `report.source_cmt_lines` CMT eşlemesi iddia etmez; `test_cmt_line_with_export`) | (b) gerçek örnek (CMT / control module); doküman lazım: CMT nesne tanımı |
| 0AK | YAPILDI | `batch` marker, `batch.ini` izi (`readiness` 'batch' satırı, `forensics.probable_subsystem`), satır `batch`, `data_requests` batch_rc; `test_batch_ini_marks_trace`, `test_readiness_batch_row_trace_wording` | - |
| 0AL | KISMEN | `routecontrol` klasör marker, satır `route_control` | (b) gerçek örnek (RC proje dosya kalıbı kaynakla teyit) |
| 0AM | YAPILDI | `block_category`, `known_integrators.json`, `_SC` kuralı | - |
| 0AN | KISMEN | author → integrators → XUTILS | (b) gerçek örnek (source dosyası adımı) |
| 0AO | KISMEN | `analyze._versions`, `quality.station_sure` | (b) karar (genel kural) |
| 0AP | YAPILDI | `readiness.backup_map` → `backup_map.json` (cli; dahili, maskeli); `test_backup_map_sections_and_privacy` | - |
| 0AQ | YAPILDI | kapsam tablosu 29 satır + "Dış girdi" sütunu | - |
| 0AR | YAPILDI | `CoverageRow.reason`, `checks.NotChecked.reason_class` (`test_notchecked_reason_class_and_compat`), unknown.log `[sınıf: …]`, `quality.reason_class_counts`, `qa.qa_reason_missing` (REASON_MISSING), `excel_report` 'Analiz_Edilemeyenler'; `test_qa_reason_missing`, `test_backup_map_sections_and_privacy` ailesi | - |
| 0AS | YAPILDI | `readiness.BACKUP_KINDS` + `DiscoveryResult.input_kinds` (project / multiproject / os_only / library / diagnostics / pc_image / export_only + os_server_copy / runtime_archive / batch / route_control / master_data_library / ph_backup = 13 tür), `input_kind` satır etiketi; `test_pc_image_kind_and_label_set`, `test_new_backup_kinds` | - |
| 0AT | YAPILDI | full raporda kapsam tablosu 'Hazırlık boyutları' ve 'Tablo 1'den önce (Word'de yok) | - |

## Davranış kuralları (75)

28 kuralın 28'i kod + test (+ QA) ile kilitli: R2, R3, R4, R7, R10, R11, R13, R17, R18, R22, R23, R24, R26 dahil (`tests/test_behavior_guards.py`, `qa_claims`, `qa_contra_not_found_unsupported`, `qa_contra_fw_unknown`). R13: `qa.py` "kesintisiz / stop-free" kalıbı + `test_r13_stop_free_claims_are_caught`; DL_NO HW bulgusu varken verilmez (`download_impact`).

## Kalan maddeler: iki grup

**(a) Araçla hâlâ kapanabilir**
- Yok. Önceki (a) listesindeki PK-1 / PK-2 / PK-3 / PK-4 / PK-6 maddeleri kodda ve testte kapandı (satırlar yukarıda); v2 P2-2 / P2-6 / P2-7 de kodda (`docs/PROMPT_V2_CHECKLIST.md`).
  35 (OS_TAG_KIND) ve 42 (OS_LIFEBEAT) check'leri var; kalan kısım okuyucunun gerçek `.mdf` örneğiyle genişletilmesi (b).

**(b) Dış veri / gerçek örnek / karar**
- Gerçek örnek (B): 3, 5, 6, 7, 8, 15, 17, 18, 19, 20, 23, 25, 27, 29, 30, 31, 34, 35 (iç / dış tag okuma), 36, 42 (izlenen cihaz listesi), 46, 47, 58; 0G, 0K, 0L, 0M, 0Q, 0T, 0V, 0AD, 0AH, 0AI, 0AJ, 0AL, 0AN. Planlanan PK-7 (.cfg + backup çifti) bu gruba girer.
- Dış (D–J): 1, 9, 21, 24, 26, 37, 39, 40, 48, 49, 53 (içerik), 54, 57, 64 (online E); 0AB, 0AC, 0AE, 0AF, 0AG, 0O, 0Q (kurulu PDM).
- Karar: 11 (DRIVER71), 16 / 0H (CFC içeriği: KAPSAM DIŞI), 63 (SFC + 410-5H ve F kombinasyonları), 70 (K-1 gösterim), 0AO; v2 kararları K-2 (`_SC` library sınıfı) ve K-3 (`.s7h` firmware) `PROMPT_V2_CHECKLIST.md` §6.
- Gerçek örnek / dış veriye bağlı yeni açıklar (son tur): PN IO system kodu 1316787 ve PN device number eşlemesi (20, 0M), baud kodu 2 (19, 0L), CPU OB1 PIP / clock / OB85 / work memory (.cfg + backup çifti: 5, 6), block ↔ source eşlemesi (7, 8, 0G, 0AN), chart yorumu (16), SFC adım içeriği (15).

## Paket durumu (özet; ayrıntı `PROMPT_KAPSAM.md` §5b)

| Paket | Durum | Açık (a) | Açık (b) |
|---|---|---|---|
| PK-1 | Tamam (29 satır, `forensic_coverage.json`, `backup_map.json`, markers, REASON_MISSING, 'Analiz_Edilemeyenler', girdi etiket kümesi, MP dışı proje etiketi, siber satırı) | - | siber içerik (I), arşiv verisi (D) |
| PK-2 | Tamam (Ek A script, `verdict_state` + hüküm başlığı, `qa_claims` R13 dahil, `test_behavior_guards.py`) | - | - |
| PK-3 | Kısmen: `an.loadprot` + Ek A 'ES son yükleme (log)', `source_probe`, `parsers/s7sources.py` (source listesi okunur, analiz + envanter + paket bağlı), `parsers/source_trace.py` (block başına kaynak izi) | - | block ↔ source eşlemesi (s7asrcom'da eşleme kaydı yok; 7, 8, 0G, 0AN gerçek örnek); online karşılaştırma (E) |
| PK-4 | 10 check yazıldı (OS_PICTURE_TREE_PH, OS_TIME_SYNC, OS_CUSTOM_PDL_SCRIPT, OS_LANG_MISMATCH, OS_CONN_TYPES, OS_TEMPLATE_CONTROL, OS_TAG_KIND, OS_LIFEBEAT, OS_WEB_OPTION, OS_USER_ADMIN); OS_EMBEDDED_SCRIPT ayrı kurulmadı (OS_CUSTOM_PDL_SCRIPT kapsıyor) | - | 29, 30, 31, 35 / 42 (okuma), 36, 46, 0T, 0V, 0AH |
| PK-5 | §5'te tanımlı değil (numara boş) | - | - |
| PK-6 | Tamam (compile 12 adım, dry-run, kurulum, DL_NO HW, `driver_compile_lines`) | - | SFC + 410-5H / F kombinasyonu (karar) |
| PK-7 | Başlamadı | - | gerçek .cfg + backup çifti |
