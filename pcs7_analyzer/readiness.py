"""
Upgrade hazırlık (readiness) tabloları — `Analysis` üzerinden, yeni okuma yapmaz.

- backup_coverage: backup'ta ne var / ne yok + eksikliğin analize etkisi (önce bu okunmalı)
- quote_inputs:    teklif için girdiler (AS / OS / PO / SFC / F / tag-alarm), her biri kaynaklı
- findings_rows:   tüm bulgular kaynak + güven (KANIT / ÇIKARIM) ile

Durum değerleri: "Var", "Kısmen", "Yok", "VERİ YOK" (backup'tan okunamaz, kullanıcıdan istenir).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .fmt import fmt_num
from .mlfb_info import describe
from .model import CONFIDENCE_LEVELS, EVIDENCE_CLASSES, RISK_LEVELS, Confidence, Severity
from .negative import NegativeEvidence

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


STATION_KEYS = (("es", "ES"), ("server", "Server"), ("standby", "Standby"), ("single", "Single"), ("client", "Client"),
                ("ph", "Process Historian"), ("h_os_pc", "H-AS'e bağlı OS PC"))

_ES_CLIENT = re.compile(r"(clnt|client|osc)_?es\d*$", re.I)          # ES üzerindeki client (ör. OSCLNTES)
_ES_TOKEN = re.compile(r"^(es|eng|engineering)(pc|stn|station)?$")
_SRV_TOKENS = {"srv", "server", "stby", "standby", "sv"}


def is_es_name(name: str) -> bool:
    """PC station adı ES mi: ad parçalarından (harf / rakam grupları; ES01, PCS7_ES, ESPC, ENG, Engineering) biri ES / ENG ise;
    ad server parçası içeriyorsa (ES_SRV, ENG_SRV1) ES değil (server). ES üzerindeki client (…CLNTES) ES sayılır."""
    low = str(name).lower()
    if _ES_CLIENT.search(low):
        return True
    toks = re.findall(r"[a-z]+|\d+", low)
    if _SRV_TOKENS & set(toks):
        return False
    return any(_ES_TOKEN.match(t) for t in toks)


class _Evidence(dict):
    """pc_station_evidence sonucu (6 anahtarlı dict) + yapı kanıtı: master_os = altında OS nesnesi olan 'WinCC Appl.' PC'leri,
    ref = yalnız 'WinCC Appl. Ref.' taşıyan PC'ler."""

    def __init__(self, *a):
        super().__init__(*a)
        self.master_os: list[str] = []
        self.ref: list[str] = []


def pc_station_evidence(netpro) -> dict[str, list[str]]:
    """HW Config PC station'larından PC rolleri (PcStation.apps) -> PC station adları:
    'es' = adı ES / ENG ile başlayan ya da ES üzerindeki client (…CLNTES); 'ph' = Process Historian;
    'client' = WinCC Appl. Client (Ref.); 'standby' = WinCC Appl. (stby); 'os' = WinCC Appl. / Ref. (server ya da single)."""
    out = _Evidence({"es": [], "os": [], "master": [], "standby": [], "client": [], "ph": []})
    seen: set = set()
    for p in sorted(getattr(netpro, "pc_stations", None) or [],
                    key=lambda x: (str(getattr(x, "project", "") or ""), str(getattr(x, "name", "")))):
        name, apps = str(getattr(p, "name", "")), set(getattr(p, "apps", None) or [])
        key = (str(getattr(p, "project", "") or ""), name.casefold())
        if key in seen:                 # aynı projede aynı ad tekrar yazılmaz; farklı projedeki aynı ad ayrı PC sayılır
            continue
        seen.add(key)
        if "ph" in apps:
            out["ph"].append(name)
        elif "wincc" in apps and getattr(p, "os_obj", None) is True:
            out["os"].append(name)              # altında OS nesnesi var = server / single, ad ES / ENG olsa da ES değil
            out["master"].append(name)
            out.master_os.append(name)
        elif is_es_name(name):
            out["es"].append(name)
        elif "client" in apps:
            out["client"].append(name)
        elif "standby" in apps:
            out["standby"].append(name)
        elif apps & {"wincc", "wincc_ref"}:
            out["os"].append(name)
            if "wincc_ref" in apps and "wincc" not in apps:
                out.ref.append(name)
            if "wincc" in apps:
                out["master"].append(name)          # Ref. değil: server yapısında server sayısı bundan
    return out


def single_pcs(pcs: dict) -> list[str]:
    """Single station PC'leri: OS PC'leri; OS nesneli 'WinCC Appl.' PC'si ile birlikte 'WinCC Appl. Ref.' PC'leri de varsa
    OS nesneli PC server'dır (single'a girmez), Ref. PC'leri single station'dır."""
    os_ = list(pcs.get("os") or [])
    if getattr(pcs, "master_os", None) and getattr(pcs, "ref", None):
        return [n for n in os_ if n not in set(pcs.master_os)]
    return os_


ROLE_UNSURE_MARK = "rol proje adından belirlenemedi"      # analyze._analyze_os: rolü addan çıkmayan OS projesi notu


def apply_role_evidence(an) -> list[str]:
    """Rolü proje adından çıkmayan OS projelerine (role_note 'rol proje adından belirlenemedi', dosyadan da okunmamış)
    NetPro PC station kanıtıyla rol atar. Bir OS projesi server (single dahil), client ya da ES'tir; 'belirsiz' son durum değil.
    Kanıt: ES dışı WinCC Appl. PC'leri = server / single, client PC'leri = client. Bilinen rollü projeler PC'lerden düşülür;
    artan PC yalnız TEK tarafta (server ya da client) varsa o rol atanır (server: artan PC sayısı belirsiz proje sayısını
    karşılamalı). Her iki tarafta ya da hiçbirinde artan yok -> kanıt tekil değil, rol belirsiz kalır (adetsiz satır + teyit).
    Atanan proje `role_evidence` + kısa teyit notu taşır (rapor 'OS rolleri' teyit maddesi). İdempotent. Atananların adları döner."""
    oss = [o for o in (getattr(an, "os_projects", None) or []) if o.role not in ("library", "reference")]
    es_any = any(o.in_es for o in oss)
    pool = [o for o in oss if o.in_es or not es_any]
    unsure = [o for o in pool if ROLE_UNSURE_MARK in (o.role_note or "") and not getattr(o, "role_source", "")
              and not getattr(o, "role_evidence", "")]
    if not unsure:
        return []
    ev = pc_station_evidence(getattr(an, "netpro", None))
    server_pcs = len(ev["os"]) + len(ev["standby"])
    client_pcs = len(ev["client"])
    if not (server_pcs or client_pcs):
        return []
    known = [o for o in pool if o not in unsure]
    srv_known = sum(1 for o in known if o.role in ("server", "standby"))
    cli_known = sum(1 for o in known if o.role == "client")
    srv_def, cli_def = server_pcs - srv_known, client_pcs - cli_known
    if (srv_def > 0) == (cli_def > 0):                  # ikisi de artan ya da ikisi de yok: kanıt tekil değil
        return []
    if srv_def > 0:
        if srv_def < len(unsure):                       # server PC'leri belirsiz projeleri karşılamıyor
            return []
        role, pcs = "server", ev["os"] + ev["standby"]
    else:
        role, pcs = "client", ev["client"]
    note = f"rol NetPro PC station kaydından atandı ({role}: " + ", ".join(pcs[:4]) + (", …" if len(pcs) > 4 else "") + ")"
    for o in unsure:
        o.role, o.role_note, o.role_evidence = role, note, note
    return sorted(o.info.name for o in unsure)


def station_counts_text(c: dict) -> str:
    """Tek satır istasyon sayıları ('ES 1 · Server 2 (redundant) · Standby 1 · Client 5 · Process Historian 1');
    sıfır / bilinmeyen kalem yazılmaz. Rapor (Mevcut mimari) ve envanter (Mevcut durum) aynı biçimi kullanır."""
    parts = []
    for k, label in STATION_KEYS:
        if k == "h_os_pc":          # kullanıcı kararı: istasyon satırında yok (yalnız teklif Dayanak bilgi satırında, açıklamalı)
            continue
        n = c.get(k) or 0
        if n:
            parts.append(f"{label} {n}" + (" (redundant)" if k == "server" and c.get("standby") else ""))
    return " · ".join(parts)


def station_counts(roles: Counter | dict, h_system: bool, es_present: bool = False, pcs: dict | None = None) -> dict:
    """Rol sayılarından istasyon sayıları. 'server (arşiv var)' = server; OS projeleri ES (.s7p) içindeyse ES en az 1;
    H-AS'e bağlı OS PC = H-system varsa server + standby + single (teklif kuralıyla aynı).
    pcs (`pc_station_evidence`): Single Station projesi + server / client yoksa OS PC sayısı = WinCC uygulamalı PC
    station sayısı (WinCC Appl. Ref. = aynı projeyi çalıştıran ek single station); ES ve Process Historian PC sayısı."""
    r = Counter()
    for role, n in dict(roles).items():
        r["server" if str(role).startswith("server") else str(role)] += n
    out = {k: r.get(k, 0) for k, _ in STATION_KEYS if k != "h_os_pc"}
    if es_present:
        out["es"] = max(out["es"], 1)
    if pcs:
        if getattr(pcs, "master_os", None) and getattr(pcs, "ref", None) and not (out["server"] or out["standby"] or out["client"]):
            # OS nesneli 'WinCC Appl.' PC'leri = server; Ref. PC'leri single station (OS projesi single-user görünse de)
            n_srv = len(pcs.master_os)
            out["single"] = max(len(pcs.ref), out["single"] - n_srv)
            out["server"] = n_srv
        elif pcs.get("os") and out["single"] and not (out["server"] or out["standby"] or out["client"]):
            out["single"] = max(out["single"], len(pcs["os"]))
        elif out["server"] or out["standby"] or out["client"]:      # server / client yapısı: PC başına sayı
            # server PC'leri: 'WinCC Appl.' (master) + standby PC'ler; standby PC'nin uygulaması da 'WinCC Appl.' olabilir,
            # çift sayılmaz: toplam server PC = max(proje sayısı, PC sayısı), standby ayrılır, kalan server
            n_stby_pc = len(pcs.get("standby") or [])
            total = max(out["server"] + out["standby"], len(pcs.get("master") or []) + n_stby_pc)
            if total:
                out["standby"] = max(out["standby"], n_stby_pc)
                out["server"] = max(total - out["standby"], 0)
            out["client"] = max(out["client"], len(pcs.get("client") or []))
        if pcs.get("es"):
            # HW Config'teki ES PC station'ı OS projesi olmasa da ES'tir (yalnız AS engineering backup'ı); aksi halde
            # istasyon satırı ES 0 derken teklif Engineering upgrade paketi 1 yazıyordu
            out["es"] = max(out["es"], len(pcs["es"]))
        out["ph"] = len(pcs.get("ph") or [])
    out["h_os_pc"] = (out["server"] + out["standby"] + out["single"]) if h_system else 0
    return out


def analysis_station_counts(an) -> dict:
    """Analysis -> station_counts (ES içindeki OS projeleri; sadece-OS girdide hepsi; library / referans hariç)."""
    es_any = any(o.in_es for o in an.os_projects)
    from .licenses import lic_role
    roles = Counter(lic_role(o) for o in an.os_projects
                    if (o.in_es or not es_any) and o.role not in ("library", "reference"))
    h = any(is_h_station(s) for s in (getattr(an, "stations", None) or []) if getattr(s, "as_kind", "proses") == "proses")
    return station_counts(roles, h, es_any, pc_station_evidence(getattr(an, "netpro", None)))


def is_h_cpu(mlfb: str, name: str = "") -> bool:
    """H CPU: MLFB / adda '-<rakam>H' (410-5H, 414-4H, 417-4H). Teklif kuralıyla aynı kalıp."""
    import re
    return any(re.search(r"-\dH", (x or "").replace(" ", "").upper()) for x in (mlfb, name))


def station_type_token(text: str) -> str:
    """station_text'in station tipi: HOBJECT1 / .s7h kaynağında ilk sözcük ('S7-400H'); HW Config export'unda satır
    'STATION S7400H , "<ad>"' biçimindedir: 'STATION' atlanır, export yazımı (S7400H / S7400 / S7300) 'S7-400H' biçimine çevrilir."""
    toks = (text or "").replace(",", " ").split()
    if toks and toks[0].upper() == "STATION":
        toks = toks[1:]
    t = (toks[0] if toks else "").upper()
    return {"S7400H": "S7-400H", "S7400": "S7-400", "S7300": "S7-300"}.get(t, t)


def is_h_station(s) -> bool:
    """H-system station: H-Sync modülü var veya CPU'su H CPU (`is_h_cpu`). Rapor, readiness, checks, roadmap ve
    envanter H sayımının TEK kaynağı (aynı rapor içinde farklı H sayısı çıkmasın)."""
    if getattr(s, "h_sync", 0):
        return True
    # HW Config station tipi biliniyorsa esas: 'S7-400' (H değil) station'daki 410-5H tek CPU olarak çalışır
    st = station_type_token(getattr(s, "station_text", ""))
    if st in ("S7-400", "S7-300"):
        return False
    if st == "S7-400H" and getattr(s, "kind", "") == "hobject":
        return True            # HW okunamadı: HOBJECT1 station tipi H (OBJTYP 1315650)
    return any(is_h_cpu(o, n) for o, _, n in getattr(s, "cpus", []) or [])


def _ex(items, n=2) -> str:
    items = list(items)
    if not items:
        return "-"
    return ", ".join(items[:n]) + (f" (+{len(items) - n})" if len(items) > n else "")


# Alt sistem yoksa analize etkisi: `backup_coverage` (Analize etkisi sütunu) ve `coverage_table` (Eksik ve etkisi) aynı cümleyi kullanır.
IMPACT = {
    "projects": "Retrieve edilebilir STEP 7 projesi yok: proje yapısı ve AS listesi çıkarılamaz",
    "blocks": "Block / library / instance analizi yapılamaz",
    "hw": "AS hardware'i çıkarılamaz: HW Config export'u gerekli",
    "symbol": "Block klasörü ↔ AS eşlemesi ve header'sız F-block isimleri doğrulanamaz",
    "os": "OS analizi yapılamaz (picture, script, OPC, SFC visualization)",
    "mdf": "SQL boyutu değerlendirilemez",
}


def backup_coverage(an) -> list[list[str]]:
    """[kontrol, durum, kanıt (adet / örnek path), analize etkisi]. Alt sistem bazlı 6 sütunlu tablo: `coverage_table`."""
    d = an.discovery
    mk = d.markers or {}
    rows = []

    def row(name, ok, evidence, impact_missing, partial=False, impact_partial=""):
        st = KISMEN if (ok and partial) else VAR if ok else YOK
        rows.append([name, st, evidence, impact_partial if st == KISMEN else "-" if ok else impact_missing])

    row("Multiproject / proje (.s7f / .s7p)", bool(d.projects),
        f"{len(d.multiprojects)} multiproject, {len(d.projects)} proje: {_ex(d.projects)}",
        IMPACT["projects"])
    row("Library projesi (.s7l, master data)", bool(d.libraries), f"{len(d.libraries)}: {_ex(d.libraries)}",
        "Master data library backup'ta değil: OB_DIAG / OR_M_16 / OR_M_32 kontrolü sadece AS block klasörlerinde yapıldı")
    full = [b for b in d.block_folders if not b.is_empty]
    no_dbt = [b for b in full if not b.dbt]
    row("Block klasörleri (ombstx/offline)", bool(full),
        f"{len(full)} dolu, {len(d.block_folders) - len(full)} boş",
        IMPACT["blocks"],
        partial=bool(no_dbt), impact_partial=f"{len(no_dbt)} klasörde SUBBLK.DBT yok: instance sayıları eksik")
    hw_read = bool(an.stations or getattr(an, "hw_tree", None) or d.cfg_exports or d.s7h_files)
    if not hw_read:      # HW backup'tan hiç okunamadıysa tek teyit maddesi; hOmSave7 / .s7h / export okunduysa madde yok
        row("Hardware (HW Config export / .s7h / hOmSave7)", False, "-", IMPACT["hw"])
    row("Symbol table (SYMLIST.DBF / .asc)", bool(d.symbol_tables or d.symbol_exports),
        f"{len(d.symbol_tables)} SYMLIST, {len(d.symbol_exports)} export",
        IMPACT["symbol"])
    src_n = mk.get("s7asrcom", 0) + mk.get("awl", 0) + mk.get("scl", 0)
    row("Block source'ları (s7asrcom / AWL / SCL)", bool(src_n), f"{fmt_num(src_n)} dosya",
        "Custom block source'u backup'ta yok: recompile edilebilirlik kontrol edilemedi")
    row("OS projeleri (wincproj / .mcp)", bool(d.os_projects), f"{len(d.os_projects)}: {_ex(o.name for o in d.os_projects)}",
        IMPACT["os"])
    row("OS picture'ları (.pdl)", bool(mk.get("pdl")), f"{fmt_num(mk.get('pdl', 0))} dosya",
        "Picture analizi yapılamaz")
    row("OS veritabanı (.mdf)", bool(mk.get("mdf")), f"{mk.get('mdf', 0)} .mdf, {mk.get('ldf', 0)} .ldf",
        IMPACT["mdf"])
    row("Configuration Studio export (tag / alarm)", bool(d.wincc_exports), f"{len(d.wincc_exports)}",
        "Tag / alarm / connection sayıları ve 3rd party OPC VERİ YOK (.mdf export'suz okunamıyor)")
    from pathlib import Path
    rows.append(["Released Modules listesi", VAR if an.released_list else YOK, Path(an.released_list).name if an.released_list else "-",
                 "-" if an.released_list else "HW uyumluluk kontrolü yapılamaz"])
    m = an.manual
    from .licenses import po_from_backup
    bk = po_from_backup(an)
    got = [k for k, man in (("as_rt_po", m.as_rt_po), ("os_po", m.os_po), ("archive_tags", m.archive_tags)) if man or k in bk]
    names = {"as_rt_po": "AS RT PO", "os_po": "OS PO", "archive_tags": "archive tag"}
    alm = getattr(an, "alm_licenses", None)
    if alm:
        miss = [names[k] for k in names if k not in got]
        rows.append(["Lisans (PO, archive tag, ALM key)", KISMEN if miss else VAR,
                     f"ALM export'u: {len(alm)} kayıt" + (("; backup / manuel: " + ", ".join(names[k] for k in got)) if got else ""),
                     ("PCS 7 License Information (kullanılan PO) müşteriden istenmeli; eksik: " + ", ".join(miss)) if miss else "-"])
    else:
        rows.append(["Lisans (PO, archive tag, ALM key)", KISMEN if got else VERI_YOK,
                     ("backup / manuel: " + ", ".join(names[k] for k in got)) if got else "-",
                     "ALM key ve mevcut lisans listesi backup'tan okunamaz: PCS 7 License Information ve ALM key listesi "
                     "müşteriden istenmeli" + ("" if len(got) == 3 else "; eksik: " + ", ".join(names[k] for k in names if k not in got))])
    from .licenses import effective_existing
    has_ex = bool(effective_existing(m))
    rows.append(["Mevcut lisanslar (upgrade paketi adetleri)", VAR if has_ex else VERI_YOK,
                 ("ALM export'u" if alm else "manuel giriş") if has_ex else "-",
                 "-" if has_ex else "Mevcut lisans girilmedi: ALM erişimi yok, müşteri isterleri formunun Mevcut lisanslar sayfasına girilmeli; "
                 "paket adetleri girdi sayımına göre"])
    rows.append(["Compatibility Tool çıktısı", VERI_YOK, "-",
                 "3rd party / add-on yazılım uyumu teyit edilemez; tesis PC'lerinde çalıştırılmalı"])
    if any("F-System" in b.features for b in an.as_folders):
        rows.append(["CPU local data / F program şifresi", VERI_YOK, "-",
                     "Download'da local data yetersizliği ve F block update'te şifre sorusu öngörülemez; müşteriden alınmalı"])
    else:    # F-System yok: F program şifresi sorulmaz ('F-System: yok' satırıyla çelişmesin)
        rows.append(["CPU local data", VERI_YOK, "-",
                     "Download'da local data yetersizliği öngörülemez; müşteriden / HW Config'ten alınmalı"])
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
    ph_pcs = pc_station_evidence(getattr(an, "netpro", None))["ph"]
    rows.append(["Process Historian / Information Server (sürüm, update seviyesi, OS)", KISMEN if ph_pcs else VERI_YOK,
                 ("PH PC station: " + ", ".join(ph_pcs) + "; sürüm okunamaz") if ph_pcs else "-",
                 "Desteklenen yol: PH 2014 SP3 Upd6 / 2020 SP2 Upd6 / 2024 SP1 Upd2 -> 2024 SP1 Upd3; PH OS server'lardan ÖNCE "
                 "yükseltilir, OS değişirse Windows Server 2019/2022 ve tam backup/restore gerekir [1, 4.2 / 4.3 / 9.8.2]"])
    sw = getattr(an, "installed_software", None)
    if sw is not None and getattr(sw, "items", None):
        rows.append(["ES yazılım versiyonları (Step7Bas.ver / SIMATIC Version View: STEP 7, CFC, SFC, Basis/APL, PDM, F Systems)",
                     VAR, f"Installed Software export'u: {len(sw.items)} ürün, {len(sw.hosts)} PC", "-"])
    else:
        rows.append(["ES yazılım versiyonları (Step7Bas.ver / SIMATIC Version View: STEP 7, CFC, SFC, Basis/APL, PDM, F Systems)", VERI_YOK, "-",
                     "Kurulu yazılım sürümü backup'tan okunamaz; müşteriden Version View çıktısı istenmeli"])
    rows.append(["Time synchronization (time master, NetPro time-of-day mode, WinCC Time Sync)", VERI_YOK, "-",
                 "V5-uyumlu mod kullanımı ve saat kaynağı bilinmiyor; ES / OS CP'lerinin time-of-day ayarı NetPro'da kontrol edilmeli [1, 4.3 / 9.4.1]"])
    rows.append(["Lifebeat Monitoring / OPC DA Server", VERI_YOK, "-",
                 "OS rolü başına lifebeat / OPC DA beklentisi bilinmiyor [1, 4.3 / 8.3 / 9.2.2]"])
    if not getattr(an, "netpro", None):       # NetPro backup'tan okunduysa madde yok; okunamadıysa teyit
        rows.append(["NetPro bağlantıları / PC station konfigürasyonu", VERI_YOK, "-",
                     "Backup'tan okunamadı: bağlantı listesi NetPro'dan alınmalı"])
    rows.append(["ES compile log'u (son compile / download zaman damgaları)", VERI_YOK, "-",
                 "ES ile AS'deki program aynı mı (Last compilation vs loaded program) teyit edilemez [1, 6.1.3 - 6.1.8]"])
    return rows


# ---------------------------------------------------------------------------
# Backup kapsamı: alt sistem bazında (Analysis veya Inventory ile çalışır, yeni okuma yapmaz)
# ---------------------------------------------------------------------------
# DAHİLİ neden sınıfı (yalnız modelde / findings.json / forensic_coverage JSON; kullanıcı çıktısında harf kodu yok).
REASON_CLASSES = {
    "A": "beklenen konumda bulunamadı", "B": "bulundu, okuyucu anlamıyor", "C": "kısmen okundu",
    "D": "normalde proje backup'ında saklanmaz", "E": "online PLC gerekir", "F": "çalışan OS server / PC gerekir",
    "G": "ES / PC yazılım envanteri gerekir", "H": "ALM lisans verisi gerekir", "I": "müşteri dokümanı gerekir",
    "J": "3. parti üretici verisi gerekir",
    "K": "ilişki için mühendislik aracı (SIMATIC Manager / HW Config / NetPro) gerekir",
    "L": "backup bozuk veya eksik",
}
# Kullanıcıya düz Türkçe neden (harf kodu yok)
REASON_PLAIN = {
    "A": "backup'ta beklenen yerde yok", "B": "backup'ta var ama okunamadı", "C": "yalnız bir kısmı okunabildi",
    "D": "proje backup'ında normalde bulunmaz", "E": "online CPU'dan alınır", "F": "çalışan OS server / PC'den alınır",
    "G": "ES / PC'lerdeki kurulu yazılım listesinden alınır", "H": "ALM'den alınır", "I": "müşteri dokümanından alınır",
    "J": "3. parti üreticiden alınır",
    "K": "SIMATIC Manager'da açılarak çözülür", "L": "backup eksik veya bozuk görünüyor",
}
# Dahili güven: high = dosyada birebir, medium = iki dolaylı kaynak uyumlu / gözlenmiş ama belgesiz kural, low = tek dolaylı kaynak.
INTERNAL_CONF = ("high", "medium", "low")

_REASON_RULES = (        # (regex, sınıf): ilk eşleşen kazanır; NotChecked / VERİ YOK metninden
    (r"online|PLC'den|Last compilation|compile log", "E"),
    (r"Installed Software|kurulu yazılım|Version View|Compatibility Tool", "G"),
    (r"ALM|lisans|License", "H"),
    (r"müşteri(den|nin)|doküman|F program şifre|F-monitoring", "I"),
    (r"Configuration Studio|\.mdf|ERRORLOG|arşiv|archive|time sync|lifebeat", "D"),
    (r"kesik|truncated|DBT yok|bozuk|okuma hatası|zip|tutarsız", "L"),
    (r"eşlenemey|CFC bağlantı|DOTS|SFC iç yapı|PN device|CPU parametre|CPU properties|clock|OB85|OB1 PIP", "K"),
    (r"yok|bulunamadı|okunamadı|bulunamıyor|bilinmiyor", "A"),
    (r"tespit edilemedi|anlaşılmadı|çözülemedi|MC5LEN", "B"),
)


def classify_reason(text: str) -> str:
    """Önce checks.NotChecked'ın açık sınıfı (ReasonText.reason_class); yoksa metinden türet."""
    explicit = getattr(text, "reason_class", "")
    if explicit:
        return explicit
    return _classify_reason_text(text)


def _classify_reason_text(text: str) -> str:
    """NotChecked / VERİ YOK metninden DAHİLİ neden sınıfı (A–L). Eşleşme yoksa 'B' (okundu, anlaşılmadı)."""
    for pat, cls in _REASON_RULES:
        if re.search(pat, str(text or ""), re.I):
            return cls
    return "B"


# DAHİLİ girdi türü: eksik / dış girdi gereken alt sistemin verisi hangi türde bir girdiyle gelir (backup / export / customer / online).
INPUT_KINDS = ("backup", "export", "customer", "online")
_KIND_BY_REASON = {"E": "online", "F": "online", "G": "export", "H": "export", "I": "customer", "J": "customer", "D": "customer",
                  "K": "customer", "L": "customer"}


def input_kind_of(r) -> str:
    """Satırın girdi türü: Var -> backup; eksikse neden sınıfından (online PLC / çalışan OS = online, kurulu yazılım / ALM = export,
    müşteri dokümanı / 3. parti / backup'ta saklanmayan = customer, aksi backup)."""
    if r.status == VAR:
        return "backup"
    return _KIND_BY_REASON.get(r.reason, "backup")


COVERAGE_COLUMNS = ["Alt sistem", "Beklenen konum", "Bulundu", "Okundu", "Eksik ve etkisi", "Dış girdi gerekir mi"]


@dataclass
class CoverageRow:
    key: str             # kararlı anahtar (confirm.data_requests / QA bu anahtarla eşler)
    subsystem: str
    expected: str
    found: str           # 'Evet · …' / 'Kısmen · …' / 'Hayır'
    read: str            # 'Evet' / 'Kısmen · …' / 'Hayır'
    missing: str         # eksik + analize etkisi ('-' = yok)
    external: str        # 'Hayır' / 'Evet: …'
    status: str = VAR    # Var / Kısmen / Yok / VERİ YOK (sayfa rengi; sütun değil)
    reason: str = ""     # DAHİLİ neden sınıfı A–J (yalnız status != Var)
    internal_conf: str = "high"     # DAHİLİ güven (high / medium / low)
    input_kind: str = ""            # DAHİLİ girdi türü: backup / export / customer / online (boşsa `input_kind_of`)
    found_path: tuple = ()          # DAHİLİ: maskeli örnek yollar (FOUND_PATH)
    method: str = ""                # DAHİLİ: okuma yöntemi (EXTRACTION_METHOD)

    def user_row(self) -> list[str]:
        return [self.subsystem, self.expected, self.found, self.read, self.missing, self.external]

    def internal(self) -> dict:
        kind = self.input_kind or input_kind_of(self)
        missing = self.status != VAR
        return {"key": self.key, "subsystem": self.subsystem, "found": self.found, "read": self.read, "status": self.status,
                "reason_class": self.reason, "reason": REASON_CLASSES.get(self.reason, ""), "confidence": self.internal_conf,
                "confidence_level": ("NOT VERIFIABLE" if self.status == VERI_YOK else self.internal_conf.upper()),
                "input_kind": kind, "found_path": list(self.found_path),
                "extraction_method": self.method, "parser_method": self.method, "missing": self.missing,
                "external_input": self.external,
                "customer_input_required": missing and kind in ("customer", "export"),
                "site_verification_required": missing and kind == "online"}


def cov_facts(o) -> dict:
    """Alt sistem durumları için olgular (Analysis ya da Inventory; ikisinde de aynı alan adı yoksa getattr ile)."""
    d = o.discovery
    mk = d.markers or {}
    g = lambda *names: next((getattr(o, n) for n in names if getattr(o, n, None)), None)       # noqa: E731
    folders = list(d.block_folders)
    full = [b for b in folders if not b.is_empty]
    an_folders = getattr(o, "block_folders", None)
    if an_folders:
        read_n = sum(1 for b in an_folders if getattr(b, "counts", None) and not getattr(b.info, "is_library", False)) \
            or sum(1 for b in an_folders if getattr(b, "counts", None))
        sym_read = any(getattr(b, "symbol_source", "") for b in an_folders)
    else:
        read_n = len(getattr(o, "block_data", None) or [])
        sym_read = bool(getattr(o, "symbol_sheets", None))
    stations = getattr(o, "stations", None) or []
    unread = [s for s in stations if getattr(s, "hw_unread", False)]
    hw_read = bool([s for s in stations if not getattr(s, "hw_unread", False)] or g("hw_tree", "hw_stations", "hw_tree_stations", "hw_scan"))
    netpro = getattr(o, "netpro", None)
    ph_pcs = pc_station_evidence(netpro)["ph"] if netpro else []
    phs = g("plant_hierarchies", "plant_hier")
    os_n = sum(1 for p in d.os_projects if not getattr(p, "is_library", False))
    os_read = bool(g("os_projects", "os_rows"))
    mdf_read = bool(g("wincc_mdf") or any(getattr(v, "archive", None) or getattr(v, "alarm", None)
                                          for v in (getattr(o, "os_details", None) or {}).values()))
    return {
        "projects": len(d.projects), "mps": len(d.multiprojects), "libs": len(d.libraries),
        "cfg": len(d.cfg_exports), "s7h": len(d.s7h_files), "homsave": int(mk.get("homsave7", 0)),
        "hw_read": hw_read, "hw_unread": len(unread),
        "s7netze": int(mk.get("s7netze", 0)), "netpro": netpro is not None and bool(
            getattr(netpro, "connections", None) or getattr(netpro, "pc_stations", None) or getattr(netpro, "subnets", None)),
        "folders": len(folders), "folders_full": len(full), "folders_read": read_n,
        "no_dbt": sum(1 for b in full if not b.dbt),
        "symbols": len(d.symbol_tables) + len(d.symbol_exports), "sym_read": sym_read,
        "s7cfc": int(mk.get("s7cfc", 0)), "charts": bool(g("chart_counts", "chart_rows")),
        # CFC export (Global/*_PS.csv, *_B.csv): analiz varsa okunan export, yoksa (Inventory) keşfedilen dosya
        "cfc_export": (bool(getattr(o, "cfc_exports")) if getattr(o, "cfc_exports", None) is not None
                       else bool(getattr(d, "cfc_ps_files", None) or getattr(d, "cfc_b_files", None))),
        "ph_tree": _ph_nodes(phs) > 0, "ph_unread": bool(phs) and _ph_nodes(phs) == 0, "ph_libs": bool(getattr(o, "plant_hier_libraries", None)),
        "os_n": os_n, "os_read": os_read, "pdl": int(mk.get("pdl", 0)),
        "mdf": int(mk.get("mdf", 0)), "mdf_read": mdf_read, "wincc_exports": len(d.wincc_exports),
        "ph_pcs": ph_pcs,
        "sw": bool(g("installed_software", "sw_installed")), "alm": bool(g("alm_licenses", "alm_keys")),
        "po": bool(getattr(o, "po", None)),
        "diag_files": sum(int(mk.get(k, 0)) for k in ("sql_errorlog", "evtx", "diagnose")),
        "diag_read": getattr(o, "diag", None) is not None,
        "f_system": any("F-System" in getattr(b, "features", []) for b in getattr(o, "as_folders", None) or []),
        "as_n": len(stations) or len(getattr(o, "folder_rows", None) or []) or len(g("hw_stations", "hw_tree_stations") or []),
        "has_manual_lic": bool(getattr(o, "manual", None) and (o.manual.as_rt_po or o.manual.os_po or o.manual.archive_tags)),
        # PK-1: forensic alt sistemleri (Bulundu = discovery işaretleri; Okundu = analiz / envanter olguları)
        "src_files": sum(int(mk.get(k, 0)) for k in ("s7asrcom", "awl", "scl")),
        "sfc_blocks": any("SFC" in str(x) for b in (getattr(o, "as_folders", None) or []) for x in (getattr(b, "features", None) or [])),
        "gsd_files": int(mk.get("gsd", 0)), "gsdml_files": int(mk.get("gsdml", 0)),
        "gsd_devices": sum(sum((getattr(s, "gsd", None) or {}).values()) for s in stations),
        "pdm_known": any(getattr(s, "pdm_used", None) is not None for s in stations),
        "pdm_n": sum(1 for s in stations if getattr(s, "pdm_used", None)),
        "pc_n": len(getattr(netpro, "pc_stations", None) or []) if netpro else 0,
        "script_files": sum(getattr(p, "vbs_modules", 0) + getattr(p, "vbs_actions", 0) + getattr(p, "c_actions", 0)
                            for p in d.os_projects if not getattr(p, "is_library", False)) + int(mk.get("fct", 0)),
        "scripts_read": any(getattr(v, "scripts", None) for v in (getattr(o, "os_details", None) or {}).values()),
        "archive_files": len(getattr(d, "archives", None) or []),
        "archive_cfg": any(getattr(v, "archive", None) for v in (getattr(o, "os_details", None) or {}).values()),
        "time_sync_os": any((getattr(v, "time_sync", None) or {}).get("configured") for v in (getattr(o, "os_details", None) or {}).values()),
        "batch_files": int(mk.get("batch", 0)), "rc_files": int(mk.get("routecontrol", 0)),
        "loadprot_files": int(mk.get("loadprot", 0)), "loadprot_read": bool(getattr(o, "loadprot", None)),
        "hw_found": bool(d.cfg_exports or d.s7h_files or mk.get("homsave7")),
        # hwtree'de firmware yok, yalnız .s7h komşu dizesinden okunan modül sayısı (HwNode.fw_source)
        "fw_s7h_only": sum(1 for n in (getattr(o, "hw_tree", None) or []) if getattr(n, "fw_source", "") == "s7h komşu dize"),
        **_bus_facts(getattr(o, "hw_tree", None) or []),
    }


def _ph_nodes(phs) -> int:
    """Okunan Plant Hierarchy düğüm sayısı (analiz: {ad: özet dict}; envanter: [(etiket, rel, PlantHierarchy)])."""
    if not phs:
        return 0
    total = 0
    items = phs.values() if isinstance(phs, dict) else phs
    for v in items:
        if isinstance(v, tuple):
            v = v[-1]
        n = v.get("nodes") if isinstance(v, dict) else getattr(v, "nodes", None)
        total += n if isinstance(n, int) else len(n or ())
    return total


def _bus_facts(nodes) -> dict:
    """PROFIBUS / PROFINET olguları: hOmSave7 HW ağacı düğümlerinden (HwNode; yalnız sayım, adres / hız çıktıya yazılmaz)."""
    heads = [n for n in nodes if getattr(n, "role", "") == "head"]
    dp = [n for n in heads if getattr(n, "subsys", "") == "DP"]
    pn = [n for n in heads if getattr(n, "pn_io_system", None) is not None or getattr(n, "subsys", "") == "PN"]
    return {"tree_nodes": len(nodes), "dp_heads": len(dp),
            "dp_heads_sys": sum(1 for n in dp if n.dp_system is not None and getattr(n, "address_conf", "")),
            "dp_heads_baud": sum(1 for n in dp if getattr(n, "dp_baud", "")),
            "pn_heads": len(pn), "pn_heads_sys": sum(1 for n in pn if n.pn_io_system is not None)}


def _n(n: int, unit: str) -> str:
    return f"{fmt_num(n)} {unit}"


def coverage_table(o) -> list[CoverageRow]:
    """Backup kapsamı: 29 alt sistem (ilk 12 temel, sonrası `_forensic_rows`) x (beklenen konum, bulundu, okundu, eksik ve etkisi, dış girdi). Tek kaynak: `cov_facts`
    (+ `IMPACT` cümleleri, `backup_coverage` ile ortak). Analysis ve Inventory aynı satırları üretir (aynı olgulardan)."""
    f = cov_facts(o)
    rows: list[CoverageRow] = []

    def add(key, sub, exp, found, read, missing, ext, status, reason="", conf="high"):
        rows.append(CoverageRow(key, sub, exp, found, read, missing or "-", ext, status, reason if status != VAR else "", conf))

    # 1 STEP 7 projesi
    if f["projects"]:
        add("project", "STEP 7 projesi", "*.s7f / *.s7p (multiproject, proje klasörü)",
            f"Evet · {_n(f['mps'], 'multiproject')}, {_n(f['projects'], 'proje')}", "Evet", "-", "Hayır", VAR)
    else:
        add("project", "STEP 7 projesi", "*.s7f / *.s7p (multiproject, proje klasörü)", "Hayır", "Hayır", IMPACT["projects"],
            "Evet: retrieve edilmiş STEP 7 projesi", YOK, "A")
    # 2 HW Config
    hw_found = f["cfg"] or f["s7h"] or f["homsave"] or f["hw_read"]
    parts = [t for t in (f"{f['cfg']} .cfg export" if f["cfg"] else "", f"{f['s7h']} .s7h" if f["s7h"] else "",
                         "hOmSave7" if f["homsave"] else "") if t]
    if f["hw_read"] and not f["hw_unread"]:
        miss = "-" if f["cfg"] else ("HW Config export'u (.cfg) yok: modül / firmware backup içi taramadan okundu; "
                                     "F-I/O modülleri görünmeyebilir")
        add("hw", "HW Config", ".cfg export, hOmSave7/, hOmSave7/s7hstatx/*.s7h", "Evet · " + ", ".join(parts), "Evet", miss,
            "Hayır" if f["cfg"] else "Evet: HW Config export'u (.cfg)", VAR if f["cfg"] else KISMEN, "" if f["cfg"] else "A",
            "high" if f["cfg"] else "medium")
    elif f["hw_read"]:
        add("hw", "HW Config", ".cfg export, hOmSave7/, hOmSave7/s7hstatx/*.s7h", "Evet · " + ", ".join(parts),
            f"Kısmen · {f['hw_unread']} station'ın HW'si okunamadı",
            f"{f['hw_unread']} station'ın hardware'i çıkarılamadı: o station'lar için HW Config export'u gerekli",
            "Evet: HW Config export'u (.cfg)", KISMEN, "A", "medium")
    else:
        add("hw", "HW Config", ".cfg export, hOmSave7/, hOmSave7/s7hstatx/*.s7h", "Evet · " + ", ".join(parts) if hw_found else "Hayır",
            "Hayır", IMPACT["hw"], "Evet: HW Config export'u (.cfg)", YOK, "A" if not hw_found else "B")
    # 3 NetPro
    if f["netpro"]:
        add("netpro", "NetPro", "S7Netze/, bağlantı tabloları (CONN / VERBTAB)", f"Evet · {_n(f['s7netze'], 'dosya')}" if f["s7netze"] else "Evet",
            "Evet", "-", "Hayır", VAR)
    elif f["s7netze"]:
        add("netpro", "NetPro", "S7Netze/, bağlantı tabloları (CONN / VERBTAB)", f"Evet · {_n(f['s7netze'], 'dosya')}", "Hayır",
            "NetPro bağlantıları okunamadı: bağlantı ve PC station listesi NetPro'dan alınmalı", "Evet: NetPro bağlantı listesi", KISMEN, "B")
    else:
        add("netpro", "NetPro", "S7Netze/, bağlantı tabloları (CONN / VERBTAB)", "Hayır", "Hayır",
            "Bağlantı tabloları backup'ta yok: bağlantı ve PC station listesi çıkarılamaz", "Evet: NetPro bağlantı listesi", YOK, "A")
    # 4 Block klasörleri
    exp_b = "ombstx/offline/<ID>/SUBBLK.DBF + SUBBLK.DBT"
    if f["folders_full"] and f["folders_read"]:
        if f["no_dbt"]:
            add("blocks", "Block klasörleri", exp_b, f"Evet · {f['folders_full']} dolu / {f['folders'] - f['folders_full']} boş klasör",
                f"Kısmen · {f['no_dbt']} klasörde SUBBLK.DBT yok", f"{f['no_dbt']} klasörde SUBBLK.DBT yok: instance sayıları eksik",
                "Evet: eksik SUBBLK.DBT dosyaları", KISMEN, "C")
        else:
            add("blocks", "Block klasörleri", exp_b, f"Evet · {f['folders_full']} dolu / {f['folders'] - f['folders_full']} boş klasör",
                "Evet", "-", "Hayır", VAR)
    elif f["folders_full"]:
        add("blocks", "Block klasörleri", exp_b, f"Evet · {f['folders_full']} dolu klasör", "Hayır",
            "Block klasörleri okunamadı: " + IMPACT["blocks"], "Hayır", YOK, "B")
    else:
        add("blocks", "Block klasörleri", exp_b, "Hayır" if not f["folders"] else f"Evet · {f['folders']} klasör, hepsi boş", "Hayır",
            IMPACT["blocks"], "Evet: block klasörlerini içeren STEP 7 backup'ı", YOK, "A")
    # 5 Symbol
    exp_s = "YDBs/SYMLIST*.DBF veya .asc / .sdf export"
    if f["symbols"] and f["sym_read"]:
        add("symbol", "Symbol table", exp_s, f"Evet · {_n(f['symbols'], 'dosya')}", "Evet", "-", "Hayır", VAR)
    elif f["symbols"]:
        add("symbol", "Symbol table", exp_s, f"Evet · {_n(f['symbols'], 'dosya')}", "Hayır",
            "Symbol table okunamadı: " + IMPACT["symbol"], "Evet: symbol table export'u (.asc / .sdf)", KISMEN, "B")
    else:
        add("symbol", "Symbol table", exp_s, "Hayır", "Hayır", IMPACT["symbol"], "Evet: symbol table export'u (.asc / .sdf)", YOK, "A")
    # 6 CFC / SFC chart
    exp_c = "s7cfc/, ES_MAP, LOADREFS.LOG"
    if f["cfc_export"]:
        found_c = f"Evet · {_n(f['s7cfc'], 'dosya')} + CFC export" if f["s7cfc"] else "Evet · CFC export (Global/*_PS.csv, *_B.csv)"
        add("chart", "CFC / SFC chart", exp_c, found_c, "Kısmen · CFC export",
            "Chart, block, I/O ve interconnection sayıları CFC export'tan okundu; chart içeriği (bağlantı hedefleri, parametre "
            "değerleri) okunmaz", "Hayır", KISMEN, "C")
    elif f["s7cfc"] and f["charts"]:
        add("chart", "CFC / SFC chart", exp_c, f"Evet · {_n(f['s7cfc'], 'dosya')}", "Kısmen · yalnız chart sayısı",
            "Chart içeriği (bağlantılar, parametreler) okunmaz: yalnız chart sayısı ve SFC instance sayısı var", "Hayır", KISMEN, "C")
    elif f["s7cfc"]:
        add("chart", "CFC / SFC chart", exp_c, f"Evet · {_n(f['s7cfc'], 'dosya')}", "Hayır",
            "Chart dosyaları var ama chart sayımı okunamadı", "Hayır", KISMEN, "B")
    else:
        add("chart", "CFC / SFC chart", exp_c, "Hayır", "Hayır",
            "CFC chart dosyaları backup'ta yok: chart sayıları okunamaz; SFC yalnız block instance'larından sayılır", "Hayır", YOK, "A", "medium")
    # 7 Plant Hierarchy
    exp_p = "AMObjs/AMDBase.db"
    if f["ph_tree"]:
        add("plant", "Plant Hierarchy", exp_p, "Evet", "Evet", "-", "Hayır", VAR, "", "medium")
    elif f["ph_unread"]:
        add("plant", "Plant Hierarchy", exp_p, "Evet", "Hayır", "PH ağacı okunamadı (şema farklı): hiyerarşi okunamadı",
            "Evet: Plant Hierarchy hiyerarşi export'u", KISMEN, "B", "medium")
    elif f["ph_libs"]:
        add("plant", "Plant Hierarchy", exp_p, "Evet · yalnız library projesinde", "Hayır",
            "AS projesinde Plant Hierarchy veritabanı yok: hiyerarşi okunamadı", "Hayır", KISMEN, "A", "medium")
    else:
        add("plant", "Plant Hierarchy", exp_p, "Hayır", "Hayır", "Plant Hierarchy veritabanı (AMDBase.db) backup'ta yok: hiyerarşi okunamadı",
            "Hayır", YOK, "A", "medium")
    # 8 OS (WinCC)
    exp_o = "<OS adı>/wincproj/<OS proje>/*.mcp, GraCS/, ScriptLib/, ScriptAct/"
    if f["os_n"] and f["os_read"]:
        add("os", "OS (WinCC)", exp_o, f"Evet · {_n(f['os_n'], 'OS projesi')}, {_n(f['pdl'], 'picture')}", "Evet", "-", "Hayır", VAR)
    elif f["os_n"]:
        add("os", "OS (WinCC)", exp_o, f"Evet · {_n(f['os_n'], 'OS projesi')}", "Hayır", "OS projeleri okunamadı: " + IMPACT["os"],
            "Hayır", KISMEN, "B")
    else:
        add("os", "OS (WinCC)", exp_o, "Hayır", "Hayır", IMPACT["os"], "Evet: OS (wincproj) klasörleri", YOK, "A")
    # 9 OS .mdf
    exp_m = "<OS>/<OS proje>.mdf, Alg.mdf, Tlg.mdf; Configuration Studio export"
    if f["mdf"] and f["mdf_read"]:
        add("mdf", "OS .mdf", exp_m, f"Evet · {_n(f['mdf'], '.mdf')}", "Evet", "-", "Hayır", VAR)
    elif f["mdf"]:
        add("mdf", "OS .mdf", exp_m, f"Evet · {_n(f['mdf'], '.mdf')}", "Hayır",
            ".mdf tabloları okunamadı: tag / alarm sayıları export'tan alınmalı", "Evet: Configuration Studio export'u (tag / alarm)", KISMEN, "B")
    elif f["wincc_exports"]:
        add("mdf", "OS .mdf", exp_m, f"Evet · {_n(f['wincc_exports'], 'Configuration Studio export')} (.mdf yok)", "Evet", "-", "Hayır", VAR, "", "medium")
    else:
        add("mdf", "OS .mdf", exp_m, "Hayır", "Hayır", IMPACT["mdf"] + "; tag / alarm / connection sayıları okunamaz",
            "Evet: Configuration Studio export'u (tag / alarm)", YOK, "D")
    # 10 Process Historian
    exp_h = "NetPro'daki PH PC station (Process Historian uygulaması)"
    if f["ph_pcs"]:
        add("ph", "Process Historian", exp_h, f"Evet · PH PC station: {', '.join(f['ph_pcs'][:3])}", "Kısmen · yalnız PC station rolü",
            "PH sürümü ve update seviyesi backup'ta yok: desteklenen yol sürüme bağlı", "Evet: PH PC'sinin Installed Software listesi", KISMEN, "F")
    else:
        ev = NegativeEvidence("process_historian").observe("pc_station", False if f["netpro"] else None)
        add("ph", "Process Historian", exp_h, "Hayır", "Hayır",
            f"Process Historian {ev.text()}: PH / Information Server kullanımı ve sürümü bilinmiyor", "Evet: müşteriden PH / IS bilgisi",
            VERI_YOK, "F", "medium")
    # 11 Lisans / Installed Software
    exp_l = "Installed Software export (.csv), ALM 'License keys' export (.csv), PCS 7 License Information"
    got = [t for t, ok in (("Installed Software", f["sw"]), ("ALM license keys", f["alm"]), ("PO sayıları", f["po"] or f["has_manual_lic"])) if ok]
    lack = [t for t, ok in (("Installed Software", f["sw"]), ("ALM license keys", f["alm"]), ("PO sayıları", f["po"] or f["has_manual_lic"])) if not ok]
    if not lack:
        add("license", "Lisans / Installed Software", exp_l, "Evet · " + ", ".join(got), "Evet", "-", "Hayır", VAR)
    else:
        add("license", "Lisans / Installed Software", exp_l, ("Kısmen · " + ", ".join(got)) if got else "Hayır",
            "Kısmen · " + ", ".join(got) if got else "Hayır",
            "Eksik: " + ", ".join(lack) + ". Kurulu yazılım sürümleri ve mevcut lisanslar backup'tan okunamaz",
            "Evet: " + ", ".join(lack), KISMEN if got else VERI_YOK, "G" if "Installed Software" in lack else "H")
    # 12 Diagnostics
    exp_d = "DIAGNOSTICS/ (SQL ERRORLOG, WinCC diagnose, event log)"
    if f["diag_files"] and f["diag_read"]:
        add("diag", "Diagnostics", exp_d, f"Evet · {_n(f['diag_files'], 'dosya')}", "Evet", "-", "Hayır", VAR)
    elif f["diag_files"]:
        add("diag", "Diagnostics", exp_d, f"Evet · {_n(f['diag_files'], 'dosya')}", "Hayır",
            "Diagnostics dosyaları bu çıktıda okunmadı (analiz modunda okunur)", "Hayır", KISMEN, "B")
    else:
        add("diag", "Diagnostics", exp_d, "Hayır", "Hayır",
            "Server arızası analizi yapılamaz (normal proje backup'ında bulunmaz; yalnız arıza incelemesinde gerekir)",
            "Hayır (yalnız server arızasında: ERRORLOG / event log)", YOK, "D")
    rows += _forensic_rows(f)
    _decorate(rows, o, f)
    return rows


def _forensic_rows(f: dict) -> list[CoverageRow]:
    """PK-1: ek alt sistemler (0G / 0I / 0L / 0M / 0O / 0P / 0Q / 0V / 0Z / 0AA / 0AD / 0AK / 0AL / 0J / 0K / time sync / compile log).
    Kural: Okundu 'Evet' yalnız Bulundu 'Evet' iken (rapor ↔ envanter aynı Bulundu); okunmayan ayrıntı 'Eksik ve etkisi'nde yazılır."""
    rows: list[CoverageRow] = []

    def add(key, sub, exp, found, read, missing, ext, status, reason="", conf="high"):
        rows.append(CoverageRow(key, sub, exp, found, read, missing or "-", ext, status, reason if status != VAR else "", conf))

    def yes(n, unit):
        return f"Evet · {_n(n, unit)}" if n else "Hayır"

    hw = f["hw_found"]
    hw_txt = "Evet · HW Config verisi içinde" if hw else "Hayır"
    # S7 source
    exp = "s7asrcom/, *.awl, *.scl"
    if f["src_files"]:
        add("source", "S7 source dosyaları", exp, yes(f["src_files"], "dosya"), "Hayır",
            "Source içeriği okunmaz, block ↔ source eşlemesi yapılmadı: custom block'un recompile edilebilirliği source'tan doğrulanamaz",
            "Hayır", KISMEN, "B")
    else:
        add("source", "S7 source dosyaları", exp, "Hayır", "Hayır",
            "Custom block source'u backup'ta yok: recompile edilebilirlik kontrol edilemez", "Evet: custom block source'ları (AWL / SCL)", YOK, "A")
    # SFC
    exp = "s7cfc/ (SFC chart'ları), SFC system block'ları (FB300 instance), OS'te SfcRtBase / ChartLst"
    read = "Kısmen · SFC instance'ları block klasöründen sayıldı" if f["sfc_blocks"] else "Hayır"
    if f["s7cfc"]:
        add("sfc", "SFC", exp, yes(f["s7cfc"], "dosya"), read if f["sfc_blocks"] else "Hayır",
            "SFC chart içeriği (step / transition) okunmaz: yalnız chart ve instance sayısı var", "Hayır", KISMEN, "C")
    elif f["sfc_blocks"]:
        add("sfc", "SFC", exp, "Hayır", read, "SFC chart dosyaları backup'ta yok: SFC yalnız block klasöründeki system block'lardan görüldü",
            "Hayır", KISMEN, "A")
    else:
        add("sfc", "SFC", exp, "Hayır", "Hayır",
            "SFC izi bulunamadı: SFC kullanılmadığı anlamına gelmez, chart dosyaları ve system block'lar backup'ta görünmüyor",
            "Hayır", YOK, "A", "medium")
    # PROFIBUS / PROFINET (HW Config verisi içinde; adres / baud / topoloji okunmaz)
    ext_cfg = "Evet: HW Config export'u (.cfg)" if not f["cfg"] else "Hayır"
    mod_read = "Kısmen · yalnız slave / cihaz modülleri" if f["hw_read"] else "Hayır"
    for key, sub, exp, miss in (
            ("profibus", "PROFIBUS DP", "HW Config: DP master system, slave modülleri (hOmSave7/, S7Netze/, .cfg export)",
             "DP slave head ↔ master system ataması ve PROFIBUS baud hızı okunamadı: PROFIBUS topolojisi HW Config'ten alınmalı"),
            ("profinet", "PROFINET IO", "HW Config: PN IO system, PN cihazları (hOmSave7/, .cfg export)",
             "PN IO system ve PN device number okunamadı: PROFINET yapısı HW Config / NetPro'dan alınmalı")):
        if not hw:
            add(key, sub, exp, "Hayır", "Hayır", "HW Config verisi backup'ta yok: " + miss.split(": ")[0],
                "Evet: HW Config export'u (.cfg)", YOK, "A")
        elif key == "profibus":
            if not f["s7netze"]:
                add(key, sub, exp, hw_txt, mod_read,
                    "S7Netze/ backup'ta yok: DP master system ataması ve baud hızı okunamaz; DP adresi çıktıya alınmaz (karar)",
                    ext_cfg, KISMEN, "A", "medium")
            elif f["dp_heads"] and f["dp_heads_sys"]:
                baud = (f"baud hızı {f['dp_heads_baud']} head için okundu" if f["dp_heads_baud"] else "baud hızı okunamadı")
                add(key, sub, exp, hw_txt, f"Kısmen · {f['dp_heads_sys']} / {f['dp_heads']} DP slave head: master system ataması; {baud}",
                    "DP adresi çıktıya alınmaz (karar); master system ve baud hızı hOmSave7 / S7Netze'den okundu, .cfg ile doğrulanmadı: "
                    "kesin topoloji için HW Config export'u gerekli", ext_cfg, KISMEN, "C", "low")
            elif f["dp_heads"]:
                add(key, sub, exp, hw_txt, mod_read,
                    f"S7Netze/ var ama {f['dp_heads']} DP slave head'inin hiçbiri S7Netze kaydına bağlanamadı: master system ataması "
                    "ve baud hızı okunamadı; DP adresi çıktıya alınmaz (karar)", ext_cfg, KISMEN, "B", "medium")
            elif f["tree_nodes"]:
                add(key, sub, exp, hw_txt, mod_read,
                    "HW ağacında DP slave head'i tespit edilmedi: PROFIBUS slave'i olup olmadığı HW Config'ten kontrol edilmesi gerekir",
                    ext_cfg, KISMEN, "A", "medium")
            else:
                add(key, sub, exp, hw_txt, mod_read, miss + "; DP adresi çıktıya alınmaz (karar)", ext_cfg, KISMEN, "B", "medium")
        else:
            if f["pn_heads"] and f["pn_heads_sys"]:
                add(key, sub, exp, hw_txt, f"Kısmen · {f['pn_heads_sys']} / {f['pn_heads']} PN cihazı: IO system no okundu",
                    "PN device number düşük güvenle okundu, IO system kodu doğrulanmadı, port / topoloji okunmadı: "
                    "doğrulama için HW Config export'u (.cfg) gerekli", ext_cfg, KISMEN, "C", "low")
            elif f["pn_heads"]:
                add(key, sub, exp, hw_txt, mod_read, f"{f['pn_heads']} PN cihazı görüldü ama IO system no okunamadı: " + miss.split(": ")[1],
                    ext_cfg, KISMEN, "B", "medium")
            elif f["tree_nodes"]:
                add(key, sub, exp, hw_txt, mod_read,
                    "HW ağacında PN IO system nesnesi tespit edilmedi: PROFINET cihazı olup olmadığı HW Config'ten kontrol edilmesi gerekir",
                    ext_cfg, KISMEN, "A", "medium")
            else:
                add(key, sub, exp, hw_txt, mod_read, miss, ext_cfg, KISMEN, "B", "medium")
    # GSD / GSDML
    exp = "*.gsd / *.gse / *.gsg (HW Config'te kullanılan cihaz tanım dosyaları)"
    dev = f["gsd_devices"]
    if f["gsd_files"]:
        add("gsd", "GSD dosyaları", exp, yes(f["gsd_files"], "dosya"),
            f"Kısmen · {_n(dev, 'GSD cihaz tipi')} HW Config'ten" if dev else "Hayır",
            "GSD dosya içeriği okunmaz: cihaz ↔ üretici uyumu hedef sürümde doğrulanamaz", "Evet: cihaz üreticisinden güncel GSD", KISMEN, "B")
    else:
        add("gsd", "GSD dosyaları", exp, "Hayır", f"Kısmen · {_n(dev, 'GSD cihaz tipi')} HW Config'ten" if dev else "Hayır",
            "GSD dosyaları backup'ta yok (kurulu GSD klasöründe durur): cihaz ↔ üretici uyumu doğrulanamaz",
            "Evet: GSD dosyaları (üretici / kurulu PC)" if dev else "Hayır", KISMEN if dev else YOK, "D")
    exp = "GSDML-*.xml (PROFINET cihaz tanımı)"
    if f["gsdml_files"]:
        add("gsdml", "GSDML dosyaları", exp, yes(f["gsdml_files"], "dosya"), "Hayır",
            "GSDML içeriği okunmaz: PROFINET cihaz tanımları doğrulanamaz", "Hayır", KISMEN, "B")
    else:
        add("gsdml", "GSDML dosyaları", exp, "Hayır", "Hayır",
            "GSDML dosyaları backup'ta yok (kurulu GSD klasöründe durur): PROFINET cihaz tanımı doğrulanamaz",
            "Evet: GSDML dosyaları (3. parti PROFINET cihaz varsa üretici)", YOK, "D")
    # PDM
    exp = "HW Config export'unda PDM_PARAM (.cfg)"
    if f["cfg"]:
        add("pdm", "PDM", exp, yes(f["cfg"], ".cfg export"),
            f"Evet · {_n(f['pdm_n'], 'station')}'da PDM ile parametrelenmiş cihaz" if f["pdm_known"] and f["pdm_n"] else
            (f"Evet · PDM {NegativeEvidence('pdm').observe('hw_export', False).text()}" if f["pdm_known"] else "Hayır"),
            "Kurulu PDM sürümü ve EDD library'leri backup'ta yok: hedef sürümle uyumu başka yoldan görülür",
            "Evet: Installed Software (PDM sürümü)", KISMEN, "G")
    else:
        add("pdm", "PDM", exp, "Hayır", "Hayır", "PDM incelenmedi: HW Config export'u (.cfg) backup'ta yok, PDM_PARAM okunamaz",
            "Evet: HW Config export'u (.cfg)", YOK, "A")
    # Script'ler
    exp = "<OS>/ScriptLib/*.bmo, ScriptAct/*.bac, <PC>/PAS/*.pas, *.fct"
    if f["os_n"] and f["script_files"]:
        add("scripts", "Script'ler (C / VBS)", exp, yes(f["script_files"], "dosya"),
            "Kısmen · dosya sayısı ve standart / custom ayrımı" if f["scripts_read"] else "Hayır",
            "Script içeriği okunmaz; PDL'e gömülü script ve C function ayrımı sınırlı", "Hayır", KISMEN, "C")
    elif f["os_n"]:
        add("scripts", "Script'ler (C / VBS)", exp, "Hayır", "Hayır",
            "Script dosyası tespit edilmedi: bu script olmadığı anlamına gelmez (wincproj kopyası eksik olabilir)",
            "Evet: OS PC'lerinden wincproj kopyası", YOK, "A")
    else:
        add("scripts", "Script'ler (C / VBS)", exp, "Hayır", "Hayır", "OS projesi yok: script analizi yapılamaz",
            "Evet: OS (wincproj) klasörleri", YOK, "A")
    # PC station (uygulamalar)
    exp = "NetPro (S7Netze/) ve hOmSave7 PC station kayıtları: WinCC Appl., Process Historian"
    pc_found = f["s7netze"] or f["homsave"]
    if pc_found and f["netpro"]:
        add("pc_station", "PC station'lar", exp, "Evet · NetPro / hOmSave7", f"Evet · {_n(f['pc_n'], 'PC station')}" if f["pc_n"] else
            "Evet · PC station kaydı yok", "BATCH / Route Control / Web / Information Server uygulama kodları ayrıştırılmadı",
            "Hayır", KISMEN, "B", "medium")
    elif pc_found:
        add("pc_station", "PC station'lar", exp, "Evet · NetPro / hOmSave7", "Hayır",
            "PC station kayıtları okunamadı: ES / OS / PH PC listesi NetPro'dan alınmalı", "Evet: NetPro PC station listesi", KISMEN, "B")
    else:
        add("pc_station", "PC station'lar", exp, "Hayır", "Hayır", "NetPro / hOmSave7 backup'ta yok: PC station listesi çıkarılamaz",
            "Evet: NetPro PC station listesi", YOK, "A")
    # Runtime arşiv + ArchiveManager
    exp = "Archive segment dosyaları (WinCC / Process Historian runtime)"
    if f["archive_files"]:
        add("runtime_archive", "Runtime arşiv verisi", exp, yes(f["archive_files"], "segment dosyası"), "Hayır",
            "Arşiv içeriği okunmaz; arşivlerin yeni sürüme taşınıp taşınmayacağı kararı gerekli", "Evet: arşiv taşıma kararı (müşteri)",
            KISMEN, "D")
    else:
        add("runtime_archive", "Runtime arşiv verisi", exp, "Hayır", "Hayır",
            "Runtime arşiv proje backup'ında bulunmaz (beklenen durum): arşivlerin taşınıp taşınmayacağı müşteriden alınmalı",
            "Evet: arşiv taşıma kararı (müşteri)", YOK, "D")
    exp = "<OS>.mdf (Tag Logging), PDE#ARCHIVES / Configuration Studio export"
    if f["archive_cfg"] and (f["mdf"] or f["os_n"]):
        add("archive_cfg", "ArchiveManager / Tag Logging konfigürasyonu", exp,
            yes(f["mdf"], ".mdf") if f["mdf"] else "Evet · OS proje dosyalarında", "Evet", "-", "Hayır", VAR)
    elif f["mdf"] or f["os_n"]:
        add("archive_cfg", "ArchiveManager / Tag Logging konfigürasyonu", exp,
            yes(f["mdf"], ".mdf") if f["mdf"] else "Evet · OS proje dosyalarında", "Hayır",
            "Arşiv konfigürasyonu okunamadı: archive tag sayısı ve archive konfigürasyonu export'tan alınmalı",
            "Evet: Configuration Studio export'u", KISMEN, "B")
    else:
        add("archive_cfg", "ArchiveManager / Tag Logging konfigürasyonu", exp, "Hayır", "Hayır",
            "OS projesi / .mdf yok: arşiv konfigürasyonu çıkarılamaz", "Evet: OS (wincproj) klasörleri", YOK, "A")
    # BATCH / Route Control
    for key, sub, exp, n, ext in (
            ("batch", "BATCH", "*.sbb / *.sbx / BatchPrj/batch.ini (SIMATIC BATCH proje dosyaları, çoğunlukla ayrı backup)", f["batch_files"],
             "Evet: BATCH kullanımı (var / yok) ve ayrı BATCH backup'ı"),
            ("route_control", "Route Control", "Route Control proje klasörü (ayrı backup)", f["rc_files"],
             "Evet: Route Control kullanımı (var / yok) ve ayrı backup")):
        if n:
            add(key, sub, exp, yes(n, "dosya"), "Hayır",
                (f"{sub} izi bulundu ({sub} projesi içeriği okunmadı): " if key == "batch" else f"{sub} dosya içeriği okunmaz: kullanım var, ")
                + "upgrade yolu ürün bazında ayrıca değerlendirilmeli",
                "Hayır", KISMEN, "B", "medium")
        else:
            # çoklu negatif kanıt (negative.NegativeEvidence): yalnız gerçekten bakılan kaynaklar 'okundu' sayılır. Bu araçta BATCH / RC için
            # PC station uygulama kodu, proje nesnesi ve block ayrıştırıcısı yok (okunmadı); dosya işareti (*.sbb / *.sbx / klasör) discovery'den.
            ev = NegativeEvidence(key).observe("project_data", False if f["projects"] else None)
            add(key, sub, exp, "Hayır", "Hayır",
                f"{sub} {ev.text()}" + ("" if "anlamına gelmez" in ev.text() else "; kullanılmadığı anlamına gelmez")
                + "; proje çoğunlukla ayrı backup'tadır", ext, YOK, "D", "medium")
    # Master data library
    exp = "*.s7l (master data library projesi)"
    if f["libs"] and f["folders_read"]:
        add("master_data", "Master data library", exp, yes(f["libs"], "library projesi"), "Evet", "-", "Hayır", VAR)
    elif f["libs"]:
        add("master_data", "Master data library", exp, yes(f["libs"], "library projesi"), "Hayır",
            "Library block klasörleri okunamadı: master data karşılaştırması yapılamadı", "Hayır", KISMEN, "B")
    else:
        add("master_data", "Master data library", exp, "Hayır", "Hayır",
            "Master data library backup'ta yok: OB_DIAG / OR_M_16 / OR_M_32 kontrolü yalnız AS block klasörlerinde yapıldı",
            "Evet: master data library (.s7l)", YOK, "A")
    # CPU parametreleri
    exp = "HW Config CPU properties (hOmSave7/, .cfg export)"
    miss = "Local data boyutu, saat modu, OB1 PIP ve OB85 ayarları okunmadı: CPU properties HW Config'ten alınmalı"
    if hw:
        add("cpu_param", "CPU parametreleri", exp, hw_txt, "Hayır", miss, "Evet: HW Config CPU properties (offline proje veya export)",
            KISMEN, "K")
    else:
        add("cpu_param", "CPU parametreleri", exp, "Hayır", "Hayır", miss, "Evet: HW Config CPU properties (offline proje veya export)", YOK, "A")
    # Time synchronization
    exp = "NetPro time-of-day modu (S7Netze/), WinCC TimeSync (OS .mdf)"
    if f["time_sync_os"]:
        add("time_sync", "Time synchronization", exp, "Evet · OS TimeSync tabloları", "Kısmen · yalnız OS tarafı",
            "NetPro time-of-day modu ve time master AS / PC tarafında okunmadı", "Evet: NetPro time-of-day ayarı", KISMEN, "C")
    else:
        add("time_sync", "Time synchronization", exp, yes(f["s7netze"], "NetPro dosyası") if f["s7netze"] else "Hayır", "Hayır",
            "Time synchronization ayarı okunmadı: saat kaynağı ve time-of-day modu NetPro / WinCC'den alınmalı",
            "Evet: NetPro time-of-day ayarı", KISMEN if f["s7netze"] else YOK, "B" if f["s7netze"] else "D")
    # ES compile / load log
    exp = "LOADPROT.LOG (ES yükleme protokolü); online CPU"
    if f["loadprot_files"] and f["loadprot_read"]:
        add("compile_log", "ES compile / download log'u", exp, yes(f["loadprot_files"], "dosya"), "Evet",
            "Backup online CPU'yu göstermez: AS'teki program ile ES karşılaştırması sahada yapılır", "Evet: online AS (son download)", KISMEN, "E")
    elif f["loadprot_files"]:
        add("compile_log", "ES compile / download log'u", exp, yes(f["loadprot_files"], "dosya"), "Hayır",
            "Yükleme protokolü okunmadı: son compile / download zamanı çıkarılamadı", "Evet: online AS (son download)", KISMEN, "B")
    else:
        add("compile_log", "ES compile / download log'u", exp, "Hayır", "Hayır",
            "Son compile / download zaman damgaları backup'ta yok: ES ile AS'deki program aynı mı görülemez",
            "Evet: online AS ve ES compile log'u", YOK, "E")
    return rows


# alt sistem anahtarı -> (okuma yöntemi, discovery işareti / örnek yol kaynağı)
_METHODS = {
    "project": "discovery: *.s7f / *.s7p", "hw": "hwtree (hOmSave7) / .cfg export / .s7h taraması", "netpro": "netpro (S7Netze)",
    "blocks": "subblk (SUBBLK.DBF + DBT)", "symbol": "symbols (SYMLIST.DBF / .asc)", "chart": "ES_MAP / LOADREFS sayımı",
    "plant": "plant_hierarchy (AMDBase.db)", "os": "discovery + os_detail", "mdf": "wincc_mdf / Configuration Studio export",
    "ph": "netpro PC station uygulamaları", "license": "installed_sw / alm_keys / manuel giriş", "diag": "parsers/diag",
    "source": "discovery işareti (içerik okunmaz)", "sfc": "block features + s7cfc işareti", "profibus": "hwtree (modül düzeyi)",
    "profinet": "hwtree (modül düzeyi)", "gsd": "discovery işareti + HW Config GSD cihazları", "gsdml": "discovery işareti (içerik okunmaz)",
    "pdm": ".cfg PDM_PARAM", "scripts": "os_detail scripts", "pc_station": "netpro / hOmSave7 ccs7pcxx",
    "runtime_archive": "discovery arşiv uzantıları", "archive_cfg": "os_detail archive / wincc_mdf", "batch": "discovery işareti (içerik okunmaz)",
    "route_control": "discovery işareti (içerik okunmaz)", "master_data": "discovery .s7l + block klasörü okuma",
    "cpu_param": "okunmadı (CPU properties eşlenmedi)", "time_sync": "os_detail time_sync", "compile_log": "loadrefs (LOADPROT.LOG)",
}
_EXAMPLE_MARKERS = {"source": ("s7asrcom", "awl", "scl"), "sfc": ("s7cfc",), "gsd": ("gsd",), "gsdml": ("gsdml",), "scripts": ("fct",),
                    "runtime_archive": (), "batch": ("batch",), "route_control": ("routecontrol",), "chart": ("s7cfc",),
                    "mdf": ("mdf",), "os": ("pdl",), "netpro": ("s7netze",), "hw": ("homsave7",), "compile_log": ("loadprot",),
                    "time_sync": ("s7netze",), "pc_station": ("s7netze", "homsave7"), "symbol": ("ydbs",)}


def _decorate(rows: list[CoverageRow], o, f: dict) -> None:
    """Dahili alanlar: okuma yöntemi, maskeli örnek yollar (discovery.marker_examples) ve girdi türü (.cfg / export = export)."""
    ex = getattr(o.discovery, "marker_examples", None) or {}
    for r in rows:
        r.method = r.method or _METHODS.get(r.key, "")
        paths: list[str] = []
        for m in _EXAMPLE_MARKERS.get(r.key, ()):
            paths += [p for p in ex.get(m, ()) if p not in paths]
        r.found_path = tuple(paths[:3])
        if not r.input_kind:
            r.input_kind = input_kind_of(r)
    for r in rows:      # export ile okunan alt sistemler
        if r.key == "hw" and f["cfg"] and r.status == VAR:
            r.input_kind = "export"
        if r.key == "mdf" and f["wincc_exports"] and not f["mdf"]:
            r.input_kind = "export"


def coverage_user_rows(o) -> list[list[str]]:
    """Kullanıcı çıktısı (rapor / Excel / envanter): COVERAGE_COLUMNS sırasıyla satırlar, güven etiketi / sınıf harfi yok."""
    return [r.user_row() for r in coverage_table(o)]


def coverage_json(o) -> list[dict]:
    """Dahili makine çıktısı: satır + neden sınıfı (A–J) + güven (high / medium / low)."""
    return [r.internal() for r in coverage_table(o)]


FORENSIC_SCHEMA = 1
MIN_FORENSIC_SUBSYSTEMS = 24

# Coverage / tamlık eşikleri (tek kaynak; report.conf_label ile aynı: 100 / 75 / 40)
CONF_THRESHOLDS = ((75.0, "most"), (40.0, "partial"))


def confidence_level(pct: float, all_ok: bool = False) -> str:
    """full (hepsi tamam) / most (>=75) / partial (>=40) / low."""
    if all_ok or pct >= 100:
        return "full"
    for lim, lv in CONF_THRESHOLDS:
        if pct >= lim:
            return lv
    return "low"


def coverage_pct(o) -> dict:
    """DAHİLİ coverage %: kapsam tablosunda 'Okundu = Evet' satır oranı (report.backup_confidence ile aynı hesap)."""
    rows = coverage_table(o)
    ok = [r for r in rows if str(r.read).strip().startswith("Evet")]
    pct = round(100.0 * len(ok) / len(rows), 1) if rows else 0.0
    return {"pct": pct, "read": len(ok), "total": len(rows),
            "level": confidence_level(pct, bool(rows) and len(ok) == len(rows)),
            "unread": [r.subsystem for r in rows if r not in ok]}


def forensic_coverage(o) -> dict:
    """`forensic_coverage.json` (DAHİLİ, makine okunur; kullanıcı raporuna / rapor.json'a girmez): alt sistem satırları
    (Bulundu / Okundu / Eksik / Dış girdi + neden sınıfı + girdi türü + maskeli örnek yol + okuma yöntemi), girdi türleri ve
    neden sınıfı sayımı (kapsam satırları + unknown.log + NotChecked). Müşteri adı / mutlak yol içermez."""
    rows = coverage_json(o)
    try:
        from .quality import reason_class_counts
        rc = reason_class_counts(o, rows)
    except Exception:  # noqa: BLE001 - sayım kapsam JSON'unu engellemez
        rc = {}
    kinds: dict[str, int] = {}
    for r in rows:
        kinds[r["input_kind"]] = kinds.get(r["input_kind"], 0) + 1
    return {"schema_version": FORENSIC_SCHEMA, "subsystem_count": len(rows),
            "backup_input_kinds": o.discovery.input_kinds(), "backup_kinds": o.discovery.input_kinds(),
            "backup_kind_labels": list(BACKUP_KINDS), "row_input_kinds": kinds,
            "reason_classes": dict(REASON_CLASSES), "reason_counts": rc,
            "evidence_classes": dict(EVIDENCE_CLASSES), "confidence_levels": list(CONFIDENCE_LEVELS),
            "risk_levels": list(RISK_LEVELS), "rows": rows, "online_required": online_required_rows(o)}


def online_required_rows(o) -> list[dict]:
    """DAHİLİ (79 / 78): backup tek başına offline projenin PLC'deki programa eşitliğini / parametrelerin AS'ten geri okunduğunu
    kanıtlamaz: NOT VERIFIED, MISSING_REASON E. `evidence`: yalnız mevcut parser'ların zaten çıkardığı zaman damgaları (yoksa boş)."""
    ev: list[dict] = []
    for i, v in enumerate((getattr(o, "loadprot", None) or {}).values(), 1):
        if isinstance(v, dict) and (v.get("first") or v.get("last")):
            ev.append({"kind": "es_load_log", "n": i, "first": str(v.get("first") or ""), "last": str(v.get("last") or "")})
    for i, st in enumerate(getattr(o, "chart_store", None) or [], 1):
        ts = getattr(st, "timestamp", "")
        if ts:
            ev.append({"kind": "chart_store_timestamp", "n": i, "value": str(ts)})
    why = {"offline_online_equality": "backup tek başına offline projenin PLC'deki programa eşit olduğunu kanıtlamaz",
           "readback": "backup tek başına parametrelerin AS'ten geri okunduğunu kanıtlamaz"}
    return [{"id": k, "status": "NOT VERIFIED", "reason_class": "E", "missing_reason": "E",
             "reason": "REQUIRES ONLINE PLC", "detail": w, "evidence": ev if k == "offline_online_equality" else []}
            for k, w in why.items()]


# 0AS: backup tür etiket kümesi (DAHİLİ; `discovery.input_kinds`): proje / multiproject / OS-only / library / diagnostics / PC imajı
# (+ export_only: yalnız export dosyaları). Kullanıcı çıktısında yok.
#
# Sözleşme (matris, P-B <-> P-C): P-C `discovery.input_kinds` yalnız aşağıdaki adları üretir. İlk 7 = mevcut, son 6 = yeni:
#   os_server_copy (OS server kopyası), runtime_archive (çalışma zamanı arşivi), batch (BATCH), route_control (RC),
#   master_data_library (master data library), ph_backup (Process Historian backup biçimi).
BACKUP_KINDS = ("project", "multiproject", "os_only", "library", "diagnostics", "pc_image", "export_only",
                "os_server_copy", "runtime_archive", "batch", "route_control", "master_data_library", "ph_backup")
BACKUP_MAP_SCHEMA = 1
_UNKNOWN_FILES_MAX = 200


def backup_map(o) -> dict:
    """`backup_map.json` (DAHİLİ, makine okunur; kullanıcı raporuna girmez): backup'ta ne var haritası. Bölümler: backup_kinds,
    projects, scripts, graphics, archive_configuration, batch_rc, unknown_files. Yollar `inventory.mask_path` ile maskeli
    (son 3 seviye, proje / müşteri adı yok); kaynak etiketi (root) ve OS proje adları yazılmaz. `o`: Analysis veya Inventory."""
    d = o.discovery
    try:
        from .inventory import mask_path as mask
    except Exception:  # noqa: BLE001 - maskeleme yoksa yol yazılmaz (ham yol sızmaz)
        def mask(rel: str) -> str:
            return "<yol>"
    mk = dict(d.markers or {})
    ex = {k: list(v) for k, v in (d.marker_examples or {}).items()}
    standalone = d.standalone_projects()
    real_os = [p for p in d.os_projects if not p.is_library]
    scripts = {"vbs_modules": sum(p.vbs_modules for p in real_os), "vbs_actions": sum(p.vbs_actions for p in real_os),
               "c_actions": sum(p.c_actions for p in real_os),
               "per_os_project": [{"vbs_modules": p.vbs_modules, "vbs_actions": p.vbs_actions, "c_actions": p.c_actions}
                                  for p in real_os]}
    graphics = {"pdl_files": mk.get("pdl", 0), "custom_pictures": sum(p.custom_pictures for p in real_os),
                "faceplates_and_templates": sum(p.faceplates_and_templates for p in real_os),
                "gracs_folders": mk.get("gracs", 0), "examples": ex.get("pdl", [])}
    per_os = []
    for p in (getattr(o, "os_projects", None) or []):
        a = getattr(p, "archives", None) or {}
        if getattr(getattr(p, "info", None), "is_library", False):
            continue
        per_os.append({"segments": len(a.get("segments", [])), "alg_tlg": len(a.get("alg_tlg", [])),
                       "archive_manager": len(a.get("archive_manager", [])),
                       "main_mdf": bool(a.get("main_mdf")), "main_ldf": bool(a.get("main_ldf"))})
    arch = {"mdf_files": mk.get("mdf", 0), "ldf_files": mk.get("ldf", 0), "pck_files": mk.get("pck", 0),
            "container_archives": len(d.archives or []), "per_os_project": per_os,
            "examples": ex.get("mdf", []),
            "note": "runtime arşiv verisi backup'ta beklenmez; yalnız konfigürasyon / segment izi sayılır"}
    batch_rc = {"batch_files": mk.get("batch", 0), "routecontrol_files": mk.get("routecontrol", 0),
                "examples": {"batch": ex.get("batch", []), "routecontrol": ex.get("routecontrol", [])}}
    unk = getattr(o, "unknown", None)
    unknown_files = []
    n_unknown = 0
    if unk is not None:
        n_unknown = len(unk.entries)
        for e in unk.entries[:_UNKNOWN_FILES_MAX]:
            unknown_files.append({"module": e.module, "path": mask(e.path) if e.path and e.path != "-" else "-",
                                  "reason_class": e.cls(), "parser_method": e.module,
                                  "confidence_level": "NOT VERIFIABLE"})
    from . import backup_graph
    return backup_graph.merge_into({"schema_version": BACKUP_MAP_SCHEMA, "backup_kinds": d.input_kinds(),
            "projects": {"multiprojects": len(d.multiprojects), "projects": len(d.projects), "libraries": len(d.libraries),
                         "standalone_projects": len(standalone),
                         "standalone_examples": [mask(p) for p in standalone[:3]],
                         "block_folders": len(d.block_folders), "os_projects": len(real_os)},
            "scripts": scripts, "graphics": graphics, "archive_configuration": arch, "batch_rc": batch_rc,
            "reason_classes": dict(REASON_CLASSES),
            "unknown_files": {"count": n_unknown, "listed": len(unknown_files), "entries": unknown_files}}, o)


def folder_read_gaps(an) -> tuple[int, int]:
    """(sağlıklı okunamayan, toplam) dolu AS block klasörü: okuma hatası / DBT yok (memo okunamadı) / kesik DBF.
    Boş klasör (0 kayıt) normaldir, sayılmaz. 'yok' hükmü yalnız bu sayı 0 iken verilir."""
    fs = [b for b in an.as_folders if not getattr(b.info, "is_empty", False)]
    bad = [b for b in fs if getattr(b, "error", "") or not b.memo_available
           or getattr(b, "truncated_records", 0) or getattr(b, "dbt_missing_in_package", False)]
    return len(bad), len(fs)


def quote_inputs(an) -> list[list[str]]:
    """[girdi, değer, kaynak / güven] — teklif hazırlığı için sayılar. Süre / fiyat üretilmez."""
    from .report import unique_stations       # rapor 'Mevcut mimari' ile aynı station kümesi
    rows = []
    all_sts = unique_stations(an)
    sts = [s for s in all_sts if getattr(s, "as_kind", "proses") == "proses"]      # yalnız proses AS
    n_comm = len(all_sts) - len(sts)
    cpus = Counter()
    for s in sts:
        for o, fw, n in s.cpus:
            cpus[(describe(o)[0] or n or o) + (f" {fw}" if fw else "")] += 1
    h = sum(1 for s in sts if is_h_station(s))
    rows.append(["AS (HW station)",
                 (f"{len(sts)} station, {h} H-system" + (f"; haberleşme için {n_comm} station (AS sayısına dahil değil)" if n_comm else "")) if all_sts else VERI_YOK,
                 f"HW Config / .s7h ({KANIT})" if all_sts else "HW bulunamadı"])
    if cpus:
        rows.append(["CPU tipleri", ", ".join(f"{k} ×{n}" for k, n in sorted(cpus.items())), KANIT])
    progs = [b for b in an.as_folders if b.counts and getattr(b, "as_kind", "proses") == "proses"]
    rows.append(["S7 program (dolu block klasörü)", str(len(progs)), f"ombstx ({KANIT})"])
    es_any = any(o.in_es for o in an.os_projects)
    os_pool = [o for o in an.os_projects if o.in_es or not es_any]       # sadece-OS girdide hepsi
    from .licenses import role_label
    roles = Counter(role_label(o) for o in os_pool)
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
            from .licenses import clean_source
            parts.append(f"{label}: {clean_source(bk[key]['text'])}")
            srcs.add("backup (PCS 7 License Information ile doğrula)")
        else:
            parts.append(f"{label}: veri yok, manuel giriş")
    rows.append(["AS RT PO / OS PO / archive tag", " / ".join(parts), ", ".join(sorted(srcs)) if srcs else VERI_YOK])
    from .licenses import build_view
    lv = build_view(an)
    ex_txt = "; ".join(f"{r[0]} {r[1]}" + (f" ({r[2]})" if r[2] else "") for r in lv.existing_rows if r[1] != "" or r[2])
    rows.append(["Mevcut lisanslar", ex_txt or VERI_YOK, "müşteri isterleri formu (Mevcut lisanslar)" if ex_txt else "Mevcut lisans girilmedi"])
    cnt = lv.inputs.counts
    rows.append(["Lisans upgrade istasyon sayıları (ES / OS single station / OS server / OS client)",
                 " / ".join(str(cnt[k]) if cnt.get(k) is not None else "-" for k in ("es", "os_single", "os_server", "os_client")),
                 "wincproj rolleri; '-' = manuel giriş"])
    n_bad, n_all = folder_read_gaps(an)
    if not n_all:
        n_bad = 1
        gap_txt = "tespit edilmedi (dolu block klasörü okunamadı / yok)"
    else:
        gap_txt = f"tespit edilmedi ({n_bad} / {n_all} block klasörü okunamadı, DBT yok veya kesik)"
    fb300 = sum(b.fb_instances.get(300, 0) for b in an.as_folders if "SFC" in b.features)
    charts = sum(o.sfc.get("charts", 0) for o in os_pool if o.role in ("server", "es"))
    rows.append(["SFC", f"FB300 instance {fb300}; OS'te görselleştirilen chart {charts}" if fb300 or charts
                 else (gap_txt if n_bad else f"tespit edilmedi (okunan block klasörleri: {n_all}, OS projeleri: {len(os_pool)})"),
                 f"SUBBLK + SfcRtBase/ChartLst ({KANIT})"])
    rows.append(["SFC visualization lisansı", "runtime station başına (chart başına değil); chart'lar OS RT PO'ya sayılır"
                 if charts else "-", "PCS 7 manual [1]" if charts else "-"])
    f_as = [b.as_label for b in an.as_folders if "F-System" in b.features]
    f_export = any(f.check_id == "HW_F_EXPORT_MISSING"
                   for f in (getattr(an, "all_findings", None) or an.findings))
    f_hw = any(getattr(s, "f_modules", 0) for s in all_sts)       # HW'de F-I/O var ama block klasöründe F-System görünmüyor
    if f_as:
        f_val = ", ".join(f_as)
    elif n_bad:
        f_val = gap_txt
    elif f_export or f_hw:
        f_val = "tespit edilmedi (HW export'ta F-I/O modülleri görünmüyor / HW ile block klasörü uyuşmuyor)" if f_export \
            else "tespit edilmedi (HW'de F-I/O var, block klasöründe F-block görünmüyor)"
    else:
        f_val = f"tespit edilmedi (okunan block klasörleri: {n_all}; HW'de F-I/O modülü görünmedi)"
    rows.append(["F-System", f_val, f"F-block / F-driver ({KANIT})" if f_as else "-"])
    lm = [k for k, v in an.lm_status.items() if not str(v.get("status", "")).startswith("kurulu, kullanılmıyor")]
    rows.append(["Logic Matrix (kullanılan)", ", ".join(lm) or (gap_txt if n_bad else f"tespit edilmedi (okunan block klasörleri: {n_all}, OS projeleri: {len(os_pool)})"), "instance + WinCC"])
    if an.wincc:
        for name, w in sorted(an.wincc.items()):
            rows.append([f"WinCC {name}: tag / alarm / connection", f"{fmt_num(w.total_tags)} / {fmt_num(w.alarms)} / {len(w.connections)}",
                         f"Configuration Studio export ({KANIT})"])
    else:
        rows.append(["Tag / alarm sayıları", VERI_YOK, "Configuration Studio export yok"])
    from .analyze import custom_fb_count          # tek tanım (pricing.fb_sets)
    cust = custom_fb_count(an)
    rows.append(["Custom FB", f"{cust} custom FB", f"block author ({KANIT})"])
    gsd = sorted({k for s in sts for k in s.gsd})
    rows.append(["3rd party GSD cihaz tipi", str(len(gsd)), f"HW Config export ({KANIT})" if sts else "-"])
    return rows


ST_BLOCKER, ST_RISK, ST_INFO = "BLOCKER", "RİSK", "BİLGİ"
FINDING_STATUSES = (ST_BLOCKER, ST_RISK, ST_INFO, VERI_YOK)      # rapor / Excel / findings.json / IR / index: tek liste


def finding_status(f) -> str:
    """BLOCKER (upgrade'i engeller) / RİSK (Yüksek-Orta) / BİLGİ (Düşük). Tüm çıktıların tek kaynağı."""
    if f.blocking:
        return ST_BLOCKER
    return ST_INFO if f.severity.value == "Düşük" else ST_RISK


def status_counts(an, include_unverified: bool = False) -> dict[str, int]:
    """{durum: adet} — `findings_rows` ile aynı havuz (doğrulanmış bulgular + VERİ YOK); sıra FINDING_STATUSES."""
    pool = an.findings if include_unverified else verified_findings(an)
    out = {s: 0 for s in FINDING_STATUSES}
    for f in pool:
        out[finding_status(f)] += 1
    out[VERI_YOK] = len(an.not_checked)
    return out


def _kb(an, check_id: str) -> list[str]:
    """Doküman KB referansları (KB kurulmamışsa boş; kurulu ama eşleşme yoksa 'kaynak bulunamadı')."""
    refs = getattr(an, "kb_refs", None)
    if not refs:
        return []
    from .kb import ref_name
    got = refs.get(check_id) or []
    names = list(dict.fromkeys(ref_name(r) for r in got))        # yalnız doküman adı, tekrarsız
    return [f"Doküman: {n.replace('?', '').strip()}" for n in names] or ["Doküman: kaynak bulunamadı"]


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


# --- DAHİLİ bulgu modeli (docs/PROMPT_V2_CHECKLIST.md §1, 131): yalnız findings.json; kullanıcı çıktısına girmez ---
# Dokümante Siemens kuralı (C): proje verisinden bağımsız kural satırı. B: kanıt yalnız dosya varlığı (marker).
EVIDENCE_BY_CHECK = {
    "LICENSES": "C", "OS_PO_INCREASE": "C", "OS_MIGRATION_VOLUME": "C", "LIC_ARCHIVE_TAGS": "C", "LIC_PDM_TAGS": "C",
    "AS_MIN_PO_MEMORY": "C", "OS_LIMITS": "C", "PROJ_MIN_VERSION": "C",
    "ARCHIVES": "B", "HW_GSD_3RD_PARTY": "B", "CAS_PH": "B",
}
# check -> kapsam anahtarı (`CoverageRow.key` / `_METHODS`); önek kuralları sonda
SUBSYSTEM_BY_CHECK = {
    "HW_GSD_3RD_PARTY": "gsd", "HW_CPU_PROPS": "cpu_param", "LIB_SFC": "sfc", "SFC_VISU": "sfc", "ARCHIVES": "runtime_archive",
    "LIC_ARCHIVE_TAGS": "license", "LIC_PDM_TAGS": "pdm", "LICENSES": "license", "OS_PO_INCREASE": "license",
    "AS_MIN_PO_MEMORY": "license", "OS_LIMITS": "license", "CAS_PH": "ph", "OS_PICTURE_TREE_PH": "ph",
    "OS_TIME_SYNC": "time_sync", "BLK_SYMBOL_MISMATCH": "symbol", "LIB_MASTERDATA_DELETE": "master_data",
    "LIB_MASTERDATA_DIFF": "master_data", "PROJ_MIN_VERSION": "project", "PROJ_STANDARD": "project",
    "COMM_STD": "netpro", "OS_MIGRATION_VOLUME": "os", "WINCC_SCRIPT_RISK": "scripts", "OS_CUSTOM_PDL_SCRIPT": "scripts",
}
_SUBSYSTEM_PREFIX = (("HW_", "hw"), ("COMM_", "netpro"), ("LIB_", "blocks"), ("BLK_", "blocks"), ("LIC_", "license"),
                     ("OS_", "os"), ("PROJ_", "project"), ("WINCC_", "os"), ("CONS_", "os"), ("OPC_", "os"))
# check -> `confirm.site_checks` anahtarı (sahada doğrulanır)
SITE_BY_CHECK = {"HW_CPU_PROPS": "cpu", "OS_TIME_SYNC": "time", "OS_LIFEBEAT": "lifebeat", "CONS_ES_SERVER": "os_run",
                 "AS_MIN_PO_MEMORY": "online_as"}
_ENG_SRC = re.compile(r"\.(dbf|dbt|cfg|s7h|s7p|mcp|mdf|asc|bmo|bac|pas|pdl|xml|log|db|lnk|umf)\b|ombstx|hOmSave7|wincproj|YDBs", re.I)
_DOC_SRC = re.compile(r"^Doküman:|^\[\d|Readme|manual|Bölüm|FAQ|Katalog|genel prosedür|Released Modules", re.I)
_CUSTOMER_REASONS = ("D", "E", "F", "G", "H", "I", "J", "L")      # dış girdi gerektiren nedenler (K: mühendislik aracı)
_SITE_REASONS = ("E", "F", "K")


def subsystem_of(check_id: str) -> str:
    """Check -> kapsam anahtarı (`_METHODS` anahtarı); bilinmiyorsa 'project'."""
    if check_id in SUBSYSTEM_BY_CHECK:
        return SUBSYSTEM_BY_CHECK[check_id]
    for pre, key in _SUBSYSTEM_PREFIX:
        if check_id.startswith(pre):
            return key
    return {"IM_DRV": "blocks", "AS_SIZE": "blocks", "OPC_3RD_PARTY": "os"}.get(check_id, "project")


def evidence_class_of(f) -> str:
    """Bulgu -> A–F. HIGH: A (proje verisi) / B (dosya varlığı) / C (dokümante kural); LOW: D (confirm_action boş) / E.
    LOW bulgu asla A / B / C almaz."""
    if f.confidence != Confidence.HIGH:
        return "E" if f.confirm_action else "D"
    if f.check_id in EVIDENCE_BY_CHECK:
        return EVIDENCE_BY_CHECK[f.check_id]
    srcs = list(f.sources or [])
    if any(_ENG_SRC.search(x) and not _DOC_SRC.search(x) for x in srcs):
        return "A"
    return "B" if any(("/" in x or "\\" in x) and not _DOC_SRC.search(x) for x in srcs) else "C"


def confidence_level_of(f) -> str:
    """HIGH / MEDIUM / LOW (bulgu). MEDIUM: LOW bulgu, en az iki farklı mühendislik kaynak türü (uzantı) uyumlu."""
    if f.confidence == Confidence.HIGH:
        return "HIGH"
    kinds = {m.group(1).lower() for x in (f.sources or []) if (m := _ENG_SRC.search(x)) and m.group(1)}
    return "MEDIUM" if len(kinds) >= 2 else "LOW"


def risk_of(f) -> str:
    """BLOCKER / HIGH / MEDIUM / LOW / INFORMATION (düşük önemli ve teyitsiz)."""
    if f.blocking:
        return "BLOCKER"
    if f.severity is Severity.HIGH:
        return "HIGH"
    if f.severity is Severity.MEDIUM:
        return "MEDIUM"
    return "LOW" if f.confidence == Confidence.HIGH else "INFORMATION"


def _split_sources(sources) -> tuple[list[str], list[str]]:
    paths, docs = [], []
    for x in sources or []:
        (docs if _DOC_SRC.search(x) else paths).append(x)
    return paths, docs


def finding_model(f) -> dict:
    """Bir bulgunun dahili model alanları (131). `f`: model.Finding."""
    from .checks import CHECKS, action_for
    from .report import dimension_of
    ref = next((c.manual_ref for c in CHECKS if c.id == f.check_id), "")
    sub = subsystem_of(f.check_id)
    paths, docs = _split_sources(f.sources)
    action, owner = action_for(f.check_id)
    ext = next((m.group(1).lower() for p in paths for m in [re.search(r"\.([A-Za-z0-9]{2,5})\s*$", str(p).split("/")[-1])] if m), "")
    trace = [dict(t) for t in (getattr(f, "trace", None) or []) if isinstance(t, dict)]
    return {"backup_source_type": ext, "required_action": action,
            "finding_id": f.fid, "category": dimension_of(f.check_id), "subsystem": sub,
            "project": getattr(f, "project", ""), "station": f.scope, "object": getattr(f, "object", ""),
            "current_value": "", "target_requirement": ref,
            "trace": trace, "trace_objid": [t["value"] for t in trace if t.get("kind") == "objid" and "value" in t],
            "trace_record_no": [t["value"] for t in trace if t.get("kind") == "subblk_record" and "value" in t],
            "risk": risk_of(f), "evidence_class": evidence_class_of(f), "confidence_level": confidence_level_of(f),
            "backup_source_path": paths, "siemens_source": docs, "parser_method": _METHODS.get(sub, ""),
            "customer_input_required": owner == "Müşteri",
            "site_verification_required": f.check_id in SITE_BY_CHECK, "notes": getattr(f, "notes", "")}


def not_checked_model(n: int, check_id: str, why: str) -> dict:
    """Kontrol edilemeyen check'in dahili modeli (finding_id NC-001…)."""
    from .report import dimension_of
    cls = classify_reason(why)
    sub = subsystem_of(check_id)
    return {"backup_source_type": "", "required_action": "",
            "finding_id": f"NC-{n:03d}", "category": dimension_of(check_id), "subsystem": sub, "risk": "NOT VERIFIED",
            "evidence_class": "F", "confidence_level": "NOT VERIFIABLE", "parser_method": _METHODS.get(sub, ""),
            "customer_input_required": cls in _CUSTOMER_REASONS,
            "site_verification_required": cls in _SITE_REASONS or check_id in SITE_BY_CHECK}


def findings_json(an) -> list[dict]:
    """findings.json: her bulgu durum + güven + assumption (ÇIKARIM -> True, raporda sarı) + dahili model (131: evidence_class,
    confidence_level, risk, category / subsystem …). Dahili alanlar yalnız burada; kullanıcı çıktısında yok."""
    out = []
    for f in an.findings:
        d = f.to_dict()
        d["status"] = finding_status(f)
        d["guven"] = conf_label(f.confidence)
        d["assumption"] = d["guven"] != KANIT
        from .checks import action_for
        d["action"], d["owner"] = action_for(f.check_id)
        d.update(finding_model(f))
        out.append(d)
    for n, (i, why) in enumerate(an.not_checked, 1):      # DAHİLİ neden sınıfı (A–L) + güven; kullanıcı çıktısında yok
        cls = classify_reason(why)
        out.append({"check_id": i, "status": VERI_YOK, "detail": why, "reason_class": cls,
                    "reason": REASON_CLASSES[cls], "confidence": "low", **not_checked_model(n, i, why)})
    return out


__all__ = ["backup_coverage", "coverage_table", "coverage_user_rows", "coverage_json", "forensic_coverage", "backup_map", "BACKUP_KINDS", "input_kind_of",
           "INPUT_KINDS", "cov_facts", "classify_reason", "finding_model", "not_checked_model", "evidence_class_of",
           "confidence_level_of", "risk_of", "subsystem_of", "EVIDENCE_BY_CHECK", "SUBSYSTEM_BY_CHECK", "SITE_BY_CHECK",
           "CoverageRow", "COVERAGE_COLUMNS", "REASON_CLASSES", "REASON_PLAIN", "IMPACT", "quote_inputs", "findings_rows", "findings_json", "finding_status", "conf_label",
           "status_counts", "FINDING_STATUSES", "ST_BLOCKER", "ST_RISK", "ST_INFO",
           "verified_findings", "unverified_findings", "VAR", "KISMEN", "YOK", "VERI_YOK",
           "KANIT", "CIKARIM", "VARSAYIM"]
