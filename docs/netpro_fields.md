# NetPro alanları (bağlantı tablosu + subnet) — bulgular (maskeli)

Kaynak: bir gerçek multiproject backup'ı (5 proje: 3 H-AS, 1 S7-300 AS, 1 OS projesi; 109 bağlantı kaydı, 16 subnet) ve
kullanıcının aynı projeden NetPro ekranı (bağlantı tablosu + çizim). Ad / IP / MAC bu dokümanda yok; örnek değerler uydurma.
Kodlar ve doğrulama bayrakları: `pcs7_analyzer/data/hw_codes.json` → `"netpro"`. Okuyucu: `parsers/netpro.py`.

## Bağlantı tablosu (NetPro sütunu → dosya alanı)

| NetPro sütunu | Dosya / alan | Durum | Eşleştirme |
|---|---|---|---|
| Local ID | `CONN/CO_n/HOMOVERB.LOCALID` | önceden vardı | — |
| Partner ID | `HOMTABV5.REMCONNID` (> 0) | **doğrulandı** | 109/109 dolu; karşı projedeki bağlantının LOCALID'si ile iki yönde simetrik (AS↔AS, AS↔OS) |
| Partner | `HOMTABV5.REMPRJNAME` / `HOMTABV4.UN_MODNAME` / `HOMTABV5.REMPRJGUID` | **doğrulandı** | ekrandaki 'proje / station / uygulama' ve H-AS için 'proje / station / CPU-L / CPU-R' biçimi birebir |
| Type | `HOMOVERB.TYPE` | **doğrulandı** (2 kod) | 1332289 = S7 connection fault-tolerant (OS PC'ler + H-AS satırları), 1332225 = S7 connection (H-AS ↔ S7-300 CPU) |
| Active connection | `HOMOVERB.AUFBAU` | **doğrulandı** | 1 = Yes (H-AS ↔ H-AS ve H-AS → S7-300 satırları), 0 = No (AS'teki OS satırları); karşı kayıt her zaman ters değer |
| Subnet | S7Netze lnk rol 109 → node → rol 9 subnet → .tab attribute 0x1001 | **doğrulandı** | fault-tolerant satır 'Ad [IE] / Ad [IE]' (iki yerel arayüz), S7 connection 'Ad [IE]' |

Notlar
- `REMPRJGUID` adına rağmen GUID değil: partner uygulama / CPU adı. 7 backup'ta hiçbir değer GUID biçiminde değil (boş / metin).
  GUID biçimli değer gelirse kullanılmaz.
- `HOMTABV5.REMSSNAME` partner station DEĞİL: yerel / karşı arayüz adı ('CP 443-1 …', 'CP 1613' …). Eski `partner_station` alanı
  diğer modüller (comm_params, checks) kullandığı için aynen duruyor; yeni `partner_station_name` = `UN_MODNAME` (yalnız
  `partner_object` doluysa). Görünüm (`netpro_view.partner_station_of`) yeni alanı tercih eder.
- 7 backup'ın hepsinde TYPE yalnız bu iki kod, AUFBAU yalnız 0/1. Başka kod gelirse 'Tür' boş + prob'da 'doğrulanmamış'.
- [IE] kısaltması ekranda görüldü (doğrulandı). PROFIBUS / MPI kısaltması görülmedi (confirmed=false, yazılmaz; yalnız ad).
- H station'ın ikinci CPU tablosu (CO_2) S7Netze node'larına bağlı değil: o kopyanın subnet'i boş; görünümde aynı bağlantı tek
  satır ve boş alan ilk kopyadan tamamlanır (`netpro_view.unique`). Bir projede 1 bağlantının yerel node bağı hiç yok: subnet boş.

## S7Netze (S7NONFGX.tab / .lnk)

- Nesne başlığı: `<alt tip> <0x51 subnet | 0x52 node> 14 00 <id u32> 00×8 01 20 11 00 …`.
  Subnet alt tipi 1 MPI / 2 PROFIBUS / 3 Industrial Ethernet; node alt tipi 1 MPI / 2 DP / 3 ETH.
- Attribute: `<id u32><id u32> 00 01 00 01 00 <0|1> 00×5` + uzunluk önekli 3 metin. 0x1001 = subnet adı (NetPro tablosu),
  0x1002 = tip adı ('Industrial Ethernet' / 'PROFIBUS' / 'MPI'), 0xA010 = multiproject geneli subnet adı (NetPro çizimindeki
  'Ethernet-wide(1)' benzeri; proje başına subnet'ler bu adla birleşir). Tip metni başlık koduyla çelişirse tür yazılmaz.
- lnk sayfası rolleri: 9 subnet, 11 station, 65 HW arayüzü (unit = modül), 109 bağlantı
  (`1331969, tablo no, HOMOVERB.TYPE, HOMOVERB.ID`). Rol 1315890 = 65 ile aynı çift (anlamı çözülmedi, kullanılmıyor).
- Station arayüzleri (`NetPro.interfaces`, `PcStation.interfaces`): CPU DP / MPI/DP / PN-IO (X5 / X8), CP 443-1 (doğrudan
  ya da 'PN-IO' alt nesnesi), PC CP (CP 1613 / CP 1623 / IE General). NetPro çizimindeki modül listesi ve subnet bağlarıyla eşleşti.
  DP slave / IO device arayüzleri (OBJLEVEL 4 üzerinden station'a bağlanan) listelenmez. MPI arayüzü bağlı değilse 'bağlı değil'.
- IP / MAC (attribute 0x0FE2, `HOMTABV4.UN_TNADR`) okunmaz / yazılmaz.

## Çözülemeyen / kullanılmayan

- `HOMTABV4.LOCVWEGTYP / REMVWEGTYP` (1 / 16): anlamı çözülmedi.
- `HOMTABV5.DBV5CHAR2` ('arayüz (Rr/Ss)'), `REMSSNAME`, `REMNODEID`: hangi uca ait olduğu tutarsız; kullanılmıyor.
- Node adresi: DP TS_ADR okunuyor (parsers/netze) ama çizime yazılmadı; Ethernet adresi yazılmaz.
- PROFIBUS / MPI üzerinden bağlantı (Subnet sütunu kısaltması) görülmedi.

## Kullanım

- `netpro_view.rows(np)` 5 sütun (HEADERS) aynen; `rows(np, extended=True)` + `ext_headers(np)` → Tür / Aktif / Subnet.
- `netpro_view.interface_rows(np)` (IFACE_HEADERS) ve `interface_summary(np, station)` HW sayfası / station kutusu için.
- `netpro_diagram.render(inv)`: Tür / Aktif / Subnet sütunları, subnet türüne göre çizgi rengi + subnet adı etiketi,
  station kutusunda arayüz özeti, 'Subnet bağları' listesi (yalnız doğrulanmış veri varsa).
- yapi_tanisi prob'u (`probes._netpro_probe`): TYPE kod dağılımı (doğrulandı / doğrulanmamış), AUFBAU, REMCONNID / REMPRJGUID
  doluluk, subnet / arayüz sayıları tür bazında, bağlantı subnet'i çözülen / çözülemeyen. Ad yok.
