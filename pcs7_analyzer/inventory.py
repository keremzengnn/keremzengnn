"""
Envanter modu: backup'taki her şeyi OKUR ve LİSTELER; değerlendirme / yorum yapmaz.

Çıktılar:
  envanter.xlsx     tüm tablolar (filtrelenebilir)
  envanter.html     özet + tabloların ilk satırları (Siemens renkleri); boş sayfa yazılmaz
  semboller.xlsx    symbol table'lar + sembol kontrolleri (sadece symbol varsa; envantere girmez)
  yapi_tanisi.txt   sadece yapı bilgisi (DBF alan adları, kayıt sayıları, dosya türleri) -> müşteri verisi İÇERMEZ;
                    formatı henüz çözülmemiş dosyalar (ör. hOmSave7 HW DBF'leri) için geliştiriciyle paylaşılabilir.
"""
from __future__ import annotations

import html
import re
import textwrap
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import __version__
from . import confirm as confirm_mod
from .confirm import ConfirmItem
from ._vendor import dbfread
from .discovery import DiscoveryResult, discover_source, owner_project
from .parsers import subblk
from .parsers import library_summary, parse_cfg, parse_subblk, read_symbol_asc_all, read_symlist_all, scan_s7h
from .parsers.symbols import symbol_stats
from .mlfb_info import describe
from .parsers.hwconfig import _MLFB
from .report import _css
from .source import Source, open_source
from .xlsx import Cell, Workbook

_CPU_RE = re.compile(r"^6ES7 ?(41\d|31[2-9])-")
_FW = re.compile(r"\bV\d{1,2}\.\d{1,2}(?:\.\d{1,3})?\b")
HTML_ROW_LIMIT = 300


@dataclass
class Sheet:
    name: str
    headers: list[str]
    rows: list[list] = field(default_factory=list)
    note: str = ""
    widths: list[int] = field(default_factory=list)      # sütun genişliği (xlsx); boş = içerikten otomatik
    wrap_cols: list[int] = field(default_factory=list)   # satır kaydırmalı sütunlar (xlsx)


@dataclass
class Inventory:
    source: str
    created: str
    discovery: DiscoveryResult
    sheets: list[Sheet] = field(default_factory=list)
    summary: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    diagnostics: str = ""
    block_data: list = field(default_factory=list)      # [(BlockFolderInfo, BlockFolder)] -> Mevcut durum
    ob_only_n: int = 0                                   # listelenmeyen H yedek CPU programı (küçük, FB / FC yok) sayısı
    blockmap_diag: str = ""                              # blockmap_tanisi.txt (isimler maskeli)
    folder_as: dict = field(default_factory=dict)        # {block klasörü rel: "AS02 (S7 program P, CPU 414-5H, S7-400H, rack/slot 0/3; ÇIKARIM)"}
    special_blocks: list = field(default_factory=list)   # 'Bloklar' satırları (Kategori = sütun 2)
    special_spans: list = field(default_factory=list)    # [(proje klasörü, block klasörü, ilk, son)] special_blocks içinde
    detail_items: list = field(default_factory=list)     # 'Blok detayı' ham satırları (nerede, author, dil, (tür, no), metin)
    detail_paths: list = field(default_factory=list)     # detail_items ile paralel: block klasörü yolu
    detail_ts: list = field(default_factory=list)        # detail_items ile paralel: block zaman damgası (datetime | None; eski kopya = yok)
    library_kinds: dict = field(default_factory=dict)    # {library block klasörü yolu: subblk.LIB_* (dahili sınıf)}
    special_cats: Counter = field(default_factory=Counter)   # kategori -> block sayısı (eski kopyalar hariç; özet sayfası)
    blockmap: object = None                              # blockmap.BlockMap (bir kez çözülür)
    projects_meta: list = field(default_factory=list)    # [(ad, proje klasörü, en yeni dosya tarihi)]
    hw_stations: list = field(default_factory=list)      # HW export: [dict(name, rel, f_capable, pdm, used_s7, items)]
    hw_tree_rejected: set = field(default_factory=set)    # ağaç station'ı reddedilen proje klasörleri (.s7h taramasına düşer)
    hw_scan: list = field(default_factory=list)          # ham tarama: [(proje klasörü, rel, yöntem, mlfb, fw, adet)]
    hw_tree: list = field(default_factory=list)          # hOmSave7 ağacı düğümleri (HW export yok, doğrulanmış station'lar)
    hw_tree_stations: list = field(default_factory=list)  # hw_view.TreeStation (kabul edilenler)
    s7h_station: dict = field(default_factory=dict)       # {.s7h rel: station adı} (HOBJECT1 ID -> ad)
    sw_installed: object = None                          # parsers.installed_sw.InstalledSoftware (export backup'ta varsa)
    alm_keys: object = None                              # parsers.alm_keys.AlmKeys (export backup'ta varsa)
    os_rows: list = field(default_factory=list)          # [(OsProjectInfo, rol, yer)]
    pc_evidence: dict = field(default_factory=dict)      # readiness.pc_station_evidence (NetPro PC station uygulamaları)
    os_sheet: object = None                              # 'OS projeleri' Sheet (rol kanıtı sonrası rol sütunu güncellenir)
    netpro: object = None                                # parsers.netpro sonucu (OS rol kanıtı için; yoksa None)
    symbol_sheets: list = field(default_factory=list)    # semboller.xlsx (envantere girmez)
    os_sigs: dict = field(default_factory=dict)          # {OS proje path: client_signature} (sadece client)
    confirm: list = field(default_factory=list)          # [confirm.ConfirmItem]: doğrulanamayanlar -> 'Teyit edilecekler'
    plant_hier: list = field(default_factory=list)       # [(proje etiketi, AMDBase.db rel, parsers.plant_hierarchy.PlantHierarchy)] (eski kopyalar hariç)
    folder_rows: list = field(default_factory=list)      # 'Block klasörleri' satırlarıyla paralel: (proje klasörü, AS etiketi, station, S7 program, dolu mu)
    chart_rows: list = field(default_factory=list)       # analyze.chart_count_rows sonucu (AS başına chart sayımı)
    folder_dbf: list = field(default_factory=list)       # folder_rows ile paralel: block klasörünün SUBBLK.DBF rel yolu (chart ↔ block eşlemesi)
    chart_store_rows: list = field(default_factory=list)  # analyze.collect_chart_stores satırları (DOTS02: CFC / SFC / sistem, PH eşleşmesi)
    chart_paths: dict = field(default_factory=dict)      # {proje klasörü: {chart adı (küçük harf): PH yolu}} (yalnız 'Chart özeti' sayfası)
    chart_custom: list = field(default_factory=list)     # analyze.collect_chart_custom satırları (AS başına custom / SIS block'lu chart'lar)
    source_rows: list = field(default_factory=list)      # analyze.collect_sources satırları (s7asrcom: STL / SCL source sayısı)
    loadprot: dict = field(default_factory=dict)         # analyze.loadprot_by_label sonucu (AS başına ES'te son yükleme, LOADPROT.LOG)
    os_details: dict = field(default_factory=dict)       # {OS proje yolu: parsers.os_detail.OsDetail} (analizden ya da burada okunur)
    po: object = None                                    # parsers.po_count.PoEstimate (Mevcut durum 'Lisans / PO'; analizle aynı okuyucu)

    def add_confirm(self, topic: str, action: str, where: str = "") -> None:
        item = ConfirmItem(topic, action, where)
        if item not in self.confirm:
            self.confirm.append(item)

    def confirm_view(self) -> list:
        """Kullanıcıya görünen teyit listesi: konu bazında birleşik, aksiyon sahibine göre gruplu (`confirm.consolidate`)."""
        return confirm_mod.consolidate(self.confirm)

    def sheet(self, name: str) -> Sheet:
        return next(s for s in self.sheets if s.name == name)

    def has(self, name: str) -> bool:
        return any(s.name == name for s in self.sheets)


def _iso(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).isoformat(sep=" ", timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return ""


def _proj_dirs(d: DiscoveryResult) -> list[str]:
    return [p.rsplit("/", 1)[0] if "/" in p else "" for p in d.projects]


def _mp_of(d: DiscoveryResult, rel_dir: str) -> str:
    best = None
    for m in d.multiprojects:
        md = m.rsplit("/", 1)[0] if "/" in m else ""
        if (md == "" or rel_dir == md or rel_dir.startswith(md + "/")) and (best is None or len(md) > len(best[0])):
            best = (md, m)
    if best:
        return Path(best[1]).stem
    return Path(d.multiprojects[0]).stem if len(d.multiprojects) == 1 else ""


# ---------------------------------------------------------------------------
# Bölümler
# ---------------------------------------------------------------------------

def _projects(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    from .analyze import _project_dir
    sh = Sheet("Projeler", ["Tür", "Ad", "Multiproject", "En yeni tarih", "Rol", "Yol"], widths=[14, 30, 22, 18, 40, 50])
    for m in d.multiprojects:
        sh.rows.append(["Multiproject", Path(m).stem, Path(m).stem, "", "Multiproject", m.rsplit("/", 1)[0] if "/" in m else ""])
    stems = Counter(Path(p).stem.lower() for p in d.projects)
    as_dirs = {_project_dir(b) for b in d.block_folders if not b.is_library and not b.is_empty}
    os_dirs = {o.project[:-4].rsplit("/", 1)[0] if o.project.lower().endswith((".s7p", ".s7l")) else o.project
               for o in d.os_projects if o.project and o.project != "-" and not o.is_library}
    for p in d.projects:
        pd = p.rsplit("/", 1)[0] if "/" in p else ""
        newest = _iso(max((e.mtime for e in src.entries if not pd or e.rel.startswith(pd + "/")), default=0))
        inv.projects_meta.append((Path(p).stem, pd, newest))
        name = Path(p).stem + (f" ({pd})" if stems[Path(p).stem.lower()] > 1 else "")   # aynı isimli kopya: konum
        roles = (["Automation system"] if pd in as_dirs else []) + (["Engineering-OS"] if pd in os_dirs else [])
        sh.rows.append(["Proje", name, d.project_label(p) or _mp_of(d, pd), newest, " + ".join(roles), pd or "."])
    for lp in d.libraries:           # .s7l: master data library (OS / block şablonları); AS değil
        ld = lp.rsplit("/", 1)[0] if "/" in lp else ""
        newest = _iso(max((e.mtime for e in src.entries if not ld or e.rel.startswith(ld + "/")), default=0))
        sh.rows.append(["Library", Path(lp).stem, _mp_of(d, ld), newest, "Master data library", ld or "."])
    inv.sheets.append(sh)


# Hardware sayfası: tür sırası (station içinde CPU önce)
HW_KINDS = ("Rack", "PS", "CPU", "CP", "IM", "modül", "GSD", "Aksesuar", "diğer")
SRC_EXPORT, SRC_S7H, SRC_DBF = "HW export", "s7h", "homsave7_dbf"        # dahili yöntem kimlikleri (kullanıcıya gösterilmez)


def hw_kind(mlfb: str, station_header: bool = False, gsd: bool = False) -> str:
    """MLFB -> Hardware sayfası türü (Rack/PS/CPU/CP/IM/modül/GSD/Aksesuar/diğer); tanım hw_view.kind_of."""
    from . import hw_view
    return hw_view.kind_of(mlfb, station_header, gsd)


def _model(mlfb: str, fallback: str = "") -> str:
    """Model / açıklama: yalnız Released Modules listesinden (kesin); MLFB ailesinden türetilen yerine HW Config ismi."""
    from .mlfb_info import SRC_FAMILY
    desc, dsrc = describe(mlfb)
    if desc and dsrc != SRC_FAMILY:
        return desc
    return fallback


def _hw_exports(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    for rel in d.cfg_exports:
        try:
            cfg = parse_cfg(src.materialize(rel))
        except Exception as e:  # noqa: BLE001
            inv.warnings.append(f"{rel}: okunamadı ({e})")
            continue
        m = re.match(r'STATION\s+\S+\s*,\s*"([^"]*)"', cfg["station"])
        name = m.group(1) if m else Path(rel).stem
        items: Counter = Counter()
        for mo in cfg["modules"]:
            if mo.is_internal:
                continue                                   # HSP submodule / port
            kind = hw_kind(mo.order_no, mo.is_station_header, mo.is_gsd)
            items[(kind, mo.order_no, _model(mo.order_no, mo.name), mo.firmware)] += 1
        inv.hw_stations.append({"name": name, "rel": rel, "f_capable": cfg["f_capable"], "pdm": cfg["pdm_used"],
                                "used_s7": cfg["used_s7_versions"], "items": items})


def _hw_tree(src: Source, pdirs: list[str], inv: Inventory) -> None:
    """HW export'u olmayan projeler için hOmSave7 ağacı (parsers.hwtree); yeterince doğrulanan station'lar inv.hw_tree'ye girer."""
    from . import hw_view
    from .parsers.hwtree import build_hw_tree
    from .unknown import UnknownRecorder
    exported = {_norm_name(s["name"]) for s in inv.hw_stations}
    rest = sorted({p for p in pdirs if _norm_name(Path(p).name) not in exported})
    if not rest:
        return
    try:
        nodes = build_hw_tree(src, UnknownRecorder(), rest)
    except Exception as e:  # noqa: BLE001 - ağaç hatası ham taramayı durdurmaz
        inv.warnings.append(f"HW ağacı kurulamadı: {type(e).__name__}: {e}")
        return
    for ts in hw_view.tree_stations(nodes):
        if hw_view.accepted(ts):
            inv.hw_tree_stations.append(ts)
            inv.hw_tree += ts.nodes
        else:
            inv.hw_tree_rejected.add(ts.project)        # analiz ile aynı: reddedilen station .s7h taramasından gelir


def _hw_internal(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """Export olmadan backup içinden HW: .s7h (MLFB + ardışık FW) ve hOmSave7 DBF'lerindeki MLFB'ler (ham tarama)."""
    pdirs = _proj_dirs(d)
    _hw_tree(src, pdirs, inv)
    tree_proj = {t.project for t in inv.hw_tree_stations} - inv.hw_tree_rejected
    tree_names = {(t.project, _norm_name(t.name)) for t in inv.hw_tree_stations}
    from .blockmap import orphan_s7h, s7h_station_name
    seen: dict = defaultdict(list)             # proje -> okunan .s7h içerikleri (özdeş kopya ikinci kez sayılmaz)
    ids_cache: dict = {}
    for rel in d.s7h_files:
        proj = owner_project(rel.rsplit("/", 1)[0], pdirs)
        if proj in tree_proj:
            continue                           # station ağaçtan okundu: aynı modüller ikinci kez sayılmaz
        if orphan_s7h(src, rel, ids_cache):
            continue                           # silinmiş station'dan kalan .s7h (analiz ile aynı kural)
        st_name = s7h_station_name(src, rel, ids_cache)
        if st_name and (proj, _norm_name(st_name)) in tree_names:
            continue                           # bu station ağaçtan okundu (projenin başka station'ı reddedilmiş olsa da)
        if st_name:
            inv.s7h_station[rel] = st_name
        try:
            one = scan_s7h(src.materialize(rel))
            if any(one == c for c in seen[proj]):
                continue
            seen[proj].append(one)
            for (mlfb, fw), n in sorted(one.items()):
                inv.hw_scan.append((proj, rel, SRC_S7H, mlfb, fw, n))
        except Exception as e:  # noqa: BLE001
            inv.warnings.append(f"{rel}: okunamadı ({e})")
    for e in src.entries:
        low = e.rel.lower()
        if "/homsave7/" not in "/" + low or not low.endswith(".dbf"):
            continue
        if owner_project(e.parent, pdirs) in tree_proj:
            continue
        try:
            table = dbfread.DBF(str(src.materialize_with_memo(e.rel)), encoding="latin1", char_decode_errors="ignore",
                                ignore_missing_memofile=True)
            found: Counter = Counter()
            for rec in table:
                vals = [v for v in rec.values() if isinstance(v, str) and v.strip()]
                text = " ".join(vals)
                for m in _MLFB.finditer(text.encode("latin1", "ignore")):
                    fw = _FW.search(text)
                    found[(m.group().decode(), fw.group() if fw else "")] += 1
            for (mlfb, fw), n in sorted(found.items()):
                inv.hw_scan.append((owner_project(e.parent, pdirs), e.rel, SRC_DBF, mlfb, fw, n))
        except Exception as ex:  # noqa: BLE001
            inv.warnings.append(f"{e.rel}: DBF okunamadı ({ex})")


def _stale_dirs(inv: Inventory) -> tuple[set, list[str]]:
    """Aynı isimli proje birden fazla yerde: en yeni dosya tarihli kopya kullanılır; diğer klasörler + not."""
    copies: dict = defaultdict(list)
    for name, pd, newest in inv.projects_meta:
        copies[name.lower()].append((str(newest or ""), pd))
    stale: set = set()
    notes = []
    for name, cs in sorted(copies.items()):
        if len(cs) > 1:
            cs.sort(reverse=True)
            stale |= {c[1] for c in cs[1:]}
            notes.append(f"{cs[0][1] or name} (en yeni, {cs[0][0]}) kullanıldı; özet dışı: "
                         + ", ".join(f"{c[1]} ({c[0]})" for c in cs[1:]))
    return stale, notes


def _hardware(inv: Inventory) -> None:
    """Tek Hardware tablosu: export'u olan station'lar export'tan; export'u olmayan projeler backup taramasından."""
    stale, _ = _stale_dirs(inv)
    from . import hw_view
    sh = Sheet("Hardware", list(hw_view.HW_HEADERS))
    released = hw_view.load_released()
    exp_files = []
    by_station: dict = {}
    for st in sorted(inv.hw_stations, key=lambda s: s["name"].lower()):
        exp_files.append(Path(st["rel"]).name)
        by_station.setdefault(st["name"], Counter()).update(st["items"])
    tree_sts = [t for t in inv.hw_tree_stations if t.project not in stale]
    for name, c in hw_view.tree_items([n for t in tree_sts for n in t.nodes]).items():
        by_station.setdefault(name, Counter()).update(c)
    scan_sts = _scan_stations(inv, stale)          # ağaç yok / reddedildi: .s7h taraması (analizle aynı kaynak)
    for name, items in scan_sts.items():
        if name in by_station:
            name = f"{name} (.s7h)"
        by_station[name] = items
    unread = _unread_stations(inv, stale)            # station var (HOBJECT1), HW verisi yok: 'HW okunamadı' satırı
    for name, pd, _t in unread:
        by_station.setdefault(name if name not in by_station else f"{name} ({Path(pd).name or '-'})", None)
    sh.rows = hw_view.rows_from_items(by_station, released)
    # Export'u / .s7h'si olmayan projeler: ham DBF taraması tablo yapılmaz, tek teyit maddesi (HW Config export'u iste)
    shown = {p for p, items in _scan_by_project(inv, stale).items() if any(v[2] == SRC_S7H for v in items.values())}
    unread_proj = {pd for _n, pd, _t in unread}
    missing = [Path(p).name or p or "-" for p in _scan_by_project(inv, stale) if p not in shown and p not in unread_proj]
    if unread:
        names = sorted(n for n, _p, _t in unread)
        inv.add_confirm("Hardware", f"{len(names)} station'ın HW'si backup'ta okunamadı (.s7h yok): "
                        f"{_short_list(names, 8)}. HW Config export'unu (.cfg) veya hOmSave7/s7hstatx altındaki s7h dosyalarını iste.",
                        "hOmSave7/s7hstatx")
    if missing:
        inv.add_confirm("Hardware", f"{len(missing)} projede HW Config export'u (.cfg) yok ({_short_list(sorted(missing), 8)}): "
                        "CPU / CP / modül listesi için SIMATIC Manager'da HW Config > Station > Export ile .cfg alın", "HW Config")
    elif not inv.hw_stations and not inv.hw_tree_stations and not scan_sts and not unread:
        inv.add_confirm("Hardware", "HW Config export'u (.cfg) yok: CPU / CP / modül listesi için SIMATIC Manager'da "
                        "HW Config > Station > Export ile .cfg alın", "HW Config")
    inv.sheets.append(sh)
    for line in hw_view.confirm_lines(tree_sts):
        inv.add_confirm("Hardware", line, "hOmSave7")
    if released is not None and any("FW okunamadı" in str(r[6]) or "FW tutmaz" in str(r[6]) for r in sh.rows):
        inv.add_confirm("Hardware", "Bazı modüllerin firmware sürümü backup'tan okunamadı; firmware online "
                        "(Module Information / modül etiketi) ile kontrol edilmeli", "HW Config")


def _unread_stations(inv: Inventory, stale: set) -> list[tuple[str, str, str]]:
    """[(station adı, proje klasörü, tip)]: HOBJECT1'de station kaydı + S7 program zinciri var, HW verisi (export / ağaç /
    .s7h) okunamadı. Analiz (`analyze._add_unread_stations`) ile aynı kural: ad + proje ile eşlenir, çift sayılmaz."""
    bm = getattr(inv, "blockmap", None)
    if bm is None:
        return []
    from .blockmap import mapped_stations
    libs = {p.rsplit("/", 1)[0] if "/" in p else "" for p in getattr(inv.discovery, "libraries", []) or []}
    cands = [c for c in mapped_stations(bm, libs) if c[0] not in stale]
    exp_names = {_norm_name(s["name"]) for s in inv.hw_stations}
    tree = {(t.project, _norm_name(t.name)) for t in inv.hw_tree_stations if t.project not in stale}
    scan: dict = defaultdict(list)                       # proje -> okunan .s7h station adları (None = adı çözülemeyen)
    for proj, rel, method, *_ in inv.hw_scan:
        if method == SRC_S7H and proj not in stale:
            nm = inv.s7h_station.get(rel)
            nm = _norm_name(nm) if nm else None
            if nm not in scan[proj]:
                scan[proj].append(nm)
    by_proj = Counter(c[0] for c in cands)
    read = Counter()
    for proj, nms in scan.items():
        read[proj] += len(nms)
    for proj, nm in tree:
        read[proj] += 1
    out = []
    for pd, _sid, name, stype in cands:
        nn = _norm_name(name)
        if (nn in exp_names or _norm_name(Path(pd).name) in exp_names or (pd, nn) in tree or nn in scan.get(pd, [])
                or read[pd] >= by_proj[pd]):
            continue
        out.append((name, pd, stype))
        read[pd] += 1
    return out


def _scan_stations(inv: Inventory, stale: set) -> dict:
    """{station adı (proje adı): {(tür, mlfb, model, fw): adet | None}} — yalnız .s7h taraması (aksesuar yazılmaz).
    Ağaçtan / export'tan gelmeyen projeler (ör. S7-300 station, ağaç reddedildi); adet güvenilmezse None."""
    from . import hw_view
    out: dict = {}
    for proj, items in _scan_by_project(inv, stale).items():
        its = {(k, m, hw_view.model_of(m), fw): v[0] for (k, m, fw), v in items.items() if v[2] == SRC_S7H and k != "Aksesuar"}
        if its:
            names = {getattr(inv, "s7h_station", {}).get(rel) for rel, *_ in
                     (r[1:] for r in inv.hw_scan if r[0] == proj and r[2] == SRC_S7H)}
            one = next(iter(names)) if len(names) == 1 and None not in names else None
            out[one or Path(proj).name or proj or "-"] = its    # tek station'ın .s7h'leri: station adıyla
    return out


def _scan_by_project(inv: Inventory, stale: set) -> dict:
    """{proje klasörü: {(tür, mlfb, fw): (adet | None, dosya, yöntem)}} — export'u olan / eski kopya projeler hariç;
    .s7h taraması varsa hOmSave7 DBF taraması kullanılmaz.
    Adet: .s7h'te CPU/CP her dosyada (station) bir kez; dosya içinde tekrar eden kayıt (H çifti mi kayıt tekrarı mı
    ayrışmaz) veya DBF taraması -> None (güvenilmez, 'Adet' boş). Diğer türler ham kayıt sayısı (çıkarım)."""
    exported = {_norm_name(s["name"]) for s in inv.hw_stations}
    by: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for proj, rel, method, mlfb, fw, n in inv.hw_scan:
        if proj in stale or _norm_name(Path(proj).name) in exported:
            continue
        by[proj][method][(hw_kind(mlfb), mlfb, fw)].append((rel, n))
    out: dict = {}
    for p, methods in sorted(by.items()):
        method = SRC_S7H if methods.get(SRC_S7H) else SRC_DBF
        items = {}
        # S7-400 CPU'lu dosya: tekrar eden kayıt H çifti mi kayıt tekrarı mı ayrışmaz; S7-300 / CPU'suz dosyada tekrar = adet
        s7400 = {r for (k, m, _fw), occ in methods.get(method, {}).items() if k == "CPU" and m.startswith("6ES7 4") for r, _ in occ}
        for key, occ in methods.get(method, {}).items():
            if method == SRC_DBF:
                n = None
            elif key[0] in ("CPU", "CP"):
                if all(c == 1 for _, c in occ):
                    n = len({r for r, _ in occ})
                elif key[0] == "CP" and not any(r in s7400 for r, _ in occ):
                    n = sum(c for _, c in occ)
                else:
                    n = None
            else:
                n = sum(c for _, c in occ)
            items[key] = (n, occ[0][0], method)
        out[p] = items
    return out


# --- Block klasörleri / Bloklar ---------------------------------------------------------------------------
# Standart library block'ları (APL, Basis, Industry Library, ELEMENTA, CFC'nin ürettiği FC/DB, SFC system, SIMATIC
# system, isimden tanınan IEC standart block'ları) tek tek listelenmez: sayıları 'Block klasörleri' -> "Library'ler".
_OTHER_SIEMENS_LIBS = {"CFC ELEMENTA", "CFC generated", "SFC system", "SIMATIC system / Standard Library"}
_LIB_SHORT = {"Basis Library": "Basis", "Redundant IO library": "Redundant IO"}      # 'Library'ler' hücresinde kısa ad
def _cat_order() -> dict:
    """'Bloklar' sıralaması (risk önce); kategori tanımı parsers.subblk.block_category'de."""
    S = subblk
    cats = (S.CAT_PROTECTED_NON_SIEMENS, S.CAT_CUSTOM, S.CAT_UNKNOWN_AUTHOR, S.CAT_HEADERLESS, S.CAT_MODBUS, S.CAT_ADDON,
            S.CAT_COMM, S.CAT_LM, S.CAT_SFC, S.CAT_V71, S.CAT_FSYS)
    return {c: i for i, c in enumerate(cats)}


def _cat_labels() -> dict:
    """'Dikkat edilecek block' hücresinde kısa etiketler."""
    S = subblk
    return {S.CAT_CUSTOM: "Custom", S.CAT_PROTECTED_NON_SIEMENS: "şifreli-tanınmayan author",
            S.CAT_UNKNOWN_AUTHOR: "tanınmayan author", S.CAT_HEADERLESS: "header'sız", S.CAT_MODBUS: "Modbus",
            S.CAT_ADDON: "Siemens add-on", S.CAT_COMM: "haberleşme", S.CAT_LM: "Logic Matrix", S.CAT_SFC: "SFC",
            S.CAT_V71: "V7.1", S.CAT_FSYS: "F-System"}


def special_category(b, protected: bool = False, symbol: str = "") -> str | None:
    """Block (parsers.subblk.BlockHeader) 'Bloklar'da listelenecek mi? Kategori ya da None (standart library).
    Tek tanım: parsers.subblk.block_category."""
    return subblk.block_category(b, protected, symbol)


def _link_label(lk) -> str:
    """blockmap.ProgramLink -> 'AS02 (S7 program AS02_Prog, CPU 414-5H, S7-400H, rack/slot 0/3)'."""
    det = [f"S7 program {lk.program_name}" if lk.station_name and lk.program_name else "", lk.cpu_name,
           lk.station_type, f"rack/slot {lk.rack}/{lk.slot}" if lk.rack is not None else ""]
    det = ", ".join(x for x in det if x)
    return f"{lk.label} ({det})" if det else lk.label


def _verified(lk) -> bool:
    """Block klasörü ↔ AS bağlantısı bağımsız çapraz kontrolle doğrulandı mı (blockmap KANIT)."""
    return lk is not None and lk.confidence == "KANIT"


def _is_h_spare_program(info, bf, d: DiscoveryResult, bm) -> bool:
    """H station yedek CPU'sunun küçük S7 programı: analyze._block_folder_kind 'boş' kuralı (<= 10 kayıt, FB / FC yok) ve AYNI
    station'ın dolu bir programı var (blockmap station ID). Station bilgisi yoksa: projede tek dolu program varsa."""
    from .analyze import EMPTY_MAX_RECORDS
    n_rec = info.n_records if info.n_records is not None else bf.n_records
    if n_rec > EMPTY_MAX_RECORDS or (bf.counts.get("FB", 0) or 0) + (bf.counts.get("FC", 0) or 0):
        return False
    others = [o for o in d.block_folders
              if o.project == info.project and o.path != info.path and not o.is_empty and o.n_records > EMPTY_MAX_RECORDS]
    if not others:
        return False
    me = bm.for_folder(info.path)
    if me is not None and me.station_id is not None:
        for o in others:
            lk = bm.for_folder(o.path)
            if lk is not None and lk.station_id == me.station_id:
                return True
        return False
    return len(others) == 1


def _is_spare_link(lk, bm, by_path: dict) -> bool:
    """Teyit gerektirmeyen link: küçük / boş program (<= EMPTY_MAX_RECORDS kayıt) ya da aynı station'ın doğrulanmış
    (KANIT) başka bir programı var (H yedek CPU programı). Zincir zaten KANIT'lı station için ayrı teyit istenmez."""
    from .analyze import EMPTY_MAX_RECORDS
    info = by_path.get(lk.block_folder)
    if info is not None and info.n_records is not None and info.n_records <= EMPTY_MAX_RECORDS:
        return True
    return lk.station_id is not None and any(
        o is not lk and o.project == lk.project and o.station_id == lk.station_id and _verified(o) for o in bm.links)


def _cross_check_links(src: Source, d: DiscoveryResult, inv: Inventory, bm) -> None:
    """Analizle aynı mantık: linkli, boş olmayan her klasör için block seti ↔ symbol table seti (+ HW export station adı)
    çapraz kontrolü; geçerse link.confidence = KANIT."""
    try:
        from . import blockmap as _bmod
    except Exception:  # noqa: BLE001
        return
    st_names = tuple(s["name"] for s in inv.hw_stations)
    by_path = {i.path: i for i in d.block_folders}
    kinds = ("FB", "FC", "SFB")
    for lk in bm.links:
        info = by_path.get(lk.block_folder) if lk.block_folder else None
        if info is None or info.is_empty:
            continue
        try:
            if info.dbt:
                src.materialize(info.dbt)          # parse_subblk önbellekli: memo (DBT) önce yerinde olmalı
            bf = parse_subblk(src.materialize(info.dbf))
            folder_blocks = {(b.kind, b.number) for b in bf.blocks if b.kind in kinds}
            sym_blocks: set = set()
            if lk.symbol_table:
                try:
                    rows, _ = read_symlist_all(src.materialize(lk.symbol_table))
                    for r in rows:
                        m = re.match(r"(FB|FC|SFB)\s*(\d+)$", r["operand"])
                        if m:
                            sym_blocks.add((m.group(1), int(m.group(2))))
                except Exception:  # noqa: BLE001 - symbol table okunamadı: sadece station adı kanıtı kalır
                    pass
            fn = getattr(_bmod, "symbol_cross_check", None)
            if fn is not None:
                fn(lk, folder_blocks, sym_blocks, st_names)
            else:   # API henüz yok: analizdeki FB-Jaccard mantığı
                fbs = {n for (t, n) in folder_blocks if t == "FB"}
                sfb = {n for (t, n) in sym_blocks if t == "FB"}
                score = len(fbs & sfb) / len(fbs | sfb) if (fbs or sfb) else 1.0
                _bmod.cross_check(type(bm)(links=[lk]), set(st_names),
                                  {lk.symbol_table: score} if lk.symbol_table and sym_blocks else None)
        except Exception as e:  # noqa: BLE001 - çapraz kontrol yapılamazsa link ÇIKARIM kalır
            inv.warnings.append(f"{info.path}: çapraz kontrol yapılamadı ({type(e).__name__}: {e})")


def _resolve_blockmap(src: Source, d: DiscoveryResult, inv: Inventory):
    """S7 program -> block klasörü -> CPU -> station zinciri; bir kez çözülür (inv.blockmap), inv.folder_as doldurulur."""
    if inv.blockmap is not None:
        return inv.blockmap
    from .blockmap import BlockMap, diagnostics as bm_diag, resolve
    try:
        bm = resolve(src, _proj_dirs(d))
    except Exception as e:  # noqa: BLE001 - zincir yoksa block listesi yine çıkar
        inv.warnings.append(f"S7 program ↔ AS zinciri çözülemedi: {type(e).__name__}: {e}")
        bm = BlockMap()
    inv.blockmap = bm
    try:
        inv.blockmap_diag = bm_diag(bm)
    except Exception as e:  # noqa: BLE001
        inv.warnings.append(f"blockmap tanısı üretilemedi: {e}")
    inv.warnings += [f"S7 program ↔ AS: {u}" for u in bm.unknown]
    _cross_check_links(src, d, inv, bm)
    unverified = []
    lib_projs = {p.rsplit("/", 1)[0] if "/" in p else "" for p in d.libraries}
    by_path = {i.path: i for i in d.block_folders}
    for lk in bm.links:
        if lk.block_folder:
            if _verified(lk):
                inv.folder_as[lk.block_folder] = _link_label(lk)
            elif lk.project not in lib_projs and not _is_spare_link(lk, bm, by_path):
                unverified.append(lk.label)
    if unverified:
        inv.add_confirm("Block klasörü ↔ AS", f"{len(unverified)} block klasörünün hangi AS'e ait olduğu doğrulanamadı "
                        f"({_short_list(sorted(set(unverified)), 8)}): HW Config export'u (.cfg) alın veya klasör ↔ AS "
                        "eşlemesini proje sahibinden isteyin", "Block klasörleri")
    return bm


def _folder_symbols(src: Source, d: DiscoveryResult, bm, info) -> dict:
    """Block klasörünün SYMLIST.DBF'i -> {(tür, no): sembol}: ID zincirinin (YLNKLIST) bağladığı tablo; yoksa projede
    tek symbol table varsa o (heuristic). Bulunamazsa {}."""
    lk = bm.for_folder(info.path) if bm is not None else None
    rel = lk.symbol_table if lk else None
    if not rel and info.project != "-":
        own = [s for s in d.symbol_tables if s.lower().startswith(info.project.lower() + "/")]
        rel = own[0] if len(own) == 1 else None
    if not rel:
        return {}
    try:
        rows, _ = read_symlist_all(src.materialize(rel))
    except Exception:  # noqa: BLE001 - sadece header'sız block adı için; Semboller bölümü hatayı ayrıca raporlar
        return {}
    out = {}
    for r in rows:
        m = re.match(r"(FB|FC|SFB)\s*(\d+)$", r["operand"])
        if m:
            out[(m.group(1), int(m.group(2)))] = r["symbol"]
    return out


def _ver_key(v: str) -> tuple:
    """'V10.0' > 'V9.1' (sayısal sıra), sürümsüz en başta."""
    return tuple(int(x) for x in re.findall(r"\d+", v)), v


_THREE_DIGIT_AUTHOR = re.compile(r"\d{3}$")


def _author_ver(author: str, unv: set | None = None) -> str:
    """Author -> versiyon etiketi; 3 haneli sürüm kodları (AdvLb100 -> V10.0) dahili olarak doğrulanmadığı için ana
    sayfada ham author kodu gösterilir ve teyit listesine girer (unv'ye eklenir)."""
    from .analyze import author_version
    return author_version(author)      # 3 haneli kodlar teyitli (AdvLb100 / DRIVR100 = V10.0, kullanıcı 2026-12-10)


def _confirm_author_versions(inv: Inventory, unv: set) -> None:
    if unv:
        inv.add_confirm("Library versiyonu", f"3 haneli author kodlarının ({', '.join(sorted(unv))}) library sürümü "
                        "doğrulanmadı: ES'te kurulu APL / Basis Library sürümünü (Installed software veya library "
                        "özellikleri) kontrol edin", "Block klasörleri")


def _chart_cell(bf) -> str:
    """'1866 runtime group · 3236 instance · SFC 2'; ES_MAP kaydı yoksa ''. ACTION / TRANS / CHAIN_DB / SFC type ayrıntısı
    hücrede değil (uyarı notlarında: `subblk.chart_counters` 'notes')."""
    c = subblk.chart_counters(bf)
    if not c:
        return ""
    parts = []
    if c["runtime_groups"] or c["cfc_instances"]:
        parts.append(f"{c['runtime_groups']} runtime group · {c['cfc_instances']} instance")
    if c["sfc_charts"] or c["sfc_actions"] or c["chain_db"]:
        parts.append(f"SFC {c['sfc_charts']}")
    return " · ".join(parts)


def _modbus_connections(src: Source, info) -> list[str]:
    """Block klasöründeki TCON_PAR DB'leri -> ['DB11 → 192.0.2.10:502', ...] (yalnız IP'si okunanlar). Okunamazsa boş
    (opsiyonel bilgi; hata uyarı değil). TCON_PAR DB düzeyindedir: hangi Modbus block'unun kullandığı bilinmez."""
    from .parsers.comm_params import find_tcon_par
    try:
        pars = find_tcon_par(src.materialize(info.dbf), src.materialize(info.dbt) if info.dbt else None)
    except Exception:  # noqa: BLE001
        return []
    out: list[str] = []
    seen = set()
    for t in pars:
        if t.remote_ip and (t.db, t.remote_ip, t.remote_port) not in seen:
            seen.add((t.db, t.remote_ip, t.remote_port))
            port = f":{t.remote_port}" if t.remote_port else ""
            out.append(f"DB{t.db} → {t.remote_ip}{port}")
    return out


def _modbus_sheet(src: Source, found: list) -> Sheet:
    """'Modbus' sayfası (yalnız Modbus block'u olan AS'ler): AS | Block | Bağlantı | Instance sayısı. found: [(AS etiketi, info,
    'Modbus' kategorili 'Bloklar' satırları)]. Block satırları önce, sonra o AS'in TCON_PAR bağlantıları (Block boş). IP / port
    müşteri verisidir: yalnız çıktı Excel'inde."""
    rows: list[list] = []
    for label, info, brows in found:
        for r in brows:                                  # r: [proj, label, cat, tür, no, isim, author, dil, instance]
            rows.append([label, f"{r[3]}{r[4]}" + (f" {r[5]}" if r[5] else ""), "", r[8]])
        for conn in _modbus_connections(src, info):
            rows.append([label, "", conn, ""])
    return Sheet("Modbus", ["AS", "Block", "Bağlantı", "Instance sayısı"], rows if any(r[1] for r in rows) else [],
                 note="Bağlantı: block klasöründeki TCON_PAR DB'lerinden okunan uzak IP:port (DB düzeyinde; hangi Modbus block'unun "
                      "kullandığı bilinmez). Okunamayan bağlantı yazılmaz.", widths=[22, 28, 40, 16])


def _library_cell(bf, unv: set | None = None) -> str:
    """'Basis V7.1 · PCS 7 Library V7.1 · Redundant IO' (yalnız ad + sürüm; sayı yok). Karışık sürüm 'APL V8.1 / V9.1'.
    custom hariç; ES_MAP / ELEMENTA / SIMATIC system / SFC system hücrede yok."""
    parts = []
    for lib, cnt in sorted(library_summary(bf).items()):
        if lib in ("custom", "custom/unknown") or lib in _OTHER_SIEMENS_LIBS:
            continue
        vers: set = set()
        for a in cnt:
            v = _author_ver(a, unv)
            if v and v not in lib:
                vers.add(v)
        name = _LIB_SHORT.get(lib, lib)
        parts.append(name + (" " + " / ".join(sorted(vers, key=_ver_key)) if vers else ""))
    return " · ".join(parts)


def _short_list(xs: list[str], k: int = 6) -> str:
    return ", ".join(xs[:k]) + (f" … (+{len(xs) - k})" if len(xs) > k else "")


def _block_text(kind: str, nr, name: str) -> str:
    """'FB1990 SINAMICS_G120' (instance sayısı yok: 'Blok detayı' toplu liste)."""
    return f"{kind}{nr}" + (f" {name}" if name else "")


def _special_rows(bf, proj: str, label: str, syms: dict, nums: dict | None = None,
                  detail: list | None = None, where: str = "", stamps: list | None = None) -> tuple[list[list], Counter, set]:
    """Bir block klasörünün 'Bloklar' satırları + kategori başına block sayısı + tanınmayan author'lar.
    F-System author başına tek satır (özet). nums verilirse {kategori: ["FB1990", ...]} doldurulur (özet sayfası).
    stamps verilirse detail ile paralel block zaman damgası (datetime | None) eklenir."""
    from .checks import STD_COMM_SFB
    order = _cat_order()
    rows, f_groups = [], defaultdict(list)
    cats: Counter = Counter()
    unk_authors: set = set()
    for b in bf.blocks:
        sym = syms.get((b.kind, b.number), "") if not b.name else ""
        cat = special_category(b, (b.kind, b.number) in bf.protected, sym)
        if cat is None:
            continue
        cats[cat] += 1
        if nums is not None:
            nums.setdefault(cat, []).append(f"{b.kind}{b.number}")
        if cat in (subblk.CAT_UNKNOWN_AUTHOR, subblk.CAT_PROTECTED_NON_SIEMENS) and b.author:
            unk_authors.add(b.author.strip())        # şifreli olsun olmasın: tanınmayan her author kodu sorulur (rapor ile aynı küme)
        n = subblk.effective_instances(bf, ("FB", b.number)) if b.kind == "FB" and bf.memo_available else ""
        name = b.name or (f"{sym} (symbol)" if sym else "")
        if detail is not None and cat in subblk.CUSTOM_LIKE:   # 'Blok detayı': (nerede, author, dil, sıra, metin); yalnız özel library
            detail.append((where or label, b.author, b.language, (b.kind, b.number),
                           _block_text(b.kind, b.number, b.name or sym)))
            if stamps is not None:
                stamps.append(getattr(b, "timestamp", None))
        if cat == subblk.CAT_FSYS:
            f_groups[b.author or "(header yok, symbol adından)"].append((b, n))
            continue
        rows.append([proj, label, cat, b.kind, b.number, name, b.author, b.language, n])
    for author, items in sorted(f_groups.items()):
        kinds = "/".join(sorted({b.kind for b, _ in items}))
        nrs = [f"{b.kind}{b.number}" for b, _ in sorted(items, key=lambda x: (x[0].kind, x[0].number))]
        inst = sum(n for _, n in items if n != "")
        rows.append([proj, label, subblk.CAT_FSYS, kinds, _short_list(nrs, 4), f"{len(items)} block (özet)", author, "",
                     inst if bf.memo_available else ""])
    for (kind, nr), n in sorted(bf.instances_per_fb.items()):
        if kind == "SFB" and nr in STD_COMM_SFB and n:
            rows.append([proj, label, subblk.CAT_COMM, "SFB", nr, STD_COMM_SFB[nr], "SIMATIC (system)", "", n])
            cats[subblk.CAT_COMM] += 1
            if nums is not None:
                nums.setdefault(subblk.CAT_COMM, []).append(f"SFB{nr}")
    rows.sort(key=lambda r: (order.get(r[2], 99), r[3], r[4] if isinstance(r[4], int) else -1))
    return rows, cats, unk_authors


def _attention_cell(cats: Counter) -> str:
    """'Custom 13 · V7.1 13' — yalnız sıfır olmayan kategoriler (risk kategorileri önce); hiç yoksa '-'."""
    S, lab = subblk, _cat_labels()
    risk = (S.CAT_CUSTOM, S.CAT_PROTECTED_NON_SIEMENS, S.CAT_UNKNOWN_AUTHOR)
    order = _cat_order()
    keys = [c for c in risk if cats.get(c)] + sorted((c for c in cats if c not in risk and cats[c]),
                                                    key=lambda c: order.get(c, 99))
    return " · ".join(f"{lab.get(c, c)} {cats[c]}" for c in keys) or "-"


def _as_short(lk, verified: bool) -> str:
    """'AS01 · CPU 417-4H-AL' (S7 program adı / rack-slot / station tipi yok); doğrulanmamışsa '-'."""
    if lk is None or not verified:
        return "-"
    return f"{lk.label} · {lk.cpu_name}" if getattr(lk, "cpu_name", "") else lk.label


SPECIAL_SUMMARY_NUMBERS = 15   # özet satırında listelenen block numarası sayısı


def _special_rows_of(inv, info) -> list[list]:
    """Bir block klasörünün 'Bloklar' satırları (inv.special_spans ile)."""
    for _proj, path, s, e in getattr(inv, "special_spans", None) or []:
        if path == info.path:
            return inv.special_blocks[s:e]
    return []


def _special_rows_current(inv, stale: set) -> list[list]:
    """Eski kopyalar hariç 'Bloklar' satırları (Mevcut durum sayımı; 'Bloklar' özet sayfası ile aynı küme)."""
    spans = getattr(inv, "special_spans", None) or []
    if not spans:
        return list(getattr(inv, "special_blocks", None) or [])
    return [r for proj, _p, s, e in spans if proj not in stale for r in inv.special_blocks[s:e]]


def _special_summary(cats: Counter, nums: dict) -> list[list]:
    """'Bloklar' özet satırları: Kategori · Adet · Block numaraları (_cat_order sırası)."""
    order = _cat_order()
    out = []
    for cat in sorted((c for c in cats if cats[c]), key=lambda c: (order.get(c, 99), c)):
        seen = list(dict.fromkeys(nums.get(cat, [])))
        txt = ", ".join(seen[:SPECIAL_SUMMARY_NUMBERS]) + (f" +{len(seen) - SPECIAL_SUMMARY_NUMBERS}"
                                                           if len(seen) > SPECIAL_SUMMARY_NUMBERS else "")
        out.append([cat, cats[cat], txt])
    return out


SPECIAL_DETAIL_HEADERS = ["Library (author)", "Dil", "Block'lar", "Nerede"]
BLOCK_DATES_HEADER = "Block tarihleri"
LIBRARY_KIND_HEADER = "Library türü"


def _date_span(stamps) -> str:
    """'2019-03-04 – 2021-06-01' (en eski – en yeni block değişikliği); tek gün ise o gün; hiç tarih yoksa ''."""
    ds = sorted(s.strftime("%Y-%m-%d") for s in stamps if s is not None)
    if not ds:
        return ""
    return ds[0] if ds[0] == ds[-1] else f"{ds[0]} – {ds[-1]}"
NO_HEADER_AUTHOR = "(header'sız)"
_KIND_RANK = {"FB": 0, "FC": 1, "SFB": 2, "DB": 3, "OB": 4}


def _where_sort(w: str) -> tuple:
    return w.endswith("(library)"), w.lower()


def _special_detail_rows(detail: list, stamps: list | None = None) -> list[list]:
    """TOPLU 'Blok detayı': (author, dil) başına tek satır; Block'lar = o author'un TÜM AS / projelerindeki block'ların
    birleşimi (her block bir kez, kesme yok), Nerede = block'ların bulunduğu AS / proje adları.
    detail öğesi: (nerede, author, dil, (tür, no), 'FB1990 ad'). stamps (detail ile paralel, datetime | None) verilmişse ve
    en az bir tarih varsa sona 'Block tarihleri' (en eski – en yeni) sütunu eklenir."""
    groups: dict[tuple, dict] = {}
    use_ts = bool(stamps) and len(stamps) == len(detail) and any(s is not None for s in stamps)
    for i, (where, author, lang, key, text) in enumerate(detail):
        g = groups.setdefault(((author or "").strip(), (lang or "").strip()), {"blocks": {}, "where": set(), "ts": {}})
        g["blocks"][(key, text)] = key
        g["where"].add(where)
        if use_ts and stamps[i] is not None:
            g["ts"][(where, key)] = stamps[i]
    res = []
    for (author, lang), g in sorted(groups.items(), key=lambda kv: (not kv[0][0], kv[0][0].lower(), kv[0][1])):
        items = sorted(g["blocks"], key=lambda kt: (_KIND_RANK.get(kt[0][0], 9), kt[0][1] if isinstance(kt[0][1], int) else -1,
                                                    kt[1]))
        row = [author or NO_HEADER_AUTHOR, lang, " · ".join(t for _, t in items),
               ", ".join(sorted(g["where"], key=_where_sort))]
        if use_ts:
            row.append(_date_span(g["ts"].values()))
        res.append(row)
    return res


def _count_cell(counts: dict) -> str:
    """'FB 45 · FC 32 · DB 3' (sıfırlar yok)."""
    out = [f"{k} {counts[k]}" for k in ("FB", "FC", "DB", "OB") if counts.get(k)]
    return " · ".join(out) or "-"


def _blocks(src: Source, d: DiscoveryResult, inv: Inventory, log) -> dict[str, set[int]]:
    """Kompakt block envanteri: dolu klasör başına bir satır + sadece dikkat edilecek block'lar tek tek (standart library'ler sayı)."""
    from .analyze import _project_dir
    folders = Sheet("Block klasörleri", ["Proje", "AS", "Block sayısı", "Library'ler", "Dikkat edilecek block"])
    folder_paths: list[str] = []
    chart_cells: list[str] = []                      # folders.rows ile paralel; hiç ES_MAP kaydı yoksa sütun eklenmez
    unknown_auth: set = set()
    special = Sheet("Bloklar", ["Proje", "Klasör / AS", "Kategori", "Tür", "No", "İsim", "Author", "Dil",
                                     "Instance sayısı"],
                    note="Upgrade'de dikkat edilecek block'lar (kategori sütunu): custom (integratör), tanınmayan author, "
                         "header'sız, Siemens kalıbına uymayan şifreli block; Siemens library'lerinden ayrı işlem gerektirenler "
                         "(Modbus / Siemens add-on, haberleşme, Logic Matrix, SFC, F-System, PCS 7 Library V7.1). Header'sız block "
                         "adı '(symbol)' = projenin symbol table'ından.")
    bm = _resolve_blockmap(src, d, inv)
    names = Counter(Path(i.project).name for i in d.block_folders)
    unv_authors: set = set()
    all_cats: Counter = Counter()
    all_nums: dict = {}
    detail: list = []
    detail_ts: list = []                             # detail ile paralel block zaman damgası
    lib_kinds: dict[int, str] = {}                   # folders.rows indeksi -> library türü metni
    no_as: list[str] = []
    ob_only: list[str] = []
    spans = []                                       # [(info, bf, ilk satır, son satır)] -> çağıran sütunu
    modbus_found: list = []                          # [(AS etiketi, info, Modbus kategorili satırlar)] -> 'Modbus' sayfası
    stale, _ = _stale_dirs(inv)                      # 'Mevcut durum' ile aynı kural: eski kopyalar özet sayımına girmez
    for i, info in enumerate(d.block_folders, 1):
        if info.is_empty:
            continue
        pname = Path(info.project).name
        proj = pname if names[pname] < 2 or info.project == "-" else info.project   # aynı isimli kopyalar ayrışsın
        lk = bm.for_folder(info.path)
        as_lab = _as_short(lk, _verified(lk))
        label = lk.label if _verified(lk) else info.label          # kısa etiket (station / S7 program adı)
        if lk is None and not info.is_library:        # library (.s7l) projesi AS değil: bağlantı sorulmaz
            no_as.append(proj)
        log(f"[{i}/{len(d.block_folders)}] {info.path} ({info.n_records} kayıt)")
        try:
            if info.dbt:
                src.materialize(info.dbt)
            bf = parse_subblk(src.materialize(info.dbf), progress=lambda n, t: log(f"  {n}/{t}"))
        except Exception as e:  # noqa: BLE001
            inv.warnings.append(f"{info.path}: okunamadı ({e})")
            folders.rows.append([proj, as_lab, "", f"HATA: {e}", ""])
            chart_cells.append("")
            inv.folder_rows.append((_project_dir(info), label, lk.station_name if lk else "", lk.program_name if lk else "", False))
            inv.folder_dbf.append(info.dbf)
            folder_paths.append(info.path)
            continue
        if _is_h_spare_program(info, bf, d, bm):
            inv.ob_only_n += 1
            ob_only.append(proj)   # H station yedek CPU'sunun yalnız OB içeren S7 programı: AS ikinci kez listelenmez
            continue
        old_copy = info.project in stale        # aynı projenin eski kopyası: satırlar sayfada, özet sayımında yok
        # library projesi (.s7l): satırları sayfada, özet sayımına girmez (rapor custom toplamıyla aynı kural)
        no_sum = old_copy or getattr(info, "is_library", False)
        where = label + (" (library)" if info.is_library and not label.endswith("(library)") else "")
        n_detail = len(detail)
        rows, cats, unk = _special_rows(bf, proj, label, _folder_symbols(src, d, bm, info),
                                        None if no_sum else all_nums, None if old_copy else detail, where,
                                        None if old_copy else detail_ts)
        if info.is_library and bf.counts:
            lk_kind = subblk.library_kind(bf, Path(info.project).name)
            lib_kinds[len(folders.rows)] = subblk.LIBRARY_KIND_TEXT[lk_kind]
            inv.library_kinds[info.path] = lk_kind           # dahili sınıf (subblk.LIB_*); kullanıcıya metin sütunu gider
        inv.detail_paths += [info.path] * (len(detail) - n_detail)
        if not no_sum:
            all_cats.update(cats)
            unknown_auth |= unk
        inv.special_spans.append((info.project, info.path, len(special.rows), len(special.rows) + len(rows)))
        folders.rows.append([proj, as_lab, _count_cell(bf.counts), _library_cell(bf, unv_authors),
                             _attention_cell(cats)])
        chart_cells.append(_chart_cell(bf))
        inv.folder_rows.append((_project_dir(info), label, lk.station_name if lk else "", lk.program_name if lk else "", bool(bf.counts)))
        inv.folder_dbf.append(info.dbf)
        for n in subblk.chart_counters(bf).get("notes", ()):
            inv.warnings.append(f"{info.path}: {n}")
        folder_paths.append(info.path)
        spans.append((info, bf, len(special.rows), len(special.rows) + len(rows)))
        special.rows += rows
        if not old_copy:
            mb = [r for r in rows if r[2] == subblk.CAT_MODBUS]
            if mb:
                modbus_found.append((label, info, mb))
        if not bf.memo_available:
            inv.warnings.append(f"{info.path}: SUBBLK.DBT yok -> instance sayıları boş")
        if bf.unresolved_instances:
            inv.warnings.append(f"{info.path}: {bf.unresolved_instances} instance referansı çözülemedi")
        if bf.bad_records:
            inv.warnings.append(f"{info.path}: {bf.bad_records} SUBBLK kaydı okunamadı (atlandı)")
        inv.block_data.append((info, bf))
    _confirm_author_versions(inv, unv_authors)
    if ob_only:
        folders.note = ((folders.note + " ") if folders.note else "") + (
            f"H station yedek CPU programı (küçük, FB / FC yok) listelenmedi: {_short_list(sorted(set(ob_only)), 8)}.")
    if no_as:
        inv.add_confirm("Block klasörü ↔ AS", f"{len(no_as)} block klasörünün (proje: {_short_list(sorted(set(no_as)), 8)}) "
                        "AS bağlantısı bulunamadı: HW Config export'u (.cfg) alın veya klasör ↔ AS eşlemesini proje "
                        "sahibinden isteyin", "Block klasörleri")
    # Tanınmayan author'lar teyit maddesi değil ('Bloklar' sayfasında yazılı; kullanıcı kararı, 2026-12-10)
    try:
        _caller_column(src, d, bm, inv, spans, log)
    except Exception as e:  # noqa: BLE001 - çağıran bilgisi opsiyonel; envanter devam eder
        inv.warnings.append(f"XUTILS çağrı ağacı okunamadı ({type(e).__name__}: {e})")
    inv.detail_items = list(detail)
    inv.special_blocks = list(special.rows)                      # tam liste (eski kopyalar dahil)
    inv.special_cats = Counter(all_cats)                         # Mevcut durum + özet sayfası sayımı (eski kopyalar hariç)
    summary = Sheet("Bloklar", ["Kategori", "Adet", "Block numaraları"], _special_summary(all_cats, all_nums),
                    note=special.note + (" Adet: aynı projenin eski kopyaları hariç (en yeni kopya sayılır)." if stale else ""))
    det_rows = _special_detail_rows(detail, detail_ts)
    dated = bool(det_rows) and len(det_rows[0]) > len(SPECIAL_DETAIL_HEADERS)
    inv.detail_ts = list(detail_ts)
    det = Sheet("Blok detayı", list(SPECIAL_DETAIL_HEADERS) + ([BLOCK_DATES_HEADER] if dated else []), det_rows,
                widths=[22, 8, 90, 36] + ([24] if dated else []), wrap_cols=[2, 3])
    if lib_kinds:     # yalnız library (.s7l) klasörü varsa: 'Library türü' sütunu (AS satırları boş)
        folders.headers = list(folders.headers) + [LIBRARY_KIND_HEADER]
        for i, r in enumerate(folders.rows):
            r.append(lib_kinds.get(i, ""))
    if any(chart_cells):
        folders.headers = list(folders.headers) + ["CFC / SFC"]
        for r, cell in zip(folders.rows, chart_cells):
            r.append(cell)
    inv.sheets += [folders, summary, det]
    if modbus_found:
        try:
            inv.sheets.append(_modbus_sheet(src, modbus_found))      # satır yoksa boş sayfa (_order_sheets atar)
        except Exception as e:  # noqa: BLE001 - opsiyonel sayfa; envanter devam eder
            inv.warnings.append(f"Modbus sayfası oluşturulamadı ({type(e).__name__}: {e})")


def _caller_column(src: Source, d: DiscoveryResult, bm, inv: Inventory, spans: list, log) -> None:
    """XUTILS call tree (parsers.xutils): çağıran bilgisi varsa tek teyit maddesi (sütun yok; bilgi kesin değil).
    Analizdeki eşlemenin aynısı (map_sets_to_folders: ID zinciri, yoksa FB seti benzerliği)."""
    from types import SimpleNamespace
    from .parsers import xutils
    pdirs = sorted({p.rsplit("/", 1)[0] if "/" in p else "" for p in d.projects + d.libraries})
    sets = xutils.read_all(src, pdirs, progress=log)
    if not spans:
        return
    n_multi = sum(len(getattr(bf, "multi_instances", None) or {}) for _i, bf, _a, _b in spans)   # interface'ten okunan multi-instance
    shims = [SimpleNamespace(info=info, counts=bf.counts, fb_numbers=sorted(b.number for b in bf.blocks if b.kind == "FB"),
                             callers={}, fc_callers={}, callers_source="", callers_confidence="",
                             newest_block_ts=getattr(bf, "newest_block_ts", None))
             for info, bf, _a, _b in spans]
    xsets = []
    if sets:
        hit = xutils.map_sets_to_folders(sets, shims, bm)
        for sh in shims:
            xs = hit.get(sh.info.path.lower())
            if xs is not None:
                xutils.attach(sh, xs)
                xsets.append(xs)
    has_x = any(sh.callers or sh.fc_callers for sh in shims)
    if not has_x and not n_multi:
        return
    # Çağıran bilgisi: FB'lerin multi-instance çağrıları block interface'inden (kesin); FC / OB çağıranları XUTILS referans
    # verisinden (kesin değil: tarih / kapsam). Eski / düşük kapsamlı referans verisi çağıran bilgisi sayılmaz.
    parts = []
    notes = [xs.quality_note() for xs in xsets if xs.quality_note()]
    if has_x and not notes:
        g = [xs.generated_datetime() for xs in xsets if xs.generated_datetime()]
        covs = [xs.coverage for xs in xsets if xs.coverage is not None]
        meta = ", ".join(x for x in ((f"{max(g):%Y-%m-%d}" if g else ""), (f"kapsam %{round(min(covs) * 100)}" if covs else "")) if x)
        parts.append("referans verisinden okundu" + (f" ({meta})" if meta else "") + ", kesin değil")
    elif notes:
        parts.append("referans verisinden alınamadı (" + notes[0] + ")")
    else:
        parts.append("backup'tan okunamadı")
    if n_multi:
        parts.append(f"FB multi-instance çağrıları block interface'inden okundu ({n_multi} block)")
    # tek cümle: ne yapılacak + neden (FC / OB çağıranı kaynağı)
    inv.add_confirm("Çağıran block'lar", "FC / OB çağıranları için SIMATIC Manager'da Cross-reference (Extras > Reference Data) ile "
                    f"kontrol et ({'; '.join(parts)})", "Bloklar")


def _programs(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """S7 program -> block klasörü -> CPU -> station (blockmap ID zinciri). Ayrı sayfa yok: sonuç 'Block klasörleri'
    sayfasının "AS / S7 program" sütununda (`inv.folder_as`); burada sadece zincir (ve blockmap_tanisi) garanti edilir."""
    _resolve_blockmap(src, d, inv)


def _symbols(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    sh = Sheet("Semboller", ["Proje", "Sembol", "Operand", "Veri tipi", "Yorum"],
               note="YDBs/SYMLIST.DBF (backup içi) ve .asc export'ları")
    pdirs = _proj_dirs(d)
    chk = Sheet("Sembol kontrolleri", ["Proje", "Kontrol", "Değer", "Detay", "Güven"],
                note="Çift operand / çift sembol adı / alan bazında adres aralığı. Bit-word çakışması (M10.0 - MW10) "
                     "kontrol edilmez.")
    for rel in d.symbol_tables + d.symbol_exports:
        try:
            p = src.materialize(rel)
            if rel.lower().endswith(".dbf"):
                rows, _ = read_symlist_all(p)
            else:
                rows = read_symbol_asc_all(p)
        except Exception as e:  # noqa: BLE001
            inv.warnings.append(f"Symbol table okunamadı: {rel} ({e})")
            continue
        proj = Path(owner_project(rel.rsplit("/", 1)[0], pdirs)).name
        for r in rows:
            sh.rows.append([proj, r["symbol"], r["operand"], r["datatype"], r["comment"]])
        st = symbol_stats(rows)
        chk.rows.append([proj, "toplam sembol", st["total"], "", ""])
        for area, (n, lo, hi) in st["areas"].items():
            chk.rows.append([proj, "adres aralığı", f"{area}: {n}", f"{lo} … {hi}", ""])
        for op, syms in st["dup_operand"].items():
            chk.rows.append([proj, "aynı operanda birden fazla sembol", op, ", ".join(syms[:5]), "KANIT"])
        for sym, n in st["dup_symbol"].items():
            chk.rows.append([proj, "aynı sembol adı birden fazla satırda", sym, f"{n} satır", "KANIT"])
        if st["unparsed"]:
            chk.rows.append([proj, "tanınmayan operand", st["unparsed"], "", "-"])
    inv.symbol_sheets = [s for s in (sh, chk) if s.rows]     # semboller.xlsx (envanter sayfası değil)


def _os(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """Her OS projesi tek satır (dosya listesi yok). Rol isimden; isimden client görünen ama arşivi olan = server."""
    from .analyze import os_role
    from .parsers.wincc import archive_files
    from .parsers.wincc import list_os_entries
    sh = Sheet("OS projeleri", ["OS", "Rol", "Yer", "Multiproject", "WinCC build", "Custom picture", "Son değişiklik"],
               note="Rol boş = son sayfadaki maddelere bakın. Klasör: "
                    + ", ".join(sorted({o.path.rsplit("/wincproj/", 1)[0] for o in d.os_projects})[:10]))
    for o in d.os_projects:
        in_es = o.project != "-"
        role = "library" if o.is_library else os_role(o.name)
        from_file = False
        if role in ("?", "client", "server"):
            file_role = _file_role(src, o)          # analyze ile aynı kural: dosyadan yüksek güvenli rol addan üstün
            if file_role:
                role, from_file = file_role, True
        if not from_file and role in ("?", "client"):
            arch = archive_files(src.entries, o.path, o.name)
            if arch.get("alg_tlg") or arch.get("segments"):
                role = "server (arşiv var)"
            elif role == "?":
                role = ""                                # rol belirlenemedi -> teyit listesi (ana sayfada rol yok)
        yer = "ES" if in_es else "OS PC kopyası"
        inv.os_rows.append((o, role, yer))
        if role == "client":
            try:
                inv.os_sigs[o.path] = client_signature(list_os_entries(src.entries, o.path))
            except Exception as e:  # noqa: BLE001 - imza yoksa grup 'yapı karşılaştırılamadı' der
                inv.warnings.append(f"{o.path}: OS dosya listesi okunamadı ({e})")
        sh.rows.append([o.name, role, yer, _mp_of(d, o.project) if in_es else "", wincc_build_label(o.wincc_build),
                        o.custom_pictures, str(o.newest_mtime or "").replace("T", " ")])
    inv.os_sheet = sh                                    # rol kanıtı (NetPro) sonrası _os_role_evidence günceller + teyit maddesini ekler
    inv.sheets.append(sh)


def _os_role_evidence(inv: Inventory) -> None:
    """Rolü addan çıkmayan OS projelerine analizle AYNI kanıtla (readiness.apply_role_evidence: NetPro PC station) rol atar;
    sonra hâlâ rolsüz kalanlar teyit listesine. Rapor ↔ envanter ↔ lisans aynı rol."""
    from types import SimpleNamespace
    from .readiness import ROLE_UNSURE_MARK, apply_role_evidence
    stale, _ = _stale_dirs(inv)
    ents = []
    for i, (o, role, yer) in enumerate(inv.os_rows):
        if o.project in stale or role in ("library", "reference"):
            continue
        # analyze._analyze_os ile aynı: rolü belirlenemeyen = client + 'rol proje adından belirlenemedi' notu
        ents.append((i, SimpleNamespace(info=o, role=role or "client", in_es=(yer == "ES"),
                                        role_note=ROLE_UNSURE_MARK if role == "" else "", role_source="", role_evidence="")))
    if inv.netpro is not None and any(not role for _o, role, _y in inv.os_rows):
        apply_role_evidence(SimpleNamespace(os_projects=[e for _i, e in ents], netpro=inv.netpro))
        for i, e in ents:
            if e.role_evidence:
                o, _r, yer = inv.os_rows[i]
                inv.os_rows[i] = (o, e.role, yer)
                sh = getattr(inv, "os_sheet", None)
                for row in (sh.rows if sh is not None else []):
                    if row[0] == o.name and row[2] == yer and not row[1]:
                        row[1] = e.role
    noroll = [o.name for o, role, _y in inv.os_rows if role == ""]
    if noroll:
        inv.add_confirm("OS projeleri", f"{len(noroll)} OS projesinin rolü proje adından belirlenemedi "
                        f"({_short_list(sorted(noroll), 8)}): rolü (server / client / standby) teyit edin", "OS projeleri")


def _file_role(src: Source, o) -> str:
    """OS rolü dosyadan (winccom/SETTINGS.OM ProjectType; analyze._analyze_os ile aynı kural): yalnız yüksek güvenle
    single/server -> 'server', client -> 'client'. Okunamazsa / düşük güvenliyse boş (ad kuralı kalır)."""
    from .parsers.wincc_role import read_role
    try:
        ev = read_role(src.entries, o.path, src.read_bytes)
    except Exception:  # noqa: BLE001 - rol okuma hatası envanteri durdurmaz
        return ""
    if ev is not None and ev.confidence == "high" and ev.role in ("single", "server", "client"):
        return ev.role                           # single (ProjectType=1) ayrı: lisans / istasyon sayımı Single Station
    return ""


def _wincc_conn(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """WinCC Tag Management bağlantıları (OS .mdf): OS projesi | Bağlantı | Tür/Kanal. Boşsa sayfa yazılmaz."""
    from .parsers.wincc_conn import read_wincc_connections
    from .unknown import UnknownRecorder
    paths = [o.path for o in d.os_projects if not o.is_library]
    if not paths:
        return
    conns = read_wincc_connections(src, UnknownRecorder(), paths)
    if conns:
        inv.sheets.append(Sheet("WinCC bağlantıları", ["OS projesi", "Bağlantı", "Tür/Kanal"],
                                sorted([[c.os_project, c.name, c.channel] for c in conns]), widths=[28, 36, 28]))


# --- OS detayı (parsers.os_detail) + Lisans / PO ---------------------------------------------------------------------------

OS_EXTRA_HEADERS = ["Picture boyutu", "Diller", "Bağlantı", "Time sync", "Picture tree", "Custom script"]
OS_SHEET_WIDTHS = [22, 16, 16, 26, 14, 14, 18, 30, 30, 34, 24, 26, 30]    # OS projeleri: 7 mevcut + OS_EXTRA_HEADERS sütunları
OS_DETAIL_SHEET = "OS detayı"
OS_DETAIL_HEADERS = ["OS", "Konu", "Değer", "Durum", "Not"]
_CONN_LABELS = (("named", "named"), ("tcpip", "TCP/IP"), ("industrial_ethernet", "Industrial Ethernet"), ("opc", "OPC"),
                ("s7_1200_1500", "S7-1200/1500"), ("profibus", "PROFIBUS"), ("system_info", "System Info"),
                ("diğer", "diğer"), ("kanal çözülemedi", "kanalı çözülemedi"))
_STATUS_TEXT = {"FOUND": "Okundu", "PARTIAL": "Kısmen okundu", "NOT_PARSABLE": "Okunamadı", "NOT_IN_BACKUP": "Backup'ta yok"}


def _st(det, key: str) -> str:
    s = det.status.get(key)
    return s.status if s is not None else "NOT_PARSABLE"


def _plain_reason(fs) -> str:
    """Okunamayan alanın düz metin nedeni (neden sınıfı harfi kullanıcıya gösterilmez)."""
    c = getattr(fs, "reason_class", "")
    note = (getattr(fs, "note", "") or "").lower()
    if c == "B" or fs is None:
        return "biçim çözülemedi"
    if c == "A":
        return "backup'ta bulunamadı"
    if c == "C":
        if "paket" in note:
            return "pakete girmiyor"
        if "sınır" in note:
            return "dosya boyutu sınırı aşıldı"
        if " yok" in note:
            return "backup'ta bulunamadı"
        return "kısmen okunabildi"
    return "normalde proje backup'ında saklanmaz"


def _res_cell(det) -> str:
    """'1920x847 · 5, 1680x839 · 1'; yalnız okunduysa, kısmi ise okunan sayı eklenir, okunamadıysa '-'."""
    st = _st(det, "resolution")
    if st == "FOUND" and not det.pdl.get("custom"):
        return "yok"                                    # custom picture yok
    if not det.resolution or st not in ("FOUND", "PARTIAL"):
        return "-"
    txt = ", ".join(f"{k} · {v}" for k, v in det.resolution.most_common())
    if st == "PARTIAL":
        txt += f" ({sum(det.resolution.values())}/{det.pdl.get('custom', 0)} picture okundu)"
    return txt


def _conn_cell(det) -> str:
    """'named 3 · TCP/IP 1 · OPC 11'; bağlantı yoksa 'yok', okunamadıysa '-'."""
    if _st(det, "connections") not in ("FOUND", "PARTIAL"):
        return "-"
    parts = [f"{lab} {det.connections[k]}" for k, lab in _CONN_LABELS if det.connections.get(k)]
    return " · ".join(parts) if parts else "yok"


def _time_sync_text(det) -> str:
    if _st(det, "time_sync") not in ("FOUND", "PARTIAL"):
        return "-"
    t = det.time_sync or {}
    if not t.get("configured"):
        return "kayıt yok"
    parts = ["aktif" if t.get("active") else "devre dışı"]
    parts += [f"{k} {n}" for k, n in sorted((t.get("devices") or {}).items())]
    if t.get("third_party"):
        parts.append("3rd party sync")
    return " · ".join(parts)


def _lang_text(det) -> str:
    if _st(det, "languages") not in ("FOUND", "PARTIAL") or not det.languages:
        return "-"
    return ", ".join(det.languages) + (f" (varsayılan {det.default_language})" if det.default_language else "")


def _tree_cell(det) -> str:
    """'n picture; custom k/m' (+ PH picture nesnesi); picture tree yoksa 'yok', okunamadıysa '-'."""
    if _st(det, "picture_tree") not in ("FOUND", "PARTIAL"):
        return "-"
    pt = det.picture_tree
    if not pt:
        return "yok"
    return f"{pt.get('pictures', 0)} picture; custom {pt.get('custom_in_tree', 0)}/{pt.get('custom_total', 0)}"


def _script_cell(det) -> str:
    """'Pas 1 · fct 1 · bmo 1 · bac 1' (custom) + doğrulanmışsa 'PDL içi n'; hiç yoksa 'yok', okunamadıysa '-'."""
    s = det.scripts
    if not s or _st(det, "scripts") not in ("FOUND", "PARTIAL"):
        return "-"
    parts = [f"{lab} {s.get(k, 0)}" for lab, k in (("Pas", "c_action_custom"), ("fct", "c_function"), ("bmo", "vbs_module"),
                                                    ("bac", "vbs_action")) if s.get(k, 0)]
    if _st(det, "embedded") == "FOUND" and det.embedded.get("any"):
        parts.append(f"PDL içi {det.embedded['any']}")
    return " · ".join(parts) if parts else "yok"


def os_extra_cells(det) -> list[str]:
    """'OS projeleri' sayfasının yeni sütunları (OS_EXTRA_HEADERS sırasıyla); detay okunamadıysa '-'."""
    if det is None:
        return ["-"] * len(OS_EXTRA_HEADERS)
    lang = ", ".join(det.languages) if _st(det, "languages") in ("FOUND", "PARTIAL") and det.languages else "-"
    return [_res_cell(det), lang, _conn_cell(det), _time_sync_text(det).replace("kayıt yok", "yok"), _tree_cell(det), _script_cell(det)]


def _os_po_rows(inv: Inventory, o) -> list[tuple[str, str]]:
    """Bu OS projesinin Info.LicCount değerleri: [(Konu, Değer)] (yoksa boş)."""
    po = getattr(inv, "po", None)
    if po is None:
        return []
    pref = (o.path.rstrip("/") + "/") if o.path else ""
    out = []
    for rel, (n, _mt) in sorted((getattr(po, "os_po_by_project", None) or {}).items()):
        if (not pref or rel.startswith(pref)) and n:
            out.append(("OS RT PO (Info.LicCount)", str(n)))
    for rel, (a, lt, _mt) in sorted((getattr(po, "os_archive_by_project", None) or {}).items()):
        if (not pref or rel.startswith(pref)) and (a or lt):
            out.append(("Archive tag (Info.LicCount)", f"{a + lt} ({a} + {lt} long time)"))
    return out


def os_detail_rows(det, inv: Inventory | None = None, o=None) -> list[list[str]]:
    """Bir OS projesinin 'OS detayı' satırları: [Konu, Değer, Durum, Not]. Durum düz metin (Okundu / Kısmen okundu / Okunamadı /
    Backup'ta yok); Okunamadı / Backup'ta yok için Not = 'Dış girdi gerekli: <neden>'. Değerlerde müşteri adı yok."""
    rows: list[list[str]] = []

    def add(label: str, value: str, key: str, stat_override: str = "") -> None:
        fs = det.status.get(key)
        stat = stat_override or (fs.status if fs is not None else "NOT_PARSABLE")
        note = f"Dış girdi gerekli: {_plain_reason(fs)}" if stat in ("NOT_PARSABLE", "NOT_IN_BACKUP") else ""
        rows.append([label, value or "-", _STATUS_TEXT[stat], note])

    p = det.pdl
    add("Picture (PDL)", (f"toplam {p.get('total', 0)} · custom {p.get('custom', 0)} · faceplate "
                          f"{p.get('faceplate', 0) + p.get('f_faceplate', 0)} · typicals {p.get('typicals', 0)} · "
                          f"sistem {p.get('system', 0)}") if p else "-", "pdl")
    add("Picture boyutu (custom picture)", _res_cell(det), "resolution")
    e = det.embedded
    n_c = p.get("custom", 0) if p else 0
    if _st(det, "embedded") == "FOUND":
        emb = (f"C action {e.get('c', 0)} · VBS {e.get('vbs', 0)} · toplam {e.get('any', 0)} / {n_c} custom picture"
               if n_c else "custom picture yok")
    elif e:
        emb = f"doğrulanamadı ({e.get('examined', 0)}/{n_c} custom picture incelendi)"
    else:
        emb = "-"
    add("PDL içi script (custom picture)", emb, "embedded")
    s = det.scripts
    add("Custom script dosyaları", (f"C action (Pas) {s.get('c_action_custom', 0)} · C fonksiyon (fct) {s.get('c_function', 0)} · "
                                    f"VBS modül (bmo) {s.get('vbs_module', 0)} · VBS action (bac) {s.get('vbs_action', 0)}"
                                    f" · standart Pas {s.get('c_action_std', 0)}") if s else "-", "scripts")
    if det.saved_with:
        n_saved = sum(det.saved_with.values())               # okunan custom picture sayısı (hepsi okunduysa tam)
        add("PDL'leri son kaydeden WinCC sürümü", ", ".join(f"{k} · {v}" for k, v in det.saved_with.most_common())
            + ("" if n_saved >= n_c else f" ({n_saved}/{n_c} picture okundu)"), "resolution",
            "FOUND" if n_saved >= n_c else "PARTIAL")
    add("Bağlantılar (named / TCP/IP / OPC)", _conn_cell(det), "connections")
    add("Proje dilleri", _lang_text(det), "languages")
    if det.languages_filled:
        rows.append(["Proje dili (metni dolu)", ", ".join(det.languages_filled), "Okundu", ""])
    if det.tags:
        t = det.tags
        add("Tag (WinCC)", f"iç {t.get('internal', 0)} · dış {t.get('external', 0)} · toplam {t.get('total', 0)}"
            + (f" · bağlantısı çözülemeyen {t['unresolved']}" if t.get("unresolved") else ""), "tags")
    if det.alarm_by_class or det.alarm_priorities:
        add("Alarm sınıf / öncelik",
            "class " + (", ".join(f"{k}: {v}" for k, v in det.alarm_by_class.items()) or "-")
            + " · öncelik " + (", ".join(f"{k}: {v}" for k, v in det.alarm_priorities.items()) or "-"), "alarm")
    if det.alarm_languages:
        rows.append(["Alarm metin dilleri", ", ".join(det.alarm_languages), "Okundu", ""])
    add("Time synchronization (OS)", _time_sync_text(det), "time_sync")
    add("AS saat senkronizasyonu (CPU / CP)", "-", "as_time_sync")
    pt = det.picture_tree
    add("Picture tree", (f"{pt.get('pictures', 0)} picture · derinlik {pt.get('depth', 0)} · custom picture'ın "
                         f"{pt.get('custom_in_tree', 0)}/{pt.get('custom_total', 0)}'i ağaçta") if pt else _tree_cell(det), "picture_tree")
    ph = pt.get("ph_picture_links") if pt else None
    if ph is not None:
        same = "sayılar eşit" if ph == pt.get("pictures", 0) else "sayılar farklı"
        add("Picture tree ↔ Plant Hierarchy", f"picture tree {pt.get('pictures', 0)} · PH picture nesnesi {ph} ({same})",
            "picture_tree_ph")
    elif pt:
        add("Picture tree ↔ Plant Hierarchy", "-", "picture_tree_ph")
    f = det.faceplates
    if f:
        add("Faceplate PDL", f"APL {f.get('apl', 0)} · F {f.get('f', 0)} · Logic Matrix {f.get('lm', 0)} · SFC {f.get('sfc', 0)} · "
            f"diğer {f.get('other', 0)} · custom faceplate {f.get('custom', 0)} (custom FB adıyla tam eşleşen)", "faceplates")
    a = det.alarm
    add("Alarm Logging", " · ".join(f"{lab} {a[k]}" for k, lab in (("classes", "class"), ("types", "type"), ("groups", "group"),
                                                                  ("blocks", "block"), ("messages", "message")) if k in a) or "-", "alarm")
    ar = det.archive
    add("Archive / rapor", " · ".join(f"{lab} {ar[k]}" for k, lab in (("pv_archives", "process value archive"), ("cycles", "cycle"),
                                                                      ("archive_tags", "archive tag (Tlg.mdf)"),
                                                                      ("user_archives", "user archive"), ("report_jobs", "report job"))
                                      if k in ar) or "-", "archive")
    u = det.users
    add("User Administrator", " · ".join(f"{lab} {u[k]}" for k, lab in (("users_groups", "kullanıcı + grup"), ("users", "kullanıcı"),
                                                                       ("groups", "grup"), ("areas", "area"),
                                                                       ("permissions", "permission")) if k in u) or "-", "users")
    o_ = det.options
    names = [lab for k, lab in (("web_navigator", "Web Navigator"), ("opc_da_config", "OPC DA"), ("redundancy_data", "Redundancy"),
                                ("lifebeat", "Lifebeat"), ("block_icon_migration", "Block icon migration")) if o_.get(k)]
    add("Opsiyon dosyaları", ", ".join(names) if names else "yok", "options")
    add("Runtime başlangıç listesi", ", ".join(det.startup_apps) or "-", "startup")
    add("Ekran / monitör düzeni (OS Project Editor)", "-", "ssm_resolution")
    add("Başlangıç picture / runtime pencere ayarı", "-", "startup_picture")
    add("Picture metin dilleri", "-", "picture_text_languages")
    if inv is not None and o is not None:
        for label, val in _os_po_rows(inv, o):
            rows.append([label, val, "Okundu", ""])
    return rows


def _custom_fb_names_inv(inv: Inventory, stale: set) -> set[str]:
    """Custom FB header adları ('Bloklar' sayfasıyla aynı kategori; library projesi / eski kopya hariç)."""
    from .analyze import custom_fb_header_names
    blocks = []
    for info, _bf in inv.block_data:
        if info.project in stale or getattr(info, "is_library", False):
            continue
        blocks += [(r[3], r[4], str(r[5]), r[2]) for r in _special_rows_of(inv, info) if len(r) > 5]
    return custom_fb_header_names(blocks)


def _po(src: Source, d: DiscoveryResult, inv: Inventory, analysis=None) -> None:
    """Backup'tan PO (analizle aynı okuyucu `po_count.po_estimate`; analiz verildiyse onun sonucu, tekrar okunmaz)."""
    po = getattr(analysis, "po", None) if analysis is not None else None
    if po is None:
        from .parsers.po_count import po_estimate
        from .unknown import UnknownRecorder
        po = po_estimate(src, unknown=UnknownRecorder())
    inv.po = po


def po_summary_line(po, os_projects) -> str:
    """'AS RT PO: N (proje: n · ...) · OS RT PO: M · Archive tag: K'. Kaynak `licenses.po_from_backup` (rapor 'Lisans ihtiyacı' ile
    aynı hesap: AS RT PO = MELDOM instance toplamı, OS PO / archive tag = Info.LicCount); okunamayan '-'. Değer uydurulmaz."""
    from types import SimpleNamespace
    from . import licenses
    ns = SimpleNamespace(po=po, os_projects=[SimpleNamespace(info=o) for o in os_projects])
    bk = licenses.po_from_backup(ns)

    def part(key: str, label: str, per: list | None) -> str:
        b = bk.get(key)
        if not b:
            return f"{label}: -"
        txt = f"{label}: {b['qty']}"
        per = [(n, c) for n, c in (per or []) if c]
        if len(per) > 1 and sum(c for _n, c in per) == b["qty"]:
            txt += " (" + " · ".join(f"{n}: {c}" for n, c in per[:6]) + (" · …" if len(per) > 6 else "") + ")"
        return txt
    as_per = licenses.as_po_projects(po) if po is not None else []
    os_per = [(lb, n) for lb, n, _mt in (bk.get("os_po") or {}).get("per_project", [])]
    return " · ".join((part("as_rt_po", "AS RT PO", as_per),
                       part("os_po", "OS RT PO", os_per), part("archive_tags", "Archive tag", None)))


def _os_details(src: Source, d: DiscoveryResult, inv: Inventory, analysis=None) -> None:
    """Her OS projesi için os_detail: analizin okuduğu varsa o (tekrar okunmaz), yoksa burada (PH inv.plant_hier'den). 'OS projeleri'
    sayfasına yeni sütunlar eklenir, 'OS detayı' sayfası yazılır."""
    from .analyze import os_key
    from .parsers.os_detail import os_detail, os_project_dir, ph_project_dir
    prior = getattr(analysis, "os_details", None) or {}
    stale, _ = _stale_dirs(inv)
    names = _custom_fb_names_inv(inv, stale)
    for o in d.os_projects:
        if o.is_library:
            continue
        k = os_key(o)
        det = prior.get(k)
        if det is None:
            proj = os_project_dir(o.path)
            mine = [ph for _lab, rel, ph in inv.plant_hier if proj and ph_project_dir(rel) == proj]
            try:
                det = os_detail(src, o, ph=mine or None, read_ph=False, custom_fb_names=names)
            except Exception as ex:  # noqa: BLE001 - bir OS'un hatası diğerlerini durdurmaz
                inv.warnings.append(f"OS detayı okunamadı ({type(ex).__name__}): {o.name}")
                continue
            for n in det.notes:
                inv.warnings.append(f"OS detayı ({o.name}): {n}")
        inv.os_details[k] = det
    sh = inv.os_sheet
    if sh is not None and len(sh.rows) == len(d.os_projects):
        sh.headers = list(sh.headers[:7]) + OS_EXTRA_HEADERS
        sh.widths = list(OS_SHEET_WIDTHS)
        for row, o in zip(sh.rows, d.os_projects):
            row[:] = row[:7] + ([""] * len(OS_EXTRA_HEADERS) if o.is_library else os_extra_cells(inv.os_details.get(os_key(o))))
    rows: list[list] = []
    for o, role, yer in inv.os_rows:
        det = inv.os_details.get(os_key(o))
        if det is None:
            continue
        rows.append([o.name, " · ".join(x for x in (role, yer, wincc_build_label(o.wincc_build)) if x), "", "", ""])
        rows += [[""] + r for r in os_detail_rows(det, inv, o)]
    if rows:
        inv.sheets.append(Sheet(OS_DETAIL_SHEET, list(OS_DETAIL_HEADERS), rows, widths=[26, 40, 74, 16, 46], wrap_cols=[2, 4],
                                note="Her OS projesi için: proje adı satırı, altında konu / değer. Okunamayan alanlar için gereken dış girdi "
                                     "Not sütununda."))


def wincc_build_label(build: str) -> str:
    """'V07.03.20.04' -> aynen; 'Vxx.00.00.00' (.00.00 ile biten: format dizisi olabilir) veya boş -> '' (hücre boş kalır)."""
    if not build or build.endswith(".00.00"):
        return ""
    return build


def client_signature(listing: dict) -> frozenset:
    """Client yapı imzası = OS dosyalarının İSİM seti (<pc>/ bilgisayar adı klasörü ve '@' ile başlayan sistem / faceplate
    dosyaları hariç; boyut farkı imzaya girmez). TEK tanım: analyze._analyze_os client grupları da bunu kullanır
    (envanter ve rapor aynı grup sayısını / farkı yazar)."""
    return frozenset(r for r in listing if not r.startswith("<pc>/") and not r.rsplit("/", 1)[-1].startswith("@"))


# Yapı tanısında açık yazılan (müşteriye özgü olmayan) STEP 7 / WinCC klasör adları
KNOWN_DIRS = {"ombstx", "offline", "online", "homsave7", "s7hstatx", "s7hk31ax", "s7hkcomx", "ydbs", "global", "xutils", "s7asrcom", "s7cfc",
              "s7wb53ax", "s7netze", "s7nfrdbx", "s7nfrdb", "s7nfrsbx", "s7nfrsb", "s7ncfgx", "s7ncfg", "dbmhdbx", "hrs",
              "s7hk41ax", "s7hkdmax", "s7hkimdx", "s7pfaxdb", "subblk", "wincproj", "gracs", "scriptlib", "scriptact",
              "pas", "opc", "library", "text", "prt", "cfcdata", "chartsfc", "apilog", "s7fcpnx", "s7obbsx", "amobjs",
              "ssdb", "tmp", "sfcdata", "s7topdb", "s7techx", "s7pdiagx", "s7mdb"}


def mask_path(rel: str) -> str:
    """Son 3 seviye; bilinen klasör adları açık, hex -> <hex>, sayı -> <n>, diğerleri (proje/müşteri adı olabilir) -> <klasör>."""
    parts = rel.split("/")[-3:]
    out = []
    for i, p in enumerate(parts):
        if i == len(parts) - 1:
            out.append(p.upper() if p.lower().endswith(".dbf") and len(p) <= 16 else "<dosya>")
        elif re.fullmatch(r"[0-9A-Fa-f]{8}", p):
            out.append("<hex>")
        elif p.isdigit():
            out.append("<n>")
        elif p.lower() in KNOWN_DIRS:
            out.append(p)
        else:
            out.append("<klasör>")
    return "/".join(out)


SLOW_STEP_SECONDS = 30.0


class _StepTimer:
    """Tanı adımı süresi: başlarken / biterken log satırı, 30 sn'den uzun adım için 'yavaş adım' notu (adlar sabit, müşteri verisi yok)."""

    def __init__(self, log=None):
        self.log = log or (lambda m: None)
        self.timings: list[tuple[str, float]] = []

    def step(self, name: str):
        return _StepCtx(self, name)

    def run(self, name: str, fn, *args):
        with self.step(name):
            return fn(*args)

    def section(self) -> list[str]:
        return ["", "## Tanı süreleri"] + [f"{n}: {s:.1f} sn" for n, s in self.timings]


class _StepCtx:
    def __init__(self, timer: _StepTimer, name: str):
        self.timer, self.name = timer, name

    def __enter__(self):
        import time
        self.t0 = time.monotonic()
        self.timer.log(f"  tanı: {self.name} başladı")
        return self

    def __exit__(self, *exc):
        import time
        dt = time.monotonic() - self.t0
        self.timer.timings.append((self.name, dt))
        self.timer.log(f"  tanı: {self.name} bitti ({dt:.1f} sn)")
        if dt > SLOW_STEP_SECONDS:
            self.timer.log(f"  tanı: yavaş adım: {self.name} ({dt:.1f} sn > {SLOW_STEP_SECONDS:.0f} sn)")
        return False


def diagnostics(src: Source, log=None) -> str:
    """Müşteri verisi içermeyen yapı raporu: DBF şemaları (alan adı/tip/uzunluk) + kayıt sayıları, dosya türleri."""
    timer = _StepTimer(log)
    lines = [f"PCS 7 backup yapı tanısı — pcs7_analyzer {__version__} — {datetime.now():%Y-%m-%d %H:%M}",
             "Bu dosya sadece yapı bilgisi içerir (dosya türleri, DBF alan adları, kayıt sayıları, kod dağılımları, "
             "block author kodları); sembol / block / proje adı YOKTUR.", ""]
    schemas: dict[tuple, list] = defaultdict(list)
    bad: list[str] = []
    with timer.step("DBF şemaları"):
        for e in src.entries:
            if not e.name.lower().endswith(".dbf"):
                continue
            pattern = mask_path(e.rel)
            try:
                head = src.read_head(e.rel, 8192)
                if len(head) < 32:
                    continue
                nrec = int.from_bytes(head[4:8], "little")
                hlen = int.from_bytes(head[8:10], "little")
                fields = []
                for i in range(32, min(hlen, len(head)) - 1, 32):
                    if head[i] == 0x0D:
                        break
                    fname = head[i:i + 11].split(b"\x00", 1)[0].decode("latin1", "replace")
                    tb = head[i + 11]
                    tch = chr(tb) if 0x20 <= tb < 0x7F else "?"
                    flen = (int.from_bytes(head[i + 16:i + 18], "little") if tch == "C"      # C alanı: uzunluk 2 bayt
                            else head[i + 16])
                    fields.append(f"{fname}:{tch}{flen}")
                key_name = e.name.upper() if len(e.name) <= 16 else "<dosya>.DBF"
                schemas[(key_name, tuple(fields))].append((pattern, nrec, e.size))
            except Exception as ex:  # noqa: BLE001 - tanı dosyasında sayılır
                bad.append(f"{pattern}: {type(ex).__name__}")
    lines.append(f"## DBF şemaları ({len(schemas)} farklı şema)")
    if bad:
        lines.append(f"Okunamayan DBF başlığı: {len(bad)} (" + ", ".join(sorted(set(bad))[:10]) + ")")
    for (name, fields), occ in sorted(schemas.items()):
        recs = [o[1] for o in occ]
        pats = sorted({o[0] for o in occ})
        lines.append(f"- {name}  ×{len(occ)} dosya, kayıt: min {min(recs)} / max {max(recs)} / toplam {sum(recs)}")
        lines.append(f"    konum: {', '.join(pats[:4])}{' …' if len(pats) > 4 else ''}")
        lines.append(f"    alanlar: {', '.join(fields)}")
    ext = Counter(Path(e.name).suffix.lower() for e in src.entries)
    lines += ["", "## Dosya türleri", ", ".join(f"{k or '(yok)'}: {n}" for k, n in ext.most_common())]
    s7h = [e for e in src.entries if e.name.lower().endswith(".s7h")]
    if s7h:
        lines += ["", f"## .s7h dosyaları: {len(s7h)} adet, boyut min {min(e.size for e in s7h)} / max {max(e.size for e in s7h)} byte"]
    lines += _format_probe(src, timer=timer)
    lines += timer.section()
    return "\n".join(lines) + "\n"


# Kod alanları (müşteri verisi değil: tip / dil / işlem kodları). FC 64 KB (runtime group) ve block tipi analizleri için.
_PROBE_FIELDS = {"CT": ("BLTYPEDAD", "BLTYPESON", "OPTYPE", "LANGDAD"), "BS": ("BLOCKTYPE", "LANGUAGE"),
                 "BAUSTEIN": ("TYP",), "SUBBLK": ("SUBBLKTYP", "PASSWORD", "BLKLANG", "USERNAME"), "XR": ("OPTYPE", "OPACCESS",
                 "BLOCKTYPE")}
_VER_TOKEN = re.compile(rb"V?\d{1,2}\.\d{2}\.\d{2}\.\d{2}")


def _format_probe(src: Source, max_records: int = 200_000, timer: _StepTimer | None = None) -> list[str]:
    """Format çözümü için sayısal tanı: kod alanlarının değer dağılımı, .mcp versiyon dizileri (isim / içerik yok)."""
    timer = timer or _StepTimer()
    out = ["", "## Kod alanı dağılımları (ilk dosya / tür, değerler kod; isim yok)"]
    done = set()
    with timer.step("Kod alanı dağılımları"):
        for e in src.entries:
            name = e.name.upper()
            kind = ("CT" if name.startswith("CT0") else "BS" if name.startswith("BS0") else "XR" if name.startswith("XR0")
                    else "BAUSTEIN" if name == "BAUSTEIN.DBF" else "SUBBLK" if name == "SUBBLK.DBF" else None)
            if not kind or not name.endswith(".DBF") or kind in done or e.size < 200:
                continue
            try:
                t = dbfread.DBF(str(src.materialize(e.rel)), encoding="latin1", char_decode_errors="replace",
                                ignore_missing_memofile=True)
                fields = [f for f in _PROBE_FIELDS[kind] if f in t.field_names]
                hist = {f: Counter() for f in fields}
                n = 0
                for rec in t:
                    for f in fields:
                        if f == "USERNAME" and str(rec.get("SUBBLKTYP")).strip() not in ("00008", "00012", "00014"):
                            continue                    # author: sadece OB/FC/FB ana kayıtları (library tanıma için)
                        hist[f][str(rec.get(f)).strip()[:8] or "(boş)"] += 1
                    n += 1
                    if n >= max_records:
                        break
                done.add(kind)
                out.append(f"- {kind} ({n} kayıt, {mask_path(e.rel)}):")
                for f, c in hist.items():
                    out.append(f"    {f}: " + ", ".join(f"{k}×{v}" for k, v in c.most_common(40)))
            except Exception as ex:  # noqa: BLE001 - tanı bölümü; hata metni yazılır
                out.append(f"- {kind}: okunamadı ({type(ex).__name__})")
    out += timer.run("SUBBLK.DBT memo formatı", _memo_format_probe, src)
    from . import probes
    # hw_probe'un bileşenleri (probes.hw_probe ile aynı çıktı / sıra) ayrı ayrı zamanlanır
    def _hw():
        try:
            return probes._hw_probe(src)
        except Exception as ex:  # noqa: BLE001
            return [f"- hw_probe: okunamadı ({type(ex).__name__})"]
    out += ["", "## hOmSave7 HW yapısı"] + timer.run("hw_probe", _hw)
    out += ["", "## NetPro bağlantıları (CONN)"] + timer.run("netpro_probe", probes.netpro_probe, src)
    for title, fn in (("CPU parametre memo", probes.cpu_param_probe), ("chart (DOTS / GEN)", probes.chart_probe),
                      ("Plant Hierarchy adayları", probes.ph_probe), ("S7 source yapısı (s7asrcom)", probes.source_probe),
                      ("CFC export / SCT", probes.cfc_sct_probe)):
        out += ["", f"## {title}"] + timer.run(title, fn, src)
    toks = Counter()
    with timer.step(".mcp versiyon dizileri"):
        for e in src.entries:
            if e.name.lower().endswith(".mcp") and e.size < 50_000_000:
                try:
                    raw = src.read_bytes(e.rel)
                    for t in set(_VER_TOKEN.findall(raw) + _VER_TOKEN.findall(raw.replace(b"\x00", b""))):
                        toks[t.decode("latin1")] += 1
                except Exception as ex:  # noqa: BLE001
                    out.append(f"- .mcp okunamadı ({type(ex).__name__})")
    out += ["", "## .mcp içindeki versiyon dizileri", ", ".join(f"{k}×{v}" for k, v in toks.most_common(20)) or "-"]
    # PCS 7 sürümü için WinCC dışı kaynak adayları (maskeli yol)
    out += ["", "## Proje dosyalarındaki sürüm yazıları (WinCC hariç)"] + timer.run("version_probe", probes.version_probe, src)
    # WinCC klasör yapısı (sadece sayı/kod, maskeli yol; derin / .mdf probe'ları bunun içinde)
    out += timer.run("wincc_probe", probes.wincc_probe, src)
    # Tag Management bağlantıları (.mdf): sayı + ham sabit bayt, ad / adres yok
    out += ["", "## WinCC bağlantıları (.mdf)"] + timer.run("wincc_conn_probe", probes.wincc_conn_probe, src)
    return out


def _memo_format_probe(src: Source) -> list[str]:
    """İlk dolu SUBBLK.DBT'nin header'ı (512 byte, akış yok): memo formatı + block boyutu (parsers.subblk.RawMemoFile
    kuralları: ofset 16 = 0x03 -> dBASE III / block 512; aksi dBASE IV, block boyutu ofset 20-21)."""
    for e in src.entries:
        if e.name.upper() != "SUBBLK.DBT" or e.size <= 512:
            continue
        try:
            head = src.read_head(e.rel, 512)
        except Exception as ex:  # noqa: BLE001 - tanı bölümü
            return [f"- SUBBLK.DBT memo formatı: okunamadı ({type(ex).__name__})"]
        if len(head) < 22:
            continue
        if head[16] == 0x03:
            fmt, bs = "dBASE III", 512
        else:
            bs = int.from_bytes(head[20:22], "little")
            fmt, bs = "dBASE IV", bs if 64 <= bs <= 32768 and bs % 64 == 0 else 512
        n = sum(1 for x in src.entries if x.name.upper() == "SUBBLK.DBT" and x.size > 512)
        return [f"- SUBBLK.DBT memo formatı: {fmt}, blok {bs} (header sürüm byte 0x{head[16]:02X}; ilk dosya, "
                f"{mask_path(e.rel)}; dolu DBT: {n})"]
    return ["- SUBBLK.DBT memo formatı: dolu SUBBLK.DBT yok"]


# ---------------------------------------------------------------------------
# Ana giriş ve çıktılar
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Mevcut durum: diğer sayfalardan tek bakışta özet (yazılım, library, hardware, OS). Yorum yok, kaynak var.
# ---------------------------------------------------------------------------

def _norm_name(x: str) -> str:
    return re.sub(r"[^a-z0-9]", "", x.lower())


_LIB_SKIP = {"custom", "custom/unknown", "CFC generated"}


def step7_label(used: str) -> str:
    """USED_S7_VERSIONS '5.5.4.9_10.1.0.1' -> 'STEP 7 V5.5 SP4'."""
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", used or "")
    if not m:
        return ""
    return f"STEP 7 V{m.group(1)}.{m.group(2)}" + (f" SP{m.group(3)}" if m.group(3) != "0" else "")


def _hw_line(items: Counter, extra: list[str]) -> str:
    """'CPU 410-5H V8.1 ×2, CP 443-1 V3.0 ×2; 14 IM, 53 modül, 2 GSD' — items: {(tür, mlfb, model, fw): n}."""
    from .hw_view import merge_items
    main: Counter = Counter()
    rest: Counter = Counter()
    for (kind, mlfb, model, fw), n in merge_items(items).items():
        if kind in ("CPU", "CP"):
            short = model or mlfb
            main[(0 if kind == "CPU" else 1, f"{short} {fw}".strip())] += (1 if n is None else n)
        elif kind in ("IM", "modül", "GSD"):
            rest[kind] += n or 0
    head = ", ".join(f"{t} ×{n}" if n > 1 else t for (_, t), n in sorted(main.items())) or "CPU bulunamadı"
    tail = ", ".join(f"{rest[k]} {k}" for k in ("IM", "modül", "GSD") if rest[k])
    return head + (f"; {tail}" if tail else "") + "".join(f"; {x}" for x in extra)


def _iface_tail(inv: Inventory, station: str, limit: int = 3) -> str:
    """' · Arayüz: DP, MPI/DP, PN-IO': station'ın subnet'e bağlı CPU / CP arayüz adları (NetPro S7Netze); veri yoksa ''."""
    n = getattr(inv, "netpro", None)
    if n is None or not hasattr(n, "station_interfaces"):
        return ""
    names: list[str] = []
    for i in n.station_interfaces(station):
        lab = i.interface or i.module
        if i.subnet_id is not None and lab and lab not in names:
            names.append(lab)
    if not names:
        return ""
    return " · Arayüz: " + ", ".join(names[:limit]) + (f" (+{len(names) - limit})" if len(names) > limit else "")


def _rack_ps_parts(items) -> list[str]:
    """Rack ve güç kaynağı (HW ağacında / export'ta okunduysa): ['Rack UR2', 'PS 405 10A ×2']; okunmadıysa boş liste.
    CPU üzerindeki arayüzler (DP / PN-IO portları) burada YOK: backup'ta MLFB'den kesin çıkmıyor."""
    from .hw_view import merge_items
    c: Counter = Counter()
    for (kind, mlfb, model, _fw), n in merge_items(items).items():
        if kind in ("Rack", "PS"):
            nm = _short_hw_name(kind, mlfb, model)
            if nm:
                label = f"Rack {nm}" if kind == "Rack" and not nm.lower().startswith("rack") else nm
                c[(0 if kind == "Rack" else 1, label)] += (n or 1)
    return [f"{t} ×{n}" if n > 1 else t for (_, t), n in sorted(c.items())]


def _short_hw_name(kind: str, mlfb: str, model: str) -> str:
    """Mevcut durum satırı için kısa ad: 'CPU 315-2 PN/DP', 'CP 342-5', 'IM 158-0AD01' (parantez açıklaması yok; Released
    açıklaması yoksa IM adı MLFB'den)."""
    from .mlfb_info import SRC_LIST, describe as _desc
    if kind == "IM" and _desc(mlfb)[1] != SRC_LIST:
        m = re.match(r"^6ES7 ?(\d{3})-(\w{5})", (mlfb or "").strip())
        if m:
            return f"IM {m.group(1)}-{m.group(2)}"
    name = re.sub(r"\s*\(.*?\)\s*$", "", model or "").strip()
    return name or mlfb


def _scan_line(items: Counter) -> str:
    """.s7h taramasından station satırı: 'CPU 315-2 PN/DP V3.2 · CP 342-5 ×3 · IM 158-0AD01 ×3 · 12 modül' (ham MLFB yok)."""
    from .hw_view import merge_items
    order = {"CPU": 0, "CP": 1, "IM": 2}
    named: Counter = Counter()
    modules = 0
    for (kind, mlfb, model, fw), n in merge_items(items).items():
        if kind in order:
            named[(order[kind], f"{_short_hw_name(kind, mlfb, model)} {fw}".strip())] += (1 if n is None and kind == "CPU" else n or 0)
        elif kind == "modül":
            modules += n or 0
    parts = [f"{t} ×{n}" if n > 1 else t for (_, t), n in sorted(named.items())]
    if modules:
        parts.append(f"{modules} modül")
    return " · ".join(parts) or "CPU bulunamadı"


def _os_detail(o, yer: str) -> str:
    mm = re.match(r"V0?(\d+)\.(\d\d)", o.wincc_build or "")
    wcc = ("" if (o.wincc_build or "").endswith(".00.00")
           else f"WinCC {int(mm.group(1))}.{int(mm.group(2))}" if mm else "")
    wcc = f"{wcc}; " if wcc else ""
    return (f"{o.name} ({yer}; {wcc}custom picture {o.custom_pictures}, VBS {o.vbs_modules} modül + "
            f"{o.vbs_actions} action, C action {o.c_actions})")


def _client_group_text(inv: Inventory, items: list) -> str:
    """[(OsProjectInfo, yer)] -> 'N proje (adlar) – yapıları aynı' | 'yapıları farklı: ...; ayrı: ad (+x / -y dosya)'.
    Yapı = dosya isim seti (client_signature); sadece referanstan (en kalabalık grup) farklı olanlar ayrı yazılır."""
    names = lambda lst: _short_list(sorted(o.name for o, _ in lst), 8)      # noqa: E731
    sigs = {o.path: inv.os_sigs.get(o.path) for o, _ in items}
    if any(s is None for s in sigs.values()):
        inv.add_confirm("OS client'lar", "Bazı OS client'ların dosya listesi okunamadı, yapıları karşılaştırılmadı "
                        f"({names(items)}): client projelerini eksiksiz (tüm dosyalarıyla) backup'a alın", "OS projeleri")
        return f"{len(items)} proje ({names(items)})"
    groups: dict = defaultdict(list)
    for it in items:
        groups[sigs[it[0].path]].append(it)
    if len(groups) == 1:
        return f"{len(items)} proje ({names(items)}) – yapıları aynı"
    ref = max(groups, key=lambda s: (len(groups[s]), len(s)))
    others = []
    for sig, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        if sig is ref:
            continue
        for o, _ in members:
            others.append(f"{o.name} (referansa göre +{len(sig - ref)} / -{len(ref - sig)} dosya)")
    return (f"{len(items)} proje ({names(items)}) – yapıları farklı: {len(groups[ref])} proje aynı yapıda; "
            f"ayrı: {', '.join(others)}")


def _join_names(names: list[str], n: int = 4) -> str:
    return ", ".join(names[:n]) + (f" (+{len(names) - n})" if len(names) > n else "")


def _os_state_rows(inv: Inventory, stale: set) -> list[list]:
    """Mevcut durum OS satırları rol bazlı gruplu (proje başına satır yok)."""
    by_role: dict = defaultdict(list)
    for o, role, yer in inv.os_rows:
        if o.project in stale or not role:          # rolü belirlenemeyen: ana sayfada yok (teyit listesinde)
            continue
        by_role[role].append((o, yer))
    titles = {"server": "OS server", "server (arşiv var)": "OS server", "standby": "OS standby", "es": "OS ES",
              "reference": "OS referans", "library": "OS library", "client": "OS client", "single": "OS single station"}
    merged: dict = defaultdict(list)
    for role, items in by_role.items():
        merged[titles.get(role, f"OS {role}")] += [(o, yer, role) for o, yer in items]
    rows = []
    for title in sorted(merged, key=lambda t: (t.startswith("OS client"), t)):
        items = merged[title]
        if title.startswith("OS client"):
            val = _client_group_text(inv, [(o, y) for o, y, _ in items])
        else:
            val = "; ".join(_os_detail(o, y) + (" [arşiv var]" if r == "server (arşiv var)" else "")
                            for o, y, r in sorted(items, key=lambda x: x[0].name))
            if len(items) > 1:   # index_page rol sayısını değerin başındaki 'N proje' ibaresinden okur
                val = f"{len(items)} proje: {val}"
            from .readiness import single_pcs         # OS nesneli server PC'si single listesinde yok (lisansla aynı kural)
            pcs = single_pcs(inv.pc_evidence) if inv.pc_evidence else []
            if title == "OS single station" and len(pcs) > len(items):
                val += f"; {len(pcs)} OS PC'sinde çalışıyor (PC station: {_join_names(pcs)})"
        rows.append(["OS", title, val])
    if inv.pc_evidence.get("ph"):
        rows.append(["OS", "Process Historian", "PC station: " + _join_names(inv.pc_evidence["ph"])])
    return rows


def _software(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """Installed Software + ALM license keys export'ları (backup içinde varsa). Anahtar / seri değerleri okunmaz."""
    from .parsers import alm_keys, installed_sw
    files = []
    for rel in getattr(d, "installed_sw_files", []):
        try:
            files.append((rel, src.read_bytes(rel)))
        except Exception as e:  # noqa: BLE001
            inv.warnings.append(f"{rel}: okunamadı ({type(e).__name__})")
    if files:
        sw = installed_sw.parse_many(files)
        if sw.items:
            inv.sw_installed = sw
    keys = None
    for rel in getattr(d, "alm_key_files", []):
        try:
            one = alm_keys.parse(src.read_bytes(rel), rel)
        except Exception as e:  # noqa: BLE001
            inv.warnings.append(f"{rel}: okunamadı ({type(e).__name__})")
            continue
        if keys is None:
            keys = one
        else:
            keys.extend(one)
    if keys is not None:
        inv.alm_keys = keys


def _installed_rows(inv: Inventory, rows: list[list]) -> None:
    """'Mevcut durum' yazılım satırları: kurulu STEP 7 / CFC / SFC / WinCC / PCS 7 (Installed Software export'u, PC-1 / PC-2
    etiketli), ALM lisans özeti (alan sınıfları; anahtar / seri değeri yok). Export yoksa tek teyit maddesi."""
    sw, alm = inv.sw_installed, inv.alm_keys
    if sw is not None:
        multi = len(sw.hosts) > 1
        pv = sw.pcs7_version()
        for i, r in enumerate(rows):
            if r[0] == "Yazılım" and r[1] == "PCS 7":
                if pv:
                    rows[i] = ["Yazılım", "PCS 7", pv[1]]
                break
        else:
            if pv:
                rows.append(["Yazılım", "PCS 7", pv[1]])
        if pv is None:
            inv.add_confirm("PCS 7 versiyonu", "Installed Software export'unda PCS 7 çekirdek paketlerinin sürümü tek değere inmedi: "
                            "PCS 7 sürümünü SIMATIC Manager proje özelliklerinden teyit et", "Installed Software")
        for cat, title in (("cfc", "CFC"), ("sfc", "SFC")):          # STEP 7 satırı yok (ekip yalnız PCS 7 projesi yapar)
            by: dict = defaultdict(list)
            for it in sw.of(cat):
                by[it.label].append(it.host)
            if by:
                rows.append(["Yazılım", f"{title} (kurulu)", "; ".join(f"{lbl} ({', '.join(h)})" if multi else lbl
                                                                 for lbl, h in sorted(by.items()))])
        wv: dict = defaultdict(list)
        for h, lbl in sw.wincc_versions().items():
            wv[lbl].append(h)
        if wv:
            rows.append(["Yazılım", "WinCC (kurulu)", "; ".join(f"{lbl} ({', '.join(h)})" if multi else lbl
                                                               for lbl, h in sorted(wv.items()))])
        if multi:
            rows.append(["Yazılım", "Kurulu yazılım PC'leri",
                         ", ".join(f"{h}: {r}" for h, r in sw.roles().items())])
    if alm is not None:
        n_map = sum(1 for k in alm if k.key)
        rows.append(["Lisans", "ALM License keys", f"{len(alm)} kayıt, {n_map} kalem eşlendi; anahtar / seri değeri okunmadı "
                     f"(alanlar: {', '.join(c for _, c in alm.field_classes() if not c.startswith('GİZLİ'))})"])
    missing = [n for n, v in (("Installed Software export'u", sw), ("ALM License keys export'u", alm)) if v is None]
    if missing:
        inv.add_confirm("Yazılım / lisans", " / ".join(f"{n} verilmedi" for n in missing)
                        + ": kurulu STEP 7 / CFC / SFC / WinCC / PCS 7 sürümü ve mevcut lisanslar müşteriden istenmeli", "Mevcut durum")


def _station_counts_line(inv: Inventory, stale: set) -> str:
    """'ES 1 · Server 2 (redundant) · Standby 1 · Client 5' (analiz raporu 'Mevcut mimari' ile aynı
    biçim: readiness.station_counts_text). ES içindeki OS projeleri (yoksa hepsi); rolü belirlenemeyen sayılmaz."""
    from .readiness import is_h_cpu, station_counts, station_counts_text
    # rolü addan belirlenemeyen OS projesi (role '') analizle aynı kuralla client sayılır (analyze: '?' -> client + teyit);
    # sayılmazsa rapor 'Mevcut mimari' ile envanter 'İstasyon sayıları' çelişir (QA CONTRA_STATION_COUNTS)
    rows = [(o, role or "client", yer) for o, role, yer in inv.os_rows
            if o.project not in stale and role not in ("library", "reference")]
    es_any = any(yer == "ES" for _o, _r, yer in rows)
    roles = Counter(role for _o, role, yer in rows if yer == "ES" or not es_any)
    h = any(k[0] == "CPU" and is_h_cpu(k[1], k[2]) for st in inv.hw_stations for k in st["items"]) or any(
        t.h_sync or any(is_h_cpu(o, n) for o, _fw, n in t.cpus) for t in inv.hw_tree_stations if t.project not in stale)
    return (station_counts_text(station_counts(roles, h, es_any, inv.pc_evidence))
            if roles or es_any or (inv.pc_evidence or {}).get("es") else "")


def _current_state(inv: Inventory, d: DiscoveryResult) -> Sheet:
    """Tek bakışta mevcut durum (≤ ~30 satır): genel, yazılım, library, hardware (station başına 1 satır), OS, not."""
    from .analyze import STEP7_TO_PCS7, author_version, wincc_family
    sh = Sheet("Mevcut durum", ["Bölüm", "Konu", "Değer"],
               note="Backup'ta bulunanların özeti. Versiyonlar proje dosyalarından (analizi yapan PC'nin yazılımı değil). "
                    "Yalnız kesin okunanlar; doğrulanamayanlar son sayfada. Detay: diğer sayfalar.")
    rows = sh.rows
    stale, dup_notes = _stale_dirs(inv)

    def plabel(proj_dir: str) -> str:
        return Path(proj_dir).name or proj_dir or "-"

    # 0) Genel
    n_empty = sum(1 for b in d.block_folders if b.is_empty)
    rows.append(["Genel", "Kaynak", f"{inv.source} — {d.n_files} dosya, {d.total_bytes / 1e9:.2f} GB"])
    rows.append(["Genel", "Proje yapısı",
                 f"Multiproject: {', '.join(Path(m).stem for m in d.multiprojects) or '-'}; {len(d.projects)} proje, "
                 f"{len(d.block_folders)} block klasörü ({n_empty} boş), {len(d.os_projects)} OS projesi, "
                 + (f"{len(d.cfg_exports)} HW Config export" if d.cfg_exports or not inv.hw_tree_stations
                    else f"HW backup'tan okundu ({len(inv.hw_tree_stations) + len({x[0] for x in inv.hw_scan if x[2] == SRC_S7H})} station)")])
    st_txt = _station_counts_line(inv, stale)
    if st_txt:
        rows.append(["Genel", "İstasyon sayıları", st_txt])

    # 1) Yazılım: PCS 7 / STEP 7 / WinCC — her biri tek satır
    s7: dict = defaultdict(list)
    for st in inv.hw_stations:
        lab = step7_label(st["used_s7"])
        if lab:
            fam = STEP7_TO_PCS7.get(".".join(re.match(r"(\d+)\.(\d+)\.(\d+)", st["used_s7"]).groups()))
            s7[lab + (f" (PCS 7 {fam} ailesi)" if fam else "")].append(st["name"])
    builds: dict = defaultdict(list)
    # .s7l library projesindeki OS (master data) tesis PC'sinin WinCC sürümünü göstermez: başka OS projesi varsa sayıma girmez
    real_os = [o for o in d.os_projects if not getattr(o, "is_library", False)]
    for o in (real_os if any(x.wincc_build for x in real_os) else d.os_projects):
        if o.wincc_build:
            builds[o.wincc_build].append(o)
    fams, wincc_vals, wincc_src = [], [], ""
    for b, os_list in sorted(builds.items()):
        wn, fam, ok = wincc_family(b)
        wincc_src = wincc_src or f"{os_list[0].path}/{os_list[0].mcp}"
        if b.endswith(".00.00"):     # format dizisi olabilir (bkz. analyze._versions): aile için kullanılmaz
            wincc_vals.append(f"build okunamadı ({len(os_list)} OS projesi)")
            inv.add_confirm("WinCC versiyonu", f"{len(os_list)} OS projesinde .mcp'den WinCC build okunamadı: WinCC "
                            "sürümünü OS PC'de (Control Panel > Programs) veya proje sahibinden teyit edin", wincc_src)
            continue
        if fam and ok:
            fams.append((fam, ok))
            wincc_vals.append(f"{wn} (build {b}) -> PCS 7 {fam} — {len(os_list)} OS projesi")
        else:
            wincc_vals.append(f"{wn} (build {b}) — {len(os_list)} OS projesi")
            if fam:
                inv.add_confirm("PCS 7 versiyonu", f"WinCC build {b} için PCS 7 sürümü doğrulanmadı ({len(os_list)} OS "
                                "projesi): kurulu PCS 7 sürümünü ES'te (SIMATIC Manager > Help > About) teyit edin", wincc_src)
    # PCS 7 sürümü (analyze._versions ile aynı öncelik): AS library author'ı (APL, yoksa Basis) > STEP 7 > WinCC.
    # WinCC Update Collection / ayrı yükseltme WinCC sürümünü PCS 7'den farklı gösterebilir.
    from .analyze import author_version, author_version_confirmed
    lib_fam: dict = {"APL": Counter(), "Basis Library": Counter()}
    lib_all: dict = {"APL": Counter(), "Basis Library": Counter()}
    for info, bf in inv.block_data:
        if info.project in stale or getattr(info, "is_library", False):
            continue                     # library projesi proje sürümünü göstermez (analyze._versions ile aynı)
        for lib, cnt in library_summary(bf).items():
            if lib in lib_fam:
                for author, n in cnt.items():
                    lib_all[lib][author_version(author) or author] += n
                    v = author_version_confirmed(author)
                    if v:
                        lib_fam[lib][v] += n
    # analyze._versions ile aynı: en çok block teyitsiz V10 kodundaysa eski sürümden kalan birkaç block sürümü belirlemez
    from .analyze import _top_confirmed
    lib_fam = {lib: (c if _top_confirmed(lib_all[lib], c) else Counter()) for lib, c in lib_fam.items()}
    lib_pick = next(((lib, c.most_common(1)[0][0]) for lib, c in lib_fam.items() if c), None)
    s7_fams = [re.search(r"PCS 7 (V[\d.]+) ailesi", k).group(1) for k in s7 if "ailesi" in k]
    s7_station_rec = False
    if not s7:
        # .cfg export yok / okunamadı: station kaydındaki STEP 7 sürümü (analyze._versions ile aynı kaynak, STEP 7 basamağı)
        try:
            from .blockmap import step7_fallback_versions
            s7_fams = [f for f in (STEP7_TO_PCS7.get(k) for k in step7_fallback_versions(inv.blockmap, False)) if f]
        except Exception as e:
            inv.warnings.append(f"STEP 7 sürümü (station kaydından) okunamadı: {e}")
        s7_station_rec = bool(s7_fams)
    wincc_fams = {f for f, _ in fams} | {f for b in builds for f in [wincc_family(b)[1]] if f and not b.endswith(".00.00")}
    if lib_pick and lib_pick[1].startswith("V10") and any(not f.startswith("V10") for f in wincc_fams | set(s7_fams)):
        # analyze._versions ile aynı: V10 library block'ları eski projeye kopyalanmış olabilir, sürümü WinCC / STEP 7 belirler
        inv.add_confirm("PCS 7 versiyonu", f"AS'te {lib_pick[0]} V10 block'ları var, WinCC / STEP 7 "
                        f"{', '.join(sorted((wincc_fams | set(s7_fams)) - {lib_pick[1]}))} gösteriyor: projenin kısmen V10'a "
                        "taşınıp taşınmadığını müşteriden öğrenin", wincc_src or "-")
        lib_pick = None
    if lib_pick:
        val = f"{lib_pick[1]} (AS'teki {lib_pick[0]} sürümünden)"
        other = sorted((wincc_fams | set(s7_fams)) - {lib_pick[1]})
        if other:
            val += f"; WinCC / STEP 7 {', '.join(other)} gösteriyor"
            inv.add_confirm("PCS 7 versiyonu", f"Library {lib_pick[1]}, WinCC / STEP 7 {', '.join(other)} gösteriyor: kurulu PCS 7 "
                            "sürümünü ES'te (SIMATIC Manager > Help > About / Installed Software) teyit edin", wincc_src or "-")
        rows.append(["Yazılım", "PCS 7", val])
    elif s7_fams:
        rows.append(["Yazılım", "PCS 7", s7_fams[0] + (" (STEP 7 sürümünden, station kaydından)" if s7_station_rec
                                                        else " (STEP 7 sürümünden)")])
    elif fams:
        val = fams[0][0]
        if len({f for f, _ in fams}) > 1:
            val += " — farklı WinCC build'leri var: " + ", ".join(sorted({f for f, _ in fams}))
        rows.append(["Yazılım", "PCS 7", val])
    else:
        rows.append(["Yazılım", "PCS 7", "tespit edilemedi"])
    if wincc_vals:
        rows.append(["Yazılım", "WinCC", "; ".join(wincc_vals)])
    _installed_rows(inv, rows)

    # 2) Library'ler (block header author'larından), eski kopyalar hariç
    libs: dict = defaultdict(lambda: defaultdict(lambda: [0, set()]))
    unv: set = set()
    custom: dict = defaultdict(Counter)
    cfb_blocks: list = []                    # custom FB (tür, numara, ad, kategori): toplam analyze.unique_custom_fb ile (rapor / teklif ile tek tanım)
    for info, bf in inv.block_data:
        if info.project in stale:
            continue
        lab = plabel(info.project)
        for lib, cnt in library_summary(bf).items():
            if lib in _LIB_SKIP:
                continue
            for author, n in cnt.items():
                v = _author_ver(author, unv) or author or "-"
                if re.search(r"V7\.1$", lib) and not re.match(r"V\d", v):
                    v = "V7.1"               # PCS 7 Library V7.1: BASIS71 / CHN71 / TECHN71 / COMM71 hepsi aynı sürüm (tek etiket)
                libs[lib][v][0] += n
                libs[lib][v][1].add(lab)
        # 'Bloklar' sayfasıyla aynı kategori (subblk.block_category, symbol adıyla): header'sız F-block'lar
        # F-System sayılır, 'header'sız custom' sayılmaz (sayfa ile özet satırı çelişmesin)
        for r in _special_rows_of(inv, info):
            if len(r) > 3 and r[3] == "FB":
                key = {subblk.CAT_CUSTOM: "custom", subblk.CAT_UNKNOWN_AUTHOR: "unknown",
                       subblk.CAT_PROTECTED_NON_SIEMENS: "protected", subblk.CAT_HEADERLESS: "headerless"}.get(r[2])
                if key and not getattr(info, "is_library", False):      # library projesi custom toplamına girmez (rapor / 'Bloklar' özeti ile aynı kural)
                    custom[key][lab] += 1
                    if key in ("custom", "protected"):
                        cfb_blocks.append(("FB", r[4], r[5], r[2]))
    _confirm_author_versions(inv, unv)
    for lib in sorted(libs):
        val = "; ".join(f"{v}: {n} block ({', '.join(sorted(ps))})" for v, (n, ps) in sorted(libs[lib].items(), key=lambda kv: _ver_key(kv[0])))
        if len({v for v in libs[lib] if re.match(r"V\d", v)}) > 1:     # sadece gerçek sürümler (ELEMENTA/ELEM_400 değil)
            val += " — karışık versiyon"
        rows.append(["Library", lib, val])

    def per(c: Counter) -> str:
        return ", ".join(f"{k} {n}" for k, n in sorted(c.items()) if n)
    from .analyze import unique_custom_fb
    nc = len(unique_custom_fb(cfb_blocks))               # tekil toplam: rapor 'N custom FB' / teklif ile aynı
    nh, nu = (sum(custom[k].values()) for k in ("headerless", "unknown"))
    per_cust = Counter(custom["custom"]) + Counter(custom["protected"])
    if nc or nh or nu or per_cust:
        rows.append(["Library", "Custom FB", f"{nc} FB integratör " + ("/ şifreli tanınmayan " if custom["protected"] else "")
                     + f"author'lu (tekil; AS başına: {per(per_cust) or '-'}); "
                     + (f"{nu} FB tanınmayan author'lu, custom sayılmaz ({per(custom['unknown'])}); " if nu else "") + f"{nh} FB "
                     f"header'sız ({per(custom['headerless']) or '-'}) -> 'Bloklar'"])
    # Kullanılan opsiyon / add-on: tek satır (library author'larından; data/required_setups.json, analiz raporuyla aynı eşleme)
    from .analyze import _load_required_setups
    lib_names = {lib for info, bf in inv.block_data if info.project not in stale for lib in library_summary(bf)}
    feature_lib = {"Modbus TCP / Siemens add-on": "Siemens add-on (ör. Modbus TCP)", "F-System": "S7 F Systems Failsafe Blocks",
                   "SFC": "SFC system"}
    need = [r["name"] for r in _load_required_setups()          # sürümler yukarıdaki Library satırlarında (tekrar yok)
            if (r.get("library") or feature_lib.get(r.get("feature", ""))) in lib_names]
    cur = [bf for info, bf in inv.block_data if info.project not in stale]
    lm = [bf for bf in cur if any(b.library == "Logic Matrix" for b in bf.blocks)]
    if lm and all(bf.memo_available for bf in lm) and not any(
            bf.instances_per_fb.get(("FB", b.number), 0) for bf in lm for b in bf.blocks if b.library == "Logic Matrix"):
        # analiz raporundaki 'Logic Matrix kurulu, kullanılmıyor' ile çelişmesin: block var, instance yok
        need = [n + " (AS'te instance yok)" if n == "Logic Matrix" else n for n in need]
    if need:   # analiz raporu 'Kullanılan opsiyon / add-on' ile aynı ürün adları (gerekli kalem / adet orada)
        rows.append(["Library", "Kullanılan opsiyon / add-on", f"{len(need)}: {', '.join(need)} -> gerekli kalem ve adet: "
                     "analiz raporu 'Kullanılan opsiyon / add-on'"])
    cats = Counter({k: n for k, n in (getattr(inv, "special_cats", None) or {}).items() if n})
    if not cats:      # eski envanter nesnesi (special_cats yok): satır sayımı
        cats = Counter(str(r[2]) if len(r) > 2 else "-" for r in _special_rows_current(inv, stale))
    if cats:          # 'Bloklar' özet sayfasındaki Adet sütunuyla aynı sayılar (block başına, eski kopyalar hariç)
        rows.append(["Library", "Dikkat edilecek block", f"{sum(cats.values())} block ({', '.join(f'{k} {n}' for k, n in cats.most_common())})"
                     " -> 'Bloklar' sayfası"])

    if inv.plant_hier:      # tek satır: 'Plant hierarchy: N düğüm, kök M, derinlik D (proje)'; ayrıntı 'Plant hierarchy' sayfası
        rows.append(["Plant hierarchy", "Hiyerarşi", "; ".join(f"{ph_state_text(ph)} ({lab})" for lab, _rel, ph in inv.plant_hier)
                     + " -> 'Plant hierarchy' sayfası"])
    if inv.chart_store_rows:   # ES chart deposu (DOTS02): 'N chart CFC · M SFC · K sistem; hiyerarşiye bağlı X' (TEK chart satırı)
        from .analyze import chart_store_line
        rows.append(["Chart", "Chart kayıtları (ES)", chart_store_line(inv.chart_store_rows)])
    elif inv.chart_rows:    # DOTS02 okunamadıysa: AS başına 'AS01: N chart (hiyerarşide) · M sistem chart'ı · K SFC' (LOADREFS)
        from .analyze import chart_line
        rows.append(["Chart", "Chart sayımı", chart_line(inv.chart_rows)])
    if inv.chart_custom:       # chart adı yok: yalnız sayı (adlar 'Chart özeti' sayfasında)
        from .analyze import chart_custom_text
        txt = chart_custom_text(inv.chart_custom)
        if txt:
            rows.append(["Chart", "Custom / SIS block'lu chart", txt + " -> 'Chart özeti' sayfası"])
    if inv.source_rows:
        from .analyze import sources_text
        txt = sources_text(inv.source_rows)
        if txt:
            newest = max((r["inv"].newest_created() for r in inv.source_rows if hasattr(r.get("inv"), "newest_created")), default="")
            rows.append(["Source", "S7 source (STL / SCL)", txt])
            if newest:
                rows.append(["Source", "En yeni source tarihi", newest])
    if inv.loadprot:        # yalnız LOADPROT.LOG okunduysa: AS başına ES'te son yükleme tarihi (bilgi; online AS ile karşılaştırılmadı)
        from .analyze import loadprot_text
        rows.append(["Yükleme", "Son yükleme (log)", loadprot_text(inv.loadprot)])

    # 3) Hardware: station başına tek satır (export); export'u olmayan proje -> backup taraması (çıkarım)
    for st in sorted(inv.hw_stations, key=lambda s: s["name"].lower()):
        extra = (["F-capable"] if st["f_capable"] else []) + (["PDM kullanımı var"] if st["pdm"] else [])
        rows.append(["Hardware", st["name"], _hw_line(st["items"], extra + _rack_ps_parts(st["items"])) + _iface_tail(inv, st["name"])])
    from .hw_view import tree_items
    for ts in sorted((t for t in inv.hw_tree_stations if t.project not in stale), key=lambda t: t.name.lower()):
        rp = _rack_ps_parts(tree_items(ts.nodes).get(ts.name) or {})
        rows.append(["Hardware", ts.name, ts.line + "".join(f" · {x}" for x in rp) + _iface_tail(inv, ts.name)])
    scan_sts = _scan_stations(inv, stale)
    for name, items in sorted(scan_sts.items(), key=lambda x: x[0].lower()):
        rows.append(["Hardware", name, _scan_line(items) + _iface_tail(inv, name)])
    from .hw_view import HW_UNREAD
    unread = _unread_stations(inv, stale)
    for name, _pd, _t in sorted(unread, key=lambda x: x[0].lower()):
        rows.append(["Hardware", name, HW_UNREAD])          # station var, HW verisi backup'ta yok
    if not inv.hw_stations and not inv.hw_tree_stations and not scan_sts and not unread:   # export'u olmayan proje: ham HW dosyaları tablo yapılmaz (teyit: _hardware)
        rows.append(["Hardware", "-", "HW Config export yok"])

    # 4) OS: proje başına tek satır
    rows += _os_state_rows(inv, stale)

    # 4b) Lisans / PO: analiz raporunun 'Lisans ihtiyacı' satırıyla aynı hesap (licenses.po_from_backup)
    if getattr(inv, "po", None) is not None:
        rows.append(["Lisans", "Lisans / PO", po_summary_line(inv.po, [o for o in d.os_projects if o.project not in stale])])

    # 5) Symbol table (ayrı dosya)
    if inv.symbol_sheets:
        syms = next((s for s in inv.symbol_sheets if s.name == "Semboller"), None)
        chk = next((s for s in inv.symbol_sheets if s.name == "Sembol kontrolleri"), None)
        n_tab = len({r[0] for r in syms.rows}) if syms else 0
        n_find = sum(1 for r in (chk.rows if chk else []) if r[4] == "KANIT" or r[1] == "tanınmayan operand")
        rows.append(["Symbol table", f"{n_tab} tablo", f"{len(syms.rows) if syms else 0} sembol, {n_find} kontrol bulgusu "
                     "-> semboller.xlsx"])
    for n in dup_notes:
        rows.append(["Not", "Aynı proje birden fazla yerde", n + " — en yeni dosya tarihine göre"])
        inv.add_confirm("Aynı isimli projeler", f"{n}: güncel kopyanın hangisi olduğunu proje sahibinden teyit edin", "*.s7p")
    if inv.warnings:
        rows.append(["Not", "Uyarı", f"{len(inv.warnings)} uyarı -> 'Uyarılar' sayfası"])
    if inv.confirm:
        rows.append(["Not", confirm_mod.HEADING, f"{len(inv.confirm_view())} madde -> son sayfa"])
    return sh


PH_MAX_NODES = 300                  # 'Plant hierarchy' sayfası: proje başına en çok bu kadar düğüm


def ph_order(ph) -> list:
    """Düğümler: güven yüksekse ağaç sırası (DFS, kardeşler ObjId sırasıyla), değilse düz liste (ObjId sırası)."""
    if ph.confidence != "high":
        return sorted(ph.nodes.values(), key=lambda n: n.obj_id)
    kids: dict = defaultdict(list)
    for n in sorted(ph.nodes.values(), key=lambda n: n.obj_id):
        if n.parent_id is not None:
            kids[n.parent_id].append(n)
    out, stack = [], list(reversed(ph.roots))
    while stack:
        n = stack.pop()
        out.append(n)
        stack.extend(reversed(kids.get(n.obj_id, [])))
    return out


def ph_state_text(ph) -> str:
    """'N düğüm, kök M, derinlik D' (yapı doğrulanamadıysa kök / derinlik yazılmaz)."""
    if ph.confidence == "high":
        return f"{len(ph.nodes)} düğüm, kök {len(ph.roots)}, derinlik {ph.depth}"
    return f"{len(ph.nodes)} düğüm (hiyerarşi yapısı doğrulanamadı)"


def _plant_hierarchy(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """'Plant hierarchy' sayfası: AS projesi başına PH ağacı (AMObjs/AMDBase.db): ad, yorum, klasöre atanmış chart / SFC sayısı.
    Library (.s7l) okunmaz. Güven düşükse ağaç yerine düz liste. Dosya yoksa sayfa yazılmaz."""
    from .analyze import as_project_dirs, collect_plant_hierarchies, ph_label
    stale, _ = _stale_dirs(inv)
    errors: list = []
    ldirs = [p.rsplit("/", 1)[0] if "/" in p else "" for p in d.libraries]
    found, lib_found = collect_plant_hierarchies(src, as_project_dirs(d), ldirs, skip=stale, errors=errors)
    for rel, why in errors:
        inv.warnings.append(f"{rel}: Plant Hierarchy okunamadı: {why}")
    sh = Sheet("Plant hierarchy", ["Proje", "Seviye / yol", "Ad", "Yorum", "Chart", "SFC"],
               widths=[22, 34, 34, 40, 8, 8])
    notes = ["Plant Hierarchy (AMObjs/AMDBase.db): klasör adı, yorum ve klasöre atanmış chart / SFC sayısı (nesne adı yok)."]
    inv.plant_hier = []
    taken: set = set()
    for pd, rel, ph in found:
        label = ph_label(pd)
        if label in taken:
            label = f"{label} ({pd})"
        taken.add(label)
        inv.plant_hier.append((label, rel, ph))
        tree = ph.confidence == "high"
        order = ph_order(ph)
        for n in order[:PH_MAX_NODES]:
            oc = n.object_counts()
            sh.rows.append([label, f"{n.level} · {ph.path_of(n.obj_id)}" if tree else "",
                            ("  " * max(n.level - 1, 0) if tree else "") + n.name, n.comment or "",
                            oc.get("chart") or "", oc.get("sfc") or ""])
        if len(order) > PH_MAX_NODES:
            notes.append(f"{label}: sonuç kırpıldı, ilk {PH_MAX_NODES} / {len(order)} düğüm.")
        if not tree:
            notes.append(f"{label}: hiyerarşi yapısı doğrulanamadı, düz liste.")
    if lib_found:
        notes.append("Library (.s7l) projelerinin hiyerarşisi okunmadı: " + ", ".join(sorted({ph_label(x) for x in lib_found})) + ".")
    sh.note = " ".join(notes)
    inv.sheets.append(sh)


def _chart_counts(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """AS başına chart sayımı: hiyerarşiye atanmış chart / SFC (Plant Hierarchy) + '@' sistem chart'ı (LOADREFS.LOG).
    'Block klasörleri' sayfasına 'Chart' sütunu (veri varsa) + 'Mevcut durum' için `inv.chart_rows`. İki sayı birbirinin
    yerine kullanılmaz; PH yoksa chart sayısı yazılmaz."""
    from .analyze import chart_count_rows, chart_text, collect_loadrefs_system_charts, ph_chart_map
    if not inv.folder_rows:
        return
    stale, _ = _stale_dirs(inv)
    folders = [(pd, lab, st, prog) for pd, lab, st, prog, filled in inv.folder_rows if filled and pd not in stale]
    errors: list = []
    items = collect_loadrefs_system_charts(src, {f[0] for f in folders}, skip=stale, errors=errors)
    for rel, why in errors:
        inv.warnings.append(f"{rel}: LOADREFS.LOG okunamadı: {why}")
    ph = ph_chart_map((rel.rsplit("/", 2)[0] if rel.count("/") >= 2 else "", p.summary()) for _lab, rel, p in inv.plant_hier)
    inv.chart_rows = chart_count_rows(folders, ph, items)
    sh = next((s for s in inv.sheets if s.name == "Block klasörleri"), None)
    if not inv.chart_rows or sh is None or len(sh.rows) != len(inv.folder_rows):
        return
    by = {(r["project_dir"], r["label"]): r for r in inv.chart_rows if r["scope"] == "as"}
    cells = [chart_text(by[(pd, lab)]) if (pd, lab) in by else "" for pd, lab, _s, _p, _f in inv.folder_rows]
    if any(cells):
        sh.headers = list(sh.headers) + ["Chart"]
        for r, c in zip(sh.rows, cells):
            r.append(c)
    proj = [f"{r['label']}: {chart_text(r)}" for r in inv.chart_rows if r["scope"] == "project" and chart_text(r)]
    if proj:
        sh.note = ((sh.note + " ") if sh.note else "") + (
            "Birden çok AS'li projede hiyerarşiye atanmış chart AS'e bölünemez, proje toplamı: " + "; ".join(proj) + ".")


SOURCE_STATUS_HEADER = "Kaynak durumu"


def _block_source_status(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """'Blok detayı'na 'Kaynak durumu' sütunu (parsers.source_trace): derlenmiş kod ≠ kaynak; source yoksa 'kaynak backup'ta yok'
    (block 'bozuk' denmez). Block ↔ source eşlemesi yalnız isim + tür uyumu ile; aksi halde 'eşleme okunamadı'. Veri yoksa sütun yok."""
    from .parsers import source_trace as st
    sh = next((s for s in inv.sheets if s.name == "Blok detayı"), None)
    items, paths = inv.detail_items, inv.detail_paths
    if sh is None or not sh.rows or not items or len(items) != len(paths) or SOURCE_STATUS_HEADER in sh.headers:
        return
    from .analyze import _project_dir
    mps = [m.rsplit("/", 1)[0] if "/" in m else "" for m in d.multiprojects]

    def mp_of(rel: str) -> str:
        best = None
        for m in mps:
            if (m == "" or rel == m or rel.startswith(m + "/")) and (best is None or len(m) > len(best)):
                best = m
        return best if best is not None else "-"

    data = {info.path: (info, bf) for info, bf in inv.block_data}
    libs = [(_project_dir(info), Path(info.project).name or info.path, [(b.kind, b.name) for b in bf.blocks])
            for info, bf in inv.block_data if getattr(info, "is_library", False) and bf.counts]
    exports = st.export_artifacts(e.rel for e in src.entries)
    charts = {(r["project_dir"], r["label"]): {(m.group(1), int(m.group(2))) for c in r["rows"] for b in c["blocks"]
                                               for m in [re.match(r"(FB|FC)(\d+)", b)] if m}
              for r in inv.chart_custom}
    fold_label = {}
    for (pd, label, _st, _prog, _f), dbf in zip(inv.folder_rows, inv.folder_dbf):
        fold_label[dbf] = (pd, label)
    ctxs: dict = {}
    status: dict = {}                      # (nerede, author, dil) -> [durum]
    for (where, author, lang, key, _text), path in zip(items, paths):
        if path not in data:
            continue
        info, bf = data[path]
        if path not in ctxs:
            pd = _project_dir(info)
            ctxs[path] = st.build_context(pd, path, inv.source_rows, libs, mp_of, exports)
        h = next((b for b in bf.blocks if (b.kind, b.number) == key), None)
        if h is None:
            continue
        pd, label = fold_label.get(info.dbf, (_project_dir(info), ""))
        ref = st.BlockRef(h.kind, h.number, h.name, h.author, h.lang, subblk.origin_of(bf, h),
                          key in bf.protected, bf.code_len.get(key), bf.instances_per_fb.get(key, 0), 0,
                          key in charts.get((pd, label), set()), bool(bf.multi_instances.get(key)))
        status.setdefault(((author or "").strip(), (lang or "").strip()), []).append(st.trace_block(ref, ctxs[path]).status)
    if not status:
        return
    # Satır sırası _special_detail_rows ile aynı gruplamadan gelir: (author, dil) -> satır
    for r in sh.rows:
        a = "" if r[0] == NO_HEADER_AUTHOR else r[0]
        r.append(st.status_summary(status.get((a, r[1]), [])))
    sh.headers = list(sh.headers) + [SOURCE_STATUS_HEADER]
    if sh.widths:
        sh.widths = list(sh.widths) + [60]
    sh.wrap_cols = list(sh.wrap_cols or []) + [len(sh.headers) - 1]


CHART_SUMMARY_SHEET = "Chart özeti"
CHART_SUMMARY_HEADERS = ["AS", "Chart", "PH yolu", "Custom block sayısı", "Block'lar"]
CHART_SUMMARY_MAX = 5000
XLSX_ONLY_SHEETS = (CHART_SUMMARY_SHEET,)            # chart adları envanter.html'e yazılmaz, yalnız envanter.xlsx'e


def _chart_data(src: Source, d: DiscoveryResult, inv: Inventory, analysis=None) -> None:
    """ES chart deposu (DOTS02: CFC / SFC / '@' sistem + PH eşleşmesi), chart başına custom / SIS block ('Chart özeti' sayfası) ve
    s7asrcom source sayısı. Analizin okuduğu varsa o (tekrar okunmaz), yoksa burada. Hepsi yoksa sayfa / satır yazılmaz."""
    from .analyze import as_project_dirs, collect_chart_custom, collect_chart_stores, collect_sources
    stale, _ = _stale_dirs(inv)
    if analysis is not None and hasattr(analysis, "chart_store_info"):
        inv.chart_store_rows = [r for r in analysis.chart_store_info if r["project_dir"] not in stale]
        inv.chart_paths = dict(getattr(analysis, "chart_paths", {}) or {})
        inv.chart_custom = [r for r in (getattr(analysis, "chart_custom", None) or []) if r["project_dir"] not in stale]
        inv.source_rows = [r for r in (getattr(analysis, "source_info", None) or []) if r["project_dir"] not in stale]
    else:
        pdirs = [p for p in as_project_dirs(d) if p not in stale]
        ph = {(rel.rsplit("/", 2)[0] if rel.count("/") >= 2 else ""): p for _lab, rel, p in inv.plant_hier}
        errors: list = []
        inv.chart_store_rows, inv.chart_paths = collect_chart_stores(src, pdirs, ph, errors=errors)
        folders = [(pd, lab, st, prog, dbf) for (pd, lab, st, prog, filled), dbf in zip(inv.folder_rows, inv.folder_dbf)
                   if filled and pd not in stale]
        if folders:
            inv.chart_custom = collect_chart_custom(src, folders, inv.chart_paths, skip=stale, errors=errors)
        inv.source_rows = collect_sources(src, pdirs, errors=errors)
        for rel, why in errors:
            if "pakette içerik yok" not in why:          # paket manifestinde listeli, içeriği pakette olmayan dosya: eksik veri, uyarı değil
                inv.warnings.append(f"{rel}: chart / source verisi okunamadı: {why}")
    if inv.chart_store_rows:   # DOTS02 okundu: 'Block klasörleri' Chart sütunundan LOADREFS sistem chart sayısı çıkar (tek sayı kaynağı)
        sh = next((s for s in inv.sheets if s.name == "Block klasörleri"), None)
        if sh is not None and "Chart" in sh.headers:
            ci = list(sh.headers).index("Chart")
            for r in sh.rows:
                if len(r) > ci and isinstance(r[ci], str):
                    r[ci] = " · ".join(p for p in r[ci].split(" · ") if not p.endswith("sistem chart'ı"))
        if sh is not None and sh.note:
            sh.note = re.sub(r" · \d+ sistem chart'ı|\b\d+ sistem chart'ı · ", "", sh.note)
    rows = []
    for r in sorted(inv.chart_custom, key=lambda x: x["label"].lower()):
        for c in r["rows"][:CHART_SUMMARY_MAX]:
            rows.append([r["label"], c["chart"], c["ph_path"], c["count"], ", ".join(c["blocks"])])
    if rows:
        inv.sheets.append(Sheet(CHART_SUMMARY_SHEET, list(CHART_SUMMARY_HEADERS), rows, widths=[14, 28, 44, 12, 80], wrap_cols=[4],
                                note="Yalnız custom (integratör, şifreli tanınmayan author) veya F-System (SIS) block'u kullanan chart'lar; "
                                     "her AS içinde custom block sayısı çoktan aza. Kaynak: ES chart listesi + son compile'ın LOADREFS.LOG "
                                     "kaydı (chart içi yerleşim ve parametre okunmaz). Custom block sayısı = chart'taki instance adedi."))


def _cpu_params_sheet(inv: Inventory) -> None:
    """'CPU parametreleri' sayfası: merkezi CPU başına scan cycle monitoring, comm load, local data, cyclic interrupt aralıkları;
    ağaçtan (hOmSave7) okunamayan alan '-'. Ayrıca PROFIBUS baud (master system başına). Veri yoksa sayfa yazılmaz."""
    cpu_rows: list = []
    baud: dict = {}
    seen: set = set()
    for n in sorted(inv.hw_tree, key=lambda x: (x.project, x.station.lower(), x.rack if x.rack is not None else -1,
                                                x.slot if x.slot is not None else -1)):
        if n.subsys == "central" and n.role == "module" and n.cpu_params is not None:
            key = (n.project, n.station, n.rack, n.slot)
            if key in seen:
                continue
            seen.add(key)
            p = n.cpu_params
            cyc = " · ".join(f"OB{ob} {iv} ms" for ob, (_pr, iv, _ph) in sorted(p.cyclic_ob.items())) or "-"
            cpu_rows.append([n.station, n.family or n.mlfb or "-", "-" if n.rack is None else n.rack, "-" if n.slot is None else n.slot,
                             p.cycle_monitor_ms if p.cycle_monitor_ms is not None else "-",
                             p.comm_load_pct if p.comm_load_pct is not None else "-",
                             cyc])
        if n.subsys == "DP" and n.role == "head" and getattr(n, "dp_baud", ""):
            baud.setdefault((n.station, n.dp_system, n.dp_baud), set()).add(n.obj_id)
    if cpu_rows:
        inv.sheets.append(Sheet("CPU parametreleri",
                                ["Station", "CPU", "Rack", "Slot", "Scan cycle monitoring (ms)", "Comm load (%)",
                                 "Cyclic interrupt aralıkları"],
                                cpu_rows, widths=[26, 22, 7, 7, 14, 12, 70], wrap_cols=[6],
                                note="HW Config CPU properties (hOmSave7): Cycle / Clock memory ve Cyclic interrupts "
                                     "sekmeleri. Okunamayan alan '-'."))
    if baud:
        inv.sheets.append(Sheet("PROFIBUS baud", ["Station", "DP master system", "Baud", "Slave sayısı"],
                                [[st, "-" if sy is None else sy, bd, len(ids)] for (st, sy, bd), ids in sorted(baud.items(), key=lambda kv: (kv[0][0].lower(), kv[0][1] or 0))],
                                widths=[26, 16, 16, 12], note="PROFIBUS master system başına bus hızı (S7Netze subnet kaydı)."))


def _loadprot(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """AS başına ES'te son yükleme tarihi (`inv.loadprot`; LOADPROT.LOG yoksa / okunamazsa boş, satır yazılmaz)."""
    from .analyze import collect_loadprot, loadprot_by_label
    if not inv.folder_rows:
        return
    stale, _ = _stale_dirs(inv)
    folders = [(pd, lab, st, prog) for pd, lab, st, prog, filled in inv.folder_rows if filled and pd not in stale]
    errors: list = []
    items = collect_loadprot(src, {f[0] for f in folders}, skip=stale, errors=errors)
    for rel, why in errors:
        inv.warnings.append(f"{rel}: LOADPROT.LOG okunamadı: {why}")
    inv.loadprot = loadprot_by_label(folders, items)


def _netpro(src: Source, d: DiscoveryResult, inv: Inventory) -> None:
    """'Bağlantılar' sayfası (NetPro, backup'tan): station · bağlantı adı · partner · aynı proje. Bağlantı yoksa sayfa yazılmaz."""
    from . import netpro_view
    from .parsers.netpro import read_netpro
    stale, _ = _stale_dirs(inv)                      # analizle aynı kural: eski kopyalar NetPro'ya girmez
    n = read_netpro(src, None, sorted(set(_proj_dirs(d)) - stale))
    from .readiness import pc_station_evidence
    inv.pc_evidence = pc_station_evidence(n)
    inv.netpro = n
    ext = netpro_view.ext_headers(n)                 # Tür / Aktif / Subnet: yalnız doğrulanmış veri varsa
    rows = [[r[0], r[1], r[2], r[3] + (" (backup dışı)" if r[4] == "Hayır" else "")] + r[5:]
            for r in netpro_view.rows(n, extended=True)]
    if rows:
        wd = {"Tür": 30, "Aktif": 8, "Subnet": 34}
        inv.sheets.append(Sheet("Bağlantılar", list(netpro_view.HEADERS[:4]) + ext, rows,
                                widths=[24, 32, 26, 50] + [wd.get(h, 20) for h in ext]))
    irows = netpro_view.interface_rows(n)            # CPU / CP arayüzleri + subnet (S7Netze); veri yoksa sayfa yazılmaz
    if irows:
        inv.sheets.append(Sheet("Arayüzler", list(netpro_view.IFACE_HEADERS), irows, widths=[24, 30, 16, 40, 22]))
    for topic, action, where in netpro_view.confirm_items(n):
        inv.add_confirm(topic, action, where)


def _cfc_sct(src: Source, d: DiscoveryResult, inv: Inventory, analysis=None) -> None:
    """'CFC export' (Proje | Hiyerarşi | Chart | Block sayısı | Block type dağılımı | I/O | Interconnection) ve 'MP overview'
    (Device | Interface | IP) sayfaları; yalnız veri varsa. Chart / block adı ve IP müşteri verisidir: yalnız çıktı Excel'inde
    (IP, Modbus sayfasıyla aynı kuralla)."""
    if not (d.cfc_ps_files or d.cfc_b_files or d.sct_overview_files):
        return
    res = analysis
    if res is None or getattr(res, "cfc_exports", None) is None:
        from types import SimpleNamespace

        from .analyze import _analyze_cfc_sct
        from .unknown import UnknownRecorder
        res = SimpleNamespace(unknown=UnknownRecorder(), warnings=[], chart_counts=[], cfc_exports=[], cfc_hwc=[],
                              sct_overview=[], cfc_chart_cross=[])
        _analyze_cfc_sct(src, d, res)
        inv.warnings += [w for w in res.warnings if "okunamadı" in w]
    rows: list[list] = []
    for ex in res.cfc_exports:
        proj = Path(ex["project_dir"]).name if ex["project_dir"] else "-"
        for (hier, chart), st in sorted(ex["per_chart"].items()):
            types = Counter(t for t in st.blocks.values() if t)
            rows.append([proj, hier, chart, len(st.blocks),
                         ", ".join(f"{k}×{n}" for k, n in sorted(types.items(), key=lambda kv: (-kv[1], kv[0]))),
                         st.io_rows, st.interconnected])
    inv.sheets.append(Sheet("CFC export", ["Proje", "Hiyerarşi", "Chart", "Block sayısı", "Block type dağılımı", "I/O",
                                           "Interconnection"], rows,
                            note="CFC export CSV'lerinden (Global klasörü, PS / B dosyaları): chart başına block, I/O satırı ve "
                                 "interconnection dolu satır sayısı.", widths=[22, 28, 28, 12, 60, 10, 16], wrap_cols=[4]))
    mrows = [[dev, itf, ip] for ov in res.sct_overview for dev, itf, ip in ov.rows]
    if mrows:
        s = res.sct_overview
        inv.sheets.append(Sheet("MP overview", ["Device", "Interface", "IP"], mrows,
                                note=f"SCT MP_Overview.xml: {sum(o.projects for o in s)} proje, {sum(o.devices for o in s)} device, "
                                     f"{sum(o.interfaces for o in s)} interface. IP müşteri verisidir: yalnız çıktı Excel'inde.",
                                widths=[28, 22, 18]))


def _coverage_sheets(inv: Inventory, analysis=None) -> None:
    """'Backup kapsamı', 'İstenecek veri', 'Saha doğrulama' sayfaları. Analiz varsa onun olguları (rapor.xlsx ile aynı satırlar)."""
    from .readiness import COVERAGE_COLUMNS, coverage_user_rows
    o = analysis if analysis is not None else inv
    inv.sheets.append(Sheet("Backup kapsamı", list(COVERAGE_COLUMNS), coverage_user_rows(o),
                            note="Alt sistem bazında: beklenen konumda bulundu mu, okundu mu, eksik ne, dışarıdan veri gerekir mi.",
                            widths=[26, 44, 36, 28, 80, 40], wrap_cols=[1, 2, 4, 5]))
    reqs = confirm_mod.data_requests(o)
    if reqs:
        inv.sheets.append(Sheet(confirm_mod.SHEET_DATA_INV, list(confirm_mod.DATA_COLUMNS), [r.row() for r in reqs],
                                note="Backup'ta olmayan ya da okunamayan veri: neden gerekli ve nereden alınır.",
                                widths=[48, 62, 56, 12], wrap_cols=[0, 1, 2]))
    site = confirm_mod.site_checks(o)
    if site:
        inv.sheets.append(Sheet(confirm_mod.SHEET_SITE_INV, list(confirm_mod.SITE_COLUMNS), [r.row() for r in site],
                                note="Backup online durumu göstermez; bu kontroller sahada yapılır.",
                                widths=[56, 36, 70, 12], wrap_cols=[0, 1, 2]))


def build_inventory_source(src: Source, log=None, analysis=None) -> Inventory:
    """analysis: aynı kaynaktan üretilmiş `analyze.Analysis` (varsa OS detayı ve PO tekrar okunmaz: tek kaynak)."""
    log = log or (lambda m: None)
    log("Keşif...")
    d = discover_source(src)
    inv = Inventory(source=src.label, created=datetime.now().isoformat(sep=" ", timespec="minutes"), discovery=d)
    inv.warnings += d.warnings
    def stage(name, fn, *args):
        try:
            return fn(*args)
        except Exception as e:  # noqa: BLE001 - bir bölümün hatası envanteri durdurmaz
            inv.warnings.append(f"{name} bölümü tamamlanamadı: {type(e).__name__}: {e}")
            log(f"UYARI: {name} bölümü tamamlanamadı ({e})")
            return None

    log("Projeler...")
    stage("Projeler", _projects, src, d, inv)
    log("HW Config export'ları...")
    stage("HW Config export", _hw_exports, src, d, inv)
    log("HW (backup içi tarama)...")
    stage("HW (backup içi)", _hw_internal, src, d, inv)
    log("Block klasörleri...")
    stage("Block klasörleri", _blocks, src, d, inv, log)
    log("S7 program ↔ AS zinciri...")
    stage("S7 program ↔ AS", _programs, src, d, inv)
    log("Symbol table'lar...")
    stage("Symbol table", _symbols, src, d, inv)
    stage("Plant Hierarchy", _plant_hierarchy, src, d, inv)
    stage("Chart sayımı", _chart_counts, src, d, inv)
    stage("Chart deposu / chart başına block / source", _chart_data, src, d, inv, analysis)
    stage("Block kaynak durumu", _block_source_status, src, d, inv)
    stage("ES son yükleme (LOADPROT)", _loadprot, src, d, inv)
    log("OS projeleri...")
    stage("OS projeleri", _os, src, d, inv)
    stage("WinCC bağlantıları", _wincc_conn, src, d, inv)
    stage("CFC export / SCT", _cfc_sct, src, d, inv, analysis)
    stage("PO", _po, src, d, inv, analysis)
    log("OS detayı...")
    stage("OS detayı", _os_details, src, d, inv, analysis)
    stage("Kurulu yazılım / lisans export'ları", _software, src, d, inv)
    stage("NetPro bağlantıları", _netpro, src, d, inv)
    stage("OS rol kanıtı", _os_role_evidence, inv)
    stage("Hardware", _hardware, inv)
    stage("CPU parametreleri", _cpu_params_sheet, inv)
    stage("Backup kapsamı", _coverage_sheets, inv, analysis)
    log("Yapı tanısı...")
    inv.diagnostics = stage("Yapı tanısı", diagnostics, src, log) or ""
    _clean_warnings(inv)

    authors = Counter()
    for _info, bf in inv.block_data:
        for lib, cnt in library_summary(bf).items():
            if lib in ("APL", "Basis Library", "S7 F Systems Failsafe Blocks", "Logic Matrix", "PCS 7 Library V7.1"):
                for author, n in cnt.items():
                    authors[f"{lib}: {author}"] += n
    step7 = sorted({st["used_s7"] for st in inv.hw_stations if st["used_s7"]})
    wincc = sorted({wincc_build_label(o.wincc_build) for o in d.os_projects if wincc_build_label(o.wincc_build)})
    inv.summary = [
        ("Kaynak", inv.source), ("Tarih", inv.created),
        ("Dosya / boyut", f"{d.n_files} dosya, {d.total_bytes / 1e9:.2f} GB"),
        ("Multiproject", ", ".join(Path(m).stem for m in d.multiprojects) or "-"),
        ("Proje", str(len(d.projects))),
        ("Block klasörü", f"{len(d.block_folders)} ({sum(1 for b in d.block_folders if b.is_empty)} boş)"),
        ("HW Config export (.cfg)", str(len(d.cfg_exports))), (".s7h (backup içi HW)", str(len(d.s7h_files))),
        ("Symbol table (SYMLIST.DBF / export)", f"{len(d.symbol_tables)} / {len(d.symbol_exports)}"),
        ("OS projesi", str(len(d.os_projects))),
        ("USED_S7_VERSIONS (export)", ", ".join(step7) or "-"),
        ("WinCC build (.mcp)", ", ".join(wincc) or "-"),
        ("Library author'ları", "; ".join(f"{k} ({n})" for k, n in sorted(authors.items())) or "-"),
        ("Uyarı", str(len(inv.warnings))),
    ]
    cur = stage("Mevcut durum", _current_state, inv, d)
    if cur is not None:
        inv.sheets.insert(0, cur)
    inv.sheets.append(Sheet("Uyarılar", ["Uyarı"], [[w] for w in inv.warnings]))     # boşsa _order_sheets atar
    _order_sheets(inv)
    return inv


# Envanter sayfa sırası; listede olmayan (yeni) sayfalar 'Bloklar'dan sonra gelir. Boş sayfa yazılmaz.
# 'Teyit edilecekler' her zaman sonda.
SHEET_ORDER = ("Mevcut durum", "Hardware", "CPU parametreleri", "PROFIBUS baud", "Block klasörleri", "Bloklar", "Blok detayı", "Modbus",
               "Plant hierarchy", CHART_SUMMARY_SHEET, None, "OS projeleri", OS_DETAIL_SHEET, "WinCC bağlantıları", "Bağlantılar", "Arayüzler",
               "Projeler", "Backup kapsamı", confirm_mod.SHEET_DATA_INV, confirm_mod.SHEET_SITE_INV, "Uyarılar",
               confirm_mod.SHEET_INVENTORY)


def _clean_warnings(inv: Inventory) -> None:
    """Uyarılar sayfasında belirsizlik dili olmaz: yasak kalıplı uyarı teyit listesine aksiyon olarak taşınır;
    export-yok uyarısı (yöntem açıklaması) HW teyit maddesinde zaten var."""
    keep = []
    for w in inv.warnings:
        if "binary fallback" in w:
            continue
        if confirm_mod.is_clean(w):
            keep.append(w)
        else:
            inv.add_confirm("Backup yapısı", f"{w} — kontrol edip teyit edin")
    inv.warnings = keep


def _confirm_sheet(inv: Inventory) -> Sheet:
    return Sheet(confirm_mod.SHEET_INVENTORY, ["Sorumlu", "Konu", "Yapılacak", "Nerede"],
                 [[c.owner or confirm_mod.owner_of(c), c.topic, c.action, c.where] for c in inv.confirm_view()],
                 note="Backup'tan kesin okunamayan her şey burada; ana sayfalarda yalnız doğrulanmış bilgi var.")


def _order_sheets(inv: Inventory) -> None:
    rest = SHEET_ORDER.index(None)
    rank = {n: i for i, n in enumerate(SHEET_ORDER) if n}
    inv.sheets = [s for s in inv.sheets if s.name != confirm_mod.SHEET_INVENTORY]
    inv.sheets.append(_confirm_sheet(inv))
    inv.sheets = sorted((s for s in inv.sheets if s.rows), key=lambda s: rank.get(s.name, rest))


def build_inventory(path: Path, log=None) -> Inventory:
    with open_source(path, log) as src:
        return build_inventory_source(src, log)


def write_xlsx(inv: Inventory, path: Path, sheets: list[Sheet] | None = None) -> Path:
    """Boş sayfa yazılmaz. sheets: varsayılan envanter sayfaları (semboller.xlsx için inv.symbol_sheets)."""
    wb = Workbook()
    for s in (inv.sheets if sheets is None else sheets):
        if not s.rows:
            continue
        note_lines = textwrap.wrap(s.note, 150) if s.note else []
        data = [list(s.headers)] + [[Cell(v, "wrap") if i in s.wrap_cols and v != "" else v for i, v in enumerate(r)]
                                    for r in s.rows]
        ncol = max(len(r) for r in data)
        if s.widths:
            widths = (list(s.widths) + [12] * ncol)[:ncol]
        else:                                           # not satırı genişliği belirlemesin: sadece başlık + veri
            widths = [0] * ncol
            for r in data[:3000]:
                for i, v in enumerate(r):
                    txt = str(v.v if hasattr(v, "v") else v)
                    widths[i] = max(widths[i], min(max((len(x) for x in txt.split("\n")), default=0), 70))
        k = len(note_lines)
        wb.add_sheet(s.name, [[Cell(x, "gray")] for x in note_lines] + data, header_rows={k}, filter_row=k,
                     filter_last=len(s.rows), freeze=k + 1, widths=widths)
    return wb.save(path)


def render_html(inv: Inventory) -> str:
    e = html.escape
    toc, body = [], []
    for i, s in enumerate(x for x in inv.sheets if x.rows and x.name not in XLSX_ONLY_SHEETS):
        title = confirm_mod.HEADING if s.name == confirm_mod.SHEET_INVENTORY else s.name
        sid = "teyit" if title == confirm_mod.HEADING else f"t{i}"
        toc.append(f'<a href="#{sid}">{e(title)} ({len(s.rows)})</a>')
        rows = [["Evet" if v is True else "Hayır" if v is False else v for v in r] for r in s.rows[:HTML_ROW_LIMIT]]
        more = (f'<div class="caption">İlk {HTML_ROW_LIMIT} / {len(s.rows)} satır gösteriliyor — tam liste envanter.xlsx içinde.</div>'
                if len(s.rows) > HTML_ROW_LIMIT else "")
        table = ("<div class='tw'><table><thead><tr>" + "".join(f"<th>{e(h)}</th>" for h in s.headers) + "</tr></thead><tbody>"
                 + "".join("<tr>" + "".join(f"<td>{e(str(v))}</td>" for v in r) + "</tr>" for r in rows)
                 + "</tbody></table></div>")
        if s.name == "Bağlantılar":          # etkileşimli NetPro görünümü (ayrı modül); yoksa / hata verirse tablo
            try:
                from . import netpro_diagram
                fn = getattr(netpro_diagram, "render", None)
                diagram = fn(inv) if fn else None
                if isinstance(diagram, str) and diagram.strip():
                    table, more = diagram, ""
            except ImportError:
                pass
            except Exception:  # noqa: BLE001 - görünüm opsiyonel
                pass
        body.append(f'<section id="{sid}"><h2>{e(title)}</h2>' + (f'<div class="note">{e(s.note)}</div>' if s.note else "")
                    + table + more + "</section>")
    return f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>PCS 7 Envanter</title>
<style>{_css()} nav a {{ display:inline-block; margin: 2px 14px 2px 0; }}</style></head><body>
<header><div class="topline">SIMATIC PCS 7 · Proje envanteri</div><h1>Backup envanteri</h1>
<div class="sub">{e(inv.created)} · Kaynak: {e(inv.source)} · Değerlendirme içermez, sadece backup'ta bulunanlar listelenir.</div></header>
<nav>{''.join(toc)}</nav><main>{''.join(body)}</main>
<footer>pcs7_analyzer {e(__version__)} · Envanter modu</footer></body></html>"""


def write_outputs(inv: Inventory, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_xlsx(inv, out_dir / "envanter.xlsx")
    if any(s.rows for s in inv.symbol_sheets):          # symbol table envantere girmez, ayrı dosya
        write_xlsx(inv, out_dir / "semboller.xlsx", inv.symbol_sheets)
    p = out_dir / "envanter.html"
    p.write_text(render_html(inv), encoding="utf-8")
    (out_dir / "yapi_tanisi.txt").write_text(inv.diagnostics, encoding="utf-8")
    if inv.blockmap_diag:
        (out_dir / "blockmap_tanisi.txt").write_text(inv.blockmap_diag, encoding="utf-8")
    return p


__all__ = ["Inventory", "build_inventory", "build_inventory_source", "write_outputs", "write_xlsx", "diagnostics"]
