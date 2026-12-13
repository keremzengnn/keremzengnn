# data/

`released_modules_<versiyon>.csv` — Released Modules List Manual'dan çıkarılan tablo.

| kolon | açıklama |
|---|---|
| mlfb | Sipariş no (boşluklu/boşluksuz fark etmez, eşleştirmede normalize edilir) |
| fw | Listedeki firmware (boş = belirtilmemiş) |
| status | released / discontinued <tarih> vb. (discontinued olan hâlâ destekli olabilir) |
| note | serbest not |

Kurallar:
- Listede olmayan MLFB → **"bulunamadı, teyit edilmeli"**. Asla "uyumlu" denmez.
- Aksesuarlar (ör. H-Sync module 6ES7 960-1AA06) listede yok; yanlışlıkla eklenmemeli.
- CSV manual'dan çıkarıldıktan sonra **elle kontrol edilmeli** (satır sayısı, kaçan tablo sayfaları).

`released_modules_V9.1.csv` — Released Modules V9.1 (A5E50382290-AB) `pdftotext -layout` çıktısından
(`python -m pcs7_analyzer.released_extract --layout <txt> -o ...`). Sadece "V9.1'de vardı, V10.0 SP2'de yok" karşılaştırması
(HW_RELEASED_DROPPED) içindir; analizin ana listesi değildir (dosya adı hedef sürümle eşleşmez). note = bölüm no + başlık,
status hep listed. MLFB'si olmayan tablolar (SIPLUS, network component, partner modülleri) yoktur.

`hw_successors.csv` — Released Modules'ta bulunamayan / V10.0 SP2'de düşen modüllerin halefi (kolonlar: mlfb, successor, kaynak).
**kaynak zorunlu** (doküman / manual bölümü / SIOS kaydı); kaynaksız satır okunmaz. Başlangıçta yalnız başlık: satır UYDURULMAZ.
Halef kaynakları (`mlfb_info.successors`): bu dosya + Released listesinde aynı ürünün (aynı açıklama) başka MLFB varyantı; ikisi de yoksa "halef belirlenemedi".

`min_po_by_memory.csv` — FAQ 38855207 "Minimum PO requirement depending on memory" tablosu (code MB x data MB, 1..16 MB;
256 satır, min_po sayıları dokümandaki gibi). `cpu_family` sütunu tablonun eksen etiketlerinin konumundan alındı
(414-5H: 1-4 MB, 416-5H: 5-15 MB, 417-5H/410-5H: 16 MB; hücrede code ve data bandından büyük olan); metinde açık yazmaz.

`block_changes_<versiyon>.csv` — APL / Basis Library Readme'lerindeki "List of changed blocks" tabloları
(`tools/extract_block_changes.py` ile üretilir). Kolonlar: library, section, name, kind, number, version,
interface_change (yes/no/new), sfc_contact, code_change.

`license_items_V10.0.csv` — teklif aracının ürün tablosu (Katalog ST PCS 7 2024; fiyat / price group sütunu YOK; tek kaynak,
eski full_licenses / teklif_kalemleri dosyalarının yerine). Kolonlar: urun, kategori, tip (tam | upgrade | runtime PO | paket),
from_version, to_version, teslim (online | goods | ASIA | SN ASIA), mlfb, katalog_sayfa (ör. 5/9), kaynak, anahtar (pricing.py
arama anahtarı; boş = yalnız bilgi). `katalog_sayfa` boş satırlar katalogda bulunamayan teklif örneği / eski paketlerdir
(kaynak sütununda yazar; ürün listesine otomatik yazılmayanlar: V6.x / V7.1 upgrade paketleri). MLFB sonek anlamları:
`licenses.DELIVERY`.

`*.dotx` — Word template buraya konabilir (repoya eklenmez).
