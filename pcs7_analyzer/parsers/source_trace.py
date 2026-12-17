"""Custom block için kaynak izi (dahili; kullanıcıya yalnız kısa 'Kaynak durumu' metni gider).

Ayrım: COMPILED_BLOCK_AVAILABLE (SUBBLK'ta derlenmiş kod var) ≠ SOURCE_AVAILABLE (STL / SCL kaynağı backup'ta). Derlenmiş kod
kaynak sayılmaz; kaynak yoksa block 'bozuk' DENMEZ ('kaynak backup'ta yok').

Arama sırası (checklist madde 10):
  1 AS source klasörü (s7asrcom container; ID = block klasörü ID'si, ÇIKARIM) · 2 AS projesinin diğer container'ları ·
  3 master data library (derlenmiş kopya) · 4 proje library'leri (derlenmiş kopya) · 5 MP'deki diğer projeler (source) ·
  6 kardeş library'ler (derlenmiş kopya) · 7 export artifact (.awl / .scl dosya adı) · 8 arşiv geneli (kalan).
Library kopyası yalnız 'derlenmiş kopya' notudur, kaynak sayılmaz.

Block ↔ source eşlemesi s7asrcom DBF'lerinde YOK: eşleme YALNIZ iki bağımsız doğrulama birlikte varsa ve aday tekse kurulur
(aynı isim + tür uyumu: STL block ↔ STL source, SCL block ↔ SCL source; LAD / FBD / GRAPH eşlenmez). Aksi halde
'kaynak bulunamadı (kaynak klasöründe N dosya var; eşleme okunamadı)'. Source içeriği okunmaz.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath

from . import subblk

STEP_NAMES = {1: "AS source klasörü", 2: "AS projesi", 3: "master data library", 4: "proje library'leri",
              5: "MP'deki diğer projeler", 6: "kardeş library'ler", 7: "export artifact", 8: "arşiv geneli"}
_EXPORT_EXT = {".awl": "STL", ".scl": "SCL"}
_LANG_STYPE = {1: "STL", 4: "SCL"}


def source_type_of(lang_code) -> str:
    """BLKLANG -> uyumlu source türü ('STL' / 'SCL'); LAD / FBD / GRAPH / bilinmeyen = '' (eşlenmez)."""
    c = str(lang_code or "").strip()
    return _LANG_STYPE.get(int(c), "") if c.isdigit() else ""


@dataclass
class BlockRef:
    """Kaynağı aranacak (custom) block; analiz ve envanter aynı yapıyı doldurur."""
    kind: str
    number: int
    name: str = ""
    author: str = ""
    lang: str = ""                     # BLKLANG ham kodu
    origin: str = subblk.ORIGIN_UNKNOWN
    protected: bool = False
    code_len: int | None = None        # MC5LEN (None = okunamadı)
    instances: int = 0
    callers: int = 0                   # XUTILS çağrı ağacı (ÇIKARIM)
    in_charts: bool = False            # chart'ta kullanılıyor (LOADREFS chart_blocks)
    multi_instance: bool = False


@dataclass
class Cand:
    step: int
    name: str
    stype: str                         # 'STL' / 'SCL'
    where: str


@dataclass
class LibCopy:
    step: int
    label: str
    blocks: set = field(default_factory=set)       # {(tür, İSİM BÜYÜK)}


@dataclass
class TraceContext:
    sources: list = field(default_factory=list)    # [Cand] source (s7asrcom) + export artifact
    libs: list = field(default_factory=list)       # [LibCopy]
    near_files: int = 0                            # adım 1-2'deki source dosya sayısı
    source_dir_known: bool = False                 # AS projesinin s7asrcom'u okundu


@dataclass
class BlockSource:
    kind: str
    number: int
    name: str
    origin: str
    compiled: bool | None              # COMPILED_BLOCK_AVAILABLE (None = kod boyutu okunamadı)
    source: bool                       # SOURCE_AVAILABLE (yalnız doğrulanmış eşleme)
    status: str                        # envanter 'Kaynak durumu'
    usage: str = ""                    # kullanım kanıtı (86)
    unused_proven: bool = False        # HİÇBİR zaman True: 'kullanılmıyor' kanıtlanamaz (instance DB yok ≠ kullanılmıyor)
    source_ref: str = ""
    lib_copies: list = field(default_factory=list)
    steps: list = field(default_factory=list)      # [(adım no, ad, sonuç)]
    folder: str = ""                               # block klasörü yolu
    label: str = ""                                # AS etiketi
    confidence: str = "low"                        # dahili: her zaman ÇIKARIM

    @property
    def key(self) -> tuple:
        return (self.kind, self.number)


def export_artifacts(rels) -> list[tuple[str, str, str]]:
    """Arşivdeki export source dosyaları (s7asrcom dışında .awl / .scl): [(rel, ad, tür)]. İçerik okunmaz."""
    out = []
    for rel in rels:
        p = PurePosixPath(str(rel).replace("\\", "/"))
        t = _EXPORT_EXT.get(p.suffix.lower())
        if t and "s7asrcom" not in (x.lower() for x in p.parts):
            out.append((str(rel), p.stem, t))
    return out


def _lib_step(lib_dir: str, label: str, folder_project: str, mp_of, only_lib: bool) -> int:
    if "master" in label.casefold() or only_lib:
        return 3
    if folder_project and lib_dir.startswith(folder_project.rstrip("/") + "/"):
        return 4
    if mp_of(lib_dir) == mp_of(folder_project):
        return 6
    return 8


def build_context(folder_project: str, folder_path: str, source_rows, libraries, mp_of=lambda p: "-", exports=()) -> TraceContext:
    """source_rows: analyze.collect_sources satırları ({'inv', 'project_dir'}); libraries: [(proje klasörü, etiket, [(tür, ad)])];
    exports: export_artifacts() çıktısı; folder_path: block klasörü (son bileşen = ID hex)."""
    ctx = TraceContext()
    fid = PurePosixPath(str(folder_path).replace("\\", "/")).name.lower()
    only = len(libraries or []) == 1
    # Library projesinin kendi s7asrcom source'u: 5 / 8 değil, library adımı (3 / 4 / 6 / 8) altında aranır.
    lib_step = {ld: _lib_step(ld, lab, folder_project, mp_of, only) for ld, lab, _b in libraries or []}
    for r in source_rows or []:
        pd = r.get("project_dir", "")
        if pd == folder_project:
            ctx.source_dir_known = True
        for c in r["inv"].containers:
            if pd == folder_project:
                step = 1 if c.folder == fid else 2
            elif pd in lib_step:
                step = lib_step[pd]
            elif mp_of(pd) == mp_of(folder_project):
                step = 5
            else:
                step = 8
            if step <= 2:
                ctx.near_files += len(c.sources)
            for s in c.sources:
                if s.kind in ("STL", "SCL"):
                    ctx.sources.append(Cand(step, s.name, s.kind, f"{pd or '.'}/s7asrcom/{c.folder}/{s.filename}"))
    for rel, name, t in exports or ():
        ctx.sources.append(Cand(7, name, t, rel))
    for ld, lab, blocks in libraries or []:
        ctx.libs.append(LibCopy(lib_step[ld], lab,
                                {(k, str(n).upper()) for k, n in blocks if n}))
    return ctx


def usage_text(ref: BlockRef) -> str:
    """Rule 86: 'instance DB yok' = 'kullanılmıyor' DEĞİL. Yalnız kanıtlı kullanımlar yazılır; aksi halde 'instance DB bulunamadı'."""
    if ref.instances:
        return f"instance DB var ({ref.instances})"
    ev = []
    if ref.multi_instance:
        ev.append("multi-instance çağrısı")
    if ref.callers:
        ev.append("çağrı ağacında çağıran var (XUTILS)")
    if ref.in_charts:
        ev.append("chart'ta kullanılıyor")
    return "; ".join(ev) if ev else "instance DB bulunamadı (kullanılmıyor denemez: CFC / SFC / başka block çağrısı doğrulanmadı)"


def trace_block(ref: BlockRef, ctx: TraceContext, folder: str = "", label: str = "") -> BlockSource:
    compiled = None if ref.code_len is None else ref.code_len > 0
    stype = source_type_of(ref.lang)
    name = (ref.name or "").strip()
    steps: list = []
    matches = []
    if name and stype:        # iki bağımsız doğrulama: aynı isim + tür uyumu
        matches = [c for c in ctx.sources if c.stype == stype and c.name.strip().casefold() == name.casefold()]
    copies = [lc for lc in ctx.libs if (ref.kind, name.upper()) in lc.blocks] if name else []
    for n in sorted({c.step for c in ctx.sources} | {lc.step for lc in ctx.libs}):
        hit = [c for c in matches if c.step == n]
        cp = [lc.label for lc in copies if lc.step == n]
        steps.append((n, STEP_NAMES[n], f"{len(hit)} eşleşen source" + (f"; derlenmiş kopya: {', '.join(cp)}" if cp else "")))
    verified = len(matches) == 1
    head = "derlenmiş (know-how protected)" if ref.protected else ("derlenmiş" if compiled else "derlenmiş kod bilgisi okunamadı")
    lib_txt = ", ".join(sorted({lc.label for lc in copies}))
    if verified:
        m = matches[0]
        status, sref = f"{head}; kaynak backup'ta ({m.stype}: {m.name})", m.where
    elif ctx.near_files:
        why = "birden fazla aday" if len(matches) > 1 else "eşleme okunamadı"
        status, sref = f"{head}; kaynak bulunamadı (kaynak klasöründe {ctx.near_files} dosya var; {why})", ""
    else:
        status = f"{head}; kaynak backup'ta yok" + (f" (derlenmiş kopya: {lib_txt})" if lib_txt else "")
        sref = ""
    return BlockSource(ref.kind, ref.number, name, ref.origin, compiled, verified, status, usage_text(ref), False, sref,
                       [lc.label for lc in copies], steps, folder, label)


def trace_blocks(refs, ctx: TraceContext, folder: str = "", label: str = "") -> list[BlockSource]:
    return [trace_block(r, ctx, folder, label) for r in refs]


def status_summary(statuses) -> str:
    """Toplu satır için: tek durum aynen, karışıksa 'durum (n) · durum (m)'."""
    from collections import Counter
    c = Counter(s for s in statuses if s)
    if not c:
        return ""
    if len(c) == 1:
        return next(iter(c))
    return " · ".join(f"{s} ({n})" for s, n in c.most_common())
