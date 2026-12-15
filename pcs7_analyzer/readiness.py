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
    hw_read = bool(an.stations or getattr(an, "hw_tree", None) or d.cfg_exports or d.s7h_files)
    if not hw_read:      # HW backup'tan hiç okunamadıysa tek teyit maddesi; hOmSave7 / .s7h / export okunduysa madde yok
        row("Hardware (HW Config export / .s7h / hOmSave7)", False, "-", "AS hardware'i çıkarılamaz: HW Config export'u gerekli")
    row("Symbol table (SYMLIST.DBF / .asc)", bool(d.symbol_tables or d.symbol_exports),
        f"{len(d.symbol_tables)} SYMLIST, {len(d.symbol_exports)} export",
        "Block klasörü ↔ AS eşlemesi ve header'sız F-block isimleri doğrulanamaz")
    src_n = mk.get("s7asrcom", 0) + mk.get("awl", 0) + mk.get("scl", 0)
    row("Block source'ları (s7asrcom / AWL / SCL)", bool(src_n), f"{fmt_num(src_n)} dosya",
        "Custom block source'u backup'ta yok: recompile edilebilirlik kontrol edilemedi")
    row("OS projeleri (wincproj / .mcp)", bool(d.os_projects), f"{len(d.os_projects)}: {_ex(o.name for o in d.os_projects)}",
        "OS analizi yapılamaz (picture, script, OPC, SFC visualization)")
    row("OS picture'ları (.pdl)", bool(mk.get("pdl")), f"{fmt_num(mk.get('pdl', 0))} dosya",
        "Picture analizi yapılamaz")
    row("OS veritabanı (.mdf)", bool(mk.get("mdf")), f"{mk.get('mdf', 0)} .mdf, {mk.get('ldf', 0)} .ldf",
        "SQL boyutu değerlendirilemez")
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
    rows.append(["Lisans (PO, archive tag, ALM key)", KISMEN if got else VERI_YOK,
                 ("backup / manuel: " + ", ".join(names[k] for k in got)) if got else "-",
                 "ALM key ve mevcut lisans listesi backup'tan okunamaz: PCS 7 License Information ve ALM key listesi "
                 "müşteriden istenmeli" + ("" if len(got) == 3 else "; eksik: " + ", ".join(names[k] for k in names if k not in got))])
    from .licenses import effective_existing
    has_ex = bool(effective_existing(m))
    rows.append(["Mevcut lisanslar (upgrade paketi adetleri)", VAR if has_ex else VERI_YOK, "manuel giriş" if has_ex else "-",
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
                 else (gap_txt if n_bad else "yok"),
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
        f_val = "yok"
    rows.append(["F-System", f_val, f"F-block / F-driver ({KANIT})" if f_as else "-"])
    lm = [k for k, v in an.lm_status.items() if not str(v.get("status", "")).startswith("kurulu, kullanılmıyor")]
    rows.append(["Logic Matrix (kullanılan)", ", ".join(lm) or (gap_txt if n_bad else "yok / kullanılmıyor"), "instance + WinCC"])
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
    return [f"Doküman: {n}" for n in names] or ["Doküman: kaynak bulunamadı"]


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
           "status_counts", "FINDING_STATUSES", "ST_BLOCKER", "ST_RISK", "ST_INFO",
           "verified_findings", "unverified_findings", "VAR", "KISMEN", "YOK", "VERI_YOK",
           "KANIT", "CIKARIM", "VARSAYIM"]
