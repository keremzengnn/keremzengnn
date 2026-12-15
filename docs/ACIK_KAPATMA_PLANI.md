# Boşluk kapatma planı (2026-12-14)

Kaynak: `docs/gap_ph_findings.md`, `docs/gap_cfc_findings.md`, `docs/gap_hw_findings.md` (araştırma ajanları, yalnız şema, müşteri verisi yok).
Çıkarımların hepsi **dahili** modeldir; kullanıcı çıktısına belirsizlik dili girmez.

## Durum özeti
| Boşluk | Sonuç | Kapatılabilir mi |
|---|---|---|
| HW ağacı (rack/slot/modül/MLFB/FW) | `hwtree.py` zaten okuyor, .cfg ile doğrulanmış (CLAUDE.md'deki "çözülmedi" notu eski) | Kapalı; dokümanı düzelt |
| CPU belleği | DBF'lerde yok; mevcut yöntem (SUBBLK MC5LEN) doğru | Hayır; kaynaklı `data/cpu_memory.csv` isteğe bağlı |
| CPU parametreleri (HW_CPU_PROPS) | Kısmen (cycle monitoring, local data); clock / OB85 / OB1 PIP eşlenmedi | Kullanıcıdan .cfg + backup çifti gelince |
| Chart içeriği (CFC/SFC) | DOTS ikili depo (80 MB–1,9 GB), formatı açık değil, pakete girmiyor | Hayır (S5 önerilmez) |
| Chart düzeyi sayılar | SUBBLK ES_MAP kayıtlarından (GROUP / ACTION / TRANS / CHAIN_DB) çıkıyor | Evet (S1) |
| IM_DRV chart yerleşimi | `@SYSTEM` family yerleşimi göstermiyor | Kısmen: instance'a bağla, yerleşim teyit (S2) |
| Plant Hierarchy | İlgili dosyalar (`AMDBase.db`, `ES_GLOB` DOTS, `s7extref`) pakete girmiyor | Keşif dosyaları collect'e + PH'li örnek gelince |

## Uygulama paketleri (dosya sahipliği ayrı)
| Paket | Sahip olduğu dosyalar | İçerik |
|---|---|---|
| S1 | `parsers/subblk.py`, `inventory.py`, yeni test | CFC/SFC sayaçları: runtime group, ACTION/TRANS, CHAIN_DB, SFC type. Kullanıcıya "chart sayısı" değil "runtime group" |
| S2 | `checks.py` (yalnız `im_drv`), yeni test | IM_DRV bulgusu block adı yerine instance'a bağlı; FB var instance 0 ise bulgu yok |
| S3 | `probes.py`, yeni test | `chart_probe` (DOTS ilk 32 bayt hex, GEN log kalıp sayıları, ad yok); `ATTRIIDY` hatası düzelt; maskeli `cpu_param_probe` (111142 yalnız uzunluk + ilk 2 bayt, ham yazılmaz) |
| P-B | `blockmap.py`, `data/hw_codes.json`, yeni test | Station→CPU ikinci yol (RELID 1315838), station sürüm memo'su 111853 (confirmed=false) |
| C1 | `collect.py`, `tests/test_collect.py` | PH keşif dosyaları (`s7extref/*.xml`, `S7PPLOMX/layout`, `ES_GLOB/**/ENV/DOTS*` ≤256 KB, `AMDBase.dbn`, `XDBs/*.xdb`, GEN logları ≤1 MB). `AMObjs/AMDBase.db` ≤64 MB ve `LOADREFS.LOG` / `LOADPROT.LOG` ≤16 MB her pakete girer (ham; PH / chart adları = tesis verisi). DOTS büyük dosyalar alınmaz |
| D1 | `CLAUDE.md`, `docs/HANDOFF.md` | "hOmSave7 rack/slot çözülmedi" notu güncelle, boşluk tablosu |

**Durum (2026-12-15):** mock müşteri turu `cd0b2ae`; S1, S2, S3, P-B, C1, D1 `9cb8baa`; Paketle AMDBase.db / LOADREFS `1786048`. Kalan: PH okuyucusu, LOADREFS ayrıştırıcısı, CPU parametre eşlemesi (hepsi kullanıcı verisi bekliyor, bkz. ACIK_ISLER "Güncel açık işler"). Not: `gap_*.md` dosyalarında paket adları P1…P7 ile maskeli.

Sıra (tarihsel, tamamlandı): mock müşteri ajanı biter ve doğrulanır → S1, S2, S3, P-B, C1 paralel → reviewer → commit.
Mock ajan analyze / checks / collect / pricing / report dosyalarını değiştiriyor: çakışma olmasın diye başlatma onun bitişine bağlı.

## Kullanıcıdan beklenenler
- Bir projenin okunabilir HW Config export'u (parametreler + varsayılan) ve aynı backup: CPU parametre eşlemesi. Daha iyisi: tek parametre değişmiş önce/sonra iki kopya.
- Plant Hierarchy'li bir projeden C1 ile yeniden paketlenmiş küçük keşif dosyaları (veya `yapi_tanisi.txt` içindeki yeni probe çıktısı).
- Installed Software ve ALM lisans export'ları (yarın).

## Yapılmayacaklar
- DOTS tersine çözme (2–4 hafta, sonuç belirsiz).
- GROUP FC MC7 kodundan interconnection grafiği (chart / pin adı yine çıkmaz).
- Kaynaksız CPU bellek satırı / halef satırı uydurmak.
