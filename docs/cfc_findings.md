# CFC / SFC chart ve source verisi: bulgular (2026-12-16)

Kapsam: paketlerdeki (`*_paket.zip`) `ES_LOC/<n>/ENV/DOTS*`, `GEN/LOADREFS.LOG`, `AMObjs/AMDBase.db`, `s7asrcom/*.DBF`, `ombstx/.../SUBBLK`.
Taranan: dört proje paketi (AS + OS + library kopyaları; ikisinde ENV/DOTS dosyaları pakette vardı). Aşağıda yalnız şekil / ofset / sayı var;
chart, tag, proje, müşteri adı YOK. Önceki turlar: `docs/gap_cfc_findings.md` (o tur DOTS pakette yoktu; ENV dosyaları artık geliyor),
`docs/loadrefs_findings.md`, `docs/ph_amdbase_findings.md`.
Kod: `pcs7_analyzer/parsers/cfc_charts.py`, `s7sources.py`, `loadrefs.py` (ek: `ChartInfo.instance_dbs`). Testler: `tests/test_cfc_charts.py`,
`tests/test_s7sources.py`. Analiz / envantere BAĞLI DEĞİL.

## Kısa sonuç
| Hedef | Durum | Kaynak |
|---|---|---|
| (a) chart ADI listesi + CFC/SFC ayrımı | **ÇÖZÜLDÜ** | `ES_LOC/<n>/ENV/DOTS02.DAT` |
| (a) chart ↔ Plant Hierarchy yolu | **ÇÖZÜLDÜ** | DOTS02 kayıt no + 2 = PH nesne ID'si |
| (b) hangi block (FB tipi, library, custom) hangi chart'ta | **ÇÖZÜLDÜ** (chart bazında sayım + FB; chart içi yerleşim / pin YOK) | LOADREFS `chart.block [DBn]` + SUBBLK SSBPART |
| (c) chart yorumu | **ÇÖZÜLEMEDİ** | DOTS02'de yok; `UNIT/DOTS*` gerekir |
| (d) source listesi (kaç dosya, uzantı, tip, tarih, program) | **ÇÖZÜLDÜ** | `s7asrcom/*.DBF` |
| (d) block ↔ source eşlemesi | **ÇÖZÜLEMEDİ** | DBF'lerde block bağı yok; `.AWL/.SCL` metni pakette yok |
| (e) SFC adım / geçiş sayısı | **ÇÖZÜLEMEDİ** | yalnız SFC chart sayısı (13 = 13 = 13, aşağıda) |

## 1. DOTS02.DAT / DOTS00.IDX (chart kayıtları)
`ES_LOC/<n>/ENV/` altında; `UNIT/` değil (UNIT hâlâ pakette yok). `DOTS00.PRO` metin (INI): `Name=` (ES PC kimliği), `[TIMESTAMP]` Date / Time (gg.a.yyyy), `[UNIT]`.

**DOTS02.DAT**: 1024 byte sayfalar, sayfa 0 başlık; kayıtlar ofset 0x400'den **256 byte sabit**. Boş kayıt = tümü 0.
| Ofset | Alan | Güven |
|---|---|---|
| +0x00 u16 | 0x14 = nesne tipi 'chart' (IDX'te de aynı bayt) | yüksek |
| +0x02 u8 | sınıf 1..7 (kaydın nesne ID'sinin üst nibble'ı ile aynı). Anlamı bilinmiyor; sayı dağılımı PH ID üst nibble'ıyla birebir (258/258, 42/42, 24/24) | ham |
| +0x6C, +0x72 | iki 6 byte zaman damgası: int32 ms BE + uint16 gün BE, 1984-01-01'den (SUBBLK TIMESTAMP1 ile aynı). İki projede de sonuç backup tarihleriyle tutarlı (bir projede 2017-03 … backup günü, birinde 2015 … 2022). Çoğu kayıtta ilk >= ikinci -> `modified` = büyük, `created` = küçük (hangisi hangisi ÇIKARIM; 15/844 kayıtta tersi) | orta |
| +0x79 | 'x.y' metni (chart versiyonu, ÇIKARIM; kayıtların yarısında boş) | düşük |
| +0x80 u8 | 0..12; anlamı bilinmiyor (chart ile ilişkisi LOADREFS block sayısıyla örtüşmedi) | ham |
| +0x85 | chart adı, NUL ile biter, <= 22 karakter (en uzun görülen 22) | yüksek |
| +0xDE u8 | 1 = CFC, 2 = **SFC** | yüksek |
| +0xF8 u32 LE | kayıt no (üst nibble = sınıf); **PH nesne ID'si = bu değer + 2** | yüksek |

**Doğrulama (üç bağımsız kaynak):**
- AS projesi (P-A): PH `FHContLinkTable` chart bağlantılarının **834/834'ü** DOTS02'de ID ile bulundu; +0xDE = 2 olan 13 kayıt PH'deki 13 'sfc' bağlantısıyla birebir; bağlantısız 11 kayıt = 10 `@` sistem chart'ı + 1 kullanıcı chart'ı.
- SFC chart sayısı: DOTS02 SFC 13 = PH 13 = SUBBLK `ACTION` FC / `TRANS` FC / `CHAIN_DB` 13 (üç yoldan).
- IDX ad indeksi (aşağıda) ad + ID ile DOTS02'yi örtüştürüyor: 844/845 (tek eksik = indekste olmayan kayıt), 48/48, 1/1, library projesinde 547/552.
- LOADREFS 'chart.block' sahip chart adları: 781/781'i DOTS02 ad kümesinde.

**DOTS00.IDX** (ad indeksi): 1024 byte sayfa; girdi 34 byte (sayfada ofset 0x27'den): `ad[22]` + u32 LE nesne ID + 8 byte (ilk bayt 0x14 = chart, 0x1B = runtime group). Eski / yinelenen girdiler ve B-tree iç sayfaları var (aynı ID'de birden çok ad görülür: yeniden adlandırma kalıntısı, ÇIKARIM). 0x1B girdi sayısı ad uzunluk sınırı (22) yüzünden çakışıyor: SUBBLK `GROUP` FC sayısıyla örtüşmedi (1229 ad ≠ 1187) -> **runtime group sayısı için kullanılmaz**, kodda yalnız ham sayaç.

**Kullanım:** `cfc_charts.parse_chart_store(env_dir)` -> `ChartStore` (`records`, `user`, `system`, `counts()`, `index_agreement`, `timestamp`);
`link_plant_hierarchy(store, ph)` -> (`PlacedChart` listesi: kayıt + `ph_path` + `ph_folder_id` + `ph_kind`, bilgi sözlüğü); `verify(store, info)` -> sorun listesi.

## 2. Chart içi block'lar (b)
`UNIT/DOTS*` (chart gövdesi) pakette yok. Yerine iki kaynak birleştirilir:
- `GEN/LOADREFS.LOG` hedefi `<chart>.<block> [DBn]` (CFC instance DB sembolü): sahip chart = ilk parça; `loadrefs.ChartInfo.instance_dbs` {instance: DB no}. Kaynak FC adı başka chart'ın block'una başvurabilir (interconnection); sahiplik hedeften alınır.
- SUBBLK DB ana kaydı SSBPART -> `cfc_charts.db_instance_map(dbf)` {DB no: ('FB'|'SFB', no)} (subblk ile aynı kural; SUBBLK.DBT şart).
- `cfc_charts.chart_blocks(section, db_fb, headers)` -> {chart: [`BlockUse`(instance, db, fb, fb_name, library, category)]}; `headers` = `{(kind, no): BlockHeader}`; `category` = `subblk.block_category` (custom / şifreli / ... ; None = normal Siemens library).

**Doğrulama:** AS projesinde DB -> FB eşleme sayısı 3401 = SUBBLK `INSTANCE` ES_MAP DB sayısı = `instances_per_fb` toplamı; LOADREFS'ten 3217 farklı chart.block DB, her DB tek chart'a ait (çoklu sahip 0), 3168'i FB'ye çözüldü (49 çözülemeyen = global DB / listede olmayan). Sahip chart adları DOTS02'de 781/781.
**Sınırlar:** LOADREFS son compile / load anlık görüntüsüdür (log'a eklenir): chart'ta sonradan yapılıp compile edilmemiş değişiklik yok. Chart içi yerleşim (x, y), pin bağlantıları, parametre değerleri YOK. Header'sız FB (korumalı / başka klasörde) -> `library = ''`.

## 3. s7asrcom (d)
`S7CNTREF.DBF` container listesi (`ID` = alt klasör hex adı, `NAME` 'Sources' / 'Quellen', `LASTID` silinmişleri de sayar, `PACKCNT` anlamı bilinmiyor);
`<ID>/S7CONTAI.DBF` kaynaklar (`TYPE` 1122309 STL `.AWL`, 1122310 SCL `.SCL`, 1122312 SCL compile control `.INP`; `FILENAME` = `{ID:08x}.<uzantı>`);
`S7LINKS.DBF` RID 80 (container -> kaynak) = RID 81 (kaynak -> container) = kaynak sayısı; RID 99 = container -> S7 program (TOI = container ID).
Tarih: container satırı gün + ms (1984); kaynak satırı FILETIME (CRDATE1 işaretsiz düşük, CRDATE2 yüksek dword). Kaynak tarihleri 3 projede de container / backup zamanıyla tutarlı (biri 2020 tarihli gerçek değişiklik gösteriyor).
Doğrulama: beş container kümesinde bağlantı sayısı = kaynak sayısı (örtüşmeyen 0); `FILENAME` = ID + tip uzantısı (0 aykırı).
**Block klasörü eşlemesi:** container ID = `ombstx/offline/<ID>` iki projede tam örtüştü, üçüncüde 10 container'dan 3'ü offline listesinde yok -> `block_folder_hint` yalnız ipucu (ÇIKARIM).
**API:** `s7sources.parse_sources(project_dir)` -> `SourceInventory` (`containers[].sources[]`: `obj_id`, `kind`, `name`, `filename`, `created`; `counts()`).

## 4. Çözülemeyenler: denenenler + gereken veri
| Madde | Denenen | Gereken ek veri |
|---|---|---|
| Block ↔ source (d) | S7CONTAI / S7LINKS / S7CNTREF tüm alanları; SUBBLK alanlarında (25 alan) kaynak adı / ID'si yok; ES_MAP block'ları kaynaktan değil CFC'den | `s7asrcom/<ID>/*.AWL`, `*.SCL`, `*.INP` metinleri (pakete alınmıyor; her biri küçük). Üstbilgi `FUNCTION_BLOCK` / `DATA_BLOCK` satırlarından block adı / numarası çıkar. Gerçek bir kaynak dosyası görülmeden ayrıştırıcı YAZILMADI |
| Chart yorumu (c) | DOTS02 kaydında +0x85 dışındaki tüm ofsetler (845 kayıtta değişen ofsetler çıkarıldı: yalnız sınıf, zaman, sürüm, +0x80, +0xDE, ID); PH `Comment_` yalnız klasör yorumu | `ES_LOC/<n>/UNIT/DOTS0*.DAT` (chart gövdesi; 80 MB - 1,9 GB). Ya da yorum SUBBLK 17-22 alt kayıtlarında olabilir (okunmadı) |
| SFC adım / geçiş (e) | SUBBLK ACTION / TRANS FC `MC5LEN`, CHAIN_DB DB uzunluğu, LOADREFS SFC chart kaynak satırı sayısı; elde doğrulayacak gerçek adım sayısı yok -> ilişki doğrulanamadı | `UNIT/DOTS*` (SFC chart gövdesi) veya SIMATIC Manager'dan bilinen birkaç SFC için adım / geçiş sayısı (ölçek formülünü doğrulamak için) |
| Runtime group sayısı (IDX 0x1B) | ad 22 karakterle kesildiği için tekrarlar; SUBBLK GROUP ile örtüşmedi | UNIT/DOTS (tam adlar) |
| DOTS02 +0x02 sınıf, +0x80 alanı | PH ID üst nibble'ı ile birebir; anlamı bilinmiyor (task / OB atamasıyla ilişkisi denenmedi) | task atamalı chart listesi (CFC'de OB/task sütunu) |

## 5. `collect.py` için gereken dosyalar (collect'e DOKUNULMADI; koordinatör)
- `ES_LOC/<n>/ENV/DOTS02.DAT`, `DOTS00.IDX`, `DOTS00.PRO`: `_discovery_needed` ES_LOC `ENV/DOTS*` için **≤ 256 KB** sınırı var. Gözlenen 222 KB (845 chart) ve 148 KB (552 chart); chart sayısı ~1100 üstü olan projede DOTS02.DAT ve DOTS00.IDX (123 KB / 845 chart) sınırı aşar -> bu iki dosya için sınır ~8 MB'a çıkarılmalı (sadece bu iki ad; DOTS00..04 diğerleri küçük kalsın).
- `ES_LOC/<n>/GEN/LOADREFS.LOG` zaten ≤ 16 MB alınıyor; `AMObjs/AMDBase.db` ≤ 64 MB alınıyor; `s7asrcom/**/S7CNTREF.DBF, S7CONTAI.DBF, S7LINKS.DBF` zaten paketlenmiş.
- (d) için isteğe bağlı: `s7asrcom/<ID>/*.AWL|*.SCL|*.INP` (≤ 2 MB her biri; yalnız ilk 4 KB okunması yeterli olur).
- `ombstx/offline/<ID>/SUBBLK.DBF + .DBT` zaten alınıyor (db_instance_map için DBT şart).
