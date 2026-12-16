"""
Analiz Excel'i (rapor.xlsx) — 8 sayfa, Siemens renkleri (header #009999), Arial, freeze pane, filtre, sayılar #,##0,
özet sayfası formüllerle diğer sayfalara bağlı. Yeni analizler bu 8 sayfaya yerleşir (sayfa sayısı artırılmaz).

  1 Ozet                 genel bilgiler, lisans ihtiyacı (+toplam), ENG↔SRV fark özeti (COUNTIFS), bulgu durum sayıları
                         (COUNTIF -> Bulgular), BLOCKER / Yüksek bulgu ID'leri, hazırlık listesi (detay tekrar edilmez)
  2 AS_Envanter          AS başına OS connection, CPU, CP, F, DP slave, FB/FC/DB, APL author, opsiyonlar (+toplam)
  3 HW_Moduller          station başına MLFB+FW tek satır (Adet) + Released Modules durumu (kırmızı: listede yok, sarı: GSD)
  4 Custom_Blocklar      sadece custom / integratör block'ları (library block'ları yok; library projeleri hariç)
  5 Instance_Sayilari    özet: AS × library × author başına FB tipi + instance toplamı + en çok kullanılanlar
  6 OS_WinCC             A) OS projeleri  B) connection ve tag sayıları (+MP toplamları)  C) alarm class  D) SFC / LM
  7 ENG_SRV1_Farklar     picture/script, tag, alarm, alarm metni farkları tek listede (Kategori sütunu)
  8 Acik_Konular_Kaynak  müşteri soruları, eksik veriler, açık konular, kaynaklar (tekrarsız; "kontrol edilemedi" Bulgular'da)
  9-11 Backup_Yeterlilik, Teklif_Girdileri, Bulgular (Finding ID, durum renkleri)
Sıkı tutulur: aynı bilgi iki sayfada detaylı tekrar edilmez (Ozet bulgu detayı yok -> Bulgular).
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .fmt import fmt_month, fmt_num
from .analyze import Analysis, author_version, staged_path_from
from . import confirm
from .model import Confidence, Severity
from .parsers.subblk import lang_name
from .report import (display_author, display_lib, REFERENCES, SETUP_HEADERS, generic_open_items, _clean_status, _natkey, confirm_items, coverage_rows,
                     decision, manual_items, offer_inputs, prep_list, quote_rows, required_setup_rows, tr_upper,
                     unique_stations, _mlfb_text, os_role_note, cpu_label, setup_unused, hw_status, module_model,
                     is_accessory, os_script_summary)
from .xlsx import Cell, Workbook, col_letter

PETROL = "009999"
SHEETS = ["Ozet", "AS_Envanter", "HW_Moduller", "HW_Ozet", "Custom_Blocklar", "Instance_Sayilari", "Setup_Addon", "OS_WinCC",
          "Baglantilar", "ENG_SRV1_Farklar", "Acik_Konular_Kaynak", "Backup_Yeterlilik", "Teklif_Girdileri", "Lisans_Upgrade", "Bulgular",
          "Istenecek_Veri", "Saha_Dogrulama", "Download_Etkisi"]
# DIAGNOSTICS arşivi varsa ayrıca "Diagnostics" sayfası eklenir.
DIFF_CATEGORIES = ["Picture / script", "Connection", "Tag", "Tag adres", "Alarm", "Alarm metni", "Alarm class"]


# Kullanıcı sayfasına girmeyen, log'a ait ham uyarılar (özdeş / silinmiş station .s7h kayıtları: sayımı etkilemez)
_LOG_ONLY = re.compile(r"özdeş \.s7h kaydı|karşılığı olmayan \.s7h")


def _where_text(where: str) -> str:
    """'Nerede' sütunu: check ID yerine okunur yer (check başlığı); dosya yolu / doküman referansı aynen."""
    w = str(where or "")
    if re.fullmatch(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", w):
        try:
            from .checks import CHECKS
            c = next((c for c in CHECKS if c.id == w), None)
            if c is not None:
                return c.title
        except Exception:  # noqa: BLE001
            pass
        return ""
    return w


def _num(v) -> int | str:
    try:
        return int(str(v).replace(".", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return v if v else ""


def _no_data(rows: list[list], reason: str, header_index: int | None = None) -> list[list]:
    """Boş sayfa olmasın: tablo sadece başlıktan ibaretse tek satır "Veri yok: <neden>" eklenir."""
    if header_index is None:
        if len(rows) <= 1:
            rows.append([Cell(f"Veri yok: {reason}", "gray")])
    elif len(rows) == header_index + 1:
        rows.append([Cell(f"Veri yok: {reason}", "gray")])
    return rows


# Bulgular: Durum hücresi rengi
STATUS_STYLE = {"BLOCKER": "red", "RİSK": "orange", "VERİ YOK": "gray"}


def _mps(an: Analysis) -> list[str]:
    mps = sorted({an.mp_of(b.info.project) for b in an.block_folders if b.counts}
                 | {an.mp_of(o.info.project) for o in an.os_projects if o.in_es})
    return mps or ["-"]


TOP_INSTANCES = 5      # Instance_Sayilari: satır başına gösterilen en çok kullanılan FB sayısı


def _hw_rows(an: Analysis) -> list[list]:
    """Station başına MLFB+FW (GSD: cihaz tipi) tek satır, Adet = o station'daki modül sayısı.
    Station envanterinde olmayan eşleşme (ör. station bilgisi yok) birleşik AS listesiyle eklenir."""
    match = {(m.order, m.fw): m for m in an.hw_matches if m.kind == "modül"}
    gsd = {m.order: m for m in an.hw_matches if m.kind != "modül"}
    per: dict[str, Counter] = {}
    for st in unique_stations(an):
        c = per.setdefault(st.name, Counter())
        for (order, fw), n in st.inventory.items():
            c[("modül", order, fw)] += n
        for k, n in st.gsd.items():
            c[("gsd", k, "")] += n
    used: set = set()
    out = []
    for name in sorted(per, key=_natkey):
        for (kind, order, fw), n in per[name].items():
            m = match.get((order, fw)) if kind == "modül" else gsd.get(order)
            if m is None:
                continue
            used.add(id(m))
            out.append((name, m, n))
    out += [(", ".join(m.stations) or "-", m, m.count) for m in an.hw_matches if id(m) not in used]

    def bad(m):
        return m.kind == "modül" and not is_accessory(m) and ("bulunamadı" in m.status or m.fw_status == "uyumsuz")
    out.sort(key=lambda x: (_natkey(x[0]), not bad(x[1]), x[1].kind != "modül", x[1].order, x[1].fw))
    rows = []
    for name, m, n in out:
        style = "yellow" if m.kind != "modül" else "red" if bad(m) else ""
        acc = is_accessory(m)          # aksesuar: 'bulunamadı' / 'listede yok' yazılmaz (HW_Ozet ve rapor ile aynı)
        rows.append([Cell(v, style) for v in (name, m.order, module_model(an, m.order), m.fw, n, hw_status(m),
                                              "-" if acc else m.fw_status, m.listed_fw, m.discontinued,
                                              "aksesuar" if acc else m.kind, m.note)])
    return rows


def _hw_summary_rows(an: Analysis) -> list[list]:
    """Station başına Rack / PS / CPU / CP / IM / I/O / GSD özeti + 'V10.0 SP2' sütunu (hw_view)."""
    from . import hw_view
    return hw_view.analysis_rows(an)


def _instance_rows(an: Analysis) -> list[list]:
    """AS × library × author: instance'lı FB tipi sayısı, instance toplamı, en çok kullanılan FB'ler."""
    rows = []
    for b in sorted(an.as_folders, key=lambda b: _natkey(b.as_label)):
        grp: dict[tuple[str, str], list] = {}
        for nr, n in b.fb_instances.items():
            name, lib, author = b.fb_library.get(nr, ("", "", ""))
            grp.setdefault((lib or "(header yok)", author), []).append((n, nr, name))
        for (lib, author), items in sorted(grp.items(), key=lambda kv: -sum(x[0] for x in kv[1])):
            items.sort(key=lambda x: (-x[0], x[1]))
            top = ", ".join(f"FB{nr}{' ' + nm if nm else ''} ×{n}" for n, nr, nm in items[:TOP_INSTANCES])
            if len(items) > TOP_INSTANCES:
                top += f" (+{len(items) - TOP_INSTANCES})"
            note = "detay: Custom_Blocklar" if lib.startswith("custom") or lib == "(header yok)" else ""
            rows.append([b.as_label, display_lib(lib), display_author(author), author_version(author), len(items),
                         sum(x[0] for x in items), top, note])
    return rows


# ---------------------------------------------------------------------------

def _diff_rows(an: Analysis) -> list[list]:
    rows = []
    for d in an.os_diffs:
        comp = f"{d.a_label} ↔ {d.b_label}"
        for lst, status in ((d.only_a, f"sadece {d.a_label}"), (d.only_b, f"sadece {d.b_label}"),
                            (d.newer_a, f"{d.a_label} daha yeni"), (d.newer_b, f"{d.b_label} daha yeni")):
            for x in d.relevant(lst):
                rows.append(["Picture / script", comp, x, status, ""])
    for d in an.export_diffs:
        comp = f"{d.a} ↔ {d.b}"
        for a, x, y in d.conn_pairs:
            rows.append(["Connection", comp, f"{x} / {y}", "aynı AS, farklı ad (beklenen)", a])
        rows += [["Connection", comp, n, f"sadece {d.a}", ""] for n in d.conn_only_a]
        rows += [["Connection", comp, n, f"sadece {d.b}", ""] for n in d.conn_only_b]
        rows += [["Tag", comp, n, f"sadece {d.a}", ""] for n in d.tag_names_only_a]
        rows += [["Tag", comp, n, f"sadece {d.b}", ""] for n in d.tag_names_only_b]
        rows += [["Tag adres", comp, n, "connection/adres farklı", f"{x} | {y}"] for n, x, y in d.tags_changed]
        for al, side in ((d.alarm_rows_only_a, d.a), (d.alarm_rows_only_b, d.b)):
            rows += [["Alarm", comp, a.number, f"sadece {side}", f"{a.message_tag} | {a.msg_class} | {a.area or '(area yok)'} | "
                      f"{a.event}"] for a in al]
        rows += [["Alarm metni", comp, n, "metin farklı", f"{x} | {y}"] for n, x, y in d.alarm_text_diff]
        rows += [["Alarm class", comp, n, "class farklı", f"{x} | {y}"] for n, x, y in d.alarm_class_diff]
    return rows


def build_workbook(an: Analysis, meta=None) -> Workbook:
    wb = Workbook(header_color=PETROL)
    diff_rows = _diff_rows(an)
    n_diff = len(diff_rows)
    diff_ref = f"ENG_SRV1_Farklar!$A$2:$A${max(2, n_diff + 1)}"

    # ---------------- 1 Ozet ----------------
    title, last = decision(an)
    fam = an.pcs7_family
    rows: list[list] = [["Konu", "Değer", "Not"]]
    headers = {0}
    for k, v in [("Kaynak", an.source), ("Analiz tarihi", an.created), ("Sonuç", title.replace("Sonuç: ", "")),
                 ("Mevcut versiyon", f"PCS 7 {fam}" if fam else "tespit edilemedi"),
                 ("Hedef", an.target.replace("SP", " SP")),
                 ("Geçiş yolu", " → ".join([fam or "-", *staged_path_from(fam)])),
                 ("Multiproject", ", ".join(tr_upper(m) for m in _mps(an))),
                 ("AS", len(unique_stations(an)) or sum(1 for b in an.as_folders if b.counts)),   # rapor 'Mevcut mimari' ile aynı kaynak
                 ("OS projesi (ES içinde)", sum(1 for o in an.os_projects if o.in_es))]:
        rows.append([k, v, ""])
    pc = getattr(an, "project_class", None)
    if pc is not None and (pc.label == "Standart" or pc.metrics.get("confirmed")):
        rows.append(["Proje sınıfı", pc.label, ""])
        if pc.reasons:
            rows.append([Cell("Nedenler: " + "; ".join(pc.reasons), "wrap"), "", ""])
    rows.append([])
    headers.add(len(rows))
    rows.append(["Lisans ihtiyacı (manuel: PCS 7 License Information)", "AS RT PO", "OS PO", "Archive tag"])
    first = len(rows) + 1
    m = an.manual
    from . import licenses
    bk = licenses.po_from_backup(an)               # rapor 'Lisans ihtiyacı' ile aynı kaynak (manuel yoksa backup değeri)
    from_backup = False
    for mp in _mps(an):
        vals = m.per_mp.get(mp) or m.per_mp.get(tr_upper(mp)) or ({"as_rt_po": m.as_rt_po, "os_po": m.os_po,
                                                                     "archive_tags": m.archive_tags}
                                                                    if len(_mps(an)) == 1 else {})
        row = [tr_upper(mp)]
        for k in ("as_rt_po", "os_po", "archive_tags"):
            if vals.get(k):
                row.append(_num(vals.get(k)))
            elif len(_mps(an)) == 1 and k in bk and isinstance(bk[k].get("qty"), int):
                row.append(bk[k]["qty"])
                from_backup = True
            else:
                row.append("eksik")
        rows.append(row)
    lastr = len(rows)
    sums = [sum(r[i] for r in rows[first - 1:lastr] if isinstance(r[i], int)) for i in (1, 2, 3)]
    rows.append([Cell("Toplam", "bold")] + [Cell(t, "bold_num", f"SUM({c}{first}:{c}{lastr})") for c, t in zip("BCD", sums)])
    sfc_listed = any(o.sfc.get("filled") and o.role not in ("library", "reference") for o in an.os_projects)   # teklifte SFC Visualization kalemi adetle var
    rows.append(["Not: V10 update'inde OS RT PO sayısı artabilir [1, Bölüm 4.3]; mevcut lisans key'leri (ALM) ile karşılaştırılmalı."
                 + (" AS RT PO / OS PO backup'tan okundu (MELDOM instance sayımı / Info.LicCount); PCS 7 License Information ile doğrulanmalı."
                    if from_backup else "")
                 + ("" if sfc_listed else " SFC visualization lisans ihtiyacı PCS 7 License Information'dan kontrol edilmeli.")])
    rows.append([])
    headers.add(len(rows))
    rows.append(["OS projeleri fark özeti (ENG_SRV1_Farklar)", "Adet", ""])
    cnt = Counter(r[0] for r in diff_rows)
    for cat in DIFF_CATEGORIES:
        rows.append([cat, Cell(cnt.get(cat, 0), "num", f'COUNTIFS({diff_ref},"{cat}")'), ""])
    rows.append([])
    headers.add(len(rows))
    from .readiness import FINDING_STATUSES, FINDINGS_COLUMNS, findings_rows
    frows = findings_rows(an)
    i_st = FINDINGS_COLUMNS.index("Durum")
    st_ref = f"Bulgular!${col_letter(i_st)}$2:${col_letter(i_st)}${max(2, len(frows) + 1)}"
    rows.append(["Bulgu durumu (detay: Bulgular)", "Adet", ""])
    st_cnt = Counter(r[i_st] for r in frows)
    for st in FINDING_STATUSES:
        rows.append([Cell(st, STATUS_STYLE.get(st, "")), Cell(st_cnt.get(st, 0), "num", f'COUNTIF({st_ref},"{st}")'), ""])
    sure = [f for f in an.findings if f.verified]          # findings_rows varsayılanı: yalnız doğrulanmış (sıra aynı)
    top = [(f, r) for f, r in zip(sure, frows) if r[i_st] == "BLOCKER" or f.severity is Severity.HIGH]
    if top:
        rows.append([])
        headers.add(len(rows))
        rows.append(["BLOCKER / Yüksek bulgular", "ID", "Durum"])
        for f, r in top:
            rows.append([f.title + (f" ({f.scope})" if f.scope else ""), r[0], Cell(r[i_st], STATUS_STYLE.get(r[i_st], ""))])
    rows.append([])
    headers.add(len(rows))
    rows.append(["Upgrade hazırlık listesi", "", ""])
    rows += [[Cell(x, "wrap"), "", ""] for x in prep_list(an)]
    wb.add_sheet("Ozet", rows, header_rows=headers, freeze=1, widths=[70, 26, 14, 14])

    # ---------------- 2 AS_Envanter ----------------
    hdr = ["AS", "MP", "OS connection", "CPU", "CP", "F-capable / F-System", "DP/PN slave", "GSD", "FB", "FC", "DB", "OB",
           "APL author dağılımı", "Opsiyonlar", "Klasör / eşleme"]
    rows = [hdr]
    conns_by_as: dict[str, list[str]] = {}
    for w in an.wincc.values():
        for c in w.connections:
            if c.as_label:
                conns_by_as.setdefault(c.as_label, []).append(f"{w.name}:{c.name}")
    for b in sorted((b for b in an.block_folders if b.counts), key=lambda b: _natkey(b.as_label)):
        kind = getattr(b, "as_kind", "proses")
        if kind == "boş":                                  # boş AS: satır yok
            continue
        st = next((s for s in unique_stations(an) if s.project == b.info.project), None)
        apl = ", ".join(f"{a} ({n})" for a, n in sorted(b.libraries.get("APL", {}).items()))
        if kind == "haberleşme":
            apl = ""
        rows.append([b.as_label, tr_upper(an.mp_of(b.info.project)), ", ".join(conns_by_as.get(b.as_label.upper(), [])),
                     "; ".join(cpu_label(st.cpus)) if st else "",
                     "; ".join(_mlfb_text(o, fw, n) for o, fw, n in st.cps) if st else "",
                     ("F-capable" if st and st.f_capable else "") + (" / F-System" if "F-System" in b.features else ""),
                     (st.field_io or ", ".join(f"{k} ×{v}" for k, v in st.slaves.items())) if st else "",
                     ("" if st.field_io else ", ".join(f"{k} ×{v}" for k, v in st.gsd.items())) if st else "",
                     b.counts.get("FB", 0), b.counts.get("FC", 0), b.counts.get("DB", 0), b.counts.get("OB", 0),
                     apl, ("haberleşme station'ı (chart yok)" if kind == "haberleşme"
                           else ", ".join(x for x in b.features if x not in ("APL", "Basis"))),
                     b.info.path + (f" ({b.mapping})" if b.mapping_confidence == Confidence.HIGH.value and b.mapping != "-" else "")])
    n = len(rows)
    if n > 1:
        tot = [sum(r[i] for r in rows[1:n] if isinstance(r[i], int)) for i in range(8, 12)]      # önbellek değeri (formül açılışta yenilenir)
        rows.append([Cell("Toplam", "bold")] + [""] * 7 + [Cell(t, "bold_num", f"SUM({c}2:{c}{n})") for c, t in zip("IJKL", tot)])
    else:
        _no_data(rows, "backup'ta dolu block klasörü (AS) bulunamadı")
        n = len(rows)
    wb.add_sheet("AS_Envanter", rows, header_rows={0}, filter_row=0, filter_last=n - 1, freeze=1,
                 widths=[10, 12, 30, 28, 22, 18, 34, 30, 6, 6, 6, 6, 34, 30, 60])

    # ---------------- 3 HW_Moduller ----------------
    rows = [["AS", "MLFB / GSD", "Model / açıklama", "FW (proje)", "Adet", "Released Modules durumu", "FW uyumu",
             "Listedeki FW", "Discontinued", "Tür", "Bölüm / not"]] + _hw_rows(an)
    _no_data(rows, "backup'ta HW Config (.cfg / .s7h) bulunamadı veya modül okunamadı")
    wb.add_sheet("HW_Moduller", rows, header_rows={0}, filter_row=0, freeze=1,
                 widths=[10, 26, 30, 10, 6, 30, 24, 12, 12, 14, 50])
    from .hw_view import HW_HEADERS     # station başına özet (envanter Hardware sayfasıyla aynı sütunlar)
    rows = [list(HW_HEADERS)] + _hw_summary_rows(an)
    _no_data(rows, "backup'ta HW Config (.cfg / .s7h) bulunamadı veya modül okunamadı")
    wb.add_sheet("HW_Ozet", rows, header_rows={0}, filter_row=0, freeze=1, widths=[14, 10, 24, 34, 10, 6, 44])

    # ---------------- 4 Custom_Blocklar ----------------
    # Çağıran FC/OB bilgisi (XUTILS çağrı ağacı) doğrulanmış değil: bu sayfada yok, 'Teyit_Edilecekler' sayfasında.
    rows = [["AS", "Block", "İsim", "Family", "Author", "Dil", "Versiyon", "Instance", "Not"]]
    for b in sorted(an.as_folders, key=lambda b: _natkey(b.as_label)):       # library projeleri AS değil
        for c in sorted(b.custom_blocks, key=lambda c: (c.kind, c.number)):
            rows.append([b.as_label, f"{c.kind}{c.number}", c.name or "(header yok)", c.family, c.author,
                         lang_name(c.lang), c.version,
                         c.instances if b.memo_available else "",
                         "header'sız" if c.headerless else
                         ("Tanınmayan author" if c.category == "Tanınmayan author" else
                          "Şifreli, tanınmayan author" if c.category == "Şifreli, tanınmayan author" else "")])
        for s in b.symbol_only:
            rows.append([b.as_label, s.split(" ", 1)[0], s.split(" ", 1)[-1], "", "", "", "", "",
                         "symbol table'da var, block klasöründe yok"])
    _no_data(rows, "custom block bulunamadı (sadece library block'ları) veya block klasörü yok")
    wb.add_sheet("Custom_Blocklar", rows, header_rows={0}, filter_row=0, freeze=1,
                 widths=[10, 10, 30, 12, 12, 8, 9, 9, 40])

    # ---------------- 5 Instance_Sayilari ----------------
    rows = [["AS", "Library", "Author", "Versiyon (author)", "FB tipi", "Instance", f"En çok kullanılan (ilk {TOP_INSTANCES})",
             "Not"]] + _instance_rows(an)
    _no_data(rows, "FB instance bulunamadı (SUBBLK.DBT yok veya instance DB yok)")
    wb.add_sheet("Instance_Sayilari", rows, header_rows={0}, filter_row=0, freeze=1,
                 widths=[10, 28, 12, 10, 8, 9, 80, 22])

    # ---------------- 5b Setup_Addon ----------------
    # rapor 'Kullanılan opsiyon / add-on' tablosuyla aynı ilk 3 sütun (required_setup_rows) + detay
    rows = [list(SETUP_HEADERS) + ["Neden", "Kurulu mu", "Kaynak", "Tür"]]
    known = [r for r in an.required_setups if r.setup_id != "unknown_author"]
    unk = [r for r in an.required_setups if r.setup_id == "unknown_author"]
    base_rows = required_setup_rows(an)
    for r, base in zip(known, base_rows):
        rows.append(base + [r.reason, r.installed, r.source, "Kurulu, kullanılmıyor" if setup_unused(an, r) else "Kullanılan"])
    if unk and len(base_rows) > len(known):
        rows.append(base_rows[-1] + ["; ".join(f"{r.name.split(': ', 1)[-1]}: {r.reason}" for r in unk), "-",
                                     unk[0].source, "Tanınmayan author"])
    _no_data(rows, "block / HW / OS izinden kullanılan opsiyon veya add-on tespit edilmedi")
    wb.add_sheet("Setup_Addon", rows, header_rows={0}, filter_row=0, freeze=1, widths=[34, 14, 50, 60, 24, 50, 18])

    # ---------------- 6 OS_WinCC ----------------
    rows = [[Cell("A) OS projeleri", "section")], ["MP", "OS projesi", "Rol", "Rol notu", "Yer", "Client grubu", "Dosya", "Custom picture",
                                  "Faceplate", "Script (dosya; PDL içi action)", "SFC görselleştirme", "Arşiv segment", "Klasör"]]
    headers = {1}
    group_of = {}
    for i, g in enumerate(an.client_groups, 1):
        for mbr in g.members:
            group_of[mbr] = f"G{i}" + (" (referans)" if g.is_reference else "")
    from .licenses import role_label
    for o in sorted(an.os_projects, key=lambda o: (not o.in_es, o.info.name)):
        s = o.sfc or {}
        rows.append([tr_upper(an.mp_of(o.info.project)) if o.in_es else "-", o.info.name, role_label(o), os_role_note(o),
                     "ES" if o.in_es else "OS PC kopyası", group_of.get(o.info.path, ""), o.info.n_files,
                     o.pictures.get("custom", 0), o.pictures.get("faceplate", 0) + o.pictures.get("f_faceplate", 0),
                     os_script_summary(an, o),
                     (f"{s.get('charts', 0)} chart" if s.get("filled") else "boş şablon") if s.get("present") else "-",
                     len((o.archives or {}).get("segments", [])), o.info.path])
    _no_data(rows, "backup'ta WinCC OS projesi (.mcp) bulunamadı", header_index=1)
    rows.append([])
    rows.append([Cell("B) Connection ve tag sayıları", "section")])
    headers.add(len(rows))
    rows.append(["MP", "OS", "Connection", "Tür", "AS", "Driver", "Channel unit", "Parametre", "OPC üretici", "Tag",
                 "Struct tag", "Toplam"])
    first = len(rows) + 1
    mp_of_os = {o.info.name: tr_upper(an.mp_of(o.info.project)) for o in an.os_projects if o.in_es}
    for name, w in sorted(an.wincc.items()):
        for c in w.connections:
            r = len(rows) + 1
            rows.append([mp_of_os.get(name, "-"), name, c.name, c.kind, c.as_label, c.driver, c.unit, c.parameter,
                         c.opc_vendor, c.tags, c.struct_tags, Cell(c.tags + c.struct_tags, "num", f"J{r}+K{r}")])
    lastr = len(rows)
    if an.wincc:
        for mp in sorted(set(mp_of_os.get(n, "-") for n in an.wincc)):
            rows.append([Cell(f"{mp} toplam", "bold"), "", "", "", "", "", "", "", ""]
                        + [Cell(None, "bold_num", f'SUMIF($A${first}:$A${lastr},"{mp}",{c}${first}:{c}${lastr})')
                           for c in "JKL"])
        for name, w in sorted(an.wincc.items()):
            rows.append([Cell(f"{name}: DmTag {fmt_num(w.dm_tag)} + DmStructtag {fmt_num(w.dm_structtag)} = {fmt_num(w.total_tags)} tag; "
                              f"alarm {fmt_num(w.alarms)}", "bold")])
    else:
        rows.append(["WinCC Configuration Studio export'u yok (Tag Management / Alarm Logging → Export)."])
    rows.append([])
    rows.append([Cell("C) Alarm class / area", "section")])
    headers.add(len(rows))
    rows.append(["OS", "Tür", "Değer", "Adet"])
    for name, w in sorted(an.wincc.items()):
        rows += [[name, "Message class", k, v] for k, v in w.alarm_classes.most_common()]
        rows += [[name, "Area", k, v] for k, v in w.alarm_areas.most_common(15)]
    _no_data(rows, "backup'ta WinCC export yok (Alarm Logging → Export)", header_index=max(headers))
    rows.append([])
    rows.append([Cell("D) SFC / Logic Matrix", "section")])
    headers.add(len(rows))
    rows.append(["Konu", "Kapsam", "Durum / kaynak"])
    for o in an.os_projects:
        s = o.sfc or {}
        if s.get("present") and o.in_es:
            grp = ", ".join(f"{k} ×{v}" for k, v in s["groups"].most_common(10))
            rng = (f"{fmt_month(s['first'])} → {fmt_month(s['last'])}"
                   if s.get("first") else "")
            rows.append(["SFC görselleştirme", o.info.name, f"{s['charts']} chart, {len(s['groups'])} grup {rng}; {grp}"
                         if s.get("filled") else "boş şablon (görselleştirme verisi yok)"])
    for asl, st in an.lm_status.items():
        rows.append(["Logic Matrix", asl, f"{st['status']} (LM block tipi {st['blocks']}, instance {st['instances']}, "
                                          f"WinCC LM referansı {st['wincc']})"])
    rows.append(["Not", "", "@pg_@sfc_rts*.pdl ve @PG_LM_* faceplate'leri her OS'te standart gelir: kullanım göstergesi değildir."])
    wb.add_sheet("OS_WinCC", rows, header_rows=headers, freeze=0)

    # ---------------- NetPro bağlantıları ----------------
    from . import netpro_view
    rows = [list(netpro_view.HEADERS)] + [list(r) for r in netpro_view.rows(getattr(an, "netpro", None))]
    _no_data(rows, "backup'ta NetPro bağlantı tablosu okunamadı")
    hdr_rows = {0}
    struct = getattr(an, "net_structure", None)
    netpro_view.record_unknown(struct, an.unknown)            # çözülemeyen tip kodu -> unknown (tabloda yok)
    srows = netpro_view.structure_rows(struct)
    if srows:                                                 # kısa ağ yapısı tablosu (subnet tipi + node sayısı) altta
        rows.append([])
        hdr_rows.add(len(rows))
        rows.append(list(netpro_view.STRUCT_HEADERS))
        rows += [list(r) for r in srows]
    wb.add_sheet("Baglantilar", rows, header_rows=hdr_rows, filter_row=0, freeze=1, widths=[24, 32, 26, 40, 12])

    # ---------------- 7 ENG_SRV1_Farklar ----------------
    rows = [["Kategori", "Karşılaştırma", "Öğe", "Durum", "Detay"]] + diff_rows
    _no_data(rows, "karşılaştırılacak OS projesi çifti / WinCC export yok veya fark bulunmadı")
    wb.add_sheet("ENG_SRV1_Farklar", rows, header_rows={0}, filter_row=0, freeze=1, widths=[16, 30, 40, 26, 60])

    # ---------------- 8 Acik_Konular_Kaynak ----------------
    rows = [["Tür", "Konu", "Detay"]]
    for k, v in manual_items(an):
        rows.append(["Müşteri sorusu" if k == "Müşteri sorusu" else "Manuel giriş",
                     v if k == "Müşteri sorusu" else k, "" if k == "Müşteri sorusu" else v])
    rows += [["Açık konu", x, ""] for x in generic_open_items(an)]    # analizden gelen açık konular: Teyit_Edilecekler
    rows += [["Uyarı", w, ""] for w in an.warnings if confirm.is_clean(w) and not _LOG_ONLY.search(w)]   # diğerleri Teyit_Edilecekler'de
    rows += [["Kaynak", f"{r[0]} {r[1]}", f"{r[2]} ({r[3]})"] for r in REFERENCES]
    # "Kontrol edilemedi" satırları Bulgular'da (VERİ YOK); aynı konu (ör. müşteri sorusu = açık konu) bir kez
    seen: set[str] = set()
    rows = [r for r in rows if not (str(r[1]).strip().lower() in seen or seen.add(str(r[1]).strip().lower()))]
    _no_data(rows, "açık konu yok")
    wb.add_sheet("Acik_Konular_Kaynak", rows, header_rows={0}, filter_row=0, freeze=1, widths=[16, 90, 50])

    # ---------------- 9-11 Readiness ----------------
    from .readiness import findings_rows
    sty = {"Var": "green", "Kısmen": "yellow", "Yok": "yellow", "VERİ YOK": "red"}
    from .readiness import COVERAGE_COLUMNS, coverage_table
    rows = [list(COVERAGE_COLUMNS)]                  # 1. blok: alt sistem bazında backup kapsamı (düz Türkçe, etiket yok)
    rows += [[Cell(c.subsystem, "bold"), Cell(c.expected, "wrap"), Cell(c.found, "wrap"), Cell(c.read, sty.get(c.status, "")),
              Cell(c.missing, "wrap"), Cell(c.external, "wrap")] for c in coverage_table(an)]
    hdr = {0}
    legacy = coverage_rows(an)[0]
    if legacy:                                       # 2. blok: kontrol bazında analize etkisi (mevcut tablo)
        rows.append([])
        hdr.add(len(rows))
        rows.append(["Kontrol", "Durum", "Kaynak", "Analize etkisi"])
        rows += [[Cell(r[0]), Cell(r[1], sty.get(r[1], "")), Cell(r[2]), Cell(r[3])] for r in legacy]
    _no_data(rows, "backup kapsamı değerlendirilemedi")
    wb.add_sheet("Backup_Yeterlilik", rows, header_rows=hdr, freeze=1, widths=[34, 44, 36, 28, 80, 40])
    rows = [["Girdi", "Değer", "Kaynak"]]
    rows += [[Cell(r[0]), Cell(r[1], "red" if r[1] == "VERİ YOK" else ""), Cell(r[2])] for r in quote_rows(an)[0]]
    _no_data(rows, "teklif girdisi üretilemedi")
    wb.add_sheet("Teklif_Girdileri", rows, header_rows={0}, freeze=1, widths=[36, 70, 40])
    # Lisans_Upgrade: kademe zinciri x paket (fiyatsız), mevcut lisans girildiyse karşılığı + gereken
    from . import licenses as _lic
    lv = _lic.build_view(an)
    rows, hdr_rows = [], set()
    oi = offer_inputs(an)
    if oi is not None:            # teklif ürün listesiyle aynı satırlar (tek kaynak: offer.rules); kademe tablosu detay
        rows.append([Cell("Teklif ürün listesi (teklif taslağı ile aynı satırlar)", "bold")])
        hdr_rows.add(len(rows))
        rows.append(["Item Group", "Ürün", "MLFB", "Adet", "Finding ID"])
        rows += [[p.item_group, p.desc, p.mlfb, p.qty if p.qty is not None else "", ", ".join(p.finding_ids)] for p in oi.items]
        if not oi.items:
            rows.append([Cell("Veri yok: teklif ürün listesinde kalem yok", "gray")])
        rows.append([])
        rows.append([Cell("Kademe detayı", "bold")])
    hdr_rows.add(len(rows))
    rows.append(list(_lic.COLUMNS))
    rows += [[Cell(c) if c != "" else "" for c in r] for r in lv.rows]
    if not lv.rows:
        rows.append([Cell(f"Veri yok: {lv.family or 'sürüm bilinmiyor'}: {lv.note or 'upgrade paketi yok'}", "gray")])
    rows.append([])
    rows.append([Cell("Mevcut lisans girilmedi." if not lv.existing_given
                      else "Mevcut lisans: müşteri isterleri formundan (Mevcut lisanslar).", "bold")])
    if lv.existing_rows:
        rows.append([])
        hdr_rows.add(len(rows))
        rows.append(list(_lic.EXISTING_COLUMNS))
        rows += [list(r) for r in lv.existing_rows]
    rows.append([])
    rows += [[n] for n in _lic.section_lines(lv)[2:]]
    wb.add_sheet("Lisans_Upgrade", rows, header_rows=hdr_rows, freeze=1,
                 widths=[24, 62, 26, 7, 22, 22, 40, 18, 30])
    from .readiness import FINDINGS_COLUMNS
    keep = [i for i, c in enumerate(FINDINGS_COLUMNS) if c != "Güven"]       # güven etiketi kullanıcı sayfasında yok
    rows = [[FINDINGS_COLUMNS[i] for i in keep]]
    i_status = FINDINGS_COLUMNS.index("Durum")
    for r in findings_rows(an):                                              # yalnız doğrulanmış bulgular
        cells = [Cell(r[i]) for i in keep]
        cells[keep.index(i_status)].style = STATUS_STYLE.get(r[i_status], "")
        rows.append(cells)
    _no_data(rows, "bulgu yok ve kontrol edilemeyen kontrol yok")
    wb.add_sheet("Bulgular", rows, header_rows={0}, filter_row=0, freeze=1, widths=[8, 28, 10, 10, 100, 60, 50])
    rows = [list(confirm.DATA_COLUMNS_FULL)] + [[Cell(c, "wrap") for c in r.row_full()] for r in confirm.data_requests(an)]
    _no_data(rows, "istenecek ek veri yok")
    wb.add_sheet(confirm.SHEET_DATA, rows, header_rows={0}, filter_row=0, freeze=1, widths=[44, 52, 40, 48, 12, 48])
    rows = [list(confirm.SITE_COLUMNS)] + [[Cell(c, "wrap") for c in r.row()] for r in confirm.site_checks(an)]
    _no_data(rows, "saha kontrolü yok")
    wb.add_sheet(confirm.SHEET_SITE, rows, header_rows={0}, filter_row=0, freeze=1, widths=[56, 36, 70, 12])
    from .roadmap import DOWNLOAD_COLUMNS, download_impact_rows       # AS başına download etkisi (rapor Ek A ile aynı kaynak)
    rows = [list(DOWNLOAD_COLUMNS)] + [[r[0], r[1], r[2], Cell(r[3], "wrap"), Cell(r[4], "wrap"), Cell(r[5], "wrap")]
                                       for r in download_impact_rows(an)]
    _no_data(rows, "AS block klasörü okunamadı: download etkisi belirlenemedi")
    wb.add_sheet("Download_Etkisi", rows, header_rows={0}, filter_row=0, freeze=1, widths=[10, 30, 14, 70, 44, 50])
    from .report import COMM_HEADERS, TCON_HEADERS, comm_rows, tcon_rows
    crows, trows = comm_rows(an), tcon_rows(an)
    if crows or trows:
        rows, hdr = [list(COMM_HEADERS)] + crows, {0}
        if trows:
            rows.append([])
            hdr.add(len(rows))
            rows.append(list(TCON_HEADERS))
            rows += trows
        wb.add_sheet("Haberlesme", rows, header_rows=hdr, filter_row=0, freeze=1, widths=[14, 26, 12, 10, 12, 22, 34, 50])
    if getattr(an, "wincc_conn", None):
        rows = [["OS projesi", "Bağlantı", "Tür", "Kanal birimi", "Kaynak"]]
        rows += [[c.os_project, c.name, c.kind, c.channel, c.source] for c in an.wincc_conn]
        wb.add_sheet("WinCC bağlantıları", rows, header_rows={0}, filter_row=0, freeze=1, widths=[22, 40, 20, 26, 70])
    if an.diag is not None:
        dg = an.diag
        rows = [["Tür", "Zaman / önem", "Kategori", "Metin", "Kaynak"]]
        rows += [["Bulgu", f.severity, "", f"{f.title}: {f.detail}", f.source] for f in dg.findings if f.confidence == "KANIT"]
        rows += [["Olay", ev.ts, ev.category, ev.text, ev.source] for ev in dg.events]
        _no_data(rows, "DIAGNOSTICS arşivinde bulgu / olay yok")
        wb.add_sheet("Diagnostics", rows, header_rows={0}, filter_row=0, freeze=1, widths=[10, 20, 14, 100, 50])
    unk_rows = an.unknown.rows()                       # unknown.log ile aynı kayıtlar (neden sınıfı harfi kullanıcı sayfasında yok)
    if unk_rows:
        rows = [["Modül", "Dosya yolu", "Neden", "Alan", "Ham değer"]] + [[Cell(c, "wrap") for c in r] for r in unk_rows]
        wb.add_sheet("Analiz_Edilemeyenler", rows, header_rows={0}, filter_row=0, freeze=1, widths=[14, 60, 70, 24, 24])
    # Teyit_Edilecekler: EN SONDA; doğrulanamayan her şey aksiyon cümlesi olarak. Boşsa yazılmaz.
    items = confirm_items(an)
    if items:
        rows = [["Sorumlu", "Konu", "Aksiyon", "Nerede"]] + [[i.owner or confirm.owner_of(i), Cell(i.topic, "wrap"), Cell(i.action, "wrap"),
                                                           Cell(_where_text(i.where), "wrap")] for i in items]
        wb.add_sheet(confirm.SHEET_ANALYSIS, rows, header_rows={0}, filter_row=0, freeze=1, widths=[12, 36, 98, 40])
    return wb


def write_excel(an: Analysis, path: Path, meta=None) -> Path:
    return build_workbook(an, meta).save(path)
