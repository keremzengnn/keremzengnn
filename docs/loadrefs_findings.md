# LOADREFS.LOG / LOADPROT.LOG: biçim ve chart listesi (2026-12-15)

Kaynak: gerçek bir projenin `ES_LOC/<n>/GEN/LOADREFS.LOG` (~1 MB) ve `LOADPROT.LOG` (~125 KB) dosyaları (yerelde, salt-okur
açıldı). Aşağıda yalnız biçim, alan anlamı ve sayı büyüklükleri var; chart / block / proje adı yok. Okuyucu:
`pcs7_analyzer/parsers/loadrefs.py` (`parse_loadrefs`, `parse_loadprot`). Henüz inventory / report'a BAĞLI DEĞİL.
Önceki araştırma: `docs/gap_cfc_findings.md` (S4: GEN logları), `docs/gap_ph_findings.md`.

## Genel
- Düz metin, latin1, CRLF, NUL yok. Okuyucu UTF-16 (BOM'lu / BOM'suz) olasılığını da karşılar; ≤ 16 MB akışla (1 MB parça).
- Log'a her load / compile'da **bölüm eklenir** (append). Gözlenen: LOADREFS 3 bölüm (2 ilk yakın zamanlı, biri ~1,5 yıl sonra),
  LOADPROT 33 bölüm. Bölümler birbirinin tekrarı değil, o zamanki anlık görüntü (snapshot); chart sayısı **son bölümden**
  alınır (`LoadRefs.latest`).

## LOADREFS.LOG biçimi (maskeli: A = harf dizisi, 9 = rakam dizisi)

Bölüm başlığı (boş satırlarla çevrili):
```
 ***** LoadRefs of <A9\A9\A 9-9 A A/A\A\A> on 9/9/9 9:9:9
```
- `<...>` içinde `\` ile ayrılmış **5 parça**: `<proje \ station \ CPU \ S7 program \ Charts>` (donanım / proje yolu; son parça sabit
  `Charts`). Bu yol chart hiyerarşisi (Plant Hierarchy) DEĞİL; `Section.path_parts`.
- Tarih: `MM/DD/YY HH:MM:SS` (ABD sırası gözlendi; ilk alan > 12 ise GG/AA denenir; 2 hane yıl = 20YY). `date_iso` ÇIKARIM.

Referans satırı (bölüm başına binlerce; gözlenen 4,5 bin):
```
<kaynak> [FC9] (A ) -> (A ) -> <hedef> [DB9] (A )                    2 ok (satırların %99'u)
<kaynak>[ [FB9].A_A {9} | A9.A9.9 -> 9 A-A:9 ] (A) -> (---) -> <hedef> [A9] (A)    3 ok (yüzde 0,3)
```
- **Uç nokta** (`Endpoint`): `ad [TİP no] (etiket)`; ad sonunda `(n)` olabilir; uç noktalar sabit genişliğe boşlukla doldurulmuş.
  `TİP` gözlenen: FC, FB, DB, OB. Hedefte `[TİP no]` olmayan uç var (`DB61 (A )`); kaynak da `FBn.DBn.n` gibi köşeli parantezsiz olabilir.
- **Etiket** (`tag`, son parantez): gözlenen `LD` (satırların ~%97'si), `CHG`, `CLM`, `NEW`. Anlamı BELİRSİZ (dil / durum /
  derleme bayrağı olabilir) -> ham saklanır (`Section.tags`).
- **Orta** (`middle`): 2 okta ikinci parça kaynakla aynı etiket (`(A )`); 3 okta `(---)` sabit + bir ara parça (pin / bağlantı
  tarifi `{n}`, `A-A:9`). Anlamı BELİRSİZ -> ham.
- Kaynak tipleri: FC (%99,6; ~13,6 bin) ve OB (54 satır). Hedef tipleri: DB (%81), FB, FC. Satır anlamı (ÇIKARIM): "kaynak
  block, hedef block'a başvuruyor" (call / instance referansı).

## Chart listesi: ne çıkıyor
Chart adı iki yerden türetilir (ÇIKARIM, `confidence: low`; kodda `chart_of_source` / `chart_of_target`):

1. Kaynak FC adı: sondaki `(n)` atılır (CFC runtime group / grup numarası; ayrı chart mı bilinmiyor). Gözlenen: ~225 farklı
   kaynak adı -> ~154 `(n)`'siz ad; bölümler arasında aynı.
2. Hedef DB adı `chart.block` kalıbı: `.` öncesi chart, tamamı block instance'ı (CFC instance DB sembolü). Gözlenen: bir
   bölümde ~3,3 bin DB hedef satırı -> ~1,2 bin farklı `chart.block` instance, 44 farklı chart öneki; bunların 38'i (1.
   yoldan gelen 58 kullanıcı chart'ı içinde) örtüşüyor, 6'sı yalnız hedeflerde.

Birleşim (son bölüm): **58 kullanıcı chart'ı + 101 '@' sistem chart'ı** (bu proje; sayı gerçek proje özeti, ad yok).
`'@'` ile başlayanlar ayrı sayılır (`ChartInfo.system`); gözlenen `@`'lilerin çoğu OB task FC adları (`@OB1_@(2)_(1)` biçimi,
yüzlerce satır) ve `@(n).` önekli sistem instance'ları. `ChartInfo`: `source_lines`, `instance_refs`, `instances`,
`fc_numbers`, `target_kinds`.

## Çıkarılamayanlar / belirsizlikler
- **Hiyerarşi yolu YOK:** chart adlarında `\` / `/` yok; başlık yolu proje / donanım yolu. Plant Hierarchy bu log'dan çıkmaz.
- **"Chart" = gerçek CFC / SFC chart'ı mı?** Kesin değil: kaynak FC adı chart adı ya da runtime group adı olabilir; `(n)`
  anlamı bilinmiyor. SUBBLK `GROUP` FC sayısı (yüzler - binler) bu log'un chart sayısından (onlarca) çok büyük, yani log
  CFC'nin tüm runtime group'larını değil, referans izlenen kısmını listeliyor olabilir (ÇIKARIM; son compile'a göre).
  Bu yüzden sayı "chart adayı" olarak, SUBBLK sayılarının yerine değil yanında verilmeli.
- SFC chart'ı ile CFC chart'ı ayrımı yok (SFC `ACTION` / `TRANS` FC adları gözlemlenmedi / ayrıştırılmadı).
- `tag`, `middle` alanlarının anlamı, 3 oklu satırların tam sözdizimi.
- Tarih sırası (ay / gün) ve saat dilimi; log'ta saat dilimi yok.
- Bölümler arası fark (silinen / eklenen chart) çıkarılabilir ama yorum yapılmadı.

## LOADPROT.LOG
```
 ***** Protocol Of Loading <yol, 5 parça> on 9/9/9 9:9:9
[9:9:9.9 AM|PM] <block adı> [FC9] (DURUM)
```
- Her yükleme (download) için bir bölüm, altında `[hh:mm:ss.d AM|PM]` zaman damgalı satırlar (gözlenen 2,3 bin satır / 33 bölüm).
- Satır sonundaki `(DURUM)` ham sayılır (`LoadProt.status_counts`): gözlenen `OVERLOAD` (~%76), `LOAD`, `LOAD_MEMORY_ONLY`,
  `LOADED`, `IGN`, `DELETE`, `NOW DONE`, `LOAD LOG.`, `STRUCT DB ELEM`; `ONLINE TS SET (tarih)`. Anlamları BELİRSİZ.
- **Hata / uyarı:** gözlenen log'da `error / fehler / failed / abort / fatal` ve `warning / warnung` geçen satır 0; yani bu log
  hata düzeyi taşımıyor görünüyor (başarısız yükleme başka yerde yazılıyor olabilir). Sayaçlar yine de tutulur (`errors`,
  `warnings`; yalnız anahtar sözcük sayımı).
- Tarih aralığı: ilk / son bölüm başlığı (`first_date`, `last_date`) = "ne zaman en son yükleme yapılmış" bilgisi.

## Sağlamlık
Bozuk / tanımsız satır `other_lines`'a sayılır, çökme yok; dosya yok / okunamıyor -> `error` alanı; ≤ 16 MB üstü
kesilir (`truncated`, son yarım satır atılır). Testler yalnız sentetik log kullanır (`tests/test_loadrefs.py`).

## Bağlama önerisi (istenirse; bu görevde BAĞLANMADI)
- `collect.needed()`: `/es_loc/<n>/gen/loadrefs.log`, `loadprot.log` (≤ 16 MB; CLAUDE.md zaten alıyor) + probe okur.
- `analyze`: station / S7 program başına `chart_summary` (user / system / instance / son load tarihi) -> rapor 'Mevcut mimari' ve
  envanter 'Block klasörleri' notu; "chart adayı" olarak, SUBBLK CFC sayılarının yanında. `ES_LOC/<n>` <-> block klasörü eşlemesi
  bilinmiyor (başlıktaki `S7 program` adı + proje adıyla eşleme denenebilir, ÇIKARIM).
- `unknown.log`'a: `truncated`, `other_lines > 0`, `error`.
- `probes._log_shapes` ile birlikte kullanılır; yeni biçim görülürse buradaki regex'ler güncellenir.
