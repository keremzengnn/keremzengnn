"""Plant Hierarchy (PH, 'Technologische Hierarchie') okuyucu: `<proje>/AMOBJS/AMDBase.db`.

Biçim (docs/ph_amdbase_findings.md; gerçek bir AS + OS + library veritabanında çözüldü, belgesiz):
- Dosya Watcom SQL / erken SQL Anywhere veritabanı ('WATCOM International Corp.' telif metni sayfa 0'da). Sayfa boyutu
  4096 (sayfa 0 ofset 8: u32 = sayfa boyutu - 20; ofset 0x1C: u32 = sayfa sayısı).
- Sayfa başlığı (20 bayt): ofset 6 u16 satır sayısı, 10 u32 önceki sayfa, 14 u32 sonraki sayfa, 18 u16 tablo id.
  Ofset 20'den itibaren u16 slot dizisi; satır başı = slot + 20. Satır: u16 uzunluk (kendisi dahil), ...
- Katalog: SYSTABLE (tablo id 1) satırı: u16 len, u8, u32 table_id, u32 count, u32 first_page, u32 last_page,
  u32 primary_root, u16 creator, len+ad, len+tip ('BASE' / 'VIEW').
- PH tabloları: `FHContTable` (hiyerarşi klasörleri) ve `FHContLinkTable` (klasör -> nesne bağlantıları).

FHContTable satırı (EMPİRİK; sütun kataloğu ile birebir eşlenmedi, iç tutarlılıkla doğrulanır):
  u16 len, u8 0, 4 bayt null-bitmap, sonra bitmap bayt 0 ve 1'in set bitleri BÜYÜKTEN KÜÇÜĞE: bit 7 = proje bağı
  (len + 16 bayt binary; yalnız kök klasörde), diğerleri u32: bit 5 = alt klasör sayısı, bit 3 = ebeveyn ObjId,
  bit 1 / bit 0 = bağlı nesne (chart) sayısı; sonra u32 ObjId, len + Name (≤ 24), bitmap bayt 2 bit 6 -> len + Creator_,
  bit 7 -> len + Comment_, sonra 0x08 + 8 bayt CreationDate (çapa).
FHContLinkTable satırı: u16 len (30) + 7 × u32: SourceObjType, SourceObjId, RelId, TargetObjType, TargetObjId,
  TargetUnitType, TargetUnitId. RelId 0x1101084 = klasöre atanmış nesne (chart / picture).

Ağaç ancak şu kontrollerin hepsi geçerse `tree_ok` (aksi halde yalnız düz ad listesi, güven düşük):
  kök olmayan her düğümün ebeveyni var, döngü yok, beyan edilen alt klasör sayısı = gerçek çocuk sayısı.
Beyan edilen nesne sayısı = bağlantı tablosu sayısı (`object_count_match`) ek teyittir (yalnız AS projesinde dolu).
Okuma sadece; ≤ 64 MB, mmap; bozuk dosyada istisna fırlatmaz (`error`).
"""
from __future__ import annotations

import mmap
from dataclasses import dataclass, field
from pathlib import Path

try:
    from ..source import long_path as _long_path
except Exception:  # pragma: no cover
    def _long_path(p):  # type: ignore[misc]
        return p

MAX_BYTES = 64 * 1024 * 1024
HDR = 20
REL_OBJECT = 0x1101084                    # klasör -> atanmış nesne
CONT_TYPE = 0x1101071                     # FHContTable nesne tipi (link kaynağı)
# Hedef nesne tipleri: ad ÇIKARIM (gözlenen sayılar / klasör adları ile tutarlı, Siemens dokümanı yok).
OBJECT_KINDS = {0x1101002: "chart", 0x1101003: "sfc", 0x1111002: "picture"}
_PAGE_SIZES = (4096, 2048, 1024, 8192)


@dataclass
class PhNode:
    obj_id: int
    name: str
    parent_id: int | None = None
    comment: str | None = None
    creator: str | None = None
    declared_children: int = 0
    declared_objects: int | None = None
    is_root: bool = False
    objects: list[tuple[int, int, int, int]] = field(default_factory=list)   # (tip, id, unit tip, unit id)
    level: int = 0

    def object_counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for t, *_ in self.objects:
            k = OBJECT_KINDS.get(t, f"tip {t:#x}")
            out[k] = out.get(k, 0) + 1
        return out


AUX_TABLES = ("BatchPcellTable", "RCobjProjTable")


@dataclass
class PlantHierarchy:
    path: str = ""
    size: int = 0
    engine: str = ""
    page_size: int = 0
    tables: dict[str, int] = field(default_factory=dict)
    aux_tables: dict[str, int] = field(default_factory=dict)    # DAHİLİ: {BatchPcellTable / RCobjProjTable: katalog satır sayısı}
    declared_rows: int | None = None          # SYSTABLE count (FHContTable)
    nodes: dict[int, PhNode] = field(default_factory=dict)
    links_total: int = 0
    unparsed_rows: int = 0
    tree_ok: bool = False
    object_count_match: bool | None = None
    problems: list[str] = field(default_factory=list)
    error: str = ""

    @property
    def roots(self) -> list[PhNode]:
        return sorted((n for n in self.nodes.values() if n.is_root), key=lambda n: n.obj_id)

    def children(self, obj_id: int) -> list[PhNode]:
        return sorted((n for n in self.nodes.values() if n.parent_id == obj_id), key=lambda n: n.obj_id)

    @property
    def depth(self) -> int:
        return max((n.level for n in self.nodes.values()), default=0) if self.tree_ok else 0

    @property
    def confidence(self) -> str:
        return "high" if self.tree_ok and self.object_count_match else "low"

    def path_of(self, obj_id: int) -> str:
        """'Kök\\Alt\\...' (yalnız tree_ok iken anlamlı)."""
        parts, seen, cur = [], set(), self.nodes.get(obj_id)
        while cur is not None and cur.obj_id not in seen:
            seen.add(cur.obj_id)
            parts.append(cur.name)
            cur = self.nodes.get(cur.parent_id) if cur.parent_id is not None else None
        return "\\".join(reversed(parts))

    def summary(self) -> dict:
        """Ad içermeyen özet (prob / log için)."""
        kinds: dict[str, int] = {}
        for n in self.nodes.values():
            for k, v in n.object_counts().items():
                kinds[k] = kinds.get(k, 0) + v
        lv: dict[int, int] = {}
        for n in self.nodes.values():
            lv[n.level] = lv.get(n.level, 0) + 1
        return {"nodes": len(self.nodes), "roots": len(self.roots), "depth": self.depth,
                "levels": dict(sorted(lv.items())) if self.tree_ok else {},
                "declared_rows": self.declared_rows, "unparsed_rows": self.unparsed_rows,
                "with_comment": sum(1 for n in self.nodes.values() if n.comment),
                "objects": kinds, "links_total": self.links_total, "tree_ok": self.tree_ok,
                "object_count_match": self.object_count_match, "confidence": self.confidence,
                "problems": list(self.problems), "error": self.error}


# --- sayfa / satır -----------------------------------------------------------------------------------------------

def _u16(b, o: int) -> int:
    return int.from_bytes(b[o:o + 2], "little")


def _u32(b, o: int) -> int:
    return int.from_bytes(b[o:o + 4], "little")


class _Db:
    def __init__(self, buf, page_size: int):
        self.buf = buf
        self.ps = page_size
        self.npages = len(buf) // page_size

    def page(self, p: int) -> bytes:
        return bytes(self.buf[p * self.ps:(p + 1) * self.ps])

    def rows_of_page(self, pg: bytes):
        n = _u16(pg, 6)
        for i in range(min(n, (self.ps - HDR) // 2)):
            off = _u16(pg, HDR + 2 * i) + HDR
            if off + 2 > self.ps:
                continue
            ln = _u16(pg, off)
            if 2 < ln <= self.ps - off:
                yield pg[off:off + ln]

    def chain(self, first: int, tid: int):
        """first_page'den 'sonraki' işaretçisiyle, tablo id'si tutan veri sayfaları (döngü / sınır korumalı)."""
        seen, p = set(), first
        while 0 < p < self.npages and p not in seen:
            seen.add(p)
            pg = self.page(p)
            if _u16(pg, 18) != tid:
                break
            yield pg
            p = _u32(pg, 14)

    def all_pages(self, tid: int):
        for p in range(1, self.npages):
            pg = self.page(p)
            if _u16(pg, 18) == tid:
                yield pg


def _detect(buf) -> tuple[str, int]:
    head = bytes(buf[:4096])
    engine = "watcom" if b"WATCOM" in head else ("sqlanywhere" if b"SQL Anywhere" in head or b"Sybase" in head else "")
    ps = _u32(head, 8) + HDR
    if ps not in _PAGE_SIZES:
        ps = next((c for c in _PAGE_SIZES if len(buf) % c == 0 and _u32(head, 0x1C) * c == len(buf)), 0)
    return engine, ps


def _catalog(db: _Db) -> dict[str, tuple[int, int, int]]:
    """Tablo adı -> (table_id, count, first_page). SYSTABLE sayfaları (tid 1) taranır."""
    out: dict[str, tuple[int, int, int]] = {}
    for pg in db.all_pages(1):
        for r in db.rows_of_page(pg):
            try:
                nl = r[25]
                name = r[26:26 + nl].decode("latin1")
                tl = r[26 + nl]
                ttype = r[27 + nl:27 + nl + tl]
            except IndexError:
                continue
            if ttype != b"BASE" or not name.isidentifier():
                continue
            out.setdefault(name, (_u32(r, 3), _u32(r, 7), _u32(r, 11)))
    return out


def _decode_cont_row(r: bytes):
    """FHContTable satırı -> (vals, obj_id, name, creator, comment) veya None."""
    if len(r) < 16 or r[2] != 0:
        return None
    bm = r[3:7]
    k = 7
    vals: dict[int, object] = {}
    for byte in (0, 1):
        for bit in range(7, -1, -1):
            if not bm[byte] >> bit & 1:
                continue
            b = byte * 8 + bit
            if b == 7:
                ln = r[k]
                vals[b] = r[k + 1:k + 1 + ln]
                k += 1 + ln
            else:
                vals[b] = _u32(r, k)
                k += 4
    obj_id = _u32(r, k)
    k += 4
    ln = r[k]
    name_b = r[k + 1:k + 1 + ln]
    k += 1 + ln
    if not (1 <= ln <= 24) or len(name_b) != ln or any(c < 0x20 for c in name_b):
        return None
    texts = []
    for bit in (6, 7):
        if bm[2] >> bit & 1:
            ln = r[k]
            texts.append(r[k + 1:k + 1 + ln].decode("latin1", "replace"))
            k += 1 + ln
        else:
            texts.append(None)
    if k >= len(r) or r[k] != 0x08:                       # CreationDate çapası
        return None
    return vals, obj_id, name_b.decode("latin1", "replace"), texts[0], texts[1]


def _build(db: _Db, ph: PlantHierarchy) -> None:
    cat = _catalog(db)
    ph.tables = {k: v[0] for k, v in cat.items() if not k.startswith("SYS")}
    # DAHİLİ not: BATCH / Route Control ile ilişkili tablolar (katalog satır sayısı). Kullanıcı çıktısında BATCH / RC kanıtı SAYILMAZ.
    ph.aux_tables = {k: cat[k][1] for k in AUX_TABLES if k in cat}
    if "FHContTable" not in cat:
        ph.problems.append("FHContTable yok (PH tablosu bulunamadı)")
        return
    tid, count, first = cat["FHContTable"]
    ph.declared_rows = count
    pages = list(db.chain(first, tid)) or list(db.all_pages(tid))
    for pg in pages:
        for r in db.rows_of_page(pg):
            if len(r) >= 3 and r[2] != 0:            # sayfa içi yardımcı kayıt / uzun alan parçası
                continue
            try:
                d = _decode_cont_row(r)
            except IndexError:
                d = None
            if d is None:
                ph.unparsed_rows += 1
                continue
            vals, oid, name, creator, comment = d
            if oid in ph.nodes:
                ph.problems.append(f"tekrarlı ObjId {oid}")
                continue
            dobj = None
            if 0 in vals or 1 in vals:
                dobj = int(vals.get(0, 0)) + int(vals.get(1, 0))
            ph.nodes[oid] = PhNode(obj_id=oid, name=name, parent_id=vals.get(3), comment=comment or None,
                                   creator=creator or None, declared_children=int(vals.get(5, 0)),
                                   declared_objects=dobj, is_root=7 in vals)
    if "FHContLinkTable" in cat:
        ltid, _, lfirst = cat["FHContLinkTable"]
        lpages = list(db.chain(lfirst, ltid)) or list(db.all_pages(ltid))
        for pg in lpages:
            for r in db.rows_of_page(pg):
                if len(r) != 30:
                    continue
                v = [_u32(r, 2 + 4 * q) for q in range(7)]
                if v[0] != CONT_TYPE or v[1] not in ph.nodes:
                    continue
                ph.links_total += 1
                if v[2] == REL_OBJECT:
                    ph.nodes[v[1]].objects.append((v[3], v[4], v[5], v[6]))
    _verify(ph)


def _verify(ph: PlantHierarchy) -> None:
    nodes = ph.nodes
    if not nodes:
        ph.problems.append("düğüm okunamadı")
        return
    ok = True
    for n in nodes.values():
        if n.is_root and n.parent_id is not None:
            ok = False
            ph.problems.append("kök düğümde ebeveyn var")
            break
        if not n.is_root and (n.parent_id is None or n.parent_id not in nodes):
            ok = False
            ph.problems.append("ebeveyni bulunamayan düğüm")
            break
    if ok:
        for n in nodes.values():                       # döngü + seviye
            seen, cur, lvl = set(), n, 1
            while cur.parent_id is not None:
                if cur.obj_id in seen or lvl > len(nodes):
                    ok = False
                    break
                seen.add(cur.obj_id)
                cur = nodes[cur.parent_id]
                lvl += 1
            if not ok:
                ph.problems.append("döngü")
                break
            n.level = lvl
    if ok:
        cnt: dict[int, int] = {}
        for n in nodes.values():
            if n.parent_id is not None:
                cnt[n.parent_id] = cnt.get(n.parent_id, 0) + 1
        if any(n.declared_children != cnt.get(n.obj_id, 0) for n in nodes.values()):
            ok = False
            ph.problems.append("alt klasör sayısı tutmuyor")
    if not ok:
        for n in nodes.values():
            n.level = 0
    if ph.declared_rows is not None and ph.declared_rows - len(nodes) > 1:
        # Gerçek AS / OS veritabanında SYSTABLE count okunan düğümden hep 1 fazla (anlamı bilinmiyor); fazlası eksik okuma.
        ph.problems.append(f"katalogda {ph.declared_rows} satır, okunan {len(nodes)}")
    ph.tree_ok = ok
    declared = [n for n in nodes.values() if n.declared_objects is not None]
    if ph.links_total and declared:
        ph.object_count_match = all(n.declared_objects == len(n.objects) for n in nodes.values()
                                    if n.declared_objects is not None or n.objects)


def parse_amdbase(path, max_bytes: int = MAX_BYTES) -> PlantHierarchy:
    """AMDBase.db -> PlantHierarchy. Hata fırlatmaz; sorun `error` / `problems` alanında."""
    p = Path(path)
    ph = PlantHierarchy(path=str(p))
    try:
        size = p.stat().st_size
    except OSError as ex:
        ph.error = f"okunamadı ({type(ex).__name__})"
        return ph
    ph.size = size
    if size > max_bytes:
        ph.error = f"dosya çok büyük ({size} bayt > {max_bytes})"
        return ph
    if size < 4096:
        ph.error = "dosya çok küçük"
        return ph
    try:
        with open(_long_path(p), "rb") as f:
            try:
                mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            except (ValueError, OSError):
                mm = None
            buf = mm if mm is not None else f.read()
            try:
                ph.engine, ph.page_size = _detect(buf)
                if not ph.page_size:
                    ph.error = "sayfa boyutu belirlenemedi (Watcom / SQL Anywhere biçimi değil)"
                    return ph
                _build(_Db(buf, ph.page_size), ph)
            finally:
                if mm is not None:
                    mm.close()
    except Exception as ex:                             # bozuk dosyada çökme yok
        ph.error = f"ayrıştırılamadı ({type(ex).__name__})"
        ph.tree_ok = False
    return ph
