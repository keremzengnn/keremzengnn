"""WinCC proje klasörü (wincproj/<OS>/...) listeleme ve karşılaştırma."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

OS_IGNORE_EXT = (".ldf", ".mdf", ".log", ".sav", ".lck", ".dum", ".err", ".rpl",
                 ".tmp", ".lock", ".mcp", ".dcf", ".sto", ".pin", ".liccount")


def list_os_project(root: Path) -> dict[str, tuple[int, float]]:
    """{relatif_path_lower: (size, mtime)}; computer-name alt klasörleri (…\\PAS) hariç."""
    root = Path(root)
    out = {}
    for p in root.rglob("*"):
        if p.is_file():
            rel = p.relative_to(root).as_posix().lower()
            if rel.endswith(OS_IGNORE_EXT):
                continue
            st = p.stat()
            out[rel] = (st.st_size, st.st_mtime)
    return out


_TS_FORMATS = ("%m/%d/%Y %I:%M:%S %p", "%d.%m.%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S",
               "%m/%d/%Y %H:%M:%S", "%d.%m.%Y %H:%M")


def parse_timestamp(ts: str) -> float | None:
    """PowerShell LastWriteTime (en-US, tr-TR, de-DE, ISO). Tanınmazsa None (çağıran uyarı üretir)."""
    ts = ts.strip()
    for fmt in _TS_FORMATS:
        try:
            return datetime.strptime(ts, fmt).timestamp()
        except ValueError:
            continue
    return None


def list_os_project_from_csv(csv_path: Path, project: str, warnings: list | None = None) -> dict[str, tuple[int, float]]:
    """PowerShell 'Get-ChildItem -Recurse | Export-Csv' çıktısı (FullName,Length,LastWriteTime).
    Tarihi okunamayan satırlar mtime=0 alır ve `warnings` listesine sayısı yazılır (sessizce yutulmaz)."""
    raw = Path(csv_path).read_bytes().decode("utf-8-sig", "ignore")
    out = {}
    bad = []
    for r in csv.DictReader(io.StringIO(raw)):
        p = r["FullName"].split("wincproj\\", 1)[-1].split("\\")
        if p[0] != project:
            continue
        rel = "/".join(p[1:]).lower()
        if rel.endswith(OS_IGNORE_EXT):
            continue
        mtime = parse_timestamp(r["LastWriteTime"])
        if mtime is None:
            bad.append(r["LastWriteTime"])
            mtime = 0.0
        out[rel] = (int(r["Length"] or 0), mtime)
    if bad and warnings is not None:
        warnings.append(f"{csv_path}: {len(bad)} satırda tarih okunamadı (ör. '{bad[0]}'); bu dosyalar için "
                        "'hangisi daha yeni' karşılaştırması yapılamaz")
    return out


def compare_os(a: dict, b: dict) -> dict:
    """ES vs SRV veya client vs client. mtime karşılaştırması 'hangisi daha yeni' için."""
    def std(k: str) -> bool:             # '@' ile başlayan dosyalar WinCC / PCS 7 standart dosyası
        return k.rsplit("/", 1)[-1].startswith("@")
    only_a = sorted(k for k in set(a) - set(b) if not std(k))
    only_b = sorted(k for k in set(b) - set(a) if not std(k))
    diff = sorted(k for k in set(a) & set(b) if a[k][0] != b[k][0] and not std(k))
    return {
        "only_a": only_a,
        "only_b": only_b,
        "size_diff": diff,
        "newer_in_a": [k for k in diff if a[k][1] > b[k][1]],
        "newer_in_b": [k for k in diff if b[k][1] > a[k][1]],
    }


def is_custom_picture(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return rel.startswith("gracs/") and name.endswith(".pdl") and not name.startswith("@")


def normalize_os_rel(rel: str) -> str:
    """'<PCadı>/PAS/x.pas' -> '<pc>/pas/x.pas': bilgisayar adı klasörü karşılaştırmada ihmal edilir."""
    parts = rel.lower().split("/")
    if len(parts) >= 3 and parts[1] == "pas":
        parts[0] = "<pc>"
    return "/".join(parts)


def list_os_entries(entries, os_dir: str) -> dict[str, tuple[int, float]]:
    """Kaynak indeksinden (source.Entry listesi) OS projesi listesi; list_os_project ile aynı kurallar."""
    prefix = os_dir + "/" if os_dir else ""
    out = {}
    for e in entries:
        if not e.rel.startswith(prefix):
            continue
        rel = normalize_os_rel(e.rel[len(prefix):])
        if rel.endswith(OS_IGNORE_EXT):
            continue
        out[rel] = (e.size, e.mtime)
    return out


F_FACEPLATE_PREFIXES = ("@pg_swc_mos", "@pcs7typicals_s7f")
STANDARD_TYPICALS = ("@pcs7typicals.pdl", "@@pcs7typicals.pdl", "@template.pdl", "@templateaplver10.pdl",
                     "@pcs7typicalsaplver10.pdl", "@pcs7typicalsapl.pdl", "@templateapl.pdl",
                     "@pcs7typicalsapc.pdl", "@pcs7typicalsaplv8.pdl", "@templateaplv8.pdl")


def picture_kind(rel: str) -> str:
    """gracs/*.pdl sınıfı: custom / system / faceplate / f_faceplate / typicals / other.
    '@' ile başlayan hiçbir dosya custom (standart dışı) sayılmaz."""
    name = rel.rsplit("/", 1)[-1].lower()
    if not (rel.lower().startswith("gracs/") and rel.count("/") == 1 and name.endswith(".pdl")):
        return "other"
    if not name.startswith("@"):
        return "custom"
    if name.startswith("@@"):
        return "system"           # @@ConfigTypicals, @@MaintenanceTypicals … PCS 7 / WinCC sistem dosyaları
    if name.startswith(F_FACEPLATE_PREFIXES):
        return "f_faceplate"
    if "typicals" in name or name.startswith("@template"):
        return "typicals"
    return "faceplate"


# ---------------------------------------------------------------------------
# SFC görselleştirme (SfcRtBase) ve arşivler
# ---------------------------------------------------------------------------

# Boş SfcRtBase şablonu (hiç derlenmemiş): objects.dat 10.240 B + objects.idx 141.312 B
SFC_EMPTY_SIZES = {"objects.dat": 10240, "objects.idx": 141312}
_CHART_LINE = re.compile(r"^V\d+\.(?P<name>[^.]+)\.(?P<ts>\d{9,11})\.(?P<name2>[^.]*)\.\d+\.\d+\.(?P<comment>.*)\.\d+\s*$")


def parse_chartlst(text: str) -> list[tuple[str, int, str]]:
    """ChartLst: 'V701.<Chart>.<unix_ts>.<Chart>.0.0.<Yorum>.0' -> [(chart, ts, yorum)]."""
    out = []
    for line in text.splitlines():
        m = _CHART_LINE.match(line.strip())
        if m:
            out.append((m.group("name"), int(m.group("ts")), m.group("comment")))
    return out


def chart_group(name: str) -> str:
    """'TK01_OP1_FILL_CYCLE' -> 'TK01'; kısa önekler (GO, FO, MN) iki token: 'MN_SEL'."""
    toks = [t for t in name.split("_") if t]
    if not toks:
        return name
    if len(toks) > 1 and re.fullmatch(r"[A-Za-z]{1,3}", toks[0]):
        return f"{toks[0]}_{toks[1]}"
    return toks[0]


def sfc_visualization(entries, os_dir: str, read_bytes=None) -> dict:
    """
    SfcRtBase kanıtı. {'present', 'filled', 'charts', 'groups', 'first', 'last', 'files': {ad: (boyut, mtime)}}.
    read_bytes(rel) -> bytes: ChartLst'i okumak için (verilmezse sadece boyutlar).
    """
    prefix = os_dir + "/" if os_dir else ""
    files = {}
    chartlst_rel = None
    for e in entries:
        if not e.rel.startswith(prefix):
            continue
        sub = e.rel[len(prefix):]
        parts = sub.split("/")
        if len(parts) >= 2 and parts[0].lower() == "sfcrtbase":
            files[parts[-1]] = (e.size, e.mtime)
            if parts[-1].lower() == "chartlst":
                chartlst_rel = e.rel
    res = {"present": bool(files), "filled": False, "charts": 0, "groups": Counter(), "first": 0, "last": 0,
           "files": files}
    if not files:
        return res
    charts = []
    if chartlst_rel and read_bytes:
        try:
            charts = parse_chartlst(read_bytes(chartlst_rel).decode("latin1", "replace"))
        except OSError:
            charts = []
    big = any(files.get(k, files.get(k.upper(), (0, 0)))[0] > v for k, v in SFC_EMPTY_SIZES.items())
    res["filled"] = bool(charts) or big
    res["charts"] = len(charts)
    res["groups"] = Counter(chart_group(c[0]) for c in charts)
    if charts:
        res["first"] = min(c[1] for c in charts)
        res["last"] = max(c[1] for c in charts)
    return res


def archive_files(entries, os_dir: str, os_name: str) -> dict:
    """
    Arşiv izleri: ArchiveManager/ içeriği, kökteki <proje>ALG_*/TLG_* segmentleri, <proje>Alg/Tlg.mdf,
    ana veritabanı <proje>.mdf/.ldf. {'segments': [(dosya, boyut, mtime)], 'alg_tlg': [...], 'archive_manager': [...],
    'main_mdf': (boyut, mtime) | None, 'main_ldf': ...}
    """
    prefix = os_dir + "/" if os_dir else ""
    n = os_name.lower()
    out = {"segments": [], "alg_tlg": [], "archive_manager": [], "main_mdf": None, "main_ldf": None}
    for e in entries:
        if not e.rel.startswith(prefix):
            continue
        sub = e.rel[len(prefix):]
        low = sub.lower()
        if low.startswith("archivemanager/"):
            out["archive_manager"].append((sub, e.size, e.mtime))
            continue
        if "/" in sub:
            continue
        if low in (f"{n}.mdf",):
            out["main_mdf"] = (e.size, e.mtime)
        elif low in (f"{n}.ldf", f"{n}_log.ldf"):
            out["main_ldf"] = (e.size, e.mtime)
        elif low in (f"{n}alg.mdf", f"{n}tlg.mdf", f"{n}alg.ldf", f"{n}tlg.ldf"):
            out["alg_tlg"].append((sub, e.size, e.mtime))
        elif re.match(rf"{re.escape(n)}_?(alg|tlg)_.*\.(mdf|ldf)$", low):
            out["segments"].append((sub, e.size, e.mtime))
    return out


_AM_SEG = re.compile(r"^(?P<head>.+)_(?:ALG|TLG(?:_[FS])?)_(?P<a>\d{12})_(?P<b>\d{12})\.mdf$", re.I)
_AM_GROUP_ORDER = ("alarmlogging", "taglogging", "taglogging fast", "taglogging slow")


def _am_stamp(s: str) -> datetime | None:
    try:
        return datetime.strptime(s, "%Y%m%d%H%M")
    except ValueError:
        return None


def archive_manager_summary(items, os_name: str = "") -> dict:
    """
    ArchiveManager/<grup>/*.mdf (+ .ldf) dosya listesi -> özet. items: `archive_files()['archive_manager']`
    ([(ArchiveManager/AlarmLogging/ES01_OS_ALG_<başlangıç>_<bitiş>.mdf, boyut, mtime)]). Dosya İÇERİĞİ okunmaz; segment =
    .mdf dosyası (.ldf eşi ayrı sayılmaz, boyutu `log_size`). Ad kalıbı: <runtime PC>_<OS>_(ALG|TLG_F|TLG_S)_<yyyymmddHHMM>_<yyyymmddHHMM>.
    {'groups': {grup adı: {segments, size, log_size, first, last}}, 'pcs': [..], 'segments', 'size', 'first', 'last'}; boşsa {}.
    """
    groups: dict[str, dict] = {}
    pcs: set[str] = set()
    for rel, size, _mt in items or ():
        parts = str(rel).replace("\\", "/").split("/")
        if len(parts) < 3:
            continue
        low = parts[-1].lower()
        if not low.endswith((".mdf", ".ldf")):
            continue
        g = groups.setdefault(parts[1], {"segments": 0, "size": 0, "log_size": 0, "first": None, "last": None})
        if low.endswith(".ldf"):
            g["log_size"] += int(size or 0)
            continue
        g["segments"] += 1
        g["size"] += int(size or 0)
        m = _AM_SEG.match(parts[-1])
        if not m:
            continue
        a, b = _am_stamp(m.group("a")), _am_stamp(m.group("b"))
        for t in (a, b):
            if t is None:
                continue
            g["first"] = t if g["first"] is None else min(g["first"], t)
            g["last"] = t if g["last"] is None else max(g["last"], t)
        head = m.group("head")
        if os_name and head.lower().endswith("_" + os_name.lower()):
            head = head[: -len(os_name) - 1]
        elif "_" in head:
            head = head.split("_", 1)[0]
        pcs.add(head)
    groups = {k: v for k, v in groups.items() if v["segments"]}
    if not groups:
        return {}
    firsts = [g["first"] for g in groups.values() if g["first"]]
    lasts = [g["last"] for g in groups.values() if g["last"]]
    order = {n: i for i, n in enumerate(_AM_GROUP_ORDER)}
    return {"groups": dict(sorted(groups.items(), key=lambda kv: (order.get(kv[0].lower(), 99), kv[0].lower()))),
            "pcs": sorted(pcs), "segments": sum(g["segments"] for g in groups.values()),
            "size": sum(g["size"] for g in groups.values()),
            "first": min(firsts) if firsts else None, "last": max(lasts) if lasts else None}


# ---------------------------------------------------------------------------
# TRANSFER.LOG başlığı: Compile OS wizard seçenekleri (area → OS ataması, SFC Visualization, Archive tags)
# ---------------------------------------------------------------------------
_TL_HEAD = re.compile(r"^(Compilation mode|Scope of compilation|Date of compilation|S7 project name)\s*:\s*(.+?)\s*$", re.I)
_TL_OPT = re.compile(r"^(?P<label>\S.*?)\s{2,}(?P<val>Yes|No)\b\s*(?P<rest>.*)$")
_TL_AREA = re.compile(r"^(?P<area>\S+)\s+(?P<os>\S+)\s+(?P<act>Yes|No)\s*$")
_TL_CYCLE = re.compile(r"(\d+)\s*(second|sec|minute|min|hour|h|s)\w*", re.I)


def transferlog_options(text: str) -> dict:
    """
    WinCC `TRANSFER.LOG` başlığı (AS-OS Engineering 'Compilation log': Options / OS area assignments) -> sözlük; tanınan
    başlık yoksa {}. Anahtarlar: compilation_mode, scope, date (ham metin), options {etiket: bool}, sfc_visualization,
    archive_tags (bool | None), archive_min_cycle ('5 seconds' ham), areas [(area, os, activated)]. İngilizce log başlığı.
    """
    out: dict = {}
    options: dict[str, bool] = {}
    areas: list[tuple[str, str, bool]] = []
    mode = ""
    lines = (text or "").replace("\x00", "").splitlines()
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        if mode == "options":
            if line.startswith("WinCC project paths") or line.startswith("OS area assignments"):
                mode = ""
            else:
                m = _TL_OPT.match(line.strip())
                if m:
                    options[m.group("label").strip()] = m.group("val").lower() == "yes"
                    low = m.group("label").strip().lower()
                    if low == "archive tags":
                        out["archive_tags"] = m.group("val").lower() == "yes"
                        cm = _TL_CYCLE.search(m.group("rest") or "")
                        if cm:
                            out["archive_min_cycle"] = cm.group(0)
                    elif low == "sfc visualization":
                        out["sfc_visualization"] = m.group("val").lower() == "yes"
                continue
        if mode == "areas":
            s = line.strip()
            if not s or s.startswith("Area ") or set(s) == {"-"}:
                continue
            m = _TL_AREA.match(s)
            if m:
                areas.append((m.group("area"), m.group("os"), m.group("act").lower() == "yes"))
                continue
            mode = ""
        if line.strip() == "Options" and i + 1 < len(lines) and set(lines[i + 1].strip()) == {"-"}:
            mode = "options"
            continue
        if line.strip() == "OS area assignments" and i + 1 < len(lines) and set(lines[i + 1].strip()) == {"-"}:
            mode = "areas"
            continue
        m = _TL_HEAD.match(line.strip())
        if m:
            key = {"compilation mode": "compilation_mode", "scope of compilation": "scope",
                   "date of compilation": "date", "s7 project name": "s7_project"}[m.group(1).lower()]
            out.setdefault(key, m.group(2))
    if not options and "compilation_mode" not in out:
        return {}
    out["options"] = options
    out["areas"] = areas
    return out


# ---------------------------------------------------------------------------
# Opsiyon tespiti (dosya / klasör imzası; sadece açıkça adlandırılan imzalar, zayıf kanıt eklenmez)
# ---------------------------------------------------------------------------

@dataclass
class OsOption:
    name: str           # Web Navigator / DataMonitor / User Archive / Reports / Lifebeat / Horn
    count: int          # kanıt dosya sayısı (Reports: layout + PRT_ dosyaları)
    evidence: str       # ilk kanıt yolu (OS projesine göre göreli)

    @property
    def label(self) -> str:
        return f"{self.name} ({self.count})" if self.name == "Reports" else self.name


def _norm(s: str) -> str:
    return re.sub(r"[\s_\-]", "", s.lower())


def detect_options(entries, os_dir: str) -> list[OsOption]:
    """OS projesindeki opsiyon izleri. Kanıt: kök klasör adı (WebNavigator, DataMonitor, UserArchive, Horn), Reports için
    *.rpl / *.rp1 layout veya PRT_* dosyaları, Lifebeat için adında 'lifebeat' geçen klasör / dosya. Sıra sabit.
    Genel 'Web' klasörü zayıf kanıt olduğu için sayılmaz."""
    prefix = os_dir + "/" if os_dir else ""
    root_dirs = {"webnavigator": "Web Navigator", "datamonitor": "DataMonitor", "userarchive": "User Archive",
                 "userarchives": "User Archive", "horn": "Horn"}
    found: dict[str, list] = {}       # opsiyon -> [sayı, ilk kanıt]

    def hit(name: str, ev: str) -> None:
        found.setdefault(name, [0, ev])[0] += 1

    for e in entries:
        if not e.rel.startswith(prefix):
            continue
        sub = e.rel[len(prefix):]
        parts = sub.split("/")
        fname = parts[-1].lower()
        if len(parts) > 1 and _norm(parts[0]) in root_dirs:
            hit(root_dirs[_norm(parts[0])], parts[0] + "/")
        if len(parts) == 1 and fname.rsplit(".", 1)[0] == "horn":
            hit("Horn", parts[0])
        if fname.endswith((".rpl", ".rp1")) or fname.startswith("prt_"):
            hit("Reports", sub)
        if any("lifebeat" in p.lower() for p in parts):
            hit("Lifebeat", sub)
    order = ["Web Navigator", "DataMonitor", "User Archive", "Reports", "Lifebeat", "Horn"]
    return [OsOption(n, found[n][0], found[n][1]) for n in order if n in found]
