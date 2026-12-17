# Installed Software ve ALM export bulguları (yalnız şema / sayı)

Gerçek bir ES export çifti ile doğrulandı. Ürün adı, seri, anahtar yok.

## Installed Software export'u
- Şema: `SIMATIC products` bölüm satırı, `Name, Version, Release, Release number` başlığı, ürün satırı başına 4 hücre (sondaki virgül). Sürüm hücresi `V<ana>.<alt> + SP<n> + Upd<n> / HF<n>`. Satırda `__ad__` süslemesi olabilir (`norm_name` temizler).
- 48 ürün satırı, 48 okundu, 0 atlandı; tek host (`PC-1`), rol ES.
- PCS 7 sürümü yalnız çekirdek paketlerden (`installed_sw_rules.json`: Tools, Tools 64, HSP, EU) okunur; tek değere indi. WinCC sürümü WinCC Runtime / Configuration'dan.
- `analyze._installed_versions` bu veriyi kullanır (STEP 7 / CFC / SFC / WinCC / PCS 7 satırları, `pcs7_family` kaynağı = Installed Software). Bağlama zaten vardı; kaynaksız STEP 7 / WinCC -> PCS 7 eşleme tablosu eklenmedi.
- Düzeltilen sınıflama: `WinCC Advanced Process Control` artık `apc` (WinCC çekirdeği sayılmaz); `OpenPCS 7` -> `openpcs`; F Systems / F Device Integration / F ConfigurationPack -> `f_systems`; `SIMATIC NET ...` -> `net`; PID-Tuner -> `pid_tuner`; `SIMATIC IL ...` (4 paket) -> `industry_library` (daha önce faceplate / other). Rol tespiti yalnız WinCC çekirdek ürünüyle OS der (OPC / Smart Tools tek başına OS yapmaz).

## ALM License keys export'u
- Şema: `;` ayraçlı, 11 sütun: Status, Family, Product, Version, Number of license keys, License key, License number, Standard license type, License type, Validity, Article No. Anahtar / seri sütunları okunmaz.
- 31 satır. Status: çoğu `Unknown`, 1 `License key in use`, 1 `License key corrupt`. Standard license type hepsi `Floating`; License type `Unlimited` veya `Countable objects` (PO). Validity: `Unlimited` veya `<adet> (<adet>)`. Version `-` PO satırında.
- `Unknown` durumu lisansın geçersiz olduğu anlamına gelmez; export geçerliliği doğrulamaz (Teyit edilecek noktalar). `corrupt` satır sayılmaz ve Teyit maddesine girer. Test / trial satırı sayılmaz.
- Önceden 24 satır "eşlenemedi" uyarısı veriyordu; bilinen ürün aileleri (STEP 7, CFC, SFC, Safety Matrix, S7-PM, PLCSIM, PID-Tuner, IEA, F Systems, WinCC APC, VXM) artık ayrı kalem olmayan kurulu lisans olarak listelenir (`alm_keys.other_rows`), uyarı yok.
- PO karşılaştırması: kurulu >= gereken ise kapasite fazlası (fark / çelişki maddesi yok, satırda "kurulu lisans gerekeni karşılıyor"); kurulu < gereken ise "yetersiz olabilir" Teyit maddesi.
- Lisans upgrade başlangıcı (`licenses.licensed_family`): ALM çekirdek lisanslarının (ES / OS) en düşük sürümü; yoksa proje / kurulu PCS 7 sürümü. Proje migration yolundan bağımsız.
