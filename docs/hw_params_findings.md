# hOmSave7 / S7Netze: DP baud, CPU parametreleri, PN IO system (2026-12-16)

Kapsam: yalnız attribute ID / sütun / ofset / kodlama şeması. Müşteri adı, station / cihaz adı, MLFB listesi, IP, GUID yok.
Veri: 4 gerçek backup paketi (tam `hOmSave7/**`, `S7Netze/*`, `Global/S7hMetaData.umf`); toplam 16 merkezi CPU (410-5H, 417-5H,
414-5H), 124 adresli DP slave head, 252 PN head. **Hiçbir pakette HW Config export (.cfg) yok:** bu dosyadaki her çözüm iç tutarlılık
(fabrika varsayılanları, iki bağımsız kayıt) ile desteklenir, referansla doğrulanmadı. Kodda hepsi `confidence = low`; hiçbir rapor /
check / envanter çıktısına bağlanmadı (karar 12-06: DP adresi çıktıdan kaldırıldı, geri dönmüyor).

## Özet

| Alan | Durum | Konum |
|---|---|---|
| DP slave adresi (TS_ADR) | Önceden çözülü (207/207, .cfg ile). Değişmedi. | `netze.hw_addresses`, `HwNode.address` (çıktıya bağlı değil) |
| DP master system no | Önceden çözülü: `DPSUBSN - 21` (.cfg ile) | `HwNode.dp_system` |
| PROFIBUS / MPI baud | **Çözüldü (low)**: S7Netze `Baudrate` attribute kodu | `NetSubnet.baud_*`, `HwNode.dp_baud / dp_subnet / dp_baud_conf` |
| CPU: scan cycle monitoring, comm load, diag buffer | **Çözüldü (low)**: memo 110717 TLV | `HwNode.cpu_params` (`CpuParams`) |
| CPU: cyclic interrupt (OB30..38) öncelik / aralık / faz | **Çözüldü (low)** | `CpuParams.cyclic_ob` |
| CPU: local data (toplam, öncelik sınıfı başına) | **Çözüldü (low)**: 111139 + 110717 tag 4 | `CpuParams.local_data_total / local_data_kb` |
| CPU: process image boyutu (PII / PIQ) | **Çözüldü (low)**: 111139 | `CpuParams.pii_bytes / piq_bytes` |
| CPU: OB1 PIP (process image partition) | Çözülemedi (aşağıda) | - |
| CPU: clock / time-of-day sync, OB85 | Çözülemedi (aşağıda) | - |
| CPU: work memory (MB) | Backup'ta yok (aşağıda) | - |
| PN IO system no | **Çözüldü**: `DPSUBSN + 46` (cfg IOSUBSYSTEM 100 / 101 ile görüldü) | `HwNode.pn_io_system` |
| PN device no | **Aday (low)**: `SUBSTATN` = memo 111396 u32 | `HwNode.pn_device_no` |
| PN head <-> NetPro Ethernet node | **Doğrulandı (bağımsız kanıt)**: 252 / 252 | `HwNode.pn_net_linked` |
| IO system kodu 1316787 `confirmed` | `true` (kullanıcı kararı 2026-12-17; hw_view PN yolu açık) | `data/hw_codes.json` |

## 0. HW Config .cfg doğrulaması (2026-12-17; 1 H station, CPU 417-4H V4.0, STEP 7 V5.7 export)

Tek örnek; yalnız şema / sayı. Station eşleşmesi: CPU MLFB ailesi, PS 407 + CP 443-1 MLFB'leri, 2 rack x 2 H-Sync submodule, comm load ve cycle
monitoring değerleri .cfg ile backup'ta aynı.

| Parametre | Sonuç |
|---|---|
| 110717 tag 2: comm load (payload[0]) + scan cycle monitoring (payload[2:4] u16 BE) | **Doğrulandı** (2 / 2 değer birebir) |
| 110717 tag 13: OB30..38 öncelik u8 / aralık u16 BE / faz u16 BE | **Doğrulandı** (27 değerden 26'sı birebir; OB34 aralığı backup'ta ve .cfg'de farklı: backup memo'su eski olabilir) |
| 111139: local data total / PII / PIQ | **Tutmadı** (backup 65536 / 16384 / 16384, .cfg 32768 / 3072 / 3072): kullanılmaz; `_bind_cpu_params` düğüme bağlamaz |
| 110717 tag 3 (diag buffer), tag 4 (local data / sınıf) | Teyit edilmedi (.cfg'de karşılığı yok / tutmadı) |
| 110717 tag 46 (4 x u16) | .cfg MAXIMUM_SCAN_CYCLE_TIME_EXTENSION / MAXIMUM_COMMUNICATION_DELAY / MAXIMUM_DISABLING_TIME ile aynı sayılar; tek örnek ve fabrika değeri: teyit edilmedi |
| OB1 PIP, OB31..36 PIP ataması | **Çözülemedi**: .cfg'de PART_PROCESS_IMAGE_INPUTS/OUTPUTS_OBxx = 0..6 deseni var; CPU HATTRME1 memo'larında (8 ATTRIIDM + TLV tag'leri) u8 / u16 LE / u16 BE 1..6 dizisi yok. OB1 için .cfg'de ayrı alan yok |
| Clock / time-of-day sync | **Çözülemedi**: .cfg CPU PARAMETER bloğunda clock alanı yok (TIME_SYNC / NTP alanları CP 443-1 modülünde); 111217 ile eşleşme yok |
| OB85 çağrı seçeneği | Teyit edilmedi: .cfg CALL_OB85_ON_IO_ACCESS_ERROR tek değer, tek örnekle ayırt edilemez |
| Work memory | .cfg'de CPU PARAMETER bloğunda yok; backup'ta yok |
| PROFIBUS baud kodu 6 | .cfg PROFIBUS_BAUDRATE 1.5_MBPS ile uyumlu; kod 2 (45,45 kbps) kullanıcı kararıyla kaldırıldı, yalnız 4 / 6 / 9 hız yazar |
| PN device no | .cfg'de PN cihazı yok: teyit edilmedi |

Bu CPU'da `HOBJECT1` MLFB'si çözülemiyor (V4.0 katalog); CPU `s7hk41ax` / `s7hk31ax` dizininden tanınır (`hwtree._CPU_DIRS`).
`profinet_io_system.confirmed = true` (kullanıcı kararı); hw_view PN yolu açıldı. HW_CPU_PROPS yalnız doğrulanan alanları yazar, kalan
alanlar 'VERİ YOK' / saha teyidi.

## 1. PROFIBUS baud (S7Netze/S7NONFGX.tab)

Nesne bloğu = bir başlıktan (`<alt tip><0x51 subnet | 0x52 node> 14 00 <id u32> ...`) bir sonrakine kadar. İçinde ad önekli attribute'lar:
`<ad uzunluğu u8><ad> 01 00 <8 byte> <değer>`; değer = addan 8 byte sonraki byte (TS_ADR ile aynı kural). `TSLOT` değeri u16 LE.

| Attribute | Nerede | Değer |
|---|---|---|
| `Baudrate` | PROFIBUS ve MPI subnet kaydı + her DP node kaydı | u8 kod |
| `TSLOT` | subnet kaydı (bus parametreleri, `tid1` ile `tid2` arası) | u16 LE, t_bit |
| `HSA` | subnet kaydı | u8 (126 DP, 31 MPI, 2 küçük PA / özel ağ) |

Kod -> hız (`netze.BAUD_KBPS`, 2026-12-17 sonrası yalnız teyitli): 4 187.5 · 6 1500 · 9 12000 kbit/s. Diğer kodlar (0, 1, 2, 3, 5, 7, 8) hız
yazmaz; 45,45 kbit/s hiçbir çıktıya girmez (kullanıcı kararı). Aşağıdaki dayanak paragrafı tarihçedir.

Dayanak (gözlenen çiftler, subnet kaydı): kod 6 <-> TSLOT 300 (1.5 Mbit/s DP profili), kod 9 <-> 1000 (12 Mbit/s), kod 4 <-> 415 (MPI
187.5 kbit/s), kod 2 <-> 100 (<= 187.5 kbit/s DP profili; tek GSD slave tipli bir master system'de 29 / 29 head). Kodlar 4 / 6 / 9
arası 4-5-6 = 187.5-500-1500 ve 6-7-8-9 = 1.5-3-6-12 M sıralı olduğundan tablo bu üç çapanın uzantısıdır; 0, 1, 3, 5, 7, 8 hiç görülmedi
(`baud_note` "ÇIKARIM"). Tutarlılık denetimi: subnet kaydı ile ona bağlı DP node'larının baud kodu aynı olmalı (4 projede 0 çelişki);
çelişirse hız yazılmaz. TSLOT beklenen aralıkta değilse hız yazılır ama `baud_note` "TSLOT ... uyuşmuyor".

Master system -> baud: DP head -> S7Netze node (rol 65) -> subnet (rol 9) -> `NetSubnet.baud_*`. Yalnız TS_ADR kuralının yüksek
güvenle bağladığı head'lerde (`HwNode.dp_subnet`, `dp_baud`).

## 2. CPU parametreleri (hOmSave7/s7hk41ax|s7hk31ax/HATTRME1)

Anahtar: `IDM` = CPU nesne ID (aynı dizin), `ATTRIIDM`, `MEMOARRAYM` ham byte. Okuyucu `blockmap._RawMemoDBF` (DB3 / DB4 ham).

### 110717 (TLV)
`<toplam uzunluk u8 (başlık dahil)><tag u8><payload>` zinciri; zincir bütün memo'yu tüketir, sonda en çok 1 artık byte kalır
(16 / 16 CPU). Tag'ler:

| Tag | Uzunluk | Çözüm | Kanıt |
|---|---|---|---|
| 2 | 10 | payload[0] = comm load %, payload[2:4] u16 BE = scan cycle monitoring time ms | 20 % / 6000 ms (+ bir CPU'da 40 %); fabrika değerleri |
| 3 | 28 | payload[0:2] u16 LE = diagnostic buffer girişi | 120 (410 / 417-5H), 64 (414-5H); fabrika |
| 4 | 60 | u16 LE x 29 = öncelik sınıfı 1..29 local data (birim KB varsayımı) | kullanılmayan OB sınıfları (tag 13'te öncelik 0) 0; MLFB'ye göre 8 / 4-1 deseni |
| 8 | 18 | u16 LE x 8 = OB40..47 öncelikleri (16..23) | okunmuyor |
| 12 | 10 | u16 LE x 4 = OB20..23 öncelikleri (3..6) | okunmuyor |
| 13 | 56 | 9 x 6 byte = OB30..38: öncelik u8, 0, aralık u16 BE ms, faz u16 BE ms | fabrika 7..15 / 5000 2000 1000 500 200 100 50 20 10 ms; 16 CPU'dan birinde OB32 / OB33 değerleri farklı (kullanıcı değişikliği) |
| 11 | 82 | 8 x 10 byte (OB10..17 time-of-day; ilk u16 LE öncelik) | okunmuyor |
| 18 | 16 | u16 LE x 7 = 25 (OB60..73 sınıfı) | okunmuyor |
| 21 / 22 / 43 | 40-116 | station / CPU adı + MLFB metni | **okunmuyor** (müşteri adı içerir) |
| 27 / 15 / 41 / 42 / 44 / 46 | 4-116 | çözülmedi (46: 4 x u16 BE, oranlar 10:4:1 - iletişim kaynağı adayı) | - |

H çiftinin iki CPU'su aynı memo'yu taşımalı; bir projede rack 0 / rack 1 farklı (OB32 önceliği): `cyclic_ob` karşılaştırması
"yarım değişmiş H CPU" teyit maddesi olabilir (yalnız öneri).

### 111139
`16 13 <u32 BE toplam local data byte> <u16 BE PII byte> <u16 BE PIQ byte> 00 00 <u16> <u16> 00 40 <u16> ...`. Toplam local data: 410-5H 65536,
417-5H 32768, 414-5H 16384 (bir 414'te 14336); PII / PIQ: 410 16384, 417-5H 3072, 414 768 (bir 414'te 2000). Sondaki u16'lar
(3000 / 3200 / 2000, 2500 / 10000 / ...) çözülmedi.

### Çözülemeyenler (neden)
- **OB1 PIP / process image partition:** CPU'da değil, modülün adres kaydında olmalı (110977 / 110979 adayları CPU'da sabit, modülde
  değişken ama referanssız eşlenemez). .cfg olmadan ayarı değiştirilmiş örnek yok.
- **Clock / time-of-day sync, OB85:** 111217 (13 byte; byte 8-9 CPU'ya göre `00 00`, `00 04`, `A0 05`, `80 00`; rack 0 / rack 1 farklı) ve
  tag 41 / 46 adayları; hangi bitin senkron tipi (None / as slave / as master) olduğu bilinmiyor, OB85 seçeneği için aday yok.
- **Work memory (MB):** hiçbir attribute'ta yok (41x-5H'de MLFB'ye bağlı sabit; 410-5H'de SEC kartı). `data/cpu_memory.csv` kaynaklı
  tablo yolu duruyor (docs/gap_hw_findings.md).
- 111142 (koruma seviyesi + şifreli parola adayı): **okunmuyor, ham yazılmıyor.**

## 3. PN IO system (OBJTYP 1316787)

- IO system nesnesi OBJLEVEL 4, `DPSUBSN` 54 -> cfg IOSUBSYSTEM no 100 (`pn_io_system = DPSUBSN + 46`; 55 -> 101 görüldü). Head
  OBJLEVEL 3 (HRELATI 1315881: head -> IO system; UNITID zinciri aynı yolu verir); modül 2, submodule 1.
- Device no adayı: HOBJECT1 `SUBSTATN` (head ve altındaki modül / submodule) = HATTRME1 memo **111396** = `01 00 00 00 <u32 LE> 00` (252 / 252
  head'de eşit). Dizin başına benzersiz, boşluklu (silinmiş cihaz). HW Config "Device number" mı yoksa oluşturma sırası mı olduğu
  .cfg olmadan ayırt edilemiyor (DP'de aynı alan oluşturma sırasıdır, adres değildir): `pn_device_no` low.
- Memo 111386 = cihaz adı (ASCII, NameOfStation adayı), 111417 = 21 byte kimlik (GUID benzeri): okunmuyor.
- Bağımsız kanıt: head (OBJTYP, ID) çifti S7Netze lnk rol 65 girdisinin ilk iki alanıdır; Ethernet node'una bağlı head = 252 / 252
  (`pn_net_linked`). DP için aynı bağ cfg ile doğrulanmıştı; Ethernet için ek doğrulama yok ama kayıt biçimi aynı.
- Karar: `profinet_io_system.confirmed` `false` bırakıldı, `HwNode.subsys` PN projelerinde '?' kalır. Sebep: `hw_view` `subsys == 'PN'`
  yolunu açar (cihaz / IM sayımı, `et200m_im`), bu da gerçek PN projelerinde envanter / teklif çıktısını değiştirir. Açılırsa
  koordinatör karar vermeli: `confirmed: true` + `hw_view` PN yolu testleri.

## Bağlama önerileri (benim dosyalarım dışında; uygulanmadı)

1. `readiness.py` (profibus / profinet satırı, ~satır 688): nedeni doğru sınıfla. "DP slave adresi, baud hızı ve master system ataması
   okunmadı" metni eski. Önerilen sınıflar (`REASON_CLASSES`): **S7Netze yok** -> A (beklenen konumda yok); **S7Netze var, HW ağacında DP
   head var, adres / master system no okundu, baud yalnız düşük güvenle okundu** -> C (kısmen okundu), şu an B ("bulundu, okuyucu
   anlamıyor") yanlış; **S7Netze var ama TS_ADR hiçbir head'e bağlanamadı** -> B. PROFINET: PN head var + `pn_io_system` / `pn_device_no` okundu
   -> C (cihaz no low), PN nesnesi hiç yok -> A. Eksik kalan yalnız .cfg doğrulaması ve DP adresinin çıktıya dönmesi (karar 12-06) olduğu için metin
   "doğrulama için HW Config export'u" olmalı, "okunmadı" değil.
2. `checks.py` `HW_CPU_PROPS` (teyit maddesi): girdi olarak yalnız bilgi: "backup'ta: cycle monitoring 6000 ms, comm load %20, local data
   65536 byte, OB35 100 ms" (`CpuParams`). Karar verici kontrol YAPMAYIN: referans yok. Clock / OB85 / OB1 PIP hâlâ saha teyidi.
   H çiftinde rack 0 / rack 1 `CpuParams` farkı opsiyonel teyit maddesi.
3. `inventory.py` / `hw_view.py`: baud / PN no / CPU parametresi gösterme: karar sahibi koordinatör (hepsi low).
4. `probes.py` `cpu_param_probe`: tag tabanlı TLV özeti (yalnız tag no + uzunluk + sayısal alanlar) eklenebilir; 21 / 22 / 43 tag'leri ve
   111142 / 111386 / 111417 ham yazılmamalı.

## Doğrulama

- Sentetik testler: `tests/test_hwtree_params.py` (TLV, 111139, zip = klasör, tanınmayan memo -> None + unknown kaydı, baud tablo /
  çelişki / bilinmeyen kod / TSLOT uyumsuzluğu / kod 2 çıkarım notu, DP head baud, PN alanları, subsys değişmedi).
- Gerçek paketlerde ölçüm (okuma-only, maskeli): 16 / 16 CPU TLV zinciri tam tüketti; 4 projede subnet <-> node baud çelişkisi 0; PN head
  252 / 252 Ethernet node'una bağlı; DP head baud 4 projede dolu (TS_ADR ile bağlanan head'lerde).

## .s7h firmware doğrulaması (P2-7)

`scan_s7h` firmware'i MLFB'den hemen sonraki dizeden alır (komşu değerden çıkarım). `hwtree.mark_fw_source` (`_crosscheck_s7h` çağırır)
hwtree FW'sini aynı station'ın .s7h dizeleriyle karşılaştırır; sonuç dahili `HwNode` özniteliklerinde (dataclass alanı DEĞİL, rapor.json'a
girmez): `fw_source` (`hwtree` / `hwtree+s7h` / `s7h komşu dize`), `fw_confirmed`, `fw_conflict`, `fw_s7h`. `fw` / `fw_src` ve
Released eşleşmesi değişmedi; kullanıcı çıktısında etiket yok. Kapsam tablosu / data_requests bu işareti okuyup 'Firmware: yalnız .s7h
komşu dizeden okundu' satırını yazabilir (bağlama koordinatörde: readiness.py).

Gerçek paketlerde ölçüm (okuma-only, maskeli; aynı içerikli kopyalar tekil sayıldı, 4 farklı paket, MLFB'li ağaç düğümü 1.468):
hwtree FW ile tuttu 248 (%17), çelişti 0, hwtree FW'si yok + yalnız .s7h FW'si var 0, hwtree FW'si var ama .s7h'de FW yok 81;
kalan 1.139 düğümde iki kaynakta da FW yok (rack / IM / I/O gibi FW tutmayan modüller). Bir paketin HW ağacı boş.
Sonuç: .s7h komşu dize FW'si, karşılaştırılabildiği her yerde hwtree ile uyumlu (248 / 248); hwtree'nin bulamadığı hiçbir FW'yi .s7h
tek başına sağlamadı.

K-3 önerisi (karar kullanıcıda): .s7h FW'sini Released eşleşmesine katmanın şu veriyle kazancı yok (ek kapsama 0 düğüm) ve tek kaynak
olduğunda komşu dize çıkarımı kalır; öneri = eşleşmede KULLANMA, yalnız çapraz kontrol olarak tut. Çelişki görülürse (`fw_conflict`)
teyit maddesi üretilebilir.
