# Plant Hierarchy: `AMOBJS/AMDBase.db` biçimi (2026-12-15)

Kaynak: bir gerçek pakette (burada **P8**) üç `AMDBase.db`: AS projesi (~18,8 MB), boş görünen OS projesi (962.560 B),
'Standard' library (~13,7 MB). Dosyalar yerelde salt-okur açıldı; aşağıda yalnız biçim + sayı var, ad / yorum / yol yok.
Okuyucu: `pcs7_analyzer/parsers/plant_hierarchy.py` (`parse_amdbase(path) -> PlantHierarchy`), test: `tests/test_plant_hierarchy.py`
(uydurma sayfalar). **Henüz analyze / inventory / report'a BAĞLI DEĞİL.** Önceki araştırma: `docs/gap_ph_findings.md`.

## Kısa sonuç
- **PH ağacı AMDBase.db'den okunabiliyor.** AS projesinde 111 düğüm, 20 kök, derinlik 4 (seviye dağılımı 20 / 53 / 26 / 12),
  düğüm adı (≤ 24 karakter), yorum (`Comment_`, 3 düğümde dolu), oluşturan (`Creator_`), ebeveyn ve her düğüme atanmış
  nesne sayısı (821 'chart' + 13 'sfc' tipi bağlantı).
- Güvenilirlik: ağaç iki bağımsız iç kontrolle **tam tutarlı** (AS'te 111/111): beyan edilen alt klasör sayısı = ebeveyn
  bağıyla sayılan çocuk sayısı; beyan edilen nesne sayısı = bağlantı tablosundaki satır sayısı (834/834). OS kopyası da
  ağaç kontrolünden geçti (128 düğüm, 20 kök). Library'de (Standard) tutmadı -> ağaç verilmez (aşağıda).
- Chart **adı** AMDBase.db'de yok: düğüm -> nesne bağlantısı (tip + 32 bit ID + 'unit') var; chart adı ES tarafındaki
  (`ES_LOC/<n>/UNIT/DOTS*`) nesne deposunda olmalı (ÇIKARIM, okunmadı). Yani "hangi klasörde kaç chart" kesin, "hangi chart" değil.

## 1. Veritabanı motoru ve sayfa
| Öğe | Değer | Güven |
|---|---|---|
| Motor | Watcom SQL / erken SQL Anywhere (sayfa 0'da 'WATCOM International Corp., Copyright 1987, 1994') | yüksek |
| `.dbn` (44 B) | 'AMDB' + 26 karakter kimlik + 14 bayt; veritabanı adı / kimliği (içeriği kullanılmadı) | düşük |
| Sayfa boyutu | 4096; sayfa 0 ofset 8: u32 = sayfa boyutu - 20; ofset 0x1C: u32 = sayfa sayısı (dosya / 4096 ile birebir) | yüksek |
| Sayfa başlığı (20 B) | ofset 6 u16 satır sayısı, 8 u16 (boş alan?), 10 u32 önceki, 14 u32 sonraki sayfa, 18 u16 tablo id | yüksek |
| Slot dizisi | ofset 20'den u16'lar; satır başı = slot + 20; satır u16 uzunlukla başlar (uzunluk kendini içerir) | yüksek |
| İndeks sayfaları | aynı tablo id'si, başlığın ilk baytları dolu (B-tree); tablo zinciri `first_page` + 'sonraki' ile izlenir | orta |

Boş görünen OS projesindeki 962.560 B dosya **boş şablon değil**: içinde aynı tablolar ve OS tarafı PH kopyası var
(128 düğüm, 32 picture bağlantısı). Boyutu sabit görünmesi önceden ayrılmış sayfalardan (ÇIKARIM). Ayrıca silinmiş /
boş sayfalarda eski kayıt kalıntıları duruyor: **`strings` ile ad aramak yanıltır**, yalnız katalog + zincir ile okunmalı.

## 2. Katalog (SYSTABLE, tablo id 1)
Satır: `u16 len, u8, u32 table_id, u32 count, u32 first_page, u32 last_page, u32 primary_root, u16 creator, len+ad, len+tip`
('BASE' / 'VIEW'), sonra isteğe bağlı alanlar. SYSCOLUMN (tablo id 2): `u16 len, u8, u16 table_id, u16 column_id, len+pkey,
u16 domain_id, len+nulls, u32 width, u32 scale, len+ad` (domain 1 smallint, 2 integer, 9 varchar, 11 binary, 12 long binary).

Uygulama tabloları (id ≥ 161; adlar Siemens şemasına ait, müşteri verisi değil):
| Tablo | AS | OS | Library | Not |
|---|---|---|---|---|
| `AMVersion`, `AMUserData`, `AMFreeId`, `AMLeafFreeId` | var | var | var | sürüm / ID havuzu |
| `FHContTable` | 112 (count) | 129 | 51 | **PH klasörleri** |
| `FHContLinkTable` | 945 | 160 | yok | klasör -> nesne bağları |
| `S7UVList`, `S7UVVariable` | var (1.581 satır) | var | var | OS değişken / mesaj eşleme (chart/block adı, bağlantı adı); PH yolu yok |
| `S7UVConnWinCC`, `S7UVAttribWinCC` | - | var | var | OS bağlantı / nitelik |
| `AMStdNoAssTable`, `AMStdNoAssLinkTable` | - | - | var | library'ye özgü |

SYSTABLE `count`, okunan düğümden AS ve OS'te tam 1 fazla (indeks sayfası da 112 giriş). Bir sistem / silinmiş satır olabilir
(ÇIKARIM); okuyucu yalnız farkı > 1 ise sorun yazar.

## 3. FHContTable satırı (EMPİRİK)
Katalog sütunları: 24 adet `R<rel hex>T<tip hex>` (ilişki önbellek sütunları; 21'i integer, 3'ü binary(16)), `ObjId`, `Name`
varchar(24), `Creator_` varchar(40), `Comment_` varchar(254), `CreationDate` / `LastModified` binary(8), `Version`, `assRess`,
`assWincc`, `AKZrel`, `IEA_Guid` binary(16), `ContType`, `CT_InstAttr` long binary, `PTM_Name` varchar(255), `PTM_NameSet`,
`PTM_Order`, `PTM_NameTId`.

Fiziksel satır (gözlenen; bit -> sütun eşlemesi katalog sırasıyla birebir DEĞİL, bu yüzden roller veriden çıkarıldı):
```
u16 len | u8 0 | 4 bayt null-bitmap (bayt0, bayt1, bayt2, bayt3)
bayt0 ve bayt1'in set bitleri, her baytta BÜYÜKTEN KÜÇÜĞE:
   bayt0 bit7 -> len(16) + 16 bayt   proje bağı; yalnız KÖK klasörde (tüm köklerde aynı değer)
   bayt0 bit5 -> u32                 alt klasör sayısı
   bayt0 bit3 -> u32                 ebeveyn ObjId
   bayt0 bit1 / bit0 -> u32          atanmış nesne (chart) sayısı (yalnız AS'te dolu)
   bayt1 bitleri -> u32              AS'te bit4 hep 1; OS'te bit0 / bit7 hep 2 (anlamı bilinmiyor)
u32 ObjId | len + Name
bayt2 bit6 -> len + Creator_ | bayt2 bit7 -> len + Comment_
0x08 + 8 bayt CreationDate | 0x08 + 8 bayt LastModified | Version, assWincc, AKZrel, IEA_Guid ... (okunmuyor)
satır sonu: CT_InstAttr long binary tanımlayıcısı (ayrı slotta parça); satırlar ~360 B'a sıfırla dolu
```
- Sayfanın 0. slotu ve tek numaralı slotlar (u8 ≠ 0) yardımcı kayıt / long binary parçası: atlanır.
- Tarih alanı 8 bayt; kodlaması çözülmedi (yalnız çapa olarak kullanılıyor).
- Doğrulama (kodda `_verify`): kök olmayan her düğümün ebeveyni mevcut, döngü yok, beyan edilen alt klasör sayısı = gerçek.
  Geçmezse `tree_ok = False`, düğümler düz liste kalır, `confidence = low`.

## 4. FHContLinkTable satırı
`u16 len (30) + 7 × u32`: SourceObjType, SourceObjId, RelId, TargetObjType, TargetObjId, TargetUnitType, TargetUnitId.
| Kaynak tipi | RelId | Hedef tipi | AS | OS | Yorum |
|---|---|---|---|---|---|
| 0x1101071 (klasör) | 0x1101084 | 0x1101002 | 821 | - | 'chart' (CFC; ÇIKARIM) — unit (0x1101001, 1) |
| 0x1101071 | 0x1101084 | 0x1101003 | 13 | - | 'sfc' (ÇIKARIM: adı '-SFC' biçimli klasörlerle örtüşüyor) |
| 0x1101071 | 0x1101084 | 0x1111002 | - | 32 | 'picture' (OS; ÇIKARIM) |
| 0x1101071 | 0x1101086 | 0x1101001 | 109 | - | klasör -> proje (her düğümde 1) |
| 0x1101071 | 0x1101088 | 0x1111001 | - | 127 | klasör -> OS projesi |
- Chart hedef ID'sinin üst 4 biti 1..7 arasında dağılıyor (anlamı bilinmiyor; chart klasörü / program olabilir, ÇIKARIM).
- Sayfa sonunda birkaç anlamsız 30 baytlık slot (tip alanı tutarsız) görüldü: kaynak tipi 0x1101071 olmayan + düğümü olmayan satır atlanır.

## 5. Library ('Standard')
`FHContTable` 51 satır; okuyucu 35'ini okudu, kök (proje bağı) yok, ebeveyn ID'lerinin bir kısmı okunan düğümlerde yok ->
`tree_ok = False` ("ebeveyni bulunamayan düğüm", "katalogda 51 satır, okunan 35"). Bayt1'de ek bitler (0x11 / 0x91) ve
u8 ≠ 0 başlıklı satırlar var; library PH'si (şablon hiyerarşisi) AS'ten farklı. Library'ler analizde zaten ayrı tutulduğu için çözülmedi.

## 6. LOADREFS.LOG doğrulaması (aynı paket, `parsers/loadrefs.py`)
- Dosya ~1,2 MB, tek bölüm (P8'de log yalnız son compile'ı içeriyor), latin1, kesilme yok, tanımsız satır 0.
- Sonuç: **930 kullanıcı chart adayı + 86 '@' sistem chart'ı**, 3.217 chart instance'ı, 16.377 referans satırı (etiket: LD
  16.308, CHG 33).
- Başlık eşlemesi (5 parça `proje\station\CPU\S7 program\Charts`), dosyalarla tam ad eşleşmesi:
  parça 1 = `.s7p` adı (ve proje klasörü), parça 2 = `hOmSave7/s7hstatx/HOBJECT1` station adı, parça 3 = `s7hk41ax/HOBJECT1`
  CPU adı, parça 4 = `hrs/S7RESOFF.DBF` S7 program adı. Yani başlık -> AS eşlemesi ada göre **kesin** yapılabilir
  (ES_LOC/<n> numarası yerine).
- PH ile karşılaştırma: PH'ye atanmış nesne 834 (821 chart + 13 sfc), LOADREFS kullanıcı chart adayı 930. Fark:
  LOADREFS adayı `(n)`'li runtime group / FC adlarından türetiliyor ve PH dışında (atanmamış) chart olabilir (ÇIKARIM).
  Sayılar birbirinin yerine kullanılmamalı; PH sayısı "hiyerarşiye atanmış nesne", LOADREFS "derlenmiş chart adayı".

## 7. Okuma yöntemi ve sınırlar
- Stdlib, `mmap` salt-okur, ≤ 64 MB (`MAX_BYTES`; collect de 64 MB'a kadar paketliyor). Bozuk / eksik / dev dosya -> `error`, istisna yok.
- Katalogdan tablo bulunur, `first_page` zinciri izlenir (döngü korumalı); zincir boşsa tablo id'li tüm sayfalar taranır.
- Ad / yorum latin1 (Türkçe karakter bozulabilir; çökme yok).
- Tek gerçek AS örneği: bit rolleri bir AS + bir OS veritabanında doğrulandı. Başka sürüm (PCS 7 V9 / V10 SQL Anywhere
  sürümü) biçimi değiştirebilir; iç tutarlılık kontrolü bunu yakalar (ağaç verilmez).

## 8. Sonraki adım (bu görevde yapılmadı)
1. Başka bir AS projesinin AMDBase.db'si (farklı PCS 7 sürümü) ile `summary()` çalıştırılıp `tree_ok` / `object_count_match` teyidi.
2. Bağlama: analyze'da proje başına `PlantHierarchy.summary()` -> envanter 'Projeler' / rapor proje kimliği (düğüm, kök,
   derinlik, atanmış chart / SFC sayısı); `analyze.project_class`'ın "plant hierarchy ölçütü" bu veriyle doldurulabilir.
   `probes.ph_probe` yapı tanısına yalnız `summary()` (ad yok) eklenebilir.
3. Chart adı için `ES_LOC/<n>/UNIT/DOTS*` (büyük; collect almıyor) ya da LOADREFS kaynak FC adı ↔ chart nesne ID eşlemesi araştırılmalı.
4. CreationDate / LastModified 8 bayt kodlaması (PH'nin son değişiklik tarihi) çözülebilir.
