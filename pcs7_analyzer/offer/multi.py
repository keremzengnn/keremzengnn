"""Çok hat = çok backup, tek teklif (WP-M1).

`merge_drafts([(hat, PricingDraft)])` hat başına üretilmiş taslakları tek taslakta birleştirir:
- ürün grubu '<hat>: <grup>' (hat sırası korunur, her hattın grupları ardışık kalır; Opsiyon grupları hattın sonunda),
- Mühendislik / Downtime satırlarında `location = hat`,
- Teknik maddeleri: tüm hatlarda aynı olan madde tek kez, hatlar arasında farklı olan madde '<hat>: ' önekiyle,
- teyit konusu, risk konusu, diğer maliyet metni, Dayanak notları '<hat>: ' önekiyle.
Hat adı boşsa önek eklenmez (tek kaynakta sonuç `build_draft` çıktısıyla aynı kalır).
Lisans adetleri hat başına ayrı hesaplanır; hatlar arası paylaşım / indirim kuralı uygulanmaz.

`run_multi(...)` her backup'ı analiz eder, taslakları birleştirir ve `pricing.write_outputs` ile aynı çıktıları yazar.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from .. import pricing
from ..pricing import EngRow, PricingDraft, Product, Technical

SHARING_TOPIC = "Hatlar arası ortak ES / lisans paylaşımı"
SHARING_TEXT = "Hatlar arasında ortak ES / lisans paylaşımı olup olmadığı ekip kararıdır; adetler her hat için ayrı hesaplandı."


def _pre(hat: str, text: str) -> str:
    return f"{hat}: {text}" if hat and text else (hat if hat else text)


def _uniq(items: list) -> list:
    out: list = []
    for x in items:
        if x not in out:
            out.append(x)
    return out


def _merge_texts(per_hat: list[tuple[str, list[str]]]) -> list[str]:
    """Tüm hatlarda bulunan madde tek kez (öneksiz), diğerleri bulunduğu hattın önekiyle."""
    out: list[str] = []
    for hat, items in per_hat:
        for t in items:
            everywhere = all(t in other for _h, other in per_hat)
            line = t if everywhere or not hat else _pre(hat, t)
            if line not in out:
                out.append(line)
    return out


def _pre_group(hat: str, group: str) -> str:
    return _pre(hat, group)


def _merge_extra(parts: list[tuple[str, object]]):
    from .extra_sheets import ExtraData
    datas = [(h, x) for h, x in parts if x is not None]
    if not datas:
        return None
    out = ExtraData()
    for hat, x in datas:
        out.sidsi += [(_pre(hat, a), q) for a, q in x.sidsi]
        out.licenses += [(_pre(hat, k), have, want) for k, have, want in x.licenses]
        out.notes += [_pre(hat, n) for n in x.notes]
    return out


def merge_drafts(parts: list[tuple[str, PricingDraft]]) -> PricingDraft:
    """Hat başına taslakları tek taslakta birleştirir (bkz. modül açıklaması). Girdi taslakları değiştirilmez."""
    if not parts:
        raise ValueError("birleştirilecek taslak yok")
    hats = [(h or "").strip() for h, _d in parts]
    drafts = [d for _h, d in parts]
    out = PricingDraft(drafts[0].customer)
    for hat, d in zip(hats, drafts):
        out.products += [dataclasses.replace(p, group=_pre_group(hat, p.group), finding_ids=list(p.finding_ids))
                         for p in d.products]
        out.engineering += [dataclasses.replace(e, id=_pre(hat, e.id), location=hat or e.location,
                                                finding_ids=list(e.finding_ids)) for e in d.engineering]
        out.downtime += [dataclasses.replace(e, id=_pre(hat, e.id), location=hat or e.location,
                                             finding_ids=list(e.finding_ids)) for e in d.downtime]
        out.confirm += [(_pre(hat, c[0]),) + tuple(c[1:]) for c in d.confirm]
        out.risk_inputs += [(f, _pre(hat, t), s, sc, a) for f, t, s, sc, a in d.risk_inputs]
        out.other_costs += [(t, p, _pre(hat, x), q, w) for t, p, x, q, w in d.other_costs]
        out.po_notes += [_pre(hat, n) for n in d.po_notes]
        out.info_notes += [_pre(hat, n) for n in d.info_notes]
        out.ister_notes += [(_pre(hat, k), v) for k, v in d.ister_notes]
    tech = Technical()
    if len(parts) == 1:                          # tek taslak: içerik aynen (yalnız hat öneki)
        for fld in ("siemens", "customer", "out_of_scope"):
            setattr(tech, fld, list(getattr(drafts[0].technical, fld)))
    else:
        out.confirm = _uniq(out.confirm)
        out.other_costs = _uniq(out.other_costs)
        for fld in ("siemens", "customer", "out_of_scope"):
            setattr(tech, fld, _merge_texts([(h, list(getattr(d.technical, fld))) for h, d in zip(hats, drafts)]))
    out.technical = tech
    out.extra = _merge_extra(list(zip(hats, [d.extra for d in drafts])))
    if len([h for h in hats if h]) > 1:
        out.confirm.append((SHARING_TOPIC, SHARING_TEXT))
    return out


def check_hats(sources: list, hats: list[str] | None) -> list[str]:
    """Kaynak sayısı ile hat adları eşleşmeli, adlar dolu ve tekil olmalı; yoksa ValueError (temiz hata)."""
    hats = [h.strip() for h in (hats or [])]
    if len(sources) < 2:
        raise ValueError("çok hatlı teklif için en az iki backup gerekir")
    if len(hats) != len(sources):
        raise ValueError(f"her backup için bir --hat adı verilmeli: {len(sources)} backup, {len(hats)} hat adı")
    if not all(hats):
        raise ValueError("hat adı boş olamaz")
    if len({h.casefold() for h in hats}) != len(hats):
        raise ValueError("hat adları birbirinden farklı olmalı")
    return hats


def run_multi(sources: list[Path], hats: list[str], out_dir: Path, template: Path | None = None,
              customer: str | None = None, log=print, isterler=None) -> list[Path]:
    """Her backup için analiz + taslak, hat başına birleştirme; çıktılar `pricing.write_outputs` ile aynı
    (teklif_taslak.xlsx, teklif_dayanak.xlsx, teklif_proje.csv)."""
    from .. import isterler as ister_mod
    from .. import settings
    from ..analyze import ManualInputs, analyze_source
    from ..source import open_source
    hats = check_hats(list(sources), hats)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ist = ister_mod.load_optional(isterler)
    manual = ister_mod.merge_manual(ist.to_manual(), None) if ist is not None else ManualInputs()
    st = settings.load()
    parts: list[tuple[str, PricingDraft]] = []
    for hat, source in zip(hats, sources):
        log(f"Hat '{hat}': analiz ediliyor")
        with open_source(Path(source), log) as src:
            src.label = str(src.label).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
            an = analyze_source(src, "V10.0SP2", None, log, manual, None)
        an.isterler = ist
        parts.append((hat, pricing.build_draft(an, st, customer, ist)))
    d = merge_drafts(parts)
    files = write_merged(d, out_dir, template, st, log)
    if isterler is not None and not isinstance(isterler, ister_mod.Isterler):
        ister_mod.copy_used(Path(isterler), out_dir, log)
    return files


def write_merged(d: PricingDraft, out_dir: Path, template: Path | None, st: dict, log=print) -> list[Path]:
    """`pricing.write_outputs` ile aynı şablon / dayanak / proje.csv akışı (birleşik taslak için)."""
    import zipfile
    out_dir = Path(out_dir)
    paths: list[Path] = []
    tpl = Path(template) if template else (Path(st["fiyatlama_sablon"]) if st.get("fiyatlama_sablon") else None)
    extra: list[tuple[str, str]] = []
    filled = False
    from .. import settings as _settings
    if tpl is not None and not tpl.is_file():
        log(f"UYARI: teklif şablonu bulunamadı: {tpl.name}")
        tpl = None
        if not template:
            tpl = _settings.find_offer_template(log)
    elif tpl is None:
        tpl = _settings.find_offer_template(log)
    if tpl is not None:
        try:
            res = pricing.fill_template(d, tpl, out_dir / "teklif_taslak.xlsx")
            filled = True
            paths.append(res.out)
            extra = [("Şablon", w) for w in res.warnings] + [("Şablonda yer bulunamadı", x) for x in res.leftover]
            log(f"Teklif taslağı (şablon doldurulmuş, fiyat yok; şablon: {tpl.name}): {res.out}")
        except (pricing.TemplateError, OSError, zipfile.BadZipFile) as e:
            log(f"UYARI: teklif şablonu doldurulamadı ({type(e).__name__}: {e}); taslak şablonsuz yazıldı.")
            extra = [("Şablon", f"doldurulamadı: {e}")]
    if not filled:
        p = pricing.write_draft(d, out_dir / "teklif_taslak.xlsx", extra)
        paths.append(p)
        log(f"Teklif taslağı (şablonsuz, fiyat yok): {p}")
    paths.append(pricing.write_basis(d, out_dir / "teklif_dayanak.xlsx", extra))
    try:
        paths.append(pricing.write_project_csv(d, out_dir / "teklif_proje.csv"))
    except OSError as e:
        log(f"UYARI: teklif_proje.csv yazılamadı ({type(e).__name__}: {e})")
    return paths
