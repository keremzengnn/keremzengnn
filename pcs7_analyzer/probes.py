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


def _ext(name: str) -> str:
    e = Path(name).suffix.lower()
    return e if e else "(uzantısız)"


def wincc_probe(src) -> list[str]:
    """WinCC proje klasörü yapısı prob'u -> madde satırları. Kendi hatasını yakalar."""
    try:
        return _probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- wincc_probe: okunamadı ({type(ex).__name__})"]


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
_S7H_DIR = re.compile(r"^s7h[a-z0-9]{4,5}$", re.I)
_MLFB = re.compile(r"^[0-9][A-Z]{2}[0-9] ?[0-9A-Z]{3}-[0-9A-Z]{3}", re.I)
_FW = re.compile(r"^V?\d+\.\d+")
_IPV4 = re.compile(r"(?<!\d)\d{1,3}(\.\d{1,3}){3}(?!\d)")
_GSD = re.compile(r"\.gs[a-z]\b|^gsd", re.I)
_CPU_MLFB = re.compile(r"^6ES7 ?(41\d|31[2-9])-")
_NUM = re.compile(r"^-?\d+([.,]\d+)?$")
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
    t = dbfread.DBF(str(src.materialize(rel)), encoding="latin1", char_decode_errors="replace",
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
    """hOmSave7 DBF yapısı prob'u -> madde satırları. Kendi hatasını yakalar."""
    try:
        return _hw_probe(src)
    except Exception as ex:  # noqa: BLE001
        return [f"- hw_probe: okunamadı ({type(ex).__name__})"]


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
    out = ["- Not: alan anlamları gerçek veriden kanıtlı değil; NAME / STRINGVAL ham yazılmaz, ID'ler oran olarak."]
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
                continue
            fam = Counter(str(r.get(n)).strip()[:7] for r in rs if _hw_class(r.get(n)) == "MLFB")
            cpu = sum(1 for r in rs if _CPU_MLFB.match(str(r.get(n) or "").strip()))
            out.append(f"  - alan {n}: sınıf {_hist(cl)}; CPU regex eşleşmesi {cpu}; aile (ilk 7) ilk 15: {_hist(fam, 15)}")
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

    cpu_pos: Counter = Counter()
    n_cpu = 0
    for k, (_, hrows) in ho:
        if "HRELATI1.DBF" not in data[k]:
            continue
        cpu_ids = {_int(r.get("SOBJID")) for r in data[k]["HRELATI1.DBF"][1] if _int(r.get("RELID")) == 16}
        for r in hrows:
            if _int(r.get("ID")) in cpu_ids:
                n_cpu += 1
                cpu_pos[(_int(r.get("SUBSTATN")), _int(r.get("MODULN")))] += 1
    out.append(f"  - RELID=16 SOBJID CPU nesneleri (n={n_cpu}) (SUBSTATN, MODULN): " + _hist(cpu_pos))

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

    tu = [0, 0]
    for k in keys:
        if "HRELATI1.DBF" in data[k]:
            sids = station_ids.get(project_of(k), set())
            for r in data[k]["HRELATI1.DBF"][1]:
                v = _int(r.get("TUNITID"))
                if v is not None:
                    tu[1] += 1
                    tu[0] += v in sids
    out.append("  - HOBJECT1.ID içinde olma: " + "; ".join([
        join("HRELATI1.DBF", "SOBJID"), join("HRELATI1.DBF", "TOBJID"), join("HATTRIB1.DBF", "IDA"),
        join("HATTARY1.DBF", "IDY"), join("HATTRME1.DBF", "IDM")]) +
        f"; HRELATI1.TUNITID in s7hstatx station ID {_pct(*tu)}")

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
        idf = "ATTRIIDM" if fn.startswith("HATTRME") else "ATTRIIDY"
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
