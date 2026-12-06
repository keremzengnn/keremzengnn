"""
Risk / tutarlılık kontrollerinin TEK tanım yeri.

Yeni kontrol = aşağıya bir fonksiyon + CHECKS listesine bir satır.
`func(an) -> list[Finding]`. `func=None` ise kontrol planlanmış ama yazılmamıştır; raporda
"kontrol edilmedi" olarak listelenir (sessizce atlanmaz). Bir kontrol veri eksikliğinden
yapılamıyorsa `NotChecked(sebep)` fırlatır.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from dataclasses import dataclass

from .fmt import fmt_date, fmt_month, fmt_num
from .model import Confidence, Finding, Severity
from .parsers.subblk import lang_name

SW_UPDATE = "[1] Software update V10.0 SP2"
RELEASED = "[2] Released Modules V10.0 SP2"
BASIS_README = "[3] Basis Library Readme V10.0 SP2"

H, M, L = Severity.HIGH, Severity.MEDIUM, Severity.LOW


class NotChecked(Exception):
    """Kontrol veri eksikliği nedeniyle yapılamadı (sebep mesajda)."""


@dataclass(frozen=True)
class Check:
    id: str
    topic: str              # rapordaki kısa "Konu"
    title: str
    severity: Severity
    manual_ref: str
    func: Callable[..., list[Finding]] | None = None

    @property
    def implemented(self) -> bool:
        return self.func is not None


def _f(c: "Check", detail: str, sources=(), confidence=Confidence.HIGH, severity=None, scope="",
       blocking=False, confirm="") -> Finding:
    srcs = list(sources) + ([c.manual_ref] if c.manual_ref != "-" else [])
    return Finding(c.id, c.topic, severity or c.severity, detail, srcs, confidence, scope, blocking,
                   confirm_action=confirm)


def human_size(n: float) -> str:
    for unit, div in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= div:
            return f"{n / div:.1f} {unit}"
    return f"{int(n)} B"


def _short(items, n=8) -> str:
    items = list(items)
    s = ", ".join(items[:n])
    return s + (f" … (+{len(items) - n})" if len(items) > n else "")


# ---------------------------------------------------------------------------
# Hardware
# ---------------------------------------------------------------------------

def hw_released(c, an):
    if not an.stations:
        raise NotChecked("HW Config (.cfg / .s7h) bulunamadı")
    if not an.released_list:
        raise NotChecked("data/released_modules_<versiyon>.csv yok")
    out = []
    blocked = [m for m in an.hw_matches if re.search(r"not released|nicht freigegeben|unsupported|desteklenmiyor",
                                                     m.note, re.I)]
    if blocked:
        out.append(_f(c, "Hedef versiyonda desteklenmeyen modüller: " + _short(
            f"{m.order} {m.fw} ×{m.count} ({', '.join(m.stations)}; {m.note})" for m in blocked) + " -> değişim gerekli.",
            [an.released_list], blocking=True))
    bad = [m for m in an.hw_matches if m not in blocked and m.kind == "modül"
           and ("bulunamadı" in m.status or "FW" in m.status)]
    acc = [m for m in bad if "aksesuar" in m.note]
    bad = [m for m in bad if m not in acc]
    if acc:
        out.append(_f(c, "Aksesuar(lar) Released Modules listesinde yer almaz: " + _short(
            f"{m.order} ×{m.count} ({m.note.split(':')[0]}; {', '.join(m.stations)})" for m in acc),
            [an.released_list], severity=L))
    if bad:
        def _st(s):    # kullanıcı çıktısında belirsizlik eki yok ('bulunamadı, teyit edilmeli' -> 'bulunamadı')
            return re.sub(r",?\s*teyit (edilmeli|gerekli)", "", str(s)).strip()
        lines = [f"{m.order} {m.fw} ×{m.count} ({_st(m.status)}; {', '.join(m.stations)})".replace("  ", " ") for m in bad]
        out.append(_f(c, f"{len(bad)} MLFB/FW Released Modules listesinde bulunamadı: " + _short(lines, 6),
                      [an.released_list]))
    return out


def hw_f_export_missing(c, an):
    out = []
    for b in an.as_folders:
        if "F-System" not in b.features and not b.f_driver_instances:
            continue
        sts = [s for s in an.stations if s.project == b.info.project]
        if not sts:
            out.append(_f(c, f"{b.as_label}: F-System var, HW Config bu AS ile eşlenemedi -> F-I/O kontrol edilemedi",
                          [b.info.dbf], Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label} için HW Config export'unu (S7 F Configuration Pack kurulu PC'den) iste ve F-I/O modüllerini kontrol et."))
            continue
        for s in sts:
            if s.f_modules == 0:
                where = (f"{s.name} HW export'unda F-I/O yok. Export S7 F Configuration Pack kurulu PC'den tekrar alınmalı."
                         if s.kind == "cfg" else
                         f"{s.name} için HW Config export'u yok; backup'ta F-I/O modülü görünmüyor. "
                         "HW Config export'u S7 F Configuration Pack kurulu PC'den alınmalı.")
                out.append(_f(c, f"{b.as_label}: F-block/F-driver var ({b.f_driver_instances} F-channel driver instance) "
                                 f"ama {where}", [b.info.dbf, s.source.split(", ")[0]], scope=b.as_label,
                              confidence=Confidence.HIGH if s.kind == "cfg" else Confidence.LOW,
                              confirm=f"{s.name} HW Config export'unu S7 F Configuration Pack kurulu PC'den al ve F-I/O modüllerini kontrol et."))
    return out


def hw_gsd(c, an):
    out = []
    for s in an.stations:
        if s.gsd:
            out.append(_f(c, f"{s.name}: " + _short(f"{k} ×{n}" for k, n in s.gsd.items())
                          + ". GSD dosyaları V10 ES'e yeniden yüklenmeli.", [s.source], scope=s.name))
    return out


def as_stop(c, an):
    cpus = {o for s in an.stations for o, _, _ in s.cpus}
    non410 = sorted(o for o in cpus if not re.match(r"6ES7 ?410-", o))
    if not non410:
        return []
    return [_f(c, "Basis Library update TCiR ile sadece CPU 410-5H (FW >= V8.2) ile yapılabilir; APL'de de ≤V9.1 SP2 -> ≥V10.0 "
                  "geçişinde TCiR sadece 410-5H'de var. Bu CPU'larda library update AS STOP gerektirir: "
                  + ", ".join(non410) + ". (Duruş zaten kapsamda.)", [BASIS_README + ", 5.2", "APL Readme V10.0 SP2, 4.4"])]


# ---------------------------------------------------------------------------
# Library / block
# ---------------------------------------------------------------------------

def _lib_versions(an, lib):
    from .analyze import author_version
    out = {}
    for b in an.block_folders:
        for a in b.libraries.get(lib, {}):
            out.setdefault(author_version(a) or a, set()).add(b.as_label)
    return out


def lib_apl_v8(c, an):
    vs = {v: a for v, a in _lib_versions(an, "APL").items() if v.startswith("V8")}
    if not vs:
        return []
    return [_f(c, "APL " + "; ".join(f"{v}: {', '.join(sorted(a))}" for v, a in sorted(vs.items()))
               + ". V10.0 SP2 faceplate'leri sadece APL V9.0/V9.1 block'larıyla mixed operation destekler -> library update zorunlu.")]


def lib_mixed(c, an):
    out = []
    for b in an.block_folders:
        for lib, vs in b.mixed_versions.items():
            txt = f"{b.as_label}: karışık {lib} versiyonları: " + ", ".join(vs)
            old = [v for v in vs if not v.startswith("V10")]
            if lib == "APL" and old and len(old) < len(vs):
                out.append(_f(c, txt + ". APL V10.0 block'ları ile ≤V9.x birlikte.",
                              [b.info.dbf], Confidence.LOW, scope=b.as_label,
                              confirm=f"{b.as_label}: APL V10.0 block'larının neden projede olduğunu (kısmi V10 geçişi) müşteriden teyit et."))
            else:
                out.append(_f(c, txt, [b.info.dbf], scope=b.as_label))
    return out


def _feature(c, an, feat, text):
    return [_f(c, f"{b.as_label}: {text}", [b.info.dbf], scope=b.as_label)
            for b in an.as_folders if feat in b.features]


def lib_v71(c, an):
    return _feature(c, an, "PCS 7 Lib V7.1", "PCS 7 Library V7.1 block'ları var. Kullanılmaya devam edecekse ES'e Library V7.1 SP3 Upd4, "
                                             "ES ve tüm OS'lara Faceplates V7.1 SP3 Upd1 kurulmalı.")


def lib_lm(c, an):
    out = []
    for b in an.as_folders:
        if "Logic Matrix" not in b.features:
            continue
        st = an.lm_status.get(b.as_label, {})
        status = st.get("status", "")
        if status.startswith("kurulu, kullanılmıyor"):
            out.append(_f(c, f"{b.as_label}: Logic Matrix kurulu, kullanılmıyor ({st.get('blocks', 0)} LM block tipi, instance "
                             f"{st.get('instances', 0)}, WinCC'de LM tag/mesajı 0). Kaldırılması veya library update ile "
                             "taşınması kararı gerekir; tesis PC'lerinde ayrı Logic Matrix Viewer olup olmadığı kontrol edilmeli.",
                          [b.info.dbf], scope=b.as_label, severity=L))
        else:
            detail = (f"{b.as_label}: Logic Matrix {status or 'block''ları var'} (instance {st.get('instances', 0)}"
                      + (f", WinCC LM referansı {st.get('wincc')}" if an.wincc else "") + "); upgrade without new "
                      "functionality desteklenmez -> library update zorunlu.")
            out.append(_f(c, detail, [b.info.dbf], scope=b.as_label,
                          confidence=Confidence.HIGH if an.wincc or st.get("instances") else Confidence.LOW))
    return out


def lib_sfc(c, an):
    out = []
    for b in an.as_folders:
        if "SFC" not in b.features:
            continue
        n = b.fb_instances.get(300, 0)
        out.append(_f(c, f"{b.as_label}: SFC system block'ları (FB245/246/300, FC240…250) güncel SFC library'den "
                         f"offline block klasörüne elle kopyalanmalı, ardından complete compile zorunlu"
                         + (f"; SFC instance (FB300): {n}." if n else "."),
                      [b.info.dbf], scope=b.as_label))
    return out


def lib_f(c, an):
    from .analyze import author_version
    fp = sorted({x for o in an.os_projects for x in o.f_faceplates})
    out = []
    for b in an.as_folders:
        if "F-System" not in b.features:
            continue
        vs = sorted({author_version(a) or a for a in b.libraries.get("S7 F Systems Failsafe Blocks", {})})
        ok13 = [v for v in vs if _f_lib_ok(v)]
        d = (f"{b.as_label}: F-program Failsafe Blocks " + ("/".join(vs) if vs else "(versiyon tespit edilemedi)")
             + " ile yazılmış. "
             + ("Manual: F-library V1.3 veya üzeri olmalı -> şart sağlanıyor [1, Bölüm 9.5.17]. " if ok13 and len(ok13) == len(vs)
                else "Manual: F-library V1.3 veya üzeri olmalı [1, Bölüm 9.5.17]. ")
             + "F-@ chart'lar silinmemeli; F block update / compile signature'ı değiştirirse safety acceptance (re-validation) "
               "gerekir. Update Block Types / compile'da F program şifresi sorulur -> müşteriden alınmalı (VERİ YOK). "
               "S7 F Systems sürümü S7 F Systems Readme / Compatibility Tool ile kontrol edilmeli.")
        if b.f_driver_instances:
            d += f" Block klasöründe {b.f_driver_instances} F-channel driver instance var, yani F-I/O mevcut."
        if b.f_blocks_from_symbols:
            d += " F-block'lar: " + _short([x.split(" ", 1)[-1] for x in b.f_blocks_from_symbols], 6) + "."
        if fp:
            d += " OS'ta F faceplate'leri: " + _short(fp, 4) + "."
        out.append(_f(c, d, [b.info.dbf], scope=b.as_label))
    return out


def _f_lib_ok(v: str) -> bool:
    """'V1_3' / 'V1.3' / 'V2_0' -> V1.3 veya üzeri mi?"""
    import re as _re
    m = _re.match(r"V(\d+)[._](\d+)", v or "")
    return bool(m) and (int(m.group(1)), int(m.group(2))) >= (1, 3)


def proj_min_version(c, an):
    """Proje en az PCS 7 V7.1 SP4 ile konfigüre edilmiş olmalı [1, 4.3]."""
    import re as _re
    fam = an.pcs7_family or ""
    m = _re.match(r"V(\d+)\.(\d+)", fam)
    if not m:
        raise NotChecked("PCS 7 versiyonu tespit edilemedi")
    if (int(m.group(1)), int(m.group(2))) < (7, 1):
        return [_f(c, f"Proje PCS 7 {fam} ailesinde görünüyor: belgelenmiş update prosedürü V7.1 SP4 öncesi sürümleri "
                      "doğrudan kapsamıyor; geçiş yolu belgede yok.", [], Confidence.LOW if an.pcs7_family_confidence != "high"
                   else Confidence.HIGH, blocking=True,
                   confirm="Belgelenmiş ara geçiş prosedürü için Siemens desteğine / güncel Software Update dokümanlarına danış; "
                           "PCS 7 sürümünü SIMATIC Manager proje özelliklerinden teyit et.")]
    if (int(m.group(1)), int(m.group(2))) == (7, 1):
        return [_f(c, "Proje PCS 7 V7.1 ailesinde: belgelenmiş update prosedürü V7.1 SP4 öncesini doğrudan kapsamıyor; "
                      "geçiş yolu belgede yok.", [], Confidence.LOW,
                   confirm="Projenin PCS 7 V7.1 SP4 veya üzeri olduğunu SIMATIC Manager'daki proje özelliklerinden teyit et.")]
    return []


# Standart haberleşme block'ları (isimle tanınır; numaralar standart library numaralarıdır)
STD_COMM = {"TCON", "TDISCON", "TSEND", "TRCV", "P_SND_RK", "P_RCV_RK", "TUSEND", "TURCV", "AG_SEND", "AG_RECV", "AG_LSEND", "AG_LRECV",
            "AG_CNTRL", "BSEND", "BRCV", "USEND", "URCV", "PUT", "GET", "MB_CPCLI", "MB_CPSRV", "MB_REDCL", "MB_REDSV",
            "MB_RED_CLNT", "MB_RED_SRV", "MODBUSCP", "SEND_R", "REC_R"}
STD_COMM_SFB = {8: "USEND", 9: "URCV", 12: "BSEND", 13: "BRCV", 14: "GET", 15: "PUT"}


FC_LIMIT = 65536            # S7-400: block başına 64 KB (MC7 kodu)


def blk_fc_size(c, an):
    """Runtime group FC'leri (CFC'nin ürettiği) büyükse V10 APL'nin ek parametreleriyle 64 KB aşılıp compile durabilir
    ("Code generator not called"). Boyut KANIT (SUBBLK MC5LEN), aşma riski doğrulanamaz (LOW)."""
    out = []
    any_data = False
    for b in an.as_folders:
        fcs = sorted(((k, v) for k, v in b.code_len.items() if k.startswith("FC")), key=lambda x: -x[1])
        any_data = any_data or bool(fcs)
        big = [(k, v) for k, v in fcs if v >= 0.6 * FC_LIMIT]
        if not big:
            continue
        top = ", ".join(f"{k} {v / 1024:.0f} KB (%{100 * v / FC_LIMIT:.0f})" for k, v in big[:6])
        sev = Severity.HIGH if big[0][1] >= 0.85 * FC_LIMIT else Severity.MEDIUM
        out.append(_f(c, f"{b.as_label}: 64 KB sınırına yakın FC'ler: {top}. V10 APL block'ları daha fazla parametre "
                         "taşıdığından runtime group FC'si 64 KB'ı aşıp compile'ı durdurabilir; runtime group bölünmesi "
                         "planlanmalı.", [b.info.dbf], Confidence.LOW, severity=sev,
                      scope=b.as_label,
                      confirm=f"{b.as_label}: 64 KB'a yakın FC'ler ({', '.join(k for k, _ in big[:4])}) için V10 APL ile compile sonrası boyutu kontrol et."))
    if not any_data:
        raise NotChecked("SUBBLK.DBF'te MC5LEN yok / FC ana kaydı yok")
    return out


def blk_know_how(c, an):
    out = []
    for b in an.as_folders:
        if b.protected:
            out.append(_f(c, f"{b.as_label}: {len(b.protected)} Siemens dışı know-how protected block: "
                          + _short(b.protected, 8)
                          + ". Update / recompile için şifre veya üreticiden yeni sürüm gerekir "
                          "(şifreli Siemens library block'ları normaldir, listelenmedi).", [b.info.dbf],
                          Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label}: know-how protected block'ların ({_short(b.protected, 4)}) şifresini veya yeni sürümünü üreticiden iste."))
    return out


def comm_std(c, an):
    out = []
    for b in an.as_folders:
        hits = []
        for name, nr in sorted(b.fb_by_name.items()):
            if name.upper() in STD_COMM:
                hits.append(f"{name} (FB{nr}, {b.fb_instances.get(nr, 0)} inst.)")
        for x in b.standard_blocks:                      # header'sız, symbol adından (FB63 TSEND …)
            nr_s, _, nm = x.partition(" ")
            nr = int(nr_s[2:]) if nr_s[2:].isdigit() else -1
            if nm.upper() in STD_COMM and not any(h.startswith(f"{nm} (") for h in hits):
                hits.append(f"{nm} (FB{nr}, {b.fb_instances.get(nr, 0)} inst., isimden)")
        for nr, n in sorted(b.sfb_instances.items()):
            if nr in STD_COMM_SFB and n:
                hits.append(f"{STD_COMM_SFB[nr]} (SFB{nr}, {n} inst.)")
        if hits:
            out.append(_f(c, f"{b.as_label}: haberleşme block'ları: " + _short(hits, 8) + ". Bağlantı parametreleri "
                             "(ID / R_ID / IP / port / unit ID) ve NetPro bağlantıları backup'tan okunmadı (VERİ YOK): "
                             "R_ID çakışması ve karşı taraf kontrol edilmeli.", [b.info.dbf], scope=b.as_label))
    return out


def lib_modbus(c, an):
    return _feature(c, an, "Modbus TCP / Siemens add-on", "Modbus TCP / Siemens add-on block'ları; hedef versiyonda lisans ve block versiyonu kontrol edilmeli.")


OLD_MASTERDATA_BLOCKS = ("OB_DIAG", "OR_M_16", "OR_M_32")   # tam isim; OB_DIAG1 / OR_M_16C güncel block'lardır, silinmez


def lib_masterdata(c, an):
    if not any(b.libraries.get("APL") or b.libraries.get("Basis Library") for b in an.block_folders):
        return []
    found = [(b, n) for b in an.block_folders for n in b.block_names if n.strip().upper() in OLD_MASTERDATA_BLOCKS]
    if found:
        where = "; ".join(f"{n} ({b.as_label})" for b, n in found)
        return [_f(c, f"Eski block'lar bulundu: {where}. Library update öncesi master data library'den silinmeli "
                      "(OB_DIAG1, OR_M_16C güncel Basis block'larıdır, silinmez).",
                   sorted({b.info.dbf for b, _ in found}))]
    return [_f(c, "OB_DIAG / OR_M_16 / OR_M_32 backup'taki block klasörlerinde bulunamadı; master data library ayrı "
                  "bir projedeyse orada kontrol edilmeli (OB_DIAG1, OR_M_16C silinmez).", [], Confidence.LOW,
                   confirm="Master data library'de OB_DIAG / OR_M_16 / OR_M_32 block'larının olup olmadığını kontrol et.")]


def blk_custom(c, an):
    out = []
    for b in an.as_folders:
        if not b.custom_blocks:
            continue
        items = [f"FB{x.number} {x.name or '(header yok)'}" + (" STL" if lang_name(x.lang) == "STL" else "")
                 + f" [{x.instances} inst.]" for x in b.custom_blocks]
        d = f"{b.as_label}: {len(items)} custom FB: " + _short(items, 6)
        if b.unknown_authors:
            d += ". Sınıflandırılmamış author kodları: " + ", ".join(b.unknown_authors[:8])
        out.append(_f(c, d, [b.info.dbf], scope=b.as_label))
    return out


def blk_unused(c, an):
    out = []
    for b in an.as_folders:
        if not b.memo_available:
            continue
        unused = [f"FB{x.number} {x.name}" for x in b.custom_blocks if x.instances == 0]
        if unused or b.unused_library_fbs:
            out.append(_f(c, f"{b.as_label}: instance DB'si olmayan custom: {_short(unused, 5) or '-'}; library: "
                             f"{_short(b.unused_library_fbs, 5) or '-'} (multi-instance kullanımı hariç)", [b.info.dbf],
                          Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label}: instance DB'si olmayan block'ların multi-instance olarak kullanılıp kullanılmadığını CFC / FB içinde kontrol et."))
    return out


def blk_symbol(c, an):
    out = []
    for b in an.as_folders:
        if b.symbol_only:
            out.append(_f(c, f"{b.as_label}: symbol'de olup block klasöründe olmayan: {_short(b.symbol_only, 6)}",
                          [b.symbol_source, b.info.dbf], Confidence.LOW, scope=b.as_label))
    return out


def comm_as_as(c, an):
    pat = re.compile(r"(^|_)(GET|PUT|SEND|REC|BSEND|BRCV|USEND|URCV|AG_L?SEND|AG_L?RECV|TSEND|TRCV)", re.I)
    out = []
    for b in an.as_folders:
        hits = [f"FB{x.number} {x.name}" for x in b.custom_blocks if pat.search(x.name)]
        if "PCS 7 Lib V7.1" in b.features:
            hits.append("COMM71 SEND_R/REC_R")
        if hits:
            out.append(_f(c, f"{b.as_label}: " + _short(hits, 6) + " -> karşı taraf (AS / multiproject / 3rd party)",
                          [b.info.dbf], Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label}: AS-AS haberleşme block'larının ({_short(hits, 3)}) karşı tarafını NetPro'dan kontrol et."))
    return out


# PCS 7 Standard Library (V6/V7) block isimleri: APL öncesi library
STD_LIB_NAMES = {"MOT_SPED", "MOT_REV", "MOTOR", "VAL_MOT", "VALVE", "CTRL_PID", "CTRL_S", "MEAS_MON", "DOSE",
                 "RATIO_P", "INTERLOK", "OP_A", "OP_A_LIM", "OP_A_RJC", "OP_D", "OP_D3", "OP_TRIG", "SWIT_CNL",
                 "DIG_MON"}


def lib_std(c, an):
    out = []
    for b in an.as_folders:
        names = sorted({x.split(" ", 1)[-1] for x in b.unused_library_fbs} | {x.name for x in b.custom_blocks}
                       | set(b.block_names))
        hits = sorted(n for n in names if n.upper() in STD_LIB_NAMES)
        if hits:
            out.append(_f(c, f"{b.as_label}: eski PCS 7 Library (standard block) isimleri: {_short(hits, 8)}. "
                             "Devam edilecekse ES'e Library V7.1 SP3 Upd4, ES ve tüm OS'lara Faceplates V7.1 SP3 Upd1 "
                             "gerekir [1, 8.5]; APL'e dönüşüm yeni, uygulamaya özel konfigürasyon gerektirir [1, 9.11].",
                          [b.info.dbf, f"{SW_UPDATE}, 9.11"], Confidence.LOW, scope=b.as_label))
    return out


def _block_changes(an) -> list[dict]:
    import csv
    from .analyze import data_dirs
    for d in data_dirs():
        for p in sorted(d.glob(f"block_changes_{an.target}*.csv")) if d.is_dir() else []:
            with p.open(encoding="utf-8") as f:
                return list(csv.DictReader(f))
    return []


def lib_interface(c, an):
    changes = _block_changes(an)
    if not changes:
        raise NotChecked(f"data/block_changes_{an.target}.csv yok")
    iface = {}
    for r in changes:
        if r["interface_change"] == "yes":
            iface.setdefault(r["name"].upper(), r)
    out = []
    for b in an.as_folders:
        if not b.counts:
            continue
        hits = []
        for name, nr in b.fb_by_name.items():
            r = iface.get(name.upper())
            if r:
                hits.append((r["library"], name, b.fb_instances.get(nr, 0), r["section"]))
        for name in b.block_names:
            r = iface.get(name.upper())
            if r and r["kind"] == "FC" and name not in b.fb_by_name:
                hits.append((r["library"], name, 0, r["section"]))
        if not hits:
            continue
        parts = []
        for lib in ("APL", "Basis"):
            h = sorted((x for x in hits if x[0] == lib), key=lambda x: -x[2])
            if h:
                parts.append(f"{lib}: {len(h)} tip (" + _short([f'{n} ×{i}' if i else n for _, n, i, _ in h], 8) + ")")
        out.append(_f(c, f"{b.as_label}: V10.0'da interface'i değişen block tipleri kullanılıyor — " + "; ".join(parts)
                         + ". Update Block Types sonrası complete compile + complete download (AS STOP; CPU 410-5H'de TCiR). "
                           "V8.x'ten gelen projede ara versiyonların değişiklikleri de eklenir.",
                      [b.info.dbf, "APL Readme V10.0 SP2, 5.1.3", "Basis Library Readme V10.0 SP2, 6.1.3"], scope=b.as_label))
    return out


def im_drv(c, an):
    out = []
    for b in an.as_folders:
        if any(n.upper().startswith("IM_DRV") for n in b.block_names):
            out.append(_f(c, f"{b.as_label}: IM_DRV block'u var (high-precision time stamping). Update öncesi system "
                             "chart'lardaki IM_DRV block'ları geçici CFC chart'lara taşınmalı; taşındıktan sonra AS programı "
                             "generate edilmemeli.", [b.info.dbf], scope=b.as_label))
    return out


def box_rtx(c, an):
    # Manual 4.1: sadece "SIMATIC PCS 7 BOX RTX" update edilemez. WinLC/WinAC RTX (AS RTX) 9.3.4'te update adımı var -> HW_AS_RTX
    hits = [s for s in an.stations if re.search(r"BOX\s*RTX", s.station_text, re.I)]
    return [_f(c, f"{s.name}: SIMATIC PCS 7 BOX RTX update edilemez (WinAC RTX yeni Windows sürümlerini desteklemiyor) "
                  "-> AS donanımı değiştirilmeli.", [s.source], scope=s.name, blocking=True) for s in hits]


def as_size(c, an):
    full = [b for b in an.as_folders if b.counts]
    if len(full) < 2:
        return []
    big = max(full, key=lambda b: b.counts.get("DB", 0))
    rest = sorted((b.counts.get("DB", 0) for b in full if b is not big), reverse=True)
    if not rest or big.counts.get("DB", 0) < 2 * rest[0]:
        return []
    return [_f(c, f"{big.as_label}: en büyük AS: {big.counts.get('DB', 0)} DB, {big.counts.get('FC', 0)} FC. Compile ve "
                  "test süresinin diğer AS'lerden belirgin şekilde uzun olması bekleniyor.", [big.info.dbf],
               scope=big.as_label)]


def licenses(c, an):
    if not an.as_folders:
        return []
    opts = sorted({f for b in an.as_folders for f in b.features} & {"F-System", "Logic Matrix", "Modbus TCP / Siemens add-on", "SFC"})
    return [_f(c, "Upgrade paketleri kademeli (V7.1 → V8.2, V8.x → V9.x, V9.x → V10.0.x) [1, Bölüm 4.3]."
               + (f" {', '.join(opts)} gibi opsiyonların lisansları ayrıca kontrol edilmeli." if opts else ""))]


def cas_ph(c, an):
    out = []
    pck = sorted({f"{o.info.name}: {x.rsplit('/', 1)[-1]}" for o in an.os_projects for x in o.cas_packages})
    if pck:
        out.append(_f(c, "CAS server data package'ları var: " + _short(pck) + ". CAS V10'da desteklenmiyor: multiproject'ten "
                         "kaldırılıp gerekirse Process Historian eklenmeli; .PCK paketleri OS projelerinden silinmeli, CAS için "
                         "açılmış Alarm/Tag Logging backup ayarları kapatılmalı. CAS arşivleri PH'ye aktarılamaz.",
                      [f"{SW_UPDATE}, 9.8"]))
    pat = re.compile(r"(^|[^A-Z])(CAS|PH|HISTORIAN|INFOSERVER|IS)([^A-Z]|$)", re.I)
    hits = sorted({o.info.name for o in an.os_projects if pat.search(o.info.name)}
                  | {p.rsplit("/", 1)[-1] for p in an.discovery.projects if pat.search(Path(p).stem)})
    if hits:
        out.append(_f(c, f"Adı CAS / PH / IS kalıbına uyan projeler: {_short(hits)}. CAS V10'da desteklenmiyor → Process "
                         "Historian; PH/IS 2024 SP1 Update 3'e yükseltmede OS değişirse Windows Server 2019/2022 gerekir.",
                      confidence=Confidence.LOW,
                      confirm=f"{_short(hits, 3)} projelerinin CAS / Process Historian / Information Server olup olmadığını müşteriden teyit et."))
    return out


# ---------------------------------------------------------------------------
# OS
# ---------------------------------------------------------------------------

def os_typicals(c, an):
    t = sorted({(x, o.info.name) for o in an.os_projects for x in o.custom_typicals})
    apc = sorted({o.info.name for o in an.os_projects if o.pictures and o.apc_typicals})
    out = []
    if t:
        out.append(_f(c, "Standart dışı picture object template'leri: " + _short(f"{x} ({n})" for x, n in t) +
                      " -> picture object update'te ayrıca ele alınmalı."))
    if apc:
        out.append(_f(c, f"@PCS7TypicalsAPC.pdl var ({_short(apc)}): iç prosedürde V8.2.1 adımında silinir.", severity=L))
    return out


def os_opc(c, an):
    hits = [f"{o.info.name}: {', '.join(o.opc)}" for o in an.os_projects if o.opc]
    if not hits:
        return []
    return [_f(c, "OPC konfigürasyonu: " + _short(hits, 5) + ". Harici OPC client'lar kontrol edilmeli.")]


def os_po(c, an):
    if not an.os_projects:
        return []
    return [_f(c, "Update sonrası OS RT PO sayısı artabilir; mevcut PO lisansı ve kullanımı kontrol edilmeli.")]


def os_volume(c, an):
    if not an.os_projects:
        return []
    ref = [o for o in an.os_projects if o.in_es] or an.os_projects
    pics = sum(o.pictures.get("custom", 0) for o in ref)
    scr = sum(len(o.scripts) for o in ref)
    return [_f(c, f"ES'teki {len(ref)} OS projesinde {pics} custom picture, {scr} VBS script. CCMigrator migration saatler sürebilir.")]


def wincc_diff(c, an):
    if not an.wincc:
        raise NotChecked("WinCC Configuration Studio export'u yok (Tag Management / Alarm Logging -> Export)")
    out = []
    for d in an.export_diffs:
        parts = []
        if d.conn_pairs:
            parts.append("aynı AS'e farklı adlı named connection'lar (beklenen): "
                         + _short([f"{a}: {x}↔{y}" for a, x, y in d.conn_pairs], 6))
        if d.conn_only_a or d.conn_only_b:
            parts.append(f"connection sadece {d.a}'de: {_short(d.conn_only_a, 5) or '-'}; sadece {d.b}'de: "
                         f"{_short(d.conn_only_b, 5) or '-'}")
        if d.n_tags_only_a or d.n_tags_only_b:
            parts.append(f"tag sadece {d.a}'de {fmt_num(d.n_tags_only_a)} ({_short([f'{k} ×{v}' for k, v in d.tags_only_a.most_common(4)], 4)}), "
                         f"sadece {d.b}'de {fmt_num(d.n_tags_only_b)}")
        if d.tags_changed:
            parts.append(f"connection/adres farkı {len(d.tags_changed)} tag")
        if d.n_alarms_only_a or d.n_alarms_only_b:
            parts.append(f"alarm sadece {d.a}'de {fmt_num(d.n_alarms_only_a)} (en çok: "
                         f"{_short([f'{k} ×{v}' for k, v in d.alarms_only_a.most_common(3)], 3)}), sadece {d.b}'de {fmt_num(d.n_alarms_only_b)}")
        if d.alarm_text_diff:
            parts.append(f"ortak mesajlarda metin farkı {len(d.alarm_text_diff)}")
        if d.alarm_class_diff:
            parts.append(f"class farkı {len(d.alarm_class_diff)}")
        if parts:
            out.append(_f(c, f"{d.a} ↔ {d.b} WinCC konfigürasyonu: " + "; ".join(parts) + ".",
                          [f for w in (an.wincc.get(d.a), an.wincc.get(d.b)) if w for f in w.files]))
    for d in an.export_diffs:
        for side, cnt in ((d.a, d.diag_only_a), (d.b, d.diag_only_b)):
            if cnt:
                out.append(_f(c, f"Sadece {side}'de olan area'sız modül/kanal diagnostic mesajları (@(n) chart'ları, #RawEvent): "
                                 f"{fmt_num(sum(cnt.values()))} — " + _short([f"{k} {fmt_num(v)}" for k, v in cnt.most_common()], 6)
                                 + ". Hangi OS'e gittiğini compile sırasındaki AS-OS seçimi belirler; operatör client'larında "
                                   "modül arızası alarmı görünüyor mu kontrol edilmeli.", confidence=Confidence.LOW, severity=L,
                              confirm=f"{side}: area'sız diagnostic mesajlarının hangi OS'e gittiğini compile AS-OS seçiminden ve operatör client'larından kontrol et."))
    return out


def opc_3rd_party(c, an):
    rows = []
    for w in an.wincc.values():
        for cn in w.connections:
            if cn.kind == "opc":
                rows.append(f"{w.name}: {cn.name} ({cn.opc_vendor or 'üretici bilinmiyor'}; {cn.ip or '-'}; "
                            f"{cn.tags + cn.struct_tags} tag)")
    if not rows:
        return []
    only = []
    for d in an.export_diffs:
        oc = {cn.name: cn for w in [an.wincc.get(d.a)] if w for cn in w.connections if cn.kind == "opc"}
        ob = {cn.name: cn for w in [an.wincc.get(d.b)] if w for cn in w.connections if cn.kind == "opc"}
        only += [f"{n} sadece {d.a}" for n in d.conn_only_a if n in oc] + [f"{n} sadece {d.b}" for n in d.conn_only_b if n in ob]
    return [_f(c, "3rd party OPC server bağlantıları: " + _short(rows, 8) + (". " + _short(only, 6) if only else "")
               + ". Hedef versiyonda OPC DA (DCOM) desteği ve server'ların güncelliği kontrol edilmeli.")]


def os_conn_redundancy(c, an):
    has_h = any(any("5H" in (n or o).upper() or "-5H" in o for o, _, n in s.cpus) for s in an.stations)
    out = []
    for w in an.wincc.values():
        for cn in w.connections:
            if cn.kind == "tcpip":
                out.append(_f(c, f"{w.name}: connection '{cn.name}' named connection değil, tek IP'li TCP/IP ({cn.ip}; "
                                 f"{cn.tags + cn.struct_tags} tag)" + (". Projede H-system var: bu bağlantı bir H-system'e "
                                 "gidiyorsa redundant değildir -> named connection'a çevrilmeli." if has_h else "."),
                              confidence=Confidence.LOW, severity=M if has_h else L,
                              confirm=f"{w.name}: '{cn.name}' bağlantısının gittiği AS'in H-system olup olmadığını kontrol et."))
    return out


def sfc_visu(c, an):
    out = []
    fb300 = sum(b.fb_instances.get(300, 0) for b in an.as_folders if "SFC" in b.features)
    for o in an.os_projects:
        s = o.sfc
        if not s or not s.get("present"):
            continue
        w = an.wincc.get(o.info.name)
        if s.get("filled"):
            rng = (f", chart tarihleri {fmt_month(s['first'])} → {fmt_month(s['last'])}"
                   if s.get("first") else "")
            dat = s["files"].get("objects.dat", s["files"].get("OBJECTS.DAT"))
            out.append(_f(c, f"{o.info.name}: SFC görselleştirme verisi var ({s['charts']} chart, {len(s['groups'])} grup{rng}"
                             + (f"; objects.dat {human_size(dat[0])}, {fmt_date(dat[1])}" if dat else "")
                             + (f"; WinCC @SFC_RTS struct tag {w.sfc_struct_tags}" if w and w.sfc_struct_tags else "")
                             + (f"; AS'te FB300 instance {fb300}" if fb300 else "")
                             + "). OS compile'da 'SFC visualization' işaretlenmeli; SFC visualization lisansı kontrol edilmeli.",
                          [f"{o.info.path}/SfcRtBase"]))
    return out


def archives(c, an):
    out = []
    for o in an.os_projects:
        a = o.archives
        if not a:
            continue
        seg = a.get("segments", []) + a.get("alg_tlg", [])
        if seg:
            newest = max(x[2] for x in seg)
            n_alg = sum(1 for x in a["segments"] if "alg" in x[0].lower())
            n_tlg = sum(1 for x in a["segments"] if "tlg" in x[0].lower())
            out.append(_f(c, f"{o.info.name}: arşiv segmentleri ALG {n_alg} / TLG {n_tlg}, Alg/Tlg dosyaları "
                             f"{len(a['alg_tlg'])}; en yeni {fmt_month(newest)}. Güncel runtime arşivi backup'ta "
                             "olmayabilir; arşivin taşınıp taşınmayacağı kararlaştırılmalı.", [o.info.path], severity=L))
        mdf, ldf = a.get("main_mdf"), a.get("main_ldf")
        if mdf and ldf and mdf[0] > 0 and ldf[0] / mdf[0] > 2:
            out.append(_f(c, f"{o.info.name}: SQL log dosyası büyük: {o.info.name}.ldf {human_size(ldf[0])}, .mdf "
                             f"{human_size(mdf[0])} (oran {ldf[0] / mdf[0]:.1f}). Migration öncesi log shrink / backup "
                             "planlanmalı.", [o.info.path]))
    return out


# ---------------------------------------------------------------------------
# Tutarlılık
# ---------------------------------------------------------------------------

def cons_es_server(c, an):
    if not an.os_diffs:
        raise NotChecked("karşılaştırılacak OS proje çifti yok (ENG+SRV projesi veya OS PC'den wincproj kopyası bulunamadı)")
    out = []
    for d in an.os_diffs:
        oa, ob = d.relevant(d.only_a), d.relevant(d.only_b)
        na, nb = d.relevant(d.newer_a), d.relevant(d.newer_b)
        if not (oa or ob or na or nb):
            continue
        a, b = d.a_label, d.b_label
        parts = []
        if ob:
            parts.append(f"sadece {b}'de {len(ob)}: {_short(_base(ob), 6)}")
        if nb:
            parts.append(f"{b}'de daha yeni {len(nb)}: {_short(_base(nb), 6)}")
        if oa:
            parts.append(f"sadece {a}'de {len(oa)}: {_short(_base(oa), 4)}")
        if na:
            parts.append(f"{a}'de daha yeni {len(na)}")
        if d.kind == "os_pair":
            # ENG ayrı ve tam bir OS'tir (farklı connection'lar); master/kopya değil -> online değişiklik yorumu yapılmaz
            text = (f"{a} ↔ {b}: iki OS projesi ayrışmış — " + "; ".join(parts)
                    + f". {b} operatörlerin kullandığı proje; iki proje de taşınacak mı ve farklar gözden geçirilmeli.")
            sev = M
        else:
            text = (f"{d.a.rsplit('/', 1)[-1]} (ES) ↔ {b} (OS PC kopyası): " + "; ".join(parts)
                    + f". {b}'de daha yeni / sadece {b}'de olanlar ES'e alınmamış değişiklik içerir; hangisinin güncel "
                      "olduğu kontrol edilmeli.")
            sev = H if (nb or ob) else M
        out.append(_f(c, text, [d.a, d.b], severity=sev))
    return out


def _base(lst):
    return [x.rsplit("/", 1)[-1] for x in lst]


def cons_clients(c, an):
    if len(an.client_groups) < 2:
        return []
    ref = next(g for g in an.client_groups if g.is_reference)
    lines = []
    for g in an.client_groups:
        if g.is_reference:
            continue
        lines.append(f"{_short(_base(g.members), 4)}: +{len(g.only_in_group)} / -{len(g.missing_in_group)} dosya "
                     f"(ör. {_short(_base(g.only_in_group), 3) or '-'})")
    return [_f(c, f"{len(an.client_groups)} farklı client içeriği. Referans: {_short(_base(ref.members), 4)}. " + " | ".join(lines),
               )]


def cons_backups(c, an):
    out = []
    for b in an.backups:
        out.append(_f(c, f"{b.name}: {len(b.paths)} kopya ({', '.join(f'{p} [{t}]' for p, t in zip(b.paths, b.newest))}). "
                         f"Dosya tarihine göre en güncel: {b.newest_path}", b.paths))
    return out


# ---------------------------------------------------------------------------
# Kural önerilerinden eklenen kontroller (A/B/C birleşimi). Güven: kaynak V10.0 SP2 doküman ise KANIT,
# V8.1/V9.1 dönemi doküman veya eşleme/yorum içeriyorsa ÇIKARIM (Confidence.LOW).
# ---------------------------------------------------------------------------
APL_README = "[5] APL Readme V10.0 SP2"
OLD_UPD = "[6] Software update without new functions (V8.1 dönemi)"


def _norm_mlfb(s: str) -> str:
    return re.sub(r"[\s\-]", "", (s or "").upper())


def _fw_tuple(fw: str):
    m = re.match(r"\s*V?(\d+)\.(\d+)(?:\.(\d+))?", fw or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)) if m else None


def _inventory(an):
    """(station, MLFB, FW, adet) — HW export / .s7h taramasından."""
    for s in an.stations:
        for (order, fw), n in s.inventory.items():
            yield s, order, fw, n


def _mlfb_hits(an, wanted: set) -> dict:
    """{normalize MLFB: [(station, order, fw, n)]} (istenen MLFB'ler)."""
    out: dict = {}
    for s, order, fw, n in _inventory(an):
        k = _norm_mlfb(order)
        if k in wanted:
            out.setdefault(k, []).append((s, order, fw, n))
    return out


def _fmt_hits(hits) -> str:
    return _short(f"{o} {fw} ×{n} ({s.name})".replace("  ", " ") for s, o, fw, n in hits)


def hw_diag_repeater(c, an):
    hits = _mlfb_hits(an, {"6ES79720AB000XA0"}).get("6ES79720AB000XA0")
    if not hits:
        return []
    return [_f(c, "Diagnostic repeater 6ES7 972-0AB00-0XA0 PCS 7 V6.0 ile gelen fonksiyonları desteklemez (AB01 destekler): "
                  + _fmt_hits(hits) + ".", [h[0].source for h in hits[:1]], scope=hits[0][0].name)]


def _note_hits(an, prefix: str):
    return [m for m in an.hw_matches if m.kind == "modül" and (m.note or "").startswith(prefix)]


def hw_cpu_pre_0499(c, an):
    hits = _note_hits(an, "21.14")
    if not hits:
        return []
    return [_f(c, "CPU prior to 04/99 (PCS 7 V4.02'ye kadar): Released Modules listesinde var ama driver design V5.0 ve "
                  "üstüne geçilemez -> CPU değişimi gerekir: " + _short(f"{m.order} ×{m.count} ({', '.join(m.stations)})"
                                                                         for m in hits)
                  + ". HW_RELEASED bunu 'listede' sayar, bu yüzden ayrıca raporlanır.", [an.released_list],
               scope=hits[0].stations[0] if hits[0].stations else "")]


def hw_cpu_ext_driver_fw(c, an):
    bad = []
    for m in _note_hits(an, "21.12") + _note_hits(an, "21.13"):
        t = _fw_tuple(m.fw)
        if t and t < (3, 0, 0):
            bad.append(m)
    if not bad:
        return []
    return [_f(c, "Extended driver design (PCS 7 V5.2) için CPU FW >= V3.0 gerekir; FW eski: "
                  + _short(f"{m.order} {m.fw} ({', '.join(m.stations)})" for m in bad)
                  + ". FW update veya CPU değişimi, sonra driver generator + complete compile.", [an.released_list])]


def hw_cpu_int_pn(c, an):
    hits = _mlfb_hits(an, {"6ES74143EM050AB0", "6ES74163ER050AB0"})
    if not hits:
        return []
    allh = [h for v in hits.values() for h in v]
    return [_f(c, "CPU 414-3EM05 / 416-3ER05: internal PROFINET interface PCS 7 ile kullanıma released değil: " + _fmt_hits(allh)
                  + ". Internal PN interface kullanılıyorsa harici CP / CPU değişimi gerekir.",
               [allh[0][0].source], Confidence.LOW, scope=allh[0][0].name,
               confirm=f"{allh[0][0].name}: CPU'nun internal PN interface'inin kullanılıp kullanılmadığını HW Config'ten kontrol et.")]


ET200SP_IM_MLFB = {"6ES71346TD000CA1", "6ES71346JF000CA1", "6ES71936AP200AA0", "6ES71936AP400AA0"}
ET200SP_NOT_DPHF = {"6ES71346PA000BD0", "6ES71326HD000BB0"}


def hw_et200sp_im(c, an):
    h1 = _mlfb_hits(an, ET200SP_IM_MLFB)
    h2 = _mlfb_hits(an, ET200SP_NOT_DPHF)
    out = []
    srcs = [h[0][0].source for h in list(h1.values()) + list(h2.values())][:1]
    if h1:
        allh = [h for v in h1.values() for h in v]
        out.append(_f(c, "ET 200SP modül / bus adapter IM FW şartı: AI HART HF / AI RTD/TC HF modülleri ve bus adapter "
                         "6ES7 193-6AP20/AP40 için IM155-6 PN HF FW >= V3.1 (bus adapter: HW >= V3) gerekir: " + _fmt_hits(allh)
                         + ".", srcs, Confidence.LOW, scope=allh[0][0].name,
                      confirm=f"{allh[0][0].name}: ET 200SP modüllerinin bağlı olduğu IM155-6 PN HF tipini ve FW'sini HW Config'ten kontrol et."))
    if h2:
        allh = [h for v in h2.values() for h in v]
        out.append(_f(c, "6ES7 134-6PA00-0BD0 / 6ES7 132-6HD00-0BB0 IM155-6DP HF üzerinde released değildir: " + _fmt_hits(allh)
                         + ".", srcs, Confidence.LOW, scope=allh[0][0].name,
                      confirm=f"{allh[0][0].name}: bu modüllerin bağlı olduğu IM tipini HW Config'ten kontrol et."))
    return out


def hw_unsupported_cp(c, an):
    pat = re.compile(r"CP\s?(1413|1613|5412)", re.I)
    out = []
    for s in an.stations:
        hit = sorted({m.group(0).upper().replace("  ", " ") for m in pat.finditer(s.station_text or "")})
        if hit:
            out.append(_f(c, f"{s.name}: eski dönem (V8.1) dokümanında desteklenmeyen CP: {', '.join(hit)}. Hedef versiyon için "
                             "Released Modules ile kontrol edilmeli; PROFIBUS plant bus desteklenmez (sadece Industrial Ethernet).",
                          [s.source], Confidence.LOW, scope=s.name,
                          confirm=f"{s.name}: {', '.join(hit)} için güncel Released Modules listesini kontrol et."))
    return out


def _is_410h(order: str) -> bool:
    return bool(re.match(r"6ES7 ?410-5H", order or "", re.I))


def hw_cpu410_fw_tcir(c, an):
    bad, unk = [], []
    for s in an.stations:
        for order, fw, name in s.cpus:
            if not _is_410h(order):
                continue
            t = _fw_tuple(fw)
            if t is None:
                unk.append(f"{s.name}: {order}")
            elif t < (8, 2, 0):
                bad.append(f"{s.name}: {order} {fw}")
    out = []
    if bad:
        out.append(_f(c, "CPU 410-5H FW < V8.2: Basis Library TCiR ile güncellenemez, AS STOP gerekir: " + _short(bad)
                         + ". FW >= V8.2'ye yükseltme veya AS STOP penceresi.", [BASIS_README + ", 5.2"], scope=bad[0].split(":")[0]))
    if unk:
        out.append(_f(c, "CPU 410-5H FW okunamadı: " + _short(unk), [], Confidence.LOW,
                      confirm=f"CPU 410-5H FW'sini ({_short(unk, 3)}) HW Config'ten oku; TCiR için FW >= V8.2 olmalı."))
    return out


def hw_cpu_rt_sfc78(c, an):
    out = []
    for b in an.as_folders:
        if not any(n.upper() == "CPU_RT" for n in b.block_names):
            continue
        for s in (x for x in an.stations if x.project == b.info.project):
            for order, fw, name in s.cpus:
                t = _fw_tuple(fw)
                h = bool(re.match(r"6ES7 ?41\d-\dH", order or "", re.I))
                if t and ((h and t < (4, 5, 0)) or (not h and t < (5, 0, 0))):
                    out.append(_f(c, f"{b.as_label}: CPU_RT var, CPU {order} {fw}: load display (SFC 78) standart CPU için FW >= V5.0, "
                                     "H-CPU için >= V4.5 gerektirir; eski FW'de sadece 'Stop notification on overload' çalışır.",
                                  [b.info.dbf, s.source], scope=b.as_label))
    return out


def hw_apl_s7400_only(c, an):
    out = []
    for b in an.as_folders:
        if not ({"APL", "Basis"} & set(b.features)):
            continue
        for s in (x for x in an.stations if x.project == b.info.project):
            odd = sorted({o for o, _, _ in s.cpus if not re.match(r"6ES7 ?4\d\d-", o or "")})
            if odd:
                out.append(_f(c, f"{b.as_label}: APL / Basis block'ları sadece S7-400 AS için tasarlanmıştır; station {s.name} CPU: "
                                 + ", ".join(odd) + " (S7-400 değil). F uygulamaya uygun değildir.",
                              [b.info.dbf, s.source], Confidence.LOW, scope=b.as_label,
                              confirm=f"{b.as_label}: APL / Basis block'ları S7-400 dışı CPU ({', '.join(odd)}) ile çalışıyor; CPU tipini HW Config'ten kontrol et."))
    return out


def hw_ff_ab7000(c, an):
    out = []
    for s in an.stations:
        txt = (s.station_text or "") + " " + " ".join(s.gsd)
        if "AB7000" in txt.upper():
            out.append(_f(c, f"{s.name}: Profibus Slave AB7000 arkasında FF field device (ilk uygulama aşaması) V10 APL'de artık "
                             "desteklenmiyor.", [s.source], Confidence.LOW, scope=s.name,
                          confirm=f"{s.name}: AB7000 slave arkasında FF field device olup olmadığını HW Config'ten kontrol et."))
    return out


def hw_discontinued(c, an):
    hits = [m for m in an.hw_matches if m.kind == "modül" and m.discontinued]
    if not hits:
        return []
    return [_f(c, f"{len(hits)} modül tipinde Released Modules listesinde discontinuation tarihi var (hâlâ desteklenir, yedek parça / "
                  "lifecycle planı gerekir): " + _short([f"{m.order} (disc. {m.discontinued}; {', '.join(m.stations)})" for m in hits], 6),
               [an.released_list])]


def hw_as_rtx(c, an):
    out = []
    for s in an.stations:
        t = s.station_text or ""
        if re.search(r"BOX\s*RTX", t, re.I) or not re.search(r"WinAC\s*RTX|WinLC\s*RTX|AS\s*RTX", t, re.I):
            continue
        out.append(_f(c, f"{s.name}: PC tabanlı AS (WinLC / WinAC RTX). Manual 9.3.4: HW Config'te AS versiyonu 3.3 veya eskiyse "
                         "WinLC RTX V4.6+'ya yükseltilir (PC'de WinAC RTX >= V4.6 şart). Bu station 'BOX RTX' mi (update edilemez) "
                         "yoksa 'AS RTX' mi, manual açıkça eşlemiyor.", [s.source, f"{SW_UPDATE}, 4.1"],
                      Confidence.LOW, scope=s.name,
                      confirm=f"{s.name}: PC tabanlı AS'in 'BOX RTX' mi 'AS RTX' mi olduğunu müşteriden teyit et (BOX RTX update edilemez)."))
    return out


def lib_reserved_numbers(c, an):
    out = []
    for b in an.as_folders:
        clash = []
        weak = False   # header'sız / author'sız block Siemens standart olabilir (bilinen yanlış pozitif) -> ÇIKARIM
        for nr in (245, 246, 300):
            name, lib, author = b.fb_library.get(nr, ("", "", ""))
            if (nr in b.fb_library) and lib != "SFC system" and (author or "").upper() != "ES_SFC":
                clash.append(f"FB{nr} {name or '(header yok)'} ({author or 'author yok'})")
                weak = weak or not (name and author)
        if clash:
            out.append(_f(c, f"{b.as_label}: SFC için ayrılmış numaralarda SFC system block'u olmayan block var: " + ", ".join(clash)
                             + ". FB245/246/300 ve FC240…250 yeniden adlandırılamaz; aynı numara/isimdeki user block'lar SFC "
                               "kullanılmadan önce rename edilmeli.", [b.info.dbf],
                         Confidence.LOW if weak else Confidence.HIGH, scope=b.as_label,
                         confirm=f"{b.as_label}: {', '.join(clash)} block'larının Siemens standart mı custom mu olduğunu kontrol et."))
        fcs = sorted(k for k in b.code_len if k.startswith("FC") and k[2:].isdigit() and 240 <= int(k[2:]) <= 250)
        if fcs and "SFC" not in b.features:
            out.append(_f(c, f"{b.as_label}: {', '.join(fcs)} SFC için ayrılmış aralıkta (FC240…250) ama SFC system library "
                             "bulunamadı.", [b.info.dbf], Confidence.LOW, scope=b.as_label,
                         confirm=f"{b.as_label}: {', '.join(fcs)} block'larının custom FC mi SFC kalıntısı mı olduğunu kontrol et."))
    return out


def lib_legacy_author(c, an):
    pat = re.compile(r"^(DRIVER|COMM)(60|70)$", re.I)
    out = []
    for b in an.block_folders:
        hits = sorted({a for libs in b.libraries.values() for a in libs if pat.match(a)})
        if hits:
            out.append(_f(c, f"{b.as_label}: eski PCS 7 library author'ları ({', '.join(hits)}): master data library güncellenmeden "
                             "önce APL / Basis karşılığına taşınmalı.", [b.info.dbf],
                          Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label}: {', '.join(hits)} author'lu block'ların hangi eski library'den geldiğini kontrol et."))
    return out


def blk_pa_cpu(c, an):
    return [_f(c, f"{b.as_label}: PA_CPU block'u var; Update Block Types ile otomatik güncellenmez, CFC library'den block "
                  "folder'a elle kopyalanmalı.", [b.info.dbf], scope=b.as_label)
            for b in an.as_folders if any(n.upper() == "PA_CPU" for n in b.block_names)]


def lib_apl_multi_as(c, an):
    v8 = {v: a for v, a in _lib_versions(an, "APL").items() if v.startswith("V8")}
    n_as = len([b for b in an.as_folders if b.counts])
    if not v8 or n_as < 2 or not an.os_projects:
        return []
    return [_f(c, f"APL V8.x block'lı AS: {_short(sorted({x for a in v8.values() for x in a}))}; projede {n_as} AS ve "
                  f"{len(an.os_projects)} OS projesi var. Bir OS birden fazla AS'ye atanmışsa her AS için sadece APL V9.0.x ve "
                  "üzeri block'lar konfigüre edilebilir.", [],
               Confidence.LOW,
               confirm="OS-AS atamasını (bir OS'in birden fazla AS'e atanıp atanmadığını) OS compile wizard ayarlarından kontrol et.")]


CHECKS: list[Check] = [
    # --- Hardware ---
    Check("HW_RELEASED", "Hardware uyumluluğu", "Released Modules listesinde bulunamayan MLFB/FW", H, RELEASED, hw_released),
    Check("HW_F_EXPORT_MISSING", "F-I/O HW export", "F-block/F-driver var ama HW export'ta F-I/O yok", H, "-", hw_f_export_missing),
    Check("HW_GSD_3RD_PARTY", "3rd party GSD", "3rd party GSD cihazlar", M, "-", hw_gsd),
    Check("HW_CPU_PRE_0499", "CPU (04/99 öncesi)", "CPU prior to 04/99: listede ama V5.0+ driver design'a geçilemez", H,
          f"{RELEASED}, 21.14", hw_cpu_pre_0499),
    Check("HW_CPU_EXT_DRIVER_FW", "CPU FW (driver design)", "Extended driver design için CPU FW >= V3.0", M,
          f"{RELEASED}, 21.12 / 21.13", hw_cpu_ext_driver_fw),
    Check("HW_CPU_INT_PN", "CPU internal PN", "CPU 414-3EM05 / 416-3ER05 internal PROFINET released değil", M,
          f"{RELEASED}, 21.9", hw_cpu_int_pn),
    Check("HW_ET200SP_IM", "ET 200SP IM şartları", "ET 200SP modül / bus adapter için IM155 FW şartı ve DP HF kısıtı", M,
          f"{RELEASED}, 12 (ET 200SP)", hw_et200sp_im),
    Check("HW_UNSUPPORTED_CP", "Desteklenmeyen CP", "CP 1413 / CP 1613 / CP 5412 (V8.1 dönemi dokümanı)", M,
          f"{OLD_UPD}, 5.2.7", hw_unsupported_cp),
    Check("HW_DIAG_REPEATER", "Diagnostic repeater", "Diagnostic repeater 6ES7 972-0AB00 -> AB01", L,
          f"{SW_UPDATE}, 7.4", hw_diag_repeater),
    Check("HW_AS_RTX", "AS RTX (WinLC RTX)", "PC tabanlı AS (WinLC / WinAC RTX): V4.6 adımları, BOX RTX ayrımı teyit", M,
          f"{SW_UPDATE}, 9.3.4", hw_as_rtx),
    Check("HW_CPU410_FW_TCIR", "CPU 410-5H FW (TCiR)", "CPU 410-5H FW < V8.2: Basis TCiR yok", M,
          f"{BASIS_README}, 5.2", hw_cpu410_fw_tcir),
    Check("HW_CPU_RT_SFC78", "CPU_RT load display", "CPU_RT yük göstergesi (SFC 78) için CPU FW şartı", L,
          f"{BASIS_README}, 5.2", hw_cpu_rt_sfc78),
    Check("HW_APL_S7400_ONLY", "APL / Basis CPU tipi", "APL / Basis block'ları sadece S7-400 AS için", M,
          f"{APL_README}, 6", hw_apl_s7400_only),
    Check("HW_FF_AB7000", "FF / AB7000", "Profibus Slave AB7000 arkasında FF field device desteklenmiyor", M,
          f"{APL_README}, 6", hw_ff_ab7000),
    Check("HW_DISCONTINUED", "Discontinued modüller", "Released Modules'ta discontinuation tarihi olan modüller", L,
          f"{RELEASED}, Appendix A.1", hw_discontinued),
    Check("AS_STOP_NO_TCIR", "AS STOP", "Basis Library update TCiR ile yapılamıyor (410-5H değil)", L, BASIS_README, as_stop),
    # --- Block / library ---
    Check("LIB_APL_V8", "APL library update", "APL V8.x block'ları: library update zorunlu", H, f"{SW_UPDATE}, 9.10.4", lib_apl_v8),
    Check("LIB_APL_MULTI_AS", "APL (OS çok AS)", "OS birden fazla AS'ye atanmışsa her AS APL >= V9.0.x olmalı", H,
          f"{SW_UPDATE}, 4.3", lib_apl_multi_as),
    Check("LIB_RESERVED_NUMBERS", "SFC ayrılmış numaralar", "FB245/246/300, FC240-250: SFC için ayrılmış, custom block çakışması", H,
          f"{SW_UPDATE}, 9.5.15", lib_reserved_numbers),
    Check("LIB_LEGACY_AUTHOR", "Eski library author'ları", "Eski PCS 7 (V6/V7.0) library block'ları (DRIVER60/70, COMM60/70)", M,
          f"{SW_UPDATE}, 9.5.11", lib_legacy_author),
    Check("BLK_PA_CPU_MANUAL", "PA_CPU", "PA_CPU otomatik güncellenmez, elle kopyalanır", L, f"{SW_UPDATE}, 9.5.15", blk_pa_cpu),
    Check("LIB_MIXED_VERSIONS", "Karışık library versiyonları", "Aynı library'nin karışık versiyonları", M,
          f"{SW_UPDATE}, 9.5.2 / 8.7", lib_mixed),
    Check("LIB_PCS7_V71", "PCS 7 Library V7.1", "PCS 7 Library V7.1 block'ları", M, f"{SW_UPDATE}, 8.5", lib_v71),
    Check("LIB_LOGIC_MATRIX", "Logic Matrix", "Logic Matrix: library update zorunlu", H, f"{SW_UPDATE}, 9.9.4", lib_lm),
    Check("LIB_SFC", "SFC", "SFC system block'ları elle güncellenmeli", M, f"{SW_UPDATE}, 9.5", lib_sfc),
    Check("LIB_F_SYSTEM", "F-System", "F-System (Failsafe Blocks, F faceplate'leri)", H, f"{SW_UPDATE}, 9.5.17", lib_f),
    Check("LIB_MODBUS_TCP", "Modbus TCP", "Modbus TCP / Siemens add-on block'ları", M, "-", lib_modbus),
    Check("LIB_MASTERDATA_DELETE", "Master data library", "OB_DIAG / OR_M_16 / OR_M_32 silinmeli", L, f"{SW_UPDATE}, 4.3", lib_masterdata),
    Check("LIB_INTERFACE", "Interface değişiklikleri", "V10'da interface'i değişen APL/Basis block tipleri", M,
          "APL / Basis Library Readme V10.0 SP2", lib_interface),
    Check("IM_DRV", "High-precision time stamping", "IM_DRV block'ları update öncesi taşınmalı", M, f"{SW_UPDATE}, 6.1", im_drv),
    Check("HW_BOX_RTX", "BOX RTX", "PCS 7 BOX RTX update edilemez", H, f"{SW_UPDATE}, 4.1", box_rtx),
    Check("LIB_STD_LIB", "Eski Standard Library", "PCS 7 Standard Library (APL öncesi) block'ları", H, f"{SW_UPDATE}, 8.5", lib_std),
    Check("AS_SIZE", "AS büyüklüğü", "Diğerlerinden belirgin büyük AS (compile/test süresi)", M, "-", as_size),
    Check("LICENSES", "Lisanslar", "Kademeli upgrade paketleri ve opsiyon lisansları", M, f"{SW_UPDATE}, 4.3", licenses),
    Check("CAS_PH", "Arşiv (CAS / PH)", "CAS desteklenmiyor, PH/IS OS gereksinimi", M,
          f"{SW_UPDATE}, 4.2 / 4.3 / 9.8.2", cas_ph),
    Check("BLK_CUSTOM", "Custom block'lar", "Custom block'lar (CFC kontrolü gerekli)", M, "-", blk_custom),
    Check("BLK_UNUSED", "Kullanılmayan block'lar", "Instance'sız custom/library FB'ler", L, "-", blk_unused),
    Check("BLK_SYMBOL_MISMATCH", "Symbol ↔ block", "Symbol'de olup block'u olmayan block'lar", M, "-", blk_symbol),
    Check("PROJ_MIN_VERSION", "Proje versiyonu", "Proje en az PCS 7 V7.1 SP4 olmalı", H, f"{SW_UPDATE}, 4.3",
          proj_min_version),
    Check("BLK_FC_SIZE", "FC 64 KB sınırı", "Runtime group FC'leri 64 KB sınırına yakın (MC5LEN)", M, "-", blk_fc_size),
    Check("BLK_KNOW_HOW", "Know-how protection", "Know-how protected block'lar (SUBBLK PASSWORD = 3)", M, "-",
          blk_know_how),
    Check("COMM_STD", "Haberleşme block'ları", "TCON/TSEND/BSEND/PUT/GET/Modbus… kullanımı (parametreler VERİ YOK)", M, "-",
          comm_std),
    Check("COMM_AS_AS", "AS-AS haberleşme", "AS-AS / multiproject'ler arası haberleşme", M, "-", comm_as_as),
    # --- OS ---
    Check("OS_CUSTOM_TYPICALS", "Custom typicals", "Custom picture object template'leri", M, f"{SW_UPDATE}, 9.6.4", os_typicals),
    Check("OS_OPC", "OPC", "OPC konfigürasyonu / harici OPC client", M, "-", os_opc),
    Check("OS_PO_INCREASE", "PO lisansı", "Update sonrası OS RT PO sayısı artabilir", L, f"{SW_UPDATE}, 4.3", os_po),
    Check("OS_MIGRATION_VOLUME", "OS migration", "OS migration hacmi", L, f"{SW_UPDATE}, 9.2.2", os_volume),
    # --- Tutarlılık (ayrı analiz maddesi) ---
    Check("CONS_ES_SERVER", "ENG / SRV / client tutarlılığı", "OS projeleri arası (ENG↔SRV1, ES↔OS PC kopyası) farklar",
          M, "-", cons_es_server),
    Check("WINCC_DIFF", "WinCC tag / alarm farkları", "ENG ↔ SRV1 connection, tag, alarm farkları (Configuration Studio export)",
          M, "-", wincc_diff),
    Check("OPC_3RD_PARTY", "3rd party OPC", "3rd party OPC server bağlantıları (ProgID'den üretici)", M, "-", opc_3rd_party),
    Check("OS_CONN_REDUNDANCY", "OS bağlantısı", "H-system'e tek IP'li TCP/IP connection (redundant değil)", M, "-",
          os_conn_redundancy),
    Check("SFC_VISU", "SFC görselleştirme", "SfcRtBase/ChartLst: SFC görselleştirme kullanımı", L, "-", sfc_visu),
    Check("ARCHIVES", "Arşivler", "Arşiv segmentleri ve SQL log boyutu", L, "-", archives),
    Check("CONS_CLIENTS", "Client tutarlılığı", "Client'lar arası içerik farkları", M, "-", cons_clients),
    Check("CONS_BACKUP_DATES", "Farklı tarihli backup'lar", "Aynı projenin farklı tarihli kopyaları", M, "-", cons_backups),
]


def get_check(check_id: str) -> Check:
    for c in CHECKS:
        if c.id == check_id:
            return c
    raise KeyError(check_id)


def run_checks(an) -> None:
    for c in CHECKS:
        if c.func is None:
            an.not_checked.append((c.id, "henüz implement edilmedi"))
            continue
        try:
            an.findings.extend(c.func(c, an))
        except NotChecked as e:
            an.not_checked.append((c.id, str(e)))
        except Exception as e:  # noqa: BLE001  - bir kontrol hatası raporu durdurmaz
            an.not_checked.append((c.id, f"hata: {e}"))
    order = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}
    # BLOCKER > Yüksek > Orta > Düşük; aynı önemde KANIT önce (stabil sıralama: CHECKS sırası korunur -> deterministik)
    an.findings.sort(key=lambda f: (not f.blocking, order[f.severity], f.confidence != Confidence.HIGH))
    for i, f in enumerate(an.findings, 1):
        f.fid = f"F-{i:03d}"


# ---------------------------------------------------------------------------
# Aksiyon + sorumlu (rapor kalitesi R3.4: her BLOCKER / RİSK'in aksiyonu olmalı). Kısa, etken cümle.
# Sorumlu: Siemens (bizim iş kalemi) / Müşteri (bilgi / karar / şifre) / Siemens + Müşteri
# ---------------------------------------------------------------------------
ACTIONS: dict[str, tuple[str, str]] = {
    "HW_RELEASED": ("Listede olmayan MLFB/FW için Released Modules Excel listesi (SIOS) ve Compatibility Tool'dan teyit al "
                    "(manual ile Excel farklı olabilir; SIPLUS modülün standart muadili aranır; halef modül spare-part uyumlu "
                    "modda kullanılabilir); gerekiyorsa değişim planla.", "Siemens"),
    "HW_F_EXPORT_MISSING": ("HW Config export'unu S7 F Configuration Pack kurulu PC'den al, F-I/O listesini doğrula.", "Siemens + Müşteri"),
    "HW_GSD_3RD_PARTY": ("GSD dosyalarını projeden V10 ES'e kur; üreticiden V10 uyumunu teyit et.", "Siemens"),
    "AS_STOP_NO_TCIR": ("Library update için AS STOP penceresini müşteriyle planla; 410-5H dışında delta yeteneği korunacaksa eski "
                        "APL block'larında kalma seçeneğini (V10 yeni özellikleri olmadan) müşteriyle değerlendir.", "Müşteri"),
    "LIB_APL_V8": ("Dry-run'da APL update + Update Block Types + entire program compile yap.", "Siemens"),
    "LIB_MIXED_VERSIONS": ("Library update'te tüm block'ları tek versiyona getir (bir station'a tek PCS 7 versiyonunun block'ları "
                           "yüklenebilir); farklı versiyonlu tipleri listele, uyumu Compatibility Tool ile doğrula.", "Siemens"),
    "LIB_PCS7_V71": ("V7.1 block'ları için Library V7.1 SP3 Upd4 + Faceplates V7.1 SP3 Upd1 kur veya APL'e geçiş kararı al.", "Siemens + Müşteri"),
    "LIB_LOGIC_MATRIX": ("Kullanılıyorsa library update planla; kullanılmıyorsa kaldırma kararını müşteriyle al.", "Siemens + Müşteri"),
    "LIB_SFC": ("Güncel SFC system block'larını kopyala, complete compile yap; interface değişen SFC type'ları da güncelle.", "Siemens"),
    "LIB_F_SYSTEM": ("F program şifresini ve safety acceptance planını müşteriden al (collective signature değişir -> re-validation); "
                     "S7 F Systems sürümünü teyit et.", "Müşteri"),
    "LIB_MODBUS_TCP": ("Modbus TCP add-on'un V10 sürümünü ve lisansını teyit et.", "Siemens"),
    "LIB_MASTERDATA_DELETE": ("Library update öncesi master data'dan OB_DIAG / OR_M_16 / OR_M_32'yi sil.", "Siemens"),
    "LIB_INTERFACE": ("Interface'i değişen tipler için pin bağlantılarını dry-run'da kontrol et.", "Siemens"),
    "IM_DRV": ("IM_DRV block'larını update öncesi system chart'tan taşı.", "Siemens"),
    "HW_BOX_RTX": ("BOX RTX için yeni donanım / çözüm teklif et.", "Siemens + Müşteri"),
    "HW_AS_RTX": ("RTX tipini (BOX RTX / AS RTX) ve WinLC RTX sürümünü müşteriden teyit et; AS RTX ise [1] 9.3.4 adımlarını planla, "
                  "BOX RTX ise donanım değişimi.", "Siemens + Müşteri"),
    "HW_CPU_PRE_0499": ("CPU'yu V10.0 SP2'de desteklenen CPU ile değiştir (H-CPU ise 410-5H migration planı).", "Siemens + Müşteri"),
    "HW_CPU_EXT_DRIVER_FW": ("CPU FW'yi >= V3.0'a yükselt veya CPU'yu değiştir; driver generator sonrası complete compile.", "Siemens"),
    "HW_CPU_INT_PN": ("Internal PN interface kullanımını teyit et; kullanılıyorsa harici CP 443-1 / CPU değişimi planla.", "Siemens + Müşteri"),
    "HW_ET200SP_IM": ("IM155-6 PN HF FW >= V3.1 olduğunu teyit et veya modülü uygun IM'e taşı.", "Siemens"),
    "HW_UNSUPPORTED_CP": ("PC station CP'lerini Released Modules'a karşı kontrol et; listede yoksa onaylı CP ile değiştir.", "Siemens + Müşteri"),
    "HW_DIAG_REPEATER": ("6ES7 972-0AB00-0XA0'ı AB01 ile değiştirmeyi planla.", "Siemens + Müşteri"),
    "HW_CPU410_FW_TCIR": ("CPU FW'sini >= V8.2'ye yükselt veya library update için AS STOP planla.", "Siemens"),
    "HW_CPU_RT_SFC78": ("CPU FW'sini güncelle veya CPU_RT load display beklentisini düzelt.", "Siemens"),
    "HW_APL_S7400_ONLY": ("S7-400 dışı CPU'daki APL / Basis kullanımını teyit et.", "Siemens"),
    "HW_FF_AB7000": ("AB7000 arkasındaki FF cihazlar için alternatif entegrasyon planla.", "Siemens"),
    "HW_DISCONTINUED": ("Discontinued modüller için yedek parça / lifecycle planı çıkar (upgrade kapsamında değişim gerekmez).", "Müşteri"),
    "LIB_APL_MULTI_AS": ("OS-AS atamasını teyit et; V8.x APL AS'lerini APL V9.0.x+ ile güncelle.", "Siemens"),
    "LIB_RESERVED_NUMBERS": ("Çakışan block'u başka numaraya taşı (symbol table güncelle), sonra SFC convert + complete compile.", "Siemens + Müşteri"),
    "LIB_LEGACY_AUTHOR": ("Eski library block'larını APL / Basis karşılığına taşı veya custom ilan et (block bazlı karar).", "Siemens"),
    "BLK_PA_CPU_MANUAL": ("Her AS'de PA_CPU'yu CFC library'den block folder'a elle kopyala.", "Siemens"),
    "LIB_STD_LIB": ("Eski Standard Library block'ları için V7.1 paketleri veya APL'e geçiş kararı al.", "Siemens + Müşteri"),
    "AS_SIZE": ("Büyük AS için compile / test süresini iş planında ayrı kalem yap.", "Siemens"),
    "LICENSES": ("PCS 7 License Information ve ALM key listesini müşteriden al; upgrade paketlerini belirle.", "Müşteri"),
    "CAS_PH": ("CAS yerine Process Historian geçişini planla; .PCK dosyalarını sil. PH / IS sürümünü teyit et: PH, OS server'lardan "
               "ÖNCE yükseltilir; OS değişirse Windows Server 2019/2022 ve tam backup/restore gerekir.", "Siemens + Müşteri"),
    "BLK_CUSTOM": ("Custom block source'larını iste; dry-run'da compile ve fonksiyon testi yap.", "Siemens + Müşteri"),
    "BLK_UNUSED": ("Instance'sız block'ların gerçekten kullanılmadığını teyit et (multi-instance olabilir).", "Siemens"),
    "BLK_SYMBOL_MISMATCH": ("Symbol table ile block klasörünü SIMATIC Manager'da karşılaştır.", "Siemens"),
    "PROJ_MIN_VERSION": ("Projenin PCS 7 sürümünü teyit et; V7.1 SP4 öncesiyse belgelenmiş geçiş yolu için Siemens desteğine danış.", "Siemens"),
    "BLK_FC_SIZE": ("Büyük runtime group'ları dry-run öncesi böl; compile sonucunu kontrol et.", "Siemens"),
    "BLK_KNOW_HOW": ("Korumalı block'ların şifresini veya üreticinin V10 sürümünü müşteriden iste.", "Müşteri"),
    "COMM_STD": ("Bağlantı parametrelerini (ID, R_ID, IP, port) ve NetPro'yu kontrol et; karşı tarafı teyit et.", "Siemens + Müşteri"),
    "COMM_AS_AS": ("Karşı taraf AS / sistemleri ve haberleşme şeklini müşteriyle teyit et.", "Müşteri"),
    "OS_CUSTOM_TYPICALS": ("Custom typicals'ı picture object update öncesi ayrı ele al; block icon migration aracı "
                           "(@PCS7_Block_Icon_Migration.pdl) indexed property, iç interconnection ve script'leri migrate etmez, elle düzelt.", "Siemens"),
    "OS_OPC": ("Harici OPC client'ları ve bağlantı ayarlarını müşteriden al.", "Müşteri"),
    "OS_PO_INCREASE": ("Mevcut OS RT PO kullanımını ve lisansını teyit et.", "Müşteri"),
    "OS_MIGRATION_VOLUME": ("CCMigrator süresini iş planına ayrı kalem olarak koy.", "Siemens"),
    "CONS_ES_SERVER": ("Hangi OS projesinin baz alınacağını müşteriyle kararlaştır; farkları birleştir.", "Siemens + Müşteri"),
    "WINCC_DIFF": ("ENG ↔ SRV1 farklarını müşteriyle gözden geçir; taşınacak projeyi seç.", "Siemens + Müşteri"),
    "OPC_3RD_PARTY": ("3rd party OPC server'ların V10 / Windows uyumunu üreticiden teyit et.", "Müşteri"),
    "OS_CONN_REDUNDANCY": ("TCP/IP bağlantısını named connection'a çevirmeyi planla.", "Siemens"),
    "SFC_VISU": ("OS compile'da SFC visualization işaretle; lisansı teyit et.", "Siemens"),
    "ARCHIVES": ("Arşivin taşınıp taşınmayacağını müşteriyle kararlaştır.", "Müşteri"),
    "CONS_CLIENTS": ("Farklı client gruplarının amacını müşteriyle teyit et.", "Müşteri"),
    "CONS_BACKUP_DATES": ("Referans alınacak backup'ı müşteriyle kararlaştır.", "Müşteri"),
}


def action_for(check_id: str) -> tuple[str, str]:
    """(aksiyon, sorumlu); tanımsızsa ('', '') -> QA hatası."""
    return ACTIONS.get(check_id, ("", ""))
