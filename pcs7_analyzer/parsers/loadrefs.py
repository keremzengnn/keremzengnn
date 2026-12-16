"""
CFC / SFC compile log'larından chart listesi: `ES_LOC/<n>/GEN/LOADREFS.LOG` (+ hafif özet `LOADPROT.LOG`).

Biçim gerçek bir projenin log'larından GÖZLENDİ (ad / değer docs'a yazılmadı, bkz. docs/loadrefs_findings.md);
anlamı kesin olmayan alanlar ham (`raw`, `rest`, `middle`) bırakılır, çıkarımlar ÇIKARIM (confidence low) sayılır.

LOADREFS.LOG (düz metin, latin1, CRLF; UTF-16 olasılığı da karşılanır):
  - Bölüm başlığı:  ' ***** LoadRefs of <A\\B\\C\\D\\Charts> on MM/DD/YY HH:MM:SS'
    (her load / compile için dosyaya EKLENEN bir bölüm; aynı log'da birden çok anlık görüntü (snapshot) olur).
  - Referans satırı: '<kaynak> -> <orta> -> <hedef>' (2 ok) veya '<kaynak> -> <orta1> -> <orta2> -> <hedef>' (3 ok).
        uç noktası:  '<ad>[(n)] [<TİP><no>] (<dil/durum>)'   örn. FC / FB / DB / OB; '[FB..].pin {n}' pin referansı olabilir.
  - Chart adı, kaynağın FC adından (sondaki '(n)' atılır) ve hedef DB adının '.' öncesinden (CFC instance DB sembolü
    'chart.block' kalıbı) türetilir. '@' ile başlayanlar sistem chart'ı (ayrı sayılır).

Hiyerarşi (Plant Hierarchy) yolu LOG'da YOK: başlıktaki yol <proje\\station\\CPU\\S7 program\\Charts> (donanım / proje yolu),
chart adlarının içinde '\\' / '/' yok. Yani chart başına PH klasörü çıkmaz.

LOADPROT.LOG: ' ***** Protocol Of Loading <yol> on <tarih>' bölümleri + '[hh:mm:ss.d AM|PM] <mesaj>' satırları.
"""
from __future__ import annotations

import codecs
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

try:  # Windows uzun path; paket dışında da çalışabilsin
    from ..source import long_path as _long_path
except Exception:  # noqa: BLE001
    def _long_path(p):  # type: ignore[misc]
        return Path(p)

MAX_BYTES = 16 * 1024 * 1024
_CHUNK = 1024 * 1024


# --------------------------------------------------------------------------- akışlı satır okuma
def _detect_encoding(head: bytes) -> str:
    if head[:2] == b"\xff\xfe":
        return "utf-16"
    if head[:2] == b"\xfe\xff":
        return "utf-16"
    if len(head) >= 4 and head[1:2] == b"\x00" and head[3:4] == b"\x00":
        return "utf-16-le"
    if len(head) >= 4 and head[0:1] == b"\x00" and head[2:3] == b"\x00":
        return "utf-16-be"
    return "latin1"


def _read_lines(path: Path, max_bytes: int = MAX_BYTES):
    """(satır listesi üreteci, bilgi sözlüğü). Dosya akışla (1 MB parça) okunur, `max_bytes` üstü kesilir."""
    info = {"encoding": "latin1", "bytes": 0, "truncated": False, "size": 0}

    def gen():
        with open(_long_path(Path(path)), "rb") as f:
            head = f.read(4)
            f.seek(0)
            enc = _detect_encoding(head)
            info["encoding"] = enc
            dec = codecs.getincrementaldecoder(enc)(errors="replace")
            buf = ""
            total = 0
            while True:
                chunk = f.read(min(_CHUNK, max_bytes - total) if max_bytes > total else 0)
                if not chunk:
                    if total >= max_bytes:
                        # sınıra ulaşıldı; dosyada daha fazla var mı
                        if f.read(1):
                            info["truncated"] = True
                    break
                total += len(chunk)
                buf += dec.decode(chunk)
                parts = buf.splitlines(keepends=True)
                if parts and not parts[-1].endswith(("\n", "\r")):
                    buf = parts.pop()
                else:
                    buf = ""
                for p in parts:
                    yield p.rstrip("\r\n")
            buf += dec.decode(b"", final=True)
            info["bytes"] = total
            if buf and not info["truncated"]:
                for p in buf.splitlines():
                    yield p

    return gen(), info


def _parse_date(s: str) -> str:
    """'MM/DD/YY HH:MM:SS' (ABD sırası gözlendi) -> ISO; ilk alan > 12 ise GG/AA. Olmazsa ''. ÇIKARIM."""
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\s+(\d{1,2}):(\d{2}):(\d{2})", s or "")
    if not m:
        return ""
    a, b, y, hh, mi, ss = (int(x) for x in m.groups())
    if m.group(3) and len(m.group(3)) <= 2:
        y += 2000
    mo, d = (a, b) if a <= 12 else (b, a)
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return ""
    return f"{y:04d}-{mo:02d}-{d:02d} {hh:02d}:{mi:02d}:{ss:02d}"


_HDR = re.compile(r"\*{5}\s*(?P<what>.*?)\s*<(?P<path>[^>]*)>\s*(?:on\s+(?P<date>.*?))?\s*$", re.I)


def _header(line: str) -> tuple[str, list[str], str] | None:
    """' ***** ... <yol> on <tarih>' -> (başlık metni, yol parçaları, tarih ham). Başlık değilse None."""
    s = line.strip()
    if not s.startswith("*****"):
        return None
    m = _HDR.search(s)
    if not m:
        return s, [], ""
    path = m.group("path")
    parts = [p for p in re.split(r"\\", path) if p != ""]
    return m.group("what"), parts, (m.group("date") or "").strip()


# --------------------------------------------------------------------------- LOADREFS
_EP = re.compile(
    r"^(?P<name>.*?)\s*(?:\[(?P<kind>[A-Za-z]+)(?P<num>\d+)\](?P<rest>[^()]*?))?\s*(?:\((?P<tag>[^()]*)\))?\s*$"
)
_GROUP_SUFFIX = re.compile(r"\((\d+)\)$")


@dataclass
class Endpoint:
    raw: str
    name: str = ""
    kind: str = ""            # FC / FB / DB / OB ... ('[TİP no]' yoksa boş)
    number: int | None = None
    rest: str = ""            # '[..]' sonrası ham (pin, {n}, ...)
    tag: str = ""             # son parantez (gözlenen: 'LD ' / 'CHG' / 'CLM' / 'NEW' ...; anlamı belirsiz)


def parse_endpoint(text: str) -> Endpoint:
    raw = text.strip()
    m = _EP.match(raw)
    if not m:
        return Endpoint(raw=raw, name=raw)
    return Endpoint(
        raw=raw,
        name=(m.group("name") or "").strip(),
        kind=(m.group("kind") or "").upper(),
        number=int(m.group("num")) if m.group("num") else None,
        rest=(m.group("rest") or "").strip(),
        tag=(m.group("tag") or "").strip(),
    )


@dataclass
class Ref:
    source: Endpoint
    target: Endpoint
    middle: list[str] = field(default_factory=list)  # ham (anlamı belirsiz)


def parse_ref_line(line: str) -> Ref | None:
    if " -> " not in line:
        return None
    parts = [p.strip() for p in line.split(" -> ")]
    if len(parts) < 3:
        return None
    return Ref(parse_endpoint(parts[0]), parse_endpoint(parts[-1]), parts[1:-1])


def chart_of_source(ep: Endpoint) -> str:
    """FC kaynak adından chart adı: sondaki '(n)' (grup numarası olabilir, ÇIKARIM) atılır."""
    if ep.kind != "FC" or not ep.name:
        return ""
    return _GROUP_SUFFIX.sub("", ep.name).strip()


def chart_of_target(ep: Endpoint) -> tuple[str, str]:
    """DB hedef adı 'chart.block' -> (chart, instance adı) (ÇIKARIM: CFC instance DB sembolü); yoksa ('', '')."""
    if ep.kind == "DB" and "." in ep.name:
        chart = ep.name.split(".", 1)[0].strip()
        if chart:
            return chart, ep.name
    return "", ""


@dataclass
class ChartInfo:
    name: str
    system: bool                                   # '@' ile başlar
    source_lines: int = 0                          # kaynak olarak geçtiği satır (FC)
    instance_refs: int = 0                         # hedef DB 'chart.block' satırları
    instances: set[str] = field(default_factory=set)       # distinct 'chart.block' DB adı
    instance_dbs: dict[str, int] = field(default_factory=dict)   # 'chart.block' -> DB numarası (hedef '[DBn]')
    fc_numbers: set[int] = field(default_factory=set)
    target_kinds: Counter = field(default_factory=Counter)  # FC -> DB, FB, ... (kaynak olduğu satırlar)

    @property
    def refs(self) -> int:
        return self.source_lines + self.instance_refs


@dataclass
class Section:
    heading: str = ""
    path_parts: list[str] = field(default_factory=list)   # <proje\...\Charts> parçaları
    date_raw: str = ""
    date_iso: str = ""
    lines: int = 0
    refs: int = 0
    pin_refs: int = 0                                      # 3 ok'lu (pin / bağlantı) satırlar
    ref_types: Counter = field(default_factory=Counter)    # 'FC->DB' ...
    tags: Counter = field(default_factory=Counter)         # kaynak uç 'tag' dağılımı (ham)
    charts: dict[str, ChartInfo] = field(default_factory=dict)

    @property
    def user_charts(self) -> list[ChartInfo]:
        return [c for c in self.charts.values() if not c.system]

    @property
    def system_charts(self) -> list[ChartInfo]:
        return [c for c in self.charts.values() if c.system]


@dataclass
class LoadRefs:
    path: str = ""
    encoding: str = ""
    bytes_read: int = 0
    truncated: bool = False
    error: str = ""
    sections: list[Section] = field(default_factory=list)
    other_lines: int = 0                                   # tanınmayan (ref / başlık olmayan, boş olmayan) satır
    confidence: str = "low"                                # chart anlamı ÇIKARIM

    @property
    def latest(self) -> Section | None:
        """En son bölüm (log'a eklenir -> dosyadaki son); tarih ayrıştırılabiliyorsa en geç tarihli."""
        if not self.sections:
            return None
        dated = [s for s in self.sections if s.date_iso]
        if len(dated) == len(self.sections):
            return max(self.sections, key=lambda s: s.date_iso)
        return self.sections[-1]

    @property
    def charts(self) -> dict[str, ChartInfo]:
        s = self.latest
        return s.charts if s else {}

    @property
    def user_chart_count(self) -> int:
        s = self.latest
        return len(s.user_charts) if s else 0

    @property
    def system_chart_count(self) -> int:
        s = self.latest
        return len(s.system_charts) if s else 0

    @property
    def user_instance_count(self) -> int:
        s = self.latest
        return sum(len(c.instances) for c in s.user_charts) if s else 0

    @property
    def total_refs(self) -> int:
        s = self.latest
        return s.refs if s else 0


def parse_loadrefs(path, max_bytes: int = MAX_BYTES) -> LoadRefs:
    """LOADREFS.LOG'u akışla oku; bozuk satır / okunamayan dosya çökmez (`error` / `other_lines`)."""
    p = Path(path)
    res = LoadRefs(path=str(p))
    try:
        it, info = _read_lines(p, max_bytes)
        cur: Section | None = None
        for line in it:
            try:
                if not line.strip():
                    continue
                h = _header(line)
                if h is not None:
                    cur = Section(heading=h[0], path_parts=h[1], date_raw=h[2], date_iso=_parse_date(h[2]))
                    res.sections.append(cur)
                    continue
                ref = parse_ref_line(line)
                if ref is None:
                    res.other_lines += 1
                    continue
                if cur is None:  # başlıksız dosya: tek varsayılan bölüm
                    cur = Section()
                    res.sections.append(cur)
                _add_ref(cur, line, ref)
            except Exception:  # noqa: BLE001 - tek satır tüm analizi düşürmez
                res.other_lines += 1
        res.encoding = info["encoding"]
        res.bytes_read = info["bytes"]
        res.truncated = info["truncated"]
    except OSError as ex:
        res.error = f"okunamadı ({type(ex).__name__})"
    return res


def _add_ref(sec: Section, line: str, ref: Ref) -> None:
    sec.lines += 1
    sec.refs += 1
    if len(ref.middle) >= 2:
        sec.pin_refs += 1
    sk, tk = ref.source.kind or "?", ref.target.kind or "?"
    sec.ref_types[f"{sk}->{tk}"] += 1
    if ref.source.tag:
        sec.tags[ref.source.tag] += 1

    name = chart_of_source(ref.source)
    if name:
        c = sec.charts.get(name)
        if c is None:
            c = sec.charts[name] = ChartInfo(name=name, system=name.startswith("@"))
        c.source_lines += 1
        c.target_kinds[tk] += 1
        if ref.source.number is not None:
            c.fc_numbers.add(ref.source.number)

    tname, inst = chart_of_target(ref.target)
    if tname:
        c = sec.charts.get(tname)
        if c is None:
            c = sec.charts[tname] = ChartInfo(name=tname, system=tname.startswith("@"))
        c.instance_refs += 1
        c.instances.add(inst)
        if ref.target.number is not None:
            c.instance_dbs[inst] = ref.target.number


def chart_summary(lr: LoadRefs) -> dict:
    """Düz özet (rapor.json / probe için): sayılar; chart adı yok."""
    s = lr.latest
    return {
        "sections": len(lr.sections),
        "user_charts": lr.user_chart_count,
        "system_charts": lr.system_chart_count,
        "user_instances": lr.user_instance_count,
        "refs": lr.total_refs,
        "latest_date": s.date_iso if s else "",
        "truncated": lr.truncated,
        "encoding": lr.encoding,
        "confidence": lr.confidence,
    }


# --------------------------------------------------------------------------- LOADPROT
_PROT_LINE = re.compile(r"^\[(?P<time>\d{1,2}:\d{2}:\d{2}\.\d+)\s*(?P<ampm>[AaPp][Mm])?\]\s*(?P<msg>.*)$")
_STATUS = re.compile(r"\(([^()]*)\)\s*$")
_ERR_WORDS = re.compile(r"\b(error|fehler|failed|abort(?:ed)?|fatal)\b", re.I)
_WARN_WORDS = re.compile(r"\b(warning|warnung)\b", re.I)


@dataclass
class ProtSection:
    heading: str = ""
    path_parts: list[str] = field(default_factory=list)
    date_raw: str = ""
    date_iso: str = ""
    entries: int = 0
    errors: int = 0                                        # bu bölümdeki error / fehler / failed / abort / fatal satırları
    warnings: int = 0


@dataclass
class LoadProt:
    path: str = ""
    encoding: str = ""
    bytes_read: int = 0
    truncated: bool = False
    error: str = ""
    sections: list[ProtSection] = field(default_factory=list)
    entries: int = 0                                       # '[hh:mm:ss.d AM] ...' satırları
    errors: int = 0                                        # error / fehler / failed / abort / fatal geçen satır
    warnings: int = 0                                      # warning / warnung geçen satır
    status_counts: Counter = field(default_factory=Counter)  # satır sonundaki '(DURUM)' (ham; anlamı belirsiz)
    other_lines: int = 0

    @property
    def first_date(self) -> str:
        d = [s.date_iso for s in self.sections if s.date_iso]
        return min(d) if d else ""

    @property
    def last_date(self) -> str:
        d = [s.date_iso for s in self.sections if s.date_iso]
        return max(d) if d else ""


def _status_key(msg: str) -> str:
    m = _STATUS.search(msg)
    if not m:
        return ""
    s = m.group(1).strip()
    if not s:
        return ""
    # sayı / zaman içeren (ör. 'ONLINE TS SET (tarih)') ya da uzun serbest metin -> ilk sözcük
    if len(s) > 24 or re.search(r"\d{1,4}[:/.]\d", s):
        pre = " ".join(msg[: m.start()].split()[:3])   # parantez öncesi etiket (ör. 'ONLINE TS SET')
        s = pre or s.split()[0]
    return s.upper()


def parse_loadprot(path, max_bytes: int = MAX_BYTES) -> LoadProt:
    """LOADPROT.LOG hafif özeti: bölüm sayısı + tarih aralığı, satır sayısı, hata / uyarı anahtar sözcük sayısı, durum dağılımı."""
    p = Path(path)
    res = LoadProt(path=str(p))
    try:
        it, info = _read_lines(p, max_bytes)
        cur: ProtSection | None = None
        for line in it:
            try:
                if not line.strip():
                    continue
                h = _header(line)
                if h is not None:
                    cur = ProtSection(heading=h[0], path_parts=h[1], date_raw=h[2], date_iso=_parse_date(h[2]))
                    res.sections.append(cur)
                    continue
                m = _PROT_LINE.match(line.strip())
                if not m:
                    res.other_lines += 1
                    continue
                res.entries += 1
                if cur is not None:
                    cur.entries += 1
                msg = m.group("msg")
                if _ERR_WORDS.search(msg):
                    res.errors += 1
                    if cur is not None:
                        cur.errors += 1
                if _WARN_WORDS.search(msg):
                    res.warnings += 1
                    if cur is not None:
                        cur.warnings += 1
                k = _status_key(msg)
                if k:
                    res.status_counts[k] += 1
            except Exception:  # noqa: BLE001
                res.other_lines += 1
        res.encoding = info["encoding"]
        res.bytes_read = info["bytes"]
        res.truncated = info["truncated"]
    except OSError as ex:
        res.error = f"okunamadı ({type(ex).__name__})"
    return res
