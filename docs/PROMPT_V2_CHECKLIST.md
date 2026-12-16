# Siemens prompt v2 checklist ("Complete project backup forensics", 151 bölüm + FINAL)

Tarih 2026-12-16, durumlar HEAD `6413480`'e göre koda / teste bakılarak güncellendi. v1 listesi: `docs/PROMPT_CHECKLIST.md` (0–75, 0A–0AT); bu dosya yalnız v2'de **yeni / farklı** olanı izler.
Prompt metni repoda değil (kullanıcı mesajı). Durum: YAPILDI / KISMEN / YOK / KAPSAM DIŞI. Kanıt = fonksiyon / test.
Çözüm sınıfı: **(a)** araçla kodlanabilir · **(b)** backup'tan çözülebilir, gerçek paketle format araştırması gerekir · **(d)** dış veri (D–J) · **karar**.

**Sayım:** yeni / farklı 51 madde (5 genel kural + 46 bölüm): YAPILDI 15 · KISMEN 26 · YOK 7 · KAPSAM DIŞI 3 (başlangıç: 2 · 35 · 11 · 3).
Paket durumu: P2-1, P2-3, P2-4, P2-5 YAPILDI; P2-2 (`forensics.py`), P2-6 (`parsers/source_trace.py`, `origin_class`), P2-7 (`.s7h` FW çapraz kontrolü, hwtree OBJID trace) YAZILMADI; P2-8 kısmen (girdi matrisi + Source / CMT satırı bağlandı).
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

| # | Konu | Durum | Kanıt (fonksiyon / test) | Kalan | Sınıf | Paket |
|---|---|---|---|---|---|---|
| G1 | TARGET: çıkarma ↔ sürüm kuralı ayrımı | KAPSAM DIŞI | `cli.TARGET`, kurallar `data/*.csv` + `checks.py` | CLAUDE.md: yalnız V10.0 SP2, `--target` yok | karar | - |
| G2 | Kanıt sınıfı A–F | YAPILDI | `readiness.evidence_class_of`, `EVIDENCE_BY_CHECK`, `findings.json`; `test_finding_model.py` (LOW bulgu A/B/C almaz, kullanıcı çıktısında etiket yok) | - | - | P2-1 |
| G3 | Güven 4 seviye | YAPILDI | `readiness.confidence_level_of` (HIGH / MEDIUM / LOW; kapsam satırında NOT VERIFIABLE), yalnız JSON; `test_finding_model.py` | MEDIUM kullanıcıya gösterilmez (K-1) | karar | P2-1 |
| G4 | MISSING_REASON K, L | YAPILDI | `REASON_CLASSES` K / L, `REASON_PLAIN`, `classify_reason` kalıpları (kesik / DBT yok -> L; eşlenemeyen / CPU parametre -> K); `test_finding_model.py`, `test_forensic_coverage.py` | - | - | P2-1 |
| G5 | Phase 0 sırası (önce forensics) | YAPILDI | `discovery` -> blockmap -> analiz -> checks sırası | - | - | - |
| 1 | Backup türü (13 tür) | KISMEN | `readiness.BACKUP_KINDS` (7), `test_pc_image_kind_and_label_set` | OS server kopyası, runtime archive, BATCH, RC, master data library türü; PH backup biçimi bilinmiyor | (a) + (b) PH | P2-2 |
| 2 | Dosya bazında envanter (derinlik, olası alt sistem / sahip) | KISMEN | `collect` manifest (rel, size, mtime), `backup_map` özet | dosya satırında alt sistem + sahip proje (maskeli, dahili) | (a) | P2-2 |
| 4 | Sahiplik grafiği | KISMEN | `blockmap` zinciri, `hwtree`, `netpro.PcStation` | grafik `backup_map.ownership` olarak yok; chart folder, PDM, OS assignment düğümleri | (a) + (b) | P2-2 |
| 5 | Sürüme bağlı STEP 7 okuma | KISMEN | `probes.*`, `_TolerantParser`, `memo_format` | parser başına "hangi nesil için doğrulandı" kaydı | (b) | - |
| 6 | Ham DB saklama (şema, alan, kayıt, encoding, silinmiş) | KISMEN | `probes` yapi_tanisi (seçili DBF'ler) | tüm DBF'ler için yalnız header kataloğu (pakette içerik yok -> "pakette yok") | (a) | P2-2 |
| 7 | COMPILED_BLOCK_AVAILABLE / SOURCE_AVAILABLE | KISMEN | SUBBLK MC5LEN (`BLK_FC_SIZE`); `parsers/s7sources.py` + `analyze.collect_sources` (s7asrcom source listesi: tür / sayı; içerik okunmaz), envanter 'S7 source (STL / SCL)' satırı, `test_s7sources.py`, `test_chart_wiring.py` | iki bayrak block bazında yok (`source_trace.py` yazılmadı); block ↔ source eşlemesi gerçek s7asrcom örneği bekler | (a) bayrak + (b) eşleme | P2-6 |
| 8 | Block envanteri ek alanlar (timestamp, source, symbol) | KISMEN | `subblk` (TIMESTAMP1 yalnız klasör en yenisi), envanter 'Blok detayı' | block başına timestamp, source durumu | (a) | P2-6 |
| 9 | Custom sınıfı 7 kategori (Siemens std / PCS 7 lib / add-on / customer / integrator / third party / unknown) | KISMEN | `subblk.block_category`, `known_integrators.json`, `test_siemens_authors.py` | dahili `origin_class` eşlemesi yazılmadı; customer ↔ integrator ayrımı K-2 (`_SC`) | (a) + karar K-2 | P2-6 |
| 10 | Source arama sırası (8 adım) + "NOT AVAILABLE IN BACKUP" | KISMEN | author -> integrators -> XUTILS (0AN); s7asrcom container / source listesi (adım 1–2'nin listeleme kısmı) | adım 3–6 (library / diğer proje derlenmiş kopya), 7–8 (export .awl / .scl); source ↔ FB eşlemesi | (a) + (b) | P2-6 |
| 13 | CFC_EXISTS = VERIFIED / PARSE PARTIAL ("NO CFC" yok) | KISMEN | kapsam satırı `chart` (marker s7cfc), LOADREFS | sıfır instance'ta ifade kilidi (QA) | (a) | P2-3 |
| 14 | CFC ileri analiz (chart başına) | KISMEN | `parsers/cfc_charts.py` (ES_LOC/<n>/ENV/DOTS02.DAT chart listesi: CFC / SFC / sistem, PH eşleşmesi, chart başına custom / SIS block LOADREFS + SUBBLK ile), envanter 'Chart kayıtları (ES)' + 'Chart özeti'; `test_cfc_charts.py`, `test_chart_wiring.py` | chart içi yerleşim / bağlantı / parametre (`ES_LOC/<n>/UNIT/DOTS*`) okunmaz | karar (v1 16: KAPSAM DIŞI) -> neden K | - |
| 17 | Library türü (master data / custom / Siemens kopyası / integratör) + içerik | KISMEN | LIB_MASTERDATA_DIFF (AS başına), `test_masterdata_diff.py` | tür sınıflaması (author dağılımından); chart / SFC type / template / CMT içeriği | (a) tür, (b) içerik | P2-6 |
| 20 | CPU: bellek, HW revision, haberleşme kapasitesi | KISMEN | hwtree CPU parametreleri (scan cycle monitoring, comm load, local data, cyclic interrupt) + PROFIBUS baud; envanter 'CPU parametreleri'; `test_hwtree_params.py`, `docs/hw_params_findings.md`; AS_MIN_PO_MEMORY (teyit) | work memory (backup'ta yok), HW revision kodu; OB1 PIP / clock / OB85 çözülemedi (.cfg + backup çifti bekler) | (b) | P2-7 |
| 21 | CONFIGURED vs ACTUAL firmware | YAPILDI | Excel 'FW (proje)', `LISTED_FW_UNKNOWN`, `confirm.FW_CONFIGURED_NOTE` (istek + saha satırı `fw_actual`); `test_fw_configured_vs_actual_wording` | gerçek (ACTUAL) FW değeri dış veri (E) | (d) E | P2-5 |
| 39 | OS sahipliği (PC station ↔ MCP) | KISMEN | `wincc_role`, `pc_station_evidence` | NetPro WinCC Appl. ↔ .mcp kesin bağı | (b) | - |
| 64 | Operator / display text export'ları (CSV / XLS) | YOK | - | dosya adı / başlık kalıbı | (b) | - |
| 65 | Text Library | KISMEN | `wincc_mdf` TXTLanguages (dil sayısı, envanter OS dil / tag / alarm / kullanıcı sayıları), os_detail `languages` | text library içeriği / dil değişim riski | (b) | - |
| 78 | Offline = online kanıtı | YAPILDI | `site_checks` online_as ("doğrulanamaz" ifadesi), `an.loadprot`; `test_fw_configured_vs_actual_wording` | online eşitlik sahada (E) | (d) E | P2-5 |
| 79 | Readback (start value ↔ geri okunan) | YOK | - | CFC içeriği | (b) / karar (K) | - |
| 86 | Multi-instance: "instance DB yok ≠ kullanılmıyor" | KISMEN | BLK_UNUSED (Düşük; interface kaydı okunabilen multi-instance düşülür, kaydı olmayan FB'de teyit maddesi; aksiyonda multi-instance notu); `negative.py`, `test_negative_safety.py` | XUTILS çağrı ağacıyla dışlama bağlanmadı; çağrı ağacı yoksa NotChecked yok | (a) | P2-3 |
| 87 | CMT / control module | YOK | - (0AJ) | CMT nesne izi | (b) | - |
| 88 | Condition Monitoring + PO | YOK | - (v1 57) | CM block author'ları + PO ağırlık kuralı | (b) + (d) I | - |
| 114 | backup_map 30 anahtar | KISMEN | `readiness.backup_map` (7 bölüm), `test_backup_map_sections_and_privacy` | stations, s7_programs, hw / network / cfc / sfc kaynakları, pdm, parser_failures | (a) | P2-2 |
| 118 | Korelasyon listesi | KISMEN | HW↔program (blockmap), NetPro, ES↔server | PC station↔MCP, PH↔picture, OS tag↔AS | (a) kısmen + (b) | P2-2 (graf) |
| 119 | Proje sınırları arası | KISMEN | NetPro "Partner backup'ta", `ST_PARTNER_UNKNOWN` | OS'un başka alt projeye ait olması | (b) | - |
| 120 | Backup tamlığı (5 seviye) | YOK | kapsam tablosu (satır bazında) | genel etiket; ZIP sağlamlığı tek başına değil | (a) + karar (gösterim) | P2-2 |
| 121 | Parser kapsamı (DETECTED…NO DATA) | KISMEN | `CoverageRow.found` / `read` / `reason` | satır başına `parser_status` | (a) | P2-2 |
| 122 | Kullanılmayan dosya / tablo listesi | KISMEN | `unknown.log` (yalnız okuma hataları), `backup_map.unknown_files` | parser'ın hiç açmadığı dosyalar (manifest − `collect.needed`), uzantı, boyut, olası alt sistem | (a) | P2-2 |
| 123 | Müşteri veri listesi (29 kalem) | YAPILDI | `confirm.data_requests` (yeni: `fw_actual`, `media`, `netdraw`, `downtime`, koşullu `edd`); `test_new_rows_conditional` | değerler dış veri (D–J) | (d) | P2-5 |
| 124 | Dry-run 40 adım | YAPILDI | `roadmap.dry_run_plan` süreç adımları (kaynaklı ya da "genel prosedür (iç)", bulguya bağlı); `test_dry_run_process_steps_present_and_internal_or_sourced`, `test_roadmap_procedure.py` | - | - | P2-5 |
| 125 | Saha planı (23 kalem) | YAPILDI | `confirm.site_checks` (≥ 15 anahtar: fw_actual, sw, alm, win_sql, pc_roles, redundancy, topology, third, time, disk, custom_drv, av, maint, cpu_stop, online_as); `test_site_checks_cover_minimum_list` | değerler sahada | (d) | P2-5 |
| 126 | Risk 6 sınıf | YAPILDI | `readiness.risk_of` (BLOCKER / HIGH / MEDIUM / LOW / INFORMATION; kontrol edilemeyen NOT VERIFIED) -> `findings.json` | - | - | P2-1 |
| 129 | Doküman sürüm kontrolü | KISMEN | `report.REFERENCES` (ad, no, tarih), `docrefs` sayfa | SIOS Entry ID | (d) | - |
| 130 | Çelişen Siemens kaynakları | YOK | yalnız Installed Software iç çelişkisi (`pcs7_conflict`) | kaynak A / B / çelişki / otorite tablosu (veri `kb digest`'ten) | (d) + (a) tablo | - |
| 131 | Finding data model | KISMEN | `readiness.finding_model` / `not_checked_model` (`findings.json`: finding_id / NC-n, category, subsystem, station, target_requirement, risk, evidence_class, confidence_level, backup_source_path / siemens_source, parser_method, customer_input_required, site_verification_required); `test_finding_model.py` | `project`, `object`, `current_value`, `notes` boş (check değeri vermiyor) | (a) | P2-1 |
| 133 | Rapor yapısı 78 bölüm | KAPSAM DIŞI | v1 73 kararı (kısa rapor); eşleme §4; Source / CMT satırları `report.source_cmt_lines` ('Source dosyası: N …', 'chart kaydı: N …') | - | - | P2-4 |
| 134 | Hüküm 10 boyut | YAPILDI | `report.DIMENSIONS` (10; son 4 kesit boyutu hükmü etkilemez), `EXTRA_DIMENSIONS`; `test_readiness_dims.py` (Word'de yeni boyut adı yok) | - | - | P2-4 |
| 135 | Doğrulanmış / yorum / dış girdi ayrı | KAPSAM DIŞI | ana tablo + Teyit + İstenecek veri | etiketli ayrım kullanıcıya yok (CLAUDE.md); dahili G2 | - | - |
| 137 | Yeni mantık kuralları | YAPILDI | `qa_zero_safety` (`negative.absolute_claims`), `qa_contra_not_found_unsupported`, `qa_contra_fw_unknown`, `FW_CONFIGURED_NOTE`, BLK_UNUSED ('multi-instance hariç'); `test_negative_safety.py`, `test_behavior_guards.py` | - | - | P2-3 |
| 139 | Gap sınıflaması | YAPILDI | bu dosya + §5 | - | - | - |
| 142 | Binary: komşu değerden çıkarım yok | KISMEN | `hwconfig.scan_s7h` MLFB'den sonraki `V\d+.\d+` dizisini FW alıyor | çapraz kontrol / dahili güven; **halüsinasyon riski** | (a) + karar K-3 | P2-7 |
| 143 | Forensic trace (record / tablo / alan / object ID) | KISMEN | `Finding.sources` dosya yolu, `qa_source_paths`; `model.py` dahili alanı (7160a0b) | hwtree OBJID, SUBBLK kayıt no `findings.json`'a doldurulmuyor | (a) | P2-7 / P2-6 doldurma |
| 144 | Sıfır sonuç güvenliği | YAPILDI | `negative.zero_text` ("dosya sisteminde tespit edilmedi", okunmadıysa "okunmadı"), PDM satırı `negative` kanıtıyla, `qa_zero_safety`; `test_zero_text_variants`, `test_pdm_negative_wording`, `test_pdm_line_uses_negative_evidence` | - | - | P2-1, P2-3 |
| 145 | Negatif bulgu (çoklu negatif kanıt) | KISMEN | `negative.NegativeEvidence` (BATCH: PC station, proje objesi, block, veri, artefakt; F-System; PDM kısmi ≠ kullanılmıyor); `test_batch_needs_all_five_evidence_kinds` | BATCH / RC block ve PC uygulama kodları gerçek örnek | (b) | - |
| 148 | Analiz kapsamı % | YOK | - | `forensics.py` yazılmadı: dahili yüzde; kullanıcıya en çok "N / M alt sistem okundu" (olasılık değil) | (a) + karar K-5 | P2-2 |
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
- **(a) Araçla hâlâ kapanabilir:** 1 (6 tür), 2, 4, 6, 114, 118 (graf), 120, 121, 122, 148 -> P2-2 (`forensics.py`); 7 (bayrak), 8, 9 (`origin_class`), 10 (adım 3–8), 17 (tür) -> P2-6;
  13 (sıfır instance ifade kilidi), 86 (XUTILS ile dışlama) -> P2-3 artığı; 131 (project / object / current_value), 142 (`.s7h` FW çapraz kontrol, K-3'e bağlı), 143 (OBJID / kayıt no trace) -> P2-1 / P2-7.
- **(b) Backup'tan çözülebilir, gerçek paketle format araştırması / dış veri-karar:** 1 (PH backup), 5, 10 (s7asrcom source ↔ FB), 12, 14 / 79 (chart içi bağlantı, `UNIT/DOTS*`), 17 (master data içeriği, .s7f işareti),
  20 (CPU OB1 PIP / clock / OB85 / work memory: .cfg + backup çifti bekler; PN IO system kodu 1316787 teyidi ve baud kodu 2), 39, 64, 65 (text library), 87 (CMT), 88 (CM block'ları), 119,
  145 (BATCH / RC block ve PC uygulama kodları), block ↔ source eşlemesi, chart yorumu, SFC adım içeriği + v1 (b) listesi (PK-7 dahil). Örnek gelene kadar sonuç "VERİ YOK" + neden (B / K).
- **(d) Dış veri:** 21 gerçek FW (E), 88 PO ağırlığı (I), 129 SIOS Entry ID, 130 çelişki içeriği (`kb digest`), 123 değerleri (izinli duruş, CPU STOP izni: I).
- **Karar:** K-1 MEDIUM kullanıcıya gösterilmez, yalnız JSON (öneri; v1 #70'i kapatır) · K-2 `_SC` library = CUSTOMER mı SYSTEM INTEGRATOR mı ·
  K-3 yalnız `.s7h`'tan okunan FW Released eşleşmesinde kullanılsın mı (teyit maddesiyle; `hwconfig.scan_s7h` bugün MLFB'den sonraki `V\d+.\d+` dizisini FW alıyor) · K-4 10 boyut full rapor / index'te gösterilsin mi (Word'de yok) ·
  K-5 tamlık etiketi kullanıcıya düz Türkçe ("tam / büyük ölçüde / kısmi / çok eksik"), yüzde yalnız JSON · K-6 CFC içeriği (14 / 79) KAPSAM DIŞI sürer, neden K ·
  K-7 G1 çoklu hedef sürüm: KAPSAM DIŞI sürer.
