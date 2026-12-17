"""
Paketle: backup'tan sadece analiz / envanter için gereken dosyaları küçük bir zip'e toplar.

5+ GB backup'ın büyük kısmı (WinCC .mdf/.ldf, arşiv segmentleri, picture'lar, CFC/SFC kaynakları) analizde sadece
ADI, BOYUTU ve TARİHİ ile kullanılır. Paket:
  - içeriği okunan dosyaları aynen içerir (SUBBLK.DBF/.DBT, HW .s7h/.cfg, DBF'ler, symbol table, .mcp, ChartLst,
    Configuration Studio export'ları, VBS/C script'leri),
  - diğer TÜM dosyaları sadece manifest satırı olarak tutar (_pcs7_manifest.csv: path, boyut, tarih).
Paket `open_source` ile açılınca orijinal backup gibi görünür (aynı dosya listesi, boyut, tarih) -> analiz aynı sonucu verir.

Paket müşteri verisi İÇERİR (block / symbol adları, HW, script'ler). Paylaşmadan önce veri kullanım kuralları teyit edilmeli.

  python -m pcs7_analyzer <backup klasörü|zip> --collect [-o çıktı_klasörü]
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

from .source import NESTED_SEP, Source, open_source

MANIFEST = "_pcs7_manifest.csv"
MANIFEST_VERSION = "1"
DEEP_FILE_MAX = 256 * 1024 * 1024        # derin paket: dosya başına sınır
DEEP_BUDGET = 1_500_000_000              # derin paket: toplam ek bütçe (bayt)
_DEEP_UNIT_EXT = (".dat", ".idx", ".syc", ".gen", ".ldr", ".log", ".pro", ".rc1", ".rc2", ".rc3", ".usr")
_DEEP_GEN_EXT = (".xml", ".txt", ".ini", ".out", ".log")
_DEEP_CHART_EXT = (".chf", ".cfc", ".edf", ".sfc", ".xml")
_DEEP_SMALL = 16 * 1024 * 1024

_ALWAYS_EXT = (".s7f", ".s7p", ".s7h", ".mcp", ".asc", ".sdf")
_SCRIPT_EXT = (".bmo", ".bac", ".pas", ".act")
_MAX_DBF = 50_000_000          # hOmSave7 / global DBF'leri küçüktür; büyük olanlar sadece SUBBLK / SYMLIST
_MAX_TEXT = 50_000_000
_MAX_NETZE = 64_000_000        # S7Netze/S7NONFGX.tab / .lnk / .id
_MAX_UMF = 16_000_000         # Global/S7hMetaData.umf (HW katalog)
_MAX_CHART_STORE = 8 * 1024 * 1024               # ES_LOC/<n>/ENV/DOTS02.DAT + DOTS00.IDX (yalnız bu iki dosya; diğer DOTS* 256 KB)
_CHART_STORE_FILES = ("dots02.dat", "dots00.idx")
_SOURCE_TEXT_EXT = (".awl", ".scl", ".inp", ".src")   # s7asrcom kaynak metinleri: müşteri kaynak kodu, içerik pakete girmez
_MAX_TRANSFERLOG = 50_000_000  # OS compile TransferLog zip'i (PO okuma)


def wincc_roots(rels) -> tuple[str, ...]:
    """WinCC proje klasörleri (.mcp içeren klasör; küçük harf, '/' ile biten, kök = ''). 'wincproj' altında olmayan WinCC
    projesi (WinCC-only / Duplicator girdisi, OS PC'den alınmış kopya) içeriği de pakete girsin diye `needed`'e verilir."""
    out = set()
    for r in rels:
        low = r.lower().replace(NESTED_SEP, "/")
        if low.endswith(".mcp"):
            d = low.rsplit("/", 1)[0] + "/" if "/" in low else ""
            out.add(d)
    return tuple(sorted(out))


def needed(rel: str, size: int, wincc_dirs: tuple[str, ...] = ()) -> bool:
    """Bu dosyanın İÇERİĞİ analiz / envanter tarafından okunuyor mu? wincc_dirs: `wincc_roots` (wincproj dışı WinCC projeleri)."""
    low = rel.lower().replace(NESTED_SEP, "/")
    name = low.rsplit("/", 1)[-1]
    in_wincc = "/wincproj/" in f"/{low}" or any(low.startswith(d) for d in wincc_dirs)
    if "/s7asrcom/" in f"/{low}" and name.endswith(_SOURCE_TEXT_EXT):
        return False                                  # STL / SCL kaynak metni müşteri kaynak kodu: yalnız DBF listesi (s7sources) alınır
    if name.endswith(_ALWAYS_EXT):
        return True
    if name in ("subblk.dbf", "subblk.dbt", "baustein.dbf", "symlist.dbf", "linkhrs.lnk"):
        return True
    if "/xutils/" in f"/{low}" and name.endswith((".dbf", ".dbt")):
        # XUTILS cross-reference: CT (call tree), BS (block listesi), CTL/BSL/XRL link tabloları, CT112001 okunur;
        # XR (operand cross-ref, 100k+ kayıt) okunmaz -> pakete girmez
        if re.match(r"^xr\d+\.(dbf|dbt)$", name):
            return False
        return bool(re.match(r"^(ct|bs)\d+\.dbf$|^(ct|bs|xr)l\d+\.dbf$", name)) or size <= _MAX_DBF
    if "/s7netze/" in f"/{low}" and name in ("s7nonfgx.tab", "s7nonfgx.lnk", "s7nonfgx.id"):
        return size <= _MAX_NETZE                     # NetPro nesne deposu (DP adresi): parsers.netze
    if name == "s7hmetadata.umf" and "/global/" in f"/{low}":
        return size <= _MAX_UMF                       # HW katalog (ObjType -> MLFB / FW): parsers.hwtree
    if "/homsave7/" in f"/{low}" and name.endswith((".dbf", ".dbt")):
        return True                                   # HW nesne tabloları (HOBJECT1 / HATTRIB1 / HATTRME1 / HATTARY1 / HRELATI1 …): boyut sınırı yok
    if name.endswith(".dbf"):
        return size <= _MAX_DBF
    if name.endswith(".cfg") and not in_wincc:
        return size <= _MAX_TEXT                      # HW Config export (discovery başlığa bakar)
    if not in_wincc and (name == "cfc_hwc_data.xml" or (name == "mp_overview.xml" and "/sct/" in f"/{low}")):
        return size <= _MAX_TEXT                      # CFC_HWC_data.xml / SCT MP_Overview.xml (parsers.sct_overview)
    if name.endswith(".csv") and not in_wincc:
        from .parsers import cfc_export
        if cfc_export.is_name(low):
            return size <= _MAX_TEXT                  # CFC export PS / B CSV (discovery başlık imzasına bakar)
    if name.endswith((".csv", ".txt")) and not in_wincc:
        from .parsers import alm_keys, installed_sw
        if installed_sw.is_name(low) or alm_keys.is_name(low):
            return size <= _MAX_TEXT                  # Installed Software / ALM license keys export'u (içerik okunur)
    if name.endswith(".txt") and not in_wincc:
        return size <= _MAX_TEXT                      # Configuration Studio export olabilir
    if name == "chartlst" and "/sfcrtbase/" in f"/{low}":
        return True
    # PO (performans/lisans) okuma girdileri: Info.LicCount, WinCC TRANSFER.LOG, OS compile TransferLog zip'i
    if in_wincc and name.endswith(".mdf"):
        if "/archivemanager/" in f"/{low}":
            return False                              # arşiv segmentleri: bağlantı / tablo okuması yok (yalnız dosya listesi)
        return size <= 512 * 1024 * 1024              # ana OS .mdf (gerçek projede 367 MB); Tag Management bağlantıları + tablo sayıları (wincc_conn / wincc_mdf)
    if in_wincc and name == "settings.om" and low.rsplit("/", 2)[-2:-1] == ["winccom"]:
        return size <= 64 * 1024                      # OS rolü (parsers.wincc_role: [Properties] ProjectType)
    if in_wincc and name in ("info.liccount", "transfer.log"):
        return size <= _MAX_TEXT
    if "/protocols/os_compiling/" in f"/{low}" and name.endswith("_transferlog.zip"):
        return size <= _MAX_TRANSFERLOG               # iç zip: analiz içini açar; paket düz liste olduğu için üyeleri de ayrıca girer
    if "_transferlog.zip/" in low and name in ("transfer.log", "info.liccount"):
        return size <= _MAX_TEXT                      # TransferLog zip'inin içi (paketten sonra iç zip açılmaz)
    from .parsers.diag import is_diag_file
    kind = is_diag_file(rel.replace(NESTED_SEP, "/"))
    if kind in ("sql_errorlog", "wincc_log") or (kind == "eventlog_csv" and not in_wincc):
        return size <= _MAX_TEXT                      # DIAGNOSTICS: SQL ERRORLOG, WinCC diagnose, event log CSV
    if in_wincc and name.endswith(_SCRIPT_EXT):
        return size <= 5_000_000                      # VBS / C script'ler (OPC, 3rd party referansları için)
    if in_wincc and name.endswith((".fct", ".h")) and "/library/" in f"/{low}":
        return size <= 2_000_000                      # C library kaynakları (parsers.wincc_scripts, analiz ≤ 2 MB okur)
    return _discovery_needed(low, name, size)


def _discovery_needed(low: str, name: str, size: int) -> bool:
    """Küçük KEŞİF dosyaları (PH / chart prob'u okur; analiz içeriklerini kullanmaz). AMObjs/AMDBase.db (≤ 64 MB) ve LOADREFS / LOADPROT.LOG (≤ 16 MB) hiyerarşi / chart
    listesi çıkarımı için alınır; UNIT/DOTS*.DAT alınmaz."""
    p = f"/{low}"
    if "/s7extref/" in p and name.endswith(".xml"):
        return size <= 16 * 1024
    if name == "layout" and "/s7pplomx/" in p:
        return size <= 16 * 1024
    if name == "batch.ini":
        return size <= 64 * 1024                      # SIMATIC BATCH izi (discovery: ad + [BATCH_SOFTWARE] imzası); içerik analizde okunmaz
    if name == "amdbase.dbn":
        return size <= 1024
    if name == "amdbase.db" and "/amobjs/" in p:
        return size <= 64 * 1024 * 1024               # Plant Hierarchy / nesne veritabanı: hiyerarşi ağacı çıkarımı için
    if name.endswith(".xdb") and "/xdbs/" in p:
        return size <= 8 * 1024
    if name in _CHART_STORE_FILES and "/env/" in p and "/es_loc/" in p:
        return size <= _MAX_CHART_STORE               # chart adı deposu (DOTS02.DAT kayıtları, DOTS00.IDX ad indeksi): parsers.cfc_charts
    if name.startswith("dots") and "/env/" in p and ("/es_glob/" in p or "/es_loc/" in p):
        return size <= 256 * 1024                     # UNIT altındaki büyük DOTS depoları bu kurala girmez
    if "/es_loc/" in p and "/gen/" in p and name in ("loadrefs.log", "loadprot.log"):
        return size <= 16 * 1024 * 1024               # chart referans listesi (chart adları / hiyerarşi yolu)
    if "/es_loc/" in p and "/gen/" in p and name.endswith((".log", ".out", ".ini", ".ret")):
        return size <= 1_000_000
    if "/wincproj/" in p or p.count("/") <= 2:                   # OS projesi küçük konfigürasyon dosyaları (os_detail.options)
        if name == "ssm.cfg" and "/ssm/" in p:
            return size <= 256 * 1024                            # OS Project Editor ekran düzeni (biçim henüz çözülmedi; 9-175 KB)
        if name == "pcs7blockiconmigration.cfg" and "/wscripts/" in p:
            return size <= 64 * 1024
        if name == "projectdata.xml" and "/webnavigator/" in p:
            return size <= 64 * 1024
    return False


def deep_candidate(rel: str, size: int) -> str:
    """Derin pakette alınacak dosya türü ('' = derin aday değil): chart içeriği (CFC DOTS deposu), ES_GLOB, GEN, S7 chart dosyaları.
    Boyut kontrolü çağıran yerde (dosya başına DEEP_FILE_MAX, toplam DEEP_BUDGET). Analiz bu dosyaları şimdilik OKUMAZ (araştırma verisi)."""
    low = rel.lower().replace(NESTED_SEP, "/")
    p = f"/{low}"
    name = low.rsplit("/", 1)[-1]
    if "/wincproj/" in p:
        return ""
    if "/s7asrcom/" in p and name.endswith(_SOURCE_TEXT_EXT):
        return ""                                     # derin pakette de müşteri kaynak kodu alınmaz
    if "/es_loc/" in p and "/unit/" in p and name.endswith(_DEEP_UNIT_EXT):
        return "chart deposu (UNIT)"
    if "/es_loc/" in p and "/gen/" in p and name.endswith(_DEEP_GEN_EXT):
        return "GEN" if size <= _DEEP_SMALL else ""
    if "/es_glob/" in p:
        return "ES_GLOB" if size <= _DEEP_SMALL else ""
    if "/s7cfc/" in p:
        return "s7cfc"
    if name.endswith(_DEEP_CHART_EXT) and "/s7extref/" not in p:
        return "chart dosyası"
    return ""


def _deep_plan(entries, wdirs, deep: bool) -> tuple[set[str], dict[str, str]]:
    """(derin alınacak rel kümesi, rel -> manifest notu). Küçükten büyüğe bütçe doldurulur; aşılanlar notla dışarıda kalır."""
    take: set[str] = set()
    notes: dict[str, str] = {}
    cands = []
    for e in entries:
        if needed(e.rel, e.size, wdirs):
            continue
        k = deep_candidate(e.rel, e.size)
        if not k:
            continue
        if not deep:
            continue
        if e.size > DEEP_FILE_MAX:
            notes[e.rel] = f"derin: dosya 256 MB üstü ({k})"
        else:
            cands.append(e)
    used = 0
    for e in sorted(cands, key=lambda x: x.size):
        if used + e.size <= DEEP_BUDGET:
            used += e.size
            take.add(e.rel)
            notes[e.rel] = "derin"
        else:
            notes[e.rel] = "derin: bütçe aşıldı"
    return take, notes


def _exclusion_note(rel: str, size: int) -> str:
    """Normal modda HW / konfigürasyon dosyası boyut sınırı yüzünden dışarıda kaldıysa nedeni (manifest notu)."""
    low = rel.lower().replace(NESTED_SEP, "/")
    if low.endswith((".dbf", ".dbt", ".cfg")) and "/wincproj/" not in f"/{low}" and size > _MAX_DBF:
        return f"boyut sınırı aşıldı (> {_MAX_DBF // 1_000_000} MB)"
    return ""


def collect(source: Path, out_zip: Path, log=print, deep: bool = False) -> dict:
    """Paketi yazar; özet sözlüğü döndürür. Kaynak sadece okunur. deep=True: chart içeriği / CPU verisi dosyaları da alınır (büyük)."""
    out_zip = Path(out_zip)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    stats = {"files": 0, "included": 0, "bytes_total": 0, "bytes_included": 0, "errors": [],
             "deep": deep, "deep_files": 0, "deep_bytes": 0, "deep_skipped": 0}
    with open_source(source, log) as src:
        stats["files"] = len(src.entries)
        rows = []
        from .probes import PDL_PROBE_BYTES, pick_pdl_samples
        pdl_heads = {e.rel for e in pick_pdl_samples(src.entries)}   # yapı prob'u: ilk 3 custom PDL'nin ilk N KB'ı
        wdirs = wincc_roots(e.rel for e in src.entries)
        deep_take, deep_notes = _deep_plan(src.entries, wdirs, deep)
        with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for i, e in enumerate(src.entries, 1):
                stats["bytes_total"] += e.size
                head = e.rel in pdl_heads
                is_deep = e.rel in deep_take
                full = needed(e.rel, e.size, wdirs) or is_deep
                inc = full or head
                if inc:
                    try:
                        _add(zf, src, e, PDL_PROBE_BYTES if head and not full else None)
                        stats["included"] += 1
                        stats["bytes_included"] += min(e.size, PDL_PROBE_BYTES) if head and not full else e.size
                        if is_deep:
                            stats["deep_files"] += 1
                            stats["deep_bytes"] += e.size
                    except Exception as ex:  # noqa: BLE001 - okunamayan dosya paketi durdurmaz
                        inc = False
                        stats["errors"].append(f"{e.rel}: {type(ex).__name__}: {ex}")
                        log(f"UYARI: pakete eklenemedi: {e.rel} ({ex})")
                note = deep_notes.get(e.rel, "") if (is_deep or not inc) else ""
                if is_deep and not inc:
                    note = "derin: eklenemedi"
                if not inc and not note:
                    note = _exclusion_note(e.rel, e.size)
                if note.startswith("derin:") and not is_deep:
                    stats["deep_skipped"] += 1
                rows.append((e.rel, e.size, f"{e.mtime:.3f}", "1" if inc else "0", note))
                if i % 5000 == 0:
                    log(f"  {i}/{len(src.entries)} dosya")
            buf = io.StringIO()
            w = csv.writer(buf, lineterminator="\n")
            w.writerow(["#pcs7_manifest", MANIFEST_VERSION, src.label, datetime.now().isoformat(timespec="minutes"),
                        "deep" if deep else ""])
            w.writerow(["rel", "size", "mtime", "included", "not"])
            w.writerows(rows)
            zf.writestr(MANIFEST, buf.getvalue().encode("utf-8"))
            _write_pdl_info(zf, src, log, stats)
    log(f"Paket: {out_zip} — {stats['included']}/{stats['files']} dosya içerikli, "
        f"{stats['bytes_included'] / 1e6:.0f} MB / {stats['bytes_total'] / 1e6:.0f} MB "
        f"(zip: {out_zip.stat().st_size / 1e6:.0f} MB)")
    if deep:
        log(f"Derin paket: {stats['deep_files']} dosya, {stats['deep_bytes'] / 1e6:.0f} MB; "
            f"bütçe / boyut nedeniyle alınmayan: {stats['deep_skipped']} (manifest 'not' sütunu)")
    return stats


def _write_pdl_info(zf: zipfile.ZipFile, src: Source, log, stats: dict) -> None:
    """Custom PDL'ler pakete yalnız liste olarak girer; picture boyutu / gömülü script bilgisi PDL içeriğinden gelir. Tam backup
    okunurken her custom PDL için küçük özet satırı yazılır (`_pcs7_pdl_info.csv`: genişlik, yükseklik, C / VBS action var mı,
    kaydeden WinCC sürümü); `PackageSource` bunu os_detail'e sunar -> paket = orijinal. Hata paketi durdurmaz."""
    from .parsers.os_detail import PDL_INFO_FILE, PDL_INFO_HEADER, PDL_INFO_VERSION, collect_pdl_info_rows
    try:
        rows = collect_pdl_info_rows(src, log)
    except Exception as ex:  # noqa: BLE001
        stats["errors"].append(f"PDL özeti: {type(ex).__name__}: {ex}")
        log(f"UYARI: PDL özeti alınamadı ({ex})")
        return
    stats["pdl_info"] = len(rows)
    if not rows:
        return
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([PDL_INFO_HEADER, PDL_INFO_VERSION])
    w.writerow(["rel", "kind", "width", "height", "c_action", "vbs_action", "saved_with"])
    w.writerows(rows)
    zf.writestr(PDL_INFO_FILE, buf.getvalue().encode("utf-8"))


def _add(zf: zipfile.ZipFile, src: Source, e, limit: int | None = None) -> None:
    """limit: sadece ilk `limit` bayt paketlenir (PDL yapı prob'u: dosya kesik, manifest orijinal boyutu tutar)."""
    zi = zipfile.ZipInfo(e.rel, date_time=_zip_time(e.mtime))
    zi.compress_type = zipfile.ZIP_DEFLATED
    left = limit if limit is not None else e.size + (1 << 30)
    with open(src.materialize(e.rel), "rb") as f, zf.open(zi, "w", force_zip64=e.size > 2_000_000_000) as dst:
        while left > 0:
            b = f.read(min(1 << 20, left))
            if not b:
                break
            dst.write(b)
            left -= len(b)


def _zip_time(ts: float) -> tuple:
    try:
        t = datetime.fromtimestamp(ts).timetuple()[:6]
    except (OverflowError, OSError, ValueError):
        t = (1980, 1, 1, 0, 0, 0)
    return t if t[0] >= 1980 else (1980, 1, 1, 0, 0, 0)


def read_manifest(data: bytes, bad: list[str] | None = None) -> tuple[str, list[tuple[str, int, float, bool]]]:
    """(orijinal kaynak etiketi, [(rel, size, mtime, included)]). Okunamayan satırlar atlanır ve `bad`'e eklenir."""
    rd = csv.reader(io.StringIO(data.decode("utf-8", "replace")))
    head = next(rd, None)
    if not head or head[0] != "#pcs7_manifest":
        raise ValueError("geçersiz manifest")
    next(rd, None)
    out = []
    for r in rd:
        if len(r) >= 4:
            try:
                out.append((r[0], int(r[1]), float(r[2]), r[3] == "1"))
            except ValueError:          # bozuk satır (elle düzenlenmiş / kesik manifest): atla, bildir
                if bad is not None:
                    bad.append(",".join(r)[:200])
    return (head[2] if len(head) > 2 else ""), out


__all__ = ["MANIFEST", "collect", "deep_candidate", "needed", "read_manifest"]
