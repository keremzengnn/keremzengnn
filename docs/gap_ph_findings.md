# Plant Hierarchy (PH) okuma: araştırma bulguları (2026-12-14)

Kapsam: yalnız araştırma, kod değişmedi. Taranan paketler: `ksf.zip`, `aksa.zip`, `tutgu.zip` (DBF'ler açılıp okundu),
`soda.zip`, `ca.zip`, `ekic.zip`, `4520.zip` (yalnız dosya listesi + `_pcs7_manifest.csv`). Aşağıda müşteri adı / tag / IP yok;
proje adları P1…P3 ile maskeli.

## Kısa sonuç

**Mevcut paketlerden PH ağacı (Plant > Unit > Area, chart / CMT yerleşimi) ÇIKARILAMIYOR.** Sebep: PH verisinin durduğu
dosyalar `collect.needed()` tarafından pakete alınmıyor (manifest'te `included=0`); okunabilen DBF'lerin hiçbirinde PH nesnesi yok.
Okunan her aday dosya PH dışı çıktı (aşağıdaki "Elenen adaylar").

Güven: "PH bu dosyalarda DURMUYOR" = yüksek (7 pakette aynı sonuç, OBJTYP / şema taraması).
"PH şu dosyada DURUYOR" = **düşük (ÇIKARIM)**, çünkü içerik hiçbir pakette okunabilir değil; yalnız dosya adı, boyut ve
diğer dosyalarla orantı var.

## 1. PH'nin durması muhtemel dosyalar (pakette içeriği YOK)

| Dosya (proje altında) | Format | Boyut (gözlenen) | Neden aday | Güven |
|---|---|---|---|---|
| `AMOBJS/AMDBase.db` (+ `AMDBase.dbn`, 44 B) | `.db` + `.dbn` çifti (SQL Anywhere / ASA tarzı veritabanı; **ÇIKARIM**, header görülmedi) | CFC'li AS projesi 11 - 60 MB; OS-only / boş library 962.560 B (sabit taban); küçük AS ~2 MB | Boyut CFC içeriğiyle ölçekleniyor, OS-only / boş projede sabit taban. SIMATIC Manager'ın nesne (AM = application manager) veritabanı olması beklenir | düşük |
| `ES_GLOB/<n>/ENV/DOTS00..04.DAT` (+ `.IDX .PRO .USR .RC1`) | Siemens "DOTS" ikili nesne deposu (şema bilinmiyor) | DAT 1 - 25 KB, IDX 9 KB (küçük) | "GLOB" = proje-geneli ES verisi; PH proje-geneli bir yapıdır. Boyutu küçük (yüzlerce nesne olabilir) | düşük |
| `ES_LOC/<n>/UNIT/DOTS00..04.DAT` | aynı DOTS deposu | 1 - 68 MB (en büyük dosyalar) | `<n>` = S7 program (ES_LOC/1, /2, /4 … `s7asrcom/<n>` ve ES_LOC/N klasörleriyle aynı numaralama); CFC chart + block instance burada beklenir | düşük |
| `ES_LOC/<n>/ENV/DOTS*.DAT` | aynı | 25 KB (IDX 33 KB) | program-yerel ortam | düşük |
| `s7extref/s7pltref.xml`, `s7envref.xml`, `s7proxy.xml`, `s7stub.xml` | XML (muhtemelen) | 229 - 1.100 B | "plt" = plant referansı; çok küçük = muhtemelen yalnız plant / multiproject kimliği, ağaç değil | düşük |
| `S7PPLOMX/layout` | ? | 130 - 134 B (sabit) | "PPL" = plant olabilir, ama sabit boyut = ayar dosyası | çok düşük |
| `XDBs/pcst_<n>.xdb` | ? | 190 B - 2,5 KB | OS projelerinde ve ES'te var; adı "pcst" (PC station?), PH ile bağı görülmedi | çok düşük |
| `ES_LOC/<n>/GEN/LOADPROT.LOG`, `LOADREFS.LOG`, `S7MODLOG.OUT`, `GS7PROT.OUT` | düz metin log | 0,5 MB'a kadar | Compile / load logları chart yollarını yazabilir (içerik görülmedi) | çok düşük |
| `ES_LOC/<n>/GEN/FB<nnn>.XML`, `FC<nnn>.XML` (yalnız P2'de 107 + 39 adet) | XML | ? | CFC'nin ürettiği block'lar; PH yolu içerebilir mi bilinmiyor | çok düşük |

Manifest kanıtı: yukarıdaki dosyaların hepsi 7 paketin `_pcs7_manifest.csv`'sinde **`included=0`** (ES_LOC içinden yalnız
`GEN/SCLERR.TXT` paketlenmiş). Yani `needed()` bu yolları hiç seçmiyor (`.dbf` / `.dbt` / belirli `.txt` dışındakiler elenir).
`ekic.zip` (eski proje) `AMOBJS/<n>/*.TXT|XLS|MDB` içeriyor: bunlar kullanıcının projeye eklediği dokümanlar, PH değil.

## 2. Elenen adaylar (okundu, PH DEĞİL)

| Dosya | Okunan şema / tip | Ne olduğu |
|---|---|---|
| `hOmSave7/*/HOBJECT1.DBF` (tüm 7 paket, ~40 alt klasör) | alanlar `ID, OBJTYP, UNITID, UNITTYP, NAME(80), EXTOBJT, CEXTTYPE, LASTID, RSLOCK, USLOCK, UXLOCK, DPSUBSN, SUBSTATN, MODULN, SUBMODN, OBJLEVEL(0-5), CREATE, MODIFIED`. OBJTYP kümesi: yalnız donanım / NetPro / PC station (1314826, 1316109, 1316642, 1316225, 1315xxx, 2364975-78 PN-IO, 2367537/39/90 WinCC-PC, 17895435/37/38/47 PC uygulamaları ...) | Hardware, NetPro, PC station. Plant / Unit / Chart / Hierarchy folder OBJTYP'si **yok**. `s7hpnomx` (OBJLEVEL 1-3, 4 tip, 13'er adet) = PN-IO IM153-4 modül ağacı, hiyerarşi değil |
| `hOmSave7/*/HRELATI1.DBF` | `SOBJID, SOBJTYP, RELID, TOBJID, TOBJTYP, TUNITID, TUNITTYP` | HW içi ilişkiler (RELID 16 CPU→program, 1315831/1315888/1315889 PN-IO, 64 ...). PH ilişkisi yok |
| `hOmSave7/*/HATTRIB1.DBF` | `IDA, ATTRIID, ATTFORMAT, LONGVALUE, STRINGVAL(250), CATNAME` | HW nitelikleri; yol benzeri string tek yerde `s7hstatx` ATTRIID 111053 (`.\<x>\<y>.<ext>` = GSD / dosya yolu) ve `s7hdpssx` 110955 (GSD adı). PH yolu yok |
| `hrs/GNRESOFF.DBF`, `S7RESOFF.DBF`, `S7RESONL.DBF` | `ID, NAME(24), HWTYPE, INTVERSION, RSRVD*` | HWTYPE = 'Module' / 'Baugruppe' (donanım kaynakları) ; S7RESOFF = S7 program listesi (blockmap'te kullanılıyor) |
| `s7asrcom/<n>/S7CONTAI.DBF`, `S7LINKS.DBF`, `S7CNTREF.DBF` | `ID, TYPE, NAME(24), FILENAME(12) ...`; TYPE 1122310 (SCL/AWL kaynak, FILENAME `*.SCL`), 1122309, 1122312 | Source (SCL / AWL) konteyneri ("Sources"); chart / PH değil. NAME 24 karakter sınırlı = PH adı için de uygun değil |
| `sdb/<ID>/list|link/*.DBF`, `sdb/*.DBF` | numaralı klasörler (P3'te 60+) | Daha önce HW / sistem veri blokları (SDB); PH çıkarılmadı (DBF'ler küçük, okunan HOBJECT eşi yok) |
| `meldeom/MELDOM.DBF` | `OBJTYPE, OBJID, PAROI, PARTYPE, NAME(255), STRUTYPE, ANR, ATYPE, DISPGROUP, PRIOR, PARTYPN('FB65'), PAR2TYPN ...`; OBJTYPE 17960961 (FB-tipi mesaj nesnesi) / 17960962 (mesaj, PAROI = üst) | Mesaj (alarm) nesneleri: NAME'de `\` veya `/` yok (kontrol edildi: 0 / 6256 kayıt). Hiyerarşi yolu taşımıyor. PO sayımı için zaten kullanılıyor |
| `YDBs/<n>/SYMLIST.DBF` `_SKZ` | sembol adları | Bazı sembollerde `0xFD` byte'ı (`ý`): sembol ayracı DEĞİL, Türkçe karakter (cp857 `ı`) latin1 olarak okunuyor. Hiyerarşi yolu yok |
| `pgs/S7GS.DBF` | `AUTNAME, HID, LID, CUSTOMER, OPERATOR, NAME1..3, DOCTYPE ...` (1 kayıt, "Global labeling field") | Doküman etiket alanı, PH değil |
| `XUTILS/BS*.DBF, CT*.DBF` | `ID, NAME(40), VERSION, LASTID` | Cross-ref / call tree meta (zaten `parsers.xutils`) |
| `ombstx/offline/<id>/SUBBLK.DBF` | block kayıtları | Chart bilgisi yok (CFC chart'ın üretilmiş FC / DB / FB'si `ES_MAP` author'lu olarak görünür, hiyerarşi yolu yok) |
| WinCC OS (`wincproj/*`) | GraCS / PRT / WScripts | OS PDL adları genel (`Axx.pdl`, `A_A.pdl` kalıpları); OS compile'ın hiyerarşi → picture eşlemesi dosya adından güvenle çıkmıyor (ÇIKARIM; ayrı doğrulama gerekir) |

Gerçek `DBF` şemaları yukarıda alan adı + tip kodu düzeyinde; örnek satır değeri müşteri verisi içerdiğinden yazılmadı.

## 3. Okuma yöntemi

### 3.1 Bugün mümkün olan (ama PH'nin kendisi değil)
`hOmSave7` + `blockmap` zinciri PH değil HW ağacını verir (bkz. `pcs7_analyzer/blockmap.py`). Chart / block-instance sayısı için
dolaylı ölçüler zaten var ve paketten okunabiliyor:

```python
# block-instance sayısı (PH'den bağımsız): SUBBLK SSBPART instance DB'leri -> subblk.parse_subblk
# mesaj sayısı: meldeom/MELDOM.DBF OBJTYPE 17960962 (alarm), 17960961 (FB tipi nesne)
# AS RT PO: po_count.as_po_meldom
```

PH altındaki chart sayısı bu verilerle **verilemez** (hiyerarşi ↔ instance bağı yok).

### 3.2 PH için gereken (henüz YAPILAMAZ; ham dosya şart)
1. Önce şema keşfi, paket yeniden alınmadan yazılamaz. Adım adım:
   - `AMOBJS/AMDBase.db`: ilk 16 byte + `strings` çıktısı ile motoru doğrula (SQL Anywhere ise tablo parse'ı stdlib ile
     güvenilir değil; ASA sayfa formatı tam belgesiz). Hedef: sadece string çıkarma (PH klasör adları düz metin olabilir).
   - `ES_GLOB/*/ENV/DOTS0x.DAT`: küçük (≤ 25 KB). `strings`: ASCII/UTF-16 çalışma + kayıt başlığı deseni (sabit boyutlu 512 / 1024 B blok?).
     Taslak keşif:

```python
import re, sys
data = open(path, "rb").read()                       # ≤ 25 KB
for m in re.finditer(rb"[ -~]{3,}", data): print(m.start(), m.group().decode("latin1"))
# UTF-16 için: rb"(?:[ -~]\x00){3,}"
```
   - Aynı dosyanın iki farklı PH'li projede farkı (boyut ↔ klasör sayısı) ile kayıt yapısı çözülür.
2. Çözülürse çıktı: `PhNode(id, parent_id, level, name, kind=plant|unit|area|chart|cmt)` listesi + chart başına block sayısı
   (DOTS UNIT içinden). `ES_LOC/<n>/UNIT/DOTS*.DAT` 70 MB'a kadar: streaming gerekir.

## 4. Pakette neden yok, ne yapılmalı (collect)

`pcs7_analyzer/collect.py` `needed(rel, size)` şu an `AMOBJS`, `ES_GLOB`, `ES_LOC` (SCLERR.TXT hariç), `s7extref`, `XDBs`,
`S7PPLOMX` içeriklerini seçmiyor (`return False`). PH okuyucusu yazılmadan önce **keşif için** (okuyucu yok, yalnız toplama)
önerilen ek kurallar (hepsi küçük; tavan boyutla):

| Kural | Boyut tavanı | Gerekçe |
|---|---|---|
| `s7extref/*.xml`, `S7PPLOMX/layout` | ≤ 16 KB | plant referansı / layout, toplam <10 KB |
| `ES_GLOB/*/ENV/DOTS*.DAT|.IDX|.PRO|.USR`, `ES_GLOB/ES.PRO` | ≤ 256 KB | PH'nin proje-geneli deposu adayı |
| `ES_LOC/*/ENV/DOTS*.DAT|.IDX|.PRO|.USR` | ≤ 256 KB | program-yerel ortam |
| `AMOBJS/AMDBase.dbn` | ≤ 1 KB | veritabanı kimliği (44 B) |
| `AMOBJS/AMDBase.db` | ≤ 64 MB (yalnız keşif paketi, `--collect --probe` gibi isteğe bağlı) | en olası PH deposu ama büyük; ÇIKARIM |
| `XDBs/*.xdb` | ≤ 8 KB | OS / ES xdb; içerik bilinmiyor |
| `ES_LOC/*/GEN/*.LOG|.OUT|.INI` | ≤ 1 MB | metin; chart yolu içerebilir (düşük ihtimal) |
| `ES_LOC/*/UNIT/DOTS*.DAT` | **alma** (68 MB+, toplam 100+ MB) | önce küçük dosyalardan şema çıkar |

Not: `needed()` değişirse `_pcs7_manifest.csv` ve `tests/test_collect.py` birlikte güncellenmeli (CLAUDE.md "Paketle").
Bu görevde `collect.py`'ye dokunulmadı.

## 5. Açık riskler / sonraki adım

- Kullanıcıdan (mühendis) **tek bir küçük PH'li projeden** `AMOBJS/AMDBase.db` + `ES_GLOB/**/ENV/DOTS*` + `s7extref/*.xml`
  dosyalarının (sadece bunların) örneği istenmeli; PH'nin hangisinde durduğu ancak böyle teyit edilir. Alternatif:
  `yapi_tanisi.txt` benzeri `probes.ph_probe` (dosya adı + boyut + ilk 64 byte hex + `strings` sayısı; müşteri adı maskeli).
- PH adları, sembol / mesaj adlarıyla çapraz kontrol edilebilir (ör. OS'e giden hiyerarşi adı WinCC tag grubu / alarm
  `ALG_Alarm` area alanında da görünür); bu **ikinci yol**: OS tarafında `Configuration Studio export` (`wincc_export`,
  `ALG_Alarm`) ve `.mdf` `MSMsgs` tablosu. Teyit edilmedi; PH'nin OS karşılığı olarak denenebilir (güven: düşük).
- OS'e bağlı PDL / tag grupları PH klasörleriyle aynı adı taşıyorsa PH'nin yaklaşık düzey sayısı çıkarılabilir, ama chart sayısı değil.
- Teklif / analiz tarafında "plant hierarchy ölçütü" (`analyze.py` proje sınıfı) bu araştırmaya göre **bugün veri yok** durumunda kalmalı
  ("okunamadı: teyit edilecek"), tahmin üretilmemeli.
