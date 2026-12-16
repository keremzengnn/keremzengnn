# Siemens prompt checklist (kısa)

Tarih 2026-12-16, HEAD `36b0eec`. Ayrıntı ve gerekçe: `docs/PROMPT_KAPSAM.md` (§1 bölümler, §2 locator, §3 davranış kuralları, §5 paketler).
Durum: YAPILDI / KISMEN / YOK / KAPSAM DIŞI. Paket: PK-1…PK-7 (`docs/GECE_PLANI.md` #10–#16); "dış" = yalnız dış veri (D–J) kalan.
Güncelleme kuralı: paket kapanınca ilgili satır koda / teste bakılarak değiştirilir, tahminle değil.

**Sayım:** 0–75: YAPILDI 30 · KISMEN 42 · YOK 2 · KAPSAM DIŞI 2. 0A–0AT: YAPILDI 14 · KISMEN 28 · YOK 4. Davranış kuralı: 15 / 28 kilitli.
İki tablodaki KISMEN'lerin 16'sında kalan yalnız dış veri (D–J), gerçek örnek ya da karar; bunlar araç tarafında kapanmaz, istenecek veri / saha maddesi olarak durur.

## Bölümler 0–75

| # | Durum | Kanıt | Paket |
|---|---|---|---|
| 0 | KISMEN | `readiness.coverage_table` (12 alt sistem), `test_table_shape_and_language` | PK-1 |
| 1 | YAPILDI | `analyze._versions`, `test_pcs7_conflict_no_guess` | dış (G) |
| 2 | YAPILDI | `discovery`, `blockmap.orphan_s7h` | PK-1 (MP dışı .s7p etiketi) |
| 3 | KISMEN | `hwtree.py`, envanter 'Arayüzler', `test_hwtree.py` | PK-7 |
| 4 | YAPILDI | `MatchStatus.LISTED_FW_UNKNOWN`, `test_match_fw_unknown_not_listed` | - |
| 5 | KISMEN | HW_CPU410_FW_TCIR, `test_cpu410_fw_tcir` | PK-7 (veri bekler) |
| 6 | KISMEN | LOCDATALEN, HW_CPU_RT_SFC78 | PK-7 (veri bekler) |
| 7 | YAPILDI | `parsers/subblk.py`, `test_subblk_memo.py` | PK-3 (block bazında source) |
| 8 | KISMEN | BLK_CUSTOM, `xutils.py`, `test_custom_fb_count.py` | PK-3 |
| 9 | YAPILDI | `classify_author`, `test_siemens_authors.py` | dış (I) |
| 10 | YAPILDI | LIB_INTERFACE + `block_changes_V10.0SP2.csv` | - |
| 11 | YAPILDI | LIB_PCS7_V71, LIB_LEGACY_AUTHOR | karar (DRIVER71) |
| 12 | YAPILDI | LIB_APL_V8 / MULTI_AS / BASIS_PAIR | - |
| 13 | KISMEN | LIB_MASTERDATA_DELETE, IM_DRV, `test_im_drv_instance.py` | PK-6 |
| 14 | YAPILDI | LIB_MASTERDATA_DIFF, `tests/test_masterdata_diff.py` | - |
| 15 | YAPILDI | LIB_SFC, SFC_VISU, `folder_read_gaps` | - |
| 16 | KISMEN | ES_MAP, LOADREFS, `test_loadrefs.py` | KAPSAM DIŞI (DOTS) |
| 17 | KISMEN | `comm_params.py`, `test_comm_params.py` | PK-7 (TSAP) |
| 18 | YAPILDI | `netpro.py`, COMM_ID_CONFLICT, `test_netpro*.py` | PK-7 (UDP / ISO kodu) |
| 19 | KISMEN | `netze.py` TS_ADR, `test_no_moduln2_interface_no_address` | PK-7 |
| 20 | KISMEN | HW_CPU_INT_PN, hwtree PN | PK-7 |
| 21 | KISMEN | HW_GSD_3RD_PARTY, `.gsd` marker | PK-1 |
| 22 | YAPILDI | hwtree + Released, HW_ET200SP_IM | - |
| 23 | KISMEN | `RED_IO52` author | PK-7 |
| 24 | YAPILDI | LIB_F_SYSTEM, HW_F_EXPORT_MISSING, `qa_contra_fsystem` | dış (D / I) |
| 25 | KISMEN | PDM_PARAM, LIC_PDM_TAGS, `test_parse_cfg_pdm_and_non_f` | PK-7 + PK-2 (test) |
| 26 | KISMEN | `required_setups.json`, `test_required_setups_from_authors_features_and_installed` | dış (G / I) |
| 27 | KISMEN | `wincc_role.py`, `pc_station_evidence`, `test_pc_stations.py` | PK-7 |
| 28 | YAPILDI | `pick_wincc_build`, `test_mcp_signature.py` | - |
| 29 | KISMEN | TRANSFER.LOG, os_detail `ssm_config` | PK-4 |
| 30 | KISMEN | os_detail `pdl`, `test_os_detail_full_folder` | PK-4 |
| 31 | KISMEN | os_detail `languages`, OS_LANGUAGE | PK-4 |
| 32 | KISMEN | os_detail `faceplates`, `test_custom_faceplate_exact_match` | PK-4 |
| 33 | YAPILDI | os_detail `block_icon_migration`, roadmap `_phase4` | - |
| 34 | KISMEN | `wincc_scripts.py`, os_detail `embedded`, `test_pdl_info_reads_size_actions_and_version` | PK-2 |
| 35 | KISMEN | `wincc_mdf`, `test_real_table_names_mapped_and_live_rows_used` | PK-4 |
| 36 | KISMEN | os_detail `alarm` | PK-4 |
| 37 | KISMEN | ARCHIVES, os_detail `archive` | PK-1 |
| 38 | YAPILDI | LIC_ARCHIVE_TAGS | dış (H) |
| 39 | KISMEN | PH PC station, CAS_PH | dış (F / G) |
| 40 | KISMEN | `report` IS sorusu | dış (F / G) |
| 41 | YAPILDI | CONS_ES_SERVER, `test_eng_srv1_is_not_master_copy` | - |
| 42 | KISMEN | os_detail `lifebeat`, `site_checks` | PK-4 |
| 43 | YAPILDI | OS_OPC, OPC_3RD_PARTY, `_OPC_PC_RE` | - |
| 44 | KISMEN | os_detail `web_navigator` | PK-4 |
| 45 | KISMEN | os_detail `users` | PK-4 |
| 46 | KISMEN | os_detail `time_sync`, `site_checks` time | PK-4, PK-7 |
| 47 | KISMEN | `netpro.PcStation.apps` | PK-7 |
| 48 | KISMEN | `installed_sw.py`, `test_no_export_means_none` | dış (G) |
| 49 | KISMEN | `site_checks` win_sql | dış (G / F) |
| 50 | KAPSAM DIŞI | IPC spec ekipte | - |
| 51 | YAPILDI | `site_checks` nic | - |
| 52 | YAPILDI | `site_checks` virt, ister formu | - |
| 53 | YOK | - (kod iddia etmiyor, koruma yok) | PK-2 (QA), PK-1 (veri maddesi) |
| 54 | KISMEN | `licenses.build_view`, `alm_keys.py` | dış (H) |
| 55 | YAPILDI | `po_count.as_po_meldom`, `test_po_summary_line_unread_and_per_project` | - |
| 56 | YAPILDI | `Info.LicCount` | - |
| 57 | YOK | - | dış (I) |
| 58 | KISMEN | AS_MIN_PO_MEMORY, `min_po_by_memory.csv` | PK-7 (veri bekler) |
| 59 | YAPILDI | `licenses._step_rows`, `test_licenses_chain.py` | - |
| 60 | YAPILDI | `staged_path_from`, roadmap `INTERNAL` | - |
| 61 | KISMEN | `DIRECT_UPDATE_RULE`, roadmap `_phase1` | PK-6 |
| 62 | KISMEN | roadmap P1–P5 | PK-6 |
| 63 | YAPILDI | `roadmap.download_impact`, `tests/test_download_impact.py` | PK-6 (DL_NO + HW) |
| 64 | KISMEN | `site_checks` online_as; `parse_loadprot` bağlı değil | PK-3 |
| 65 | YAPILDI | CONS_ES_SERVER copy, CONS_CLIENTS | dış (F) |
| 66 | YAPILDI | `confirm.data_requests`, `test_data_requests_and_site_checks` | PK-1 (BATCH / arşiv / güvenlik satırı) |
| 67 | KISMEN | roadmap `_phase5` FAT / SAT | PK-6 |
| 68 | YAPILDI | `confirm.site_checks` | - |
| 69 | KISMEN | `finding_status` + Severity (eşdeğer) | - |
| 70 | KISMEN | `Confidence` HIGH / LOW; kapsamda dahili medium | karar |
| 71 | YAPILDI | `Finding.sources`, `qa_source_paths` | - |
| 72 | YAPILDI | `report.REFERENCES` | - |
| 73 | KAPSAM DIŞI | CLAUDE.md "kısa" ilkesi | - |
| 74 | KISMEN | `readiness_dimensions`, `test_dimensions_states` | PK-2 |
| 75 | KISMEN | `confirm.FORBIDDEN`, `qa.py`; 13 açık kural | PK-2, PK-6, PK-1 |

## Locator 0A–0AT

| Kod | Durum | Kanıt | Paket |
|---|---|---|---|
| 0A | KISMEN | `CoverageRow` (FOUND_PATH / METHOD yok, `coverage_json` yazılmıyor) | PK-1 |
| 0B | YAPILDI | `discovery` | - |
| 0C | YAPILDI | `source.py` | - |
| 0D | YAPILDI | `_TolerantParser`, `probes.py` | - |
| 0E | YAPILDI | `subblk.RawMemoFile` | - |
| 0F | YAPILDI | `symbols.py`, `test_symbols.py` | - |
| 0G | KISMEN | `s7asrcom` marker | PK-3 |
| 0H | KISMEN | ES_MAP, LOADREFS | KAPSAM DIŞI (DOTS) |
| 0I | YAPILDI | FB300, SfcRtBase | - |
| 0J | YAPILDI | LIB_MASTERDATA_DIFF | - |
| 0K | KISMEN | `hwtree.py`, `LISTED_FW_UNKNOWN` | PK-7 |
| 0L | KISMEN | `netze.py` TS_ADR | PK-7 |
| 0M | KISMEN | hwtree PN | PK-7 |
| 0N | YAPILDI | `netpro.py` | - |
| 0O | KISMEN | `.gsd` marker | PK-1 |
| 0P | YOK | - | PK-1 |
| 0Q | KISMEN | PDM_PARAM | PK-7 |
| 0R | YAPILDI | `discovery.os_projects` | - |
| 0S | YAPILDI | `pick_wincc_build`, `wincc_role` | - |
| 0T | KISMEN | os_detail `pdl` | PK-4 |
| 0U | KISMEN | `block_icon_migration` (TemplateControl.cfg yok) | PK-4 |
| 0V | KISMEN | `scripts.c_function` | PK-4 |
| 0W | YAPILDI | `STANDARD_PAS` | - |
| 0X | KISMEN | os_detail `embedded` | PK-2 |
| 0Y | YAPILDI | `wincc_mdf`, `test_scan_not_validated_gives_no_counts` | - |
| 0Z | KISMEN | os_detail `archive` | PK-1 |
| 0AA | KISMEN | ARCHIVES | PK-1 |
| 0AB | KISMEN | PH PC station | dış (F / G) |
| 0AC | KISMEN | IS sorusu | dış (F / G) |
| 0AD | KISMEN | NetPro PC apps | PK-7 + dış (G) |
| 0AE | KISMEN | `installed_sw.py` | dış (G) |
| 0AF | YAPILDI | `site_checks` win_sql | dış (G / F) |
| 0AG | KISMEN | `alm_keys.py` | dış (H) |
| 0AH | KISMEN | os_detail diller | PK-4 |
| 0AI | KISMEN | `plant_hierarchy.py` | gerçek veri (ACIK #1) |
| 0AJ | YOK | - | KAPSAM DIŞI (kanıt yok) |
| 0AK | YOK | `data_requests` batch_rc (yalnız soru) | PK-1 |
| 0AL | YOK | aynı | PK-1 |
| 0AM | YAPILDI | `block_category` | - |
| 0AN | KISMEN | author → integrators → XUTILS | PK-3 |
| 0AO | KISMEN | sürüm önceliği, `station_sure` | - |
| 0AP | KISMEN | rapor.json `discovery` | PK-1 |
| 0AQ | KISMEN | kapsam "Dış girdi" sütunu | PK-1 |
| 0AR | KISMEN | `classify_reason`, findings.json `reason_class` | PK-1 |
| 0AS | KISMEN | OS-only / library OS / Duplicator | PK-1 |
| 0AT | KISMEN | `_readiness_section` (sonda) | PK-2 |

## Davranış kuralları (75): açık olanlar

| Kural | Eksik | Paket |
|---|---|---|
| R2 bulunamadı ≠ desteklenmiyor | genel QA kalıbı | PK-2 |
| R3 / R22 tespit edilmedi ≠ kullanılmıyor | `quote_inputs` SFC / F / LM ve PDM cümlesi testi | PK-2 |
| R4 discontinued ≠ uyumsuz | şiddet / metin testi | PK-2 |
| R7 backup ≠ online PLC | QA kalıbı (Düşük) | PK-2 |
| R10 / R11 PROFIBUS adresi / PROFINET topolojisi | çıktıda olmadığına negatif test | PK-2 |
| R13 stop-free | DL_NO HW değişimine bakmıyor (kod); "kesintisiz" QA | PK-6, PK-2 |
| R17 IEC 62443 uyumlu | QA yasak kalıbı | PK-2 |
| R18 FW bilinmeyen + "değişim gerekmiyor" | QA çelişki kontrolü | PK-2 |
| R23 0 script | Ek A / Excel 'Script' sütunu | PK-2 |
| R24 Windows çalışıyor = destekli | QA kalıbı (Düşük) | PK-2 |
| R26 backup türleri | girdi türü etiketi | PK-1 |
