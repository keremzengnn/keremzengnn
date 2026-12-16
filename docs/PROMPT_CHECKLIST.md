# Siemens prompt checklist (kısa)

Tarih 2026-12-16, HEAD `100da74`. Ayrıntı ve gerekçe: `docs/PROMPT_KAPSAM.md` (§1 bölümler, §2 locator, §3 davranış kuralları, §5 / §5b paketler, §6 kalan maddeler).
Durum: YAPILDI / KISMEN / YOK / KAPSAM DIŞI. Paket sütunu: `PK-n` = araçla kapanabilir (a); `(b) …` = gerçek örnek, dış veri veya karar gerekir.
Güncelleme kuralı: paket kapanınca ilgili satır koda / teste bakılarak değiştirilir, tahminle değil.

**Sayım:** 0–75: YAPILDI 35 · KISMEN 38 · YOK 1 · KAPSAM DIŞI 2. 0A–0AT: YAPILDI 23 · KISMEN 22 · YOK 1. Davranış kuralı: 27 / 28 kilitli (R13 kısmen).
KISMEN satırlarının çoğunda kalan kısım dış veri (D–J), gerçek örnek (B) ya da karar; bunlar araç tarafında kapanmaz.

## Bölümler 0–75

| # | Durum | Kanıt | Paket |
|---|---|---|---|
| 0 | YAPILDI | `readiness.coverage_table` (29 alt sistem), `forensic_coverage.json`; `test_forensic_coverage.py` | - |
| 1 | YAPILDI | `analyze._versions`, `test_pcs7_conflict_no_guess` | (b) dış (G) |
| 2 | KISMEN | `discovery`, `blockmap.orphan_s7h` | PK-1 (MP dışı .s7p etiketi) |
| 3 | KISMEN | `hwtree.py`, envanter 'Arayüzler', `test_hwtree.py` | (b) gerçek örnek (CPU arayüz submodule) |
| 4 | YAPILDI | `MatchStatus.LISTED_FW_UNKNOWN`, `test_match_fw_unknown_not_listed` | karar (RESTRICTIONS not sütunu, Düşük) |
| 5 | KISMEN | HW_CPU410_FW_TCIR, HW_CPU_PROPS (teyit), `download_impact`, `test_cpu410_fw_tcir` | (b) gerçek örnek (.cfg + backup çifti) |
| 6 | KISMEN | LOCDATALEN, HW_CPU_RT_SFC78 | (b) gerçek örnek (local data); priority class (dış E) |
| 7 | YAPILDI | `parsers/subblk.py`, `test_subblk_memo.py` | (b) block bazında kaynak (gerçek örnek) |
| 8 | KISMEN | BLK_CUSTOM, `xutils.py`, `test_custom_fb_count.py` | (b) source ↔ FB eşlemesi (gerçek örnek) |
| 9 | YAPILDI | `classify_author`, `test_siemens_authors.py` | (b) dış (I) resmi author listesi |
| 10 | YAPILDI | LIB_INTERFACE + `block_changes_V10.0SP2.csv` | - |
| 11 | YAPILDI | LIB_PCS7_V71, LIB_LEGACY_AUTHOR | (b) karar (DRIVER71) |
| 12 | YAPILDI | LIB_APL_V8 / MULTI_AS / BASIS_PAIR | - |
| 13 | KISMEN | LIB_MASTERDATA_DELETE, IM_DRV, `compile_sequence` adım 6 | PK-6 (AS özetinde driver / complete compile satırı) |
| 14 | YAPILDI | LIB_MASTERDATA_DIFF, `tests/test_masterdata_diff.py` | - |
| 15 | YAPILDI | LIB_SFC, SFC_VISU, `folder_read_gaps` | (b) gerçek örnek (SFC chart içeriği) |
| 16 | KISMEN | ES_MAP, LOADREFS, `test_loadrefs.py` | KAPSAM DIŞI (karar: DOTS) |
| 17 | KISMEN | `comm_params.py`, `test_comm_params.py` | (b) gerçek örnek (TSAP) |
| 18 | YAPILDI | `netpro.py`, COMM_ID_CONFLICT, `test_netpro*.py` | (b) gerçek örnek (UDP / ISO kodu) |
| 19 | KISMEN | `netze.py` TS_ADR, `test_no_moduln2_interface_no_address` | (b) gerçek örnek (baud / master system) |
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
| 32 | KISMEN | os_detail `faceplates`, `test_custom_faceplate_exact_match` | PK-4 (TemplateControl.cfg varlık kontrolü; check yok) |
| 33 | YAPILDI | os_detail `block_icon_migration`, roadmap `_phase4` | - |
| 34 | YAPILDI | `os_script_summary` (Ek A / Excel 'Script'), os_detail `embedded`, OS_CUSTOM_PDL_SCRIPT, `test_script_cell_counts_embedded_pdl_actions` | (b) gerçek örnek (DLL / OCX) |
| 35 | KISMEN | `wincc_mdf`, `test_real_table_names_mapped_and_live_rows_used` | PK-4 (iç / dış tag ayrımı) |
| 36 | KISMEN | os_detail `alarm` | (b) gerçek örnek (öncelik, Smart Alarm Hiding, MsgLock) |
| 37 | YAPILDI | ARCHIVES, os_detail `archive`, satırlar `archive_cfg` / `runtime_archive`, `archive_move` | (b) dış (D) runtime arşiv verisi |
| 38 | YAPILDI | LIC_ARCHIVE_TAGS, envanter 'Mevcut durum' | (b) dış (H) INSTALLED |
| 39 | KISMEN | PH PC station (NetPro), CAS_PH, `data_requests` ph | (b) dış (F / G) |
| 40 | KISMEN | `report` BATCH / RC / IS sorusu, `data_requests` ph | (b) dış (F / G) |
| 41 | YAPILDI | CONS_ES_SERVER, WINCC_DIFF, `test_eng_srv1_is_not_master_copy` | (b) dış (F) server kopyası |
| 42 | KISMEN | os_detail `options.lifebeat`, `site_checks` lifebeat | PK-4 (lifebeat check yok); izlenen cihaz listesi (b) gerçek örnek |
| 43 | YAPILDI | OS_OPC, OPC_3RD_PARTY, `_OPC_PC_RE` | - |
| 44 | KISMEN | os_detail `web_navigator` (envanter) | PK-4 (web check / rapor yok) |
| 45 | KISMEN | os_detail `users` (PW_USER / PW_AREA / PW_PERM sayısı) | PK-4 (kullanıcı / grup ayrımı) |
| 46 | KISMEN | os_detail `time_sync`, OS_TIME_SYNC (WinCC kısmı) | (b) AS / CPU time-of-day (PK-7 veri bekler) |
| 47 | KISMEN | `netpro.PcStation.apps` | (b) gerçek örnek (BATCH / RC / MS / Web / IS); dış (G) ENGINEERED ↔ INSTALLED |
| 48 | KISMEN | `parsers/installed_sw.py`, `test_no_export_means_none` | (b) dış (G) |
| 49 | KISMEN | `site_checks` win_sql | (b) dış (G / F) |
| 50 | KAPSAM DIŞI | IPC spec ekipte | - |
| 51 | YAPILDI | `site_checks` nic | (b) dış (F) değer |
| 52 | YAPILDI | `site_checks` virt, ister formu | (b) dış (I) değer |
| 53 | KISMEN | R17 QA kalıbı (`qa_claims`); `data_requests` siber satırı yok | PK-1 (satır); içerik (b) dış (I) |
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
| 64 | KISMEN | `site_checks` online_as; `an.loadprot` (envanter 'Yükleme') | PK-3 (rapor / check'e bağlama); online karşılaştırma (b) dış (E) |
| 65 | YAPILDI | CONS_ES_SERVER copy, CONS_CLIENTS | (b) dış (F) server kopyası |
| 66 | KISMEN | `confirm.data_requests` (batch_rc, archive_move) | PK-1 (siber güvenlik satırı) |
| 67 | YAPILDI | `dry_run_plan` (AS / OS / F / haberleşme; yalnız bulgudan veya iç prosedür) | - |
| 68 | YAPILDI | `confirm.site_checks`, `test_data_requests_and_site_checks` | - |
| 69 | KISMEN | `finding_status` + Severity (eşdeğer) | (b) karar (HIGH / MEDIUM birleşik) |
| 70 | KISMEN | `Confidence` HIGH / LOW; kapsamda dahili medium | (b) karar (bulgu modelinde MEDIUM) |
| 71 | YAPILDI | `Finding.sources`, `qa_source_paths` | - |
| 72 | YAPILDI | `report.REFERENCES` | - |
| 73 | KAPSAM DIŞI | CLAUDE.md "kısa" ilkesi | - |
| 74 | KISMEN | `readiness_dimensions`, `verdict_state` (rapor.json / index 'readiness'), `test_verdict_*` | PK-2 (genel hüküm başlığı hâlâ bulgu tabanlı `_decision_base`) |
| 75 | KISMEN | `qa_claims`, `qa_contra_*`, `tests/test_behavior_guards.py` | PK-2 (R13 "kesintisiz" QA kalıbı) |

## Locator 0A–0AT

| Kod | Durum | Kanıt | Paket |
|---|---|---|---|
| 0A | YAPILDI | `CoverageRow.internal()` (found_path, extraction_method, input_kind), `forensic_coverage.json` | - |
| 0B | YAPILDI | `discovery` | - |
| 0C | YAPILDI | `source.py` | - |
| 0D | YAPILDI | `_TolerantParser`, `probes.py` | - |
| 0E | YAPILDI | `subblk.RawMemoFile` | - |
| 0F | YAPILDI | `symbols.py`, `test_symbols.py` | (b) gerçek örnek (kullanılmayan sembol, Düşük) |
| 0G | KISMEN | discovery marker `s7asrcom`, `probes.source_probe` | (b) gerçek örnek (block ↔ source) |
| 0H | KISMEN | ES_MAP, LOADREFS | KAPSAM DIŞI (karar: DOTS) |
| 0I | YAPILDI | FB300, SfcRtBase | - |
| 0J | YAPILDI | LIB_MASTERDATA_DIFF | - |
| 0K | KISMEN | `hwtree.py`, `LISTED_FW_UNKNOWN` | (b) gerçek örnek (submodule / interface) |
| 0L | KISMEN | `netze.py` TS_ADR | (b) gerçek örnek (baud, master system) |
| 0M | KISMEN | hwtree PN modülleri | (b) gerçek örnek (device no, topoloji) |
| 0N | YAPILDI | `netpro.py`, `test_netpro_integration.py` | - |
| 0O | YAPILDI | `gsd` / `gsdml` kapsam satırları, `.gsd/.gse/.gsg` marker | (b) dış (D / J) |
| 0P | YAPILDI | `gsdml` marker, kapsam satırı `gsdml` | - |
| 0Q | KISMEN | PDM_PARAM, LIC_PDM_TAGS | (b) gerçek örnek (hwtree PDM); dış (G / J) |
| 0R | YAPILDI | `discovery.os_projects`, `unmatched_os_copies` | - |
| 0S | YAPILDI | `pick_wincc_build`, `wincc_role` | - |
| 0T | KISMEN | os_detail `pdl` | (b) gerçek örnek (PCS7CustomPictures / üretilen) |
| 0U | KISMEN | `block_icon_migration` | PK-4 (TemplateControl.cfg varlığı) |
| 0V | KISMEN | `scripts.c_function`, `wincc_scripts` | (b) gerçek örnek (aplib ayrımı) |
| 0W | YAPILDI | `STANDARD_PAS` | - |
| 0X | YAPILDI | os_detail `embedded`, `os_script_summary`, OS_CUSTOM_PDL_SCRIPT | - |
| 0Y | YAPILDI | `wincc_mdf`, `test_scan_not_validated_gives_no_counts` | - |
| 0Z | YAPILDI | os_detail `archive`, satır `archive_cfg` | - |
| 0AA | YAPILDI | ARCHIVES, satır `runtime_archive` (beklenen yokluk: D) | - |
| 0AB | KISMEN | PH PC station, coverage 'Process Historian' | (b) dış (F / G) |
| 0AC | KISMEN | Müşteri sorusu (BATCH / RC / IS) | (b) dış (F / G) |
| 0AD | KISMEN | NetPro PC station uygulamaları | (b) gerçek örnek (app kodları); dış (G) INSTALLED |
| 0AE | KISMEN | `installed_sw.py` | (b) dış (G) |
| 0AF | YAPILDI | `site_checks` win_sql (saha maddesi) | (b) dış (G / F) değer |
| 0AG | KISMEN | `alm_keys.py` | (b) dış (H) |
| 0AH | KISMEN | os_detail diller, OS_LANG_MISMATCH | (b) gerçek örnek (ES proje dili) |
| 0AI | KISMEN | `parsers/plant_hierarchy.py`, `test_plant_hierarchy.py` | (b) gerçek örnek (2. örnek, ACIK #1) |
| 0AJ | YOK | - | (b) gerçek örnek (CMT / control module) |
| 0AK | YAPILDI | `batch` marker, satır `batch`, `data_requests` batch_rc | - |
| 0AL | KISMEN | `routecontrol` klasör marker, satır `route_control` | (b) gerçek örnek (RC proje dosya kalıbı kaynakla teyit) |
| 0AM | YAPILDI | `block_category`, `known_integrators.json`, `_SC` kuralı | - |
| 0AN | KISMEN | author → integrators → XUTILS | (b) gerçek örnek (source dosyası adımı) |
| 0AO | KISMEN | `analyze._versions`, `quality.station_sure` | (b) karar (genel kural) |
| 0AP | KISMEN | rapor.json `discovery` | PK-1 (`backup_map` bölümleri yok) |
| 0AQ | YAPILDI | kapsam tablosu 29 satır + "Dış girdi" sütunu | - |
| 0AR | KISMEN | `CoverageRow.reason`, unknown.log `[sınıf: …]`, `quality.reason_class_counts` | PK-1 (QA `REASON_MISSING` yok; Excel 'Analiz_Edilemeyenler' sayfası kodda yok) |
| 0AS | KISMEN | `input_kind` (backup / export / customer / online), OS-only, Duplicator | PK-1 (etiket kümesi proje / MP / library / diag / PC imajı değil) |
| 0AT | YAPILDI | full raporda kapsam tablosu 'Hazırlık boyutları' ve 'Tablo 1'den önce (Word'de yok) | - |

## Davranış kuralları (75): açık olan

| Kural | Açık kısım | Paket |
|---|---|---|
| R13 stop-free | "kesintisiz" QA kalıbı yok; DL_NO kaynaklı değil (HW düzeltildi) | PK-2 |

R2, R3, R4, R7, R10, R11, R17, R18, R22, R23, R24, R26 kod + test (+ QA) ile kilitli (`tests/test_behavior_guards.py`, `qa_claims`, `qa_contra_not_found_unsupported`, `qa_contra_fw_unknown`).

## Kalan maddeler: iki grup

**(a) Araçla hâlâ kapanabilir**
- PK-1: 2 (MP'ye bağlı olmayan .s7p etiketi); 0AP (`backup_map`); 0AR (QA `REASON_MISSING`; Excel sayfası yok); 0AS (girdi etiket kümesi); 53 / 66 (siber güvenlik `data_requests` satırı).
- PK-2: 74 (genel hüküm başlığı boyutlardan türemiyor); 75 / R13 ("kesintisiz" QA kalıbı).
- PK-3: 64 (`an.loadprot` rapor / check'e bağlı değil).
- PK-4: 32 / 0U (TemplateControl.cfg; check yok); 35 (iç / dış tag); 42 (lifebeat check); 44 (web check); 45 (kullanıcı / grup).
- PK-6: 13 (AS özetinde driver / complete compile satırı).

**(b) Dış veri / gerçek örnek / karar**
- Gerçek örnek (B): 3, 5, 6, 7, 8, 15, 17, 18, 19, 20, 23, 25, 27, 29, 30, 31, 34, 36, 46, 47, 58; 0G, 0K, 0L, 0M, 0Q, 0T, 0V, 0AD, 0AH, 0AI, 0AJ, 0AL, 0AN. Planlanan PK-7 (.cfg + backup çifti) bu gruba girer.
- Dış (D–J): 1, 9, 21, 24, 26, 37, 39, 40, 48, 49, 53 (içerik), 54, 57, 64 (online E); 0AB, 0AC, 0AE, 0AF, 0AG, 0O, 0Q (kurulu PDM).
- Karar: 11 (DRIVER71), 16 / 0H (CFC içeriği: KAPSAM DIŞI), 63 (SFC + 410-5H ve F kombinasyonları), 69, 70, 0AO.

## Paket durumu (özet; ayrıntı `PROMPT_KAPSAM.md` §5b)

| Paket | Durum | Açık (a) | Açık (b) |
|---|---|---|---|
| PK-1 | Adlandırılan kısım tamam (29 satır, `forensic_coverage.json`, markers) | 2, 0AP, 0AR, 0AS, 53 / 66 satırı | siber içerik (I), arşiv verisi (D) |
| PK-2 | Adlandırılan kısım tamam (Ek A script, `verdict_state`, `qa_claims`, `test_behavior_guards.py`) | 74, R13 | - |
| PK-3 | Kısmen: `an.loadprot`, `source_probe` | 64 | `s7sources` / `source_fbs` yok (7, 8, 0G, 0AN) |
| PK-4 | 5 check yazıldı (OS_PICTURE_TREE_PH, OS_TIME_SYNC, OS_CUSTOM_PDL_SCRIPT, OS_LANG_MISMATCH, OS_CONN_TYPES). Planlanan OS_LIFEBEAT, OS_WEB_OPTION, OS_EMBEDDED_SCRIPT, OS_TEMPLATE_CONTROL yok | 32 / 0U, 35, 42, 44, 45 | 29, 30, 31, 36, 46, 0T, 0V, 0AH |
| PK-5 | §5'te tanımlı değil (numara boş) | - | - |
| PK-6 | Adlandırılan kısım tamam (compile 12 adım, dry-run, kurulum, DL_NO HW) | 13 | - |
| PK-7 | Başlamadı | - | gerçek .cfg + backup çifti |
