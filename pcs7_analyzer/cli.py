"""
Komut satırı.

  python -m pcs7_analyzer                         -> pencere (GUI)
  python -m pcs7_analyzer <klasör|backup.zip>     -> tam analiz, rapor ./pcs7_rapor/ altına
  python -m pcs7_analyzer <..> --discover         -> sadece keşif
  python -m pcs7_analyzer --demo <klasör>         -> sahte demo projesi üret
  python -m pcs7_analyzer --list-checks

Kaynağa asla yazılmaz: çıktı klasörü kaynak klasörün içindeyse reddedilir.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

from . import __version__
from .checks import CHECKS

# Program PCS 7 V10.0 SP2'ye upgrade için özelleşmiştir (hangi versiyondan gelinirse gelinsin hedef budur).
TARGET = "V10.0SP2"
TARGET_LABEL = "PCS 7 V10.0 SP2"
DEFAULT_TARGET = TARGET


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pcs7_analyzer",
                                description="PCS 7 proje backup'ı (klasör veya .zip) offline upgrade ön değerlendirmesi")
    p.add_argument("source", type=Path, nargs="?", help="Proje / multiproject backup klasörü veya .zip (salt okunur)")
    p.add_argument("-o", "--out-dir", type=Path, help="Rapor klasörü (varsayılan: ./pcs7_rapor/<isim>_<tarih>)")
    p.add_argument("--released", type=Path, help="Released Modules CSV (varsayılan: gömülü V10.0 SP2 listesi)")
    p.add_argument("--template", type=Path, help="Word template (.dotx) (varsayılan: gömülü template)")
    p.add_argument("--author", help="Header'da ad (ayarlara kaydedilir)")
    p.add_argument("--department", help="Header'da departman (ayarlara kaydedilir)")
    p.add_argument("--customer", help="Kapak üst satırı (varsayılan: multiproject adları)")
    p.add_argument("--inventory", action="store_true",
                   help="Envanter modu: backup'taki her şeyi listele (Excel + HTML), değerlendirme yapma")
    p.add_argument("--exports", type=Path, action="append", default=[],
                   help="WinCC Configuration Studio export klasörü/dosyası (backup dışındaysa); birden fazla verilebilir")
    p.add_argument("--manual", type=Path, help="Manuel girişler JSON (PO, archive tag, PC station listesi…); "
                                              "şablon: data/manuel_giris_ornek.json")
    p.add_argument("--isterler", type=Path, metavar="FORM.xlsx",
                   help="Müşteri isterleri formu (boş form: `isterler-formu -o dosya.xlsx`); teklif, rapor ve teyit listesi buna göre")
    p.add_argument("--collect", action="store_true",
                   help="Paketle: sadece analiz için gereken dosyaları küçük bir zip'e topla (paylaşım için); "
                        "paket bu programla orijinal backup gibi analiz edilir")
    p.add_argument("--deep", action="store_true",
                   help="--collect ile: derin paket (chart içeriği DOTS deposu, CPU verisi, ES_GLOB; büyük, ek ≤ 1,5 GB)")
    p.add_argument("--no-inventory", action="store_true",
                   help="Analizle birlikte envanter (envanter.xlsx) üretme (büyük backup'ta süreyi kısaltır)")
    p.add_argument("--profile", choices=["teklif", "musteri", "muhendis"], default="teklif",
                   help="report_ir.json okuyucu profili (teklif / musteri = Word raporu, muhendis = tam rapor)")
    p.add_argument("--compare-to", type=Path, metavar="ÖNCEKİ_KLASÖR",
                   help="Önceki rapor klasörü: yeni / kapanan / değişen bulgular -> revizyon.md")
    p.add_argument("--discover", action="store_true", help="Sadece keşif: yapı raporu, analiz yok")
    p.add_argument("--open", action="store_true", help="Bitince HTML raporu tarayıcıda aç")
    p.add_argument("--demo", type=Path, metavar="KLASÖR", help="Bu klasöre sahte demo backup'ı üret ve analiz et")
    p.add_argument("--list-checks", action="store_true", help="Tanımlı kontrolleri listele")
    p.add_argument("--gui", action="store_true", help="Pencereyi aç")
    p.add_argument("--support-bundle", type=Path, metavar="ÇIKTI_KLASÖRÜ",
                   help="Tanı dosyalarını (maskeli) tek zip'e koy; -o zip yolu (varsayılan: klasör yanında destek_paketi.zip)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _inside(path: Path, root: Path) -> bool:
    path, root = path.resolve(), root.resolve()
    return path == root or root in path.parents


def _list_checks() -> str:
    rows = ["| ID | Konu | Severity | Referans | Durum |", "|---|---|---|---|---|"]
    for c in CHECKS:
        rows.append(f"| {c.id} | {c.title} | {c.severity.value} | {c.manual_ref} | {'var' if c.implemented else 'planlandı'} |")
    return "\n".join(rows)


def default_out_dir(source: Path, root: Path | None = None) -> Path:
    """Varsayılan: Belgeler/PCS7_Raporlar/<isim>_<tarih> (Belgeler yoksa çalışma klasörü)."""
    name = re.sub(r"[^\w.-]+", "_", source.stem or "proje")
    if root is None:
        docs = Path.home() / "Documents"
        root = (docs if docs.is_dir() else Path.cwd()) / "PCS7_Raporlar"
    base = Path(root) / f"{name}_{datetime.now():%Y%m%d_%H%M}"
    p, i = base, 2
    while p.exists():                      # aynı dakikada ikinci çalıştırma önceki raporun üstüne yazmasın
        p, i = base.with_name(f"{base.name}_{i}"), i + 1
    return p


def _tee_log(log, path: Path):
    """Log mesajlarını ekrana ve çıktı klasöründeki log.txt'ye yazar (sorun bildirirken paylaşılabilir)."""
    try:
        path.write_text(f"pcs7_analyzer {__version__} — {datetime.now():%Y-%m-%d %H:%M}\n", encoding="utf-8")
    except OSError:
        return log

    def tee(msg):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(f"{msg}\n")
        except OSError:
            pass
        log(msg)
    return tee


def leaf_name(p) -> str:
    """Kullanıcı çıktısında backup yolu yerine sadece klasör / zip adı (mutlak yol sızmaz)."""
    s = str(p).replace("\\", "/").rstrip("/")
    return s.rsplit("/", 1)[-1] or str(p)


def _index(out_dir: Path, source: Path, mode: str, log) -> Path | None:
    """index.html (giriş sayfası) yazar; hata raporları engellemez."""
    try:
        from .index_page import write_index
        return write_index(out_dir, source, mode)
    except Exception as e:  # noqa: BLE001
        import traceback as _tb
        log(f"UYARI: index.html üretilemedi ({type(e).__name__}: {e})")
        log(_tb.format_exc())
        return None


def index_path(result: Path) -> Path:
    """run()'ın döndürdüğü dosyanın klasöründeki index.html (yoksa dosyanın kendisi)."""
    p = Path(result).parent / "index.html"
    return p if p.is_file() else Path(result)


class UsageError(ValueError):
    """Kullanıcı girdisi hatası (komut satırında kullanım mesajı olarak gösterilir)."""


def run(source: Path, out_dir: Path | None = None, target: str = TARGET, released: Path | None = None,
        discover_only: bool = False, log=print, template: Path | None = None, author: str | None = None,
        department: str | None = None, customer: str | None = None, inventory: bool = False,
        manual=None, exports: list[Path] | None = None, with_inventory: bool = True, collect: bool = False,
        profile: str = "teklif", compare_to: Path | None = None, isterler: Path | None = None,
        deep: bool = False) -> Path:
    """Analizi (veya envanteri) çalıştırır, çıktıları yazar ve ana HTML dosyasının yolunu döndürür.
    with_inventory: analizle birlikte envanter (envanter.xlsx, Mevcut durum sayfası) de üretilir; kaynak bir kez açılır."""
    from . import settings
    from .analyze import analyze_source
    from .source import open_source
    from .discovery import discover, render_markdown as render_discovery
    from .report import ReportMeta, build_document, render_html, render_json, render_markdown

    source = Path(source)
    out_dir = Path(out_dir) if out_dir else default_out_dir(source)
    if source.is_dir() and _inside(out_dir, source):
        raise UsageError(f"Çıktı kaynak klasörün içine yazılamaz (salt okuma kuralı): {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    log = _tee_log(log, out_dir / "log.txt")

    if collect:
        from .collect import collect as do_collect
        name = re.sub(r"[^\w.-]+", "_", source.stem or "backup")
        z = out_dir / f"{name}_paket.zip"
        do_collect(source, z, log, deep=deep)
        log("Paket müşteri verisi içerir (block / symbol adları, HW, script'ler): paylaşmadan önce veri kullanım "
            "kurallarını teyit edin.")
        _index(out_dir, source, "collect", log)
        return z

    if inventory:
        from .inventory import build_inventory, write_outputs
        from .index_page import write_inventory_summary
        from .inventory import build_inventory_source
        with open_source(source, log) as src:
            src.label = leaf_name(src.label)          # çıktılarda mutlak yol yok
            inv = build_inventory_source(src, log)
        p = write_outputs(inv, out_dir)
        write_inventory_summary(inv, out_dir)
        log(f"Envanter: {out_dir / 'envanter.xlsx'}")
        log(f"Yapı tanısı (müşteri verisi içermez): {out_dir / 'yapi_tanisi.txt'}")
        _index(out_dir, source, "inventory", log)
        return p

    if discover_only:
        r = discover(source, progress=log)
        p = out_dir / "kesif.md"
        p.write_text(render_discovery(r), encoding="utf-8")
        log(f"Keşif raporu: {p}")
        _index(out_dir, source, "discover", log)
        return p

    st = settings.load()
    meta = ReportMeta(author=author if author is not None else st.get("author", ""),
                      department=department if department is not None else st.get("department", ""),
                      customer=customer or "")
    from .analyze import ManualInputs
    from . import isterler as ister_mod
    try:
        ist = ister_mod.load_optional(isterler)
    except ValueError as e:
        raise UsageError(str(e)) from e
    if ist is not None:
        manual = ister_mod.merge_manual(ist.to_manual(), manual)      # form 'Mevcut lisanslar'; JSON / pencere girdisi öncelikli
        meta.customer = meta.customer or str(ist.get("musteri_adi") or "")
    with open_source(source, log) as src:
        src.label = leaf_name(src.label)              # çıktılarda mutlak yol yok (analiz içinde tam path kalır)
        an = analyze_source(src, target, released, log, manual if manual is not None else ManualInputs(), exports)
        an.isterler = ist
        from .report_ir import input_hash
        src_hash = input_hash(src.entries)
        try:                                              # DAHİLİ DBF başlık kataloğu (forensic_coverage.json); kaynak kapanmadan
            from .forensics import dbf_catalog
            an.dbf_catalog = dbf_catalog(src)
        except Exception:  # noqa: BLE001 - katalog analizi engellemez
            an.dbf_catalog = None
        for attr in ("installed_sw_files",):          # yazılan rapor.json'da yalnız dosya adı (yolda PC / müşteri adı olabilir)
            try:
                setattr(an.discovery, attr, [leaf_name(x) for x in getattr(an.discovery, attr, [])])
            except Exception:  # noqa: BLE001
                pass
        if with_inventory:
            log("Envanter (mevcut durum)...")
            try:
                from .index_page import write_inventory_summary
                from .inventory import build_inventory_source, write_outputs
                inv = build_inventory_source(src, log, analysis=an)      # OS detayı / PO analizden (tekrar okunmaz)
                write_outputs(inv, out_dir)
                write_inventory_summary(inv, out_dir)
                log(f"Envanter: {out_dir / 'envanter.xlsx'}")
            except Exception as e:  # noqa: BLE001 - envanter hatası analiz raporunu engellemez
                import traceback as _tb
                log(f"UYARI: envanter üretilemedi ({type(e).__name__}: {e})")
                log(_tb.format_exc())
    if ist is not None and isterler is not None and not isinstance(isterler, ister_mod.Isterler):
        ister_mod.copy_used(Path(isterler), out_dir, log)         # izlenebilirlik: kullanılan form çıktı klasörüne
    kb_db = settings.find_kb()
    if kb_db:
        try:
            from .kb import refs_for_findings
            an.kb_refs = refs_for_findings(kb_db, an.findings, an.target.replace("SP", " SP"))
            log(f"Doküman referansları: {kb_db} ({sum(1 for v in an.kb_refs.values() if v)} bulgu)")
        except Exception as e:  # noqa: BLE001
            an.unknown.add("kb", str(kb_db), f"doküman referansı alınamadı ({type(e).__name__}: {e})")
    # Her çıktı ayrı üretilir: biri hata verirse diğerleri yine yazılır.
    import traceback
    failed = []

    def out(name, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            failed.append(name)
            log(f"UYARI: {name} üretilemedi ({type(e).__name__}: {e})")
            log(traceback.format_exc())

    html_p = out_dir / "rapor.html"
    out("rapor.json", lambda: (out_dir / "rapor.json").write_text(render_json(an), encoding="utf-8"))
    out("rapor.html", lambda: html_p.write_text(render_html(an, build_document(an), meta), encoding="utf-8"))
    out("rapor.md", lambda: (out_dir / "rapor.md").write_text(render_markdown(an, build_document(an), meta),
                                                              encoding="utf-8"))

    def excel():
        from .excel_report import write_excel
        write_excel(an, out_dir / "rapor.xlsx", meta)
        log(f"Excel rapor: {out_dir / 'rapor.xlsx'}")
    out("rapor.xlsx", excel)
    tpl = settings.find_template(str(template) if template else None)
    if tpl:
        from .word import TemplateError, render_docx

        def word():
            try:
                p = render_docx(an, build_document(an, full=False), meta, tpl, out_dir / "rapor.docx")
                log(f"Word rapor: {p}")
            except TemplateError as e:
                log(f"Word rapor üretilemedi: {e}")
        out("rapor.docx", word)
    else:
        log("Word template (.dotx) seçilmedi: rapor.docx üretilmedi (HTML/MD/JSON üretildi).")
    def bm_diag():
        if an.blockmap is not None:
            from .blockmap import diagnostics as bm_diagnostics
            (out_dir / "blockmap_tanisi.txt").write_text(bm_diagnostics(an.blockmap), encoding="utf-8")
    out("blockmap_tanisi.txt", bm_diag)

    def extras():
        import json as _json
        from .readiness import findings_json
        (out_dir / "findings.json").write_text(_json.dumps(findings_json(an), ensure_ascii=False, indent=1, default=str),
                                               encoding="utf-8")
        (out_dir / "unknown.log").write_text(an.unknown.to_log(), encoding="utf-8")
    out("findings.json / unknown.log", extras)

    def forensic():
        import json as _json
        from .forensics import forensic_extras
        from .readiness import forensic_coverage
        data = forensic_coverage(an)
        data.update(forensic_extras(an))
        (out_dir / "forensic_coverage.json").write_text(
            _json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    out("forensic_coverage.json", forensic)

    def bmap():
        import json as _json
        from .readiness import backup_map
        (out_dir / "backup_map.json").write_text(
            _json.dumps(backup_map(an), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    out("backup_map.json", bmap)

    def ir_and_rev():
        from .report_ir import PROFILES, build_ir, dumps
        ir = build_ir(an, build_document(an, full=PROFILES.get(profile, False)), profile, src_hash,
                      {"source": Path(source).name, "author": meta.author, "department": meta.department})
        if compare_to:
            out("revizyon.md", lambda: _revision(ir, compare_to, out_dir, log))
        (out_dir / "report_ir.json").write_text(dumps(ir), encoding="utf-8")
    out("report_ir.json", ir_and_rev)

    def roadmap():
        try:
            from .roadmap import write_roadmap
        except ModuleNotFoundError as e:
            if e.name and e.name.endswith("roadmap"):
                return                   # yol haritası modülü bu sürümde yok
            raise
        p = write_roadmap(an, out_dir, meta)
        log(f"Yol haritası: {p or out_dir / 'yol_haritasi.html'}")
    out("yol_haritasi.html", roadmap)

    def pricing_files():
        from .pricing import write_outputs as write_pricing
        write_pricing(an, out_dir, st, customer, None, log, ist)
    out("fiyatlama_taslak.xlsx", pricing_files)

    def qa():
        from .qa import write_report
        p, n_err = write_report(out_dir)
        log(f"QA: {'GEÇMEDİ, ' + str(n_err) + ' hata' if n_err else 'geçti'} ({p.name})")
    out("qa_report.md", qa)
    if len(an.unknown):
        log(f"Analiz edilemeyen: {len(an.unknown)} (unknown.log)")
    from .report import visible_warnings
    n_warn = len(visible_warnings(an))                 # Ek B satırlarıyla aynı sayı (unknown.log'dakiler ayrı)
    if n_warn:
        log(f"{n_warn} uyarı var (raporun 'Keşif ve uyarılar' ekinde).")
    if len(an.warnings) > n_warn:
        log(f"{len(an.warnings) - n_warn} okuma uyarısı unknown.log'da.")
    if "rapor.html" in failed:
        alt = next((out_dir / n for n in ("rapor.xlsx", "rapor.md", "rapor.json") if (out_dir / n).exists()), None)
        if alt is None:
            raise RuntimeError("Hiçbir rapor dosyası üretilemedi (log'a bakın)")
        html_p = alt
    from .parsers.subblk import clear_cache
    clear_cache()
    if compare_to:                      # önceki çıktıyla tüm çıktı farkı (station, OS, block, bulgu, teklif, QA)
        try:
            from .outdiff import compare_outputs, write_outputs as write_diff
            rows, meta = compare_outputs(Path(compare_to), out_dir)
            write_diff(rows, meta, out_dir)
            log(f"Önceki çıktıyla fark: {len(rows)} satır (cikti_farki.md)")
        except Exception as e:  # noqa: BLE001 - fark dosyası analiz çıktısını engellemez
            log(f"Çıktı farkı yazılamadı: {type(e).__name__}: {e}")
    log(f"Rapor: {html_p}")
    _index(out_dir, source, "analysis", log)
    return html_p


def _revision(ir: dict, compare_to: Path, out_dir: Path, log) -> None:
    import json
    from .revision import diff, load_findings, previous_revision, render
    d = diff(load_findings(compare_to), json.loads((out_dir / "findings.json").read_text(encoding="utf-8")))
    rev = previous_revision(compare_to) + 1
    ir["revision"] = rev
    ir["revision_diff"] = {k: len(v) for k, v in d.items()}
    (out_dir / "revizyon.md").write_text(render(d, compare_to, rev), encoding="utf-8")
    log(f"Revizyon r{rev}: {len(d['new'])} yeni, {len(d['closed'])} kapanan, {len(d['changed'])} değişen (revizyon.md)")


SUBCOMMANDS = ("compare", "kb", "diag", "qa", "learn", "extract-style", "release-check", "teklif", "fiyatlama",
               "isterler-formu", "fark")


def _support_bundle(folder: Path, dest: Path | None) -> int:
    from . import support_bundle as sb
    if not folder.is_dir():
        print(f"Klasör bulunamadı: {folder}", file=sys.stderr)
        return 2
    print("Destek paketine girecek dosyalar (yollar maskelenir):")
    print(sb.describe(folder))
    print("Göndermeden önce içeriği kontrol edin.")
    try:
        z, _ = sb.build(folder, dest or folder.resolve().parent / "destek_paketi.zip")
    except (OSError, ValueError) as e:
        print(f"Destek paketi oluşturulamadı: {e}", file=sys.stderr)
        return 1
    print(z)
    return 0


def _sub_main(argv: list[str]) -> int:
    """Alt komutlar: compare A B / kb build|search / diag <arşiv>. Ana kullanım (analiz) değişmedi."""
    cmd, rest = argv[0], argv[1:]
    if cmd == "kb":
        from .kb import main as kb_main
        return kb_main(rest)
    if cmd == "release-check":
        # Argümansız (ve PCS7_TEST_PROJECT yok) veya --self: sürüm + CHANGELOG + demo QA öz-kontrolü.
        # Backup / --expected verilirse eski davranış (expected_local.json regresyonu).
        if rest == ["--self"] or (not rest and not os.environ.get("PCS7_TEST_PROJECT")):
            from .release_selfcheck import main as self_main
            return self_main()
        from .release_check import main as rc_main
        return rc_main(rest)
    if cmd == "learn":
        from .learn import main as learn_main
        return learn_main(rest)
    if cmd == "extract-style":
        from .docx_style import main as style_main
        return style_main(rest)
    if cmd == "isterler-formu":
        ip = argparse.ArgumentParser(prog="pcs7_analyzer isterler-formu", description="Boş 'Müşteri isterleri' Excel formu üretir")
        ip.add_argument("-o", "--out", type=Path, default=Path("musteri_isterleri.xlsx"), help="Çıktı .xlsx (varsayılan: musteri_isterleri.xlsx)")
        ia = ip.parse_args(rest)
        from .isterler import write_form
        print(write_form(ia.out))
        return 0
    if cmd in ("teklif", "fiyatlama"):          # 'fiyatlama' = takma ad
        fp = argparse.ArgumentParser(prog=f"pcs7_analyzer {cmd}",
                                     description="Backup'tan teklif taslağı (fiyat yok); --template ile kendi şablonunuzu doldurur")
        fp.add_argument("source", type=Path, nargs="+",
                        help="Backup klasörü veya .zip (salt okunur); birden çok backup = çok hatlı tek teklif (her biri için --hat)")
        fp.add_argument("--hat", action="append", default=[], metavar="AD",
                        help="Hat adı (backup sayısı kadar, backup sırasıyla): ürün grupları ve Mühendislik satırları hat adıyla ayrılır")
        fp.add_argument("--template", type=Path, help="Boş fiyatlama şablonu (.xlsx); doldurulmuş kopya teklif_taslak.xlsx")
        fp.add_argument("-o", "--out-dir", type=Path)
        fp.add_argument("--customer", help="Teknik açıklamalarda müşteri adı (varsayılan: 'Müşteri')")
        fp.add_argument("--isterler", type=Path, metavar="FORM.xlsx", help="Müşteri isterleri formu")
        fa = fp.parse_args(rest)
        if fa.isterler and not fa.isterler.is_file():
            fp.error(f"ister formu bulunamadı: {fa.isterler}")
        sources = list(fa.source)
        multi = len(sources) > 1
        if multi:
            from .offer.multi import check_hats
            try:
                fa.hat = check_hats(sources, fa.hat)
            except ValueError as e:
                fp.error(str(e))
        elif len(fa.hat) > 1:
            fp.error(f"her backup için bir --hat adı verilmeli: 1 backup, {len(fa.hat)} hat adı")
        for s in sources:
            if not s.exists():
                fp.error(f"bulunamadı: {s}")
        if fa.template and not fa.template.is_file():
            fp.error(f"şablon bulunamadı: {fa.template}")
        out = fa.out_dir or default_out_dir(sources[0])
        for s in sources:
            if s.is_dir() and _inside(out, s):
                fp.error(f"çıktı kaynak klasörün içine yazılamaz (salt okuma kuralı): {out}")

        def flog(msg):
            print(msg, file=sys.stderr)
        try:
            if multi:
                from .offer.multi import run_multi
                files = run_multi(sources, fa.hat, out, fa.template, fa.customer, flog, fa.isterler)
            else:                                   # tek backup: eski yol aynen (--hat verilse de hat öneki yazılmaz)
                from .pricing import run_pricing
                files = run_pricing(sources[0], out, fa.template, fa.customer, flog, fa.isterler)
        except ValueError as e:
            fp.error(str(e))
        for p in files:
            print(p)
        return 0
    if cmd == "fark":
        dp = argparse.ArgumentParser(prog="pcs7_analyzer fark",
                                     description="İki çıktı klasörünü (veya zip'ini) karşılaştır: eski ↔ yeni sürüm, tam backup ↔ paket")
        dp.add_argument("a", type=Path, help="Çıktı A (klasör / zip)")
        dp.add_argument("b", type=Path, help="Çıktı B (klasör / zip)")
        dp.add_argument("-o", "--out-dir", type=Path, help="cikti_farki.md klasörü (varsayılan: B klasörü)")
        fa = dp.parse_args(rest)
        for p in (fa.a, fa.b):
            if not p.exists():
                dp.error(f"bulunamadı: {p}")
        from .outdiff import compare_outputs, write_outputs as write_diff
        try:
            rows, meta = compare_outputs(fa.a, fa.b)
        except FileNotFoundError as e:
            dp.error(str(e))
        out = fa.out_dir or (fa.b if fa.b.is_dir() else fa.b.parent)
        md = write_diff(rows, meta, out)
        print(md)
        print(f"{len(rows)} fark", file=sys.stderr)
        return 0
    if cmd == "qa":
        qp = argparse.ArgumentParser(prog="pcs7_analyzer qa", description="Rapor klasöründe QA (qa_report.md)")
        qp.add_argument("folder", type=Path)
        qa_args = qp.parse_args(rest)
        if not qa_args.folder.is_dir():
            qp.error(f"klasör bulunamadı: {qa_args.folder}")
        from .qa import write_report
        p, n_err = write_report(qa_args.folder)
        print(p)
        return 1 if n_err else 0
    ap = argparse.ArgumentParser(prog=f"pcs7_analyzer {cmd}")
    if cmd == "compare":
        ap.add_argument("a", type=Path, help="Backup A (klasör / zip)")
        ap.add_argument("b", type=Path, help="Backup B (klasör / zip)")
    else:
        ap.add_argument("source", type=Path, help="DIAGNOSTICS arşivi / klasörü")
    ap.add_argument("-o", "--out-dir", type=Path)
    a = ap.parse_args(rest)

    def log(msg):
        print(msg, file=sys.stderr)
    if cmd == "compare":
        from .compare import compare, write_outputs
        for p in (a.a, a.b):
            if not p.exists():
                ap.error(f"bulunamadı: {p}")
        out = a.out_dir or default_out_dir(Path(f"{a.a.stem}_vs_{a.b.stem}"))
        res = compare(a.a, a.b, log)
        p = write_outputs(res, out)
        _index(out, Path(f"{leaf_name(a.a)} ↔ {leaf_name(a.b)}"), "compare", log)
    else:
        if not a.source.exists():
            ap.error(f"bulunamadı: {a.source}")
        from .parsers.diag import scan_diagnostics
        from .source import open_source
        out = a.out_dir or default_out_dir(a.source)
        out.mkdir(parents=True, exist_ok=True)
        with open_source(a.source, log) as src:
            res = scan_diagnostics(src.entries, src.read_bytes)
        p = _write_diag(res, out)
    print(p)
    return 0


def _write_diag(res, out: Path) -> Path:
    import json
    from dataclasses import asdict
    lines = ["# Diagnostics", "", "## Bulgular", "", "| Bulgu | Önem | Güven | Detay | Kaynak |", "|---|---|---|---|---|"]
    lines += [f"| {f.title} | {f.severity} | {f.confidence} | {f.detail} | {f.source} |" for f in res.findings]
    lines += ["", "## Zaman çizelgesi", "", "| Zaman | Kategori | Olay | Dosya |", "|---|---|---|---|"]
    lines += [f"| {e.ts or '-'} | {e.category} | {e.text.replace('|', '/')} | {e.source} |" for e in res.events[:2000]]
    if res.warnings:
        lines += ["", "## Uyarılar", ""] + [f"- {w}" for w in res.warnings]
    p = out / "diag.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    def clean(o):
        if isinstance(o, dict):
            return {(k if isinstance(k, (str, int, float, bool)) or k is None else " / ".join(map(str, k))
                     if isinstance(k, tuple) else str(k)): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple, set)):
            return [clean(v) for v in o]
        return o
    (out / "diag.json").write_text(json.dumps(clean(asdict(res)), ensure_ascii=False, indent=1, default=str),
                                   encoding="utf-8")
    return p


_CTX: dict = {}


def _log_unexpected(tb: str) -> str:
    """Traceback'i log.txt'ye ekler (çıktı klasörü, yoksa ayar klasörü); yolu döndürür."""
    from . import settings
    out = _CTX.get("out_dir")
    for d in ([Path(out)] if out else []) + [settings.settings_path().parent]:
        try:
            d.mkdir(parents=True, exist_ok=True)
            p = d / "log.txt"
            with open(p, "a", encoding="utf-8") as f:
                f.write(f"\n--- HATA {datetime.now():%Y-%m-%d %H:%M} (pcs7_analyzer {__version__}) ---\n{tb}\n")
            return str(p)
        except OSError:
            continue
    return "log.txt"


def main(argv: list[str] | None = None) -> int:
    """Kullanıcıya traceback göstermez: beklenmedik hata -> kısa Türkçe mesaj + log.txt, çıkış kodu 1."""
    _CTX.clear()
    try:
        return _main(argv)
    except KeyboardInterrupt:
        print("İptal edildi.", file=sys.stderr)
        return 130
    except Exception as e:  # noqa: BLE001  (SystemExit geçer)
        import traceback
        where = _log_unexpected(traceback.format_exc())
        print(f"Beklenmeyen hata: {type(e).__name__}: {e}\nAyrıntı (traceback): {where}", file=sys.stderr)
        return 1


def _is_bad_zip(e: BaseException) -> bool:
    import zipfile
    try:
        from .source import BadArchive
        bad: tuple = (BadArchive,)
    except ImportError:
        bad = ()
    return isinstance(e, (zipfile.BadZipFile,) + bad)


def _main(argv: list[str] | None = None) -> int:
    import os
    if sys.stdout is None:        # windowed exe: konsol yok
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    for stream in (sys.stdout, sys.stderr):   # cp1252 pipe/dosya: Türkçe karakterde çökme yok
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in SUBCOMMANDS:
        return _sub_main(argv)
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_checks:
        print(_list_checks())
        return 0
    if args.support_bundle is not None:
        return _support_bundle(args.support_bundle, args.out_dir)
    _CTX["out_dir"] = args.out_dir if args.out_dir and args.out_dir.is_dir() else None
    if args.gui or (args.source is None and args.demo is None):
        from .gui import main as gui_main
        return gui_main()
    if args.demo is not None:
        from .demo import build_demo_project
        args.demo.mkdir(parents=True, exist_ok=True)
        src = build_demo_project(args.demo)
        print(f"Demo backup: {src}")
        args.source = src
        args.out_dir = args.out_dir or (args.demo / "rapor")

    src: Path = args.source
    if not src.exists():
        parser.error(f"bulunamadı: {src}")
    if args.out_dir is not None and src.is_dir() and _inside(args.out_dir, src):
        parser.error(f"çıktı kaynak klasörün içine yazılamaz (salt okuma kuralı): {args.out_dir}")

    def log(msg):
        print(msg, file=sys.stderr)

    from . import settings
    settings.save({k: v for k, v in (("author", args.author), ("department", args.department),
                                       ("template", str(args.template) if args.template else None)) if v})
    try:
        from .analyze import ManualInputs
        try:
            manual = ManualInputs.load(args.manual) if args.manual else None
        except (OSError, ValueError) as e:
            raise UsageError(f"--manual okunamadı: {args.manual} ({e})") from e
        out = run(src, args.out_dir, TARGET, args.released, args.discover, log, args.template,
                  args.author, args.department, args.customer, args.inventory, manual, args.exports,
                  with_inventory=not args.no_inventory, collect=args.collect, profile=args.profile,
                  compare_to=args.compare_to, isterler=args.isterler, deep=args.deep)
    except UsageError as e:
        parser.error(str(e))
    except Exception as e:  # noqa: BLE001
        if src.is_file() and (_is_bad_zip(e) or (isinstance(e, OSError) and not isinstance(e, PermissionError)
                                                  and src.suffix.lower() == ".zip")):
            parser.error("Zip dosyası bozuk veya okunamıyor")
        raise
    idx = index_path(out)
    if args.open:
        webbrowser.open(idx.resolve().as_uri())
    print(out)
    if idx.name == "index.html":
        from .index_page import summary_lines
        for line in summary_lines(idx.parent):
            print(f"  {line}")
        print(f"Özet sayfası: {idx}")
    return 0
