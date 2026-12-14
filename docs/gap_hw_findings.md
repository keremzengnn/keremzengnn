# hOmSave7 HW ağacı / CPU bellek / CPU properties: araştırma bulguları (2026-12-14)

Kapsam: yalnız araştırma, kod değişmedi. Veri: 7 gerçek backup paketi (P1…P7, adlar maskeli; P7 = 2 GB paketten yalnız
`hOmSave7/**` + `Global/S7hMetaData.umf`). Toplam 21 CPU nesnesi (410-5H, 417-5H, 417-4H, 416-2, 414-3, 414-4H, 315-2 PN/DP).
Hiçbir pakette HW Config export (.cfg) yok: aşağıdaki anlamlandırmalar için **referans (ground truth) yok**.
Bu dosyada müşteri adı / station adı / GUID / ID yok; yalnız alan adı, tip kodu, sayı ve parametre byte'ları.

## Özet

| Hedef | Durum | Güven |
|---|---|---|
| (1) station > rack > slot > modül + MLFB/FW | **Zaten çözülü**: `parsers/hwtree.py` (HOBJECT1 OBJLEVEL/SUBSTATN/MODULN/SUBMODN + HRELATI RELID + `S7hMetaData.umf` ObjType→MLFB/FW), `.cfg` ile satır satır doğrulanmış (`data/hw_codes.json`). DP adresi S7Netze'den (`netze.py`). CLAUDE.md / HANDOFF'taki "hOmSave7 rack/slot/adres çözülmedi" ifadesi **eski**; açık kalan yalnız PROFINET IO system kodu (1316787, confirmed=false) ve PN cihaz no. | KANIT (merkezi + DP) |
| (2) CPU load / work memory | **DBF'lerde yok.** 41x-5H'de work memory HW Config parametresi değil, MLFB'ye bağlı sabit; load memory = takılı kart (projede tutulmaz). | ÇIKARIM (güçlü) |
| (3) HW_CPU_PROPS | Kısmen: CPU nesnesinin HATTRME1 memo'larında parametre blokları var; scan cycle monitoring time, iletişim yükü %, toplam local data adayları bulundu. Clock sync / OB85 / OB1 PIP **eşlenemedi**. | ÇIKARIM (referanssız) |

## Şema (7 pakette aynı)

```
HOBJECT1  ID N11, OBJTYP N11, UNITID, UNITTYP, NAME C80, EXTOBJT, CEXTTYPE C250, LASTID, RSLOCK, USLOCK, UXLOCK,
          DPSUBSN, SUBSTATN, MODULN, SUBMODN, OBJLEVEL, CREATE C10, MODIFIED C10
HRELATI1  SOBJID, SOBJTYP, RELID, TOBJID, TOBJTYP, TUNITID, TUNITTYP
HATTRIB1  IDA, ATTRIID, ATTFORMAT, LONGVALUE, STRINGVAL C250, CATNAME C20
HATTRME1  IDM, ATTRIIDM, ATTFORMATM (=4), MEMOARRAYM (M; ham byte)
HATTARY1  IDY, VERSION, COUNT, LISTLEN, MEMOAARRAY (M)      <- ATTRIIDY alanı YOK
HADDRES3  IDBUS, ADDRTYP, ADRVERSION, LISTCOUNT, LISTLEN, LISTNAME, MEMOARRAYA (yalnız s7hstatx)
HLASTID2  LASTID, VERSION, DELETECNT, CREATECNT, N1..N3
```
- HATTRIB1'de CPU için anlamlı long/string değer yok: 4098 = katalog anahtarı ("CPU"), 111852 / 111974 = GUID,
  4101/4102/111473/112395 boş; 112248..112251 = 'OB61'..'OB64' (yalnız 315-2 / 414-3; isochronous OB adı).
  `LONGVALUE` CPU kayıtlarında hep boş: parametreler memo'da.
- **Prob hatası (düzeltilmeli):** `probes.py` HATTARY1 için `ATTRIIDY` alanını arıyor (satır ~720 ve ~774); gerçek şemada bu alan
  yok, histogram hep boş çıkar. Doğru anahtar `IDY` + memo içindeki girişler (aşağıda).

## (2) CPU bellek

- CPU nesnelerindeki (OBJLEVEL 2, katalogda MLFB 6ES7 41x/31x) tüm HATTRIB / HATTRME / HATTARY kayıtları dökümlendi:
  MB cinsinden load / work memory değerine benzeyen alan yok. Aynı MLFB'li CPU'larda (farklı projeler) memo'lar birebir aynı;
  bellek projeye göre değişen bir ayar olsaydı farklılık beklenirdi.
- `.s7h` (78 dosya) içinde CPU memo baytları (ör. `0B B8 09 60 00 40`) aranmadı-bulundu: hiçbirinde yok; `.s7h` bu parametreleri
  aynı biçimde tutmuyor.
- Sonuç: `AS_MIN_PO_MEMORY` için bellek backup'tan **okunamaz**; mevcut yaklaşım (offline program boyutu: SUBBLK MC5LEN kod/veri
  toplamı, `checks.as_min_po_memory`) doğru yön. FAQ 38855207 tablosunun "code / data MB" girdisi zaten kullanılan program
  boyutu olarak yorumlanabilir (ÇIKARIM; FAQ metniyle teyit edilmeli).
- Opsiyonel (kaynaklı veri gerekir): MLFB → nominal work memory tablosu (`data/cpu_memory.csv`, kaynak sütunu zorunlu,
  Siemens teknik veri / Released listesi açıklaması). Satır uydurulmaz; kaynak yoksa eklenmez.
- 410-5H: bellek / PO System Expansion Card'a bağlı; aynı MLFB'li 410-5H'lerde (3 proje, farklı FW) memo'lar aynı -> SEC
  bilgisi HW projesinde görünmüyor (ÇIKARIM).

## (3) CPU properties adayları (HATTRME1, CPU nesnesi, big-endian)

| ATTRIIDM | Uzunluk | Gözlem | Aday anlam (ÇIKARIM) |
|---|---|---|---|
| 110717 | 18 (bir 417-4H'de 28) | `0A 02 <b2> 21 <u16> 00 00 00 00 1C 03 <b12> <b13> 01 01 00 00` | b2 = cycle load from communication % (0x14=20 çoğunlukta, bir CPU'da 0x28=40); u16 = **scan cycle monitoring time ms** (400/H: 0x1770 = 6000, 315-2: 0x0096 = 150; ikisi de fabrika varsayılanı); b12 = diagnostic buffer giriş sayısı? (0x78=120 41x-5H/410, 0x40 / 0x20 / 0x10 eski CPU'larda) |
| 111139 | 31 | `16 13` + `<u32> <u16> <u16> 00 00 <u16> <u16> 00 40 <u16> …` | u32 = **toplam local data byte** (410-5H 65536, 417-5H 32768, 416-2 22000, 414 16384, 315 7168); u16,u16 = process image input / output boyutu (410: 16384/16384, 417-5H: 3072/3072, 414: 768); sonraki u16'lar MLFB'ye göre değişiyor (3000/3200, 1200/1800/2400/10000, 100..1000): iletişim kaynakları / diagnostic buffer / max. iletişim işi adayları |
| 111217 | 21 | byte0 = 01; byte8-9 CPU'ya göre 00 00 / 00 04 / 00 06 / A0 05 / 80 00; H çiftinde rack 0 ≠ rack 1 | clock / time-of-day sync adayı (zayıf) |
| 110981 / 110983 / 110977 / 110979 | 45 / 10 | CPU'da hep aynı; modüllerde değişken (ilk byte bayrak/adres) | I/O adres kayıtları (modüllerde); CPU'da anlamsız sabit |
| 111264 | 20 | her CPU'da aynı (`… 33 …`) | bilinmiyor |
| 111142 | 21 | yalnız 2 CPU; `0C 0F 00 <seviye> <8+ byte>` | **protection level + şifrelenmiş password** olabilir: hiçbir çıktıya / prob'a ham yazılmamalı |
| 114466 | 41 | yalnız 1 CPU; LE u32 dizisi | bilinmiyor |

HATTARY1 (CPU): `VERSION 2, COUNT 24..27, LISTLEN 12`; memo = 4 byte başlık + COUNT × 12 byte giriş:
`<attr id u32 LE> <format u32 LE> <değer u32 LE>` (ör. attr 110595 = 0x28, 110648 = 7/10). Yani **attribute-in-array**;
attr id'lerin anlamı backup'ta tanımlı değil (STEP 7 kurulumundaki HW katalog/HSP'de). Local data (priority class bazında),
OB85 ve PIP buradaki küçük tam sayılar arasında olabilir; referanssız eşlenemez.

- OB1 PIP: process image partition ataması CPU'da değil I/O modülünde (modül nesnesinin memo'larında, 110977/110979 adayları)
  olmalı; bu turda eşlenemedi.
- Station memo 111853 (s7hstatx, OBJLEVEL 5): ASCII `"<STEP7 sürümü>_<x.y.z.w>|…"` listesi, ör. `5.5.4.5_6.1.0.1|5.5.4.7_…`
  = cfg'deki `USED_S7_VERSIONS` karşılığı (ÇIKARIM, güçlü). **.cfg olmadan station bazında STEP 7 sürüm kaynağı**;
  PCS 7 sürüm tespitine (`pcs7_family_source`) yeni kaynak olarak eklenebilir (kod henüz okumuyor).

## Okuma yöntemi taslağı (uygulanırsa)

1. CPU nesnesi: hwtree'deki gibi (OBJTYP, ID) + `S7hMetaData.umf` → MLFB `6ES7 41x/31x`, OBJLEVEL 2.
2. Aynı klasörün HATTRME1'i `IDM == CPU ID` ile; memo ham byte (`subblk.RawMemoFile` benzeri, decode yok); dBASE III/IV memo
   ayrımı subblk'teki kuralla.
3. Ayrıştırma yalnız başlık eşleşirse: 110717 `0A 02` ve uzunluk ≥ 18; 111139 `16 13` ve uzunluk ≥ 20. Aksi halde `_unk()`.
4. Çıktı alanları `CpuParams(cycle_monitor_ms, comm_load_pct, local_data_total, pii_bytes, piq_bytes, source, confidence='low')`;
   kullanıcıya bulgu olarak değil, HW_CPU_PROPS teyit maddesine "backup'ta: …" bilgi olarak (Belirsizlik dili kuralı).
5. `confidence='high'` yalnız `.cfg` (readable, parametreli export) ile en az bir projede alan alan eşleştikten sonra;
   `data/hw_codes.json`'a `cpu_param_memos` bölümü (`confirmed`, `evidence`) eklenir.
6. 111853 için: station nesnesi (s7hstatx) memo'su → `|` ile böl, `\d+\.\d+\.\d+\.\d+_` önekini al; `blockmap`/version kaynağı.
7. `collect.needed`: HATTRME1.DBF/.DBT ve HATTARY1.DBF/.DBT pakete girmeli (şu an girip girmediği kontrol edilmeli).

## Kullanıcıdan istenecek (teyit için)

En değerli tek girdi: **bir projeden CPU parametreli HW Config export'u** (HW Config → Station → Export, "Readable", "with default
values" / parametreler dahil) + aynı projenin backup'ı. Readable export'ta CPU parametreleri adlarıyla yazar (scan cycle monitoring
time, local data, process image, diagnostic buffer, clock sync, OB85) → memo byte'ları alan alan eşlenir. Ek olarak (varsa):
bir CPU'da tek parametre değiştirilip (ör. clock memory byte, OB85 seçimi) önce/sonra hOmSave7 kopyası: diff tek alanı gösterir.

## yapi_tanisi.txt için önerilen prob (maskeli)

`probes.cpu_param_probe` (yeni; mevcut `_x_memo` yanına):
- Her CPU nesnesi için satır: `MLFB ilk 12 kar. | FW | OBJLEVEL | rack (SUBSTATN)` (ID / NAME / GUID yok).
- HATTRME1: `ATTRIIDM | uzunluk | ham hex` yalnız izinli liste için: 110717, 111139, 111217, 111264, 110977-110983, 114466.
  **111142 (protection/password adayı) ve tüm ASCII-yazdırılabilir memo'lar yalnız uzunluk + ilk 2 byte.**
- HATTARY1: `VERSION, COUNT, LISTLEN` + girişler `attr id | format | değer` (sayılar; metin yok).
- Station (s7hstatx) 111853: yalnız sürüm deseni `\d+(\.\d+){3}_\d+(\.\d+){3}` eşleşmeleri.
- Gizlilik kuralı mevcut prob turlarıyla aynı (NAME / STRINGVAL / IP yok).

## Dış kaynak karşılaştırması

| Kaynak | Erişim | Karşılaştırma |
|---|---|---|
| enlyze/S7-Project-Explorer `s7p_device_id_info_parser.cpp` (MIT) | WebFetch ile okundu | Aynı dosyalar: `s7hstatx/HOBJECT1+HRELATI1`, `S7HK31AX`/`S7HK41AX` HOBJECT1+HRELATI1, `hrs/S7RESOFF.DBF` + `linkhrs.lnk` (magic `0x00116001` SUBBLK listesi, `0x00113001` symbol listesi). Station tipleri birebir bizimle aynı (1314969 S7-300, 1314970 S7-400, 1315650 S7-400H, 1315651 PC). **RELID 16** (CPU→program) bizimle aynı. Station→CPU için **RELID 1315838** kullanıyor: verimizde s7hstatx HRELATI1'de `SOBJ = station tipi, TOBJTYP = CPU / PC uygulaması OBJTYP` olarak 7 pakette mevcut (ör. 417-5H, 410-5H, WinCC Appl. 17895435). Bizim kod CPU→station için 1314972/1315656 ve yedek 1315839 kullanıyor; **1315838 ikinci bağımsız yol olarak eklenebilir** (station → CPU, H yedek CPU dahil). MLFB eşlemesi, rack/slot, bellek, CPU parametresi okumuyor; HATTRME kullanmıyor. |
| lircy/S7ProjectParser (`CpuMlfb`, `DbfReader`) | README okundu; kaynak 404 / repo bu oturumda erişime kapalı | `PlcDevice{CpuName, CpuMlfb, CpuFirmware, StationName, Slot}` döndürüyor; nasıl bulduğu görülemedi. Rack/slot ve MLFB'de bizim hwtree'den fazlasını sunduğuna dair bilgi yok; bellek / CPU parametresi anılmıyor. |
| cybernextgen/pcs7_hw_parser | README okundu | Girdi yalnız **readable .cfg export**; hOmSave7 okumuyor. Bizim `hwconfig.py` ile aynı alan; CPU parametre satırlarını ayrıştırıyorsa (README'de yazmıyor) yukarıdaki teyit için export formatı referansı olabilir. |
| DotNetSiemensPLCToolBoxLibrary (LGPL) | bu turda bakılmadı | (Önceki tur: DBT memo okuma referansı.) |

Hiçbir dış kaynak CPU load/work memory veya CPU properties'i hOmSave7'den okumuyor: (2) ve (3) için dış teyit yok.

## Önerilen iş paketleri (paralel, dosya çakışmasız)

1. **P-A prob** (sahip: `probes.py`): `ATTRIIDY` hatası + `cpu_param_probe`. Dokunmaz: parsers/, checks.py. Kabul: sentetik
   fixture'da prob satırları var, 111142 ham yazılmıyor, NAME/GUID yok (`test_probes`). 
2. **P-B station→CPU 1315838 + 111853 sürüm** (sahip: `blockmap.py`, `data/hw_codes.json`): confirmed=false ile ekle, sentetik test.
   Dokunmaz: hwtree.py, analyze.py. Kabul: mevcut testler yeşil, yeni kod yalnız eksik bağı doldurur.
3. **P-C CPU param okuyucu** (sahip: yeni `parsers/cpu_params.py` + test): **.cfg referansı gelene kadar beklet**; gelince
   alanları eşle, `checks.hw_cpu_props` yalnız teyit maddesine bilgi ekler.
4. **Dokümantasyon** (sahip: CLAUDE.md / HANDOFF; ana oturum): "hOmSave7 rack/slot çözülmedi" ifadesi güncellenmeli
   (merkezi + DP çözülü; PN no / CPU parametreleri / bellek açık).
