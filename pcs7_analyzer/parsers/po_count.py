"""
Process Object (PO) sayımı: backup'tan okunabilen üç kaynak.

1. OS PO: `wincproj/<OS>/Info.LicCount` -> `ProcessObjects: N` (WinCC'nin kendi sayımı).
2. AS RT PO üst sınırı: `meldeom/MELDOM.DBF` (OBJTYPE 17960961 = instance, PARTYPN = FB tipi;
   17960962 = mesaj, PAROI = bağlı instance OBJID). 'Mesajlı ve driver olmayan instance' sayısı = ÜST SINIR
   (S7_m_c bilgisini görmez). Her proje (AS) kendi MELDOM'una sahiptir: toplam = projelerin toplamı (library .s7l hariç);
   MELDOM içinde AS / CPU anahtarı yok (blok instance'ları tek birimde), AS başına bölünemez. TransferLog ile yerel
   karşılaştırma: biri tam (1241 = 1241), biri +1 -> kesin sayılmaz (`as_po_meldom`, `as_po_meldom_vs_exact`).
3. AS RT PO (belgeye uyan sayım): `protocols/OS_Compiling/*_TransferLog.zip` ve `wincproj/<OS>/TRANSFER.LOG`:
   structured tag oluşan instance'lar ∩ mesaj origin'i (driver hariç). Tam compile state'i sıfırlar, delta'lar
   sırayla uygulanır.

Hiçbir değer kesin değildir: değer kaynağı ve kaynak dosya tarihi birlikte döner; None = manuel girilecek.
Okuma sadece; bozuk dosya çökertmez (`unknown` verilirse UnknownRecorder'a yazılır).
"""
from __future__ import annotations

import collections
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import source as _source
from .wincc import transferlog_options

OBJ_INSTANCE = 17960961
OBJ_MESSAGE = 17960962

_LIC_RE = re.compile(r"^\s*(\w+)\s*:\s*(\d+)\s*$")
_TAG_RE = re.compile(r"^(\S+)\s+S7\$Program\(\d+\)/(\S+)\s+Structured tag\s+(\w+)")
_MSG_RE = re.compile(r"^([A-Z][A-Z_0-9]*)\s+(\d+)\.(\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
_PARTYP_RE = re.compile(r"^(S?FB)\s*(\d+)$", re.I)

# Driver sayılan library'ler (subblk.classify_author çıktısı): PO'da sayılmaz.
DRIVER_LIBRARIES = {"Basis Library", "CFC ELEMENTA"}


@dataclass
class PoEstimate:
    os_po: int | None = None
    os_po_src: str = ""
    os_po_date: float | None = None          # kaynak dosya mtime (epoch)
    as_po_exact: int | None = None
    as_po_exact_src: str = ""
    as_po_exact_date: float | None = None
    as_po_upper: int | None = None
    as_po_upper_src: str = ""
    # MELDOM'dan driver FB'ler (TransferLog kuralıyla aynı dışlama: Basis Library / ELEMENTA) çıkarılarak PROJE başına sayım:
    # {MELDOM.DBF rel: n}; library projeleri (.s7l) toplama girmez. as_po_meldom = proje toplamı (kaynak 'meldom_driver_excluded').
    # Doğrulama (yerel, 2 proje): TransferLog = 1241 iken toplam 1241 (tam), TransferLog = 370 iken 371 (+1: MELDOM ES'in güncel
    # durumu, TransferLog son OS compile) -> kesin sayılmaz, as_po_exact'a TERFİ ETMEZ; as_po_upper bu toplamdır.
    as_po_meldom: int | None = None
    as_po_meldom_src: str = ""
    as_po_by_project: dict = field(default_factory=dict)
    as_po_library_projects: list = field(default_factory=list)
    as_po_meldom_vs_exact: tuple | None = None   # (meldom_toplam, transferlog_exact) - ikisi de varsa; fark raporlanır
    os_po_by_project: dict = field(default_factory=dict)   # {rel: (N, mtime)}
    # Archive tag: Info.LicCount `ArchiveTags` + `ArchiveLongTimeTags` HAM ayrı saklanır: {rel: (tags, long_time_tags, mtime)};
    # 0 + 0 olan kopyalar (standby / client) yazılmaz. os_archive_tags = proje değerlerinin toplamı (tags + long time).
    os_archive_by_project: dict = field(default_factory=dict)
    os_archive_tags: int | None = None
    # WinCC TRANSFER.LOG başlığı (compile seçenekleri): {rel: transferlog_options sonucu}; yalnız wincproj/<OS>/TRANSFER.LOG
    compile_options: dict = field(default_factory=dict)
    source_notes: list = field(default_factory=list)


def _unk(unknown, module: str, path: str, reason: str) -> None:
    if unknown is not None:
        try:
            unknown.add(module, path, reason)
        except Exception:  # noqa: BLE001 - kayıt hatası analizi durdurmaz
            pass


# ---------------------------------------------------------------- LicCount
def parse_liccount(text: str) -> dict[str, int]:
    """`Anahtar: N` satırları (CRLF/boş/bozuk satır toleranslı) -> {anahtar: N}."""
    out: dict[str, int] = {}
    for line in (text or "").splitlines():
        m = _LIC_RE.match(line.replace("\x00", ""))
        if m:
            out[m.group(1)] = int(m.group(2))
    return out


def _decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="ignore")
    return raw.decode("latin1", errors="ignore")


def read_liccount_all(src_or_path, rel: str | None = None) -> dict[str, int] | None:
    """Info.LicCount -> {anahtar: N} (ProcessObjects, ArchiveTags, ArchiveLongTimeTags …). Dosya yok / okunamaz -> None."""
    try:
        if rel is not None:
            raw = src_or_path.read_bytes(rel)
        else:
            raw = _source.long_path(Path(src_or_path)).read_bytes()
    except Exception:  # noqa: BLE001
        return None
    return parse_liccount(_decode(raw))


def read_liccount(src_or_path, rel: str | None = None) -> int | None:
    """
    Info.LicCount -> ProcessObjects. src_or_path: dosya Path'i (rel verilmez) veya Source (+ rel).
    Dosya yok / okunamaz / anahtar yok -> None.
    """
    vals = read_liccount_all(src_or_path, rel)
    return None if vals is None else vals.get("ProcessObjects")


# ------------------------------------------------------------------ MELDOM
def _meldom_raw(dbf: Path, unknown=None) -> tuple[dict, int]:
    """{(kind, nr): [instance, mesajlı]} ; kind 'FB' / 'SFB'. Ayrıca PARTYPN'siz instance sayısı."""
    from .._vendor import dbfread

    try:
        t = dbfread.DBF(str(_source.long_path(Path(dbf))), encoding="latin1", char_decode_errors="ignore",
                        ignore_missing_memofile=True)
        rows = list(t)
    except Exception as ex:  # noqa: BLE001
        _unk(unknown, "po_count", str(dbf), f"MELDOM.DBF okunamadı ({type(ex).__name__})")
        return {}, 0
    with_msg = {r.get("PAROI") for r in rows if r.get("OBJTYPE") == OBJ_MESSAGE}
    out: dict = {}
    untyped = 0
    for r in rows:
        if r.get("OBJTYPE") != OBJ_INSTANCE:
            continue
        m = _PARTYP_RE.match(str(r.get("PARTYPN") or "").strip())
        if not m:
            untyped += 1
            continue
        key = (m.group(1).upper(), int(m.group(2)))
        c = out.setdefault(key, [0, 0])
        c[0] += 1
        if r.get("OBJID") in with_msg:
            c[1] += 1
    return out, untyped


def meldom_instances(dbf: Path, unknown=None) -> dict[int, tuple[int, int]]:
    """{fb_no: (instance_sayısı, mesajlı_sayısı)}; sadece FB (SFB ayrı: PO'da sayılmaz)."""
    raw, _ = _meldom_raw(dbf, unknown)
    return {nr: (v[0], v[1]) for (kind, nr), v in raw.items() if kind == "FB"}


def as_po_upper(dbf: Path, driver_fbs=(), unknown=None) -> int | None:
    """Mesajlı, driver olmayan FB instance sayısı (üst sınır). MELDOM okunamazsa None."""
    raw, _ = _meldom_raw(dbf, unknown)
    if not raw:
        return None
    drv = set(driver_fbs or ())
    return sum(v[1] for (kind, nr), v in raw.items() if kind == "FB" and nr not in drv)


# ------------------------------------------------------------- TransferLog
@dataclass
class TransferState:
    structs: dict = field(default_factory=dict)      # {instance: tip adı}
    msg_origins: set = field(default_factory=set)
    created: int = 0
    deleted: int = 0
    duplicates: int = 0                              # aynı instance için mükerrer 'created' satırı
    logs: int = 0
    full_logs: int = 0


def transferlog_state(logs, state: TransferState | None = None) -> TransferState:
    """
    logs: sırayla [(ad, metin)]. 'Scope of compilation: Entire OS' içeren log state'i sıfırlar (tam compile);
    diğerleri delta olarak uygulanır. 'deleted' struct'ı siler; mükerrer 'created' tek sayılır.
    """
    st = state or TransferState()
    for _name, text in logs:
        st.logs += 1
        if re.search(r"^Scope of compilation:\s*Entire OS", text, re.M):
            st.full_logs += 1
            st.structs.clear()
            st.msg_origins.clear()
        for line in text.splitlines():
            m = _TAG_RE.match(line)
            if m:
                name, typ, act = m.groups()
                if act.lower() == "deleted":
                    if st.structs.pop(name, None) is not None:
                        st.deleted += 1
                    st.msg_origins.discard(name)
                else:
                    if name in st.structs:
                        st.duplicates += 1
                    else:
                        st.created += 1
                    st.structs[name] = typ
                continue
            m = _MSG_RE.match(line)
            if m:
                st.msg_origins.add(m.group(7))
    return st


def _transfer_logs(src, unknown=None) -> tuple[list, float | None, list]:
    """Source'tan sıralı TransferLog metinleri: ([(ad, metin)], en yeni log mtime, notlar)."""
    notes: list[str] = []
    found: dict[str, tuple[str, float]] = {}      # anahtar (zip adı) -> (rel, mtime)
    zips: dict[str, float] = {}
    for e in src.entries:
        low = e.rel.lower()
        if "/os_compiling/" not in "/" + low:
            continue
        if _source.NESTED_SEP in e.rel and e.name.upper() == "TRANSFER.LOG":
            found[e.rel.split(_source.NESTED_SEP, 1)[0]] = (e.rel, e.mtime)
        elif low.endswith("transferlog.zip"):
            zips[e.rel] = e.mtime
    out: list = []
    newest = None
    for key in sorted(set(found) | set(zips), key=lambda k: k.rsplit("/", 1)[-1].lower()):
        try:
            if key in found:
                rel, mt = found[key]
                text = _decode(src.read_bytes(rel))
            else:
                mt = zips[key]
                with zipfile.ZipFile(io.BytesIO(src.read_bytes(key))) as zf:
                    nm = next((n for n in zf.namelist() if n.upper().endswith("TRANSFER.LOG")), None)
                    if nm is None:
                        _unk(unknown, "po_count", key, "TransferLog.zip içinde TRANSFER.LOG yok")
                        continue
                    text = _decode(zf.read(nm))
                    d = zf.getinfo(nm).date_time
                    import time as _t
                    try:
                        mt = _t.mktime(d + (0, 0, -1))
                    except (OverflowError, ValueError):
                        pass
        except Exception as ex:  # noqa: BLE001 - bozuk zip / okunamayan: atla
            _unk(unknown, "po_count", key, f"TransferLog okunamadı ({type(ex).__name__})")
            notes.append(f"{key}: okunamadı")
            continue
        out.append((key.rsplit("/", 1)[-1], text))
        newest = max(newest or 0.0, mt or 0.0)
    return out, newest, notes


# ------------------------------------------------------------ driver bilgisi
def driver_info(src, unknown=None) -> tuple[set, set]:
    """Block klasörlerinden (driver FB numaraları, driver FB adları BÜYÜK HARF). Header'sız FB bilinmez."""
    from . import subblk

    nums: set[int] = set()
    names: set[str] = set()
    for e in src.entries:
        if e.name.upper() != "SUBBLK.DBF" or "/ombstx/offline/" not in "/" + e.rel.lower():
            continue
        try:
            bf = subblk.parse_subblk(src.materialize_with_memo(e.rel), with_instances=False)
        except Exception as ex:  # noqa: BLE001
            _unk(unknown, "po_count", e.rel, f"SUBBLK okunamadı ({type(ex).__name__})")
            continue
        for h in bf.blocks:
            if h.kind == "FB" and h.library in DRIVER_LIBRARIES:
                nums.add(h.number)
                if h.name:
                    names.add(h.name.upper())
                if h.family:
                    names.add(h.family.upper())
    return nums, names


# ---------------------------------------------------------------- toplam
def _library_prefixes(src) -> set[str]:
    """Doğrudan altında .s7l bulunan proje klasörleri (küçük harf prefix): library projesi, AS PO toplamına girmez."""
    out: set[str] = set()
    for e in src.entries:
        if e.name.lower().endswith(".s7l"):
            out.add(e.rel.lower().rpartition("/")[0])
    return out


def po_estimate(src, driver_fbs=None, driver_types=None, unknown=None) -> PoEstimate:
    """
    src: Source veya yol. driver_fbs / driver_types verilmezse block klasörlerinden okunur (header'sız driver
    bilinmez -> as_po_* biraz yüksek çıkabilir).
    """
    own = False
    if not hasattr(src, "entries"):
        src = _source.open_source(Path(src))
        own = True
    est = PoEstimate()
    try:
        # 1) OS PO
        best = None
        for e in src.entries:
            if e.name.lower() != "info.liccount":
                continue
            vals = read_liccount_all(src, e.rel)
            n = None if vals is None else vals.get("ProcessObjects")
            if vals and ("ArchiveTags" in vals or "ArchiveLongTimeTags" in vals):
                a, lt = vals.get("ArchiveTags", 0), vals.get("ArchiveLongTimeTags", 0)
                if a or lt:
                    est.os_archive_by_project[e.rel] = (a, lt, e.mtime)
            if n is None:
                _unk(unknown, "po_count", e.rel, "Info.LicCount okunamadı veya ProcessObjects yok")
                continue
            est.os_po_by_project[e.rel] = (n, e.mtime)
            if best is None or n > best[0]:
                best = (n, e.rel, e.mtime)
        if est.os_archive_by_project:
            est.os_archive_tags = sum(a + lt for a, lt, _ in est.os_archive_by_project.values())
        for e in src.entries:       # wincproj/<OS>/TRANSFER.LOG başlığı: compile wizard seçenekleri (iç zip'tekiler hariç)
            if e.name.upper() != "TRANSFER.LOG" or _source.NESTED_SEP in e.rel or "/os_compiling/" in "/" + e.rel.lower():
                continue
            try:
                opts = transferlog_options(_decode(src.read_bytes(e.rel)))
            except Exception as ex:  # noqa: BLE001
                _unk(unknown, "po_count", e.rel, f"TRANSFER.LOG başlığı okunamadı ({type(ex).__name__})")
                continue
            if opts:
                opts["mtime"] = e.mtime
                est.compile_options[e.rel] = opts
        if best:
            est.os_po, est.os_po_src, est.os_po_date = best
            if len(est.os_po_by_project) > 1:
                est.source_notes.append("Birden fazla OS projesi: en büyük ProcessObjects değeri alındı ("
                                        + ", ".join(f"{k}={v[0]}" for k, v in est.os_po_by_project.items()) + ")")
        else:
            est.source_notes.append("Info.LicCount yok: OS PO manuel girilecek")

        if driver_fbs is None or driver_types is None:
            nums, names = driver_info(src, unknown)
            driver_fbs = nums if driver_fbs is None else driver_fbs
            driver_types = names if driver_types is None else driver_types
        drv_t = {str(t).upper() for t in (driver_types or ())}

        # 2) AS üst sınır (MELDOM)
        libs = _library_prefixes(src)
        for e in src.entries:
            if e.name.upper() == "MELDOM.DBF" and "/meldeom/" in "/" + e.rel.lower():
                try:
                    p = src.materialize_with_memo(e.rel)
                except Exception as ex:  # noqa: BLE001
                    _unk(unknown, "po_count", e.rel, f"MELDOM açılamadı ({type(ex).__name__})")
                    continue
                n = as_po_upper(p, driver_fbs, unknown)
                if n is None:
                    continue
                prefix = e.rel.lower().rsplit("/meldeom/", 1)[0] if "/meldeom/" in e.rel.lower() else ""
                if prefix in libs:                       # .s7l library projesi: AS PO değil
                    est.as_po_library_projects.append(e.rel)
                    continue
                est.as_po_by_project[e.rel] = n
        if est.as_po_by_project:
            # AS RT PO = tüm AS projelerinin toplamı (her proje kendi MELDOM'u); en büyük değer üst sınır DEĞİLDİR
            est.as_po_meldom = sum(est.as_po_by_project.values())
            est.as_po_meldom_src = "meldom_driver_excluded"
            est.as_po_upper = est.as_po_meldom
            est.as_po_upper_src = (max(est.as_po_by_project, key=est.as_po_by_project.get)
                                   if len(est.as_po_by_project) == 1 else f"{len(est.as_po_by_project)} MELDOM.DBF toplamı")
        if est.as_po_upper is None:
            est.source_notes.append("MELDOM.DBF yok / okunamadı: AS PO üst sınırı bulunamadı")
        else:
            est.source_notes.append("AS PO üst sınırı: S7_m_c bilgisi okunmaz, gerçek değer bundan küçük olabilir")

        # 3) TransferLog
        logs, newest, notes = _transfer_logs(src, unknown)
        est.source_notes += notes
        if logs:
            st = transferlog_state(logs)
            if st.full_logs == 0:
                est.source_notes.append("TransferLog'larda tam compile yok: delta sayımı eksik olabilir")
            exact = {o for o in st.msg_origins if o in st.structs
                     and st.structs[o].split("/")[-1].upper() not in drv_t}
            est.as_po_exact = len(exact)
            est.as_po_exact_src = f"protocols/OS_Compiling ({st.logs} TransferLog, {st.full_logs} tam compile)"
            est.as_po_exact_date = newest
            if est.as_po_meldom is not None:
                est.as_po_meldom_vs_exact = (est.as_po_meldom, est.as_po_exact)
                if est.as_po_meldom != est.as_po_exact:
                    est.source_notes.append(f"MELDOM (driver hariç, proje toplamı) {est.as_po_meldom} ↔ TransferLog "
                                            f"{est.as_po_exact}: fark {est.as_po_meldom - est.as_po_exact:+d}")
            if st.duplicates:
                est.source_notes.append(f"TransferLog'ta {st.duplicates} mükerrer 'created' satırı tek sayıldı")
        else:
            est.source_notes.append("TransferLog yok: AS PO (belgeye uyan sayım) manuel girilecek")
    finally:
        if own:
            src.close()
    return est


__all__ = ["PoEstimate", "TransferState", "parse_liccount", "read_liccount", "meldom_instances", "as_po_upper",
           "transferlog_state", "driver_info", "po_estimate", "read_liccount_all",
           "transferlog_options"]
