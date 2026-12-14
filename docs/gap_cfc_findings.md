# CFC / SFC chart içeriği offline okuma: araştırma bulguları (2026-12-14)

Kapsam: yalnız araştırma, kod değişmedi. Taranan paketler: `tutgu.zip`, `aksa.zip`, `ksf.zip`, `ekic.zip`, `ca.zip`, `4520.zip`
(SUBBLK / sdb / s7asrcom DBF'leri scratchpad'de açılıp okundu), `soda.zip` (yalnız `_pcs7_manifest.csv`). Aşağıda yalnız şema,
alan adı, tip kodu ve sayı var; chart / tag / müşteri adı yok. Bkz. aynı turun PH raporu `docs/gap_ph_findings.md`.

## Kısa sonuç

1. **Chart'ın kendisi (chart adı, chart içindeki block'lar, interconnection'lar, SFC step / transition yapısı, chart'ın
   `@` system chart olup olmadığı) mevcut paketlerden OKUNAMAZ.** Chart verisi `ES_LOC/<n>/UNIT/DOTS*.DAT` (+ `ES_GLOB`)
   Siemens "DOTS" ikili nesne deposunda; paket bu dosyaları almıyor (manifest'te `included=0`, 7 / 7 pakette). Format açık
   değil, bildiğimiz açık kaynak okuyucu yok (ÇIKARIM: DotNetSiemensPLCToolBoxLibrary V5 tarafında SUBBLK block'ları, symbol
   table, source, HW / NetPro okuyor, MC7 → AWL çeviricisi var; CFC / DOTS okuyucusu bildiğimiz kadarıyla yok).
2. **CFC'nin ürettiği block'lardan (ES_MAP), pakette zaten olan SUBBLK.DBF ile, chart düzeyinde sayısal bilgi ÇIKIYOR.**
   ES_MAP FC / DB header'larındaki `BLOCKNAME` sabit, Siemens'in koyduğu tür adı; 6 / 6 pakette tutarlı (tablo 2). Bunlarla
   SFC chart sayısı üç bağımsız yoldan çapraz kontrol edilir, CFC runtime group ve OB task sayısı çıkar.
3. **`@SYSTEM` family'si chart yerleşimi DEĞİLDİR** (denendi, elendi): instance DB'nin `BLOCKFNAME`'i FB tipinin family'sinin
   kopyası (driver FB'lerinin kendisi de `@SYSTEM`). IM_DRV'nin system chart'ta olup olmadığı bu alanla anlaşılamaz.
4. `sdb/<ID>/list|link/*.DBF` = System Data Block (SDB) listesi, `s7asrcom` = STL / SCL source container; ikisi de chart değil.

Güven: madde 1 ve 3 yüksek (7 paket, şema + sayım). Tablo 2'deki ad → anlam eşlemesi ÇIKARIM ama sayıların birbirini
tutması (ACTION = TRANS = FB300 instance = CHAIN_DB) güçlü kanıt; DOTS / GEN dosyalarının içeriği ise hiç görülmedi (ÇIKARIM).

## 1. Hangi dosyada ne var

| Dosya (proje altında) | İçerik | Pakette | Okunabilirlik |
|---|---|---|---|
| `ombstx/offline/<ID>/SUBBLK.DBF + .DBT` | Block header'ları; ES_MAP (CFC'nin ürettiği) FC / DB / OB, ES_SFC block'ları; MC5CODE memo'sunda derlenmiş MC7 | var | **evet** (tablo 2); MC7 çözümü **kısmen** (bkz. 4.3) |
| `ES_LOC/<n>/UNIT/DOTS00..04.DAT` (+ `.IDX .GEN .LDR .LOG .PRO .RC1-3 .SYC .USR`) | CFC / SFC chart nesne deposu (ÇIKARIM: boyut CFC instance sayısıyla ölçekleniyor) | **yok** | **hayır** (ikili, şema bilinmiyor). Boyut: 80 MB - 1,9 GB / proje; tek DAT 160 MB'a kadar |
| `ES_LOC/<n>/ENV/DOTS*`, `ES_GLOB/<n>/{UNIT,ENV}/DOTS*` | program-yerel ortam / proje-geneli ES verisi (ÇIKARIM) | yok | hayır |
| `ES_GLOB/ES.PRO`, `DOTS*.PRO`, `DOTS*.USR` | küçük (≤ 500 B) muhtemelen metin ayar dosyaları | yok | görülmedi |
| `ES_LOC/<n>/GEN/*.OUT, *.LOG, *.INI, *.RET` | CFC compile / download / driver generator / readback / SFC check logları (adlardan, ÇIKARIM) | yok (`SCLERR.TXT` hariç, `.txt` kuralıyla giriyor) | görülmedi; düz metin olması beklenir |
| `ES_LOC/<n>/GEN/FB<nnnn>.xml, FC<nnnn>.xml` | CFC'nin ürettiği block'lar için XML (yalnız `ca`: 278 FB + 136 FC xml, 53 MB) | yok | görülmedi |
| `XUTILS/listen/CT*.DBF` (call tree) | OB → TASK FC → GROUP FC → FB instance çağrı ağacı | var (`parsers/xutils.py`) | evet; chart adı yok |
| `sdb/<ID>/list/*.DBF`, `sdb/<ID>/link/*.DBF`, `sdb/S*.DBF` | SDB listesi: `ID, SDBNAME(boş), NUMBER, TYPE (= SDB no: 0,1,2,3,4,7,9,20,91,120,700,2000…3118), SIZE, PRODUCER('STEP 7'), ATTRIBUTE, VERSION, TS1, TS2`; link: `SOT SOI TUT TUI TOT TOI RID`; `S*.DBF`: `ID SDBHNAME MLFB LASTID` | var | evet; **chart değil** (HW'nin ürettiği system data) |
| `s7asrcom/S*CNTREF.DBF`, `<ID>/S*CONTAI.DBF`, `S*LINKS.DBF` | Source container: `TYPE` 1122309 = STL (.AWL), 1122310 = SCL, 1122312 = SCL compile control (.INP); `FILENAME` | var (DBF), source dosyaları yok | evet; chart değil |
| `AMOBJS/AMDBase.db`, `AMOBJS/I<n>/S7IEAMAP.INI` | nesne veritabanı (PH raporu) / Import-Export Assistant eşleme dosyaları | yok | görülmedi |
| `*.chf / *.cfc / *.edf / *.sfc`, `s7cfc/` klasörü | — | 7 / 7 pakette hiç yok (V5 projesinde bu uzantılar kullanılmıyor) | — |

`ES_LOC/<n>` adedi = ES_MAP GROUP FC içeren block klasörü adedi (`ksf`: 5 = 5, ÇIKARIM: `<n>` CFC'li S7 program başına bir).
`<n>` ↔ `ombstx/offline/<ID>` eşlemesi bilinmiyor (DOTS `.PRO` veya bir HOBJECT kaydında olabilir; görülmedi).

## 2. SUBBLK'tan çıkan chart düzeyi bilgi (pakette var)

ES_MAP / ES_SFC kayıtlarının `BLOCKNAME` değerleri (6 pakette yalnız bunlar görüldü):

| Kayıt | BLOCKNAME | Anlamı (ÇIKARIM, sayılarla tutarlı) | tutgu | aksa | ksf | ekic | ca | 4520 |
|---|---|---|---|---|---|---|---|---|
| FC (00012) | `GROUP` | CFC runtime group FC'si | 882 | 1187 | 5941 | 453 | 4032 | 725 |
| FC | `TASK` | CFC'nin OB başına task FC'si (= ES_MAP OB 00008 sayısı) | 42 | 20 | 85 | 14 | 38 | 18 |
| FC | `ACTION` / `TRANS` | SFC chart başına action / transition FC'si | 66/66 | 13/13 | 34/34 | 6/6 | 5/5 | 5/5 |
| DB (00010) | `INSTANCE` | CFC block instance DB'si | 4438 | 3401 | 8475 | 1528 | 10373 | 1861 |
| DB | `CHAIN_DB` | SFC chart (zincir) DB'si; SFC type instance'ları dahil | 66 | 13 | 35 | 6 | 10 | 5 |
| DB | `POOL` | CFC pool DB'si | 53 | ? | 131 | ? | 199 | ? |
| DB | `RcvLiDB`, `SendBuDB` … | haberleşme block'larının yardımcı DB'leri (yalnız `ca`) | | | | | 38 | |
| FB / FC (ES_SFC) | `SFC_RTS` (FB300), `SFC_BZL`, `SFC_ESM`, `SFC_INDC`, `SFC_TYPE`, `SFC_OP*`, `SFC_DTUT` | SFC system block'ları; `SFC_TYPE` = SFC type kullanımı | | | | | var | |

'?' = ayrı sayılmadı.

Çapraz kontrol (6 / 6 pakette): **FB300 (`SFC_RTS`) instance sayısı = ACTION FC = TRANS FC** (tutgu 66, aksa 13, ksf 34,
ca 5, 4520 5). `CHAIN_DB` = FB300 + SFC type instance'ı (ca: 10 = 5 + 5; ksf 35 = 34 + 1). Kodda bugün SFC = FB300
instance sayısı (`checks.py`, `report.py`, `readiness.py`, `pricing.py`); bu doğru, ek doğrulama kaynağı var.

`@SYSTEM` family'li instance DB'ler yalnız driver FB'lerine ait (MOD_*, RACK*, PS, SUBNET*, OB_BEG*, OB_DIAG1, CPU_RT,
CONEC, DPAY_V0, FM_CNT, PADP_L01, DREP; author DRIVER71 / DRIVER80 / DRIVR100); channel driver'lar (PA_AI / PA_AO) değil.
Ama driver FB'lerinin kendi header family'si de `@SYSTEM` -> bu chart yerleşimi değil, FB family kopyası.

## 3. Upgrade kontrollerine fayda

| Konu | Bugün | Paketteki veriyle | DOTS / GEN ile (okunabilirse) |
|---|---|---|---|
| **IM_DRV system chart'ta mı** (`IM_DRV`, [1] 6.1) | block adı klasörde varsa bulgu (`checks.im_drv`, `b.block_names`) | **iyileştirilebilir:** FB var ama instance 0 ise IM_DRV kullanılmıyor -> bulgu yok / Düşük (`effective_instances`). Yerleşim hâlâ bilinmez | evet (chart adı `@` ile başlıyor mu). GEN `S7MODLOG.OUT` (driver generator logu) IM_DRV'yi yazıyor olabilir (ÇIKARIM) |
| **F-@ chart'lar** (9.5.17) | F library varsa genel uyarı | F runtime block'larının (F_CYC_CO vb.) instance'ı varsa F-@ chart var demektir (ÇIKARIM, F compile bunları otomatik `@F_…` chart'larına koyar). Ek fayda az | chart adları sayılabilir |
| **SFC kullanımı** (`LIB_SFC`, `SFC_VISU`) | FB300 instance | + SFC type kullanımı (`SFC_TYPE` FB / CHAIN_DB − FB300) yeni bilgi: SFC type'lar update'te ayrı ele alınır | step / transition sayısı (hacim tahmini) |
| **SFC step / transition yapısı** | yok | yok. TRANS / ACTION FC `MC5LEN` toplamı kaba hacim göstergesi olabilir (ÇIKARIM, doğrulanmadı) | evet |
| **Logic Matrix** (`LIB_LOGIC_MATRIX`) | LM_* instance + WinCC | değişiklik yok (instance yeterli) | — |
| **BLK_UNUSED chart düzeyi** | instance düzeyi | instance'sız FB zaten bulunuyor; chart düzeyi ek bilgi vermez | boş chart / kullanılmayan runtime group (fayda düşük) |
| **Interconnection** | yok | GROUP FC'lerin MC7 kodu DB → DB bağlantılarını içerir (bkz. 4.3); chart / block adı yok | evet |
| **Mühendislik hacmi** (teklif Description) | custom FB, AS / OS sayısı | CFC runtime group, instance, SFC chart, SFC type sayıları (tablo 2) | chart sayısı |

## 4. Uygulama taslağı

### 4.1 Paket S1: SUBBLK'tan CFC / SFC sayıları (önerilir, ~0,5-1 gün)
- Amaç: `BlockFolder`'a `cfc_counts` (GROUP, TASK, ACTION, TRANS, INSTANCE, CHAIN_DB, POOL) + `sfc_type_instances`;
  envanter 'Block klasörleri' ve rapor 'Mevcut mimari' satırına "CFC: N runtime group · M instance · SFC K chart (+T type)".
- Sahip: `pcs7_analyzer/parsers/subblk.py` (yalnız sayaç; ES_MAP kayıtları zaten okunuyor, ek I/O yok), `inventory.py`
  (tek sütun / not), `tests/test_subblk_cfc.py` (yeni). Dokunmaz: `checks.py`, `report.py`, `pricing.py`, `collect.py`.
- Kabul: demo fixture'da (`_dbfwriter`) GROUP / ACTION / TRANS / CHAIN_DB kayıtları sayılır; FB300 instance ≠ ACTION ise
  `unknown.log`'a not (yalnız tutarsızlıkta). Ad listesi sabit: bilinmeyen ES_MAP BLOCKNAME 'diğer' sayılır, hata değil.
- Kurallar: ad eşlemesi kod içinde sabit (Siemens tür adı, müşteri verisi değil); "chart sayısı" denmez, "runtime group".

### 4.2 Paket S2: IM_DRV instance'a göre (önerilir, ~0,5 gün)
- `checks.im_drv`: FB adı + `effective_instances > 0` ise bulgu; FB var instance 0 ise bulgu yok (veya Düşük 'kopyalanmış,
  kullanılmıyor'). Metin "system chart'ta ise taşınmalı; yerleşim backup'tan okunamadı" + teyit maddesi.
- Sahip: `checks.py` (yalnız `im_drv`), `tests/test_checks_im_drv.py`. S1'den bağımsız (paralel).

### 4.3 Paket S3: GEN log + DOTS prob'u (önerilir, ~1 gün; format öğrenmek için ön koşul)
- `probes.chart_probe(src)` -> `yapi_tanisi.txt`: her `ES_LOC/<n>` için dosya adı / boyut, `DOTS00.DAT` ilk 32 byte hex,
  `.PRO/.USR` satır sayısı + anahtar adları (değer yok), GEN logları için satır sayısı ve yalnız SABİT kalıpların SAYISI
  (`IM_DRV`, `@` ile başlayan chart yolu, `F_CYC_CO`, `SFC`, `ERROR/WARNING`), ad yazılmaz (`mask_path`).
- Sahip: `probes.py` (yeni fonksiyon + `_probe` listesine bir satır), `tests/test_probes_chart.py`. Dokunmaz: `collect.py`
  (prob tam backup'ta çalışır; pakete gerek yok).
- Kabul: sentetik GEN / DOTS fixture'ında çıktıda müşteri dizisi yok (sızıntı testi), büyük DAT akışla (yalnız ilk 32 byte).
- Sonuç gelmeden S4 / S5 yapılmaz.

### 4.4 Paket S4: GEN loglarını okuma (S3 sonucuna bağlı, ~1-2 gün)
- `S7MODLOG.OUT` IM_DRV / `@` chart yazıyorsa `im_drv` yerleşim kanıtı; `SFCCHECKLOG.OUT`, `GS7PROT.OUT` hata / uyarı sayısı
  ("proje son compile'da temiz mi") teyit maddesi; `S7RDBACK.OUT` tarihi (readback yapılmış mı) bilgi.
- `collect.needed()`'e eklenecekler (yalnız bu paket içeriği okumaya başlarsa, CLAUDE 'Paketle' kuralı):
  `/es_loc/<n>/gen/` ve `/es_glob/<n>/gen/` altında `*.out`, `*.ini`, `*.ret` (gözlenen max 317 KB) ve `sfcchecklog.out`;
  `loadprot.log` / `loadrefs.log` (max 1 MB / 3 MB, 7 projede toplam 26 MB) yalnız gerçekten okunursa, boyut sınırı ≤ 5 MB.
  `DOTS*` ve `FB*.xml` / `FC*.xml` eklenmez (GB düzeyi / içerik bilinmiyor).

### 4.5 Paket S5: DOTS veya MC7'den chart / interconnection (önerilmez)
- DOTS tersine mühendislik: gerçek DOTS dosyası + SIMATIC Manager'da aynı chart'ın görüntüsü olmadan yapılamaz; tahmini
  2-4 hafta, sonuç belirsiz. Upgrade kararına katkısı (IM_DRV yerleşimi dışında) düşük.
- MC7 (GROUP FC `MC5CODE`): `OPN DI / UC FB / L-T DB.DBx` kalıplarından instance DB → instance DB bağlantı grafiği çıkar,
  chart / pin adı çıkmaz. DotNetSiemensPLCToolBox MC7→AWL çeviricisi referans alınabilir (ÇIKARIM). Tahmini 3-5 gün +
  gerçek projede teyit; MC5CODE memo bugün bilerek okunmuyor (büyük DBT'de hız) -> ayrı, isteğe bağlı mod olmalı.

Paralellik: S1 (`subblk.py`, `inventory.py`), S2 (`checks.py`), S3 (`probes.py`) dosya çakışmasız; S4 S3'ten sonra
(`collect.py` + yeni `parsers/cfc_gen.py`).

## 5. collect'e eklenmesi gerekenler (özet)
- Bugün: **hiçbiri zorunlu değil.** Tablo 2 sayıları pakette zaten olan SUBBLK.DBF / .DBT ile çıkar.
- S4 yapılırsa: GEN altındaki küçük metin logları (4.4). DOTS veritabanı (80 MB - 1,9 GB) pakete girmez; prob (S3) tam
  backup üzerinde kullanıcının bilgisayarında çalışır.
