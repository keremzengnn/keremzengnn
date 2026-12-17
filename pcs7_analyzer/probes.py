"""
Yapı prob'ları: sadece SAYI / KOD / maskeli path üretir (müşteri adı, dosya içeriği yok). Kullanıcıdan gelen çıktı,
bilinmeyen backup yapıları (ör. WinCC Project Duplicator kopyası) için ayrıştırıcıyı yazmakta kullanılır.
Hiçbir yapı varsayımı yapılmaz; prob sadece ölçer. inventory'yi import etmez (döngü yok): küçük kendi maskeleme.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

_KNOWN = ("wincproj", "gracs", "scriptlib", "scriptact", "pas", "archivemanager", "sfcrtbase", "opc", "textlib")


def _mask(rel: str) -> str:
    """Bilinen yapı klasörleri / uzantılar kalır, diğer ad parçaları 'd<N>' (aynı ad = aynı kod)."""
    seen: dict[str, str] = {}
    out = []
    parts = rel.split("/")
    for i, p in enumerate(parts):
        low = p.lower()
        if low in _KNOWN:
            out.append(p)
        elif i == len(parts) - 1:
            ext = Path(p).suffix
            out.append(f"f{ext.lower()}" if ext else "f")
        else:
            out.append(seen.setdefault(low, f"d{len(seen) + 1}"))
    return "/".join(out)


# PCS 7 sürümü için WinCC dışında kaynak arama (kullanıcı, 2026-12-09: WinCC Update Collection / ayrı yükseltme yanıltır)
_VER_PROBE = re.compile(rb"(PCS ?7|STEP ?7|CFC|SFC|PDM|S7-PCT|APL|Advanced Process Library|Basis Library)"
                        rb"[ _]{0,2}V?(\d{1,2}\.\d{1,2})(?:[ ._]{0,2}SP ?(\d))?(?:[ ._]{0,2}Upd ?(\d{1,2}))?", re.I)
_VER_PROBE_MAX = 2_000_000          # dosya boyu üst sınırı (büyük DBT / mdf okunmaz)
_VER_PROBE_FILES = 4000
_VER_PROBE_BUDGET = 300_000_000     # toplam okunan bayt (tam backup'ta süre sınırı)


def version_probe(src) -> list[str]:
    """Proje dosyalarında (WinCC proje klasörü hariç, < 2 MB) 'PCS 7 V9.0 SP3', 'STEP 7 V5.6 SP2', 'CFC V9.0' gibi
    sürüm yazıları: değer -> dosya sayısı + maskeli örnek yollar. Müşteri adı yazılmaz (yol maskeli)."""
    hits: dict[str, list[str]] = {}
    n = budget = 0
    for e in src.entries:
        low = e.rel.lower()
        if "/wincproj/" in f"/{low}" or e.size > _VER_PROBE_MAX or low.endswith((".zip", ".pdf", ".bmp", ".png", ".jpg")):
            continue
        n += 1
        budget += e.size
        if n > _VER_PROBE_FILES or budget > _VER_PROBE_BUDGET:
            break
        try:
            raw = src.read_bytes(e.rel)
        except Exception:  # noqa: BLE001 - okunamayan dosya prob'u durdurmaz
            continue
        for buf in (raw, raw.replace(b"\x00", b"")):
            for m in _VER_PROBE.finditer(buf):
                prod = re.sub(r"\s+", " ", m.group(1).decode("latin1")).upper().replace("PCS7", "PCS 7").replace("STEP7", "STEP 7")
                val = f"{prod} V{m.group(2).decode()}" + (f" SP{m.group(3).decode()}" if m.group(3) else "") + (
                    f" Upd{m.group(4).decode()}" if m.group(4) else "")
                lst = hits.setdefault(val, [])
                mp = _mask(e.rel)
                if mp not in lst:
                    lst.append(mp)
    if not hits:
        return ["- sürüm yazısı bulunamadı"]
    return [f"- {v}: {len(ps)} dosya (ör. {', '.join(ps[:3])})"
            for v, ps in sorted(hits.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:40]]


def _ext(name: str) -> str:
    e = Path(name).suffix.lower()
    return e if e else "(uzantısız)"


def wincc_probe(src) -> list[str]:
    """WinCC proje klasörü yapısı prob'u -> madde satırları. Kendi hatasını yakalar."""
    try:
        lines = _probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- wincc_probe: okunamadı ({type(ex).__name__})"]
    return lines + ["", "## WinCC derin"] + wincc_deep_probe(src)


PDL_PROBE_BYTES = 256 * 1024      # PDL başına okunan ilk bayt (collect.py aynı sınırla paketler)
_OLE_SIG = bytes.fromhex("D0CF11E0A1B11AE1")
_OLE_KNOWN = {"root entry", "\x01compobj", "\x05summaryinformation", "\x05documentsummaryinformation", "contents",
              "\x01ole", "\x03objinfo", "\x01ole10native"}
_CLSID = re.compile(r"\{[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}\}")
_OCX = re.compile(r"[A-Za-z0-9_\-]{1,40}\.ocx", re.I)
_PROGID_NEAR = re.compile(r"ProgID.{0,60}?([A-Za-z][A-Za-z0-9]{1,30}\.[A-Za-z][A-Za-z0-9]{1,40}(?:\.\d{1,2})?)", re.I | re.S)


def pick_pdl_samples(entries, n: int = 3) -> list:
    """GraCS altındaki ilk n custom (@'siz) PDL (path sırasıyla). collect.py de aynı seçimi paketler."""
    pdl = sorted((e for e in entries if "/gracs/" in f"/{e.rel.lower()}" and e.rel.lower().endswith(".pdl")
                  and not e.name.startswith("@") and e.rel.lower().split("/gracs/")[-1].count("/") == 0),
                 key=lambda e: e.rel)
    return pdl[:n]


def ole_directory(d: bytes, max_entries: int = 32) -> list[tuple[str, str, int]] | None:
    """OLE compound header + dizin sektörünün ardışık girişleri -> [(tür, maskeli ad, boyut)]. Zincir izlenmez (ilk girişler).
    İmza yoksa None. Bilinmeyen ad 's<N>(<uzunluk>)' olarak maskelenir (müşteri metni sızmaz)."""
    import struct
    if d[:8] != _OLE_SIG or len(d) < 512:
        return None
    shift = struct.unpack_from("<H", d, 30)[0]
    if shift not in (9, 12):
        return []
    ss = 1 << shift
    start = struct.unpack_from("<i", d, 48)[0]
    if start < 0:
        return []
    off = (start + 1) * ss
    out = []
    kinds = {1: "storage", 2: "stream", 5: "root"}
    for i in range(max_entries):
        o = off + 128 * i
        if o + 128 > len(d):
            break
        nl = struct.unpack_from("<H", d, o + 64)[0]
        typ = d[o + 66]
        if typ == 0 or nl < 2 or nl > 64:
            continue
        name = d[o:o + nl - 2].decode("utf-16-le", "replace")
        shown = name if name.lower() in _OLE_KNOWN else f"s{len(out) + 1}({len(name)})"
        out.append((kinds.get(typ, f"tür{typ}"), shown, struct.unpack_from("<Q", d, o + 120)[0]))
    return out


def activex_markers(d: bytes) -> dict:
    """PDL baytlarında ActiveX izleri: ProgID işareti sayısı, .ocx adları, CLSID sayısı, ProgID adayları (bileşen adı)."""
    t = d.replace(b"\x00", b"").decode("latin1")        # UTF-16 ASCII karakterleri de yakalanır
    prog = sorted({m.group(1) for m in _PROGID_NEAR.finditer(t)})
    return {"progid_marks": len(re.findall(r"progid", t, re.I)), "ocx": sorted({m.group(0).lower() for m in _OCX.finditer(t)}),
            "clsid": len(set(_CLSID.findall(t))), "progids": prog}


def wincc_deep_probe(src, max_mdf: int = 512 * 1024 * 1024) -> list[str]:
    """Faz 2 (PDL içerik analizi) için format teyidi: PDL OLE başlığı / stream adları (maskeli), ActiveX izleri,
    .mdf tablo adları. Sadece sayı / yapı kodu; değer ve müşteri metni yok. Kendi hatasını yakalar."""
    out: list[str] = []
    for fn in (_pdl_deep, _mdf_deep, _script_deep):
        try:
            out += fn(src, max_mdf) if fn is _mdf_deep else fn(src)
        except Exception as ex:  # noqa: BLE001
            out.append(f"- {fn.__name__}: okunamadı ({type(ex).__name__})")
    return out


def _pdl_deep(src) -> list[str]:
    picks = pick_pdl_samples(src.entries)
    lines = [f"- PDL örnekleri (GraCS, ilk {len(picks)} custom, ilk {PDL_PROBE_BYTES // 1024} KB): "
             f"{len(picks)}"]
    for i, e in enumerate(picks, 1):
        try:
            d = src.read_head(e.rel, PDL_PROBE_BYTES)
        except Exception as ex:  # noqa: BLE001
            lines.append(f"  - örnek {i}: okunamadı ({type(ex).__name__})")
            continue
        ole = ole_directory(d)
        sig = d[:8].hex().upper()
        lines.append(f"  - örnek {i} ({e.size} bayt): ilk 8 bayt={sig}; OLE imzası (D0CF11E0): "
                     f"{'var' if ole is not None else 'yok'}")
        if ole:
            lines.append("    - dizin girişleri (ilk, zincir izlenmedi): " + "; ".join(f"{t} {n} {s}B" for t, n, s in ole[:24]))
        ax = activex_markers(d)
        lines.append(f"    - ActiveX: ProgID işareti={ax['progid_marks']}, .ocx={len(ax['ocx'])}"
                     f"{' (' + ', '.join(ax['ocx'][:10]) + ')' if ax['ocx'] else ''}, CLSID={ax['clsid']}"
                     f"{', ProgID adayları: ' + ', '.join(ax['progids'][:15]) if ax['progids'] else ''}")
    return lines


def wincc_mdf_probe(src, max_mdf: int = 512 * 1024 * 1024) -> list[str]:
    """.mdf tablo adı / satır sayısı / sütun sayısı listesi (değer yok). Tablo adı çözümü ÇIKARIM (sysschobjs)."""
    try:
        return _mdf_deep(src, max_mdf)
    except Exception as ex:  # noqa: BLE001
        return [f"- wincc_mdf_probe: okunamadı ({type(ex).__name__})"]


def _script_deep(src) -> list[str]:
    """İkili script (.bac / .bmo / .pas) biçim teyidi: ilk 3 ikili dosyanın ilk 16 baytı (hex) + OLE imzası. İçerik yok."""
    from .parsers.wincc_scripts import decode_text
    exts = (".bac", ".bmo", ".pas")
    cand = sorted((e for e in src.entries if e.name.lower().endswith(exts) and "wincproj" in e.rel.lower()),
                  key=lambda e: e.rel)
    lines: list[str] = []
    n_bin = 0
    for e in cand:
        try:
            d = src.read_head(e.rel, 4096)
        except Exception as ex:  # noqa: BLE001
            lines.append(f"  - {e.name.rsplit('.', 1)[-1].lower()}: okunamadı ({type(ex).__name__})")
            continue
        if decode_text(d) is not None:
            continue
        n_bin += 1
        if n_bin <= 3:
            lines.append(f"  - ikili script örnek {n_bin} (.{e.name.rsplit('.', 1)[-1].lower()}, {e.size} bayt): "
                         f"ilk 16 bayt={d[:16].hex().upper()}; OLE imzası (D0CF11E0): "
                         f"{'var' if d[:4] == bytes.fromhex('D0CF11E0') else 'yok'}")
    return [f"- Script dosyaları (.bac/.bmo/.pas): {len(cand)}, ikili: {n_bin}"] + lines


def _mdf_deep(src, max_mdf: int) -> list[str]:
    from .parsers.wincc_mdf import scan_mdf
    mdfs = [e for e in src.entries if e.name.lower().endswith(".mdf") and "wincproj" in e.rel.lower()]
    # önce ana proje .mdf'leri (ArchiveManager dışı), arşiv segmentleri en sona ve en çok 5 adet
    main = sorted((e for e in mdfs if "archivemanager" not in e.rel.lower()), key=lambda e: e.rel)
    seg = sorted((e for e in mdfs if "archivemanager" in e.rel.lower()), key=lambda e: e.rel)
    lines = [f"- .mdf kullanıcı tabloları (allocation unit zinciri, ÇIKARIM; wincproj altında .mdf: {len(mdfs)}, "
             f"ana proje: {len(main)}, ArchiveManager: {len(seg)})"]
    for e in main + seg[:5]:
        if e.size > max_mdf:
            lines.append(f"  - {_mask(e.rel)} ({e.size} bayt): çok büyük, taranmadı")
            continue
        try:
            data = src.read_bytes(e.rel)
        except FileNotFoundError:          # pakette yalnız listede (ArchiveManager segmenti vb.)
            lines.append(f"  - {_mask(e.rel)} ({e.size} bayt): pakette içerik yok, taranmadı")
            continue
        sc = scan_mdf(data)
        if not sc.tables:
            lines += _schobjs_shape(data)
        lines.append(f"  - {_mask(e.rel)} ({e.size} bayt): sayfa={sc.n_pages}, adı çözülen tablo={len(sc.tables)}, "
                     f"kullanıcı tablosu={len(sc.user_tables)}, zincir={'çözüldü' if sc.chain_ok else 'çözülemedi'}, "
                     f"syscolpars sütun teyidi={'geçti' if sc.schema_ok else 'geçmedi'}, "
                     f"Tag Management doğrulaması={'geçti' if sc.validated else 'geçmedi'}")
        shown = [sc.tables[n] for n in sc.user_tables if n in sc.tables]
        for t in sorted(shown, key=lambda t: (-t.rows, t.name))[:400]:
            lines.append(f"    - {t.name}: satır={t.rows}, sütun={t.ncols if t.ncols is not None else '?'}")
        if not sc.user_tables and sc.objects:
            for oid, (rows, nc) in sorted(sc.objects.items(), key=lambda kv: -kv[1][0])[:30]:
                lines.append(f"    - nesne {oid}: satır={rows}, sütun={nc if nc is not None else '?'} (ad çözülemedi)")
    if seg[5:]:
        lines.append(f"  - ArchiveManager segmentlerinden {len(seg) - 5} tanesi taranmadı (örnekleme)")
    return lines


_CONN_MARKERS = ("MCPTCONNECTION", "MCPTCHANNELUNIT", "CONNECTIONNAME", "CHANNELUNITNAME", "SIMATIC S7 Protocol Suite",
                 "Named Connections", "Industrial Ethernet", "TCP/IP", "OPC", "Internal Tag")


def wincc_conn_probe(src, max_mdf: int = 512 * 1024 * 1024) -> list[str]:
    """WinCC Tag Management bağlantıları prob'u: .mdf dosyalarında tablo/kanal adı işaretçileri (UTF-16LE) ve
    bağlantı benzeri satır (14 sütun, 2 nvarchar) biçim kodları. Ad / adres yazılmaz; sadece sayı ve ham sabit alan baytları."""
    try:
        return _wincc_conn_probe(src, max_mdf)
    except Exception as ex:  # noqa: BLE001
        return [f"- wincc_conn_probe: okunamadı ({type(ex).__name__})"]


def _schobjs_shape(d: bytes, max_rows: int = 3) -> list[str]:
    """Ad çözülemeyen .mdf için sysschobjs (nesne 34) satır yapısı: sayfa/slot sayısı, ilk satırların status baytları,
    sabit uzunluk, sütun / değişken sütun sayısı ve ilk değişken sütunun ilk 24 baytı (hex). Değer çözülmez; format teşhisi için."""
    import struct
    out, n_pages, n_rows = [], 0, 0
    for pg in range(len(d) // 8192):
        b = d[pg * 8192:(pg + 1) * 8192]
        if b[1] != 1 or struct.unpack_from("<i", b, 24)[0] != 34:
            continue
        n_pages += 1
        n = struct.unpack_from("<H", b, 22)[0]
        n_rows += n
        for s in range(min(n, max_rows)):
            if len(out) >= max_rows:
                break
            try:
                off = struct.unpack_from("<H", b, 8190 - 2 * s)[0]
                st_a, st_b, fe = b[off], b[off + 1], struct.unpack_from("<H", b, off + 2)[0]
                nc = struct.unpack_from("<H", b, off + fe)[0] if off + fe + 2 <= 8192 else -1
                nb = (nc + 7) // 8 if nc >= 0 else 0
                vc = struct.unpack_from("<H", b, off + fe + 2 + nb)[0] if off + fe + 4 + nb <= 8192 else -1
                head = b[off + fe + 4 + nb + 2 * max(vc, 0): off + fe + 4 + nb + 2 * max(vc, 0) + 24].hex()
                out.append(f"    - sysschobjs satır örneği: status=0x{st_a:02X}/0x{st_b:02X}, sabit={fe}, sütun={nc}, "
                           f"değişken={vc}, ilk değişken sütun (hex, 24 bayt)={head}")
            except (struct.error, IndexError):
                out.append("    - sysschobjs satır örneği: okunamadı")
    return [f"    - sysschobjs (nesne 34): sayfa={n_pages}, slot={n_rows}"] + out


def _mdf_rows(d: bytes):
    """SQL Server MDF veri sayfalarından (tip 1) satırlar: (sayfa, sütun_sayısı, sabit_bayt, [değişken sütun baytları])."""
    import struct
    for pg in range(len(d) // 8192):
        b = d[pg * 8192:(pg + 1) * 8192]
        if b[1] != 1:
            continue
        n = struct.unpack_from("<H", b, 22)[0]
        for s in range(min(n, 4000)):
            try:
                off = struct.unpack_from("<H", b, 8190 - 2 * s)[0]
                if off < 96 or off > 8000:
                    continue
                st = b[off]
                if (st >> 1) & 7 != 0:          # yalnız birincil kayıt (ghost / forwarding / index kaydı atlanır)
                    continue
                fe = struct.unpack_from("<H", b, off + 2)[0]
                nc = struct.unpack_from("<H", b, off + fe)[0]
                nb = (nc + 7) // 8
                if nc > 60 or fe < 4:
                    continue
                if not st & 0x20:               # değişken sütun yok (sabit sütunlu satır, ör. sysallocunits)
                    yield pg, nc, bytes(b[off + 4:off + fe]), []
                    continue
                vc = struct.unpack_from("<H", b, off + fe + 2 + nb)[0]
                if vc > 8:
                    continue
                offs = struct.unpack_from("<%dH" % vc, b, off + fe + 4 + nb)
                prev = off + fe + 4 + nb + 2 * vc
                vals = []
                for o in offs:
                    e = off + (o & 0x7FFF)
                    if e < prev or e > 8192:
                        vals = None
                        break
                    vals.append(b[prev:e])
                    prev = e
                if vals is None:
                    continue
                yield pg, nc, bytes(b[off + 4:off + fe]), vals
            except Exception:  # noqa: BLE001
                continue


def _wincc_conn_probe(src, max_mdf: int) -> list[str]:
    entries = [e for e in src.entries if e.name.lower().endswith((".mdf", ".ldf", ".mcp"))
               and "wincproj" in e.rel.lower()]
    lines = [f"- wincproj altında .mdf/.ldf/.mcp: {len(entries)}"]
    for e in entries:
        low = e.name.lower()
        if not low.endswith(".mdf"):
            lines.append(f"  - {_mask(e.rel)} ({e.size} bayt)")
            continue
        if e.size > max_mdf:
            lines.append(f"  - {_mask(e.rel)} ({e.size} bayt): çok büyük, taranmadı")
            continue
        try:
            d = src.read_bytes(e.rel)
        except FileNotFoundError:          # pakette yalnız listede
            lines.append(f"  - {_mask(e.rel)} ({e.size} bayt): pakette içerik yok, taranmadı")
            continue
        marks = ", ".join(f"{m}={d.count(m.encode('utf-16-le'))}" for m in _CONN_MARKERS)
        lines.append(f"  - {_mask(e.rel)} ({e.size} bayt): {marks}")
        kinds: Counter = Counter()
        for _pg, nc, fx, vals in _mdf_rows(d):
            if nc != 14 or len(vals) != 2:
                continue
            try:
                a, b = (v.decode("utf-16-le") for v in vals)
            except UnicodeDecodeError:
                continue
            if not (a.isprintable() and b.isprintable() and a):
                continue
            cat = "ad=ikinci" if a == b else ("IP," if b.startswith("IP,") else "diğer")
            kinds[(cat, "S7$" if a.startswith("S7$") else "-", fx[:12].hex(" "))] += 1
        for (cat, pre, fx), n in kinds.most_common(12):
            lines.append(f"    - 14 sütun/2 nvarchar satır x{n}: ikinci sütun={cat}, ön ek={pre}, sabit bayt={fx}")
    return lines


def _probe(src) -> list[str]:
    entries = list(src.entries)
    lines = [f"- Dosya sayısı: {len(entries)}"]
    mcp = [e for e in entries if e.name.lower().endswith(".mcp")]
    lines.append(f"- .mcp sayısı: {len(mcp)}")
    for e in mcp[:10]:
        depth = e.rel.count("/")
        lines.append(f"  - .mcp derinlik {depth}: {_mask(e.rel)} ({e.size} bayt)")
    if mcp:
        mdirs = {e.parent for e in mcp}
        lines.append(f"- .mcp'nin bulunduğu klasör sayısı: {len(mdirs)}; kökte .mcp: {'evet' if '' in mdirs else 'hayır'}")
    # yapı klasörleri (path'in herhangi bir seviyesinde)
    present = Counter()
    for e in entries:
        for p in {x.lower() for x in e.rel.split("/")[:-1]}:
            if p in _KNOWN:
                present[p] += 1
    lines.append("- Yapı klasörleri (var/yok, dosya sayısı): " +
                 ", ".join(f"{k}={'var (' + str(present[k]) + ')' if present[k] else 'yok'}" for k in _KNOWN))
    exts = Counter(_ext(e.name) for e in entries)
    lines.append("- Dosya türleri (ilk 15): " + ", ".join(f"{k} ×{n}" for k, n in exts.most_common(15)))
    depths = Counter(e.rel.count("/") for e in entries)
    lines.append(f"- Klasör derinliği (max {max(depths) if depths else 0}): " +
                 ", ".join(f"{k}:{n}" for k, n in sorted(depths.items())[:12]))
    top = Counter(e.rel.split("/")[0] for e in entries if "/" in e.rel)
    lines.append(f"- Kök altı klasör sayısı: {len(top)}; kökteki dosya: {sum(1 for e in entries if '/' not in e.rel)}")
    s7 = sum(1 for e in entries if re.search(r"\.(s7p|s7f|s7l)$", e.name, re.I))
    lines.append(f"- STEP 7 proje dosyası (.s7p/.s7f/.s7l): {s7}" + (" (OS-only girdi)" if not s7 else ""))
    lines.append("- Not: Project Duplicator kopyası için maskeli yapi_tanisi.txt kullanıcıdan istenmeli; "
                 "dosya yapısı hakkında varsayım yapılmadı.")
    return lines


# ---------------------------------------------------------------------------------------------------------------
# hOmSave7 HW yapısı prob'u (FAZ 1B). Alan ANLAMLARI gerçek veriden kanıtlı değil; sadece ölçer.
# Gizlilik: NAME yok, STRINGVAL ham yok, ID'ler yalnız oran, MLFB'den ilk 7 karakter, IP/yorum yok.
# ---------------------------------------------------------------------------------------------------------------
_HW_LIMIT = 200_000
_S7H_DIR = re.compile(r"^s7h\w{3,8}$", re.I)
_MLFB = re.compile(r"^[0-9][A-Z]{2}[0-9] ?[0-9A-Z]{3}-[0-9A-Z]{3}", re.I)
_FW = re.compile(r"^V?\d+\.\d+")
_IPV4 = re.compile(r"(?<!\d)\d{1,3}(\.\d{1,3}){3}(?!\d)")
_GSD = re.compile(r"\.gs[a-z]\b|^gsd", re.I)
_CPU_MLFB = re.compile(r"^6ES7 ?(41\d|31[2-9])-")
_NUM = re.compile(r"^-?\d+([.,]\d+)?$")
_MLFB_ANY = re.compile(r"(?<![0-9A-Z])[0-9][A-Z]{2}[0-9] ?[0-9A-Z]{3}-[0-9A-Z]{3}", re.I)
_FW_ANY = re.compile(r"(?<![\w.])V\d+\.\d+")
_CAT_OK = re.compile(r"^[A-Za-z0-9_.]{1,20}$")
_HW_FILES = ("HOBJECT1.DBF", "HRELATI1.DBF", "HATTRIB1.DBF", "HATTRME1.DBF", "HATTARY1.DBF")


def _hw_class(v) -> str:
    s = str(v or "").replace("\x00", "").strip()
    if not s:
        return "boş"
    if _MLFB.match(s):
        return "MLFB"
    if _GSD.search(s):
        return "GSD"
    if _FW.match(s):
        return "FW"
    if _IPV4.search(s):
        return "IPv4"
    if _NUM.match(s):
        return "sayı"
    return "diğer"


def _hw_rows(src, rel: str):
    """-> (alan [(ad, tip)], kayıtlar; alan adları büyük harf). Sınır _HW_LIMIT."""
    from itertools import islice

    from ._vendor import dbfread
    from .blockmap import _TolerantParser
    # DBF + aynı adlı .DBT/.FPT birlikte açılır (zip girdide memo da temp'e çıkar); memo gerçekten yoksa ignore
    mat = getattr(src, "materialize_with_memo", src.materialize)
    t = dbfread.DBF(str(mat(rel)), encoding="latin1", char_decode_errors="replace",
                    ignore_missing_memofile=True, parserclass=_TolerantParser)
    fields = [(f.name.upper(), f.type) for f in t.fields]
    rows = [{k.upper(): v for k, v in r.items()} for r in islice(iter(t), _HW_LIMIT)]
    return fields, rows


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _hist(counter: Counter, n: int = 40) -> str:
    return ", ".join(f"{k}×{c}" for k, c in counter.most_common(n)) or "(boş)"


def _pct(a: int, b: int) -> str:
    return f"%{100 * a / b:.0f} ({a}/{b})" if b else "n/a (0)"


def _minmax(vals) -> str:
    v = [x for x in vals if x is not None]
    return f"{min(v)}..{max(v)}" if v else "(yok)"


def _memo_sig(v):
    if v is None:
        return None, ""
    b = v if isinstance(v, (bytes, bytearray)) else str(v).encode("latin1", "replace")
    return len(b), bytes(b[:4]).hex()


def hw_probe(src) -> list[str]:
    """hOmSave7 DBF yapısı prob'u -> madde satırları. Kendi hatasını yakalar. NetPro (CONN) prob'u sona eklenir."""
    try:
        out = _hw_probe(src)
    except Exception as ex:  # noqa: BLE001
        out = [f"- hw_probe: okunamadı ({type(ex).__name__})"]
    out += ["", "## NetPro bağlantıları (CONN)"] + netpro_probe(src)
    for title, fn in (("CPU parametre memo", cpu_param_probe), ("chart (DOTS / GEN)", chart_probe),
                      ("Plant Hierarchy adayları", ph_probe)):
        out += ["", f"## {title}"] + fn(src)
    return out


def netpro_probe(src) -> list[str]:
    """CONN/VERBTAB + CO_n/{HOMOVERB,HOMTABV4,HOMTABV5} prob'u: sadece KOD dağılımı ve sayı; ad / yorum / adres yazılmaz."""
    try:
        return _netpro_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- netpro_probe: okunamadı ({type(ex).__name__})"]


def _netpro_probe(src) -> list[str]:
    from .parsers import netpro as npm
    from .parsers.hwtree import LVL_STATION
    entries = list(src.entries)
    n_vt = sum(1 for e in entries if npm._VT.match(e.rel.lower()))
    co_files: Counter = Counter()
    for e in entries:
        m = npm._CO.match(e.rel.lower())
        if m:
            co_files[m.group(3).upper() + ".DBF"] += 1
    if not n_vt and not co_files:
        return ["- CONN klasörü / VERBTAB.DBF / HOMOVERB.DBF yok"]
    out = [f"- VERBTAB.DBF: {n_vt}; CO_n dosyaları: " + _hist(co_files),
           "- Not: ART / REMVWEGTYP kodlarının anlamı belgelenmemiş; TYPE yalnız data/hw_codes.json 'netpro' içindeki doğrulanmış "
           "kodlar için adlandırılır; yalnız dağılım. Ad, yorum, adres yazılmaz."]
    from .unknown import UnknownRecorder
    unk = UnknownRecorder()
    n = npm.read_netpro(src, unk)
    own_types = Counter(c.station_type_code for c in n.connections)
    out.append(f"- Okunan bağlantı: {len(n.connections)}; station'a bağlanan tablo: {len(n.per_station_counts)} station "
               f"('-' = sahip çözülemedi: {'evet' if '-' in n.per_station_counts else 'hayır'}); PC station (hOmSave7 OBJLEVEL {LVL_STATION}): "
               f"{len(n.pc_stations)} (bağlantı tablosu olan {sum(1 for p in n.pc_stations if p.n_connection_tables)})")
    out.append("- Station OBJTYP (bağlantı başına): " + _hist(own_types))
    out.append("- HOMOVERB.ART: " + _hist(Counter(n.art_dist)) + "; HOMOVERB.TYPE: " + _hist(Counter(n.type_dist)))
    out.append(f"- VERBTAB.ANZVERB ↔ HOMOVERB kayıt sayısı: {'hepsi tutuyor' if n.consistent else 'TUTMAYAN tablo var'}; "
               f"tutmayan: {sum(1 for u in unk.entries if 'ANZVERB' in u.reason)}; "
               f"unknown kaydı: {len(unk.entries)}")
    same = Counter({True: 0, False: 0, None: 0})
    same.update(c.local_project_same for c in n.connections)
    out.append(f"- Aynı proje / farklı proje / belirsiz: {same[True]} / {same[False]} / {same[None]}; partner station adı dolu: "
               f"{_pct(sum(1 for c in n.connections if c.partner_station), len(n.connections))}; partner modül (UN_MODNAME) dolu: "
               f"{_pct(sum(1 for c in n.connections if c.partner_module), len(n.connections))}")
    # NetPro ekranı alanları (data/hw_codes.json "netpro"); yalnız kod / sayı, ad yok
    codes = npm.load_codes()
    tdist = Counter(c.type_code for c in n.connections)
    out.append("- Bağlantı türü (HOMOVERB.TYPE): " + (", ".join(
        f"{k}={v} ({'doğrulandı' if k in codes.conn_types else 'doğrulanmamış'})" for k, v in tdist.most_common(12)) or "-"))
    out.append("- Aktif (AUFBAU) evet / hayır / diğer: "
               f"{sum(1 for c in n.connections if c.active is True)} / {sum(1 for c in n.connections if c.active is False)} / "
               f"{sum(1 for c in n.connections if c.active is None)}; Partner ID (REMCONNID > 0) dolu: "
               f"{_pct(sum(1 for c in n.connections if c.partner_id), len(n.connections))}; partner nesne (REMPRJGUID metin) dolu: "
               f"{_pct(sum(1 for c in n.connections if c.partner_object), len(n.connections))}")
    sub_kind = Counter(s.kind or "?" for s in n.subnets)
    out.append(f"- S7Netze subnet: {len(n.subnets)} (tür: {_hist(sub_kind)}); adı okunan: "
               f"{_pct(sum(1 for s in n.subnets if s.name), len(n.subnets))}; multiproject adı olan: "
               f"{sum(1 for s in n.subnets if s.mp_name)}")
    if_kind = Counter(i.kind for i in n.interfaces)
    out.append(f"- Station arayüzü (DP slave / IO device hariç): {len(n.interfaces)} (tür: {_hist(if_kind)}); subnet'e bağlı değil: "
               f"{sum(1 for i in n.interfaces if i.subnet_id is None)}; PC station'da: "
               f"{sum(len(getattr(p, 'interfaces', []) or []) for p in n.pc_stations)}")
    st = n.stats or {}
    out.append(f"- Bağlantı subnet'i (lnk rol 109) çözülen / çözülemeyen: {st.get('conn_subnet_resolved', 0)} / "
               f"{st.get('conn_subnet_unresolved', 0)}; doğrulanmamış tür kodlu bağlantı: {st.get('type_unconfirmed', 0)}")
    # ham kod alanları (HOMOVERB / V4 / V5)
    raw: dict[str, Counter] = {}
    for e in entries:
        m = npm._CO.match(e.rel.lower())
        if not m:
            continue
        kind = m.group(3)
        fields = {"homoverb": ("TYPE", "AUFBAU", "MELDUNG", "OBKTYP", "UNSPEZ", "EINSEITIG", "VISIBLE"),
                  "homtabv4": ("VWEGINIT", "LOCVWEGTYP", "REMVWEGTYP", "PCPGVERB", "SDBGEN"),
                  "homtabv5": ("PROJECTCOM", "REMSTATTYP", "REMMODTYPE", "REMCONNTYP", "OPCCONNENA")}[kind]
        try:
            rows = npm._rows(src, e.rel, None) or []
        except Exception:  # noqa: BLE001
            continue
        for r in rows:
            for f in fields:
                if f in r:
                    raw.setdefault(f"{kind.upper()}.{f}", Counter())[_int(r.get(f))] += 1
            if kind == "homtabv4":
                raw.setdefault("HOMTABV4.PC_VNAME dolu", Counter())[bool(npm._s(r.get("PC_VNAME")))] += 1
                raw.setdefault("HOMTABV4.UN_SLOTNO", Counter())[_int(r.get("UN_SLOTNO"))] += 1
            if kind == "homtabv5":
                raw.setdefault("HOMTABV5.REMPRJGUID dolu", Counter())[bool(npm._s(r.get("REMPRJGUID")))] += 1
    for k in sorted(raw):
        out.append(f"- {k}: " + _hist(raw[k], 12))
    return out


def _hw_dirs(entries) -> tuple[dict, Counter]:
    """hOmSave7/<alt klasör> -> {DOSYA ADI (büyük): rel} (doğrudan çocuklar) ve alt klasör başına dosya sayısı."""
    dirs: dict[str, dict[str, str]] = {}
    counts: Counter = Counter()
    for e in entries:
        parts = e.rel.split("/")
        for i, p in enumerate(parts[:-1]):
            if p.lower() == "homsave7" and i + 2 < len(parts):
                key = "/".join(parts[:i + 2])
                counts[key] += 1
                files = dirs.setdefault(key, {})
                if i + 2 == len(parts) - 1:
                    files[parts[-1].upper()] = e.rel
                break
    return dirs, counts


def _hw_probe(src) -> list[str]:
    entries = list(src.entries)
    dirs, counts = _hw_dirs(entries)
    out = ["- Not: NAME / STRINGVAL ham yazılmaz (station adı yok), ID'ler oran olarak. MLFB / FW nesne alanlarında değil, "
           "Global/S7hMetaData.umf kataloğunda (ObjType -> MLFB, FW_VERSION)."]
    if not dirs:
        return out + ["- hOmSave7 klasörü yok"]
    labels: dict[str, str] = {}
    n_masked = 0
    for key in sorted(dirs):
        base = key.rsplit("/", 1)[-1]
        if _S7H_DIR.match(base):
            labels[key] = base.lower()
        else:
            n_masked += 1
            labels[key] = f"d{n_masked}"
    out.append("- hOmSave7 alt klasörleri (dosya sayısı): " +
               ", ".join(f"{labels[k]}={counts[k]}" for k in sorted(dirs, key=lambda k: labels[k])))

    def project_of(key: str) -> str:
        return key.rsplit("/", 2)[0]

    station_ids: dict[str, set] = {}
    data: dict[str, dict] = {}
    errs: Counter = Counter()
    for key, files in dirs.items():
        data[key] = {}
        for fn in _HW_FILES:
            rel = files.get(fn)
            if not rel:
                continue
            try:
                data[key][fn] = _hw_rows(src, rel)
            except Exception as ex:  # noqa: BLE001
                errs[f"{fn}:{type(ex).__name__}"] += 1
        if labels[key] == "s7hstatx" and "HOBJECT1.DBF" in data[key]:
            ids = {_int(r.get("ID")) for r in data[key]["HOBJECT1.DBF"][1]}
            station_ids.setdefault(project_of(key), set()).update(i for i in ids if i is not None)
    if errs:
        out.append("- Okunamayan DBF: " + ", ".join(f"{k}×{n}" for k, n in sorted(errs.items())))

    by_label: dict[str, list[str]] = {}
    for k in sorted(dirs):
        by_label.setdefault(labels[k], []).append(k)
    for lab, keys in sorted(by_label.items()):
        out += _hw_label(lab, keys, data, station_ids, project_of)

    for rel in [e.rel for e in entries if e.name.upper() == "S0112001.DBF"][:3]:
        try:
            fl, rs = _hw_rows(src, rel)
        except Exception as ex:  # noqa: BLE001
            out.append(f"- S0112001.DBF: okunamadı ({type(ex).__name__})")
            continue
        out.append(f"- S0112001.DBF {len(rs)} kayıt")
        for n, t in fl:
            if t != "C":
                continue
            cl = Counter(_hw_class(r.get(n)) for r in rs)
            if not cl.get("MLFB"):
                out.append(f"  - alan {n}: sınıf {_hist(cl)}")
                continue
            fam = Counter(str(r.get(n)).strip()[:7] for r in rs if _hw_class(r.get(n)) == "MLFB")
            cpu = sum(1 for r in rs if _CPU_MLFB.match(str(r.get(n) or "").strip()))
            out.append(f"  - alan {n}: sınıf {_hist(cl)}; CPU regex eşleşmesi {cpu}; aile (ilk 7) ilk 15: {_hist(fam, 15)}")
    for title, fn in (("katalog (S7hMetaData.umf)", lambda: _x_umf(src, entries, data)),
                      ("memo (HATTRME1/HATTARY1)", lambda: _x_memo(data)),
                      ("proje geneli join", lambda: _x_join(data, project_of)),
                      ("konum tekilliği", lambda: _x_position(data, project_of, labels)),
                      ("station / .s7h karşılaştırma", lambda: _x_stations(src, entries, data, project_of, labels)),
                      ("yazılım", lambda: _x_software(src, entries)),
                      ("PO", lambda: _x_po(src, entries))):
        try:
            out += fn()
        except Exception as ex:  # noqa: BLE001
            out.append(f"- Bölüm '{title}': okunamadı ({type(ex).__name__})")
    return out


def _hw_label(lab, keys, data, station_ids, project_of) -> list[str]:
    ho = [(k, data[k]["HOBJECT1.DBF"]) for k in keys if "HOBJECT1.DBF" in data[k]]
    if not ho:
        return []
    out = []
    rows = [r for _, (_, rs) in ho for r in rs]
    out.append(f"- [{lab}] HOBJECT1: {len(rows)} kayıt")
    out.append("  - (OBJTYP, UNITTYP, OBJLEVEL) ilk 40: " + _hist(
        Counter((r.get("OBJTYP"), r.get("UNITTYP"), r.get("OBJLEVEL")) for r in rows)))
    for ot in sorted({r.get("OBJTYP") for r in rows}, key=lambda x: (x is None, x or 0)):
        sub = [r for r in rows if r.get("OBJTYP") == ot]
        seg = []
        for f in ("SUBSTATN", "MODULN", "SUBMODN", "DPSUBSN"):
            vals = [_int(r.get(f)) for r in sub]
            first: list = []
            for v in vals:
                if v is not None and v not in first:
                    first.append(v)
                if len(first) >= 10:
                    break
            seg.append(f"{f} {_minmax(vals)} ilk10={first}")
        out.append(f"  - OBJTYP {ot} (n={len(sub)}): " + "; ".join(seg))
    out.append("  - CEXTTYPE sınıfı: " + _hist(Counter(_hw_class(r.get("CEXTTYPE")) for r in rows)))

    rel16: Counter = Counter()
    for k, _ in ho:
        if "HRELATI1.DBF" in data[k]:
            for r in data[k]["HRELATI1.DBF"][1]:
                if _int(r.get("RELID")) == 16:
                    rel16[_int(r.get("TOBJTYP"))] += 1
    if rel16:
        out.append("  - RELID=16 TOBJTYP×adet: " + _hist(rel16))

    rel_rows = [r for k in keys if "HRELATI1.DBF" in data[k] for r in data[k]["HRELATI1.DBF"][1]]
    if rel_rows:
        out.append(f"  - HRELATI1 {len(rel_rows)} kayıt (SOBJTYP, RELID, TOBJTYP, TUNITTYP) ilk 40: " + _hist(
            Counter((r.get("SOBJTYP"), r.get("RELID"), r.get("TOBJTYP"), r.get("TUNITTYP")) for r in rel_rows)))

    def join(fn: str, field: str) -> str:
        hit = tot = 0
        for k, (_, hrows) in ho:
            if fn not in data[k]:
                continue
            ids = {_int(r.get("ID")) for r in hrows}
            for r in data[k][fn][1]:
                v = _int(r.get(field))
                if v is not None:
                    tot += 1
                    hit += v in ids
        return f"{fn[:-4]}.{field} {_pct(hit, tot)}"

    out.append("  - HOBJECT1.ID içinde olma: " + "; ".join([
        join("HRELATI1.DBF", "SOBJID"), join("HRELATI1.DBF", "TOBJID"), join("HATTRIB1.DBF", "IDA"),
        join("HATTARY1.DBF", "IDY"), join("HATTRME1.DBF", "IDM")]))

    at = [r for k in keys if "HATTRIB1.DBF" in data[k] for r in data[k]["HATTRIB1.DBF"][1]]
    if at:
        def cat(v):
            s = str(v or "").replace("\x00", "").strip()
            return s if _CAT_OK.match(s) else ("(boş)" if not s else "(diğer)")
        out.append(f"  - HATTRIB1 {len(at)} kayıt (ATTRIID, ATTFORMAT, CATNAME) ilk 40: " + _hist(
            Counter((r.get("ATTRIID"), r.get("ATTFORMAT"), cat(r.get("CATNAME"))) for r in at)))
        for aid in sorted({r.get("ATTRIID") for r in at}, key=lambda x: (x is None, x or 0))[:60]:
            sub = [r for r in at if r.get("ATTRIID") == aid]
            out.append(f"  - ATTRIID {aid} (n={len(sub)}): STRINGVAL sınıfı " +
                       _hist(Counter(_hw_class(r.get("STRINGVAL")) for r in sub)) +
                       f"; LONGVALUE {_minmax([_int(r.get('LONGVALUE')) for r in sub])}")

    for fn in ("HATTRME1.DBF", "HATTARY1.DBF"):
        got = [data[k][fn] for k in keys if fn in data[k]]
        if not got:
            continue
        rs = [r for _, rr in got for r in rr]
        mf = sorted({n for fl, _ in got for n, t in fl if t in ("M", "B", "G")})
        idf = "ATTRIIDM" if fn.startswith("HATTRME") else "IDY"
        line = f"  - {fn[:-4]} {len(rs)} kayıt; memo alanları={mf}"
        if rs and idf in rs[0]:
            line += f"; {idf} ilk 40: " + _hist(Counter(r.get(idf) for r in rs))
        out.append(line)
        lens, sigs = [], Counter()
        for r in rs:
            for f in mf:
                ln, sg = _memo_sig(r.get(f))
                if ln is not None:
                    lens.append(ln)
                    sigs[sg] += 1
        out.append(f"    - memo uzunluk {_minmax(lens)}; ilk 4 byte imzası (hex) ilk 10: " + _hist(sigs, 10))
    return out


# ---------------------------------------------------------------------------------------------------------------
# Prob turu 2 (aynı gizlilik kuralı: NAME / ham STRINGVAL / IP / tam MLFB yok; MLFB'den ilk 7 karakter; ID yalnız oran)
# ---------------------------------------------------------------------------------------------------------------
def _memo_text(v) -> str | None:
    if v is None:
        return None
    b = bytes(v) if isinstance(v, (bytes, bytearray)) else str(v).encode("latin1", "replace")
    return b.replace(b"\x00", b"").decode("latin1")


def _by_project(data, project_of) -> dict:
    """{proje: {dosya: [(alanlar, kayıtlar, klasör anahtarı)]}}"""
    out: dict = {}
    for key, files in data.items():
        for fn, (fl, rs) in files.items():
            out.setdefault(project_of(key), {}).setdefault(fn, []).append((fl, rs, key))
    return out


def _x_umf(src, entries, data) -> list[str]:
    """Global/S7hMetaData.umf: var mı, bölüm sayısı, ObjType -> MLFB çözülme ORANI (MLFB / ObjType değeri yazılmaz)."""
    umfs = [e.rel for e in entries if e.rel.lower().replace("\\", "/").endswith("global/s7hmetadata.umf")]
    if not umfs:
        return ["- S7hMetaData.umf: yok (MLFB / firmware katalogdan çözülemez)"]
    from .parsers.hwtree import parse_umf
    text = src.materialize(umfs[0]).read_bytes().decode("latin1")
    sections = sum(1 for ln in text.splitlines() if ln.strip().startswith("[") and ln.strip().endswith("]"))
    cat = parse_umf(text)
    with_mlfb = {t for t, cs in cat.items() if any(c["mlfb"] for c in cs)}
    rows = [r for files in data.values() for fn, v in files.items() if fn == "HOBJECT1.DBF" for r in v[1]
            if _int(r.get("OBJLEVEL")) in (1, 2, 3)]
    hit = sum(1 for r in rows if _int(r.get("OBJTYP")) in with_mlfb)
    return [f"- S7hMetaData.umf: var ({len(umfs)} dosya), {sections} bölüm, ObjType'lı {len(cat)}; "
            f"ObjType -> MLFB çözülme oranı {_pct(hit, len(rows))}"]


def _x_memo(data) -> list[str]:
    out = []
    for fn, idf in (("HATTRME1.DBF", "ATTRIIDM"), ("HATTARY1.DBF", "IDY")):
        got = [v for files in data.values() for f2, v in files.items() if f2 == fn]
        if not got:
            continue
        rs = [r for _, rr in got for r in rr]
        mf = sorted({n for fl, _ in got for n, t in fl if t in ("M", "B", "G")})
        lens: list = []
        cls: Counter = Counter()
        fam: Counter = Counter()
        by_id: Counter = Counter()
        has_mlfb = has_fw = 0
        for r in rs:
            for f in mf:
                txt = _memo_text(r.get(f))
                if txt is None:
                    continue
                lens.append(len(txt))
                c = _hw_class(txt.strip())
                cls[c] += 1
                by_id[(r.get(idf), c)] += 1
                m = _MLFB_ANY.search(txt)
                if m:
                    has_mlfb += 1
                    fam[m.group()[:7].upper()] += 1
                has_fw += bool(_FW_ANY.search(txt))
        out.append(f"- {fn[:-4]} memo ({mf}): {len(rs)} kayıt, memo dolu {len(lens)}; uzunluk {_minmax(lens)}; "
                   f"{idf} ilk 40: " + _hist(Counter(r.get(idf) for r in rs)))
        out.append(f"  - memo biçim sınıfı: {_hist(cls)}; MLFB içeren {has_mlfb}; FW içeren {has_fw}")
        out.append(f"  - ({idf}, sınıf) ilk 30: {_hist(by_id, 30)}")
        out.append(f"  - MLFB aile (ilk 7 karakter) ilk 20: {_hist(fam, 20)}")
    return out


def _x_join(data, project_of) -> list[str]:
    pdata = _by_project(data, project_of)
    hit_t = tot_t = hit_u = tot_u = 0
    for files in pdata.values():
        ids = {_int(r.get("ID")) for _, rs, _ in files.get("HOBJECT1.DBF", []) for r in rs}
        for _, rs, _k in files.get("HRELATI1.DBF", []):
            for r in rs:
                v = _int(r.get("TOBJID"))
                if v is not None:
                    tot_t += 1
                    hit_t += v in ids
        for _, rs, _k in files.get("HOBJECT1.DBF", []):
            for r in rs:
                v = _int(r.get("UNITID"))
                if v is not None:
                    tot_u += 1
                    hit_u += v in ids
    return [f"- Proje geneli (tüm hOmSave7 alt klasörleri) HOBJECT1.ID içinde çözülme: HRELATI1.TOBJID "
            f"{_pct(hit_t, tot_t)}; HOBJECT1.UNITID {_pct(hit_u, tot_u)}"]


def _x_position(data, project_of, labels) -> list[str]:
    pdata = _by_project(data, project_of)
    n_rows = n_keys = n_dup = max_rep = 0
    rep: Counter = Counter()
    for files in pdata.values():
        c: Counter = Counter()
        for _, rs, key in files.get("HOBJECT1.DBF", []):
            if labels.get(key) == "s7hstatx":
                continue
            for r in rs:
                c[tuple(_int(r.get(f)) for f in ("UNITID", "DPSUBSN", "SUBSTATN", "MODULN", "SUBMODN"))] += 1
        n_rows += sum(c.values())
        n_keys += len(c)
        for v in c.values():
            rep[v] += 1
            n_dup += v > 1
            max_rep = max(max_rep, v)
    return [f"- Konum tekilliği (UNITID, DPSUBSN, SUBSTATN, MODULN, SUBMODN; s7hstatx hariç): kayıt {n_rows}, "
            f"tekil anahtar {n_keys}, tekrarlı anahtar {n_dup}, en çok tekrar {max_rep}; tekrar sayısı×anahtar: "
            + _hist(rep, 10)]


def _x_stations(src, entries, data, project_of, labels) -> list[str]:
    from .parsers.hwconfig import scan_s7h
    pdata = _by_project(data, project_of)
    s7h: dict[str, list[str]] = {}
    for e in entries:
        if not e.name.lower().endswith(".s7h"):
            continue
        parts = e.rel.split("/")
        for i, p in enumerate(parts[:-1]):
            if p.lower() == "homsave7":
                s7h.setdefault("/".join(parts[:i]), []).append(e.rel)
                break
    out = ["- Station bazında HOBJECT1 nesne adedi (UNITID'e göre) ↔ .s7h MLFB adedi "
           "(anonim sıra; eşleşme varsayımı yok):"]
    for pi, proj in enumerate(sorted(set(pdata) | set(s7h))[:30], 1):
        by_unit: dict = {}
        for _, rs, key in pdata.get(proj, {}).get("HOBJECT1.DBF", []):
            if labels.get(key) == "s7hstatx":
                continue
            for r in rs:
                by_unit.setdefault(_int(r.get("UNITID")), Counter())[r.get("OBJTYP")] += 1
        st = sorted(((sum(c.values()), len(c)) for c in by_unit.values()), reverse=True)[:40]
        m = []
        for rel in s7h.get(proj, [])[:200]:
            try:
                m.append(sum(scan_s7h(src.materialize(rel)).values()))
            except Exception:  # noqa: BLE001
                m.append(-1)
        m.sort(reverse=True)
        eq = len({a for a, _ in st} & {x for x in m if x >= 0})
        out.append(f"  - proje p{pi}: station {len(by_unit)} (nesne adedi, OBJTYP çeşidi): "
                   + (", ".join(f"({a},{b})" for a, b in st) or "(yok)")
                   + f"; .s7h {len(m)} dosya, MLFB adedi: {m[:40] or '(yok)'}; eşit sayı kesişimi {eq}")
    return out


_STD_DIRS = frozenset((
    "ombstx", "homsave7", "ydbs", "xutils", "hrs", "global", "s7asrcom", "s7cfc", "s7cfcom", "s7sfc", "s7hstatx",
    "s7hk41ax", "s7hk31ax", "s7hkcomx", "s7wb", "s7bibli", "s7rscom", "wincproj", "offline", "online", "gracs",
    "scriptlib", "scriptact", "pas", "textlib", "archivemanager", "sfcrtbase", "opc", "umcproj", "s7ds", "s7mat",
    "s7topo"))
_CREATOR_OK = re.compile(
    r"^(STEP ?7|SIMATIC[ A-Z0-9.]{0,20}|SIEMENS|S7[A-Z0-9_]{0,8}|PCS ?7|WINCC|CFC|SFC|NETPRO|HWCONFIG)$", re.I)
_VER_OK = re.compile(r"^[0-9.]{1,12}$")
_S7VERS_OK = re.compile(r"^(?=.*\d)[\w.+ ]{1,24}$")


def _safe(v, pat, other="(diğer)") -> str:
    s = str(v if v is not None else "").replace("\x00", "").strip()
    return s if s and pat.match(s) else ("(boş)" if not s else other)


def _x_software(src, entries) -> list[str]:
    out = []

    def rows_of(name: str):
        res = []
        for e in entries:
            if e.name.upper() == name:
                try:
                    res += _hw_rows(src, e.rel)[1]
                except Exception as ex:  # noqa: BLE001
                    out.append(f"  - {name}: okunamadı ({type(ex).__name__})")
        return res

    tx = rows_of("TEXTOM.DBF")
    out.append(f"- TEXTOM.DBF {len(tx)} kayıt; S7VERS: "
               + _hist(Counter(_safe(r.get("S7VERS"), _S7VERS_OK) for r in tx), 20))
    for nm in ("S7CONTAI.DBF", "GNRESOFF.DBF", "BSTCNTOF.DBF"):
        rs = rows_of(nm)
        out.append(f"- {nm[:-4]} {len(rs)} kayıt; CREATOR: "
                   + _hist(Counter(_safe(r.get("CREATOR"), _CREATOR_OK, "diğer") for r in rs), 15)
                   + "; VERSION: " + _hist(Counter(_safe(r.get("VERSION"), _VER_OK) for r in rs), 15)
                   + "; INTVERSION: " + _hist(Counter(_safe(r.get("INTVERSION"), _VER_OK) for r in rs), 15))
    lic = [e for e in entries if e.name.lower().endswith(".liccount")]
    out.append(f"- .liccount: {len(lic)} dosya; boyut {_minmax([e.size for e in lic])}")
    out.append(f"- .ver {sum(1 for e in entries if e.name.lower().endswith('.ver'))}; "
               f".xdb {sum(1 for e in entries if e.name.lower().endswith('.xdb'))}; "
               f"*_TransferLog.zip {sum(1 for e in entries if e.name.lower().endswith('_transferlog.zip'))}; "
               f"UMCPROJ.DBF {'var' if any(e.name.upper() == 'UMCPROJ.DBF' for e in entries) else 'yok'}")
    files_by: Counter = Counter()
    exts_by: dict = {}
    for e in entries:
        for p in {x.lower() for x in e.rel.split("/")[:-1]}:
            files_by[p] += 1
            exts_by.setdefault(p, Counter())[_ext(e.name)] += 1
    masked: dict[str, str] = {}
    parts = []
    for p, n in files_by.most_common(40):
        nm = p if p in _STD_DIRS else masked.setdefault(p, f"d{len(masked) + 1}")
        parts.append(f"{nm}={n} ({', '.join(k for k, _ in exts_by[p].most_common(3))})")
    out.append("- Teknik klasör adı histogramı (dosya sayısı, en çok 3 uzantı; Siemens sabit adları açık, "
               "diğerleri maskeli): " + "; ".join(parts))
    return out


_AUTHOR_OK = ("ADVL", "DRIV", "ELEM", "ES_", "COMM", "F_SAFE", "SIEMENS")


def _x_po(src, entries) -> list[str]:
    from .parsers import subblk as sb
    out = []
    mel = []
    for e in entries:
        if e.name.upper() == "MELDOM.DBF":
            try:
                mel += _hw_rows(src, e.rel)[1]
            except Exception as ex:  # noqa: BLE001
                out.append(f"- MELDOM.DBF: okunamadı ({type(ex).__name__})")
    out.append(f"- MELDOM.DBF {len(mel)} kayıt; SUBCOUNT toplamı {sum(_int(r.get('SUBCOUNT')) or 0 for r in mel)}; "
               "ATYPE: " + _hist(Counter(_safe(r.get("ATYPE"), _CAT_OK) for r in mel), 20))
    n_if = n_mc = n_files = 0
    where: Counter = Counter()
    authors: Counter = Counter()
    for e in [x for x in entries if x.name.upper() == "SUBBLK.DBF"][:40]:
        try:
            p = src.materialize_with_memo(e.rel)
            n_files += 1
            c_if, c_mc, w = _scan_smc(p)
            n_if += c_if
            n_mc += c_mc
            where.update(w)
            bf = sb.parse_subblk(p)
            auth = {(h.kind, h.number): (h.author or "(boş)") for h in bf.blocks}
            for (kind, nr), n in bf.instances_per_fb.items():
                a = auth.get((kind, nr), "(block yok)")
                authors[a if a.upper().startswith(_AUTHOR_OK) or a.startswith("(") else "diğer"] += n
        except Exception as ex:  # noqa: BLE001
            out.append(f"  - SUBBLK: okunamadı ({type(ex).__name__})")
    out.append(f"- SUBBLK interface kaydı (SUBBLKTYP 00004) {n_if}; 'S7_m_c' içeren {n_mc} ({n_files} klasör); "
               f"memo alanı: {_hist(where)}")
    out.append("- Author bazında instance DB (whitelist + 'diğer'): " + _hist(authors, 15))
    return out


def _scan_smc(dbf_path, limit: int = 5000):
    """SUBBLK interface (SUBBLKTYP 4) kayıtlarının memo'larında 'S7_m_c' ara -> (interface sayısı, eşleşen, {alan: n})."""
    from ._vendor import dbfread
    from .parsers.subblk import RawMemoFile
    t = dbfread.DBF(str(dbf_path), encoding="latin1", raw=True, ignore_missing_memofile=True, load=False)
    mfields = [f.name for f in t.fields if f.type == "M"]
    n_if = n_mc = 0
    where: Counter = Counter()
    rm = RawMemoFile(t.memofilename) if t.memofilename else None
    try:
        for rec in t:
            if bytes(rec.get("SUBBLKTYP") or b"").strip() not in (b"00004", b"4"):
                continue
            n_if += 1
            if n_if > limit:
                break
            if rm is None:
                continue
            hit = False
            for f in mfields:
                try:
                    idx = int(bytes(rec.get(f) or b"").strip() or 0)
                except ValueError:
                    continue
                data = rm[idx] if idx else None
                if data and b"S7_m_c" in data:
                    where[f] += 1
                    hit = True
            n_mc += hit
    finally:
        if rm is not None:
            rm.close()
    return min(n_if, limit), n_mc, where


# ---------------------------------------------------------------------------------------------------------------
# Boşluk kapatma S3 (docs/ACIK_KAPATMA_PLANI.md): CPU parametre memo, chart (DOTS / GEN), Plant Hierarchy adayları.
# Gizlilik: ad / NAME / GUID / müşteri metni yok; yalnız sayı, boyut, hex başlık. 111142 ham değer ASLA yazılmaz.
# ---------------------------------------------------------------------------------------------------------------
_CPU_PARAM_HDR = {110717: b"\x0a\x02", 111139: b"\x16\x13"}   # ham baytları yazılabilen memo'lar (başlık eşleşirse)
_CPU_PARAM_HEAD = 24                                           # yazılan ilk bayt sayısı (izinli liste)
_CPU_PARAM_PROTECT = {111142}                                  # koruma / parola adayı: yalnız uzunluk + ilk 2 bayt
_PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{4,}")


def _memo_bytes(v) -> bytes | None:
    if v is None:
        return None
    return bytes(v) if isinstance(v, (bytes, bytearray)) else str(v).encode("latin1", "replace")


def cpu_param_probe(src) -> list[str]:
    """HATTRME1 memo 110717 / 111139 (uzunluk + ilk baytlar), 111142 (uzunluk + ilk 2 bayt), HATTARY1 sayısal özet."""
    try:
        return _cpu_param_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- cpu_param_probe: okunamadı ({type(ex).__name__})"]


def _cpu_param_probe(src) -> list[str]:
    entries = list(src.entries)
    dirs, _ = _hw_dirs(entries)
    per_id: dict[int, list[bytes]] = {}
    ary_hist = {"IDY": Counter(), "VERSION": Counter(), "COUNT": Counter(), "LISTLEN": Counter(),
                "memo uzunluk": Counter(), "memo başlık (4 bayt hex)": Counter(), "ilk giriş ilk u32": Counter()}
    n_me = n_ary = 0
    for key in sorted(dirs):
        files = dirs[key]
        if "HATTRME1.DBF" in files:
            try:
                fl, rs = _hw_rows(src, files["HATTRME1.DBF"])
            except Exception:  # noqa: BLE001
                fl, rs = [], []
            mf = [n for n, t in fl if t in ("M", "B", "G")]
            for r in rs:
                aid = _int(r.get("ATTRIIDM"))
                if aid is None or not (aid in _CPU_PARAM_HDR or aid in _CPU_PARAM_PROTECT):
                    continue
                for f in mf:
                    b = _memo_bytes(r.get(f))
                    if b is not None:
                        per_id.setdefault(aid, []).append(b)
                        n_me += 1
        if "HATTARY1.DBF" in files:
            try:
                fl, rs = _hw_rows(src, files["HATTARY1.DBF"])
            except Exception:  # noqa: BLE001
                fl, rs = [], []
            mf = [n for n, t in fl if t in ("M", "B", "G")]
            for r in rs:
                n_ary += 1
                for k in ("IDY", "VERSION", "COUNT", "LISTLEN"):
                    ary_hist[k][r.get(k)] += 1
                for f in mf:
                    b = _memo_bytes(r.get(f))
                    if not b:
                        continue
                    ary_hist["memo uzunluk"][len(b)] += 1
                    ary_hist["memo başlık (4 bayt hex)"][b[:4].hex()] += 1
                    if len(b) >= 8:
                        ary_hist["ilk giriş ilk u32"][int.from_bytes(b[4:8], "little")] += 1
    out = ["- Not: yalnız sayı / hex başlık; NAME, GUID, ham 111142 değeri yok."]
    if not n_me and not n_ary:
        return out + ["- HATTRME1 / HATTARY1 CPU parametre kaydı yok"]
    for aid in sorted(per_id):
        vals = per_id[aid]
        lens = Counter(len(b) for b in vals)
        if aid in _CPU_PARAM_PROTECT:
            heads = Counter(b[:2].hex() for b in vals)
            out.append(f"- ATTRIIDM {aid} (n={len(vals)}, koruma adayı): uzunluk {_hist(lens, 10)}; ilk 2 bayt (hex) {_hist(heads, 10)}")
            continue
        hdr = _CPU_PARAM_HDR[aid]
        ok = [b for b in vals if b[:2] == hdr and not _PRINTABLE_RUN.search(b[:_CPU_PARAM_HEAD])]
        heads = Counter(b[:_CPU_PARAM_HEAD].hex() for b in ok)
        out.append(f"- ATTRIIDM {aid} (n={len(vals)}): uzunluk {_hist(lens, 10)}; başlık {hdr.hex()} eşleşen {len(ok)}; "
                   f"ilk {_CPU_PARAM_HEAD} bayt (hex) ilk 12: {_hist(heads, 12)}")
        rest = Counter(b[:2].hex() for b in vals if b not in ok)
        if rest:
            out.append(f"  - eşleşmeyen {sum(rest.values())}: yalnız ilk 2 bayt (hex) {_hist(rest, 10)}")
    if n_ary:
        out.append(f"- HATTARY1 {n_ary} kayıt")
        for k, c in ary_hist.items():
            out.append(f"  - {k}: {_hist(c, 20)}")
    return out


_CHART_DIR = {"es_loc", "es_glob"}
_GEN_NAME = re.compile(r"^[A-Z0-9_]{3,12}\.(OUT|LOG|INI|RET)$")
_GEN_PATTERNS = (("IM_DRV", re.compile(rb"IM_DRV", re.I)), ("@ chart yolu", re.compile(rb"@[A-Za-z0-9_]")),
                 ("F_CYC_CO", re.compile(rb"F_CYC_CO", re.I)), ("SFC", re.compile(rb"SFC", re.I)),
                 ("ERROR", re.compile(rb"ERROR", re.I)), ("WARNING", re.compile(rb"WARNING", re.I)))
_GEN_MAX = 5 * 1024 * 1024
_GEN_BUDGET = 60 * 1024 * 1024


def _chart_parts(rel: str):
    """('es_loc'|'es_glob', <n klasörü>, alt klasör (küçük), dosya adı) veya None."""
    parts = rel.replace("\\", "/").split("/")
    for i, p in enumerate(parts[:-1]):
        if p.lower() in _CHART_DIR:
            rest = parts[i + 1:]
            return p.lower(), (rest[0] if len(rest) > 2 else ""), (rest[-2].lower() if len(rest) > 1 else ""), rest[-1]
    return None


def chart_probe(src) -> list[str]:
    """ES_LOC / ES_GLOB: DOTS dosyalarının varlığı, boyutu, ilk 32 bayt (hex); GEN loglarında sabit kalıp SAYILARI."""
    try:
        return _chart_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- chart_probe: okunamadı ({type(ex).__name__})"]


def _mask_printable_hex(d: bytes) -> str:
    """Hex; >= 4 ardışık yazdırılabilir ASCII bayt (ad / metin olabilir) 'xx' ile maskelenir (`_dbn_shape` ile aynı yöntem)."""
    masked = [False] * len(d)
    for m in _PRINTABLE_RUN.finditer(d):
        for i in range(m.start(), m.end()):
            masked[i] = True
    return "".join("xx" if masked[i] else f"{d[i]:02x}" for i in range(len(d)))


def _chart_probe(src) -> list[str]:
    entries = list(src.entries)
    dots: dict[tuple, list] = {}
    gen: list = []
    other: Counter = Counter()
    for e in entries:
        cp = _chart_parts(e.rel)
        if not cp:
            continue
        kind, _n, sub, fn = cp
        up = fn.upper()
        if up.startswith("DOTS"):
            dots.setdefault((kind, sub), []).append(e)
        elif sub == "gen":
            gen.append((e, up))
        else:
            other[(kind, sub)] += 1
    if not dots and not gen:
        return ["- ES_LOC / ES_GLOB altında DOTS / GEN dosyası yok"]
    out = ["- Not: klasör / dosya adı yazılmaz (yalnız standart DOTS adları); GEN'de yalnız kalıp SAYISI."]
    for (kind, sub), es in sorted(dots.items()):
        ext = Counter(Path(e.name).suffix.upper() or "(uzantısız)" for e in es)
        sizes = [e.size for e in es]
        out.append(f"- {kind}/*/{sub or '(kök)'}/DOTS*: {len(es)} dosya, uzantılar {_hist(ext, 12)}; "
                   f"boyut {_minmax(sizes)} bayt, toplam {sum(sizes)}")
        dat = sorted((e for e in es if e.name.upper().endswith(".DAT")), key=lambda e: (e.name.upper(), e.size))
        seen = set()
        for e in dat:
            nm = e.name.upper()
            if not re.fullmatch(r"DOTS\d{2}\.DAT", nm) or nm in seen:
                continue
            seen.add(nm)
            try:
                head = src.read_head(e.rel, 32)
            except Exception as ex:  # noqa: BLE001
                out.append(f"  - {nm} {e.size} bayt: ilk 32 bayt okunamadı ({type(ex).__name__})")
                continue
            out.append(f"  - {nm} {e.size} bayt: ilk 32 bayt (hex; xx = maskeli yazdırılabilir ASCII) "
                       f"{_mask_printable_hex(bytes(head[:32]))}")
    if other:
        out.append("- DOTS dışı dosya sayısı (kind/alt klasör): " + ", ".join(
            f"{k[0]}/{k[1] or '(kök)'}={n}" for k, n in sorted(other.items())[:10]))
    agg: dict[str, dict] = {}
    budget = _GEN_BUDGET
    for e, up in gen:
        name = up if _GEN_NAME.match(up) else "(diğer)"
        a = agg.setdefault(name, {"files": 0, "lines": 0, "bytes": 0, "skipped": 0, **{k: 0 for k, _ in _GEN_PATTERNS}})
        a["files"] += 1
        a["bytes"] += e.size
        if e.size > _GEN_MAX or budget < e.size:
            a["skipped"] += 1
            continue
        try:
            data = src.read_bytes(e.rel)
        except Exception:  # noqa: BLE001
            a["skipped"] += 1
            continue
        budget -= len(data)
        a["lines"] += data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
        for k, rx in _GEN_PATTERNS:
            a[k] += len(rx.findall(data))
    if agg:
        out.append(f"- GEN dosyaları: {sum(a['files'] for a in agg.values())} dosya")
    for name, a in sorted(agg.items()):
        pats = ", ".join(f"{k}={a[k]}" for k, _ in _GEN_PATTERNS)
        out.append(f"  - {name}: {a['files']} dosya, {a['bytes']} bayt, {a['lines']} satır; {pats}"
                   + (f"; okunmayan {a['skipped']}" if a["skipped"] else ""))
    try:
        out += _log_shapes(src, gen)
    except Exception as ex:  # noqa: BLE001
        out.append(f"- log şekli: okunamadı ({type(ex).__name__})")
    try:
        out += _chart_store_lines(src, dots)
    except Exception as ex:  # noqa: BLE001
        out.append(f"- chart kayıtları (DOTS02): okunamadı ({type(ex).__name__})")
    return out


def _chart_store_lines(src, dots: dict) -> list[str]:
    """ES_LOC/<n>/ENV/DOTS02.DAT chart kayıt sayımı (`parsers.cfc_charts`); yalnız sayı / sınıf dağılımı, ad yazılmaz."""
    from .parsers import cfc_charts as cc
    es = [e for e in dots.get(("es_loc", "env"), []) if e.name.upper() == "DOTS02.DAT" and 0 < e.size <= cc.MAX_BYTES]
    if not es:
        return []
    out = []
    for e in sorted(es, key=lambda x: x.rel)[:8]:
        recs = cc.parse_records(bytes(src.read_bytes(e.rel)))
        idx_rel = e.rel.rsplit("/", 1)[0] + "/DOTS00.IDX"
        agree = ""
        try:
            ents = cc.parse_index(bytes(src.read_bytes(idx_rel)))
            by: dict = {}
            for n, i, t in ents:
                if t == cc.OBJ_CHART:
                    by.setdefault(i, set()).add(n)
            agree = f"; IDX ad+ID örtüşmesi {sum(1 for r in recs if r.name[:22] in by.get(r.obj_id, ()))}/{len(recs)}"
        except Exception:  # noqa: BLE001
            agree = "; IDX okunamadı"
        out.append(f"- chart kayıtları (DOTS02, klasör adı yazılmaz): {len(recs)} kayıt, CFC {sum(1 for r in recs if r.kind == cc.KIND_CFC)}, "
                   f"SFC {sum(1 for r in recs if r.kind == cc.KIND_SFC)}, '@' sistem {sum(1 for r in recs if r.system)}, "
                   f"sınıf dağılımı {_hist(Counter(r.group for r in recs), 10)}{agree}")
    return out


# --- GEN log 'şekil' prob'u: gerçek ad / değer yazılmaz; harf dizisi -> A, rakam dizisi -> 9, ayraçlar korunur ---
_SHAPE_LOGS = ("LOADREFS.LOG", "LOADPROT.LOG", "S7RDBACK.OUT")
_SHAPE_FILE_MAX = 5 * 1024 * 1024
_SHAPE_BUDGET = 30 * 1024 * 1024
_SHAPE_LEN = 120
_SHAPE_KEEP = set("\\/:;,=[]()@\t.-_")
_SHAPE_TOK = re.compile(r"[A9]+|.", re.S)
_AT_PATH = re.compile(r"@[^\s;,=\"'()\[\]]+")


def _decode_text(data: bytes) -> str:
    if len(data) >= 4 and data[1:2] == b"\x00" and data[3:4] == b"\x00":
        return data.decode("utf-16-le", "replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    return data.decode("latin1", "replace")


def shape_of(line: str, limit: int = _SHAPE_LEN) -> str:
    """Satırın maskeli şekli: harf (ve ASCII dışı) dizisi 'A', rakam dizisi '9', bazı ayraçlar korunur, boşluk tek ' ',
    diğer karakterler '?'. Ad / değer asla çıkmaz."""
    out: list[str] = []
    for ch in line:
        if ch.isdigit():
            c = "9"
        elif ch.isalpha():
            c = "A"
        elif ch in _SHAPE_KEEP:
            c = ch
        elif ch.isspace():
            c = " "
        else:
            c = "?"
        if c in "A9" and out and out[-1] == c:
            continue
        if c == " " and out and out[-1] == " ":
            continue
        out.append(c)
    s = "".join(out).strip()
    return s if len(s) <= limit else s[:limit] + "…"


def _prefix_shape(shape: str) -> str:
    return " ".join(_SHAPE_TOK.findall(shape.replace(" ", ""))[:3]) if shape else ""


def _log_shapes(src, gen) -> list[str]:
    by_name: dict[str, list] = {}
    for e, up in gen:
        if up in _SHAPE_LOGS:
            by_name.setdefault(up, []).append(e)
    if not by_name:
        return []
    out = ["- GEN log şekli (A = harf dizisi, 9 = rakam dizisi; ad / değer yazılmaz):"]
    budget = _SHAPE_BUDGET
    for name in _SHAPE_LOGS:
        es = by_name.get(name)
        if not es:
            continue
        try:
            samples: list[str] = []
            prefixes: Counter = Counter()
            seps: Counter = Counter()
            nlines = nat = unread = trunc = 0
            for e in es:
                n = min(e.size, _SHAPE_FILE_MAX)
                if n <= 0 or budget < n:
                    unread += 1
                    continue
                try:
                    data = bytes(src.read_head(e.rel, n))
                except Exception:  # noqa: BLE001
                    unread += 1
                    continue
                budget -= len(data)
                if e.size > _SHAPE_FILE_MAX:
                    trunc += 1
                    cut = data.rfind(b"\n")
                    if cut > 0:
                        data = data[:cut]
                for raw in _decode_text(data).splitlines():
                    if not any(c.isalnum() for c in raw):
                        continue
                    nlines += 1
                    sh = shape_of(raw)
                    if len(samples) < 6:
                        samples.append(sh)
                    prefixes[_prefix_shape(sh)] += 1
                    paths = _AT_PATH.findall(raw)
                    if paths:
                        nat += 1
                        for p in paths[:1]:
                            seps[sum(p.count(c) for c in "\\/")] += 1
            out.append(f"  - {name}: {len(es)} dosya, {nlines} anlamlı satır"
                       + (f"; ilk 5 MB ile sınırlı {trunc} dosya" if trunc else "")
                       + (f"; okunmayan {unread}" if unread else ""))
            for i, s in enumerate(samples, 1):
                out.append(f"    - satır {i}: {s}")
            if prefixes:
                out.append("    - satır başı kalıpları (ilk 3 token, ilk 15): "
                           + ", ".join(f"{k or '(boş)'}×{c}" for k, c in prefixes.most_common(15)))
            if nat:
                out.append(f"    - '@' yollu satır {nat}; yoldaki ayraç sayısı dağılımı: "
                           + ", ".join(f"{k}×{c}" for k, c in sorted(seps.items())[:20]))
        except Exception as ex:  # noqa: BLE001
            out.append(f"  - {name}: okunamadı ({type(ex).__name__})")
    return out


_CFC_SCT_TAGS = ("CFC_HWC", "Multiproject", "Project", "AS", "HWObject", "CFCObject", "MultiProjectOverview", "MultiProject",
                 "AdditionalDeviceList", "ProjectList", "Device", "Interface")
_CFC_HEAD = 256 * 1024
_CFC_SAMPLE_ROWS = 200
_CFC_SAMPLE_FILES = 5


def cfc_sct_probe(src) -> list[str]:
    """CFC export CSV (PS / B), CFC_HWC_data.xml ve SCT MP_Overview.xml: dosya sayısı, Siemens sabit başlık adları, satır sayısı,
    değer ŞEKİLLERİ (A = harf dizisi, 9 = rakam dizisi). Chart / block adı, IP ve değer yazılmaz."""
    try:
        return _cfc_sct_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- cfc_sct_probe: okunamadı ({type(ex).__name__})"]


def _cfc_sct_probe(src) -> list[str]:
    import csv
    import io
    import xml.etree.ElementTree as ET

    from .parsers import cfc_export
    ents = {"ps": [], "b": [], "hwc": [], "mp": []}
    for e in src.entries:
        low = e.rel.lower()
        name = low.rsplit("/", 1)[-1]
        if name.endswith(".csv") and cfc_export.is_name(e.rel):
            try:
                kind = cfc_export.looks_like(bytes(src.read_head(e.rel, 4096)))
            except Exception:  # noqa: BLE001
                kind = ""
            if kind:
                ents[kind].append(e)
        elif name == "cfc_hwc_data.xml":
            ents["hwc"].append(e)
        elif name == "mp_overview.xml" and "/sct/" in f"/{low}":
            ents["mp"].append(e)
    if not any(ents.values()):
        return ["- CFC export / SCT dosyası yok"]
    out = [f"- Dosya sayısı: PS.csv {len(ents['ps'])}, B.csv {len(ents['b'])}, CFC_HWC_data.xml {len(ents['hwc'])}, "
           f"MP_Overview.xml {len(ents['mp'])}"]
    for kind, cols in (("ps", cfc_export.PS_COLUMNS), ("b", cfc_export.B_COLUMNS)):
        es = ents[kind]
        if not es:
            continue
        known = {c.lower() for c in cols}
        hdr_seen: Counter = Counter()
        unknown_cols = 0
        shapes: dict[str, Counter] = {}
        nrows = 0
        for e in es:
            try:
                data = bytes(src.read_head(e.rel, _CFC_HEAD if e.size > _CFC_HEAD else max(e.size, 1)))
                enc = cfc_export.detect_encoding(data)
                lines = data.decode(enc, "replace").splitlines()
                if e.size > len(data) and lines:
                    lines = lines[:-1]                                  # kesik son satır
                rows = list(csv.reader(io.StringIO("\n".join(lines))))
            except Exception:  # noqa: BLE001
                out.append(f"- {kind.upper()}.csv dosyası okunamadı")
                continue
            if not rows:
                continue
            header = [c.strip() for c in rows[0]]
            nrows += max(len(rows) - 1, 0) if e.size <= len(data) else 0
            for c in header:
                if c.lower() in known:
                    hdr_seen[c] += 1
                else:
                    unknown_cols += 1
            for r in rows[1:_CFC_SAMPLE_ROWS + 1]:
                for c, v in zip(header, r):
                    if c.lower() in known and v.strip():
                        shapes.setdefault(c, Counter())[shape_of(v, 24)] += 1
        out.append(f"- {kind.upper()}.csv: sütun adları (Siemens sabit başlıkları): "
                   + (", ".join(f"{k}×{n}" for k, n in sorted(hdr_seen.items())) or "-")
                   + f"; bilinmeyen başlık sütunu {unknown_cols}; satır (küçük dosyalarda tam sayım): {nrows}")
        for c in cols:
            if c in shapes:
                out.append(f"  - {c}: " + ", ".join(f"{s}×{n}" for s, n in shapes[c].most_common(3)))
    for kind, label in (("hwc", "CFC_HWC_data.xml"), ("mp", "MP_Overview.xml")):
        tags: Counter = Counter()
        ipshapes: Counter = Counter()
        for e in ents[kind][:_CFC_SAMPLE_FILES]:
            if e.size > 16 * 1024 * 1024:
                out.append(f"- {label}: 16 MB üstü, okunmadı")
                continue
            try:
                root = ET.fromstring(bytes(src.read_bytes(e.rel)))
            except Exception as ex:  # noqa: BLE001
                out.append(f"- {label}: okunamadı ({type(ex).__name__})")
                continue
            for el in root.iter():
                t = el.tag.rsplit("}", 1)[-1]
                tags[t if t in _CFC_SCT_TAGS else "(diğer)"] += 1
                if t == "Interface":
                    ipshapes[shape_of(el.get("ipAddress", ""), 24) or "(boş)"] += 1
        if tags:
            out.append(f"- {label} öğe sayıları: " + ", ".join(f"{k}×{n}" for k, n in sorted(tags.items())))
        if ipshapes:
            out.append(f"- {label} adres alanı şekilleri: " + ", ".join(f"{k}×{n}" for k, n in ipshapes.most_common(5)))
    return out


_SRC_FILES_MAX = 3
_SRC_HEAD = 4096


def source_probe(src) -> list[str]:
    """S7 source klasörü (`s7asrcom/`) yapı prob'u: dosya sayısı / uzantı / derinlik / maskeli dosya adı şekli + birkaç
    küçük dosyanın ilk satırlarının maskeli şekli. Block ↔ source eşlemesi için gerçek yapı bu çıktıdan öğrenilecek;
    ad / içerik yazılmaz (harf dizisi A, rakam dizisi 9)."""
    try:
        return _source_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- source_probe: okunamadı ({type(ex).__name__})"]


def _source_probe(src) -> list[str]:
    ents = []
    for e in src.entries:
        parts = e.rel.split("/")
        low = [p.lower() for p in parts[:-1]]
        if "s7asrcom" in low:
            ents.append((e, parts[low.index("s7asrcom") + 1:]))
    if not ents:
        return ["- s7asrcom klasörü yok"]
    out = [f"- Dosya sayısı: {len(ents)}; s7asrcom klasörü sayısı: "
           f"{len({e.rel.lower().split('/s7asrcom/')[0] for e, _ in ents})}"]
    out.append("- Uzantılar: " + ", ".join(f"{k} ×{n}" for k, n in Counter(_ext(e.name) for e, _ in ents).most_common(15)))
    out.append("- Derinlik (s7asrcom altı): " + ", ".join(f"{k}:{n}" for k, n in sorted(Counter(len(p) for _, p in ents).items())))
    sizes = [e.size for e, _ in ents]
    out.append(f"- Boyut: min {min(sizes)}, medyan {sorted(sizes)[len(sizes) // 2]}, max {max(sizes)} bayt")
    shapes = Counter(shape_of(p[-1]) for _, p in ents)
    out.append("- Dosya adı şekilleri (ilk 12): " + ", ".join(f"{k} ×{n}" for k, n in shapes.most_common(12)))
    out.append("- Alt klasör adı şekilleri (ilk 8): " + (", ".join(
        f"{k} ×{n}" for k, n in Counter(shape_of(q) for _, p in ents for q in p[:-1]).most_common(8)) or "-"))
    picked, seen_ext = [], set()
    for e, p in sorted(ents, key=lambda x: x[0].size):
        x = _ext(e.name)
        if 0 < e.size <= 256 * 1024 and x not in seen_ext:
            seen_ext.add(x)
            picked.append(e)
        if len(picked) >= _SRC_FILES_MAX:
            break
    for e in picked:
        try:
            raw = _decode_text(bytes(src.read_head(e.rel, _SRC_HEAD)))
        except Exception:  # noqa: BLE001
            out.append(f"- {_ext(e.name)} dosyası okunamadı")
            continue
        lines = [ln for ln in raw.splitlines() if any(c.isalnum() for c in ln)][:4]
        out.append(f"- {_ext(e.name)} ilk satır şekilleri ({e.size} bayt): " + " | ".join(shape_of(ln) for ln in lines))
    return out


_PH_TAG = re.compile(rb"<\s*([A-Za-z_][\w.:-]*)")
_PH_XML_MAX = 1024 * 1024


def ph_probe(src) -> list[str]:
    """Plant Hierarchy aday dosyaları: AMObjs/AMDBase.db(n), s7extref/*.xml, S7PPLOMX/layout, XDBs. Adlar / içerik yok."""
    try:
        return _ph_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- ph_probe: okunamadı ({type(ex).__name__})"]


def _ph_probe(src) -> list[str]:
    entries = list(src.entries)
    groups: dict[str, list] = {"AMObjs/AMDBase.db": [], "AMObjs/AMDBase.dbn": [], "s7extref/*.xml": [],
                               "S7PPLOMX/layout": [], "XDBs/*": []}
    for e in entries:
        parts = [p.lower() for p in e.rel.replace("\\", "/").split("/")]
        if len(parts) < 2:
            continue
        d, f = parts[-2], parts[-1]
        if d == "amobjs" and f == "amdbase.db":
            groups["AMObjs/AMDBase.db"].append(e)
        elif d == "amobjs" and f == "amdbase.dbn":
            groups["AMObjs/AMDBase.dbn"].append(e)
        elif d == "s7extref" and f.endswith(".xml"):
            groups["s7extref/*.xml"].append(e)
        elif d == "s7pplomx" and f == "layout":
            groups["S7PPLOMX/layout"].append(e)
        elif d == "xdbs":
            groups["XDBs/*"].append(e)
    out = ["- Not: dosya adı / değer yazılmaz; XML için etiket / öznitelik adları (şema) ve sınıf token şekli."]
    for label, es in groups.items():
        if not es:
            out.append(f"- {label}: yok")
            continue
        sizes = [e.size for e in es]
        line = f"- {label}: {len(es)} dosya, boyut {_minmax(sizes)} bayt, toplam {sum(sizes)}"
        if label == "s7extref/*.xml":
            tags = distinct = unread = 0
            names: set = set()
            for e in es:
                if e.size > _PH_XML_MAX:
                    unread += 1
                    continue
                try:
                    found = _PH_TAG.findall(src.read_bytes(e.rel))
                except Exception:  # noqa: BLE001
                    unread += 1
                    continue
                tags += len(found)
                names.update(found)
            distinct = len(names)
            line += f"; etiket sayısı {tags}, farklı etiket adı sayısı {distinct}" + (f"; okunmayan {unread}" if unread else "")
        out.append(line)
        try:
            if label == "s7extref/*.xml":
                out += _xml_schema(src, es)
            elif label == "AMObjs/AMDBase.db":
                out += _ph_db_summary(src, es)
            elif label == "AMObjs/AMDBase.dbn":
                out += _dbn_shape(src, es)
        except Exception as ex:  # noqa: BLE001
            out.append(f"  - {label}: ayrıntı okunamadı ({type(ex).__name__})")
    return out


_XML_ELEM = re.compile(r"<\s*([A-Za-z_][\w.:-]*)([^<>]*)>")
_XML_ATTR = re.compile(r"([A-Za-z_][\w.:-]*)\s*=\s*(\"[^\"]*\"|'[^']*')")
_PH_TOTAL_BUDGET = 30 * 1024 * 1024
_PH_FILE_MAX = 5 * 1024 * 1024


# İzin listesi: s7extref şemasında gerçek çıktıda görülen adlar; dışındakiler (veri-güdümlü olabilir) '(diğer)'.
_XML_KNOWN_TAGS = frozenset({"env", "proxy", "proxy_ref", "udas", "envs", "plants", "plant", "stub",
                             "proxy_ref_list", "proxies", "stubs"})
_XML_KNOWN_ATTRS = frozenset({"id", "guid", "obj_type", "host_name", "local_path", "env_name", "version", "last_id",
                              "link_id", "stub_id", "proxy_id", "env_ref_id", "Netzname", "Projektname"})
_XML_OTHER = "(diğer)"


def _xml_schema(src, es) -> list[str]:
    """Etiket adları (şema) + her etiketin öznitelik ADLARI ve sayıları; değer yalnız sınıf token şekli (ilk 3).
    Etiket / öznitelik adı yalnız izin listesindeyse yazılır, diğerleri '(diğer)'."""
    tags: Counter = Counter()
    attrs: dict[str, Counter] = {}
    shapes: dict[tuple, Counter] = {}
    budget = _PH_TOTAL_BUDGET
    unread = 0
    for e in es:
        if e.size > _PH_FILE_MAX or budget < e.size:
            unread += 1
            continue
        try:
            text = _decode_text(src.read_bytes(e.rel))
        except Exception:  # noqa: BLE001
            unread += 1
            continue
        budget -= e.size
        for m in _XML_ELEM.finditer(text):
            tag = m.group(1)
            tag = tag if tag in _XML_KNOWN_TAGS else _XML_OTHER
            tags[tag] += 1
            for am in _XML_ATTR.finditer(m.group(2)):
                an = am.group(1)
                an = an if an in _XML_KNOWN_ATTRS else _XML_OTHER
                attrs.setdefault(tag, Counter())[an] += 1
                shapes.setdefault((tag, an), Counter())[shape_of(am.group(2)[1:-1], 40)] += 1
    out = [f"  - etiket adları ({len(tags)} farklı): " + ", ".join(f"{t}×{c}" for t, c in tags.most_common(40))]
    for t in sorted(attrs):
        out.append(f"    - <{t}> öznitelikleri: " + ", ".join(
            f"{a}×{c} [değer şekli: " + " | ".join(s or "(boş)" for s, _ in shapes[(t, a)].most_common(3)) + "]"
            for a, c in attrs[t].most_common(20)))
    if unread:
        out.append(f"    - okunmayan {unread}")
    return out


def _ph_db_summary(src, es) -> list[str]:
    """AMDBase.db okunabiliyorsa AD İÇERMEYEN özet satırı (düğüm / kök / derinlik / güven); okunamayan dosya için satır yok."""
    from .parsers.plant_hierarchy import parse_amdbase
    out = []
    for i, e in enumerate(es[:5], 1):
        ph = parse_amdbase(src.materialize(e.rel))
        if ph.error:
            continue
        s = ph.summary()
        out.append(f"  - AMDBase.db #{i}: {s['nodes']} düğüm, {s['roots']} kök, derinlik {s['depth']}, "
                   f"atanmış nesne {s['objects'] or '{}'}, ağaç doğrulandı: {'evet' if s['tree_ok'] else 'hayır'}, "
                   f"nesne sayısı eşleşti: {s['object_count_match']}, güven {s['confidence']}")
    return out


def _dbn_shape(src, es) -> list[str]:
    out = []
    for e in es[:3]:
        if e.size > 256:
            out.append(f"  - AMDBase.dbn {e.size} bayt: 256 bayttan büyük, hex yazılmadı")
            continue
        try:
            d = bytes(src.read_bytes(e.rel))
        except Exception as ex:  # noqa: BLE001
            out.append(f"  - AMDBase.dbn {e.size} bayt: okunamadı ({type(ex).__name__})")
            continue
        runs = [m for m in re.finditer(rb"[\x20-\x7e]{4,}", d)]
        if not runs:
            out.append(f"  - AMDBase.dbn {len(d)} bayt (hex): {d.hex()}")
            continue
        b = bytearray(d)
        for m in runs:
            b[m.start():m.end()] = b"\x00" * (m.end() - m.start())
        hx = "".join("xx" if any(m.start() <= i < m.end() for m in runs) else f"{b[i]:02x}" for i in range(len(b)))
        out.append(f"  - AMDBase.dbn {len(d)} bayt: yazdırılabilir ASCII var, uzunluklar "
                   + ", ".join(str(m.end() - m.start()) for m in runs) + f" (içerik yazılmadı); hex (xx = maskeli): {hx}")
    return out


# ---------------------------------------------------------------------------------------------------------------
# Parser-nesil kaydı (matris 5; DAHİLİ: forensic_coverage.json). Hangi parser hangi STEP 7 / PCS 7 nesli için doğrulandı?
# Gerçek bir backup ile doğrulama kaydı repoda yok; bu yüzden `verified_generations` boştur ve yalnız sentetik fixture
# ile doğrulandığı yazılır. Nesil adı UYDURULMAZ: gerçek örnek / Siemens dokümanı gelince `verified_generations` doldurulur.
# ---------------------------------------------------------------------------------------------------------------
_GEN_NEED = "gerçek örnek backup veya Siemens dokümanı lazım"
PARSER_GENERATIONS: dict[str, dict] = {
    name: {"kind": kind, "verified_generations": [], "verification": "yalnız sentetik fixture", "needs": _GEN_NEED}
    for name, kind in (("hw_probe", "hOmSave7 DBF"), ("netpro_probe", "CONN / CO_n DBF"), ("cpu_param_probe", "HATTRME1 / HATTARY1 memo"),
                       ("chart_probe", "chart DOTS / GEN"), ("ph_probe", "Plant Hierarchy"), ("source_probe", "source / log"),
                       ("wincc_probe", "WinCC proje"), ("version_probe", "sürüm dizgisi"),
                       ("blockmap._TolerantParser", "DBF alan çözümleyici"), ("subblk.memo_format", "SUBBLK.DBT memo (db3 / db4)"))
}


def parser_generations(catalog: dict | None = None) -> dict:
    """Parser başına doğrulanmış nesil kaydı + (katalog varsa) pakette GÖZLENEN DBF biçimi (sürüm baytı / encoding sayıları)."""
    out = {"schema": 1, "parsers": {k: dict(v, verified_generations=list(v["verified_generations"]))
                                      for k, v in sorted(PARSER_GENERATIONS.items())}}
    if catalog and catalog.get("entries"):
        ver: Counter = Counter()
        for r in catalog["entries"]:
            if r.get("version_byte"):
                ver[r["version_byte"]] += 1
        out["observed_dbf"] = {"version_bytes": dict(sorted(ver.items())), "encodings": dict(catalog.get("by_encoding", {}))}
    else:
        out["observed_dbf"] = {"note": "pakette yok"}
    return out
