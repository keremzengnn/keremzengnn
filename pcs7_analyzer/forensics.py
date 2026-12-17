"""
Forensic özet (DAHİLİ; yalnız forensic_coverage.json): backup tamlığı, parser kapsamı, kullanılmayan dosya listesi, coverage %.

- Tamlık: zip bütünlüğüne DEĞİL; multiproject meta, AS / OS projeleri, library, wincproj, PC station, export varlığına bakar.
- Parser kapsamı: `readiness.coverage_table` satırlarından türetilir (ikinci hesap yok).
- Kullanılmayan dosya: dosya listesi (manifest) - `collect.needed` (içeriği okunmayanlar), maskeli yol; unknown.log ile birleşik.
- Coverage %: `readiness.coverage_pct` (report.backup_confidence ile aynı eşikler, tek kaynak).
Kullanıcı satırında yüzde / etiket yok: `completeness_label` düz Türkçe tek cümle verir.
"""
from __future__ import annotations

import heapq

COMPLETE, MOSTLY, PARTIAL, SEVERE, UNKNOWN = "COMPLETE", "MOSTLY COMPLETE", "PARTIAL", "SEVERELY INCOMPLETE", "UNKNOWN"
LEVELS = (COMPLETE, MOSTLY, PARTIAL, SEVERE, UNKNOWN)
PARSER_STATUSES = ("DETECTED", "PARSABLE", "PARTIALLY", "UNSUPPORTED", "NO DATA")
FORENSICS_SCHEMA = 1
UNUSED_MAX = 200

_LABELS = {COMPLETE: "tam", MOSTLY: "büyük kısmı tam", PARTIAL: "kısmen", SEVERE: "yetersiz", UNKNOWN: "belirlenemedi"}
_COMP_LABEL = {"multiproject": "multiproject (.s7f)", "as_projects": "AS projesi / block klasörleri", "hw": "HW Config",
               "netpro": "NetPro", "symbol": "symbol table", "os": "OS projesi (wincproj)", "library": "library projesi",
               "exports": "export dosyaları", "pc_station": "PC station kayıtları"}


def _mask(rel: str) -> str:
    try:
        from .inventory import mask_path
        return mask_path(rel)
    except Exception:  # noqa: BLE001 - maskeleme yoksa yol yazılmaz
        return "<yol>"


# ---------------------------------------------------------------------------
# (c) kullanılmayan dosyalar
# ---------------------------------------------------------------------------
_SUBSYS_DIRS = (("/homsave7/", "hw"), ("/s7hstatx/", "hw"), ("/s7netze/", "netpro"), ("/ombstx/", "blocks"), ("/ydbs/", "symbol"),
                ("/s7asrcom/", "source"), ("/s7cfc/", "chart"), ("/amobjs/", "plant"), ("/xutils/", "xutils"),
                ("/es_loc/", "chart"), ("/es_glob/", "chart"), ("/archivemanager/", "runtime_archive"),
                ("/scriptlib/", "scripts"), ("/scriptact/", "scripts"), ("/pas/", "scripts"), ("/gracs/", "os"),
                ("/wincproj/", "os"), ("/diagnos", "diag"), ("/routecontrol/", "route_control"))
_SUBSYS_EXT = {".pdl": "os", ".mdf": "mdf", ".ldf": "mdf", ".gsd": "gsd", ".gse": "gsd", ".gsg": "gsd", ".sbb": "batch",
               ".sbx": "batch", ".awl": "source", ".scl": "source", ".evtx": "diag", ".fct": "scripts", ".pck": "runtime_archive",
               ".vhd": "pc_image", ".vhdx": "pc_image", ".vmdk": "pc_image", ".wim": "pc_image", ".tib": "pc_image",
               ".e01": "pc_image", ".dbf": "", ".dbt": ""}


def _ext(name: str) -> str:
    i = name.rfind(".")
    return name[i:].lower() if i > 0 else ""


def probable_subsystem(rel: str) -> str:
    low = "/" + rel.lower().replace("!/", "/")
    name = low.rsplit("/", 1)[-1]
    if name.startswith("gsdml") and name.endswith(".xml"):
        return "gsdml"
    if name == "cfc_hwc_data.xml" or (name.endswith(("_ps.csv", "_b.csv")) and "/global/" in low):
        return "cfc"
    if name == "mp_overview.xml" and "/sct/" in low:
        return "netpro"
    if name == "batch.ini" or "/batchprj/" in low:
        return "batch"                              # SIMATIC BATCH proje izi (BatchPrj/batch.ini); içerik okunmaz
    ext = _ext(name)
    for d, k in _SUBSYS_DIRS:
        if d in low:
            return k
    return _SUBSYS_EXT.get(ext) or "bilinmiyor"


def _reason(rel: str, size: int, wdirs: tuple, needed) -> str:
    sub = probable_subsystem(rel)
    try:
        if needed(rel, 0, wdirs):
            return "boyut sınırı aşıldı: içerik okunmadı"
    except Exception:  # noqa: BLE001
        pass
    if sub == "source":
        return "müşteri kaynak kodu: yalnız dosya adı / sayısı kullanılır"
    if sub in ("os", "mdf", "runtime_archive", "gsd", "gsdml", "batch", "route_control", "pc_image"):
        return "yalnız varlık / sayı kullanılır, içerik okuyucusu yok"
    if sub == "bilinmiyor":
        return "tanınmayan dosya: analiz bu dosyayı kullanmaz"
    return "bu alt sistemde bu dosyanın içeriği okunmaz"


def scan_unused(entries) -> dict:
    """Dosya listesi - `collect.needed`: içeriği okunmayan dosyalar. Yollar maskeli; en büyük `UNUSED_MAX` dosya listelenir."""
    from .collect import needed, wincc_roots
    rels = [e.rel for e in entries]
    wdirs = wincc_roots(rels)
    by_ext: dict[str, list[int]] = {}
    by_sub: dict[str, list[int]] = {}
    n = total = 0
    heap: list[tuple[int, str]] = []
    for e in entries:
        if needed(e.rel, e.size, wdirs):
            continue
        n += 1
        total += e.size
        x = by_ext.setdefault(_ext(e.name) or "(uzantısız)", [0, 0])
        x[0] += 1
        x[1] += e.size
        s = by_sub.setdefault(probable_subsystem(e.rel), [0, 0])
        s[0] += 1
        s[1] += e.size
        item = (e.size, e.rel)
        if len(heap) < UNUSED_MAX:
            heapq.heappush(heap, item)
        else:
            heapq.heappushpop(heap, item)
    top = sorted(heap, key=lambda t: (-t[0], t[1]))
    listed = [{"path": _mask(rel), "extension": _ext(rel.rsplit("/", 1)[-1]) or "(uzantısız)", "size": size,
               "probable_subsystem": probable_subsystem(rel), "reason": _reason(rel, size, wdirs, needed),
               "is_table": _ext(rel.rsplit("/", 1)[-1]) in (".dbf", ".dbt", ".tab", ".mdf"), "source": "never_opened"}
              for size, rel in top]
    return {"total_files": len(entries), "unused_count": n, "unused_bytes": total,
            "by_extension": {k: {"count": v[0], "bytes": v[1]} for k, v in sorted(by_ext.items(), key=lambda kv: (-kv[1][1], kv[0]))},
            "by_subsystem": {k: {"count": v[0], "bytes": v[1]} for k, v in sorted(by_sub.items())},
            "listed": len(listed), "entries": listed}


def unused_files(o) -> dict:
    """Kullanılmayan dosya / tablo listesi: discovery taraması (hiç açılmayan) + unknown.log (açılıp okunamayan) birleşik."""
    base = getattr(o.discovery, "unused", None)
    out = dict(base) if base else {"total_files": getattr(o.discovery, "n_files", 0), "unused_count": 0, "unused_bytes": 0,
                                   "by_extension": {}, "by_subsystem": {}, "listed": 0, "entries": [], "scanned": False}
    out.setdefault("scanned", bool(base))
    out["entries"] = list(out.get("entries", []))
    unk = getattr(o, "unknown", None)
    failed = []
    for e in (unk.entries if unk is not None else [])[:UNUSED_MAX]:
        p = e.path if e.path and e.path != "-" else ""
        failed.append({"path": _mask(p) if p else "-", "extension": _ext(p.rsplit("/", 1)[-1]) if p else "",
                       "size": None, "probable_subsystem": e.module, "reason": e.reason, "reason_class": e.cls(),
                       "is_table": False, "source": "unknown_log"})
    out["entries"] += failed
    out["unread_count"] = len(unk.entries) if unk is not None else 0
    return out


# ---------------------------------------------------------------------------
# (a) backup tamlığı
# ---------------------------------------------------------------------------
def completeness(o) -> dict:
    from .readiness import confidence_level
    d = o.discovery
    mk = d.markers or {}
    real_os = [p for p in d.os_projects if not getattr(p, "is_library", False)]
    full = [b for b in d.block_folders if not b.is_empty and not getattr(b, "is_library", False)]
    exports = bool(d.cfg_exports or d.symbol_exports or d.wincc_exports or d.installed_sw_files or d.alm_key_files)
    kinds = d.input_kinds()
    recognized = bool(d.projects or d.multiprojects or d.libraries or real_os or d.block_folders or d.s7h_files or exports)
    netpro = getattr(o, "netpro", None)
    step7 = bool(d.projects or d.block_folders)
    os_only = bool(real_os and not d.projects)
    pc = bool(mk.get("homsave7") or (netpro is not None and getattr(netpro, "pc_stations", None)))
    no_dbt = sum(1 for b in full if not b.dbt)
    comps = [  # key, weight, applicable, score 0..1
        ("multiproject", 1, bool(len(d.projects) > 1 or d.multiprojects), 1.0 if d.multiprojects else 0.0),
        ("as_projects", 3, not os_only, 0.0 if not full else (0.5 if no_dbt else 1.0)),
        ("hw", 2, step7, 1.0 if (d.cfg_exports or mk.get("homsave7")) else 0.5 if d.s7h_files else 0.0),
        ("netpro", 1, step7, 1.0 if mk.get("s7netze") else 0.0),
        ("symbol", 1, step7, 1.0 if (d.symbol_tables or d.symbol_exports) else 0.0),
        ("os", 2, True, 0.0 if not real_os else (1.0 if any(p.n_files > 1 for p in real_os) else 0.5)),
        ("library", 1, step7, 1.0 if d.libraries else 0.0),
        ("exports", 1, True, 1.0 if exports else 0.0),
        ("pc_station", 1, step7, 1.0 if pc else 0.0),
    ]
    app = [c for c in comps if c[2]]
    wsum = sum(c[1] for c in app)
    pct = round(100.0 * sum(c[1] * c[3] for c in app) / wsum, 1) if wsum else 0.0
    missing = [c[0] for c in app if c[3] < 1.0]
    if not recognized or not wsum:
        level = UNKNOWN
    else:
        level = {"full": COMPLETE, "most": MOSTLY, "partial": PARTIAL, "low": SEVERE}[confidence_level(pct, not missing)]
    unk = getattr(o, "unknown", None)
    return {"level": level, "score_pct": pct, "missing": missing, "input_kinds": kinds,
            "damaged_hints": sum(1 for e in (unk.entries if unk is not None else []) if e.cls() == "L"),
            "components": [{"key": c[0], "weight": c[1], "applicable": c[2], "score": c[3]} for c in comps],
            "basis": "multiproject meta + AS / OS projeleri + library + wincproj + PC station + export varlığı (zip bütünlüğü değil)"}


def completeness_label(o) -> str:
    """Full rapor 'Backup içeriği ve yeterlilik' için tek satır düz Türkçe etiket (yüzde yok)."""
    c = completeness(o)
    txt = f"Backup tamlığı: {_LABELS[c['level']]}"
    if c["missing"] and c["level"] != UNKNOWN:
        txt += " (eksik: " + ", ".join(_COMP_LABEL.get(k, k) for k in c["missing"][:4]) + ")"
    return txt + "."


# ---------------------------------------------------------------------------
# (b) parser kapsamı
# ---------------------------------------------------------------------------
def parser_status(r) -> str:
    read, found = str(r.read).strip(), str(r.found).strip()
    if read.startswith("Evet"):
        return "PARSABLE"
    if read.startswith("Kısmen"):
        return "PARTIALLY"
    if found.startswith("Hayır"):
        return "NO DATA"
    m = r.method or ""
    return "UNSUPPORTED" if ("içerik okunmaz" in m or m.startswith("okunmadı")) else "DETECTED"


def parser_coverage(o) -> dict:
    from .readiness import coverage_table
    rows = [{"key": r.key, "subsystem": r.subsystem, "parser_status": parser_status(r), "parser_method": r.method}
            for r in coverage_table(o)]
    counts = {s: 0 for s in PARSER_STATUSES}
    for r in rows:
        counts[r["parser_status"]] += 1
    return {"counts": counts, "rows": rows}


# ---------------------------------------------------------------------------
# (d) DBF başlık kataloğu (matris 6; DAHİLİ: yalnız şema / offset / sayı, hücre içeriği yok)
# ---------------------------------------------------------------------------
DBF_CATALOG_MAX_TABLES = 2000          # ayrıntı satırı sınırı (özet sayıları tüm tabloları kapsar)
DBF_DELETED_SCAN_BYTES = 64 * 1024 * 1024   # tablo başına silinmiş-kayıt taraması üst sınırı
_DBF_VERSIONS = {0x02: "FoxBase", 0x03: "dBase III", 0x04: "dBase IV", 0x05: "dBase V", 0x30: "Visual FoxPro",
                 0x31: "Visual FoxPro (autoincrement)", 0x32: "Visual FoxPro (varchar)", 0x83: "dBase III + memo",
                 0x8B: "dBase IV + memo", 0x8E: "dBase IV SQL", 0xF5: "FoxPro 2 + memo", 0xFB: "FoxBase"}
# dBase dil sürücüsü bayt (offset 29) -> kod sayfası (yaygın, belgelenmiş değerler)
_DBF_LDID = {0x01: "cp437", 0x02: "cp850", 0x03: "cp1252", 0x57: "cp1252", 0x58: "cp1252", 0x59: "cp1252", 0x64: "cp852",
             0x65: "cp866", 0x66: "cp865", 0xC8: "cp1250", 0xC9: "cp1251", 0xCA: "cp1254", 0xCB: "cp1253"}
_MEMO_TYPES = ("M", "B", "G", "P")


def _safe_name(b: bytes) -> str:
    s = b.split(b"\x00", 1)[0].decode("latin1", "replace")
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in s)


def _count_deleted(path, nrec: int, hlen: int, rlen: int) -> tuple[int, bool]:
    """Silinmiş (ilk bayt '*') kayıt sayısı, tarama tamam mı. Yalnız ilk bayt sayılır; içerik okunup saklanmaz."""
    done = deleted = 0
    budget = DBF_DELETED_SCAN_BYTES
    step = max(1, (1 << 20) // rlen)
    with open(path, "rb") as f:
        f.seek(hlen)
        while done < nrec:
            take = min(step, nrec - done, max(1, budget // rlen))
            if budget < rlen:
                return deleted, False
            buf = f.read(take * rlen)
            got = len(buf) // rlen
            if got == 0:
                break
            deleted += buf[:got * rlen:rlen].count(b"*")
            done += got
            budget -= got * rlen
    return deleted, True


def dbf_table_header(head: bytes, size: int) -> dict:
    """DBF başlık baytlarından şema satırı (saf fonksiyon; dosya açmaz). Bozuk başlık -> status 'bozuk_başlık'."""
    if len(head) < 33:
        return {"status": "bozuk_başlık", "reason": "başlık 33 bayttan kısa"}
    ver = head[0]
    nrec = int.from_bytes(head[4:8], "little")
    hlen = int.from_bytes(head[8:10], "little")
    rlen = int.from_bytes(head[10:12], "little")
    ldid = head[29]
    if hlen < 33 or rlen < 1:
        return {"status": "bozuk_başlık", "reason": "başlık / kayıt uzunluğu geçersiz", "version_byte": f"0x{ver:02X}"}
    fields, off, pos = [], 1, 32
    while pos + 32 <= min(len(head), hlen) and head[pos] != 0x0D:
        d = head[pos:pos + 32]
        fields.append({"name": _safe_name(d[:11]), "type": chr(d[11]) if 32 <= d[11] < 127 else "?",
                       "length": d[16], "decimals": d[17], "offset": off})
        off += d[16]
        pos += 32
    expect = hlen + nrec * rlen
    return {"status": "ok" if size >= expect else "kesik", "version_byte": f"0x{ver:02X}",
            "version_name": _DBF_VERSIONS.get(ver, "bilinmiyor"), "records": nrec, "header_len": hlen, "record_len": rlen,
            "encoding": _DBF_LDID.get(ldid, "belirtilmemiş" if ldid == 0 else f"bilinmiyor(0x{ldid:02X})"),
            "language_driver": f"0x{ldid:02X}", "field_count": len(fields), "fields_len_sum": off - 1,
            "record_len_matches_fields": off == rlen, "expected_size": expect, "fields": fields}


def dbf_catalog(src) -> dict:
    """Paketteki tüm .dbf dosyaları için başlık kataloğu (şema, alan, kayıt sayısı, encoding, silinmiş kayıt, memo varlığı).
    DAHİLİ (forensic_coverage.json); kullanıcı çıktısına girmez. Hücre içeriği okunmaz / yazılmaz. DBF yoksa 'pakette yok'."""
    entries = list(getattr(src, "entries", []) or [])
    lc = {e.rel.lower(): e for e in entries}
    dbfs = sorted((e for e in entries if e.name.lower().endswith(".dbf")), key=lambda e: e.rel)
    if not dbfs:
        return {"catalog_schema": 1, "tables": 0, "note": "pakette yok", "entries": []}
    rows, tot_rec, tot_del = [], 0, 0
    by_status: dict[str, int] = {}
    by_enc: dict[str, int] = {}
    for e in dbfs:
        row: dict = {"path": _mask(e.rel), "size": e.size}
        if e.size <= 0:
            row.update(status="pakette yok", reason="dosya içeriği boş")
        else:
            try:
                hl = int.from_bytes(src.read_head(e.rel, 12)[8:10], "little")
                head = src.read_head(e.rel, max(33, min(hl, 8224)) if hl >= 33 else 8224)
                row.update(dbf_table_header(head, e.size))
                if row["status"] in ("ok", "kesik") and row["records"]:
                    try:
                        row["deleted"], row["deleted_scan_complete"] = _count_deleted(
                            src.materialize(e.rel), row["records"], row["header_len"], row["record_len"])
                    except OSError:
                        row["deleted"], row["deleted_scan_complete"] = None, False
                elif row["status"] in ("ok", "kesik"):
                    row["deleted"], row["deleted_scan_complete"] = 0, True
            except (OSError, KeyError, ValueError) as ex:
                row.update(status="okunamadı", reason=type(ex).__name__)
        mf = [f["name"] for f in row.get("fields", []) if f["type"] in _MEMO_TYPES]
        if mf:
            stem = e.rel.rsplit(".", 1)[0]
            mem = next((lc[k] for k in (stem.lower() + ".dbt", stem.lower() + ".fpt") if k in lc), None)
            row["memo"] = {"fields": mf, "file": "var" if mem is not None and mem.size > 0 else "pakette yok"}
        by_status[row["status"]] = by_status.get(row["status"], 0) + 1
        if "encoding" in row:
            by_enc[row["encoding"]] = by_enc.get(row["encoding"], 0) + 1
        tot_rec += row.get("records", 0) or 0
        tot_del += row.get("deleted", 0) or 0
        rows.append(row)
    return {"catalog_schema": 1, "tables": len(rows), "total_records": tot_rec, "total_deleted": tot_del,
            "by_status": dict(sorted(by_status.items())), "by_encoding": dict(sorted(by_enc.items())),
            "memo_missing": sum(1 for r in rows if r.get("memo", {}).get("file") == "pakette yok"),
            "listed": min(len(rows), DBF_CATALOG_MAX_TABLES), "entries": rows[:DBF_CATALOG_MAX_TABLES]}


def forensic_extras(o, src=None) -> dict:
    """forensic_coverage.json'a eklenen alanlar. `src` verilirse (veya `o.dbf_catalog` varsa) DBF kataloğu da eklenir."""
    from .probes import parser_generations
    from .readiness import coverage_pct
    out = {"forensics_schema": FORENSICS_SCHEMA, "completeness": completeness(o), "parser_coverage": parser_coverage(o),
           "coverage_pct": coverage_pct(o), "unused_files": unused_files(o)}
    cat = dbf_catalog(src) if src is not None else getattr(o, "dbf_catalog", None)
    if cat is not None:
        out["dbf_catalog"] = cat
    out["parser_generations"] = parser_generations(cat)
    return out


__all__ = ["completeness", "completeness_label", "parser_coverage", "parser_status", "unused_files", "scan_unused",
           "forensic_extras", "dbf_catalog", "dbf_table_header", "LEVELS", "PARSER_STATUSES"]
