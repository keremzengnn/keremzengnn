"""
SUBBLK.DBF  (ombstx/offline/<id>/SUBBLK.DBF + SUBBLK.DBT) parser'ı.

Gerçek bir PCS 7 V8.1 projesiyle (6 adet S7-400H) test edilmiş referans implementasyondan taşındı.
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .._vendor import dbfread
from .._vendor.dbfread.field_parser import FieldParser
from . import s7iface

# SUBBLKTYP kodları (doğrulananlar)
SUBBLK_FB = "00004"
SUBBLK_FC = "00005"
SUBBLK_OB = "00008"
SUBBLK_DB = "00010"
SUBBLK_SFB = "00015"
SUBBLK_SFC = "00013"

# Ana (MC7 / header) kayıtları: S7 block tipi kodu (0x08 OB, 0x0A DB, 0x0C FC, 0x0D SFC, 0x0E FB, 0x0F SFB).
# 00004 / 00005 = FB / FC'nin plaintext interface kaydı (sadece offline oluşturulmuş block'larda var; PLC'den yüklenen,
# bazı korumalı block'larda yok). Sayım iki kaydın birleşimiyle yapılır. Kaynak: gerçek proje kayıt sayıları +
# açık kaynak STEP 7 V5 okuyucusu (DotNetSiemensPLCToolBoxLibrary, BlocksOfflineFolder.cs).
SUBBLK_FB_MAIN = "00014"
SUBBLK_FC_MAIN = "00012"
MAIN_KIND = {SUBBLK_FB_MAIN: "FB", SUBBLK_FC_MAIN: "FC", SUBBLK_OB: "OB", SUBBLK_DB: "DB", SUBBLK_SFC: "SFC",
             SUBBLK_SFB: "SFB"}
# Bilinen alt kayıtlar (sayılmaz, Unknown'a da yazılmaz): plaintext interface / yorum / DB yapısı / VAT
KNOWN_SUBRECORDS = {"00001", "00003", "00006", "00007", "00009", "00017", "00018", "00019", "00020", "00021", "00022",
                    "00027", "00038", "00066",
                    # Gerçek projede block sayılarıyla birebir örtüşen ek alt kayıtlar (anlamı bilinmiyor, sayılmaz):
                    # 24/67 OB, 25/64 FB, 26/65 FC, 70 SFC, 71 SFB
                    "00024", "00025", "00026", "00064", "00065", "00067", "00070", "00071"}
# Bilerek EKLENMEYENLER: 00029, 00030, 00039, 00069 (gerçek projelerde 25/26/64/65 ile birlikte görülüyor).
# Açık kaynak STEP 7 V5 okuyucusu (DotNetSiemensPLCToolBoxLibrary BlocksOfflineFolder.cs, 2026-10-24 kontrol) sadece
# 1/3-10/12-15/17-19/21/22/27/38 kodlarını yorumluyor; 0x14 (20) ve 0x42 (66) için "Need to check" diyor; 29/30/39/69
# hiç geçmiyor. Anlamları için güvenilir kaynak yok -> Unknown'da görünmeye devam eder (sayılmaz, kayıp yok).
KNOW_HOW_PASSWORD = 3        # ana kayıtta PASSWORD = 3 -> know-how protection (açık kaynak okuyucu; ÇIKARIM)

# SSBPART'tan okunan FB numarası bunun üstündeyse geçersiz kabul edilir.
MAX_VALID_FB_NUMBER = 8191

# DBF/DBT byte'larını 1:1 str'ye çevirir. dbfread language driver 0x00'da 'ascii' seçer;
# char_decode_errors='ignore' ile birlikte bu, SSBPART memo'sundaki >= 0x80 byte'ları
# sessizce siler ve FB numaralarını bozar (ör. FB1990 = C6 07 -> 07 ..).
DBF_ENCODING = "latin1"

# Block header USERNAME (author) -> library eşlemesi
AUTHOR_LIBRARY = {
    "AdvLib": "APL",            # AdvLib81 = APL V8.1, AdvLib82 = APL V8.2 ...
    "AdvLibLM": "Logic Matrix",
    "AdvLibIL": "PCS 7 Industry Library",   # IL_BS, IL_BR … (APL değil)
    "DRIVER": "Basis Library",  # DRIVER81 = Basis Library V8.1
    "ELEMENTA": "CFC ELEMENTA",
    "ELEM_300": "CFC ELEMENTA",
    "ELEM_400": "CFC ELEMENTA",
    "ES_MAP": "CFC generated",  # CFC'nin ürettiği FC/DB'ler
    "ES_SFC": "SFC system",
    "COMM71": "PCS 7 Library V7.1",
    "F_SAFE": "S7 F Systems Failsafe Blocks",  # F_SAFE13 = V1_3
    "SIMATIC": "SIMATIC system / Standard Library",
    "SIEMENS": "Siemens add-on (ör. Modbus TCP)",
}


def decode_block_version(v: int | None) -> str:
    """VERSION alanı tek byte: high nibble major, low nibble minor. 0x30 -> '3.0'."""
    if not v:
        return "-"
    return f"{v >> 4}.{v & 15}"


# Header'ı boş olsa da isminden tanınan Siemens standart block'ları (S7 Standard Library / Communication Blocks,
# CP PtP library, IEC). Kaynak: block adı (ÇIKARIM) -> custom sayılmaz.
STANDARD_BLOCK_NAMES = {"TCON", "TDISCON", "TSEND", "TRCV", "TUSEND", "TURCV", "TSEND_C", "TRCV_C", "P_SND_RK",
                        "P_RCV_RK", "P_PRINT_RK", "PUT", "GET", "BSEND", "BRCV", "USEND", "URCV", "AG_SEND",
                        "AG_RECV", "AG_LSEND", "AG_LRECV", "AG_CNTRL", "R_TRIG", "F_TRIG", "TP", "TON", "TOF",
                        "CTU", "CTD", "CTUD", "SFC_RTS"}
STANDARD_LIBRARY = "Siemens Standard Library (isimden)"


# Siemens author kalıpları (sırayla denenir; ilk eşleşen library'yi verir). Sürüm hane sayısı değişir:
# AdvLib91 (V9.1) / AdvLb100 (V10.0, ÇIKARIM), DRIVER81 / DRIVR100. Teyitsiz kodlar (BTECN100, LibBCM, S7LibIL,
# IK_RTSYS, AdvLibMK …) BİLEREK yok: Siemens sayılmaz -> "Tanınmayan author".
_AUTHOR_PATTERNS = [
    # DRIVER60 = eski PCS 7 Library V6.x (Basis Library DEĞİL): DRIV(ER|R)\d{2,3} kalıbından önce gelmeli
    (re.compile(r"^(BASIS|TECHN|CHN|COMM|DRIVER)6\d\w*$", re.I), "PCS 7 Library V6.x"),   # eski PCS 7 Library (Siemens)
    (re.compile(r"^AdvLibLM\w*$", re.I), "Logic Matrix"),
    (re.compile(r"^AdvLibIL\w*$", re.I), "PCS 7 Industry Library"),
    (re.compile(r"^AdvLi?b\d{2,3}$", re.I), "APL"),
    (re.compile(r"^DRIV(ER|R)\d{2,3}$", re.I), "Basis Library"),
    (re.compile(r"^(ELEMENTA|ELEM_[34]00)$", re.I), "CFC ELEMENTA"),
    (re.compile(r"^ES_MAP\w*$", re.I), "CFC generated"),
    (re.compile(r"^ES_SFC\w*$", re.I), "SFC system"),
    # BASIS71 / TECHN71 / CHN71 / COMM71 (CHN71: CH_AI / CH_AO / CH_DI / CH_DO kanal block'ları) = PCS 7 Library V7.1
    (re.compile(r"^(BASIS|TECHN|CHN|COMM)7\d\w*$", re.I), "PCS 7 Library V7.1"),
    (re.compile(r"^RED_IO\d{2}$", re.I), "Redundant IO library"),     # RED_IN / RED_OUT / RED_DIAG / RED_STAT (Siemens)
    (re.compile(r"^DRVPCS7\w*$", re.I), "Drive ES PCS 7 library"),       # SINAMICS / MICROMASTER block'ları (Siemens add-on)
    (re.compile(r"^F_SAFE\w*$", re.I), "S7 F Systems Failsafe Blocks"),
    (re.compile(r"^SIMATIC\w*$", re.I), "SIMATIC system / Standard Library"),
    (re.compile(r"^SIEMENS\w*$", re.I), "Siemens add-on (ör. Modbus TCP)"),
    # SEA: kullanıcı teyidi (2026-12-10) Siemens'e ait; add-on (Modbus vb.) kategorisinden ayrı, normal library (listelenmez)
    (re.compile(r"^SEA$", re.I), "Siemens library (SEA)"),
]


def classify_author(author: str, name: str = "") -> str:
    """Author string'inden library adını döndür (kalıp eşleşmesi). Author boşsa standart block adı denenir."""
    a = author.strip()
    if not a:
        if name.strip().upper() in STANDARD_BLOCK_NAMES:
            return STANDARD_LIBRARY
        return "custom/unknown"
    for pat, lib in _AUTHOR_PATTERNS:
        if pat.match(a):
            return lib
    return "custom"


def is_siemens_author(author: str) -> bool:
    """Author Siemens library kalıbına uyuyor mu (teyitli kalıplar; teyitsiz kodlar False)."""
    a = (author or "").strip()
    return bool(a) and any(p.match(a) for p, _ in _AUTHOR_PATTERNS)


_INTEGRATORS: set | None = None


def known_integrators() -> set:
    """data/known_integrators.json -> {BÜYÜK HARF author kodları} (kullanıcı genişletir)."""
    global _INTEGRATORS
    if _INTEGRATORS is None:
        try:
            p = Path(__file__).resolve().parent.parent / "data" / "known_integrators.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            items = data.get("integrators", []) if isinstance(data, dict) else data
            _INTEGRATORS = {str(x).strip().upper() for x in items if str(x).strip()}
        except (OSError, ValueError):
            _INTEGRATORS = {"BM", "MANAR", "UK"}
    return _INTEGRATORS


def is_known_integrator(author: str) -> bool:
    return (author or "").strip().upper() in known_integrators()


# Block kategorileri (envanter, rapor, Excel, checks tek tanım)
CAT_CUSTOM = "Custom"
CAT_PROTECTED_NON_SIEMENS = "Şifreli, tanınmayan author"
CAT_UNKNOWN_AUTHOR = "Tanınmayan author"
CAT_MODBUS = "Modbus"
CAT_ADDON = "Siemens add-on"
CAT_COMM = "Haberleşme"
CAT_LM = "Logic Matrix"
CAT_SFC = "SFC"
CAT_FSYS = "F-System"
CAT_V71 = "PCS 7 Library V7.1"
CAT_HEADERLESS = "Header'sız"
# Custom kod sayılan (kendi yazılmış / üçüncü taraf) kategoriler
CUSTOM_LIKE = (CAT_CUSTOM, CAT_PROTECTED_NON_SIEMENS, CAT_UNKNOWN_AUTHOR, CAT_HEADERLESS)

_STD_LIBS = {"APL", "Basis Library", "PCS 7 Industry Library", "CFC ELEMENTA", "CFC generated",
             "SIMATIC system / Standard Library", "Redundant IO library", "PCS 7 Library V6.x", "Drive ES PCS 7 library",
             "Siemens library (SEA)"}


def block_category(header, protected: bool, symbol: str = "") -> str | None:
    """Block 'özel' listede hangi kategoride? None = normal Siemens library block'u (şifreli olsa da listelenmez).
    Header'sız block'ta isim yoksa ``symbol`` (symbol table adı) kullanılır."""
    from ..analyze import is_f_block_name        # lazy: analyze/checks bu modülü import eder
    from ..checks import STD_COMM
    author = (header.author or "").strip()
    name = (header.name or symbol or "").strip().upper()
    lib = classify_author(author, name)
    unknown = lib in ("custom", "custom/unknown")
    if name in STD_COMM and (name.startswith("MB_") or name.startswith("MODBUS")):
        return CAT_MODBUS
    if lib.startswith("Siemens add-on"):
        return CAT_ADDON
    if lib == "Logic Matrix":
        return CAT_LM
    if lib == "S7 F Systems Failsafe Blocks" or (unknown and is_f_block_name(name)):
        return CAT_FSYS
    if lib == "PCS 7 Library V7.1":
        return CAT_V71
    if lib == "SFC system":
        return None                  # Siemens SFC system block'u: özel değil (LIB_SFC kontrolü library'den çalışır; kullanıcı)
    if name in STD_COMM:
        return CAT_COMM
    if lib in _STD_LIBS or lib == STANDARD_LIBRARY or name in STANDARD_BLOCK_NAMES:
        return None
    if unknown:
        if not author:
            return CAT_HEADERLESS
        if is_known_integrator(author):
            return CAT_CUSTOM
        return CAT_PROTECTED_NON_SIEMENS if protected else CAT_UNKNOWN_AUTHOR
    return None


# Dahili köken sınıfı (origin_class; kullanıcıya gösterilmez; `block_category` DEĞİŞMEZ). THIRD PARTY için backup'ta kanıt yok:
# hiçbir kural bu sınıfı atamaz (üçüncü taraf library author kodu listesi yok).
ORIGIN_SIEMENS_STANDARD = "SIEMENS STANDARD"
ORIGIN_PCS7_LIBRARY = "PCS 7 LIBRARY"
ORIGIN_ADDON = "ADD-ON"
ORIGIN_CUSTOMER = "CUSTOMER"
ORIGIN_INTEGRATOR = "SYSTEM INTEGRATOR"
ORIGIN_THIRD_PARTY = "THIRD PARTY"
ORIGIN_UNKNOWN = "UNKNOWN"
# `_SC` kodları (Standard Chemistry; kullanıcı kararı K-2, 2026-12-16): Siemens kaynaklı ama Basis / APL / Industry Library gibi
# genel standart library DEĞİL, projeye özel; müşteri / entegratör kodu da sayılmaz. `block_category` değişmez: özel blok olarak
# listelenir ve sayılır (upgrade'de kendi kaynağı / uyumluluk bilgisi ayrıca doğrulanmalı).
ORIGIN_SIEMENS_SPECIAL = "SIEMENS PROJE ÖZEL LIBRARY"
ORIGIN_CLASSES = (ORIGIN_SIEMENS_STANDARD, ORIGIN_PCS7_LIBRARY, ORIGIN_ADDON, ORIGIN_SIEMENS_SPECIAL, ORIGIN_CUSTOMER,
                  ORIGIN_INTEGRATOR, ORIGIN_THIRD_PARTY, ORIGIN_UNKNOWN)
_SC_RE = re.compile(r"_SC$", re.I)


def origin_class(header, protected: bool = False, symbol: str = "") -> str:
    """Block'un dahili köken sınıfı (7 sınıf + `_SC` için 'SIEMENS PROJE ÖZEL LIBRARY'). ÇIKARIM: author / isim kalıbından."""
    author = (header.author or "").strip()
    fam = (getattr(header, "family", "") or "").strip()
    name = (header.name or symbol or "").strip().upper()
    lib = classify_author(author, name)
    cat = block_category(header, protected, symbol)
    if cat == CAT_CUSTOM or (author and is_known_integrator(author)):
        return ORIGIN_INTEGRATOR
    if cat in (CAT_PROTECTED_NON_SIEMENS, CAT_UNKNOWN_AUTHOR, CAT_HEADERLESS):
        if _SC_RE.search(author) or _SC_RE.search(fam):
            return ORIGIN_SIEMENS_SPECIAL
        return ORIGIN_UNKNOWN
    if cat in (CAT_MODBUS, CAT_ADDON) or lib in ("Redundant IO library", "Drive ES PCS 7 library") or lib.startswith("Siemens add-on"):
        return ORIGIN_ADDON
    if cat == CAT_COMM or lib in (STANDARD_LIBRARY, "SIMATIC system / Standard Library", "SFC system") \
            or name in STANDARD_BLOCK_NAMES:
        return ORIGIN_SIEMENS_STANDARD
    if cat in (CAT_LM, CAT_FSYS, CAT_V71) or lib in _STD_LIBS:
        return ORIGIN_PCS7_LIBRARY
    if cat == CAT_FSYS:
        return ORIGIN_PCS7_LIBRARY
    return ORIGIN_UNKNOWN


def unknown_authors(bf_or_headers) -> list[str]:
    """Siemens kalıbına uymayan, bilinen integratör olmayan author'lar (sıralı, tekil)."""
    headers = getattr(bf_or_headers, "blocks", bf_or_headers)
    out = {(h.author or "").strip() for h in headers}
    return sorted(a for a in out if a and not is_siemens_author(a) and not is_known_integrator(a))


# BLKLANG kodu -> dil (S7 block header dil kodları; 4 = SCL, APL/Basis block'ları SCL ile yazılmıştır)
BLOCK_LANGUAGES = {1: "STL", 2: "LAD", 3: "FBD", 4: "SCL", 5: "DB", 6: "GRAPH"}


def lang_name(code: str) -> str:
    """'00001' -> 'STL'; bilinmeyen kod 'kod N' olarak döner, boş kod ''."""
    c = str(code or "").strip()
    if not c.isdigit():
        return c
    n = int(c)
    return BLOCK_LANGUAGES.get(n, f"kod {n}") if n else ""


@dataclass
class BlockHeader:
    kind: str          # FB / FC / ...
    number: int
    family: str
    name: str
    version: str
    author: str
    lang: str          # BLKLANG ham kodu ('00001'); okunur ad: lang_name / .language
    timestamp: datetime.datetime | None = None   # ana kaydın TIMESTAMP1'i (block'un son değişiklik zamanı); None = okunamadı

    @property
    def language(self) -> str:
        return lang_name(self.lang)

    @property
    def library(self) -> str:
        return classify_author(self.author, self.name)


@dataclass
class BlockFolder:
    path: Path
    n_records: int = 0
    counts: dict = field(default_factory=dict)          # {'FB': 66, 'FC': ..., 'DB': ..., 'OB': ...}
    blocks: list = field(default_factory=list)          # [BlockHeader] (FB + isimli FC)
    db_families: collections.Counter = field(default_factory=collections.Counter)
    instances_per_fb: collections.Counter = field(default_factory=collections.Counter)  # {(kind, nr): count}
    memo_available: bool = False
    # SSBPART'ı instance gibi görünen ama FB numarası çözülemeyen / geçersiz DB sayısı.
    unresolved_instances: int = 0
    bad_records: int = 0          # BLKNUMBER okunamayan kayıt (atlandı)
    truncated_records: int = 0    # header'daki kayıt sayısına göre dosyada olmayan (kesik DBF) kayıt sayısı
    protected: set = field(default_factory=set)      # {(kind, nr)} know-how protected (PASSWORD = 3)
    local_data: dict = field(default_factory=dict)   # {(kind, nr): LOCDATALEN} (block'un kendi local data'sı)
    code_len: dict = field(default_factory=dict)     # {(kind, nr): MC5LEN} derlenmiş kod boyutu (byte), ana kayıttan
    other_types: collections.Counter = field(default_factory=collections.Counter)  # bilinen 6 tip dışı SUBBLKTYP
    # Instance çözümleme tanısı: {neden: DB sayısı} + ilk örnekler [(DB no, neden, SSBPART ilk byte'lar hex)].
    # Nedenler: INSTANCE_ISSUE_* sabitleri. Sadece EMPTY / SHORT / RANGE unresolved_instances'a sayılır.
    unresolved_reasons: collections.Counter = field(default_factory=collections.Counter)
    unresolved_examples: list = field(default_factory=list)
    ssb_kind: collections.Counter = field(default_factory=collections.Counter)   # {SSBPART byte0: DB sayısı}
    memo_format: str = ""                 # DBT header'ından: 'db3' / 'db4' ('' = DBT okunmadı)
    memo_block_size: int = 0
    memo_seen: dict = field(default_factory=dict)      # memo bazında tespit: {'db4': n, 'db3': n}
    memo_issues: dict = field(default_factory=dict)    # DBT okuma anomalileri {neden: n}
    # Program boyutu (ana kayıtlardan MC5LEN toplamı): kod = OB + FC + FB, veri = DB. SFB / SFC (system) dahil değil.
    data_len: dict = field(default_factory=dict)       # {(kind, nr): MC5LEN} DB'ler (yalnız > 0)
    code_bytes: int = 0
    data_bytes: int = 0
    # Multi-instance: FB'nin plaintext interface kaydındaki (SUBBLKTYP 00004) VAR bölümü `ad : FB n;` / `: SFB n;`.
    # {(çağrılan kind, nr): [(kapsayan kind, nr), ...]} — her deklarasyon bir kayıt (BSEND0 + BSEND1 -> iki kez).
    multi_instances: dict = field(default_factory=dict)
    interface_fbs: set = field(default_factory=set)     # plaintext interface kaydı okunabilen FB numaraları
    # ID + R_ID parametresi olan (SEND_R / S7_3_SND tipi) FB'lerin skaler giriş yerleşimi: {('FB', nr): [IfaceParam]}
    comm_ifaces: dict = field(default_factory=dict)
    # Klasördeki en yeni block zamanı (ana kayıtların TIMESTAMP1'i, OB/FB/FC/DB); None = okunamadı
    newest_block_ts: datetime.datetime | None = None
    # Block başına zaman damgası: {(kind, nr): datetime} (OB/FB/FC/DB ana kaydının TIMESTAMP1'i; aynı block'ta birden çok kayıt: en yeni)
    block_ts: dict = field(default_factory=dict)
    # CFC / SFC'nin ürettiği (author ES_MAP) ana FC / DB kayıtları, BLOCKNAME tür adına göre: {'GROUP': n, 'ACTION': n, ...};
    # bilinmeyen ad 'diğer'. Ayrıntı: chart_counters().
    cfc_counts: collections.Counter = field(default_factory=collections.Counter)

    @property
    def is_empty(self) -> bool:
        return self.n_records == 0


ES_MAP_AUTHOR = "ES_MAP"
# CFC / SFC'nin ürettiği block'ların BLOCKNAME'indeki sabit tür adları (Siemens): FC ve DB.
CFC_FC_TYPES = ("GROUP", "TASK", "ACTION", "TRANS")
CFC_DB_TYPES = ("INSTANCE", "CHAIN_DB", "POOL")
CFC_OTHER = "diğer"


def _cfc_type(kind: str, blockname) -> str:
    n = str(blockname or "").strip().upper()
    return n if n in (CFC_FC_TYPES if kind == "FC" else CFC_DB_TYPES) else CFC_OTHER


SFC_RTS_FB = 300       # SFC runtime system block'u (FB300 = SFC_RTS); instance sayısı = SFC chart sayısı


def chart_counters(bf: "BlockFolder") -> dict:
    """CFC / SFC sayaçları (ES_MAP kayıtları + FB300 instance). Chart içeriği okunmaz: yalnız adetler.
    runtime_groups = GROUP FC; sfc_charts = FB300 instance (memo yoksa ACTION FC); sfc_types = CHAIN_DB - FB300 instance
    (SFC type instance'ları da CHAIN_DB'dir; yalnız FB300 instance biliniyorsa). Kayıt yoksa boş dict."""
    c = bf.cfc_counts
    if not any(c.values()):
        return {}
    fb300 = bf.instances_per_fb.get(("FB", SFC_RTS_FB), 0) if bf.memo_available else None
    out = {"runtime_groups": c.get("GROUP", 0), "tasks": c.get("TASK", 0), "cfc_instances": c.get("INSTANCE", 0),
           "pools": c.get("POOL", 0), "sfc_actions": c.get("ACTION", 0), "sfc_trans": c.get("TRANS", 0),
           "chain_db": c.get("CHAIN_DB", 0), "fb300": fb300}
    out["sfc_charts"] = fb300 if fb300 is not None else out["sfc_actions"]
    out["sfc_types"] = max(0, out["chain_db"] - fb300) if fb300 is not None and out["chain_db"] else 0
    notes = []
    if out["sfc_actions"] != out["sfc_trans"]:
        notes.append(f"SFC ACTION FC ({out['sfc_actions']}) ≠ TRANS FC ({out['sfc_trans']})")
    if fb300 is not None and (out["sfc_actions"] or fb300) and fb300 != out["sfc_actions"]:
        notes.append(f"FB300 instance ({fb300}) ≠ SFC ACTION FC ({out['sfc_actions']})")
    if fb300 is not None and out["chain_db"] and out["chain_db"] < fb300:
        notes.append(f"CHAIN_DB ({out['chain_db']}) < FB300 instance ({fb300})")
    out["notes"] = notes
    return out


_KIND = {SUBBLK_FB: "FB", SUBBLK_FC: "FC", SUBBLK_OB: "OB", SUBBLK_DB: "DB"}

# SSBPART byte0 (açık kaynak okuyucu: 0x05 normal / global DB, 0x0A FB instance, 0x0B SFB instance)
SSB_GLOBAL_DB, SSB_FB_INSTANCE, SSB_SFB_INSTANCE = 0x05, 0x0A, 0x0B
INSTANCE_ISSUE_EMPTY = "SSBPART memo referansı var ama DBT'de veri yok (boş memo)"
INSTANCE_ISSUE_SHORT = "SSBPART instance işaretli (byte0 0x0A/0x0B) ama 3 byte'tan kısa"
INSTANCE_ISSUE_RANGE = f"SSBPART FB numarası geçersiz (> {MAX_VALID_FB_NUMBER})"
INSTANCE_ISSUE_KIND = "SSBPART byte0 bilinmiyor (0x05 global / 0x0A FB / 0x0B SFB değil) -> instance sayılmadı"
_COUNTED_ISSUES = (INSTANCE_ISSUE_EMPTY, INSTANCE_ISSUE_SHORT, INSTANCE_ISSUE_RANGE)
MAX_ISSUE_EXAMPLES = 20


def _instance_issue(bf: "BlockFolder", db_nr: int, reason: str, raw: bytes) -> None:
    bf.unresolved_reasons[reason] += 1
    if reason in _COUNTED_ISSUES:
        bf.unresolved_instances += 1
    if len(bf.unresolved_examples) < MAX_ISSUE_EXAMPLES:
        bf.unresolved_examples.append((db_nr, reason, raw[:8].hex(" ")))


def record_instance_issues(bf: "BlockFolder", recorder, path: str, module: str = "blocks") -> int:
    """Instance çözümleme nedenlerini UnknownRecorder'a neden başına bir satır yazar (ilk örnek DB'lerle). Satır sayısı."""
    n = 0
    for reason, cnt in sorted(bf.unresolved_reasons.items()):
        ex = [e for e in bf.unresolved_examples if e[1] == reason][:5]
        raw = "; ".join(f"DB{nr}: {h or '-'}" for nr, _, h in ex)
        recorder.add(module, path, f"{cnt} DB: {reason}", where="SSBPART", raw=raw)
        n += 1
    for reason, cnt in sorted(bf.memo_issues.items()):
        recorder.add(module, path, f"DBT ({bf.memo_format}, block {bf.memo_block_size}): {reason} ×{cnt}", where="DBT")
        n += 1
    return n


def _to_bytes(v) -> bytes:
    return v if isinstance(v, bytes) else v.encode(DBF_ENCODING, "ignore")


# ---------------------------------------------------------------- DBT (memo) okuyucu
# dbfread'in memo okuyucuları SSBPART için güvenilir değil: DB3 okuyucusu ilk 0x1A'da, DB4 okuyucusu ilk 0x1F'de keser
# (FB26 = 0A 1A 00, FB31 = 0A 1F 00 -> instance kaybolur) ve DB4'te block boyutunu 512 varsayar (header'daki değeri
# okumaz). Burada ham byte, akış halinde (dosya belleğe alınmaz) okunur:
#   DBT header (512 byte): 0-3 next free block, 16 sürüm (0x03 = dBASE III, 0x00 = dBASE IV), 20-21 block boyutu (DB4).
#   dBASE IV memo: FF FF + int16 start offset (8) + int32 uzunluk (header dahil) -> uzunluk kadar okunur.
#   dBASE III memo: 512 byte block'lar, 0x1A 0x1A ile biter -> tek 0x1A'da kesilmez.
# Memo bazında imza kontrol edilir (header'dan bağımsız): FF FF imzası varsa DB4, yoksa DB3 taraması.
# Kaynak: açık kaynak STEP 7 V5 okuyucusu (DotNetSiemensPLCToolBoxLibrary, DBF/ParseDBF.cs ReadMemoBlock: DB4 tarzı,
# block boyutu header ofset 20, uzunluk - start; BlocksOfflineFolder.cs: SSBPART SSBLEN'e kısaltılır).
MEMO_SCAN_LIMIT = 16 * 1024 * 1024      # DB3 sonlandırıcı aranırken en fazla okunacak byte
_DB4_SIG = b"\xff\xff"


class RawMemoFile:
    """SUBBLK.DBT ham memo okuyucu (DB3 / DB4). memo[index] -> bytes; index 0 -> None; veri yoksa b''."""

    def __init__(self, filename):
        self.filename = str(filename)
        self.file = open(self.filename, "rb")
        self.size = os.fstat(self.file.fileno()).st_size
        head = self.file.read(512)
        self.header_version = head[16] if len(head) > 16 else None
        bs = int.from_bytes(head[20:22], "little") if len(head) >= 22 else 0
        self.flavor = "db3" if self.header_version == 0x03 else "db4"
        # DB3'te block boyutu sabit 512; DB4'te header'dan (geçersizse 512)
        self.block_size = bs if self.flavor == "db4" and 64 <= bs <= 32768 and bs % 64 == 0 else 512
        self.seen = collections.Counter()      # {'db4': n, 'db3': n} memo bazında tespit edilen biçim
        self.issues = collections.Counter()    # {neden: n} okuma anomalileri

    def __getitem__(self, index):
        if not index or index <= 0:
            return None
        f = self.file
        pos = index * self.block_size
        if pos >= self.size:
            self.issues["memo index DBT dosya sonunun ötesinde"] += 1
            return b""
        f.seek(pos)
        head = f.read(8)
        if head[:2] == _DB4_SIG and len(head) == 8:
            self.seen["db4"] += 1
            start = int.from_bytes(head[2:4], "little")
            length = int.from_bytes(head[4:8], "little")
            if not 8 <= start < self.block_size:     # bazı yazıcılar FF FF 08 08 yazar -> standart 8
                start = 8
            n = length - start
            if n <= 0:
                return b""
            if pos + start + n > self.size:
                self.issues["DB4 memo uzunluğu dosya sonunu aşıyor (kısaltıldı)"] += 1
                n = self.size - pos - start
            f.seek(pos + start)
            return f.read(n)
        self.seen["db3"] += 1
        f.seek(pos)
        data = bytearray()
        bsz = self.block_size
        while len(data) < MEMO_SCAN_LIMIT:
            chunk = f.read(bsz)
            if not chunk:
                self.issues["DB3 memo sonlandırıcısı (1A 1A) yok, dosya sonu"] += 1
                return bytes(data)
            scan_from = max(0, len(data) - 1)
            data += chunk
            end = data.find(b"\x1a\x1a", scan_from)
            if end != -1:
                return bytes(data[:end])
            # Tek 0x1A'lı DB3 varyantında tarama sonraki memo'nun 1A 1A'sına kadar sürer: fazla byte gelir, baştaki
            # byte'lar (SSBPART byte0-2) doğru kalır; SSBLEN alanı varsa memo ona kısaltılır.
        self.issues["DB3 memo sonlandırıcısı tarama sınırında bulunamadı"] += 1
        return bytes(data)

    def close(self):
        self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class _SubblkDBF(dbfread.DBF):
    """dbfread.DBF, memo dosyası olarak RawMemoFile kullanır (dbfread'in DB3/DB4 okuyucuları yerine)."""

    raw_memo: RawMemoFile | None = None

    def _open_memofile(self):
        if self.memofilename and not self.raw:
            self.raw_memo = RawMemoFile(self.memofilename)
            return self.raw_memo
        return super()._open_memofile()


class MemoRef(int):
    """MC5CODE memo index'i (içerik okunmamış): table.raw_memo[ref] ile yalnız gereken kayıtlar okunur."""


class _SubblkFieldParser(FieldParser):
    """
    Sadece SSBPART memo'sunu okur ve HAM byte döndürür (decode yok -> encoding'den bağımsız).
    MC5CODE / ADDINFO (block kodu, DBT'nin büyük kısmı) hiç okunmaz: 400+ MB DBT'de ciddi hız farkı.
    Dönüş: None = memo referansı yok; b'' = referans var ama DBT'de veri yok.
    """

    def parseN(self, field, data):          # bozuk sayısal alan tek kaydı etkilesin, klasörü değil
        try:
            return super().parseN(field, data)
        except ValueError:
            return None

    def parseF(self, field, data):
        try:
            return super().parseF(field, data)
        except ValueError:
            return None

    def parseC(self, field, data):
        if field.name == "TIMESTAMP1":      # 6 byte ikili zaman damgası: rstrip / decode edilmez
            return bytes(data)
        return super().parseC(field, data)

    def parseM(self, field, data):
        if field.name == "MC5CODE":         # içerik okunmaz; yalnız memo index'i
            try:
                idx = self._parse_memo_index(data)
            except ValueError:
                return None
            return MemoRef(idx) if idx > 0 else None
        if field.name != "SSBPART":
            return None
        memo = self.get_memo(self._parse_memo_index(data))
        return bytes(memo) if memo is not None else None


def dbf_record_count(dbf_path: Path) -> int:
    with open(dbf_path, "rb") as f:
        head = f.read(8)
    return int.from_bytes(head[4:8], "little") if len(head) == 8 else 0


_CACHE: dict = {}


def clear_cache() -> None:
    """Çalışma sonunda çağrılır (analiz + envanter aynı SUBBLK'yı iki kez okumasın diye önbellek)."""
    _CACHE.clear()


def parse_subblk(dbf_path: Path, with_instances: bool = True, progress=None) -> BlockFolder:
    dbf_path = Path(dbf_path)
    try:
        stt = dbf_path.stat()
        key = (str(dbf_path), stt.st_size, stt.st_mtime, with_instances)
    except OSError:
        key = None
    if key in _CACHE:
        return _CACHE[key]
    bf = _parse_subblk(dbf_path, with_instances, progress)
    if key is not None:
        _CACHE[key] = bf
    return bf


_REC_DEFAULTS = {"BLOCKNAME": "", "BLOCKFNAME": "", "USERNAME": "", "BLKLANG": "", "VERSION": 0}


def _parse_subblk(dbf_path: Path, with_instances: bool = True, progress=None) -> BlockFolder:
    """
    SUBBLK.DBF okur.
    - Boş block klasöründe DBF 834 byte'tır (sadece header) -> n_records = 0.
    - Instance -> FB eşlemesi için DBT (memo) gerekir: DB kaydının SSBPART memo'sunun
      ilk byte'ı 0x0A (FB instance) / 0x0B (SFB instance), sonraki 2 byte little-endian
      FB numarası. DBT yoksa with_instances=False kullanılır.
    """
    dbf_path = Path(dbf_path)
    dbt = dbf_path.with_suffix(".DBT")
    memo = dbt.exists() and with_instances
    if dbf_path.stat().st_size < 32:
        raise ValueError(f"SUBBLK.DBF bozuk / kesik: {dbf_path.stat().st_size} byte")
    try:
        table = _SubblkDBF(
            str(dbf_path),
            encoding=DBF_ENCODING,
            ignore_missing_memofile=not memo,
            char_decode_errors="ignore",
            parserclass=_SubblkFieldParser,
        )
    except (struct.error, ValueError, KeyError) as e:
        raise ValueError(f"SUBBLK.DBF bozuk / kesik: {type(e).__name__}: {e}") from e
    missing = {"SUBBLKTYP", "BLKNUMBER"} - set(table.field_names)
    if missing:
        raise ValueError(f"SUBBLK.DBF bozuk / kesik: alan yok ({', '.join(sorted(missing))})")
    total = dbf_record_count(dbf_path)
    bf = BlockFolder(path=dbf_path.parent, memo_available=memo)
    try:                          # kesik DBF (yarım kopya / zip hatası): header'daki kayıt sayısı dosyaya sığmıyor
        hl, rl = int(table.header.headerlen), int(table.header.recordlen)
        if rl > 0 and total > 0:
            bf.truncated_records = max(0, total - max(0, (dbf_path.stat().st_size - hl) // rl))
    except (AttributeError, OSError, TypeError, ValueError):
        pass
    present = set()
    headers: dict[tuple, dict] = {}
    main_headers: dict[tuple, dict] = {}
    newest_ts = None
    ts_by_block: dict[tuple, tuple] = {}
    for rec in table:
        bf.n_records += 1
        if progress and bf.n_records % 20000 == 0:
            progress(bf.n_records, total)
        for k, v in _REC_DEFAULTS.items():     # bozuk header'da eksik alan: kayıt yine okunur
            if rec.get(k) is None:
                rec[k] = v
        ty = rec["SUBBLKTYP"]
        try:
            nr = int(rec["BLKNUMBER"])
        except (TypeError, ValueError):      # bozuk / boş kayıt: atla, klasörün geri kalanı okunur
            bf.bad_records += 1
            continue
        if ty in _KIND:
            present.add((ty, nr))
        if ty in MAIN_KIND:
            kind = MAIN_KIND[ty]
            if ty not in _KIND:
                present.add(({"FB": SUBBLK_FB, "FC": SUBBLK_FC}.get(kind, ty), nr))
            if _int0(rec.get("PASSWORD")) == KNOW_HOW_PASSWORD:
                bf.protected.add((kind, nr))
            ld = _int0(rec.get("LOCDATALEN"))
            if ld:
                bf.local_data[(kind, nr)] = ld
            cl = _int0(rec.get("MC5LEN"))
            if cl and kind in ("FC", "FB", "OB"):
                bf.code_len[(kind, nr)] = cl
            elif cl and kind == "DB":
                bf.data_len[(kind, nr)] = cl
            if kind in ("FC", "FB", "OB", "DB"):
                t = _ts_key(rec.get("TIMESTAMP1"))
                if t is not None and (newest_ts is None or t > newest_ts):
                    newest_ts = t
                if t is not None and t > ts_by_block.get((kind, nr), (0, 0)):
                    ts_by_block[(kind, nr)] = t
            if kind in ("FC", "DB") and str(rec.get("USERNAME") or "").strip().upper().startswith(ES_MAP_AUTHOR):
                bf.cfc_counts[_cfc_type(kind, rec.get("BLOCKNAME"))] += 1
            if kind in ("FB", "FC"):
                main_headers.setdefault((kind, nr), rec)
        elif ty not in _KIND and str(ty).strip() not in KNOWN_SUBRECORDS:
            bf.other_types[str(ty).strip() or "(boş)"] += 1
        if ty in (SUBBLK_FB, SUBBLK_FC):
            key = (ty, nr)
            if rec["BLOCKNAME"].strip() or key not in headers:
                headers[key] = rec
        if ty == SUBBLK_FB and memo and nr not in bf.interface_fbs:
            _read_interface(bf, table, nr, rec)
        if ty == SUBBLK_DB:
            bf.db_families[rec["BLOCKFNAME"].strip()] += 1
            if memo:
                _resolve_instance(bf, nr, rec)
    if table.raw_memo is not None:
        rm = table.raw_memo
        bf.memo_format, bf.memo_block_size = rm.flavor, rm.block_size
        bf.memo_seen, bf.memo_issues = dict(rm.seen), dict(rm.issues)
    bf.code_bytes = sum(bf.code_len.values())
    bf.data_bytes = sum(bf.data_len.values())
    bf.newest_block_ts = _ts_datetime(newest_ts)
    bf.block_ts = {k: _ts_datetime(v) for k, v in ts_by_block.items()}
    c = collections.Counter(_KIND.get(t) or MAIN_KIND[t] for t, _ in present)
    bf.counts = dict(c)
    # Interface kaydı olmayan FB/FC'ler: başlık ana kayıttan
    for (kind, nr), rec in main_headers.items():
        key = (SUBBLK_FB if kind == "FB" else SUBBLK_FC, nr)
        if key not in headers or (not headers[key]["BLOCKNAME"].strip() and str(rec.get("BLOCKNAME") or "").strip()):
            headers[key] = rec
    for (ty, nr), rec in sorted(headers.items()):
        name = rec["BLOCKNAME"].strip()
        if ty == SUBBLK_FC and not name:
            continue  # CFC'nin ürettiği isimsiz FC'ler
        bf.blocks.append(
            BlockHeader(
                kind=_KIND[ty], number=nr,
                family=rec["BLOCKFNAME"].strip(), name=name,
                version=decode_block_version(rec["VERSION"]),
                author=rec["USERNAME"].strip(), lang=str(rec["BLKLANG"]),
                timestamp=bf.block_ts.get((_KIND[ty], nr)),
            )
        )
    return bf


def _ts_key(raw):
    """TIMESTAMP1 (6 byte: int32 ms (BE) + int16 gün, 1984-01-01'den) -> (gün, ms); geçersizse None."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 6:
        return None
    ms = int.from_bytes(raw[0:4], "big")
    days = int.from_bytes(raw[4:6], "big")
    if days == 0 or ms >= 86_400_000 or days > 40_000:
        return None
    return days, ms


def _ts_datetime(key):
    if key is None:
        return None
    return datetime.datetime(1984, 1, 1) + datetime.timedelta(days=key[0], milliseconds=key[1])


def _read_interface(bf: BlockFolder, table, nr: int, rec) -> None:
    """FB plaintext interface kaydı (00004, MC5CODE memo): multi-instance çağrıları + ID / R_ID yerleşimi."""
    ref = rec.get("MC5CODE")
    rm = getattr(table, "raw_memo", None)
    if not ref or rm is None:
        return
    try:
        raw = rm[int(ref)]
        if not raw:
            return
        n = _int0(rec.get("MC5LEN"))
        if 0 < n < len(raw):
            raw = raw[:n]
        text = raw.decode(DBF_ENCODING, "replace")
        bf.interface_fbs.add(nr)
        for sub in s7iface.multi_instances(text):
            bf.multi_instances.setdefault(sub, []).append(("FB", nr))
        layout = s7iface.input_layout(text)
        if s7iface.is_comm_interface(layout):
            bf.comm_ifaces[("FB", nr)] = layout
    except Exception:       # noqa: BLE001 - bozuk interface metni klasörü durdurmaz
        bf.memo_issues["FB interface metni çözülemedi"] = bf.memo_issues.get("FB interface metni çözülemedi", 0) + 1


def effective_instances(bf: BlockFolder, key: tuple, _seen: frozenset = frozenset()) -> int:
    """Instance DB sayısı + multi-instance kullanımı (kapsayan FB'nin kendi etkin instance sayısı kadar, özyinelemeli)."""
    if key in _seen:
        return 0
    n = bf.instances_per_fb.get(key, 0)
    seen = _seen | {key}
    for c in bf.multi_instances.get(key, ()):
        n += effective_instances(bf, c, seen)
    return n


def used_as_multi_instance(bf: BlockFolder, key: tuple) -> bool:
    return bool(bf.multi_instances.get(key))


def instanceless(bf: BlockFolder, keys) -> list:
    """keys içinden ne instance DB'si ne de multi-instance kullanımı olanlar ('0 instance' listesi için)."""
    return [k for k in keys if not bf.instances_per_fb.get(k) and not bf.multi_instances.get(k)]


def multi_instance_counts(bf: BlockFolder) -> collections.Counter:
    """{(kind, nr): multi-instance deklarasyon sayısı} (doğrudan; kapsayanın instance sayısıyla çarpılmamış)."""
    return collections.Counter({k: len(v) for k, v in bf.multi_instances.items()})


def _resolve_instance(bf: BlockFolder, nr: int, rec) -> None:
    """DB kaydının SSBPART'ından instance -> FB eşlemesi; çözülemeyenin nedeni kaydedilir."""
    ssb = rec.get("SSBPART")
    if ssb is None:              # memo referansı yok (SSBPART'sız DB): instance değil, sorun değil
        return
    b = _to_bytes(ssb)
    ssblen = _int0(rec.get("SSBLEN"))
    if ssblen and len(b) > ssblen:   # açık kaynak okuyucu gibi: memo SSBLEN'e kısaltılır
        b = b[:ssblen]
    if not b:
        _instance_issue(bf, nr, INSTANCE_ISSUE_EMPTY, b)
        return
    bf.ssb_kind[b[0]] += 1
    if b[0] in (SSB_FB_INSTANCE, SSB_SFB_INSTANCE):
        if len(b) < 3:
            _instance_issue(bf, nr, INSTANCE_ISSUE_SHORT, b)
            return
        fb_nr = b[1] | (b[2] << 8)
        if fb_nr > MAX_VALID_FB_NUMBER:
            _instance_issue(bf, nr, INSTANCE_ISSUE_RANGE, b)
            return
        bf.instances_per_fb[("FB" if b[0] == SSB_FB_INSTANCE else "SFB", fb_nr)] += 1
    elif b[0] != SSB_GLOBAL_DB:
        _instance_issue(bf, nr, INSTANCE_ISSUE_KIND, b)


def _int0(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def library_summary(bf: BlockFolder) -> dict[str, collections.Counter]:
    """{library: Counter({author_version: n_blocks})} -> karışık versiyonları gösterir."""
    out: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for b in bf.blocks:
        if b.kind == "FB" or b.library not in ("CFC generated",):
            out[b.library][b.author or "(no header)"] += 1
    return out


def origin_of(bf: BlockFolder, header) -> str:
    """Block'un dahili köken sınıfı, klasörün know-how protected bilgisiyle (analiz ve envanter aynı çağrıyı kullanır: tek kaynak)."""
    return origin_class(header, (header.kind, header.number) in bf.protected)


def origin_counts(bf: BlockFolder) -> collections.Counter:
    """{köken sınıfı: block sayısı} (bf.blocks: FB + isimli FC). Dahili; kullanıcı çıktısına girmez."""
    return collections.Counter(origin_of(bf, b) for b in bf.blocks)


# Library türü (dahili sınıf + kullanıcı metni). Kanıt: library proje / klasör adı ve block köken sınıfları (SUBBLK header'ları).
LIB_MASTER = "MASTER DATA LIBRARY"
LIB_CUSTOM_PROJECT = "CUSTOM PROJECT LIBRARY"
LIB_SIEMENS_COPY = "SIEMENS LIBRARY COPY"
LIB_INTEGRATOR = "INTEGRATOR LIBRARY"
LIB_UNKNOWN = "UNKNOWN"
LIBRARY_KIND_TEXT = {LIB_MASTER: "master data library", LIB_CUSTOM_PROJECT: "projeye özel library",
                     LIB_SIEMENS_COPY: "Siemens library kopyası", LIB_INTEGRATOR: "entegratör library'si",
                     LIB_UNKNOWN: "sınıflanamadı"}
_MASTER_NAME_RE = re.compile(r"master[\s_\-]*data|masterdata", re.I)
_SIEMENS_ORIGINS = (ORIGIN_SIEMENS_STANDARD, ORIGIN_PCS7_LIBRARY, ORIGIN_ADDON)


def library_kind(bf: BlockFolder, name: str = "") -> str:
    """Library (.s7l) block klasörünün türü. Sıra: adında 'master data' geçiyorsa MASTER DATA LIBRARY; bilinen entegratör
    author'u varsa INTEGRATOR LIBRARY; `_SC` (projeye özel Siemens) veya müşteri kodu varsa CUSTOM PROJECT LIBRARY; tüm block'lar
    Siemens library kaynaklıysa SIEMENS LIBRARY COPY; aksi halde (boş, tanınmayan author) UNKNOWN. Tahmin yok: kanıt yoksa UNKNOWN."""
    if name and _MASTER_NAME_RE.search(name):
        return LIB_MASTER
    c = origin_counts(bf)
    if not c:
        return LIB_UNKNOWN
    if c.get(ORIGIN_INTEGRATOR):
        return LIB_INTEGRATOR
    if c.get(ORIGIN_SIEMENS_SPECIAL) or c.get(ORIGIN_CUSTOMER):
        return LIB_CUSTOM_PROJECT
    if all(k in _SIEMENS_ORIGINS for k in c):
        return LIB_SIEMENS_COPY
    return LIB_UNKNOWN
