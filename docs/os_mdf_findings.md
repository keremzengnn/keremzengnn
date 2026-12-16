# OS ana .mdf: tag / kullanıcı / alarm / dil şeması (2026-12-16)

Kapsam: `<os>.mdf` (WinCC OS projesi, SQL Server veri sayfaları). Kaynak: gerçek paketlerden 5 farklı OS .mdf (burada **P1..P5**, maskeli);
yalnız salt-okur, geçici dosya yok (zip bellekten okundu). P1 = tam OS .mdf (367 MB), P2 = tam (304 MB), P3 = tam (126 MB, tr dahil),
P4 = 31 MB (kesik olabilir), P5 = eski şemalı tam (144 MB). Aşağıda yalnız Siemens şema adı / ofset / sütun tipi ve sayı var:
müşteri tag adı, kullanıcı adı, proje adı, şifre alanı değeri YOK. Okuyucu: `parsers/os_detail.py` (`_tags`, `_users_split`,
`_alarm_detail`, `_text_fill`) + `parsers/wincc_mdf.py` (`table_columns`, `fixed_layouts`, `read_ints`). Test: `tests/test_os_detail.py` (sentetik).

## Yöntem: ofsetler sabit kodlanmaz
Şema sürümleri arasında sütun eklenmiş / silinmiş (P5'te `MCPTVARIABLEDESC` colid 2, 21, 29 yok; `MCPTCONNECTION` colid 1 yok;
`PW_USER.NAME` nchar(25) ↔ nvarchar(65)). Bu yüzden her tablo için `syscolpars` (sistem tablosu 41) + `sysschobjs` (34) okunur:
- Sabit sütunlar colid sırasıyla ardışık: `int` (xtype 56) 4, `smallint` (52) 2, `tinyint` (48) 1, `datetime` (61) 8, `float` (62) 8,
  `timestamp` (189) 8, `char/nchar` (175 / 239) = length bayt. Değişken: `nvarchar` 231, `varchar` 167, `varbinary` 165.
- Hesaplanan sabit bölüm uzunluğu satırdaki `fx` uzunluğuna eşitse ofsetler kesin (P1-P4 tüm tablolarda eşit çıktı).
- Silinmiş sütun (colid boşluğu) sabit alanda yer bırakır: satır uzunluğu - hesaplanan = boşluk; boşluk her colid boşluğuna (ve sona) aday
  olarak denenir, **veriyle doğrulanan** aday seçilir (`read_ints(validate=...)`). Doğrulanamazsa sayı üretilmez.
  Boşluğun kendisi `?<colid>` adıyla erişilebilir (P5 `MCPTCONNECTION`: `?1` = CONNECTIONID, ofset 0).
- Tablonun sabit bölüm uzunluğu = en sık görülen `fx` uzunluğu. Başka uzunluktaki satırlar silinmiş / yeniden kullanılmış sayfaların
  kalıntısıdır (P5 `MCPTVARIABLEDESC`: 168.519 satır 108 bayt, ~1.200 satır 28 / 62 / 364 / 620… bayt; sayfa başlığı aynı nesne
  kimliğini taşıyor) ve sayılmaz.
- **Şifre sütunları (`PASS`, `PassWordHash`) hiçbir zaman okunmaz**: `read_ints` bu adları `ValueError` ile reddeder (test var).

## 1. MCPTVARIABLEDESC: tag ↔ bağlantı (iç / dış ayrımı)
| Sütun | colid | tip | ofset (P1-P4 şeması) |
|---|---|---|---|
| VARIABLEID | 1 | int | 0 |
| VARIABLETYPEID | 2 | int | 4 |
| LASTCHANGE | 3 | datetime | 8 |
| FORMATFITTING / SCALEID | 4 / 5 | int | 16 / 20 |
| VARIABLENAME / ADDRESSPARAMETER | 6 / 7 | nvarchar | değişken |
| PROTOKOLL / VARFLAGS | 8 / 9 | int | 24 / 28 |
| **CONNECTIONID** | 10 | int | **32** |
| VARPROPERTY … VARXRES | 11-17 | int | 36-60 |
| VARFLAGS2 | 28 | int | 104 |
Sabit bölüm 116 bayt (P1-P4), 108 bayt (P5: VARIABLETYPEID silinmiş, CONNECTIONID yine 32).

Eşleme: `CONNECTIONID` -> `MCPTCONNECTION` (`CONNECTIONID` int @0, `MACHINEID` smallint, `CHANNELUNITID` smallint @6, sabit 32 bayt) ->
`MCPTCHANNELUNIT` (`CHANNELUNITID` smallint @0, `CHANNELUNITNAME` nvarchar = ilk değişken sütun).
- **Yeni şema (P1-P4):** bağlantı kimliği 0 = kanal birimi `Internal Tag` -> **iç tag**; diğer birimler (`Named Connections`, `TCP/IP`,
  `OPC Groups (OPCHN Unit #1)`, `OMS+`) -> **dış tag**.
- **Eski şema (P5):** `Internal Tag` birimi tanımlı değil; iç tag'lerin `CONNECTIONID = 0` ve bağlantı tablosunda karşılığı yok ->
  iç tag (ÇIKARIM, birimler `MPI/PROFIBUS/Industrial Ethernet/Slot PLC/TCP/IP/Soft PLC/Named Connections`).
- Kimliği hiçbir bağlantıda olmayan tag: `unresolved` (ayrı yazılır, iç / dış sayılmaz). Doğrulama: sıfır olmayan kimliklerin ≥ %95'i
  bağlantı tablosunda olmalı, dış bağlantı varsa en az biri eşleşmeli.
- Sonuç `OsDetail.tags = {internal, external, total[, unresolved]}`; `total` = canlı satır sayısı (`wincc_mdf.COUNT_TABLES['tags']` ile P1-P4'te birebir aynı).

## 2. PW_USER: kullanıcı / grup
Sütunlar (P1): `ID` int @0, `NAME` nchar(25) @4, `PASS` char(25) @54 (**okunmaz**), `GRPID` int @79, `EXPTIME` int @83, `WEBSTARTLANG` int @87,
`FLAGS` int @91, `PW_Version` int @95; değişken: `WEBSTARTPICTURE`, `NTUSER`, `DESCRIPTION`, `PassWordHash` (**okunmaz**), `PWC_StartPicture`.
Diğer sürümlerde NAME nvarchar, PASS varchar, sonradan `PWC_ReservedLicense`, `WEBUSEHORN` eklenmiş (ofset hesabı sürümden bağımsız).
- **Grup = `GRPID = -1`**; kullanıcının `GRPID`'si bir grubun `ID`'sini gösterir (P1: grup 1000, kullanıcılar 10-21; P2: gruplar 1000 / 1001;
  P4: 1000 / 1002 / 1003; P3'te NAME değişken sütun, ID / GRPID aynı mantıkla okunur). `FLAGS` hepsinde 0, ayrım için kullanılmaz. Kullanıcı kimlikleri 10'dan, grup kimlikleri 1000'den başlıyor.
- Doğrulama: kullanıcıların ≥ %99'u mevcut bir grubu (veya 0'ı) göstermeli; yoksa ayrım yazılmaz, ham sayım kalır.
- Not: `GRPID = -1` olan kullanıcı (gruba atanmamış) olursa grup sayılır; 5 projede böyle kayıt görülmedi.
- Sonuç `OsDetail.users = {users_groups, users, groups, areas, permissions}`. `users_groups` = `users + groups` (farklı uzunluklu eski sayfa satırı dışarıda;
  P5'te ham sayım 11, gerçek 10). Yalnız `ID` + `GRPID` okunur; NAME dahil metin alanı çıktıya girmez.

## 3. MSMsgs: class / type / öncelik
`MSMsgs` sabit: `NR` @0, **`CLASS` @4**, **`TYPE` @8**, `QUIT_MORE`, `PARAMS`, `TB1-10` / `PV1-10` (int), `AG_NR` @100, `CPU__NR`, `MSGVAR`, `MSGBIT`…,
`GROUP_ID` @124, `CREAT_ID`, **`Priority` @132**, `HidingMask`, `S7PlusAlVer`, `ProducerId`, `Connection_ID`, `RecordVersion`, `RecordId` (P1 ofsetleri; hesaplanır).
- `CLASS` = `MSClass.NAME` (int, sınıf numarası; `MSClass` 13-15 satır), `TYPE` = `MSType.ID` (smallint; 21-24 satır) - birbirini doğruladı.
- P1: 36.454 mesaj, 12 sınıf, 17 type, 9 öncelik; P2: 49.802 / 13 / 18 / 5; P3: 7.803 / 11 / 16 / 6. Öncelik değerleri 0-16 aralığında;
  `Priority 16` = sistem mesajı sınıfları (17 / 18) ile birlikte görülüyor (ÇIKARIM).
- Sonuç: `det.alarm` (+`classes_used`, `types_used`, `priorities`, `messages` = okunan satır), `det.alarm_by_class`, `det.alarm_priorities`.

## 4. Diller
- `TXTLanguages.LANGUAGEID` (int @0): **5 projede de aynı beş dil** (1031 de, 1033 en, 1034 es, 1036 fr, 1040 it; P3'te + 1055 tr). Yani
  bu tablo "kurulu / text library'de tanımlı diller"dir, projede kullanılan dil değil.
- `TXTTABLE`: `TEXTID` int + her dil için nvarchar sütunu `L<LCID>`. Dolu metin sayısı projeyi ayırt eder: P1'de `L1033` 25.348 / 25.348, diğer
  diller 782 (≈ %3); P2-P4'te hepsi ≥ %97. Okuyucu `languages_filled` = satırların ≥ %50'si dolu diller (P1: `en-US`), `language_fill` = dil -> dolu satır.
  Değişken sütun sırası yalnız colid boşluğu yoksa güvenilir; P3 / P5'te silinmiş değişken sütun var -> boş bırakılır.
- Varsayılan dil: `CC_Prj_Options` `HMIProject.DefaultLanguage` (LongVal @0, LCID) - mevcut okuyucu, değişmedi.

## Doğrulama (iki ayrı paket, aynı mantık)
| | P1 | P2 |
|---|---|---|
| tag toplam (okuyucu = `COUNT_TABLES`) | 44.521 = 44.521 | 207.140 = 207.140 |
| iç / dış | 25.634 / 18.887 | 81.110 / 126.030 |
| kullanıcı / grup | 11 / 1 | 3 / 2 |
| mesaj / sınıf kullanılan / öncelik | 36.454 / 12 / 9 | 49.802 / 13 / 5 |
Eski şemalı P5: iç / dış 70.190 / 97.025 + 1.304 unresolved (toplam 168.519; `scan_mdf` canlı sayımı 165.272: ~%2 fark, kalıntı sayfa satırı;
iki sayım yöntemi farklı sayfa süzgeci kullanıyor, kesin değer bilinmiyor - upper bound).

## Kalanlar / açık
- **Paket .mdf'leri 10 MB'a kesik** (`--collect`): çoğu OS client / RT .mdf'inde sayılar eksik olabilir (kesik dosyada tablo sayfaları yarım). Tam backup'ta tam okunur.
- `inventory.py` OS satırı yalnız `users_groups` ve `alarm` anahtarlarını yazıyor; `tags` (iç / dış), `users` / `groups`, `classes_used` / `priorities`,
  `languages_filled` envantere / rapora bağlanmadı (dosya sahipliği dışı).
- `checks.os_tag_kind` / `os_user_admin` bu verilerle çalışıyor (`tags.internal/external`, `users.users/groups`); uyumsuzluk yok.
  `os_tag_kind` kaynak olarak `connections` anahtarını gösteriyor (tags anahtarı daha doğru olurdu: `_os_src(d, "tags")`).
- Gruba atanmamış kullanıcı (GRPID -1) ve PW_USER dışı yetki yapısı (PW_PERM ↔ PW_AREA eşlemesi) çözülmedi.
- Stale sayfa gürültüsü eski şemalı (migrate edilmiş) projelerde %1-2; kesin ayrım için allocation unit'in IAM sayfa zinciri okunmalı (yapılmadı).
