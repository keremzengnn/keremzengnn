# Siemens prompt v2 checklist ("Complete project backup forensics", 151 bölüm + FINAL)

Tarih 2026-12-17, durumlar HEAD `1f9e669`'a (Dalga 1-3 birleşik) göre koda / teste bakılarak yeniden doğrulandı; kanıt sembolü kodda yoksa durum yükseltilmedi. v1 listesi: `docs/PROMPT_CHECKLIST.md` (0–75, 0A–0AT); bu dosya yalnız v2'de **yeni / farklı** olanı izler.
Prompt metni repoda değil (kullanıcı mesajı). Durum: YAPILDI / KISMEN / YOK / KAPSAM DIŞI. Kanıt = fonksiyon / test.
Çözüm sınıfı: **(a)** araçla kodlanabilir · **(b)** backup'tan çözülebilir, gerçek paketle format araştırması gerekir · **(d)** dış veri (D–J) · **karar**.

**Sayım:** yeni / farklı 51 madde (5 genel kural + 46 bölüm): YAPILDI 24 · KISMEN 21 · YOK 3 · KAPSAM DIŞI 3 (başlangıç: 2 · 35 · 11 · 3). Sayım `tests/test_checklist_counts.py` ile tablodan kilitlidir; 'Bekliyor' sütunu KISMEN / YOK satırında boş olamaz.
Paket durumu: P2-1, P2-3, P2-4, P2-5 YAPILDI; P2-2 (`forensics.py`, `backup_graph.py`, `probes.parser_generations`), P2-6 (`parsers/source_trace.py`, `subblk.origin_class`), P2-7 (`hwtree._crosscheck_s7h`) kodda ve testte; P2-8 kısmen (girdi matrisi + Source / CMT satırı bağlandı).
Önceki sayıma göre (15 · 26 · 7 · 3) değişen satırlar: YAPILDI'ya geçen 5, 6, 13, 114, 120, 121, 122, 142, 148; KISMEN'e çıkan 79, 130 (önceden YOK). Doküman kaynağı: `version_rules.py` (kod commit'li; veri `data/pcs7_version_rules.json` `.gitignore`'da, her makinede `tools/extract_version_rules.py` ile yerelde üretilir) hiçbir satırın tek kanıtı değildir.
Dalgalar (kod): W1 = CFC chart deposu + s7asrcom source parser'ları ve analiz / envanter / paket bağlama (`cfc_charts`, `s7sources`, `test_chart_wiring.py`); W2 = OS `.mdf` tag / kullanıcı / alarm / dil okuyucu + os_detail (`wincc_mdf`, `os_detail`, envanter 'OS detayı'); W3 = HW CPU parametre + PROFIBUS baud okuyucu ve envanter 'CPU parametreleri' sayfası (`hwtree`, `netze`).
Kalan 105 bölüm v1 satırıyla aynı (eşleme §2); durumları v1'deki gibi.

## 1. Kullanıcı çıktısı ↔ dahili model sınırı (CLAUDE.md 'Belirsizlik dili')

- Kanıt sınıfı (A–F), 4 seviyeli güven, neden sınıfı (A–L), risk sınıfı (BLOCKER…NOT VERIFIED) **yalnız** `findings.json`,
  `forensic_coverage.json`, `backup_map.json`, `unknown.log` içinde. `report_ir.json`, rapor (docx / html / md), Excel, envanter,
  index.html, yol haritası, teklif dosyalarına **girmez**.
- Kullanıcı yine iki grup görür: ana tablo (yalnız `Confidence.HIGH`) + 'Teyit edilecek noktalar'; dış girdi = 'İstenecek veri' / 'Saha'.
  v2 135 ("ayrı bölümler") bu üç grupla karşılanır; harf / İngilizce etiket kullanıcıya gösterilmez.
- Kilit: P2-1 testi demo + mock çıktısında `evidence_class`, `VERIFIED PROJECT FACT`, `ENGINEERING INTERPRETATION`, `NOT VERIFIABLE`,
  `MISSING_REASON`, `KANIT`, `ÇIKARIM`, `heuristic`, `MEDIUM` taraması; P2-3 aynı listeyi `qa_forbidden_words`'e ekler.
- `Confidence` enum'u (HIGH / LOW) ve `Finding.verified` değişmez: MEDIUM yalnız JSON'da türetilir (rendering etkilenmez).

### Eşleme önerisi (dahili, `readiness.py`)

| v2 kavramı | Türetme kuralı (mevcut veriden) |
|---|---|
| A Verified project fact | `confidence == HIGH` ve `sources`'ta mühendislik verisi yolu (DBF / .cfg / .s7h / .mcp / .mdf) |
| B Verified backup file fact | HIGH ve kanıt yalnız dosya varlığı (marker'lı check'ler: ARCHIVES, batch / RC satırı, GSD marker); `EVIDENCE_BY_CHECK` ile |
| C Documented Siemens requirement | proje verisinden bağımsız kural satırı (LICENSES, OS_PO_INCREASE, version_note, DIRECT_UPDATE_RULE); `EVIDENCE_BY_CHECK` |
| D Engineering interpretation | `confidence == LOW`, `confirm_action` boş (blockmap Jaccard, OS rolü addan, `wincc_family`) |
| E Risk / hypothesis | `confidence == LOW` ve `confirm_action` dolu (BLK_UNUSED, HW_CPU_PROPS …) |
| F Customer input required | `an.not_checked` girdisi (neden D–J, K) ve `confirm.data_requests` |
| Kural "D/E asla A" | LOW bulgu A/B/C alamaz (test) |
| Güven HIGH / MEDIUM / LOW / NOT VERIFIABLE | HIGH = `Confidence.HIGH`; MEDIUM = iki farklı kaynak türü uyumlu (`analyze._versions` iki kaynak, blockmap + symbol çapraz kontrol, `CoverageRow.internal_conf == "medium"`); LOW = diğer LOW; NOT VERIFIABLE = `not_checked` |
| Neden K (ilişki için mühendislik aracı) | blockmap eşlenemeyen program, CFC bağlantıları / DOTS (KAPSAM DIŞI kararı), SFC iç yapısı, PN device no, CPU parametreleri (clock / OB85 / PIP) |
| Neden L (backup bozuk / eksik) | kesik SUBBLK.DBF (`truncated_records`), DBF var DBT yok, zip / okuma hatası, `linkhrs` ↔ klasör tutarsızlığı |

K / L eklemek mevcut testleri bozmaz (`REASON_CLASSES` sözlüğü genişler; testler `in REASON_CLASSES` kontrol ediyor). Kullanıcı metni
`REASON_PLAIN` üzerinden düz Türkçe: K "SIMATIC Manager'da açılarak çözülür", L "backup eksik veya bozuk görünüyor".

### Finding data model (131) ↔ mevcut `findings.json`

| v2 alanı | Bugün | Fark / öneri (P2-1) |
|---|---|---|
| finding_id | `fid` (F-001…) | `not_checked` kayıtlarında yok -> `NC-001…` |
| category | yok | `report.dimension_of(check_id)` |
| subsystem | yok | check -> kapsam anahtarı (`CoverageRow.key`) eşlemesi |
| title | `title` | aynı |
| project / station / AS-OS / object | `scope` (tek metin) | `scope` korunur; `project`, `station`, `object` ayrı alan (bilinmiyorsa boş) |
| current_value | `detail` içinde | ayrı alan yalnız check değeri verirse (ilk tur boş kalabilir) |
| target_requirement | Check `manual_ref` | `CHECKS` listesinden |
| status | `status` (BLOCKER / RİSK / BİLGİ / VERİ YOK) | aynı |
| risk | `severity` + `blocking` | `risk` = BLOCKER / HIGH / MEDIUM / LOW / INFORMATION / NOT VERIFIED (126) |
| evidence_class | yok | yukarıdaki kural |
| confidence | `confidence` (high / low), `guven` | `confidence_level` 4 seviye (eski alanlar kalır: revision / index / QA okuyor) |
| backup_source_path / Siemens_source | `sources` (karışık) | ikiye ayrılır: dosya yolu / doküman referansı |
| backup_source_type, parser_method | yok | kapsam satırı `method` + dosya uzantısı |
| required_action | `action`, `confirm_action` | aynı |
| customer_input_required | yok | `owner == Müşteri` veya neden D–J |
| site_verification_required | yok | check -> `confirm.site_checks` anahtarı varsa |
| notes | yok | boş |

## 2. v1 ile aynı bölümler (durum v1 satırında)

3→2 · 11→0F · 12→0G · 15–16→15 · 18→9/12 · 19→3 · 22→4 · 23→5 · 24→6 · 25→5 (TCiR YAPILDI) · 26→19 · 27→20 · 28→18 · 29→17 · 30→21/0O · 31→0P ·
32→22 · 33→23 · 34→24 · 35→25 · 36→0Q · 37→26 · 38→0R · 40→0S · 41–42→30/0T · 43–44→33/0U · 45, 47→0V · 46→0W · 48→34 · 49→0X · 50→34 (DLL / OCX) ·
51→0Y · 52→35 · 53→36 · 54→37 · 55→0Z · 56→0AA · 57→39 · 58→40 · 59→41 · 60→65 · 61→28 · 62→29 · 63→31 · 66→45 · 67→43 · 68→44 · 69→42 ·
70→46 · 71→47 · 72→48 · 73→49 · 74→50 · 75→52 · 76→51 · 77→53 · 80–84→9–12 · 85→13 · 89–91→55/56 · 92→58 · 93→38 · 94→25 · 95–96→54 · 97→59 ·
98→0AK · 99→0AL · 100→1 · 101→60 · 102→61 · 103→28/32/33 · 104→62 · 105–106→63 · 107→29 · 108→31 · 109→32 · 110→30/32 · 111→37 · 112→26 ·
113→0 · 115→0AQ · 116→0A–0AT · 117, 127, 136, 146→davranış kuralları (75) · 128→72 · 132→131 · 138, 140, 141, 147, 150, 151, FINAL→süreç kuralı (YAPILDI).

## 3. Yeni / farklı maddeler

| # | Konu | Durum | Kanıt (fonksiyon / test) | Bekliyor | Sınıf | Paket |
|---|---|---|---|---|---|---|
| G1 | TARGET: çıkarma ↔ sürüm kuralı ayrımı | KAPSAM DIŞI | `cli.TARGET`, kurallar `data/*.csv` + `checks.py` | CLAUDE.md: yalnız V10.0 SP2, `--target` yok | karar | - |
| G2 | Kanıt sınıfı A–F | YAPILDI | `readiness.evidence_class_of`, `EVIDENCE_BY_CHECK`, `findings.json`; `test_finding_model.py` (LOW bulgu A/B/C almaz, kullanıcı çıktısında etiket yok) | - | - | P2-1 |
| G3 | Güven 4 seviye | YAPILDI | `readiness.confidence_level_of` (HIGH / MEDIUM / LOW; kapsam satırında NOT VERIFIABLE), yalnız JSON; `test_finding_model.py` | MEDIUM kullanıcıya gösterilmez (K-1) | karar | P2-1 |
| G4 | MISSING_REASON K, L | YAPILDI | `REASON_CLASSES` K / L, `REASON_PLAIN`, `classify_reason` kalıpları (kesik / DBT yok -> L; eşlenemeyen / CPU parametre -> K); `test_finding_model.py`, `test_forensic_coverage.py` | - | - | P2-1 |
| G5 | Phase 0 sırası (önce forensics) | YAPILDI | `discovery` -> blockmap -> analiz -> checks sırası | - | - | - |
| 1 | Backup türü (13 tür) | KISMEN | `readiness.BACKUP_KINDS` (13: project, multiproject, os_only, library, diagnostics, pc_image, export_only, os_server_copy, runtime_archive, batch, route_control, master_data_library, ph_backup), `discovery.input_kinds`; `test_pc_image_kind_and_label_set`, `test_new_backup_kinds` | PH backup biçimi bilinmiyor: doküman lazım: Process Historian backup yapısı / gerçek örnek | (b) PH | P2-2 |
| 2 | Dosya bazında envanter (derinlik, olası alt sistem / sahip) | KISMEN | `collect` manifest (rel, size, mtime), `forensics.probable_subsystem` / `scan_unused` (alt sistem, uzantı, boyut, maskeli yol), `backup_graph` ownership; `test_unused_files_masked_and_not_in_rapor_json` | listede yalnız hiç açılmayan dosyalar var; her dosya satırında sahip proje alanı yok (karar: tam dosya listesi mi, yalnız kullanılmayanlar mı) | (a) | P2-2 |
| 4 | Sahiplik grafiği | KISMEN | `backup_graph._ownership` (MP > proje > station > CPU > program > klasörler), PC station ↔ MCP yalnız OS klasör adı = PC station adı ise, PH ↔ picture kenarı; `test_ownership_nested_and_unassigned`, `test_pc_station_mcp_link_only_on_equal_name`, `test_ph_picture_ownership_edge` | PC station ↔ MCP kesin bağı (ad eşit değilse): gerçek örnek (NetPro WinCC Appl. kaydı ↔ .mcp); PDM düğümleri | (b) | P2-2 |
| 5 | Sürüme bağlı STEP 7 okuma | YAPILDI | `probes.parser_generations` (parser başına doğrulandığı nesil kaydı, dahili), `forensics.forensic_extras` -> `forensic_coverage.json`; `test_forensic_extras_dbf_catalog_and_generations` | - | - | P2-2 |
| 6 | Ham DB saklama (şema, alan, kayıt, encoding, silinmiş) | YAPILDI | `forensics.dbf_catalog` / `dbf_table_header` (şema, alan, kayıt sayısı, encoding, silinmiş kayıt, memo varlığı; hücre içeriği saklanmaz; DBF yoksa "pakette yok"); `test_forensic_extras_dbf_catalog_and_generations` | - | - | P2-2 |
| 7 | COMPILED_BLOCK_AVAILABLE / SOURCE_AVAILABLE | KISMEN | `parsers/source_trace.trace_block` (`compiled` bayrağı ≠ kaynak; source yoksa "backup'ta yok"), SUBBLK MC5LEN (`BLK_FC_SIZE`); `parsers/s7sources.py` + `analyze.collect_sources`, envanter 'Kaynak durumu' sütunu; `test_source_trace.py`, `test_s7sources.py`, `test_source_status_column` | block ↔ source eşlemesi s7asrcom DBF'lerinde yok (yalnız isim + tür uyumu kurulur): gerçek örnek (s7asrcom ↔ FB eşleme kaydı) | (b) eşleme | P2-6 |
| 8 | Block envanteri ek alanlar (timestamp, source, symbol) | KISMEN | `subblk` block başına `timestamp` (`bf.block_ts`; `test_block_ts_per_block`), envanter 'Blok detayı' + 'Kaynak durumu' sütunu | block başına timestamp 'Blok detayı' sütununa bağlı değil (inventory.py'de yalnız klasör en yenisi); öneri: `inventory.py` 'Blok detayı' timestamp sütunu | (a) | P2-6 |
| 9 | Custom sınıfı 7 kategori (Siemens std / PCS 7 lib / add-on / customer / integrator / third party / unknown) | KISMEN | `subblk.block_category`, `subblk.origin_class` (dahili köken sınıfı), `known_integrators.json`; `test_siemens_authors.py`, `test_source_trace.py::test_origin_class` | customer ↔ integrator ayrımı: karar K-2 (`_SC` library sınıfı) | karar K-2 | P2-6 |
| 10 | Source arama sırası (8 adım) + "NOT AVAILABLE IN BACKUP" | KISMEN | `source_trace.STEP_NAMES` / `build_context` / `trace_block` (adım 1–8: source klasörü, AS projesi, master data library, proje library, MP diğer projeler, kardeş library, export artifact, arşiv geneli; library kopyası kaynak sayılmaz); `test_library_copy_is_not_source`, `test_export_artifact_step7`, `test_library_project_source_uses_library_step`; author -> integrators -> XUTILS (0AN) | source ↔ FB eşlemesi gerçek s7asrcom örneği ile doğrulanmadı (adım 3–8 yalnız sentetik) | (b) | P2-6 |
| 13 | CFC_EXISTS = VERIFIED / PARSE PARTIAL ("NO CFC" yok) | YAPILDI | kapsam satırı `chart` (marker s7cfc), LOADREFS; sıfır instance ifade kilidi: `negative.instance_count_text` / `instance_tag`; `test_zero_instance_lock_texts`, `test_blk_custom_zero_instance_lock` | - | - | P2-3 |
| 14 | CFC ileri analiz (chart başına) | KISMEN | `parsers/cfc_charts.py` (ES_LOC/<n>/ENV/DOTS02.DAT chart listesi: CFC / SFC / sistem, PH eşleşmesi, chart başına custom / SIS block LOADREFS + SUBBLK ile), envanter 'Chart kayıtları (ES)' + 'Chart özeti'; müşteri CFC export CSV'si verilirse `parsers/cfc_export.py` (chart / block / block type sayıları, envanter), `report.source_cmt_lines`; `test_cfc_charts.py`, `test_chart_wiring.py`, `test_cfc_export.py`, `test_cmt_wiring.py` | chart içi yerleşim / bağlantı / parametre (`ES_LOC/<n>/UNIT/DOTS*`) okunmaz (karar K-6: KAPSAM DIŞI, neden K); export dosyası yoksa içerik yok: dış veri (CFC export) | karar (v1 16) + (d) export | - |
| 17 | Library türü (master data / custom / Siemens kopyası / integratör) + içerik | KISMEN | LIB_MASTERDATA_DIFF (AS başına), `subblk.library_kind` / `LIBRARY_KIND_TEXT` (envanter 'Library türü' sütunu, author dağılımından); `test_masterdata_diff.py`, `test_subblk_pd.py::test_library_kind` | chart / SFC type / template / CMT içeriği: gerçek örnek (master data library içeriği, .s7f işareti) | (b) içerik | P2-6 |
| 20 | CPU: bellek, HW revision, haberleşme kapasitesi | KISMEN | hwtree CPU parametreleri (scan cycle monitoring, comm load, local data, cyclic interrupt) + PROFIBUS baud; envanter 'CPU parametreleri'; `test_hwtree_params.py`, `docs/hw_params_findings.md`; AS_MIN_PO_MEMORY (teyit) | work memory (backup'ta yok), HW revision kodu; OB1 PIP / clock / OB85 çözülemedi (.cfg + backup çifti bekler) | (b) | P2-7 |
| 21 | CONFIGURED vs ACTUAL firmware | YAPILDI | Excel 'FW (proje)', `LISTED_FW_UNKNOWN`, `confirm.FW_CONFIGURED_NOTE` (istek + saha satırı `fw_actual`); `test_fw_configured_vs_actual_wording` | gerçek (ACTUAL) FW değeri dış veri (E) | (d) E | P2-5 |
| 39 | OS sahipliği (PC station ↔ MCP) | KISMEN | `wincc_role`, `pc_station_evidence` | NetPro WinCC Appl. ↔ .mcp kesin bağı | (b) | - |
| 64 | Operator / display text export'ları (CSV / XLS) | YOK | - | dosya adı / başlık kalıbı | (b) | - |
| 65 | Text Library | KISMEN | `wincc_mdf` TXTLanguages (dil sayısı, envanter OS dil / tag / alarm / kullanıcı sayıları), os_detail `languages` | text library içeriği / dil değişim riski | (b) | - |
| 78 | Offline = online kanıtı | YAPILDI | `site_checks` online_as ("doğrulanamaz" ifadesi), `an.loadprot`; `test_fw_configured_vs_actual_wording` | online eşitlik sahada (E) | (d) E | P2-5 |
| 79 | Readback (start value ↔ geri okunan) | KISMEN | `confirm.site_checks` 'readback' (AS'ten geri okunan güncel parametreler, saha maddesi), `readiness.online_required_rows` ('backup tek başına parametrelerin AS'ten geri okunduğunu kanıtlamaz'); `test_site_checks_have_readback`, `test_forensic_online_rows` | start value ↔ geri okunan karşılaştırması yok (CFC içeriği okunmaz; export'taki 'Readback allowed' sütunu yorumlanmaz): karar K-6 + dış veri (E, online AS) | karar K-6 + (d) E | - |
| 86 | Multi-instance: "instance DB yok ≠ kullanılmıyor" | KISMEN | BLK_UNUSED (Düşük; interface kaydı okunabilen multi-instance düşülür, kaydı olmayan FB'de teyit maddesi; aksiyonda multi-instance notu); `checks.xutils_called` (XUTILS çağrı ağacında çağrılan FB / FC listeden düşer, eski `callers_stale` kanıt sayılmaz); `negative.py`; `test_blk_unused_excludes_blocks_called_in_xutils_call_tree`, `test_blk_unused_ignores_stale_or_missing_xutils`, `test_negative_safety.py` | çağrı ağacı hiç yokken NotChecked / teyit satırı yok (eski davranış sürüyor): karar | karar | P2-3 |
| 87 | CMT / control module | YOK | - (0AJ); `report.source_cmt_lines` CMT eşlemesi iddia etmez, export varsa yalnız chart / block type sayısı yazar; `test_cmt_line_with_export` | CMT nesne izi okuyucusu yok: doküman lazım: CMT nesne tanımı / gerçek örnek | (b) | - |
| 88 | Condition Monitoring + PO | YOK | - (v1 57) | CM block author'ları + PO ağırlık kuralı | (b) + (d) I | - |
| 114 | backup_map 30 anahtar | YAPILDI | `backup_graph.SECTION_KEYS` (33 bölüm: stations, s7_programs, hw / network / cfc / sfc kaynakları, pdm_data, parser_failures dahil) + `ownership`, `readiness.backup_map`; `test_all_prompt_keys_present`, `test_backup_map_sections_and_privacy` | - | - | P2-2 |
| 118 | Korelasyon listesi | KISMEN | HW↔program (blockmap), NetPro, ES↔server, `backup_graph` PC station ↔ MCP (yalnız ad eşitse) ve PH ↔ picture kenarları; `test_pc_station_mcp_link_only_on_equal_name`, `test_ph_picture_ownership_edge` | OS tag ↔ AS bağı; PC station ↔ MCP ad eşit değilken: gerçek örnek | (b) | P2-2 (graf) |
| 119 | Proje sınırları arası | KISMEN | NetPro "Partner backup'ta", `ST_PARTNER_UNKNOWN` | OS'un başka alt projeye ait olması: gerçek örnek | (b) | - |
| 120 | Backup tamlığı (5 seviye) | YAPILDI | `forensics.completeness` / `completeness_label` (COMPLETE / MOSTLY COMPLETE / PARTIAL / SEVERELY INCOMPLETE / UNKNOWN; zip bütünlüğü değil, bileşen varlığı), `forensic_coverage.json`; `test_completeness_levels_and_label` | - (kullanıcıya düz Türkçe etiket: K-5) | karar K-5 | P2-2 |
| 121 | Parser kapsamı (DETECTED…NO DATA) | YAPILDI | `forensics.parser_status` / `parser_coverage` (kapsam satırı başına durum); `test_parser_coverage_derived_from_coverage_table` | - | - | P2-2 |
| 122 | Kullanılmayan dosya / tablo listesi | YAPILDI | `forensics.scan_unused` / `unused_files` (manifest − `collect.needed`: uzantı, boyut, olası alt sistem, maskeli yol, ≤ 200 satır) + `unknown.log` birleşik; `test_unused_files_masked_and_not_in_rapor_json` | - | - | P2-2 |
| 123 | Müşteri veri listesi (29 kalem) | YAPILDI | `confirm.data_requests` (yeni: `fw_actual`, `media`, `netdraw`, `downtime`, koşullu `edd`); `test_new_rows_conditional` | değerler dış veri (D–J) | (d) | P2-5 |
| 124 | Dry-run 40 adım | YAPILDI | `roadmap.dry_run_plan` süreç adımları (kaynaklı ya da "genel prosedür (iç)", bulguya bağlı); `test_dry_run_process_steps_present_and_internal_or_sourced`, `test_roadmap_procedure.py` | - | - | P2-5 |
| 125 | Saha planı (23 kalem) | YAPILDI | `confirm.site_checks` (≥ 15 anahtar: fw_actual, sw, alm, win_sql, pc_roles, redundancy, topology, third, time, disk, custom_drv, av, maint, cpu_stop, online_as); `test_site_checks_cover_minimum_list` | değerler sahada | (d) | P2-5 |
| 126 | Risk 6 sınıf | YAPILDI | `readiness.risk_of` (BLOCKER / HIGH / MEDIUM / LOW / INFORMATION; kontrol edilemeyen NOT VERIFIED) -> `findings.json` | - | - | P2-1 |
| 129 | Doküman sürüm kontrolü | KISMEN | `report.REFERENCES` (ad, no, tarih), `docrefs` sayfa | SIOS Entry ID | (d) | - |
| 130 | Çelişen Siemens kaynakları | KISMEN | `docrefs.DocRecord`, `docrefs.version_table`, `docrefs.find_conflicts` (kaynak A / B, otorite, hedef sürüm; sessiz seçim yok), Installed Software iç çelişkisi (`pcs7_conflict`); `test_conflict_authority_target_match`, `test_conflict_no_silent_pick`, `test_version_table_and_missing` | `find_conflicts` hiçbir kullanıcı çıktısına bağlı değil; çelişki içeriği için kaynak kayıtları gerekir: doküman lazım: `kb digest` verisi (DocRecord kayıtları) | (d) + bağlama | - |
| 131 | Finding data model | KISMEN | `readiness.finding_model` / `not_checked_model` (`findings.json`: finding_id / NC-n, category, subsystem, project, station, object, notes, target_requirement, risk, evidence_class, confidence_level, backup_source_path / siemens_source, parser_method, customer_input_required, site_verification_required); `test_finding_model.py`, `test_finding_model_project_object_notes_trace` | `current_value` her kayıtta boş (check değer vermiyor) | (a) | P2-1 |
| 133 | Rapor yapısı 78 bölüm | KAPSAM DIŞI | v1 73 kararı (kısa rapor); eşleme §4; Source / CMT satırları `report.source_cmt_lines` ('Source dosyası: N …', 'chart kaydı: N …') | - | - | P2-4 |
| 134 | Hüküm 10 boyut | YAPILDI | `report.DIMENSIONS` (10; son 4 kesit boyutu hükmü etkilemez), `EXTRA_DIMENSIONS`; `test_readiness_dims.py` (Word'de yeni boyut adı yok) | - | - | P2-4 |
| 135 | Doğrulanmış / yorum / dış girdi ayrı | KAPSAM DIŞI | ana tablo + Teyit + İstenecek veri | etiketli ayrım kullanıcıya yok (CLAUDE.md); dahili G2 | - | - |
| 137 | Yeni mantık kuralları | YAPILDI | `qa_zero_safety` (`negative.absolute_claims`), `qa_contra_not_found_unsupported`, `qa_contra_fw_unknown`, `FW_CONFIGURED_NOTE`, BLK_UNUSED ('multi-instance hariç'); `test_negative_safety.py`, `test_behavior_guards.py` | - | - | P2-3 |
| 139 | Gap sınıflaması | YAPILDI | bu dosya + §5 | - | - | - |
| 142 | Binary: komşu değerden çıkarım yok | YAPILDI | `hwtree._crosscheck_s7h` + `hwtree.mark_fw_source` (`.s7h` komşu dize FW'si hwtree / .cfg ile çapraz kontrol: çelişirse `fw_conflict`, doğrulanmaz; yalnız `.s7h` ise `fw_source` 's7h komşu dize' ve teyit satırı), `hwconfig.scan_s7h`; `test_fw_confirmed_conflict_and_s7h_only`, `test_fw_s7h_only_row_and_backup_confidence_single_source` | - (K-3: yalnız `.s7h` FW'sinin Released eşleşmesinde kullanılması kararı açık; şimdilik kullanılmıyor) | karar K-3 | P2-7 |
| 143 | Forensic trace (record / tablo / alan / object ID) | KISMEN | `Finding.sources` dosya yolu, `qa_source_paths`; `Finding.trace` alanı + `findings.json` `trace` / `trace_objid` / `trace_record_no` (`readiness.finding_model`); `test_finding_model_project_object_notes_trace` | alanı dolduran check yok: hwtree OBJID, SUBBLK kayıt no `findings.json`'a yazılmıyor (öneri: `checks.py`'de HW / block bulgularına `trace=` ekle) | (a) | P2-7 / P2-6 doldurma |
| 144 | Sıfır sonuç güvenliği | YAPILDI | `negative.zero_text` ("dosya sisteminde tespit edilmedi", okunmadıysa "okunmadı"), PDM satırı `negative` kanıtıyla, `qa_zero_safety`; `test_zero_text_variants`, `test_pdm_negative_wording`, `test_pdm_line_uses_negative_evidence` | - | - | P2-1, P2-3 |
| 145 | Negatif bulgu (çoklu negatif kanıt) | KISMEN | `negative.NegativeEvidence` (BATCH: PC station, proje objesi, block, veri, artefakt; F-System; PDM kısmi ≠ kullanılmıyor); `test_batch_needs_all_five_evidence_kinds` | BATCH / RC block ve PC uygulama kodları gerçek örnek | (b) | - |
| 148 | Analiz kapsamı % | YAPILDI | `readiness.coverage_pct` (tek kaynak, `report.backup_confidence` eşikleriyle aynı), `forensics.forensic_extras` -> yalnız `forensic_coverage.json`; kullanıcıya yüzde yok; `test_coverage_pct_matches_report_thresholds` | - (K-5: kullanıcıya düz Türkçe etiket kararı) | karar K-5 | P2-2 |
| 149 | Müşteri girdi matrisi sütunları | YAPILDI | `confirm.DATA_COLUMNS_FULL` (6), `DataRequest.row_full()` (`row()` 4 sütun), `backup_can` / `impact`; Excel 'İstenecek veri' 6 sütun; `test_full_matrix_rows_have_six_filled_fields_and_row_stays_four`, `test_excel_istenecek_veri_has_six_columns` | rapor / envanter tüketici sütunları P2-8 ile aynı kaynak | - | P2-5 |

### 139 nitelikleri (mevcut kodda)
- Hardcoded varsayım: `cli.TARGET` (karar), WinCC build -> PCS 7 aile eşlemesi (`analyze.wincc_family`, düşük güven), SFC system block numaraları (kaynaklı [1] 9.5).
- Düşük güvenle uygulanmış: blockmap FB seti Jaccard, OS rolü proje adından, `.s7h` FW (142).
- Kaynağı izlenemeyen: marker'dan türeyen kapsam satırlarında `found_path` boş olabiliyor (`_EXAMPLE_MARKERS` olmayan anahtarlar).
- Öncelik (139 sırası): (1) yanlış çıkarma: 142 `.s7h` FW, 144 PDM "yok" cümlesi · (2) halüsinasyon: 144 / 145 QA · (3) locator: 1, 122 ·
  (4) sürüme bağlı okuma: 5 · (5) izlenebilirlik: G2, 131, 143 · (6) uyumluluk: 21 · (7) rapor: 133, 134, 148, 149.

## 4. 133 rapor yapısı ↔ mevcut çıktı

| v2 bölümleri | Mevcut yer |
|---|---|
| 1 Executive Summary, 77 Final readiness | Word / HTML 'Özet' + hüküm başlığı (`decision`), full rapor 'Hazırlık boyutları' |
| 2 Backup type, 3 Completeness, 4 Forensic coverage, 5 Parser coverage | full 'Backup kapsamı' tablosu; tür etiketi + tamlık + parser durumu yalnız JSON (P2-2), kullanıcı satırı P2-8 |
| 6–8 Multiproject / proje / master data | 'Proje bilgileri', Ek A 'Block klasörleri', LIB_MASTERDATA_DIFF |
| 9–10 Sürüm, upgrade yolu | 'Mevcut mimari', Ek A 'Versiyon kaynakları', `version_note`, yol_haritasi |
| 11–15 AS / HW / Released / CPU / local data | Tablo 1, Ek A 'HW Config detayı', 'Hardware uyumluluk', 'Local data', Excel HW_Moduller |
| 16–21 PROFIBUS / PN / NetPro / haberleşme / DP I/O / GSD | 'Ağ yapısı', 'Bağlantılar', 'Haberleşme (AS-AS)', envanter 'Arayüzler', HW_GSD_3RD_PARTY |
| 22–23 F-System, PDM | Zorluklar (LIB_F_SYSTEM, HW_F_EXPORT_MISSING), kapsam satırı PDM |
| 24–30 Library / legacy / APL / Basis / driver / block / custom | Zorluklar, Ek A 'Library dağılımı', 'Custom block'lar', 'Driver generator' |
| 31 Source-code availability | **yok** -> P2-6 veri, P2-8 satır |
| 32–33 CFC, SFC | Ek A (instance / FB300), kapsam satırları; CFC içeriği KAPSAM DIŞI |
| 34 CMT | **yok** -> "tespit edilmedi (okuyucu yok)" satırı P2-4 |
| 35 Add-ons | 'Opsiyonlar' tablosu (`OPTIONS_HEADING`), Excel Setup_Addon |
| 36–54 OS / WinCC (mimari, sürüm, PDL, faceplate, dil, script, tag, alarm, arşiv, redundancy, PH, IS, OPC, Web, user, time sync) | 'OS projeleri', 'WinCC bağlantıları', 'WinCC veritabanı', Ek A script / client grupları, envanter 'OS detayı' |
| 55–61 PC station / yazılım / Windows / PC HW / sanallaştırma / NIC / siber | Saha doğrulama tablosu, Installed Software (varsa); PC HW KAPSAM DIŞI |
| 62–66 PO / lisans | 'Gerekli upgrade lisansları', Excel Lisans_Upgrade |
| 67–70 Compile / download / STOP-TCiR / OS migration | yol_haritasi (`compile_sequence`, `download_impact`), Ek A 'Download etkisi' |
| 71 Third-party | dağınık (OPC_3RD_PARTY, HW_GSD_3RD_PARTY, tanınmayan author) -> P2-4 boyutu |
| 72–74 Dry-run, saha, müşteri verisi | 'İstenecek veri', 'Saha doğrulama', yol_haritasi dry-run |
| 75 Risk register, 78 Evidence sources | 'Zorluklar' + Ek C 'Bulgular (kaynak)', 'Referans dokümanlar' |
| 76 Unknown / unparsed | Ek D / Excel 'Analiz_Edilemeyenler', `unknown.log` |

## 5. Paketler (dosya sahipliği ayrık; P2-1..P2-7 paralel, P2-8 sonra)

Her paket: tam pytest + demo QA 0 HATA + mock e2e (`test_e2e_mock_customer.py`, paket = orijinal) + `pcs7-reviewer`. Müşteri verisi repoya girmez,
kaynak backup'a yazılmaz, stdlib only, yalnız Edit / Write.

| Paket | Amaç (maddeler) | Sahip dosyalar | Dokunmaz | Kabul kriteri | Test |
|---|---|---|---|---|---|
| **P2-1** Dahili bulgu modeli | G2, G3, G4, 126, 131, 143 (alan), 144 (PDM cümlesi) | `model.py` (opsiyonel `evidence`, `trace`), `readiness.py` (`EVIDENCE_BY_CHECK`, `evidence_class_of`, `confidence_level_of`, `risk_of`, K / L, `findings_json` alanları), `unknown.py` | report / excel / word / index / qa / checks / analyze / confirm / cli | findings.json her kayıtta `evidence_class` ∈ A–F, `confidence_level` ∈ 4 değer, `risk`; LOW bulguda A/B/C yok; kesik DBF fixture -> L; eski anahtarlar aynen (revision / index / QA); demo kullanıcı çıktılarında §1 yasak token yok | yeni `tests/test_finding_model_v2.py`; `test_forensic_coverage.py`, `test_coverage_table.py` |
| **P2-2** Forensic kapsam | 1, 2, 4, 6, 114, 118 (graf), 120, 121, 122, 148 | yeni `forensics.py`, `discovery.py` (`input_kinds` yeni türler), `cli.py` (JSON yazımı), `index_page.py` (tek kapsam satırı) | `readiness.py` (yalnız import), `collect.py` (yalnız `needed` import), report / excel | forensic_coverage.json: `completeness`, satır başına `parser_status`, `coverage_pct` + "olasılık değildir" notu; backup_map.json ≥ 20 v2 anahtarı (`null` = okuyucu yok, `[]` = okundu boş); `unused_files` maskeli ≤ 200; paket ↔ orijinal farkı yalnız header kataloğu (belgelenmiş) | yeni `tests/test_forensics_v2.py`; `test_backup_map_sections_and_privacy`; `test_collect.py` |
| **P2-3** Sıfır / negatif güvenliği | 13 (ifade), 86, 137, 144 (QA), 145 | `qa.py` (`qa_zero_claims`, `qa_negative_claims`, yasak token listesi), `checks.py` (BLK_UNUSED + XUTILS), yeni `negative.py` | readiness / report / confirm | "kullanılmıyor" yalnız tüm negatif kaynaklar okunmuş ve negatifse; XUTILS'te çağrılan FB BLK_UNUSED'da yok, çağrı ağacı yoksa NotChecked; demo + mock QA 0 HATA | yeni `tests/test_zero_negative.py`; `test_behavior_guards.py` |
| **P2-4** Hüküm + rapor boşlukları | 134, 133 (Source / CMT satırları), 21 (etiket) | `report.py` (`DIMENSIONS` 10, `dimension_of`, `_VERDICT_DIMS`), `excel_report.py` | readiness / confirm / roadmap / index / word | rapor.json 'readiness' 10 boyut; 'Backup kapsamı' boyutu hükme girmez; tüm mevcut senaryolarda hüküm başlığı değişmez; Word'e boyut adı girmez | yeni `tests/test_verdict_dims_v2.py`; `test_verdict_*` |
| **P2-5** Girdi matrisi / saha / dry-run | 21 (saha + istek), 78, 123, 124, 125, 149 | `confirm.py` (`DataRequest.backup_can`, `impact`, `DATA_COLUMNS_FULL`, `row_full()`; `row()` 4 sütun kalır), `roadmap.py` | report / excel / inventory (tüketiciler) | yeni satırlar yalnız koşulu varsa (formsuz demo çıktısı gereksiz satır içermez); her tam satırda 6 alan dolu; dry-run süreç adımları kaynaklı ya da "genel prosedür (iç)" | yeni `tests/test_inputs_v2.py`; `test_roadmap_procedure.py`, `test_data_requests_*` |
| **P2-6** Block kaynak izi + sınıf | 7, 8, 9, 10, 17 (tür) | yeni `parsers/source_trace.py`, `parsers/subblk.py` (`origin_class`, block timestamp; `block_category` değişmez), `inventory.py` ('Blok detayı' sütunları), `analyze.py`, `collect.py` (export .awl / .scl `needed`) | checks / report / readiness / qa | compiled bayrağı her block'ta; source yoksa "backup'ta yok", block "bozuk" denmez; library kopyası "derlenmiş kopya" (source sayılmaz); Custom FB sayısı değişmez; paket = orijinal | yeni `tests/test_source_trace.py`; `test_custom_fb_count.py`, `test_collect.py` |
| **P2-7** HW derinliği (PK-7) + `.s7h` FW | 142, 143 (HW trace), 20, v1 3 / 19 / 20 | `parsers/hwtree.py`, `parsers/hwconfig.py`, `parsers/netze.py`, `parsers/netpro.py`, `hw_view.py`, `data/hw_codes.json` | checks / report / analyze | `.s7h` FW hwtree / .cfg ile çelişirse kullanılmaz + unknown.log; yalnız `.s7h` ise dahili güven medium + trace (dosya, offset); hwtree modülünde OBJID trace | `tests/test_hw_depth.py`; `test_hwtree.py` |
| **P2-8** Tüketici bağlama (sıralı) | 149 sütunları, 31 / 34 satırları, kapsam satırı | `report.py`, `excel_report.py`, `inventory.py` (P2-4 / P2-6 bitince) | - | DATA_COLUMNS_FULL rapor / Excel / envanterde; report widths güncel; QA layout 0 HATA | QA + `test_report_*` |

Bağımlılık / risk:
- P2-2 `collect.needed` sonucunu okur; P2-6 `needed`'i genişletir -> P2-2 testi birleşmeden sonra yeniden koşulur.
- P2-1 `category` için `report.dimension_of`'u çağırır (sabit kopya yok); P2-4 boyut anahtarlarını değiştirirse değer kendiliğinden güncellenir.
- P2-4: `_VERDICT_DIMS` değişimi genel hükmü kaydırabilir; demo + 18 mock senaryonun başlığı önce / sonra karşılaştırılır.
- P2-2 header kataloğu PackageSource'ta içerik bulamaz; `fark` (outdiff) bu alanı dışlamalı, yoksa e2e "paket = orijinal" kırılır.

## 6. Kalan maddeler: üç grup

- **Kapanan (a):** G2, G3, G4, 21 (ifade / saha / istek), 78, 123, 124, 125, 126, 134, 137, 144, 149 (+ 131 / 143 / 145 çerçevesi) -> P2-1, P2-3, P2-4, P2-5.
- **Dalga 1-3 ile kapanan (a):** 5, 6, 13, 114, 120, 121, 122, 142, 148 (YAPILDI); 1 (13 tür), 4 / 118 (ownership kenarları), 7, 9, 10 (adım 1–8), 17 (tür), 86 (XUTILS dışlama), 131 (project / object / notes) kodda, kalan kısımları aşağıda.
- **(a) Araçla hâlâ kapanabilir:** 2 (dosya satırında sahip proje), 8 (block timestamp'ini 'Blok detayı' sütununa bağlama), 143 (checks'in `trace` doldurması), 131 (`current_value`), 130 (`find_conflicts` çıktıya bağlama; veri dış).
- **(b) Backup'tan çözülebilir, gerçek paketle format araştırması / dış veri-karar:** 1 (PH backup), 5, 10 (s7asrcom source ↔ FB), 12, 14 / 79 (chart içi bağlantı, `UNIT/DOTS*`), 17 (master data içeriği, .s7f işareti),
  20 (CPU OB1 PIP / clock / OB85 / work memory: .cfg + backup çifti bekler; PN IO system kodu 1316787 teyidi ve baud kodu 2), 39, 64, 65 (text library), 87 (CMT), 88 (CM block'ları), 119,
  145 (BATCH / RC block ve PC uygulama kodları), block ↔ source eşlemesi, chart yorumu, SFC adım içeriği + v1 (b) listesi (PK-7 dahil). Örnek gelene kadar sonuç "VERİ YOK" + neden (B / K).
- **(d) Dış veri:** 21 gerçek FW (E), 79 online readback (E), 88 PO ağırlığı (I), 129 SIOS Entry ID, 130 çelişki içeriği (`kb digest`), 123 değerleri (izinli duruş, CPU STOP izni: I).
- **Karar:** K-1 MEDIUM kullanıcıya gösterilmez, yalnız JSON (öneri; v1 #70'i kapatır) · K-2 `_SC` library = CUSTOMER mı SYSTEM INTEGRATOR mı ·
  K-3 yalnız `.s7h`'tan okunan FW Released eşleşmesinde kullanılsın mı (teyit maddesiyle; `hwconfig.scan_s7h` bugün MLFB'den sonraki `V\d+.\d+` dizisini FW alıyor) · K-4 10 boyut full rapor / index'te gösterilsin mi (Word'de yok) ·
  K-5 tamlık etiketi kullanıcıya düz Türkçe ("tam / büyük ölçüde / kısmi / çok eksik"), yüzde yalnız JSON · K-6 CFC içeriği (14 / 79) KAPSAM DIŞI sürer, neden K ·
  K-7 G1 çoklu hedef sürüm: KAPSAM DIŞI sürer.
