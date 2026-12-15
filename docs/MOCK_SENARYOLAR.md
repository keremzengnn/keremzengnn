# Mock müşteri senaryoları (sentetik, anonim)

Üretici: `tests/mock_customer.py` (gerçek STEP 7 V5 klasör yapısı + ground truth). Test: `tests/test_e2e_mock_customer.py`
(paketleme -> paket = orijinal -> analiz / envanter / teklif / Word / Excel -> QA 0 hata -> ground truth). Elle: `tools/mock_musteri.py`.
Güncel tablo: `python tools/mock_musteri.py --list`.

| Senaryo | Sürüm | AS (CPU türü) | OS | Neyi sınıyor |
|---|---|---|---|---|
| M01_cok_as_karma | V9.1 | 5 (410-5H H, 414-5H H, 410-5H tek, S7-300, ET 200S CPU) | red. server, 3 client, ES 1 | H / tek CPU ayrımı (export station tipi), S7-300 / ET 200S Released'ta yok, AS-AS tutarlı |
| M02_red_srv_20_client | V8.2 | 2 H | red. server, 20 client (3 grup), ES 2 | client grupları, SFC Visu, PO, V8→V9→V10 paketleri |
| M03_ph_arsiv_cas | V8.1 | 1 H | red. server, 2 client, PH | PH paketi, arşiv segmentleri, CAS .PCK |
| M04_karisik_library | V8.1 | H + tek CPU | single | V7.1 library, APL V8.1/V9.1/V10.0 karışık, kısmi V10 |
| M05_fsys_modbus_sfc_lm | V9.0 | 2 H | server, 2 client | F-System (F-I/O export'ta yok), SIS FB + symbol table, Modbus, SFC, Logic Matrix kullanılan / kullanılmayan |
| M06_integrator_karmasi | V9.1 | 2 H | server, client | 3 integratör, şifreli, header'sız, tanınmayan author; aynı numaralı farklı custom FB |
| M07_as_as_haberlesme | V9.1 | 2 H | server, client | SEND_R / REC_R: tutarlı, ID çakışması, partner adsız, NetPro'da yok |
| M08_hw_eksik_orphan | V9.1 | 3 (biri HW'siz, biri .s7h) | 2 single | HW okunamayan station, silinmiş station .s7h'si, birden çok single projesi |
| M09_iki_tarihli_kopya | V9.0 | 1 H | server, 2 client | eski tarihli proje kopyası, library (.s7l) |
| M10_wincc_only | V9.1 | - | WinCC-only | Duplicator / OS PC girdisi, paketleme (wincproj dışı WinCC) |
| M11_kismi_bozuk | V8.2 | 2 H | server, 2 client + rolü belirsiz OS | kesik SUBBLK.DBF, DBT yok, bozuk .cfg, 0 byte .mcp |
| M12_tuhaf_yollar | V9.1 | 2 H | server, client | Türkçe / boşluklu / uzun yol, iç içe zip |
| M13_es_srv_farki | V9.1 | 1 H | red. server, 4 client (2 grup) + server PC kopyası | ES ↔ OS PC kopyası farkı, PO paketleri |
| M14_cok_istasyon_tek_proje | V8.2 | 3 (tek projede) | 2 red. çift, 6 client, ES 2 | .cfg station → proje eşlemesi, standby eşleşmesi, CFU PA halefi, IM 351 |
| M15_h_ob_programi | V9.1 | 2 H (+ yalnız OB'li 2. program) | red. server, 2 client | ikinci S7 program AS sayılmaz |
| M16_yalniz_es | V9.0 | 1 tek CPU | yok (yalnız ES PC) | OS'siz backup'ta ES sayımı ↔ Engineering paketi |
| M17_eski_v71_single_arsiv | V7.1 | 1 H | single + arşiv | V7.1 SP4 sınırı, lisans zinciri yok |
| M18_buyuk_os | V9.1 | 3 H | 2 red. çift, 24 client (4 grup), ES 2, PH | büyük OS, master data library (OB_DIAG / OR_M_16) |
| S19_os_nesneli_server_9ref | V9.1 | 1 H | single OS projesi; PC station: 'ENG' adlı 'WinCC Appl.' + OS nesnesi (server), 'ES' adlı 'WinCC Appl.' OS nesnesiz (ES), 9 'WinCC Appl. Ref.', PH | beklenen ES 1 · Server 1 · Single 9 · PH 1; OS nesnesi (HRELATI RELID 86) adı ES gibi PC'yi server yapar |
| S20_iki_server_pc_biri_nesnesiz | V9.1 | 1 H | server OS projesi; PC station: iki 'WinCC Appl.' (ad ES değil), biri OS nesneli | beklenen ES 1 (NetPro'da ES yok: varsayılan) · Server 2; OS nesnesiz 'WinCC Appl.' ES'e kaymaz |
| S22_es_uzerinde_os | V9.1 | 1 H | server OS projesi; PC station: tek 'ES' adlı 'WinCC Appl.' + OS nesnesi | beklenen ES 1 (varsayılan) · Server 1 (mevcut kural). **ES üzerinde çalışan OS: kullanıcı kararı bekliyor** |

Not: S19 / S20 / S22 `Spec.pcs` + `Spec.expect_counts` (elle PC station yapısı, OS nesnesi `PcSpec(os_obj=True)`) kullanır; teklif isteği
katalogunun (`mock_requests`) dışındadır. S21 'yalnız ES' = M16_yalniz_es (aynı yapı; ayrıca eklenmedi).
