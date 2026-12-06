"""
Upgrade hazırlık (readiness) tabloları — `Analysis` üzerinden, yeni okuma yapmaz.

- backup_coverage: backup'ta ne var / ne yok + eksikliğin analize etkisi (önce bu okunmalı)
- quote_inputs:    teklif için girdiler (AS / OS / PO / SFC / F / tag-alarm), her biri kaynaklı
- findings_rows:   tüm bulgular kaynak + güven (KANIT / ÇIKARIM) ile

Durum değerleri: "Var", "Kısmen", "Yok", "VERİ YOK" (backup'tan okunamaz, kullanıcıdan istenir).
"""
from __future__ import annotations

from collections import Counter

from .fmt import fmt_num
from .mlfb_info import describe
from .model import Confidence

VAR, KISMEN, YOK, VERI_YOK = "Var", "Kısmen", "Yok", "VERİ YOK"
KANIT, CIKARIM, VARSAYIM = "KANIT", "ÇIKARIM", "VARSAYIM"


def conf_label(c) -> str:
    """Confidence -> KANIT (dosyada birebir) / ÇIKARIM (dahili etiket; sadece findings.json, kullanıcı çıktısında yok)."""
    return KANIT if c in (Confidence.HIGH, Confidence.HIGH.value) else CIKARIM


def verified_findings(an) -> list:
    """Ana tablolara girecek bulgular (doğrulanmış: Confidence.HIGH), sıra korunur."""
    return [f for f in an.findings if f.verified]


def unverified_findings(an) -> list:
    """Doğrulanamayan bulgular: sadece `confirm.collect` ile 'Teyit edilecek noktalar'a gider."""
    return [f for f in an.findings if not f.verified]


def _ex(items, n=2) -> str:
    items = list(items)
    if not items:
        return "-"
    return ", ".join(items[:n]) + (f" (+{len(items) - n})" if len(items) > n else "")


def backup_coverage(an) -> list[list[str]]:
    """[kontrol, durum, kanıt (adet / örnek path), analize etkisi]."""
    d = an.discovery
    mk = d.markers or {}
    rows = []

    def row(name, ok, evidence, impact_missing, partial=False, impact_partial=""):
        st = KISMEN if (ok and partial) else VAR if ok else YOK
        rows.append([name, st, evidence, impact_partial if st == KISMEN else "-" if ok else impact_missing])

    row("Multiproject / proje (.s7f / .s7p)", bool(d.projects),
        f"{len(d.multiprojects)} multiproject, {len(d.projects)} proje: {_ex(d.projects)}",
        "Retrieve edilebilir STEP 7 projesi yok: proje yapısı ve AS listesi çıkarılamaz")
    row("Library projesi (.s7l, master data)", bool(d.libraries), f"{len(d.libraries)}: {_ex(d.libraries)}",
        "Master data library backup'ta değil: OB_DIAG / OR_M_16 / OR_M_32 kontrolü sadece AS block klasörlerinde yapıldı")
    full = [b for b in d.block_folders if not b.is_empty]
    no_dbt = [b for b in full if not b.dbt]
    row("Block klasörleri (ombstx/offline)", bool(full),
        f"{len(full)} dolu, {len(d.block_folders) - len(full)} boş",
        "Block / library / instance analizi yapılamaz",
        partial=bool(no_dbt), impact_partial=f"{len(no_dbt)} klasörde SUBBLK.DBT yok: instance sayıları eksik")
    row("HW Config export (.cfg)", bool(d.cfg_exports), f"{len(d.cfg_exports)}: {_ex(d.cfg_exports)}",
        "Rack/slot, adres, F-capable, PDM bilgisi yok; HW sadece MLFB/FW düzeyinde listelenir. "
        "F-I/O için export S7 F Configuration Pack kurulu PC'den alınmalı")
    row("HW backup içi (.s7h)", bool(d.s7h_files), f"{len(d.s7h_files)}", "Export da yoksa AS hardware'i çıkarılamaz")
    row("Symbol table (SYMLIST.DBF / .asc)", bool(d.symbol_tables or d.symbol_exports),
        f"{len(d.symbol_tables)} SYMLIST, {len(d.symbol_exports)} export",
        "Block klasörü ↔ AS eşlemesi ve header'sız F-block isimleri doğrulanamaz")
    src_n = mk.get("s7asrcom", 0) + mk.get("awl", 0) + mk.get("scl", 0)
    row("Block source'ları (s7asrcom / AWL / SCL)", bool(src_n), f"{fmt_num(src_n)} dosya",
        "Custom block source'u backup'ta yok: recompile edilebilirlik kontrol edilemedi")
    row("CFC / SFC chart verisi (s7cfc)", bool(mk.get("s7cfc")), f"{fmt_num(mk.get('s7cfc', 0))} dosya",
        "Chart verisi yok", partial=bool(mk.get("s7cfc")),
        impact_partial="Var, ama chart / runtime group içeriği bu sürümde okunmuyor (FC 64 KB riski VERİ YOK)")
    row("OS projeleri (wincproj / .mcp)", bool(d.os_projects), f"{len(d.os_projects)}: {_ex(o.name for o in d.os_projects)}",
        "OS analizi yapılamaz (picture, script, OPC, SFC visualization)")
    row("OS picture'ları (.pdl)", bool(mk.get("pdl")), f"{fmt_num(mk.get('pdl', 0))} dosya",
        "Picture analizi yapılamaz")
    row("OS veritabanı (.mdf)", bool(mk.get("mdf")), f"{mk.get('mdf', 0)} .mdf, {mk.get('ldf', 0)} .ldf",
        "Arşiv / SQL boyutu değerlendirilemez")
    row("Configuration Studio export (tag / alarm)", bool(d.wincc_exports), f"{len(d.wincc_exports)}",
        "Tag / alarm / connection sayıları ve 3rd party OPC VERİ YOK (.mdf export'suz okunamıyor)")
    copies = [o for o in an.os_projects if not o.in_es]
    n_cmp = sum(1 for x in an.os_diffs if x.kind == "copy")
    unm = getattr(an, "unmatched_os_copies", [])
    row("OS PC'den alınmış wincproj kopyası", bool(copies), f"{len(copies)}: {_ex(o.info.path or o.info.name for o in copies)}",
        "ES ↔ OS server karşılaştırması yapılamaz (sadece ES içindeki OS projeleri karşılaştırıldı)",
        partial=bool(copies) and (not n_cmp or bool(unm)),
        impact_partial=(("Kopya var ama karşılaştırma koşmadı" if not n_cmp else "Bazı kopyalar karşılaştırılamadı")
                        + ": aynı adlı ES OS projesi yok"
                        + (f" ({len(unm)} kopya eşleşmedi)" if unm else "")
                        + "; farklı adlı kopyalar eşlenmedi, ES↔OS farkı VERİ YOK"))
    row("Aynı projenin farklı tarihli backup'ı", bool(an.backups), f"{len(an.backups)}",
        "Tek backup: güncellik karşılaştırması yok (normal)")
    diag_n = mk.get("sql_errorlog", 0) + mk.get("evtx", 0) + mk.get("diagnose", 0)
    row("DIAGNOSTICS (SQL ERRORLOG, evtx, WinCC diagnose)", bool(diag_n), f"{fmt_num(diag_n)} dosya",
        "Server fail / redundancy analizi yapılamaz (gerekmiyorsa normal)")
    from pathlib import Path
    rows.append(["Released Modules listesi", VAR if an.released_list else YOK, Path(an.released_list).name if an.released_list else "-",
                 "-" if an.released_list else "HW uyumluluk kontrolü yapılamaz"])
    m = an.manual
    lic = [x for x in (m.as_rt_po, m.os_po, m.archive_tags) if x]
    rows.append(["Lisans (PO, archive tag, ALM key)", VAR if len(lic) == 3 else VERI_YOK, "manuel giriş" if lic else "-",
                 "Backup'tan okunamaz: PCS 7 License Information ve ALM key listesi müşteriden istenmeli"])
    from .licenses import effective_existing
    has_ex = bool(effective_existing(m))
    rows.append(["Mevcut lisanslar (upgrade paketi adetleri)", VAR if has_ex else VERI_YOK, "manuel giriş" if has_ex else "-",
                 "-" if has_ex else "Mevcut lisans girilmedi: ALM erişimi yok, manuel giriş (existing_licenses) gerekli; "
                 "paket adetleri girdi sayımına göre"])
    rows.append(["Compatibility Tool çıktısı", VERI_YOK, "-",
                 "3rd party / add-on yazılım uyumu teyit edilemez; tesis PC'lerinde çalıştırılmalı"])
    rows.append(["CPU local data / F program şifresi", VERI_YOK, "-",
                 "Download'da local data yetersizliği ve F block update'te şifre sorusu öngörülemez; müşteriden alınmalı"])
    rows += _extra_coverage(an)
    return rows


def _extra_coverage(an) -> list[list[str]]:
    """Kural önerilerinden gelen 'müşteriye sor' maddeleri (hepsi backup'tan okunamaz -> VERİ YOK)."""
    mk = (an.discovery.markers or {})
    rows = []
    if any("F-System" in b.features for b in an.as_folders):
        rows.append(["F-System parametreleri (F-monitoring time, switchover süresi, F Configuration Pack, S7 F Systems / Safety Matrix sürümü)",
                     VERI_YOK, "-",
                     "F-monitoring time her F alt grubu için aktif kanal switchover süresinden uzun olmalı; F Config Pack ve "
                     "Safety Matrix sürümü hedefe uygun mu teyit edilemez; müşteriden / HW Config'ten alınmalı"])
    rows.append(["Process Historian / Information Server (sürüm, update seviyesi, OS)", VERI_YOK, "-",
                 "Desteklenen yol: PH 2014 SP3 Upd6 / 2020 SP2 Upd6 / 2024 SP1 Upd2 -> 2024 SP1 Upd3; PH OS server'lardan ÖNCE "
                 "yükseltilir, OS değişirse Windows Server 2019/2022 ve tam backup/restore gerekir [1, 4.2 / 4.3 / 9.8.2]"])
    rows.append(["PC station envanteri (OS sürümü, Server/Workstation, NIC / CP tipi)", VERI_YOK, "-",
                 "OS değişiminde network adapter sırası ve HW Config atamaları değişebilir; PC OS'i backup'tan okunamaz [1, 4.3 / 9.4.1]"])
    rows.append(["ES yazılım versiyonları (Step7Bas.ver / SIMATIC Version View: STEP 7, CFC, SFC, Basis/APL, PDM, F Systems)", VERI_YOK, "-",
                 "Kurulu yazılım sürümü backup'tan okunamaz; müşteriden Version View çıktısı istenmeli"])
    rows.append(["Time synchronization (time master, NetPro time-of-day mode, WinCC Time Sync)", VERI_YOK, "-",
                 "V5-uyumlu mod kullanımı ve saat kaynağı bilinmiyor; ES / OS CP'lerinin time-of-day ayarı NetPro'da kontrol edilmeli [1, 4.3 / 9.4.1]"])
    rows.append(["Archive SQL yapılandırması (bağlı DB / segment sayısı, segment süresi)", KISMEN if mk.get("mdf") else VERI_YOK,
                 f"{mk.get('mdf', 0)} .mdf" if mk.get("mdf") else "-",
                 "Segment config / bağlı DB sayısı (redundant OS download riski) için sys.databases ve archive config müşteriden alınmalı"])
    rows.append(["Lifebeat Monitoring / OPC DA Server / SIMATIC Logon (parola koruması, FDA)", VERI_YOK, "-",
                 "OS rolü başına lifebeat / OPC DA beklentisi ve SIMATIC Logon gereksinimi bilinmiyor [1, 4.3 / 8.3 / 9.2.2]"])
    rows.append(["ES compile log'u (son compile / download zaman damgaları)", VERI_YOK, "-",
                 "ES ile AS'deki program aynı mı (Last compilation vs loaded program) teyit edilemez [1, 6.1.3 - 6.1.8]"])
    return rows


def quote_inputs(an) -> list[list[str]]:
    """[girdi, değer, kaynak / güven] — teklif hazırlığı için sayılar. Süre / fiyat üretilmez."""
    rows = []
    sts = an.stations
    cpus = Counter()
    for s in sts:
        for o, fw, n in s.cpus:
            cpus[(describe(o)[0] or n or o) + (f" {fw}" if fw else "")] += 1
    h = sum(1 for s in sts if any("-5H" in o.upper() or "5H" in (n or "").upper() for o, _, n in s.cpus))
    rows.append(["AS (HW station)", f"{len(sts)} station, {h} H-system" if sts else VERI_YOK,
                 f"HW Config / .s7h ({KANIT})" if sts else "HW bulunamadı"])
    if cpus:
        rows.append(["CPU tipleri", ", ".join(f"{k} ×{n}" for k, n in sorted(cpus.items())), KANIT])
    progs = [b for b in an.as_folders if b.counts]
    rows.append(["S7 program (dolu block klasörü)", str(len(progs)), f"ombstx ({KANIT})"])
    es_any = any(o.in_es for o in an.os_projects)
    os_pool = [o for o in an.os_projects if o.in_es or not es_any]       # sadece-OS girdide hepsi
    roles = Counter(o.role for o in os_pool)
    rows.append(["OS projeleri (ES içinde)" if es_any or not an.os_projects else "OS projeleri (.s7p yok: sadece WinCC)",
                 ", ".join(f"{r}: {n}" for r, n in sorted(roles.items())) or "-",
                 "wincproj"])
    m = an.manual
    from .licenses import po_from_backup
    bk = po_from_backup(an)
    parts, srcs = [], set()
    for label, key, man in (("AS RT PO", "as_rt_po", m.as_rt_po), ("OS PO", "os_po", m.os_po), ("archive tag", "archive_tags", m.archive_tags)):
        if man:
            parts.append(f"{label}: {man}")
            srcs.add("manuel giriş")
        elif key in bk:
            parts.append(f"{label}: {bk[key]['text']}")
            srcs.add("backup (PCS 7 License Information ile doğrula)")
        else:
            parts.append(f"{label}: veri yok, manuel giriş")
    rows.append(["AS RT PO / OS PO / archive tag", " / ".join(parts), ", ".join(sorted(srcs)) if srcs else VERI_YOK])
    from .licenses import build_view
    lv = build_view(an)
    ex_txt = "; ".join(f"{r[0]} {r[1]}" + (f" ({r[2]})" if r[2] else "") for r in lv.existing_rows if r[1] != "" or r[2])
    rows.append(["Mevcut lisanslar", ex_txt or VERI_YOK, "manuel giriş (existing_licenses)" if ex_txt else "Mevcut lisans girilmedi"])
    cnt = lv.inputs.counts
    rows.append(["Lisans upgrade istasyon sayıları (ES / OS server / OS client)",
                 " / ".join(str(cnt[k]) if cnt.get(k) is not None else "-" for k in ("es", "os_server", "os_client")),
                 "wincproj rolleri; '-' = manuel giriş"])
    fb300 = sum(b.fb_instances.get(300, 0) for b in an.as_folders if "SFC" in b.features)
    charts = sum(o.sfc.get("charts", 0) for o in os_pool if o.role in ("server", "es"))
    rows.append(["SFC", f"FB300 instance {fb300}; OS'te görselleştirilen chart {charts}" if fb300 or charts else "yok",
                 f"SUBBLK + SfcRtBase/ChartLst ({KANIT})"])
    rows.append(["SFC visualization lisansı", "runtime station başına (chart başına değil); chart'lar OS RT PO'ya sayılır"
                 if charts else "-", "PCS 7 manual [1]" if charts else "-"])
    f_as = [b.as_label for b in an.as_folders if "F-System" in b.features]
    rows.append(["F-System", ", ".join(f_as) if f_as else "yok", f"F-block / F-driver ({KANIT})" if f_as else "-"])
    lm = [k for k, v in an.lm_status.items() if not str(v.get("status", "")).startswith("kurulu, kullanılmıyor")]
    rows.append(["Logic Matrix (kullanılan)", ", ".join(lm) or "yok / kullanılmıyor", "instance + WinCC"])
    if an.wincc:
        for name, w in sorted(an.wincc.items()):
            rows.append([f"WinCC {name}: tag / alarm / connection", f"{fmt_num(w.total_tags)} / {fmt_num(w.alarms)} / {len(w.connections)}",
                         f"Configuration Studio export ({KANIT})"])
    else:
        rows.append(["Tag / alarm sayıları", VERI_YOK, "Configuration Studio export yok"])
    cust = sum(len(b.custom_blocks) for b in an.as_folders)
    rows.append(["Custom FB", str(cust), f"block author ({KANIT})"])
    gsd = sorted({k for s in sts for k in s.gsd})
    rows.append(["3rd party GSD cihaz tipi", str(len(gsd)), f"HW Config export ({KANIT})" if sts else "-"])
    return rows


def finding_status(f) -> str:
    """BLOCKER (upgrade'i engeller) / RİSK (Yüksek-Orta) / BİLGİ (Düşük)."""
    if f.blocking:
        return "BLOCKER"
    return "BİLGİ" if f.severity.value == "Düşük" else "RİSK"


def _kb(an, check_id: str) -> list[str]:
    """Doküman KB referansları (KB kurulmamışsa boş; kurulu ama eşleşme yoksa 'kaynak bulunamadı')."""
    refs = getattr(an, "kb_refs", None)
    if not refs:
        return []
    from .kb import ref_text
    got = refs.get(check_id) or []
    return [f"Doküman: {ref_text(r)}" for r in got] or ["Doküman: kaynak bulunamadı"]


FINDINGS_COLUMNS = ["ID", "Konu", "Durum", "Önem", "Güven", "Detay", "Aksiyon (sorumlu)", "Kaynak"]


def findings_rows(an, include_unverified: bool = False) -> list[list[str]]:
    """FINDINGS_COLUMNS sırasıyla satırlar + kontrol edilemeyenler (VERİ YOK). Varsayılan: sadece doğrulanmış bulgular."""
    from .checks import action_for
    pool = an.findings if include_unverified else verified_findings(an)
    rows = [[f.fid, f.title, finding_status(f), f.severity.value, conf_label(f.confidence), f.detail,
             " ".join(x for x in (action_for(f.check_id)[0], f"({action_for(f.check_id)[1]})"
                                  if action_for(f.check_id)[1] else "") if x) or "-",
             "; ".join(f.sources + _kb(an, f.check_id)) or "-"] for f in pool]
    from .checks import CHECKS
    titles = {c.id: c.title for c in CHECKS}
    rows += [["-", titles.get(i, i), VERI_YOK, "-", "-", f"Kontrol edilemedi: {why}", "Eksik veriyi sağla", "-"]
             for i, why in an.not_checked]
    return rows


def findings_json(an) -> list[dict]:
    """findings.json: her bulgu durum + güven + assumption (ÇIKARIM -> True, raporda sarı)."""
    out = []
    for f in an.findings:
        d = f.to_dict()
        d["status"] = finding_status(f)
        d["guven"] = conf_label(f.confidence)
        d["assumption"] = d["guven"] != KANIT
        from .checks import action_for
        d["action"], d["owner"] = action_for(f.check_id)
        out.append(d)
    out += [{"check_id": i, "status": VERI_YOK, "detail": why} for i, why in an.not_checked]
    return out


__all__ = ["backup_coverage", "quote_inputs", "findings_rows", "findings_json", "finding_status", "conf_label",
           "verified_findings", "unverified_findings", "VAR", "KISMEN", "YOK", "VERI_YOK",
           "KANIT", "CIKARIM", "VARSAYIM"]
