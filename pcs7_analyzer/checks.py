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

from . import docrefs
from .fmt import fmt_date, fmt_month, fmt_num
from .model import Confidence, Finding, Severity
from .negative import instance_count_text, instance_tag, zero_text
from .parsers.comm_params import (ST_NO_CONN, ST_NO_PEER, ST_OK, ST_OTHER_PARTNER, ST_PARTNER_UNKNOWN, ST_PEER_ID_OTHER,
                                  ST_PEER_UNREAD)
from .parsers.subblk import lang_name
from .parsers.wincc import archive_manager_summary

SW_UPDATE = "[1] Software update V10.0 SP2"
RELEASED = "[2] Released Modules V10.0 SP2"
BASIS_README = "[3] Basis Library Readme V10.0 SP2"

H, M, L = Severity.HIGH, Severity.MEDIUM, Severity.LOW


REASON_LETTERS = "ABCDEFGHIJKL"       # readiness.REASON_CLASSES anahtarları (DAHİLİ neden sınıfı; kullanıcı çıktısında harf yok)


class NotChecked(Exception):
    """Kontrol veri eksikliği nedeniyle yapılamadı (sebep mesajda). `reason_class` (opsiyonel, A-L): neden kesin biliniyorsa
    dahili sınıf; boşsa tüketici `readiness.classify_reason(metin)` ile türetir. Eski `NotChecked(sebep)` çağrıları aynen çalışır."""

    def __init__(self, reason: str = "", reason_class: str = ""):
        super().__init__(reason)
        if reason_class and reason_class not in REASON_LETTERS:
            raise ValueError(f"bilinmeyen neden sınıfı: {reason_class!r}")
        self.reason = reason
        self.reason_class = reason_class


class ReasonText(str):
    """`an.not_checked` girdisinin sebep metni: sade `str` gibi davranır (2'li tuple tüketicileri değişmez), ek olarak
    `.reason_class` taşır (boş = belirtilmedi)."""
    reason_class: str = ""

    def __new__(cls, text: str, reason_class: str = ""):
        obj = super().__new__(cls, text)
        obj.reason_class = reason_class
        return obj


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


_ABS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/(?:home|tmp|var|usr|Users)/)")


def _src_name(s) -> str:
    """Kaynak sütununda mutlak yol (kullanıcı adı / exe temp klasörü) yazılmaz: yalnız dosya adı. Backup-içi göreli yol aynen."""
    s = str(s)
    if _ABS_PATH.match(s):
        return re.split(r"[\\/]", s.rstrip("\\/"))[-1]
    return s


_REF_PLAIN = re.compile(r"^\[(\d+)\] (.+), (\d+(?:\.\d+)*)$")


def _ref(ref: str) -> str:
    """Manual referansına sayfa ekler: '[1, Bölüm 9.5]' ve '[1] <başlık>, 9.5' biçimleri (docrefs; sayfa yoksa değişmez)."""
    m = _REF_PLAIN.match(ref)
    if m and "s. " not in ref:
        page = docrefs.page_for(m.group(1), m.group(3))
        if page is not None:
            return f"{ref}, s. {page}"
    return docrefs.with_page(ref)


def _f(c: "Check", detail: str, sources=(), confidence=Confidence.HIGH, severity=None, scope="",
       blocking=False, confirm="") -> Finding:
    srcs = [_src_name(s) for s in sources if s] + ([_ref(c.manual_ref)] if c.manual_ref != "-" else [])
    return Finding(c.id, c.topic, severity or c.severity, detail, srcs, confidence, scope, blocking,
                   confirm_action=confirm)


def human_size(n: float) -> str:
    for unit, div in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= div:
            return f"{n / div:.1f} {unit}"
    return f"{int(n)} B"


def _gb(n: float) -> str:
    """Boyut (Windows 'GB' = 1024³ bayt), Türkçe ondalık virgülü: 17,7 GB / 0,37 GB / 512 MB."""
    g = n / 1024 ** 3
    if g >= 1:
        return f"{g:.1f}".replace(".", ",") + " GB"
    if g >= 0.1:
        return f"{g:.2f}".replace(".", ",") + " GB"
    return f"{n / 1024 ** 2:.0f} MB"


def _inst(b, nr) -> int:
    """Etkin instance sayısı (instance DB + multi-instance kullanımı); eski Analysis'te yalnız DB sayısı."""
    eff = getattr(b, "fb_instances_eff", None) or {}
    return eff.get(nr, b.fb_instances.get(nr, 0))


def _short(items, n=8) -> str:
    items = list(items)
    s = ", ".join(items[:n])
    return s + (f" … (+{len(items) - n})" if len(items) > n else "")


# ---------------------------------------------------------------------------
# Hardware
# ---------------------------------------------------------------------------

def _hw_read_stations(an) -> list:
    """HW verisi okunan station'lar (kind='hobject': yalnız varlığı HOBJECT1'den biliniyor, CPU / modül yok)."""
    return [s for s in an.stations if not getattr(s, "hw_unread", False)]


def hw_released(c, an):
    if not _hw_read_stations(an):
        raise NotChecked("HW Config (.cfg / .s7h) bulunamadı", "A")
    if not an.released_list:
        raise NotChecked("data/released_modules_<versiyon>.csv yok", "A")
    out = []
    blocked = [m for m in an.hw_matches if re.search(r"not released|nicht freigegeben|unsupported|desteklenmiyor",
                                                     m.note, re.I)]
    if blocked:
        out.append(_f(c, "Hedef versiyonda desteklenmeyen modüller: " + _short(
            f"{m.order} {m.fw} ×{m.count} ({', '.join(m.stations)}; {m.note})" for m in blocked) + " -> değişim gerekli.",
            [an.released_list], blocking=True))
    fw_unknown = [m for m in an.hw_matches if m not in blocked and m.kind == "modül" and "FW okunamadı" in m.status]
    bad = [m for m in an.hw_matches if m not in blocked and m.kind == "modül" and m not in fw_unknown
           and ("bulunamadı" in m.status or "FW" in m.status)]
    # Aksesuar (ör. H-Sync) bulgu değildir; Hardware tablosundaki V10.0 SP2 sütununda gösterilir.
    bad = [m for m in bad if "aksesuar" not in m.note.lower()]
    if bad:
        def _st(s):    # kullanıcı çıktısında belirsizlik eki yok ('bulunamadı, teyit edilmeli' -> 'bulunamadı')
            return re.sub(r",?\s*teyit (edilmeli|gerekli)", "", str(s)).strip()
        from .mlfb_info import AS_SIDE_CLASSES, HW_CLASSES, hw_class, successor_text
        cls_order = {lab: i for i, (_k, lab, _p) in enumerate(HW_CLASSES)}

        def _line(m):
            st = _st(m.status)
            sx = successor_text(m.order) if st.startswith("bulunamadı") else ""     # kaynaklı halef (Released'ta aynı ürün / csv)
            tail = f"; {sx}" if sx else ""
            why = "" if st.startswith("bulunamadı") else f"{st}; "      # 'bulunamadı' her satırda tekrarlanmaz (başlıkta yazıyor)
            return f"{m.order} {m.fw} ×{m.count} ({why}{', '.join(m.stations)}{tail})".replace("  ", " ")
        by_cls: dict[str, list] = {}
        for m in bad:
            by_cls.setdefault(hw_class(m.order)[1], []).append(m)
        keys = {hw_class(m.order)[0] for m in bad}
        parts = [f"{lab}: {_short([_line(m) for m in ms], 4)}" for lab, ms in sorted(by_cls.items(), key=lambda kv: cls_order.get(kv[0], 99))]
        # Etki türe göre: AS'in kendi donanımı (CPU / CP / IM / I/O) Yüksek; yalnız saha arayüzü / ağ bileşeni Düşük
        sev = None if keys & AS_SIDE_CLASSES else Severity.LOW
        out.append(_f(c, f"{len(bad)} MLFB/FW Released Modules listesinde bulunamadı. " + "; ".join(parts) + ".",
                      [an.released_list], severity=sev))
    if fw_unknown:
        # MLFB listede ama listede FW kısıtı var ve gerçek FW okunamadı: 'uyumlu' denmez; teyit maddesi (Düşük)
        n = sum(m.count for m in fw_unknown)
        items = _short((f"{m.order} ×{m.count} ({', '.join(m.stations)})" for m in fw_unknown), 4)
        out.append(_f(c, f"{n} modülün firmware'i okunamadı; Released Modules listesinde FW kısıtı var, FW uyumu doğrulanamadı: {items}.",
                      [an.released_list], Confidence.LOW, severity=Severity.LOW,
                      confirm=f"{n} modülün firmware'i okunamadı, HW Config'ten teyit edin: {items}."))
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
    # Aynı olgu (V8.x APL block'lu AS) LIB_APL_MULTI_AS ile kanıtlıysa (OS birden fazla AS'e bağlı) iki check aynı etkiyi taşır:
    # rutin library update (Düşük) ile çok-AS kısıtı (Yüksek) aynı AS için ayrı şiddetle çıkmasın.
    sev = None
    try:
        multi = [f for f in lib_apl_multi_as(get_check("LIB_APL_MULTI_AS"), an) if f.confidence == Confidence.HIGH]
    except Exception as e:       # noqa: BLE001 - yardımcı kontrol ana bulguyu düşürmez, ama hata uyarıya yazılır
        multi = []
        an.warnings.append(f"LIB_APL_V8: çok-AS ciddiyet eşitlemesi hesaplanamadı ({e}); rutin etki kullanıldı")
    if multi:
        sev = max((f.severity for f in multi), key=lambda s: (s == H, s == M))
    return [_f(c, "APL " + "; ".join(f"{v}: {', '.join(sorted(a))}" for v, a in sorted(vs.items()))
               + ". V10.0 SP2 faceplate'leri sadece APL V9.0/V9.1 block'larıyla mixed operation destekler -> library update zorunlu.",
               severity=sev)]


def lib_mixed(c, an):
    out = []
    for b in an.block_folders:
        for lib, vs in b.mixed_versions.items():
            # V10 author kodu (AdvLb100 / DRIVR100) -> sürüm eşlemesi teyitsiz: kesin kısım (≤V9.x karışımı) ana tabloda,
            # V10 kısmı teyit listesinde. APL ve Basis aynı kuralla (envanter 'karışık versiyon' etiketiyle aynı sonuç).
            old = [v for v in vs if not v.startswith("V10")]
            if len(old) > 1:
                out.append(_f(c, f"{b.as_label}: karışık {lib} versiyonları: " + ", ".join(old), [b.info.dbf], scope=b.as_label))
            if old and len(old) < len(vs):
                out.append(_f(c, f"{b.as_label}: {lib} V10.0 block'ları ile ≤V9.x birlikte: " + ", ".join(vs) + ".",
                              [b.info.dbf], Confidence.LOW, scope=b.as_label,
                              confirm=f"{b.as_label}: {lib} V10.0 block'larının neden projede olduğunu (kısmi V10 geçişi) müşteriden teyit et."))
            elif not old:
                out.append(_f(c, f"{b.as_label}: karışık {lib} versiyonları: " + ", ".join(vs), [b.info.dbf], scope=b.as_label))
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
            out.append(_f(c, f"{b.as_label}: Logic Matrix kurulu, kullanılmıyor ({st.get('blocks', 0)} LM block tipi, "
                             f"{instance_count_text(st.get('instances', 0), read=getattr(b, 'memo_available', True), complete=not getattr(b, 'truncated_records', 0))}, "
                             f"{zero_text(st.get('wincc', 0), 'LM tag/mesajı', read=True, scope='WinCC export' + chr(39) + 'larında')}"
                             "). Kaldırılması veya library update ile "
                             "taşınması kararı gerekir; tesis PC'lerinde ayrı Logic Matrix Viewer olup olmadığı kontrol edilmeli.",
                          [b.info.dbf], scope=b.as_label, severity=L))
        else:
            detail = (f"{b.as_label}: Logic Matrix {status or 'block''ları var'} ("
                      + instance_count_text(st.get('instances', 0), read=getattr(b, 'memo_available', True),
                                            complete=not getattr(b, 'truncated_records', 0))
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


def _protected_calls(b) -> dict:
    """{korumalı block: [çağırdığı FB adı (interface'ten okunabilen multi-instance)]}."""
    out: dict = {}
    mi = getattr(b, "multi_instances", None) or {}
    for p in b.protected:
        subs = []
        for sub, conts in mi.items():
            if p in conts and sub.startswith("FB") and sub[2:].isdigit():
                nm = b.fb_library.get(int(sub[2:]), ("", "", ""))[0]
                subs.append(nm or sub)
        if subs:
            out[p] = sorted(subs)
    return out


def blk_know_how(c, an):
    out = []
    changes = _block_changes(an)
    iface = {r["name"].upper() for r in changes if r.get("interface_change") == "yes"}
    for b in an.as_folders:
        if not b.protected:
            continue
        calls = _protected_calls(b)
        changed = sorted({f"{p} -> {n}" for p, subs in calls.items() for n in subs if n.upper() in iface})
        if changed:
            out.append(_f(c, f"{b.as_label}: Know-how protected block'lar V10.0 SP2'de interface'i değişen library block'larını çağırıyor "
                             f"({_short(changed, 6)}); korumalı block'ların içeriği incelenemez.",
                          [b.info.dbf], scope=b.as_label))
            continue
        if not calls or not changes:           # çağrılar okunamadı: eski genel metin
            out.append(_f(c, f"{b.as_label}: Know-how protected block'lar var ({_short(b.protected, 8)}); upgrade'i tek başına "
                          "engellemez, içerikleri incelenemez (şifreli Siemens library block'ları normaldir, listelenmedi).",
                          [b.info.dbf], scope=b.as_label))
            continue
        no_ref = not b.fc_callers or getattr(b, "callers_stale", False)       # FC çağrıları için güncel referans verisi yok
        txt = (f"{b.as_label}: Know-how protected block'lar ({_short(b.protected, 8)}) upgrade'i tek başına engellemez; korumalı "
               "block'ların okunabilen çağrılarında V10.0 SP2'de interface'i değişen library block'u yok")
        if no_ref:
            out.append(_f(c, txt + f"; FC çağrıları referans verisi olmayan AS'lerde ({b.as_label}) kontrol edilecek.",
                          [b.info.dbf], Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label}: korumalı block'ların FC çağrılarını SIMATIC Manager'da Cross-reference ile kontrol et; "
                                  "çağrılan library FC / FB'lerin interface'i V10.0 SP2'de değişmiş mi bak."))
        else:
            out.append(_f(c, txt + ".", [b.info.dbf], scope=b.as_label))
    return out


def comm_std(c, an):
    out = []
    for b in an.as_folders:
        hits = []
        for name, nr in sorted(b.fb_by_name.items()):
            if name.upper() in STD_COMM:
                hits.append(f"{name} (FB{nr}, {_inst(b, nr)} inst.)")
        for x in b.standard_blocks:                      # header'sız, symbol adından (FB63 TSEND …)
            nr_s, _, nm = x.partition(" ")
            nr = int(nr_s[2:]) if nr_s[2:].isdigit() else -1
            if nm.upper() in STD_COMM and not any(h.startswith(f"{nm} (") for h in hits):
                hits.append(f"{nm} (FB{nr}, {_inst(b, nr)} inst., isimden)")
        for nr, n in sorted(b.sfb_instances.items()):
            if nr in STD_COMM_SFB and n:
                hits.append(f"{STD_COMM_SFB[nr]} (SFB{nr}, {n} inst.)")
        if hits:
            rows = [m for m in (getattr(an, "comm_matches", None) or []) if m.as_label == b.as_label]
            if rows:         # ID / R_ID okundu ve NetPro ile eşleştirildi: 'okunmadı' cümlesi yok, özet satırı
                n_ok = sum(1 for m in rows if m.status == ST_OK)
                tail = f"ID / R_ID okundu ve NetPro ile eşleştirildi: {len(rows)} bağlantı, {n_ok} tutarlı"
                if n_ok < len(rows):
                    tail += f", {len(rows) - n_ok} için ayrı bulgu var"
                if b.as_label in (getattr(an, "tcon_pars", None) or {}):
                    tail += "; Modbus TCON_PAR (IP / port) 'Haberleşme (AS-AS)' bölümünde"
                out.append(_f(c, f"{b.as_label}: haberleşme block'ları: " + _short(hits, 8) + f". {tail}.",
                              [b.info.dbf], scope=b.as_label))
                continue
            np_txt = ("NetPro bağlantıları 'Bağlantılar' bölümünde; bağlantı parametreleri (ID / R_ID / IP / port / unit ID) okunmadı"
                      if getattr(an, "netpro", None) else
                      "Bağlantı parametreleri (ID / R_ID / IP / port / unit ID) ve NetPro bağlantıları backup'tan okunmadı")
            out.append(_f(c, f"{b.as_label}: haberleşme block'ları: " + _short(hits, 8) + f". {np_txt} (VERİ YOK): "
                             "R_ID çakışması ve karşı taraf kontrol edilmeli.", [b.info.dbf], scope=b.as_label))
    return out


def _comm_row_txt(m) -> str:
    """'SEND_R DB1964 ID 0x6 / R_ID 4 -> OS06'."""
    rid = f" / R_ID 0x{m.r_id:X}" if m.r_id is not None else ""
    return f"{m.fb_name or 'FB' + str(m.fb)} DB{m.db} ID 0x{m.id:X}{rid}"


def _comm_group(an, statuses) -> dict:
    """{AS: {partner: [CommMatch]}} (verilen durumlardaki satırlar)."""
    out: dict = {}
    for m in getattr(an, "comm_matches", None) or []:
        if m.status in statuses:
            out.setdefault(m.as_label, {}).setdefault(m.partner or "", []).append(m)    # boş partner metne '?' olarak girmez
    return out


def _comm_src(an, label) -> list:
    return [b.info.dbf for b in an.as_folders if b.as_label == label][:1]


def comm_id_conflict(c, an):
    """ID, NetPro'da AS-AS dışı (başka station / PC station) partnere gidiyor: AS-AS block'ı yanlış ID kullanıyor olabilir."""
    if not getattr(an, "comm_matches", None):
        return []
    out = []
    for label, parts in sorted(_comm_group(an, {ST_OTHER_PARTNER}).items()):
        for partner, rows in sorted(parts.items()):
            # R_ID çifti NetPro'da bağlı başka bir AS'te bulunduysa kanıtlı (Yüksek); yoksa karşı taraf AS olduğu doğrulanmadı: teyit
            paired = [m for m in rows if m.counterpart]
            plain = [m for m in rows if not m.counterpart]
            if paired:
                dbs = sorted({_comm_row_txt(m) for m in paired})
                tgt = sorted({m.counterpart.split(" ")[0] for m in paired})
                ids = sorted({x for m in paired for x in re.findall(r"Local ID: (.+)$", m.detail)})
                out.append(_f(c, f"{label}: {_short(dbs, 4)}: ID NetPro'da {partner} bağlantısına ait, ama R_ID çifti {', '.join(tgt)}'de: "
                                 f"muhtemel hedef {', '.join(tgt)}; NetPro'daki {label} -> {', '.join(tgt)} Local ID: {', '.join(ids)}. "
                                 "Block'un ID'sini bu bağlantının Local ID'siyle değiştir; block çağrılmıyorsa etkisizdir.",
                              _comm_src(an, label), scope=label))
            if plain:
                dbs = sorted({_comm_row_txt(m) for m in plain})
                out.append(_f(c, f"{label}: {_short(dbs, 4)}: ID NetPro'da {partner} bağlantısına ait; karşı AS'te eşleşen R_ID'li block "
                                 "bulunamadı, block bu ID ile NetPro'daki partnere haberleşiyor.",
                              _comm_src(an, label), Confidence.LOW, severity=M, scope=label,
                              confirm=f"{label}: {_short(dbs, 2)} block'larının {partner} ile haberleşmesinin amaçlanıp amaçlanmadığını kontrol et."))
    return out


def comm_peer_mismatch(c, an):
    """Karşı block yok / karşı block'un ID'si başka partnere gidiyor / ID NetPro'da yok."""
    if not getattr(an, "comm_matches", None):
        return []
    out = []
    for st, what in ((ST_NO_PEER, "karşı AS'te R_ID'si eşleşen block yok"),
                     (ST_PEER_ID_OTHER, "karşı block'un ID'si NetPro'da başka partnere gidiyor"),
                     (ST_NO_CONN, "ID NetPro'da bağlantı olarak tanımlı değil")):
        for label, parts in sorted(_comm_group(an, {st}).items()):
            for partner, rows in sorted(parts.items()):
                dbs = sorted({_comm_row_txt(m) for m in rows})
                to = f" -> {partner}" if partner else ""
                out.append(_f(c, f"{label}{to}: {_short(dbs, 4)}: {what}.", _comm_src(an, label), scope=label))
    return out


def comm_peer_unread(c, an):
    if not getattr(an, "comm_matches", None):
        return []
    out = []
    for label, parts in sorted(_comm_group(an, {ST_PEER_UNREAD}).items()):
        for partner, rows in sorted(parts.items()):
            dbs = sorted({_comm_row_txt(m) for m in rows})
            out.append(_f(c, f"{label} -> {partner}: {_short(dbs, 4)}: karşı AS'in block klasörü okunamadı, R_ID eşleşmesi kontrol edilemedi.",
                          _comm_src(an, label), Confidence.LOW, scope=label,
                          confirm=f"{label} -> {partner} bağlantılarında ({_short(dbs, 2)}) karşı AS'in block klasörünü / R_ID'sini kontrol et."))
    # NetPro'da bağlantı var ama partner adı yok: partner bilinmeden 'başka partnere gidiyor' (COMM_ID_CONFLICT) denmez
    for label, parts in sorted(_comm_group(an, {ST_PARTNER_UNKNOWN}).items()):
        dbs = sorted({_comm_row_txt(m) for rows in parts.values() for m in rows})
        out.append(_f(c, f"{label}: {_short(dbs, 4)}: ID'nin NetPro bağlantısında partner adı yok (unspecified bağlantı veya başka "
                         "projedeki partner); R_ID eşleşmesi kontrol edilemedi.",
                      _comm_src(an, label), Confidence.LOW, scope=label,
                      confirm=f"{label} bağlantılarında ({_short(dbs, 2)}) NetPro'da partner station'ı ve karşı block'un R_ID'sini kontrol et."))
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
    libs = [b for b in an.block_folders if b.info.is_library and b.counts]
    if libs:      # master data library backup'ta var ve okundu: bulundu / bulunamadı kesin, müşteriye sorulmaz
        return [_f(c, f"OB_DIAG / OR_M_16 / OR_M_32 backup'taki AS block klasörlerinde ve {len(libs)} library projesinde "
                      "(master data) bulunamadı; silinecek block yok (OB_DIAG1, OR_M_16C silinmez).",
                   sorted({b.info.dbf for b in libs}), severity=L)]
    return [_f(c, "OB_DIAG / OR_M_16 / OR_M_32 backup'taki block klasörlerinde bulunamadı; backup'ta master data library "
                  "projesi (.s7l) yok. Library ayrı bir projedeyse orada kontrol edilmeli (OB_DIAG1, OR_M_16C silinmez).",
               [], Confidence.LOW,
               confirm="Master data library'de OB_DIAG / OR_M_16 / OR_M_32 block'larının olup olmadığını kontrol et "
                       "(backup'ta library projesi yok).")]


def lib_masterdata_diff(c, an):
    """Master data library (.s7l) ile her AS block klasörünün FB tipi / author sürümü farkı (analyze.masterdata_diff).
    Master data (library projesi) backup'ta yoksa kontrol yapılamaz (NotChecked)."""
    from .analyze import author_label, master_data_folders, masterdata_diff
    masters = master_data_folders(an)
    if not masters:
        raise NotChecked("master data library projesi (.s7l) backup'ta yok: block tip / sürüm karşılaştırması yapılamadı", "A")
    msrc = sorted({b.info.dbf for b in masters})
    out = []
    for d in masterdata_diff(an):
        if not d.differs:
            continue
        parts = []
        if d.version_diff:
            parts.append(f"{len(d.version_diff)} FB tipinde sürüm farkı (" + _short(
                [f"{n}: master data {' / '.join(author_label(a) for a in ms)}, AS {author_label(a)}"
                 for n, ms, a in d.version_diff], 5) + ")")
        if d.as_only:
            parts.append(f"{len(d.as_only)} APL / Basis block tipi master data'da yok (" + _short(
                [f"{n} ({author_label(a)})" for n, a in d.as_only], 6) + ")")
        out.append(_f(c, f"{d.as_label}: master data library ({d.master}) ile AS block klasörü farklı: " + "; ".join(parts)
                         + f". Karşılaştırılan ortak FB tipi: {d.compared}.",
                      [d.source] + msrc, severity=L, scope=d.as_label))
    return out


def blk_custom(c, an):
    from .parsers.subblk import CAT_CUSTOM, CAT_FSYS, CAT_PROTECTED_NON_SIEMENS
    out = []
    for b in an.as_folders:
        if not b.custom_blocks:
            continue
        memo = getattr(b, "memo_available", True)          # DBT yoksa instance sayısı bilinmiyor: '[0 inst.]' yazılmaz
        # 13 sıfır instance kilidi (negative.instance_tag): '[0 inst.]' yalnız memo okunmuş + kayıtlar eksiksiz + multi-instance
        # taraması tam + çağrı kanıtı yoksa yazılır
        complete = not getattr(b, "truncated_records", 0) and not getattr(b, "fb_no_interface", 0)
        traced = {(s.kind, s.number) for s in (getattr(an, "block_sources", None) or [])
                  if s.label == b.as_label and (s.usage or "").startswith(_USAGE_EVIDENCE)}
        items = [f"FB{x.number} {x.name or '(header yok)'}" + (" STL" if lang_name(x.lang) == "STL" else "")
                 + instance_tag(x.instances, read=memo, complete=complete,
                                called=(getattr(x, "kind", "FB"), x.number) in traced or xutils_called(b, "FB", x.number))
                 for x in b.custom_blocks]
        # Tek tanım (pricing.fb_sets): custom FB = integratör + şifreli tanınmayan author; F-System = SIS FB;
        # header'sız / tanınmayan author'lu block'lar ayrı kategori (custom FB sayısına girmez).
        n_cust = sum(1 for x in b.custom_blocks if x.category in (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS))
        n_sis = sum(1 for x in b.custom_blocks if x.category == CAT_FSYS)
        n_oth = len(items) - n_cust - n_sis
        parts = [f"{n_cust} custom FB"]
        if n_sis:
            parts.append(f"{n_sis} SIS FB (F-System)")
        if n_oth:
            parts.append(f"{n_oth} header'sız / tanınmayan author'lu block")
        d = f"{b.as_label}: " + " + ".join(parts) + ": " + _short(items, 6)
        if b.unknown_authors:
            d += ". Sınıflandırılmamış author kodları: " + ", ".join(b.unknown_authors[:8])
        out.append(_f(c, d, [b.info.dbf], scope=b.as_label))
    if len(out) > 1:
        from .analyze import custom_fb_count
        out[0].detail += f" Toplam custom FB (AS'ler arası tekil): {custom_fb_count(an)}."
    return out


_USAGE_EVIDENCE = ("çağrı ağacında", "chart'ta", "multi-instance")      # parsers.source_trace.usage_text kanıt metinleri


def xutils_called(b, kind: str, number: int) -> bool:
    """86: XUTILS çağrı ağacında bu block'u (FB / FC) çağıran başka bir block var mı. Çağıran bilgisi eski / düşük kapsamlıysa
    (`callers_stale`) veya hiç yoksa False (kanıt sayılmaz). Kendi kendini çağıran kayıt sayılmaz."""
    if getattr(b, "callers_stale", False):
        return False
    tree = (getattr(b, "fc_callers", None) if kind == "FC" else getattr(b, "callers", None)) or {}
    return any((t, n) != (kind, number) for t, n, _c in tree.get(number, ()))


def _lib_fb_number(label: str) -> int | None:
    m = re.match(r"FB(\d+)\b", label)
    return int(m.group(1)) if m else None


def blk_unused(c, an):
    out = []
    for b in an.as_folders:
        if not b.memo_available or getattr(b, "truncated_records", 0):     # kesik DBF: eksik instance DB'leri 'yok' sayılmaz
            continue
        # Instance DB'si yok ama kaynak izinde çağrı ağacı / chart / multi-instance kanıtı olan block listeden düşer
        # ('kullanılıyor' denmez, yalnız 'instance DB'si bulunamadı' listesinde yer almaz). 86: XUTILS çağrı ağacında başka bir
        # block tarafından çağrılan FB de aynı şekilde düşer (multi-instance çağrısı instance DB'siz görünür).
        traced = {(s.kind, s.number) for s in (getattr(an, "block_sources", None) or [])
                  if s.label == b.as_label and (s.usage or "").startswith(_USAGE_EVIDENCE)}
        unused = [f"FB{x.number} {x.name}" for x in b.custom_blocks
                  if x.instances == 0 and (getattr(x, "kind", "FB"), x.number) not in traced
                  and not (getattr(x, "kind", "FB") == "FB" and xutils_called(b, "FB", x.number))]
        unused_lib = [s for s in b.unused_library_fbs
                      if (_lib_fb_number(s) is None or not xutils_called(b, "FB", _lib_fb_number(s)))]
        if unused or unused_lib:
            n_noif = getattr(b, "fb_no_interface", 0)
            if n_noif:
                # Çağıran FB'lerin bir kısmında plaintext interface kaydı yok (korumalı / PLC'den yüklenmiş): multi-instance
                # taranamadı; 'kullanılmıyor' denmez, teyit maddesi.
                txt = (f"{b.as_label}: instance DB'si bulunamadı: custom: {_short(unused, 5) or '-'}; library: "
                       f"{_short(unused_lib, 5) or '-'}; multi-instance kullanımı {n_noif} FB'de (interface kaydı yok) "
                       "doğrulanamadı")
                out.append(_f(c, txt, [b.info.dbf], Confidence.LOW, scope=b.as_label,
                              confirm=f"{b.as_label}: instance DB'si bulunamayan block'ların multi-instance olarak kullanılıp "
                                      f"kullanılmadığını teyit et ({n_noif} FB'de interface kaydı yok)."))
                continue
            out.append(_f(c, f"{b.as_label}: instance DB'si olmayan custom: {_short(unused, 5) or '-'}; library: "
                             f"{_short(unused_lib, 5) or '-'} (multi-instance kullanımı hariç)", [b.info.dbf],
                          scope=b.as_label))      # multi-instance kontrolü ACTIONS['BLK_UNUSED'] aksiyonunda (teyit değil)
    return out


def blk_symbol(c, an):
    out = []
    for b in an.as_folders:
        if b.symbol_only:
            out.append(_f(c, f"{b.as_label}: symbol'de olup block klasöründe olmayan: {_short(b.symbol_only, 6)}",
                          [b.symbol_source, b.info.dbf], scope=b.as_label))      # karşılaştırma ACTIONS['BLK_SYMBOL_MISMATCH']'te
    return out


def comm_as_as(c, an):
    pat = re.compile(r"(^|_)(GET|PUT|SEND|REC|BSEND|BRCV|USEND|URCV|AG_L?SEND|AG_L?RECV|TSEND|TRCV)", re.I)
    out = []
    for b in an.as_folders:
        nrs = {x.number: f"FB{x.number} {x.name}" for x in b.custom_blocks if pat.search(x.name)}
        comm71 = sorted(n for n in (k.upper() for k in b.fb_by_name) if n in ("SEND_R", "REC_R"))
        extra = []
        up = {k.upper(): v for k, v in b.fb_by_name.items()}
        if comm71:                         # yalnız block klasöründe gerçekten varsa (V7.1 library'si olması yetmez)
            # 'COMM71' etiketi yalnız author'ı gerçekten COMM71 olan block için; Basis library'li SEND_R / REC_R 'SEND_R/REC_R'
            lib = getattr(b, "fb_library", None) or {}
            real71 = any(str((lib.get(up[n]) or ("", "", ""))[2]).upper() == "COMM71" for n in comm71)
            extra.append(("COMM71 " if real71 else "") + "/".join(reversed(comm71)))
        comm71_nrs = {up[n] for n in comm71}
        hits = list(nrs.values()) + extra
        if not hits:
            continue
        rows = [m for m in (getattr(an, "comm_matches", None) or []) if m.as_label == b.as_label]
        # instance'ı olmayan block (ör. yalnız SEND_R kullanılan AS'te REC_R tipi) haberleşmez: eşleşme şartı aranmaz
        used = {n for n in set(nrs) | comm71_nrs if _inst(b, n)}
        if rows and used <= {m.fb for m in rows} and (nrs or comm71_nrs):
            continue                       # tüm AS-AS block'ları NetPro ile eşleşti: karşı taraf backup'tan doğrulandı
        out.append(_f(c, f"{b.as_label}: " + _short(hits, 6) + " -> karşı taraf (AS / multiproject / 3rd party)",
                      [b.info.dbf], Confidence.LOW, scope=b.as_label,
                      confirm=f"{b.as_label}: AS-AS haberleşme block'larının ({_short(hits, 3)}) karşı tarafını NetPro'dan kontrol et."))
    return out


HIDDEN_COMM_NAMES = {"PUT", "GET", "BSEND", "BRCV", "USEND", "URCV"}     # SFB 8/9/12/13/14/15 (STD_COMM_SFB) isimleri


def _hidden_comm_hits(b) -> list[str]:
    """Block klasöründe PUT/GET/BSEND/BRCV/USEND/URCV: SFB 8/9/12/13/14/15 instance'ı veya isimle (FB / header'sız standart)."""
    hits, seen = [], set()
    for nr, n in sorted(b.sfb_instances.items()):
        if nr in STD_COMM_SFB and n:
            hits.append(f"{STD_COMM_SFB[nr]} (SFB{nr}, {n} inst.)")
            seen.add(STD_COMM_SFB[nr])
    for name, nr in sorted(b.fb_by_name.items()):
        if name.upper() in HIDDEN_COMM_NAMES and name.upper() not in seen:
            hits.append(f"{name} (FB{nr}, {_inst(b, nr)} inst.)")
            seen.add(name.upper())
    for x in b.standard_blocks:
        ref, _, nm = x.partition(" ")
        if nm.upper() in HIDDEN_COMM_NAMES and nm.upper() not in seen:
            hits.append(f"{nm} ({ref}, isimden)")
            seen.add(nm.upper())
    return hits


def _partner_names(cn) -> set:
    """Bağlantının partner station adı adayları (küçük harf): UN_MODNAME tabanlı alanlar + eski REMSSNAME alanı (geri dönüş)."""
    return {str(getattr(cn, f, "") or "").strip().lower()
            for f in ("partner_station_name", "partner_module", "partner_station")} - {""}


def comm_hidden(c, an):
    """PUT/GET/BSEND/BRCV/USEND/URCV block'u var ama o station / CPU için NetPro bağlantısı yok -> tanımsız haberleşme."""
    out = []
    n = getattr(an, "netpro", None)
    bm = getattr(an, "blockmap", None)
    for b in an.as_folders:
        hits = _hidden_comm_hits(b)
        if not hits:
            continue
        head = f"{b.as_label}: {_short(hits, 6)}."
        ask = (f"{b.as_label}: karşı CPU / sistemleri müşteriyle teyit et; sahada haberleşme testi planla "
               f"({_short(hits, 3)}).")
        if n is None:
            out.append(_f(c, f"{head} NetPro bağlantıları backup'tan okunamadı: bağlantı karşılaştırması yapılamadı.",
                          [b.info.dbf], Confidence.LOW, severity=M, scope=b.as_label, confirm=ask))
            continue
        link = bm.for_folder(b.info.path) if bm else None
        station = ((link.station_name if link else "") or "").strip()
        proj = [x for x in n.connections if x.project == b.info.project and b.info.project != "-"]
        read = any(d.get("project") == b.info.project for d in n.per_station_counts.values())
        if station:
            low = station.lower()
            # partner_station = REMSSNAME (arayüz adı, station değil); gerçek partner station adı UN_MODNAME
            # (partner_station_name / partner_module). Eski alan geri dönüş olarak korunur.
            if any(x.station.strip().lower() == low or low in _partner_names(x) for x in proj):
                continue                                         # bu station için bağlantı var
            sure = (b.mapping_confidence == Confidence.HIGH.value and n.consistent and read
                    and all(x.station for x in proj))
            where = f"bu station ({station}) için"
        elif not proj:
            sure, where = False, "bu proje için"
        else:
            continue                                             # bağlantılar var ama station'a eşlenemiyor: hüküm verilmez
        out.append(_f(c, f"{head} PUT/GET ile tanımsız haberleşme olabilir: NetPro'da {where} bağlantı yok.",
                      [b.info.dbf, "CONN/CO_*/HOMOVERB.DBF"], Confidence.HIGH if sure else Confidence.LOW,
                      severity=H if sure else M, scope=b.as_label, confirm=ask))
    return out


def proj_standard(c, an):
    """Proje standart sınıfı (`an.project_class`): 'Standart dışı' ise tek bulgu; nedenler sayılabilir ölçütlerden."""
    pc = getattr(an, "project_class", None)
    if pc is None:
        raise NotChecked("AS block klasörü okunamadı: proje sınıfı belirlenemedi")
    if pc.label == "Standart":
        return []
    sure = bool(pc.metrics.get("confirmed"))
    scopes = [b.info.dbf for b in an.as_folders if b.counts][:3]
    return [_f(c, "Proje standart dışı: " + "; ".join(pc.reasons) + ".", scopes,
               Confidence.HIGH if sure else Confidence.LOW, severity=M,
               confirm="Standart dışı kalemleri (" + _short(pc.reasons, 3) + ") müşteriyle gözden geçir; kapsam ve efora ayrı kalem olarak ekle.")]


# PCS 7 Standard Library (V6/V7) block isimleri: APL öncesi library
STD_LIB_NAMES = {"MOT_SPED", "MOT_REV", "MOTOR", "VAL_MOT", "VALVE", "CTRL_PID", "CTRL_S", "MEAS_MON", "DOSE",
                 "RATIO_P", "INTERLOK", "OP_A", "OP_A_LIM", "OP_A_RJC", "OP_D", "OP_D3", "OP_TRIG", "SWIT_CNL",
                 "DIG_MON"}


def std_lib_name_hits(b) -> list[str]:
    """Eski Standard Library block isimleri (isim bazlı; LIB_STD_LIB + proje sınıfı tek tanım). Author tabanlı: author'u olan
    FB yalnız SIMATIC* ise sayılır; PCS 7 Library V7.1 / V6.x (TECHN71, BASIS71 …), APL, integratör vb. author'lu block'lar
    std-lib sayılmaz (V7.1 bulgusuyla çift sayım olmasın). Author'u olmayan / FB olmayan (FC) isim sayılır."""
    names = ({x.split(" ", 1)[-1].rsplit(" (", 1)[0] for x in b.unused_library_fbs}      # "FB12 MOTOR (AUTHOR)"
             | {x.name for x in b.custom_blocks} | set(b.block_names))
    by_name_author = {}
    for nr, (nm, _lib, author) in (getattr(b, "fb_library", None) or {}).items():
        if nm:
            by_name_author[nm.upper()] = (author or "").strip()
    for cb in b.custom_blocks:
        if cb.name and (getattr(cb, "author", "") or "").strip():
            by_name_author[cb.name.upper()] = cb.author.strip()
    out = []
    for n in names:
        if n.upper() not in STD_LIB_NAMES:
            continue
        author = by_name_author.get(n.upper(), "")
        if author and not author.upper().startswith("SIMATIC"):
            continue
        out.append(n)
    return sorted(out)


def lib_std(c, an):
    out = []
    for b in an.as_folders:
        hits = std_lib_name_hits(b)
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
        raise NotChecked(f"data/block_changes_{an.target}.csv yok", "A")
    iface = {}
    for r in changes:
        if r["interface_change"] == "yes":
            iface.setdefault(r["name"].upper(), r)
    has_410 = any(_is_410h(o) for s in an.stations for o, _, _ in s.cpus)
    out = []
    for b in an.as_folders:
        if not b.counts:
            continue
        hits = []
        for name, nr in b.fb_by_name.items():
            r = iface.get(name.upper())
            if r:
                hits.append((r["library"], name, _inst(b, nr), r["section"]))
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
                         + ". Update Block Types sonrası complete compile + complete download"
                         + (" (CPU 410-5H'de TCiR)" if has_410 else "")      # 410-5H yoksa yol haritası 'TCiR yok' der
                         + ". V8.x'ten gelen projede ara versiyonların değişiklikleri de eklenir.",
                      [b.info.dbf, "APL Readme V10.0 SP2, 5.1.3", "Basis Library Readme V10.0 SP2, 6.1.3"], scope=b.as_label))
    return out


def im_drv(c, an):
    out = []
    for b in an.as_folders:
        names = [n for n in b.block_names if n.upper().startswith("IM_DRV")]
        if not names:
            continue
        fbs = {n: nr for n, nr in b.fb_by_name.items() if n.upper().startswith("IM_DRV")}
        others = [n for n in names if n not in fbs]          # FB olmayan IM_DRV* adı: instance ölçütü uygulanamaz
        used = {n: _inst(b, nr) for n, nr in fbs.items()}
        # Instance 0 -> yalnız library'den kopyalanmış, kullanılmıyor (bulgu yok). Memo (DBT) okunamadıysa instance
        # sayısı bilinmez: bulgu korunur.
        unread = bool(fbs) and not getattr(b, "memo_available", True)
        if not others and not unread and not any(used.values()):
            continue
        n_inst = sum(used.values())
        out.append(_f(c, f"{b.as_label}: IM_DRV block'u kullanılıyor"
                         + (f" ({n_inst} instance)" if n_inst else "") + " (high-precision time stamping). Update öncesi "
                         "system chart'lardaki IM_DRV block'ları geçici CFC chart'lara taşınmalı; taşındıktan sonra AS "
                         "programı generate edilmemeli.", [b.info.dbf], scope=b.as_label,
                      confirm=f"{b.as_label}: IM_DRV block'larının system chart'ta mı normal chart'ta mı olduğunu "
                              "SIMATIC Manager'da CFC'den kontrol et."))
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
    from . import licenses as _lic
    fam = _lic.licensed_family(an) or getattr(an, "pcs7_family", None)      # ALM verilmişse lisansın sürümü (proje yolundan bağımsız)
    chain = _lic.upgrade_chain(fam)
    head = (f"Lisans upgrade paketleri kademeli: {_lic.chain_text(fam)} [1, Bölüm 4.3]." if chain
            else f"Lisans upgrade zinciri: {_lic.chain_note(fam)}")
    return [_f(c, head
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

def os_opc(c, an):
    # ES projesi + OS PC kopyası aynı adı taşır: aynı satır iki kez yazılmaz
    hits = list(dict.fromkeys(f"{o.info.name}: {', '.join(o.opc)}" for o in an.os_projects if o.opc))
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
    # library (.s7l) projesindeki OS master data'dır: OS yapısı tablosundaki sayılarla aynı olsun diye ayrı yazılır
    libs = [o for o in an.os_projects if getattr(o, "role", "") == "library"]
    ref = [o for o in an.os_projects if o.in_es and o not in libs] or [o for o in an.os_projects if o not in libs] or an.os_projects
    pics = sum(o.pictures.get("custom", 0) for o in ref)
    scr = sum(len(o.scripts) for o in ref)
    lib_txt = ""
    if libs and ref is not an.os_projects:
        lp, ls = sum(o.pictures.get("custom", 0) for o in libs), sum(len(o.scripts) for o in libs)
        if lp or ls:
            lib_txt = f" Library projesindeki OS (master data) ayrıca: {lp} custom picture, {_vbs_txt(ls)}."
    return [_f(c, f"ES'teki {len(ref)} OS projesinde {pics} custom picture, {_vbs_txt(scr)}.{lib_txt} CCMigrator migration saatler sürebilir.")]


def _vbs_txt(n):
    """Script'ler ikili biçimde okunamadığı için 0 = 'tespit edilmedi' (ZERO_SAFETY: '0 VBS script' yazılmaz)."""
    return f"{n} VBS script" if n else "VBS script tespit edilmedi (script içerikleri incelenmedi)"


def wincc_diff(c, an):
    if not an.wincc:
        raise NotChecked("WinCC Configuration Studio export'u yok (Tag Management / Alarm Logging -> Export)", "D")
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
    from .readiness import is_h_station as _h        # H sayımının tek kaynağı (rapor / teklif ile aynı)
    has_h = any(_h(s) for s in an.stations)
    # Hedef AS tipi HW verisinden kesin: projedeki tüm station'lar H (hedef H) veya hiçbiri H değil (hedef H değil)
    all_h = bool(an.stations) and all(_h(s) for s in an.stations)
    known_target = all_h or (bool(an.stations) and not has_h)
    out = []
    for w in an.wincc.values():
        for cn in w.connections:
            if cn.kind == "tcpip":
                out.append(_f(c, f"{w.name}: connection '{cn.name}' named connection değil, tek IP'li TCP/IP ({cn.ip}; "
                                 f"{cn.tags + cn.struct_tags} tag)" + (
                                     ". Projedeki tüm AS'ler H-system: bu bağlantı redundant değildir -> named connection'a "
                                     "çevrilmeli." if all_h else
                                     ". Projede H-system var: bu bağlantı bir H-system'e gidiyorsa redundant değildir -> "
                                     "named connection'a çevrilmeli." if has_h else "."),
                              confidence=Confidence.HIGH if known_target else Confidence.LOW, severity=M if has_h else L,
                              confirm="" if known_target else
                              f"{w.name}: '{cn.name}' bağlantısının gittiği AS'in H-system olup olmadığını kontrol et."))
    return out


def sfc_visu(c, an):
    out = []
    fb300 = sum(b.fb_instances.get(300, 0) for b in an.as_folders if "SFC" in b.features)
    copt = dict(os_compile_options(an))
    for o in an.os_projects:
        s = o.sfc
        if not s or not s.get("present"):
            continue
        w = an.wincc.get(o.info.name)
        sfc_on = (copt.get(o.info.name) or {}).get("sfc_visualization")
        if s.get("filled"):
            rng = (f", chart tarihleri {fmt_month(s['first'])} → {fmt_month(s['last'])}"
                   if s.get("first") else "")
            dat = s["files"].get("objects.dat", s["files"].get("OBJECTS.DAT"))
            out.append(_f(c, f"{o.info.name}: SFC görselleştirme verisi var ({s['charts']} chart, {len(s['groups'])} grup{rng}"
                             + (f"; objects.dat {human_size(dat[0])}, {fmt_date(dat[1])}" if dat else "")
                             + (f"; WinCC @SFC_RTS struct tag {w.sfc_struct_tags}" if w and w.sfc_struct_tags else "")
                             + (f"; AS'te FB300 instance {fb300}" if fb300 else "")
                             + ("). OS compile'da 'SFC Visualization' seçeneği işaretli (TRANSFER.LOG). "
                                if sfc_on else "). OS compile'da 'SFC visualization' işaretlenmeli; ")
                             + "SFC visualization lisansı kontrol edilmeli.",
                          [f"{o.info.path}/SfcRtBase"]))
    return out


def archives(c, an):
    out = []
    for o in an.os_projects:
        a = o.archives
        if not a:
            continue
        seg = a.get("segments", []) + a.get("alg_tlg", [])
        am = archive_manager_summary(a.get("archive_manager"), o.info.name)
        if am:      # ArchiveManager/<AlarmLogging|TagLoggingFast|TagLoggingSlow>/*.mdf: dosya listesi (içerik okunmaz)
            names = {"alarmlogging": "AlarmLogging", "taglogging": "TagLogging", "tagloggingfast": "TagLogging Fast",
                     "tagloggingslow": "TagLogging Slow"}
            g = {k: v["segments"] for k, v in am["groups"].items()}
            parts, done = [], set()
            fast = next((k for k in g if k.lower() == "tagloggingfast"), None)
            slow = next((k for k in g if k.lower() == "tagloggingslow"), None)
            for k, n in g.items():
                if k in done:
                    continue
                if k == fast and slow:
                    parts.append(f"TagLogging Fast {n} + Slow {g[slow]}")
                    done |= {fast, slow}
                elif k == slow and fast:
                    continue
                else:
                    parts.append(f"{names.get(k.lower(), k)} {n}")
            rng = ""
            if am["first"] and am["last"]:
                f0, l0 = am["first"], am["last"]
                rng = (f"{f0:%d.%m}–{l0:%d.%m.%Y}" if f0.year == l0.year else f"{f0:%d.%m.%Y}–{l0:%d.%m.%Y}")
            tail = ", ".join(x for x in (rng, ", ".join(am["pcs"])) if x)
            extra = (f"; ayrıca OS proje kökünde ALG {sum(1 for x in a['segments'] if 'alg' in x[0].lower())} / "
                     f"TLG {sum(1 for x in a['segments'] if 'tlg' in x[0].lower())} segment" if a.get("segments") else "")
            out.append(_f(c, f"{o.info.name}: arşiv (ArchiveManager) {' / '.join(parts)} segment"
                             + (f" ({tail})" if tail else "") + f", toplam {_gb(am['size'])}{extra}. Arşiv backup'ta var; "
                             "arşivin (süre / boyut) taşınıp taşınmayacağı kararlaştırılmalı.", [o.info.path], severity=L))
        elif seg:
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
        raise NotChecked("karşılaştırılacak OS proje çifti yok (ENG+SRV projesi veya OS PC'den wincproj kopyası bulunamadı)", "D")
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
    # PC station tarafı: AS station'ında görünmez, NetPro bağlantısının partner modülü olarak görünür (aynı kural, yeni kural yok;
    # CP 1623 bu kuralın kapsamında değil).
    pc: dict = {}
    for cn in getattr(getattr(an, "netpro", None), "connections", None) or []:
        m = pat.search(getattr(cn, "partner_module", "") or "")
        if m:
            from .netpro_view import partner_station_of
            key = (partner_station_of(cn) or getattr(cn, "partner_project", "") or "PC station",
                   re.sub(r"\s+", " ", m.group(0).upper()))
            pc.setdefault(key, []).append(cn)
    by_pc: dict = {}
    for (pcs, mod), cns in sorted(pc.items()):
        by_pc.setdefault(pcs, []).append((mod, cns))
    for pcs, items in by_pc.items():
        mods = ", ".join(sorted({m for m, _ in items}))
        owners = sorted({cn.station for _, cns in items for cn in cns if cn.station})
        src = [cns[0].source for _, cns in items if cns[0].source][:1]
        out.append(_f(c, f"{pcs} (PC station, NetPro): {mods} partner modülü" + (f" ({', '.join(owners[:4])} bağlantıları)" if owners else "")
                         + "; eski dönem (V8.1) dokümanında desteklenmeyen CP. Hedef versiyon için Released Modules ile kontrol "
                           "edilmeli; yeni PC'de SOFTNET / CP seçimi teyit edilmeli.",
                      src, Confidence.LOW, scope=pcs,
                      confirm=f"{pcs}: {mods} için güncel Released Modules listesini ve yeni PC'deki CP / SOFTNET seçimini kontrol et."))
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
            elif t < (8, 1, 0):          # kullanıcı kararı (2026-12-07): [1] 4.3 eşiği V8.1 (Readme V8.2.1 değil)
                bad.append(f"{s.name}: {order} {fw}")
    out = []
    if bad:
        out.append(_f(c, "CPU 410-5H FW < V8.1: TCiR ile güncellenemez: " + _short(bad)
                         + ". FW >= V8.1'e yükseltilmeli.", [f"{SW_UPDATE}, 4.3"], scope=bad[0].split(":")[0]))
    if unk:
        out.append(_f(c, "CPU 410-5H FW okunamadı: " + _short(unk), [], Confidence.LOW,
                      confirm=f"CPU 410-5H FW'sini ({_short(unk, 3)}) HW Config'ten oku; TCiR için FW >= V8.1 olmalı."))
    return out


def _folder_stations(an, b) -> list:
    """Block klasörünün station'ı: etiket station adıyla eşleşiyorsa yalnız o (aynı projedeki başka AS'in CPU'su karışmaz);
    eşleşme yoksa projedeki tüm station'lar (eski davranış)."""
    proj = [x for x in an.stations if x.project == b.info.project]
    lab = (b.as_label or "").casefold()
    named = [x for x in proj if x.name and (lab == x.name.casefold() or lab.startswith(x.name.casefold() + " "))]
    return named or proj


def hw_cpu_rt_sfc78(c, an):
    out = []
    for b in an.as_folders:
        if not any(n.upper() == "CPU_RT" for n in b.block_names):
            continue
        for s in _folder_stations(an, b):
            for order, fw, name in dict.fromkeys(s.cpus):     # H çiftinin aynı CPU / FW'si tek bulgu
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
        for s in _folder_stations(an, b):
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


def _cf(s) -> str:
    return str(s or "").strip().casefold()


def _path_owner(an, rel: str):
    """Backup içi dosya yolundan, en uzun proje yolu öneki ile OS projesi (yoksa None)."""
    best = None
    for o in getattr(an, "os_projects", None) or ():
        p = getattr(getattr(o, "info", None), "path", "")
        if p and (rel == p or rel.startswith(p.rstrip("/") + "/")) and (best is None or len(p) > len(best.info.path)):
            best = o
    return best


def os_compile_options(an) -> list[tuple[str, dict]]:
    """[(OS proje adı, TRANSFER.LOG başlığı seçenekleri)] — `an.po.compile_options` yoldan OS projesine eşlenir (OS başına en yeni)."""
    by = getattr(getattr(an, "po", None), "compile_options", None) or {}
    best: dict[str, tuple[float, dict]] = {}
    for rel, opts in by.items():
        o = _path_owner(an, rel)
        if o is None:
            continue
        mt = float(opts.get("mtime") or 0)
        if o.info.name not in best or mt >= best[o.info.name][0]:
            best[o.info.name] = (mt, opts)
    return [(n, v[1]) for n, v in best.items()]


def _apl_version_tuple(v: str):
    m = re.match(r"V(\d+)(?:\.(\d+))?", v or "")
    return (int(m.group(1)), int(m.group(2) or 0)) if m else None


def os_as_links(an) -> list[dict]:
    """
    OS projesi başına bağlı AS'ler: [{'os': ad, 'as': {proje_cf: etiket}, 'source': [yol], 'ambiguous': bool, 'evidence': 'netpro' | 'alarm'}].
    1) NetPro (kesin): OS'in S7 projesindeki PC station'ları ile AS projeleri arasındaki S7 connection'lar (iki yönlü:
       AS tarafında partner proje = OS'in projesi; PC station tarafında partner proje = AS projesi).
    2) OS alarm tablosundaki AS önekleri (`an.wincc_alg[os]['as_prefixes']`): NetPro'da yoksa ikinci kanıt.
    Bir S7 projesinde birden çok OS projesi varsa PC station -> OS eşlemesi belirsiz: 'ambiguous' (NetPro kullanılmaz)."""
    np_ = getattr(an, "netpro", None)
    alg = getattr(an, "wincc_alg", None) or {}
    if not (getattr(np_, "connections", None) or alg):
        return []
    sts = [s for s in (getattr(an, "stations", None) or ()) if getattr(s, "cpus", None)]
    by_proj: dict[str, list[str]] = {}
    by_name: dict[str, str] = {}
    for s in sts:
        by_proj.setdefault(_cf(s.project), []).append(s.name)
        by_name[_cf(s.name)] = _cf(s.project)
    label = {k: "/".join(dict.fromkeys(v)) for k, v in by_proj.items()}
    oss = [o for o in getattr(an, "os_projects", None) or ()
           if not o.info.is_library and o.role not in ("library", "reference")]
    out = []
    for o in _os_pool(an):
        sib = [x for x in oss if _cf(x.info.project) == _cf(o.info.project)]
        rec = {"os": o.info.name, "as": {}, "source": [], "ambiguous": len(sib) > 1, "evidence": ""}
        p = _cf(o.info.project)
        if p and p != "-" and not rec["ambiguous"] and np_ is not None:
            pcs = {_cf(x.name) for x in (np_.pc_stations or ()) if _cf(x.project) == p}
            for cn in np_.connections:
                cp, pp = _cf(cn.project), _cf(cn.partner_project)
                if cp != p and pp == p and cp in by_proj:                      # AS tarafı: partner = OS projesi
                    rec["as"][cp] = label[cp]
                elif cp == p and _cf(cn.station) in pcs and pp in by_proj and pp != p:   # PC station tarafı
                    rec["as"][pp] = label[pp]
                else:
                    continue
                src = str(cn.source).split(":", 1)[0].strip()
                if src not in rec["source"] and len(rec["source"]) < 3:
                    rec["source"].append(src)
            if rec["as"]:
                rec["evidence"] = "netpro"
        pref = (alg.get(o.info.name) or {}).get("as_prefixes") or {}
        pa = {by_name[_cf(k)]: label[by_name[_cf(k)]] for k in pref if _cf(k) in by_name}
        if pa:
            rec["alarm_as"] = dict(pa)
            if not rec["as"]:
                rec["as"], rec["evidence"] = pa, "alarm"
                rec["source"] = [str((alg.get(o.info.name) or {}).get("source") or "")]
        out.append(rec)
    return out


def lib_apl_multi_as(c, an):
    versions = _lib_versions(an, "APL")
    v8 = {v: a for v, a in versions.items() if (_apl_version_tuple(v) or (99, 0)) < (9, 0)}
    # gerçek AS sayısı = (proje, ad) başına tek CPU'lu station; yoksa proses block klasörü sayısı (dolu klasör != AS)
    n_as = len({((s.project or "-").lower(), (s.name or "").strip().lower()) for s in an.stations
                 if s.cpus or getattr(s, "hw_unread", False)})     # HW okunamayan station da AS
    if not n_as:
        n_as = len([b for b in an.as_folders if b.counts and getattr(b, "as_kind", "proses") == "proses"])
    if not v8 or n_as < 2 or not an.os_projects:
        return []
    out, unresolved = [], []
    old_by_proj: dict[str, list[str]] = {}
    from .analyze import author_version
    for b in an.as_folders:
        olds = sorted({author_version(a) or a for a in b.libraries.get("APL", {})
                       if (_apl_version_tuple(author_version(a) or a) or (99, 0)) < (9, 0)})
        if olds:
            old_by_proj.setdefault(_cf(b.info.project), []).extend(olds)
    links = os_as_links(an)
    for rec in links:
        if not rec["as"]:
            unresolved.append(rec["os"])
            continue
        if len(rec["as"]) < 2:
            continue                                  # tek AS'e bağlı OS: çok-AS kısıtı yok
        bad = {lb: sorted(set(old_by_proj[k])) for k, lb in rec["as"].items() if k in old_by_proj}
        if not bad:
            continue
        ev = ("NetPro S7 connection'larına" if rec["evidence"] == "netpro" else "OS alarm tablosundaki AS öneklerine")
        extra = ""
        if rec["evidence"] == "netpro" and rec.get("alarm_as"):
            extra = f" OS alarm tablosunda da aynı AS önekleri var ({', '.join(sorted(rec['alarm_as'].values()))})."
        out.append(_f(c, f"{rec['os']}: {ev} göre {len(rec['as'])} AS'e bağlı ({', '.join(sorted(rec['as'].values()))}); APL V9.0'dan "
                         f"eski block'lu AS: {', '.join(f'{lb} (APL {v[-1]})' for lb, v in sorted(bad.items()))}. Bir OS birden fazla "
                         "AS'ye atanmışsa her AS için sadece APL V9.0.x ve üzeri block'lar konfigüre edilebilir -> bu AS'lerde "
                         "library update zorunlu." + extra, rec["source"], scope=rec["os"]))
    if links and not unresolved:
        return out
    names = unresolved if links else []
    return out + [_f(c, f"APL V8.x block'lı AS: {_short(sorted({x for a in v8.values() for x in a}))}; projede {n_as} AS ve "
                        f"{len(an.os_projects)} OS projesi var. Bir OS birden fazla AS'ye atanmışsa her AS için sadece APL V9.0.x ve "
                        "üzeri block'lar konfigüre edilebilir.", [],
                     Confidence.LOW,
                     confirm=("OS-AS atamasını (bir OS'in birden fazla AS'e atanıp atanmadığını) OS compile wizard ayarlarından kontrol et."
                              if not names else f"{', '.join(names)}: OS'in hangi AS'lere atandığını (aynı S7 projesinde birden çok OS "
                                                "projesi var / bağlantı bulunamadı) OS compile wizard ayarlarından kontrol et."))]


# ---------------------------------------------------------------------------
# Belgelerden çıkan kurallar (tests/test_doc_rules.py). Lisans / limit kuralları ana kaynak: Licenses V10.0 [7]
# (V9.1 ile sayısal limitler aynıdır; fark yalnız "OS Server / OS Single Station Basic" notunda).
# ---------------------------------------------------------------------------
LICENSES_DOC = "[7] Licenses and configuration limits V10.0"
RELEASED_V91 = "[8] Released Modules V9.1"
FAQ_PO = "[9] FAQ 38855207 (minimum PO)"

# Licenses V10.0, 7.3 (OS configuration limits, per multiproject) ve 5.5 (archive tags)
LIM_SERVERS = 18            # OS / BATCH / Route Control / archive server (çift = 1) per project
LIM_OS_CLIENTS = 40         # multi-client operation, per multi-station system
LIM_PO_SINGLE = 8500
LIM_PO_SERVER = 12000
LIM_PO_AS = 2600
LIM_ARCHIVE_TAGS_OS = 80000


def _os_pool(an):
    es_any = any(o.in_es for o in an.os_projects)
    return [o for o in an.os_projects if (o.in_es or not es_any) and o.role not in ("library", "reference")
            and not o.info.is_library]


def _os_po_rows(an):
    """[(OsProject, OS PO)] — Info.LicCount ProcessObjects, OS projesi başına (path eşlemesi, `licenses.os_po_projects` ile aynı)."""
    by = getattr(getattr(an, "po", None), "os_po_by_project", None) or {}
    ops = [o for o in an.os_projects if o.info.path]
    out = []
    for rel, val in sorted(by.items()):
        n = val[0] if isinstance(val, (tuple, list)) else val
        best = None
        for o in ops:
            if rel == o.info.path or rel.startswith(o.info.path.rstrip("/") + "/"):
                if best is None or len(o.info.path) > len(best.info.path):
                    best = o
        if best is not None and n:
            out.append((best, int(n)))
    return out


def os_limits(c, an):
    pool = _os_pool(an)
    if not pool:
        return []
    out = []
    sure = not any(o.role_note for o in pool)           # rol proje adından kesinleşmediyse güven düşük
    conf = Confidence.HIGH if sure else Confidence.LOW
    from .licenses import lic_role
    n_srv = sum(1 for o in pool if lic_role(o) == "server")       # single station (ProjectType=1) server limitine sayılmaz
    if n_srv > LIM_SERVERS:
        out.append(_f(c, f"{n_srv} OS server (çift = 1): projede en fazla {LIM_SERVERS} server / server çifti "
                         "(OS, BATCH, Route Control, archive server toplamı) olabilir.", [], conf,
                      confirm="" if sure else "OS server sayısını (proje adından çıkarılan roller) müşteriden teyit et."))
    n_cli = sum(1 for o in pool if o.role == "client")
    if n_cli > LIM_OS_CLIENTS:
        out.append(_f(c, f"{n_cli} OS client: multi-client işletmede en fazla {LIM_OS_CLIENTS} OS client olabilir.", [], conf,
                      confirm="" if sure else "OS client sayısını (proje adından çıkarılan roller) müşteriden teyit et."))
    for o, n in _os_po_rows(an):
        is_single = lic_role(o) == "single"
        lim = LIM_PO_SINGLE if is_single else LIM_PO_SERVER if o.role in ("server", "standby") else 0
        if lim and n > lim:
            kind = "OS single station" if is_single else "OS server"
            out.append(_f(c, f"{o.info.name}: OS PO {fmt_num(n)}; {kind} başına en fazla {fmt_num(lim)} PO.",
                          [o.info.path], conf, scope=o.info.name,
                          confirm="" if not o.role_note else f"{o.info.name}: OS rolünü (server / single) müşteriden teyit et."))
    from . import licenses as _lic
    for proj, n in _lic.as_po_projects(getattr(an, "po", None)):
        if n > LIM_PO_AS:
            out.append(_f(c, f"{proj}: AS RT PO {fmt_num(n)} (MELDOM instance sayımı, proje toplamı); AS başına en fazla "
                             f"{fmt_num(LIM_PO_AS)} PO. Projede birden fazla AS varsa toplam AS başına bölünür.", [], Confidence.LOW,
                          scope=proj,
                          confirm=f"{proj}: projedeki AS sayısını ve AS başına PO dağılımını kontrol et (limit AS başınadır)."))
    return out


def _mdf_metric(an, os_name: str, metric: str):
    """(değer, .mdf yolu) — sadece doğrulanmış tablo okumasından (parsers.wincc_mdf); yoksa (None, '')."""
    vals = [(m.counts[metric], m.source) for m in (getattr(an, "wincc_mdf", None) or [])
            if m.os_project == os_name and m.validated and metric in m.counts]
    return (sum(v for v, _ in vals), vals[0][1]) if vals else (None, "")


def lic_archive_tags(c, an):
    pool = _os_pool(an)
    if not pool:
        return []
    out, missing = [], []
    lic_rows = {}                                 # OS adı -> (ArchiveTags, ArchiveLongTimeTags, Info.LicCount yolu)
    by = getattr(getattr(an, "po", None), "os_archive_by_project", None) or {}
    for rel, (a, lt, _mt) in sorted(by.items()):
        own = _path_owner(an, rel)
        if own is not None:
            x = lic_rows.get(own.info.name, (0, 0, rel))
            lic_rows[own.info.name] = (x[0] + a, x[1] + lt, x[2])
    alg = getattr(an, "wincc_alg", None) or {}
    for o in pool:
        if o.info.name in lic_rows:                 # WinCC'nin kendi sayımı (Info.LicCount): ArchiveTags + ArchiveLongTimeTags
            a, lt, srcf = lic_rows[o.info.name]
            n, how = a + lt, f"Info.LicCount: ArchiveTags {fmt_num(a)} + ArchiveLongTimeTags {fmt_num(lt)}"
        else:
            n, srcf = _mdf_metric(an, o.info.name, "archive_tags")
            how = "Tag Logging tablosundan okundu"
            if n is None and (alg.get(o.info.name) or {}).get("archive_tags_table"):
                n, srcf = alg[o.info.name]["archive_tags_table"], alg[o.info.name].get("source_tlg") or alg[o.info.name].get("source", "")
        if n is None:
            missing.append(o)
            continue
        over = n > LIM_ARCHIVE_TAGS_OS
        out.append(_f(c, f"{o.info.name}: {fmt_num(n)} archive tag ({how}); OS başına en fazla "
                         f"{fmt_num(LIM_ARCHIVE_TAGS_OS)}" + (" -> LİMİT AŞILIYOR." if over else ".") +
                      " 'WinCC Archive' lisansları toplanır (1.500'den başlar); redundant sistemde iki arşiv için de lisans gerekir.",
                      [srcf], scope=o.info.name, severity=M if over else None))
    if out:                                         # değer okunduysa genel teyit maddesi yok; yalnız değeri okunamayan server / single
        miss = [o for o in missing if o.role in ("server", "standby")]
        if miss:
            out.append(_f(c, f"{', '.join(o.info.name for o in miss)}: archive tag sayısı backup'tan okunamıyor.", [], Confidence.LOW,
                          confirm=f"{', '.join(o.info.name for o in miss)}: archive tag sayısını (Tag Logging) License Information'dan al; "
                                  "OS başına en fazla 80.000."))
        return out
    return out + [_f(c, "Archive tag sayısı backup'tan okunamıyor (Tag Logging arşiv tanımları). OS server / single station başına en "
                  f"fazla {fmt_num(LIM_ARCHIVE_TAGS_OS)} archive tag; 'WinCC Archive' lisansları toplanır (1.500'den başlar), "
                  "redundant sistemde iki arşiv için de lisans gerekir, Process Historian kullanılıyorsa OS'larda yine "
                  "WinCC Archive gerekir.", [], Confidence.LOW,
               confirm="Her OS için archive tag sayısını (Tag Logging) ve mevcut WinCC Archive lisanslarını müşteriden / "
                       "License Information'dan al; OS başına en fazla 80.000.")]


def lic_pdm_tags(c, an):
    sts = [s for s in an.stations if s.pdm_used]
    if not sts:
        return []
    ipb = _mlfb_hits(an, {"6GK14115AB00", "6GK14115AB10", "6GK14115BB00"})
    n_ipb = sum(n for v in ipb.values() for _, _, _, n in v)
    d = (f"{', '.join(s.name for s in sts[:4])}: HW Config'te PDM ile parametrelenmiş cihaz var (PDM_PARAM). SIMATIC PDM için "
         "'PDM TAG' lisansı (count relevant) cihaz sayısına göre gerekir; lisans yoksa PDM demo modunda en fazla 4 cihaz "
         f"konfigüre edilir [7, Bölüm 5.9 / 5.11]. PDM Routing (S7 DSGW) kullanılıyorsa TAG: PROFIBUS subnet'li gateway başına 10, "
         "birden fazla subnet'li 20, IE/PB link başına 10, Ethernet / PROFINET için 0.")
    if n_ipb:
        d += f" Backup'ta {n_ipb} IE/PB Link var (6GK1 411-5…): PDM Routing ile {n_ipb * 10} TAG."
    return [_f(c, d, [s.source for s in sts[:1]], Confidence.HIGH, scope=sts[0].name,
               confirm="PDM ile yönetilen cihaz sayısını ve PDM Routing (S7 DSGW) kullanımını PDM Server'dan / müşteriden teyit et.")]


def _cpu_param_text(p) -> str:
    """Backup'ta okunan CPU parametreleri (yalnız dolu alanlar; okunamayan alan yazılmaz): 'cycle monitoring 6000 ms, comm load %20, ...'."""
    parts = []
    if p.cycle_monitor_ms is not None:
        parts.append(f"cycle monitoring {p.cycle_monitor_ms} ms")
    if p.comm_load_pct is not None:
        parts.append(f"comm load %{p.comm_load_pct}")
    ob = ", ".join(f"OB{n} {v[1]} ms" for n, v in sorted((p.cyclic_ob or {}).items()) if v and v[1])
    if ob:
        parts.append(ob)
    return ", ".join(parts)


def _cpu_ob_diff(a, b) -> list[str]:
    """H çiftinin iki CPU'sunda cyclic interrupt (OB30..38) öncelik / aralık / faz farkı: ['OB32', ...]."""
    ao, bo = (a.cyclic_ob or {}), (b.cyclic_ob or {})
    return [f"OB{n}" for n in sorted(set(ao) | set(bo)) if ao.get(n) != bo.get(n)]


_BAUD_LBL = re.compile(r"^([\d.]+)\s*([kM])bit/s$")


def _baud_kbps(label: str) -> str:
    m = _BAUD_LBL.match(label or "")
    if not m:
        return label
    v = float(m.group(1)) * (1000 if m.group(2) == "M" else 1)
    return f"{v:g} kbps"


def hw_cpu_props(c, an):
    """CPU properties: backup'ta hOmSave7'den okunan ve HW Config .cfg ile doğrulanmış parametreler (cycle monitoring, comm load,
    cyclic interrupt OB30..38 öncelik / aralık / faz) ve teyitli kodlu PROFIBUS baud hızı bulgu olarak yazılır; update sonrası aynı değerlerin
    korunması teyit maddesidir (manual bölümü yok: kaynak 'Teyit edilecek nokta'). Clock / OB85 / OB1 PIP / work memory / local data
    backup'tan doğrulanamadı: 'VERİ YOK' olarak belirtilir, değer yazılmaz. Okunan hiçbir şey yoksa bulgu üretmez."""
    nodes = getattr(an, "hw_tree", None) or []
    by: dict[tuple, list] = {}
    for n in nodes:
        if getattr(n, "cpu_params", None) is not None:
            by.setdefault((n.project, n.station), []).append(n)
    out = []
    lines, src, diffs = [], [], []
    for (_p, st), cpus in sorted(by.items(), key=lambda kv: kv[0][1].lower()):
        cpus = sorted(cpus, key=lambda n: (n.rack if n.rack is not None else -1, n.slot or 0))
        texts = [_cpu_param_text(n.cpu_params) for n in cpus]
        if not any(texts):
            continue
        same = len(set(texts)) == 1
        lines.append(f"{st}: " + (texts[0] + (f" ({len(cpus)} CPU aynı)" if len(cpus) > 1 else "") if same else
                                  " | ".join(f"CPU {i + 1}: {t}" for i, t in enumerate(texts) if t)))
        src.append(cpus[0].source)
        if len(cpus) == 2:
            d = _cpu_ob_diff(cpus[0].cpu_params, cpus[1].cpu_params)
            if d:
                diffs.append((st, d, cpus[0].source))
    if lines:
        out.append(_f(c, "Backup'ta (hOmSave7) CPU parametreleri: " + _short(lines, 6) + ". Clock / time-of-day sync, OB85, OB1 PIP, "
                         "work memory ve local data: VERİ YOK (backup'tan okunmadı).",
                      src[:3], Confidence.HIGH, scope="CPU parametreleri",
                      confirm="Update sonrası HW Config > CPU properties'te cycle monitoring, comm load ve cyclic interrupt (OB30..38) değerlerinin "
                              "backup'taki değerlerle aynı kaldığını kontrol et; Local Data, clock (In AS = As slave, On MPI = None), OB1 PIP, "
                              "OB85 ve work memory ayarlarını sahada HW Config'ten oku (backup'tan okunamadı)."))
    if diffs:
        txt = "; ".join(f"{st}: {', '.join(d)}" for st, d, _s in diffs[:6])
        out.append(_f(c, "H çiftinin iki CPU'sunda cyclic interrupt (öncelik / aralık / faz) farkı backup'ta okundu: " + txt + ". "
                         "H çiftinin CPU'ları aynı parametrelerle çalışmalıdır; fark yarım kalmış bir değişiklik olabilir.",
                      [s for _st, _d, s in diffs[:3]], Confidence.HIGH, scope="H CPU farkı",
                      confirm="H çiftinin iki CPU'sunda cyclic interrupt ayarlarının farkını HW Config'te kontrol et; fark kasıtlı değilse eşitle."))
    baud: dict[tuple, str] = {}
    bsrc = ""
    for n in nodes:
        if getattr(n, "dp_baud", "") and getattr(n, "dp_subnet", None) is not None:
            baud[(n.dp_subnet, n.dp_baud)] = n.dp_baud
            bsrc = bsrc or n.source
    if baud:
        txt = "; ".join(f"{_baud_kbps(lbl)} (subnet {sid})" for (sid, lbl) in sorted(baud))
        out.append(_f(c, f"PROFIBUS baud: {txt}.", [bsrc], Confidence.HIGH, scope="PROFIBUS baud",
                      confirm="PROFIBUS baud hızını HW Config / NetPro'daki subnet ayarıyla karşılaştır."))
    return out


def lib_apl_basis_pair(c, an):
    from .analyze import author_version
    out = []
    for b in an.as_folders:
        apl = {author_version(a) for a in b.libraries.get("APL", {}) if author_version(a)}
        bas = {author_version(a) for a in b.libraries.get("Basis Library", {}) if author_version(a)}
        if not apl:
            continue
        if not b.libraries.get("Basis Library"):
            out.append(_f(c, f"{b.as_label}: APL block'ları var ({', '.join(sorted(apl))}), Basis Library block'u yok. APL yalnız "
                             "SIMATIC PCS 7 Basis Library kuruluysa kullanılabilir.", [b.info.dbf, f"{SW_UPDATE}, 8.7"],
                          Confidence.LOW, scope=b.as_label,
                          confirm=f"{b.as_label}: Basis Library'nin (driver block'ları) hangi block klasöründe / hangi sürümde olduğunu kontrol et."))
        elif bas and apl and max(apl, key=_ver_key) != max(bas, key=_ver_key):
            out.append(_f(c, f"{b.as_label}: APL {', '.join(sorted(apl))}, Basis Library {', '.join(sorted(bas))}: farklı sürümler. "
                             "Interface değişikliği olan update'te tüm library'ler birlikte güncellenmelidir; yalnız bir library "
                             "için yeni fonksiyon kullanılamaz.", [b.info.dbf, f"{SW_UPDATE}, 8.7"], Confidence.LOW,
                          scope=b.as_label,
                          confirm=f"{b.as_label}: APL ve Basis Library sürümlerinin neden farklı olduğunu kontrol et."))
    return out


def _ver_key(v: str):
    m = re.match(r"V(\d+)[._](\d+)", v or "")
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _released_v91():
    from .analyze import data_dirs
    from .released_modules import ReleasedModules
    for d in data_dirs():
        for p in sorted(d.glob("released_modules_V9.1*.csv")) if d.is_dir() else []:
            return ReleasedModules.load(p)
    return None


def hw_released_dropped(c, an):
    if not _hw_read_stations(an) or not an.released_list:
        raise NotChecked("HW Config (.cfg / .s7h) veya data/released_modules_<versiyon>.csv yok", "A")
    old = _released_v91()
    if old is None:
        raise NotChecked("data/released_modules_V9.1.csv yok", "A")
    from .mlfb_info import successor_text
    from .released_modules import MatchStatus
    hits = [m for m in an.hw_matches if m.kind == "modül" and m.status == MatchStatus.NOT_FOUND.value
            and old.match(m.order).entries]
    if not hits:
        return []
    from .mlfb_info import AS_SIDE_CLASSES, hw_class
    # HW_RELEASED ile aynı etki kuralı (aynı olgu): yalnız saha arayüzü / ağ bileşeni düştüyse Düşük, AS donanımı varsa check'in etkisi
    sev = None if {hw_class(m.order)[0] for m in hits} & AS_SIDE_CLASSES else Severity.LOW
    return [_f(c, f"{len(hits)} modül tipi Released Modules V9.1 listesinde vardı, V10.0 SP2 listesinde yok: "
                  + _short([f"{m.order} {m.fw} ×{m.count} ({', '.join(m.stations)}"
                            + (f"; {_sx}" if (_sx := successor_text(m.order)) else "") + ")" for m in hits], 6).replace("  ", " ")
                  + ". V10.0 SP2'de released değil -> değişim planlanmalı.",
               [an.released_list, "released_modules_V9.1.csv", RELEASED_V91], scope=hits[0].stations[0] if hits[0].stations else "",
               severity=sev)]


def as_min_po_memory(c, an):
    cpus = sorted({f"{s.name}: {o}" for s in an.stations for o, _, _ in s.cpus if re.match(r"6ES7 ?41[0467]-5H", o or "", re.I)})
    if not cpus:
        return []
    from .fmt import fmt_mb
    h_names = {s.name for s in an.stations if any(re.match(r"6ES7 ?41[0467]-5H", o or "", re.I) for o, _, _ in s.cpus)}
    folders = [b for b in an.as_folders if b.counts and b.as_kind == "proses" and (getattr(b, "code_bytes", 0) or getattr(b, "data_bytes", 0))]
    folders = [b for b in folders if b.as_label in h_names] or folders          # yalnız bellek sorulan CPU'nun AS'i
    used = [f"{b.as_label}: kod {fmt_mb(b.code_bytes)} / veri {fmt_mb(b.data_bytes)}" for b in folders]
    used_txt = f" Kullanılan program (offline block klasörü): {_short(used, 6)}." if used else ""
    return [_f(c, f"CPU load memory (code / data MB) backup'tan okunamıyor ({_short(cpus, 3)}). Dikkate alınacak minimum PO "
                  f"belleğe göre 90 (1 + 1 MB) ile 1.626 (16 + 16 MB) arasındadır.{used_txt}", [FAQ_PO], Confidence.LOW,
               confirm=f"CPU'nun code / data belleğini (MB) HW Config'ten al ({_short(cpus, 3)}); minimum PO'yu "
                       "FAQ 38855207 tablosundan bul ve AS RT PO ile karşılaştır." + used_txt)]


def wincc_script_risk(c, an):
    """WinCC script'lerinde 3rd party bileşen / DLL / SQL / Shell (parsers.wincc_scripts). Script içeriği yazılmaz."""
    out = []
    for o in an.os_projects:
        si = getattr(o, "script_info", None)
        if o.info.is_library or not si or not si.has_risk:
            continue
        d = (f"{o.info.name}: script'lerde ({si.n_files} dosya, {fmt_num(si.lines)} satır) dış bileşen kullanımı: "
             + "; ".join(si.risk_labels()) + ". V10.0 SP2'de (yeni Windows / SQL / 64 bit) bu çağrıların çalışması "
             "ve 3rd party bileşenlerin uyumu test edilmeli.")
        if si.has_direct_risk:
            out.append(_f(c, d, [o.info.path or o.info.name], scope=o.info.name))
        else:
            out.append(_f(c, d, [o.info.path or o.info.name], Confidence.LOW, scope=o.info.name,
                          confirm=f"{o.info.name}: script'lerde geçen ProgID'lerin ({_short(si.progids_3rd, 4)}) 3rd party olup "
                                  "olmadığını ve V10.0 SP2 uyumunu teyit et."))
    return out


ASIAN_LANG_CODES = {"CHS", "CHT", "JPN", "KOR", "ZHO", "CHN", "TWN"}


def os_language(c, an):
    if not an.os_projects:
        return []
    out = []
    alg = getattr(an, "wincc_alg", None) or {}
    pool = _os_pool(an)
    n_alg = 0
    # Aynı dil bilgisi OS başına tekrarlanmaz: dil metni -> OS listesi (OS listesi sonda); tek bulgu
    groups: dict[str, list[str]] = {}
    srcs: list[str] = []
    any_asian = False
    for o in pool:
        langs = (alg.get(o.info.name) or {}).get("languages") or {}
        if langs:                                   # OSAlg.mdf dil tabloları: metin dolu olan diller / yalnız sistem metni
            n_alg += 1
            full = sorted(k for k, v in langs.items() if v.get("rows") and v.get("filled", 0) / v["rows"] >= 0.5)
            sysm = sorted(k for k, v in langs.items() if k not in full and v.get("filled", 0) > 0)
            empty = sorted(k for k, v in langs.items() if k not in full and k not in sysm)
            asian = sorted(k for k in langs if k.upper() in ASIAN_LANG_CODES)
            txt = (f"OS alarm dilleri: {'/'.join(full) or '-'}"
                   + (f" (+ {'/'.join(sysm)} sistem metinleri)" if sysm else "")
                   + (f"; metni olmayan: {'/'.join(empty)}" if empty else ""))
            txt += (f"; Asya dili var ({'/'.join(asian)}): Asian OS / USB hardlock gerekir" if asian else "; Asya dili yok")
            any_asian = any_asian or bool(asian)
            src = (alg.get(o.info.name) or {}).get("source", "")
        else:
            n, src = _mdf_metric(an, o.info.name, "languages")
            if n is None:
                continue
            txt = (f"text library'de {n} dil (WinCC veritabanından okundu); dil kolonlarının Asian olup olmadığı dosyadan "
                   "okunamıyor")
            any_asian = True                        # bilinmiyor: etki düşürülmez
        groups.setdefault(txt, []).append(o.info.name)
        if src and src not in srcs:
            srcs.append(src)
    if groups:
        parts = [f"{t} (OS: {_short(names, 8)})" for t, names in groups.items()]
        out.append(_f(c, "; ".join(parts) + ".", srcs[:4], scope=next(iter(groups.values()))[0] if len(pool) == 1 else "",
                      severity=None if any_asian else L))
    if pool and n_alg == len(pool):
        return out + [_f(c, "PC işletim sistemi dili backup'ta yok. Update sonrası eklenen display dillerinde mesaj metinleri block "
                            "instance'larında İngilizce görünür.", [], Confidence.LOW,
                         confirm="PC işletim sistemi dilini ve update sonrası eklenecek display dillerini müşteriden teyit et.")]
    return out + [_f(c, "OS proje dilleri ve PC işletim sistemi dili backup'tan okunamıyor. Asian dil kolonu / Asian OS / Asian "
                  "PCS 7 sürümü varsa USB hardlock gerekir; Asian metin gerekmiyorsa dil kolonları OS text library'den "
                  "silinir. Update sonrası eklenen display dillerinde mesaj metinleri block instance'larında İngilizce görünür.",
               [], Confidence.LOW,
               confirm="OS proje dillerini ve PC işletim sistemi dilini müşteriden teyit et (Asian dil kolonu olup olmadığı); "
                       "update sonrası eklenecek display dillerini sor.")]


def _os_details_of(an) -> list:
    """[(OsProject, OsDetail | None)] gerçek OS projeleri (`_os_pool`); detay `analyze._analyze_os_details` çıktısı."""
    from .analyze import os_key
    dets = getattr(an, "os_details", None) or {}
    return [(o, dets.get(os_key(o.info))) for o in _os_pool(an)]


def _os_src(det, key: str) -> str:
    return (det.sources or {}).get(key, "") if det else ""


def _os_names(items, n: int = 6) -> str:
    return _short([o.info.name for o in items], n)


def os_picture_tree_ph(c, an):
    """Picture tree'deki picture sayısı ↔ Plant Hierarchy'deki picture nesnesi sayısı (yalnız sayı farkı)."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.picture_tree and d.picture_tree.get("ph_picture_links") is not None]
    if not ok:
        raise NotChecked("picture tree (TM_Hierarchie) veya Plant Hierarchy (AMObjs/AMDBase.db) okunamadı")
    diff = [(o, d) for o, d in ok if d.picture_tree["pictures"] != d.picture_tree["ph_picture_links"]]
    if not diff:
        return []
    txt = "; ".join(f"{o.info.name}: picture tree {d.picture_tree['pictures']}, PH {d.picture_tree['ph_picture_links']}"
                    for o, d in diff[:6])
    return [_f(c, f"Picture tree ile Plant Hierarchy'deki picture sayısı farklı ({txt}). Fark nedeni OS Project Editor / "
                  "PH'de netleştirilmeli.", [_os_src(d, "picture_tree") for _o, d in diff[:3]],
               scope=diff[0][0].info.name if len(diff) == 1 else "")]


def os_time_sync(c, an):
    """OS time synchronization: yapılandırma kaydı yok / devre dışı. Okunamayan OS bulgu değil."""
    rows = _os_details_of(an)
    if not rows:
        return []
    read = [(o, d) for o, d in rows if d and d.time_sync]
    if not read:
        raise NotChecked("TimeSyncGeneral / TimeSyncDevices okunamadı (OS .mdf)", "D")
    none = [o for o, d in read if d.time_sync.get("configured") is False]
    off = [o for o, d in read if d.time_sync.get("configured") and not d.time_sync.get("active")]
    if not none and not off:
        return []
    parts = ([f"yapılandırma kaydı yok: {_os_names(none)}"] if none else []) + ([f"devre dışı: {_os_names(off)}"] if off else [])
    src = [_os_src(d, "time_sync") for o, d in read if o in none + off][:3]
    return [_f(c, "OS time synchronization " + "; ".join(parts) + ". Update sonrası OS ve AS saat senkronizasyonu "
                  "ayrıca kontrol edilmeli.", src)]


def os_custom_pdl_script(c, an):
    """Custom PDL'lerde gömülü C / VBS action (OS migration hacmi); akış boyutundan sayılır, içerik okunmaz."""
    from .parsers.os_detail import FOUND
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.status.get("embedded") and d.status["embedded"].status == FOUND]
    if not ok:
        raise NotChecked("custom PDL gömülü action tespiti yapılamadı (PDL okunamadı / eksik incelendi)")
    hit = [(o, d) for o, d in ok if d.embedded.get("any", 0) > 0]
    if not hit:
        return []
    txt = "; ".join(f"{o.info.name}: {d.embedded['any']} picture (C {d.embedded.get('c', 0)}, VBS {d.embedded.get('vbs', 0)})"
                    for o, d in hit[:6])
    return [_f(c, f"Custom PDL'lerde gömülü action var ({txt}). OS migration kapsamında bu picture'lar V10.0 SP2'de "
                  "açılıp test edilmeli.", [_os_src(d, "pdl") for _o, d in hit[:3]])]


def os_lang_mismatch(c, an):
    """Proje (text library) dil sayısı ↔ alarm metni dil sayısı. OS_LANGUAGE (Asian / PC dili) ile çakışmaz; yalnız sayı."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.languages and d.alarm_languages]
    if not ok:
        raise NotChecked("proje dilleri (TXTLanguages) veya alarm metin dilleri (Alg.mdf) okunamadı", "D")
    diff = [(o, d) for o, d in ok if len(d.languages) != len(d.alarm_languages)]
    if not diff:
        return []
    txt = "; ".join(f"{o.info.name}: proje {len(d.languages)} dil, alarm metni {len(d.alarm_languages)} dil" for o, d in diff[:6])
    return [_f(c, f"Proje dili sayısı ile alarm metni dili sayısı farklı ({txt}).",
               [_os_src(d, "languages") for _o, d in diff[:3]])]


def os_conn_types(c, an):
    """OS'te TCP/IP bağlantı varsa (named connection değil) adedi ve partner teyidi."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.connections]
    if not ok:
        raise NotChecked("OS bağlantı tabloları (MCPTCONNECTION) okunamadı")
    hit = [(o, d) for o, d in ok if d.connections.get("tcpip", 0) > 0]
    if not hit:
        return []
    txt = "; ".join(f"{o.info.name}: {d.connections['tcpip']} TCP/IP"
                    + (f" / {d.connections['named']} named" if d.connections.get("named") else "") for o, d in hit[:6])
    return [_f(c, f"OS'te TCP/IP bağlantı var ({txt}). Partner'ın (AS / 3rd party) belirlenmesi ve V10.0 SP2'de bağlantı "
                  "testi gerekir.", [_os_src(d, "connections") for _o, d in hit[:3]])]


def _os_with_options(an, what: str):
    """[(OsProject, OsDetail)] opsiyon dosya taraması yapılmış OS'ler; hiçbiri yoksa NotChecked."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.status.get("options")]
    if not ok:
        raise NotChecked(f"OS klasörü dosya taraması yapılamadı ({what})")
    return ok


def os_template_control(c, an):
    """TemplateControl.cfg / PCS7BlockIconMigration.cfg varlığı (yalnız dosya var / yok; içerik okunmaz)."""
    ok = _os_with_options(an, "TemplateControl.cfg / PCS7BlockIconMigration.cfg")
    hit = [(o, d) for o, d in ok if d.options.get("template_control") or d.options.get("block_icon_migration")]
    if not hit:
        return []
    txt = "; ".join(f"{o.info.name}: " + ", ".join(
        n for n, k in (("TemplateControl.cfg", "template_control"), ("PCS7BlockIconMigration", "block_icon_migration"))
        if d.options.get(k)) for o, d in hit[:6])
    return [_f(c, f"OS'te faceplate / block icon şablon yapılandırması var ({txt}). OS migration sonrası şablon atamaları "
                  "V10.0 SP2'de kontrol edilmeli.",
               [_os_src(d, k) for _o, d in hit[:3] for k in ("template_control", "block_icon_migration")])]


def os_tag_kind(c, an):
    """İç (internal) / dış (external) tag ayrımı; MCPTVARIABLEDESC bağlantı sütunu okunamıyorsa NotChecked."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.tags and d.tags.get("internal") is not None and d.tags.get("external") is not None]
    if not ok:
        raise NotChecked("iç / dış tag ayrımı okunamadı (MCPTVARIABLEDESC bağlantı sütunu)")
    txt = "; ".join(f"{o.info.name}: {d.tags['internal']} iç, {d.tags['external']} dış tag" for o, d in ok[:6])
    return [_f(c, f"OS tag dağılımı: {txt}. Dış tag'ler bağlantı testi kapsamına girer; iç tag'ler OS migration ile taşınır.",
               [_os_src(d, "tags") for _o, d in ok[:3]])]


def os_lifebeat(c, an):
    """Lifebeat Monitoring (LBM_INFO tablosu) var / yok; izlenen cihaz listesi okunmaz."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.status.get("lifebeat")]
    if not ok:
        raise NotChecked("LBM_INFO okunamadı (OS .mdf)", "D")
    hit = [(o, d) for o, d in ok if d.options.get("lifebeat")]
    if not hit:
        return []
    return [_f(c, f"OS'te Lifebeat Monitoring yapılandırması var ({_os_names([o for o, _d in hit])}). İzlenen cihaz listesi "
                  "okunamadı; V10.0 SP2'de Lifebeat Monitoring'in cihaz listesinin müşteriyle birlikte kontrol edilmesi gerekir.",
               [_os_src(d, "connections") for _o, d in hit[:3]])]


def os_web_option(c, an):
    """Web Navigator izi (WebNavigator/ProjectData.xml); teklif ister formundaki Web server cevabıyla tutarlılık."""
    ok = _os_with_options(an, "WebNavigator/ProjectData.xml")
    hit = [(o, d) for o, d in ok if d.options.get("web_navigator")]
    ist = getattr(an, "isterler", None)
    answer = ist.get("web_server") if ist is not None and hasattr(ist, "get") else None
    if not hit:
        if answer is True:
            where = (f"okunan {len(ok)} OS klasöründe Web Navigator yapılandırması yok (dosya tespit edilmedi; ayrı Web server "
                     "PC'si olabilir)" if ok else "OS klasörleri taranamadı: Web Navigator yapılandırması tespit edilmedi")
            return [_f(c, f"Teklif ister formunda Web server isteniyor; {where}.", [])]
        return []
    note = ""
    if answer is False:
        note = " Teklif ister formunda Web server istenmiyor; form ile backup farklı."
    elif answer is True:
        note = " Teklif ister formundaki Web server isteği ile tutarlı."
    return [_f(c, f"OS'te Web Navigator yapılandırması var ({_os_names([o for o, _d in hit])}).{note} Web client / Web Server "
                  "lisansı ve Web Navigator'ın V10.0 SP2'deki kurulumu planlanmalı.",
               [_os_src(d, "web_navigator") for _o, d in hit[:3]])]


def os_user_admin(c, an):
    """User Administrator kayıt sayıları (PW_USER / PW_AREA / PW_PERM); şifre okunmaz."""
    rows = _os_details_of(an)
    if not rows:
        return []
    ok = [(o, d) for o, d in rows if d and d.users]
    if not ok:
        raise NotChecked("User Administrator tabloları (PW_USER / PW_AREA) okunamadı")

    def one(d) -> str:
        u = d.users
        head = (f"{u['users']} kullanıcı, {u['groups']} grup" if "users" in u and "groups" in u
                else f"{u.get('users_groups', 0)} kullanıcı + grup kaydı")
        return head + (f", {u['areas']} area" if u.get("areas") else "") + (f", {u['permissions']} yetki" if u.get("permissions") else "")

    hit = [(o, d) for o, d in ok if d.users.get("users_groups") or d.users.get("users")]
    if not hit:
        return []
    txt = "; ".join(f"{o.info.name}: {one(d)}" for o, d in hit[:6])
    return [_f(c, f"OS'te User Administrator yapılandırması var ({txt}). Kullanıcı / grup / yetki aktarımı OS migration sonrası "
                  "doğrulanmalı.", [_os_src(d, "users") for _o, d in hit[:3]])]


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
    Check("HW_CPU410_FW_TCIR", "CPU 410-5H FW (TCiR)", "CPU 410-5H FW < V8.1: TCiR yok", M,
          f"{SW_UPDATE}, 4.3", hw_cpu410_fw_tcir),
    Check("HW_CPU_RT_SFC78", "CPU_RT load display", "CPU_RT yük göstergesi (SFC 78) için CPU FW şartı", L,
          f"{BASIS_README}, 5.2", hw_cpu_rt_sfc78),
    Check("HW_APL_S7400_ONLY", "APL / Basis CPU tipi", "APL / Basis block'ları sadece S7-400 AS için", M,
          f"{APL_README}, 6", hw_apl_s7400_only),
    Check("HW_FF_AB7000", "FF / AB7000", "Profibus Slave AB7000 arkasında FF field device desteklenmiyor", M,
          f"{APL_README}, 6", hw_ff_ab7000),
    Check("HW_DISCONTINUED", "Discontinued modüller", "Released Modules'ta discontinuation tarihi olan modüller", L,
          f"{RELEASED}, Appendix A.1", hw_discontinued),
    # --- Block / library ---
    Check("LIB_APL_V8", "APL library update", "APL V8.x block'ları: library update zorunlu", L, f"{SW_UPDATE}, 9.10.4", lib_apl_v8),   # rutin adım (kullanıcı, 2026-12-09)
    Check("LIB_APL_MULTI_AS", "APL (OS çok AS)", "OS birden fazla AS'ye atanmışsa her AS APL >= V9.0.x olmalı", H,
          f"{SW_UPDATE}, 4.3", lib_apl_multi_as),
    Check("LIB_RESERVED_NUMBERS", "SFC ayrılmış numaralar", "FB245/246/300, FC240-250: SFC için ayrılmış, custom block çakışması", H,
          f"{SW_UPDATE}, 9.5.15", lib_reserved_numbers),
    Check("LIB_LEGACY_AUTHOR", "Eski library author'ları", "Eski PCS 7 (V6/V7.0) library block'ları (DRIVER60/70, COMM60/70)", M,
          f"{SW_UPDATE}, 9.5.8 / 9.5.11", lib_legacy_author),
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
    Check("BLK_CUSTOM", "Custom block'lar", "Custom block'lar (CFC kontrolü gerekli)", H, "-", blk_custom),   # en zor kalem (kullanıcı)
    Check("BLK_UNUSED", "Instance DB'si bulunamayan block'lar", "Instance'sız custom/library FB'ler", L, "-", blk_unused),
    Check("BLK_SYMBOL_MISMATCH", "Symbol ↔ block", "Symbol'de olup block'u olmayan block'lar", M, "-", blk_symbol),
    Check("PROJ_MIN_VERSION", "Proje versiyonu", "Proje en az PCS 7 V7.1 SP4 olmalı", H, f"{SW_UPDATE}, 4.3",
          proj_min_version),
    Check("BLK_FC_SIZE", "FC 64 KB sınırı", "Runtime group FC'leri 64 KB sınırına yakın (MC5LEN)", M, "-", blk_fc_size),
    Check("BLK_KNOW_HOW", "Know-how protection", "Know-how protected block'lar (SUBBLK PASSWORD = 3)", M, "-",
          blk_know_how),
    Check("COMM_STD", "Haberleşme block'ları", "TCON/TSEND/BSEND/PUT/GET/Modbus… kullanımı (parametreler VERİ YOK)", M, "-",
          comm_std),
    Check("COMM_ID_CONFLICT", "Haberleşme ID çelişkisi", "AS-AS block'ının ID'si NetPro'da başka partnere gidiyor", H, "-",
          comm_id_conflict),
    Check("COMM_PEER_MISMATCH", "Haberleşme karşı taraf", "Karşı block yok / ID NetPro'da yok / karşı ID başka partnerde", M, "-",
          comm_peer_mismatch),
    Check("COMM_PEER_UNREAD", "Haberleşme karşı taraf okunmadı", "Karşı AS block klasörü okunmadığı için R_ID eşleşmesi yok", L, "-",
          comm_peer_unread),
    Check("COMM_AS_AS", "AS-AS haberleşme", "AS-AS / multiproject'ler arası haberleşme", M, "-", comm_as_as),
    Check("COMM_HIDDEN", "Tanımsız haberleşme", "PUT/GET/BSEND/BRCV/USEND/URCV block'u var, NetPro'da bağlantı yok", H, "-",
          comm_hidden),
    Check("PROJ_STANDARD", "Proje standart sınıfı", "Standart dışı proje (custom / Siemens dışı block, eski library, add-on)", M, "-",
          proj_standard),
    # --- OS ---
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
    # --- Belgelerden çıkan kurallar ---
    Check("OS_LIMITS", "OS limitleri", "OS server / client sayısı ve OS-AS PO sınırları (OS server 12.000, single 8.500, AS 2.600)",
          M, f"{LICENSES_DOC}, 7.3", os_limits),
    Check("LIC_ARCHIVE_TAGS", "Archive tag lisansı", "OS başına en fazla 80.000 archive tag; WinCC Archive lisansları", L,
          f"{LICENSES_DOC}, 5.5", lic_archive_tags),
    Check("LIC_PDM_TAGS", "PDM tag lisansı", "SIMATIC PDM kullanımı: PDM TAG lisansı (cihaz sayısı), PDM Routing TAG kuralları", M,
          f"{LICENSES_DOC}, 5.9 / 5.11", lic_pdm_tags),
    Check("AS_MIN_PO_MEMORY", "Minimum PO (bellek)", "CPU 41x-5H bellek konfigürasyonuna göre dikkate alınacak minimum PO", L,
          FAQ_PO, as_min_po_memory),
    Check("HW_CPU_PROPS", "CPU properties", "Block update sonrası CPU Local Data, clock ve OB85 ayarları", L,
          f"{SW_UPDATE}, 9.3.3", hw_cpu_props),
    Check("LIB_APL_BASIS_PAIR", "APL / Basis Library", "APL için Basis Library gerekir; update'te tüm library'ler birlikte", L,
          f"{SW_UPDATE}, 8.7", lib_apl_basis_pair),
    Check("HW_RELEASED_DROPPED", "Released Modules geçmişi", "V9.1 listesinde olup V10.0 SP2 listesinde olmayan modüller", M,
          f"{RELEASED_V91}; {RELEASED}", hw_released_dropped),
    Check("OS_LANGUAGE", "OS / PC dili", "Asian text / USB hardlock; eklenen display dillerinde İngilizce mesaj metni", L,
          f"{SW_UPDATE}, 4.2 / 9.5.3", os_language),
    Check("WINCC_SCRIPT_RISK", "WinCC script'leri", "Script'lerde 3rd party ProgID / dış DLL / SQL / Shell kullanımı", M, "-",
          wincc_script_risk),
    # Sona eklendi: mevcut bulguların Finding ID sırası değişmez (teklif Dayanak / Riskler aynı fid'leri kullanır)
    Check("LIB_MASTERDATA_DIFF", "Master data ↔ AS block klasörü", "Master data library ile AS block klasörü arasında FB tipi / sürüm farkı", L,
          "-", lib_masterdata_diff),
    # PK-4: OS detayı (parsers.os_detail) bulguları; sona eklendi (mevcut Finding ID sırası korunur)
    Check("OS_PICTURE_TREE_PH", "Picture tree", "Picture tree picture sayısı ↔ Plant Hierarchy picture nesnesi sayısı", L, "-",
          os_picture_tree_ph),
    Check("OS_TIME_SYNC", "OS saat senkronizasyonu", "OS time synchronization kapalı / yapılandırma kaydı yok", L, "-", os_time_sync),
    Check("OS_CUSTOM_PDL_SCRIPT", "Custom PDL action'ları", "Custom PDL'lerde gömülü C / VBS action (OS migration hacmi)", L, "-",
          os_custom_pdl_script),
    Check("OS_LANG_MISMATCH", "OS dilleri", "Proje dili sayısı ↔ alarm metni dili sayısı", L, "-", os_lang_mismatch),
    Check("OS_CONN_TYPES", "OS bağlantı türleri", "TCP/IP bağlantı kullanımı (partner ve V10.0 SP2 testi)", L, "-", os_conn_types),
    # PK-4 (a): OS_CUSTOM_PDL_SCRIPT gömülü C / VBS action özetini zaten verir; OS_EMBEDDED_SCRIPT ayrı kurulmadı (birleşik)
    Check("OS_TEMPLATE_CONTROL", "OS şablon yapılandırması", "TemplateControl.cfg / PCS7BlockIconMigration.cfg varlığı", L, "-",
          os_template_control),
    Check("OS_TAG_KIND", "OS iç / dış tag", "Tag Management iç (internal) ↔ dış (external) tag ayrımı", L, "-", os_tag_kind),
    Check("OS_LIFEBEAT", "Lifebeat Monitoring", "Lifebeat Monitoring yapılandırması (LBM_INFO); izlenen cihaz listesi", L, "-",
          os_lifebeat),
    Check("OS_WEB_OPTION", "Web Navigator", "Web Navigator izi ↔ teklif ister formundaki Web server", L, "-", os_web_option),
    Check("OS_USER_ADMIN", "User Administrator", "OS kullanıcı / grup / yetki kayıt sayıları (şifre okunmaz)", L, "-",
          os_user_admin),
]


def get_check(check_id: str) -> Check:
    for c in CHECKS:
        if c.id == check_id:
            return c
    raise KeyError(check_id)


def run_checks(an) -> None:
    try:
        from .readiness import apply_role_evidence
        apply_role_evidence(an)        # rolü addan çıkmayan OS projeleri: NetPro PC station kanıtıyla rol (kanıt yoksa değişmez)
    except Exception as e:  # noqa: BLE001 - rol kanıtı hatası kontrolleri durdurmaz
        an.not_checked.append(("OS_ROLE_EVIDENCE", f"hata: {e}"))
    for c in CHECKS:
        if c.func is None:
            an.not_checked.append((c.id, "henüz implement edilmedi"))
            continue
        try:
            an.findings.extend(c.func(c, an))
        except NotChecked as e:
            an.not_checked.append((c.id, ReasonText(str(e), e.reason_class)))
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
    "LIB_MASTERDATA_DIFF": ("Farklı sürümlü / master data'da olmayan block tiplerini library update öncesi master data ile hizala; "
                            "hangi tarafın güncel olduğunu SIMATIC Manager'da (library / block tipleri) kontrol et.", "Siemens"),
    "LIB_INTERFACE": ("Interface'i değişen tipler için pin bağlantılarını dry-run'da kontrol et.", "Siemens"),
    "IM_DRV": ("IM_DRV instance'ları system chart'taysa update öncesi geçici CFC chart'lara taşı.", "Siemens"),
    "HW_BOX_RTX": ("BOX RTX için yeni donanım / çözüm teklif et.", "Siemens + Müşteri"),
    "HW_AS_RTX": ("RTX tipini (BOX RTX / AS RTX) ve WinLC RTX sürümünü müşteriden teyit et; AS RTX ise [1] 9.3.4 adımlarını planla, "
                  "BOX RTX ise donanım değişimi.", "Siemens + Müşteri"),
    "HW_CPU_PRE_0499": ("CPU'yu V10.0 SP2'de desteklenen CPU ile değiştir (H-CPU ise 410-5H migration planı).", "Siemens + Müşteri"),
    "HW_CPU_EXT_DRIVER_FW": ("CPU FW'yi >= V3.0'a yükselt veya CPU'yu değiştir; driver generator sonrası complete compile.", "Siemens"),
    "HW_CPU_INT_PN": ("Internal PN interface kullanımını teyit et; kullanılıyorsa harici CP 443-1 / CPU değişimi planla.", "Siemens + Müşteri"),
    "HW_ET200SP_IM": ("IM155-6 PN HF FW >= V3.1 olduğunu teyit et veya modülü uygun IM'e taşı.", "Siemens"),
    "HW_UNSUPPORTED_CP": ("PC station CP'lerini Released Modules'a karşı kontrol et; listede yoksa onaylı CP ile değiştir.", "Siemens + Müşteri"),
    "HW_DIAG_REPEATER": ("6ES7 972-0AB00-0XA0'ı AB01 ile değiştirmeyi planla.", "Siemens + Müşteri"),
    "HW_CPU410_FW_TCIR": ("CPU FW'sini >= V8.1'e yükselt.", "Siemens"),
    "HW_CPU_RT_SFC78": ("CPU FW'sini güncelle veya CPU_RT load display beklentisini düzelt.", "Siemens"),
    "HW_APL_S7400_ONLY": ("S7-400 dışı CPU'daki APL / Basis kullanımını teyit et.", "Siemens"),
    "HW_FF_AB7000": ("AB7000 arkasındaki FF cihazlar için alternatif entegrasyon planla.", "Siemens"),
    "HW_DISCONTINUED": ("Discontinued modüller için yedek parça / lifecycle planı çıkar (upgrade kapsamında değişim gerekmez).", "Müşteri"),
    "LIB_APL_MULTI_AS": ("OS'in bağlı olduğu AS'lerde V8.x APL block'larını APL V9.0.x+ ile güncelle (OS-AS ataması NetPro'dan).", "Siemens"),
    "LIB_RESERVED_NUMBERS": ("Çakışan block'u başka numaraya taşı (symbol table güncelle), sonra SFC convert + complete compile.", "Siemens + Müşteri"),
    "LIB_LEGACY_AUTHOR": ("Eski library block'larını APL / Basis karşılığına taşı veya custom ilan et (block bazlı karar).", "Siemens"),
    "BLK_PA_CPU_MANUAL": ("Her AS'de PA_CPU'yu CFC library'den block folder'a elle kopyala.", "Siemens"),
    "LIB_STD_LIB": ("Eski Standard Library block'ları için V7.1 paketleri veya APL'e geçiş kararı al.", "Siemens + Müşteri"),
    "AS_SIZE": ("Büyük AS için compile / test süresini iş planında ayrı kalem yap.", "Siemens"),
    "LICENSES": ("Verilmiş ALM export'unu lisans tablosuyla karşılaştır; yoksa PCS 7 License Information ve ALM key listesini müşteriden al; upgrade paketlerini belirle.", "Müşteri"),
    "CAS_PH": ("CAS yerine Process Historian geçişini planla; .PCK dosyalarını sil. PH / IS sürümünü teyit et: PH, OS server'lardan "
               "ÖNCE yükseltilir; OS değişirse Windows Server 2019/2022 ve tam backup/restore gerekir.", "Siemens + Müşteri"),
    "BLK_CUSTOM": ("Custom block source'larını iste; dry-run'da compile ve fonksiyon testi yap.", "Siemens + Müşteri"),
    "BLK_UNUSED": ("Instance'sız block'ların gerçekten kullanılmadığını teyit et (multi-instance olabilir).", "Siemens"),
    "BLK_SYMBOL_MISMATCH": ("Symbol table ile block klasörünü SIMATIC Manager'da karşılaştır.", "Siemens"),
    "PROJ_MIN_VERSION": ("Projenin PCS 7 sürümünü teyit et; V7.1 SP4 öncesiyse belgelenmiş geçiş yolu için Siemens desteğine danış.", "Siemens"),
    "BLK_FC_SIZE": ("Büyük runtime group'ları dry-run öncesi böl; compile sonucunu kontrol et.", "Siemens"),
    "BLK_KNOW_HOW": ("Know-how protected block'lar iş planında not edilsin; içerikleri incelenemez.", "Siemens"),
    "COMM_STD": ("Bağlantı parametrelerini (ID, R_ID, IP, port) ve NetPro'yu kontrol et; karşı tarafı teyit et.", "Siemens + Müşteri"),
    "COMM_ID_CONFLICT": ("Block'un ID parametresini NetPro'daki AS-AS bağlantısının Local ID'siyle karşılaştır; yanlışsa düzelt, dry-run'da haberleşmeyi test et.", "Siemens"),
    "COMM_PEER_MISMATCH": ("NetPro bağlantısı ile her iki AS'teki block ID / R_ID'lerini karşılaştır; eksik veya yanlış tarafı düzelt.", "Siemens"),
    "COMM_PEER_UNREAD": ("Karşı AS'in block klasörünü backup'a ekle veya ID / R_ID'yi SIMATIC Manager'dan kontrol et.", "Siemens"),
    "COMM_AS_AS": ("Karşı taraf AS / sistemleri ve haberleşme şeklini müşteriyle teyit et.", "Müşteri"),
    "COMM_HIDDEN": ("Karşı CPU/sistemleri müşteriyle teyit et; sahada haberleşme testi planla.", "Siemens + Müşteri"),
    "PROJ_STANDARD": ("Standart dışı kalemleri (custom / Siemens dışı block, eski library, add-on) iş planında "
                      "ayrı kalem olarak kapsama ekle; custom block kaynak kodlarını müşteriden iste.", "Siemens + Müşteri"),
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
    "OS_LIMITS": ("Aşılan sınır için OS / AS bölünmesini planla; limit değerlerini Licenses V10.0 7.3 ile doğrula.", "Siemens + Müşteri"),
    "LIC_ARCHIVE_TAGS": ("Archive tag sayısını mevcut WinCC Archive lisanslarıyla karşılaştır (License Information / ALM).", "Müşteri"),
    "LIC_PDM_TAGS": ("PDM ile yönetilen cihaz sayısını ve PDM Routing kullanımını müşteriden al; PDM TAG lisansını buna göre belirle.",
                     "Müşteri"),
    "AS_MIN_PO_MEMORY": ("CPU bellek konfigürasyonunu (code / data MB) HW Config'ten al; minimum PO tablosuyla karşılaştır.", "Siemens"),
    "HW_CPU_PROPS": ("Update sonrası CPU properties'te Local Data boyutunu, clock ve OB85 ayarlarını kontrol et.", "Siemens"),
    "LIB_APL_BASIS_PAIR": ("APL ve Basis Library'yi birlikte güncelle; Basis Library'nin kurulu olduğunu doğrula.", "Siemens"),
    "HW_RELEASED_DROPPED": ("V10.0 SP2'de released olmayan modülleri değiştir; halefi belli olmayanlar için halef modülü Released Modules / Compatibility Tool ile belirle.",
                            "Siemens + Müşteri"),
    "OS_LANGUAGE": ("PC işletim sistemi dilini ve eklenecek display dillerini müşteriden teyit et; Asian text varsa USB hardlock planla.", "Müşteri"),
    "WINCC_SCRIPT_RISK": ("Script'leri V10.0 SP2'de test et; 3rd party bileşenlerin uyumunu teyit et.", "Siemens"),
    "OS_PICTURE_TREE_PH": ("Picture tree ile PH picture sayısı farkının nedenini OS Project Editor / PH'de netleştir.", "Siemens"),
    "OS_TIME_SYNC": ("OS PC time synchronization ayarını (AS saat kaynağı dahil) müşteriyle teyit et.", "Müşteri"),
    "OS_CUSTOM_PDL_SCRIPT": ("Gömülü action'lı custom picture'ları V10.0 SP2'de aç ve test et; migration süresine ekle.", "Siemens"),
    "OS_LANG_MISMATCH": ("Proje ve alarm metni dillerini karşılaştır; eksik dil metinlerini müşteriyle tamamla.", "Müşteri"),
    "OS_CONN_TYPES": ("TCP/IP bağlantıların partner'ını belirle; AS ise named connection'a çevirmeyi değerlendir.", "Siemens"),
    "OS_TEMPLATE_CONTROL": ("OS migration sonrası faceplate / block icon şablon atamalarını V10.0 SP2'de kontrol et.", "Siemens"),
    "OS_TAG_KIND": ("Dış tag'lerin bağlantılarını V10.0 SP2'de test et; iç tag'leri OS migration sonrası doğrula.", "Siemens"),
    "OS_LIFEBEAT": ("Lifebeat Monitoring'in izlenen cihaz listesini müşteriden al; V10.0 SP2'de yeniden yapılandır.", "Müşteri"),
    "OS_WEB_OPTION": ("Web client sayısını ve Web Navigator / Web Server lisansını müşteriyle teyit et; ister formuyla karşılaştır.", "Müşteri"),
    "OS_USER_ADMIN": ("Kullanıcı / grup / yetki listesini müşteriden al; OS migration sonrası User Administrator'da doğrula (şifreler aktarılmaz).", "Müşteri"),
}


def action_for(check_id: str) -> tuple[str, str]:
    """(aksiyon, sorumlu); tanımsızsa ('', '') -> QA hatası."""
    return ACTIONS.get(check_id, ("", ""))
