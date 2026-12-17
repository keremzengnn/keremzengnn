"""
STEP 7 source container'ları: `s7asrcom/S7CNTREF.DBF` + `s7asrcom/<ID hex 8>/S7CONTAI.DBF` + `S7LINKS.DBF`.

Biçim üç gerçek projede (AS + library, 3 farklı backup) GÖZLENDİ; ad / değer docs'a yazılmadı (docs/cfc_findings.md).
  - S7CNTREF.DBF: container klasörleri: `ID` (= alt klasör adı, hex 8), `NAME` ('Sources' / 'Quellen'), `LASTID` (son verilen nesne
    no; silinmişleri de sayar, kaynak sayısına eşit DEĞİL), `PACKCNT` (anlamı bilinmiyor).
  - S7CONTAI.DBF: kaynaklar: `ID`, `TYPE` (1122309 = STL .AWL, 1122310 = SCL .SCL, 1122312 = SCL compile control .INP), `NAME`,
    `FILENAME` (= f'{ID:08x}.<uzantı>': kaynak dosyasının adı), `CRDATE1/CRDATE2`.
  - S7LINKS.DBF: `SOT SOI TUT TUI TOT TOI RID`; RID 80 = container -> kaynak, 81 = kaynak -> container (80 ve 81 sayıları kaynak
    sayısına eşit), 99 = container -> S7 program (TOT 1327361; gözlenen: TOI = container ID).
  - Tarih: container satırı CRDATE1 = gün, CRDATE2 = ms (1984-01-01'den); kaynak satırı = FILETIME (CRDATE1 işaretsiz düşük 32 bit,
    CRDATE2 yüksek 32 bit). Her ikisi de backup zamanıyla tutarlı çıktı.
Block <-> source eşlemesi bu DBF'lerde YOK (kaynak içeriği .AWL / .SCL dosyalarındadır; pakette alınmıyor).
"""
from __future__ import annotations

import datetime
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

try:
    from ..source import long_path as _long_path
except Exception:  # noqa: BLE001
    def _long_path(p):  # type: ignore[misc]
        return Path(p)

TYPE_STL, TYPE_SCL, TYPE_INP = 1122309, 1122310, 1122312
TYPE_NAMES = {TYPE_STL: "STL", TYPE_SCL: "SCL", TYPE_INP: "SCL compile control"}
_EXT = {TYPE_STL: ".AWL", TYPE_SCL: ".SCL", TYPE_INP: ".INP"}
REL_CONTAINS, REL_BACK, REL_PROGRAM = 80, 81, 99
_BASE_1984 = datetime.datetime(1984, 1, 1)
_FT_BASE = datetime.datetime(1601, 1, 1)


@dataclass
class SourceFile:
    obj_id: int
    type_code: int
    name: str
    filename: str
    created: str = ""              # ISO (FILETIME); okunamazsa ''

    @property
    def kind(self) -> str:
        return TYPE_NAMES.get(self.type_code, f"tip {self.type_code}")

    @property
    def extension(self) -> str:
        return Path(self.filename).suffix.upper()

    @property
    def header_text(self) -> str:
        """Kaynağın başlık bilgisi (yalnız DBF'ten; içerik okunmaz): 'PUMP_X (STL, .AWL, 2019-03-04)'."""
        parts = [self.kind] + ([self.extension] if self.extension else []) + ([self.created[:10]] if self.created else [])
        return f"{self.name or self.filename or self.obj_id} ({', '.join(parts)})"


@dataclass
class SourceContainer:
    container_id: int
    name: str = ""                 # 'Sources' / 'Quellen'
    last_id: int = 0
    program_id: int | None = None  # RID 99 hedefi (S7 program nesne no)
    created: str = ""
    sources: list[SourceFile] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def folder(self) -> str:
        return f"{self.container_id:08x}"

    def counts(self) -> dict[str, int]:
        return dict(Counter(s.kind for s in self.sources))

    def source_dates(self) -> tuple[str, str]:
        """(en eski, en yeni) kaynak oluşturma günü 'YYYY-MM-DD'; tarih okunamadıysa ('', '')."""
        ds = sorted(s.created[:10] for s in self.sources if s.created)
        return (ds[0], ds[-1]) if ds else ("", "")

    @property
    def header_text(self) -> str:
        """Container başlığı (yalnız DBF): 'Sources: 12 source (SCL 3 · STL 9), 2019-03-04 – 2021-06-01'."""
        kinds = " · ".join(f"{k} {n}" for k, n in sorted(self.counts().items()))
        old, new = self.source_dates()
        span = "" if not old else (f", {old}" if old == new else f", {old} – {new}")
        return f"{self.name or self.folder}: {len(self.sources)} source" + (f" ({kinds})" if kinds else "") + span


@dataclass
class SourceInventory:
    path: str = ""
    containers: list[SourceContainer] = field(default_factory=list)
    error: str = ""
    problems: list[str] = field(default_factory=list)

    @property
    def total_sources(self) -> int:
        return sum(len(c.sources) for c in self.containers)

    def counts(self) -> dict:
        k: Counter = Counter()
        for c in self.containers:
            k.update(c.counts())
        return {"containers": len(self.containers), "sources": self.total_sources, "by_kind": dict(k)}

    def newest_created(self) -> str:
        """Tüm container'lardaki en yeni kaynak günü 'YYYY-MM-DD' ('' = tarih yok)."""
        return max((c.source_dates()[1] for c in self.containers), default="")

    def block_folder_hint(self, container: SourceContainer, offline_ids) -> str | None:
        """Container ID'sine eşit `ombstx/offline/<ID>` klasörü varsa onu döndürür (ÇIKARIM: 3 projeden 2'sinde tam örtüştü)."""
        want = container.folder
        for i in offline_ids:
            if str(i).lower() == want:
                return want
        return None


def _filetime(lo, hi) -> str:
    try:
        v = ((int(hi) & 0xFFFFFFFF) << 32) | (int(lo) & 0xFFFFFFFF)
        if v == 0:
            return ""
        d = _FT_BASE + datetime.timedelta(microseconds=v // 10)
    except (TypeError, ValueError, OverflowError):
        return ""
    return d.strftime("%Y-%m-%d %H:%M:%S") if 1990 <= d.year <= 2100 else ""


def _day_ms(day, ms) -> str:
    try:
        d = _BASE_1984 + datetime.timedelta(days=int(day), milliseconds=int(ms))
    except (TypeError, ValueError, OverflowError):
        return ""
    return d.strftime("%Y-%m-%d %H:%M:%S") if 1990 <= d.year <= 2100 else ""


def _rows(path: Path) -> list[dict]:
    from .._vendor import dbfread
    t = dbfread.DBF(str(_long_path(path)), encoding="latin1", char_decode_errors="ignore", ignore_missing_memofile=True)
    return [dict(r) for r in t]


def parse_sources(project_dir) -> SourceInventory:
    """`<proje>/s7asrcom` klasörünü okur. Yoksa boş envanter (hata değil); bozuk dosya `problems`'e yazılır, çökmez."""
    root = Path(project_dir) / "s7asrcom"
    inv = SourceInventory(path=str(root))
    ref = root / "S7CNTREF.DBF"
    if not ref.exists():
        return inv
    try:
        crow = _rows(ref)
    except Exception as ex:  # noqa: BLE001
        inv.error = f"S7CNTREF.DBF okunamadı ({type(ex).__name__})"
        return inv
    for r in sorted(crow, key=lambda x: int(x.get("ID") or 0)):
        try:
            cid = int(r.get("ID"))
        except (TypeError, ValueError):
            inv.problems.append("S7CNTREF satırında ID okunamadı")
            continue
        c = SourceContainer(container_id=cid, name=str(r.get("NAME") or "").strip(),
                            last_id=int(r.get("LASTID") or 0), created=_day_ms(r.get("CRDATE1"), r.get("CRDATE2")))
        inv.containers.append(c)
        d = root / f"{cid:08x}"
        contai, links = d / "S7CONTAI.DBF", d / "S7LINKS.DBF"
        if not contai.exists():
            continue                                   # klasör pakette yok / hiç oluşmamış: kaynak sayısı bilinmiyor
        try:
            rows = _rows(contai)
        except Exception as ex:  # noqa: BLE001
            c.problems.append(f"S7CONTAI.DBF okunamadı ({type(ex).__name__})")
            continue
        for s in rows:
            try:
                sid, ty = int(s.get("ID")), int(s.get("TYPE"))
            except (TypeError, ValueError):
                c.problems.append("S7CONTAI satırı okunamadı")
                continue
            fn = str(s.get("FILENAME") or "").strip()
            sf = SourceFile(sid, ty, str(s.get("NAME") or "").strip(), fn, _filetime(s.get("CRDATE1"), s.get("CRDATE2")))
            if fn and ty in _EXT and fn.lower() != f"{sid:08x}{_EXT[ty].lower()}":
                c.problems.append("FILENAME ID / tip ile örtüşmüyor")
            c.sources.append(sf)
        if links.exists():
            try:
                lr = _rows(links)
            except Exception as ex:  # noqa: BLE001
                c.problems.append(f"S7LINKS.DBF okunamadı ({type(ex).__name__})")
                lr = []
            n80 = sum(1 for x in lr if x.get("RID") == REL_CONTAINS)
            n81 = sum(1 for x in lr if x.get("RID") == REL_BACK)
            if (n80 or n81 or c.sources) and not (n80 == n81 == len(c.sources)):
                c.problems.append(f"bağlantı sayısı kaynak sayısıyla örtüşmüyor (80: {n80}, 81: {n81}, kaynak: {len(c.sources)})")
            ids_linked = {int(x["TOI"]) for x in lr if x.get("RID") == REL_CONTAINS and x.get("TOI") is not None}
            if ids_linked and ids_linked != {s.obj_id for s in c.sources}:
                c.problems.append("bağlantılı kaynak ID'leri S7CONTAI ile örtüşmüyor")
            prog = [int(x["TOI"]) for x in lr if x.get("RID") == REL_PROGRAM and x.get("TOI") is not None]
            c.program_id = prog[0] if prog else None
    return inv
