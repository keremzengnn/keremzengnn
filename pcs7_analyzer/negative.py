"""Sıfır sonuç ve negatif bulgu güvenliği (PROMPT_V2 144 / 145): TEK kaynak.

İlke: parser'ın 0 / boş döndürmesi 'yok' demek değildir.
- Sayım 0 ise: okunduysa 'dosya sisteminde tespit edilmedi', okunamadıysa / bakılmadıysa 'incelenmedi' (`zero_text`).
- Alt sistem (BATCH, Route Control, PDM, F-System, PH …) için 'yok / kullanılmıyor' hükmü yalnız TÜM negatif kanıt türleri
  okunmuş ve hiçbirinde iz çıkmamışsa, ayrıca alt sistemin kanıtı ayrı backup'ta durmuyorsa verilir (`NegativeEvidence`);
  aksi halde yalnız 'tespit edilmedi' (+ kaç kaynağın okunduğu).
- QA (`qa.qa_zero_safety`) aynı kalıpları (`absolute_claims`) kullanır: kapsamsız 'X yok / kullanılmıyor / 0 script' = HATA.
Yalnız ifade üretir; check mantığı, Finding ID ve fiyatlama girdisi bu modülden etkilenmez.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FOUND, ABSENT, PARTIAL, UNREAD = "found", "absent", "partial", "unread"

# alt sistem -> (kanıt türü, kullanıcıya gösterilen ad). Tür sırası sabit (metin deterministik).
SUBSYSTEM_EVIDENCE: dict[str, tuple[tuple[str, str], ...]] = {
    "batch": (("pc_station", "PC station"), ("project_object", "proje nesnesi"), ("block", "block"),
              ("project_data", "proje verisi"), ("artifact", "backup artifact")),
    "route_control": (("pc_station", "PC station"), ("project_object", "proje nesnesi"), ("block", "block"),
                      ("project_data", "proje verisi"), ("artifact", "backup artifact")),
    "process_historian": (("pc_station", "PC station"), ("project_object", "proje nesnesi"), ("project_data", "proje verisi"),
                          ("artifact", "backup artifact")),
    "pdm": (("hw_export", "HW Config export (PDM_PARAM)"), ("project_object", "proje nesnesi"), ("project_data", "proje verisi")),
    "f_system": (("block", "block"), ("symbol", "symbol table"), ("hw_io", "HW F-I/O"), ("project_data", "proje verisi")),
}
SUBSYSTEM_LABEL = {"batch": "BATCH", "route_control": "Route Control", "process_historian": "Process Historian",
                   "pdm": "PDM", "f_system": "F-System"}
# kanıtı çoğunlukla AYRI backup'ta duran alt sistemler: backup'ta iz çıkmaması 'kullanılmıyor' demek değildir
SEPARATE_BACKUP = frozenset({"batch", "route_control", "process_historian"})


@dataclass
class NegativeEvidence:
    """Bir alt sistem için çoklu negatif kanıt sayacı. `observe(kind, found)`: True = iz bulundu, False = okundu, iz yok,
    None = okunamadı / bakılmadı."""
    subsystem: str
    obs: dict[str, bool | None] = field(default_factory=dict)

    @property
    def kinds(self) -> tuple[tuple[str, str], ...]:
        return SUBSYSTEM_EVIDENCE.get(self.subsystem, ())

    @property
    def label(self) -> str:
        return SUBSYSTEM_LABEL.get(self.subsystem, self.subsystem)

    def observe(self, kind: str, found: bool | None) -> "NegativeEvidence":
        if kind not in {k for k, _ in self.kinds}:
            raise KeyError(f"{self.subsystem}: bilinmeyen kanıt türü {kind!r}")
        self.obs[kind] = found
        return self

    @property
    def total(self) -> int:
        return len(self.kinds)

    @property
    def read(self) -> int:
        return sum(1 for k, _ in self.kinds if self.obs.get(k) is not None)

    @property
    def unread_labels(self) -> list[str]:
        return [lab for k, lab in self.kinds if self.obs.get(k) is None]

    def counters(self) -> dict:
        """DAHİLİ sayaçlar (findings.json / forensic_coverage.json için; kullanıcı çıktısında yok). Kanıt türleri: toplam,
        okunan, iz bulunan, iz yok, okunamayan; hüküm durumu ve 'kullanılmıyor' hükmüne izin."""
        vals = [self.obs.get(k) for k, _ in self.kinds]
        return {"subsystem": self.subsystem, "total": self.total, "read": self.read,
                "found": sum(1 for v in vals if v is True), "absent": sum(1 for v in vals if v is False),
                "unread": sum(1 for v in vals if v is None), "unread_kinds": [k for k, _ in self.kinds if self.obs.get(k) is None],
                "state": self.state, "may_claim_unused": self.may_claim_unused}

    @property
    def state(self) -> str:
        if any(v is True for v in self.obs.values()):
            return FOUND
        if self.total and self.read == self.total:
            return ABSENT
        return PARTIAL if self.read else UNREAD

    @property
    def may_claim_unused(self) -> bool:
        """'kullanılmıyor' hükmüne izin: tüm kaynaklar okunmuş + hiçbirinde iz yok + kanıt ayrı backup'ta durmuyor."""
        return self.state == ABSENT and self.subsystem not in SEPARATE_BACKUP

    def text(self) -> str:
        """Kullanıcı çıktısı için durum cümlesi (alt sistem adı olmadan)."""
        if self.state == FOUND:
            return "izi bulundu"
        if self.state == UNREAD:
            return "incelenmedi (hiçbir kaynak okunamadı)"
        n = f"{self.read}/{self.total} kaynak okundu"
        if self.state == ABSENT:
            tail = "" if self.may_claim_unused else "; kullanılmadığı anlamına gelmez, proje çoğunlukla ayrı backup'tadır"
            return f"tespit edilmedi ({n}, hiçbirinde iz yok{tail})"
        return f"tespit edilmedi ({n}; okunmayan: {', '.join(self.unread_labels)}; kullanılmadığı anlamına gelmez)"

    def sentence(self) -> str:
        return f"{self.label}: {self.text()}"


def zero_text(n: int, unit: str, *, read: bool | None, scope: str = "dosya sisteminde") -> str:
    """Sayım metni. n > 0 -> '3 script'; n == 0 ve okundu -> '0 script (dosya sisteminde tespit edilmedi)';
    n == 0 ve okunamadı / bakılmadı -> 'script incelenmedi' (0 gerçek sıfır gibi yazılmaz)."""
    if n:
        return f"{n} {unit}"
    if read:
        return f"0 {unit} ({scope} tespit edilmedi)"
    return f"{unit} incelenmedi"


def instance_count_text(n: int, *, read: bool | None, complete: bool = True, called: bool = False) -> str:
    """Instance sayısı ifadesi (13 / 86 sıfır instance kilidi). 'Sıfır instance' yalnız memo (DBT) okunmuş, kayıtlar eksiksiz
    ve multi-instance taraması tamamsa söylenir; çağrı ağacı / chart / multi-instance kanıtı varsa 'kullanılmıyor' dolaylı
    bile yazılmaz. n > 0 -> '3 instance'."""
    if n:
        return f"{n} instance"
    if not read or not complete:
        return "instance sayısı doğrulanamadı"
    if called:
        return "instance DB'si tespit edilmedi (çağrı kanıtı var, multi-instance olabilir)"
    return "0 instance (instance DB'si olarak tespit edilmedi)"


def instance_tag(n: int, *, read: bool | None, complete: bool = True, called: bool = False) -> str:
    """Köşeli kısa biçim: '[3 inst.]'; kilit koşulları `instance_count_text` ile aynı. Okunamadıysa '' (etiket yazılmaz)."""
    if n:
        return f" [{n} inst.]"
    if not read:
        return ""
    if not complete:
        return " [inst. doğrulanamadı]"
    if called:
        return " [instance DB yok, çağrılıyor]"
    return " [0 inst.]"


def embedded_pdl_text(n: int, *, read: bool | None) -> str:
    """PDL'e gömülü script / action: okunamadıysa 'incelenmedi', okunduysa 0 = 'tespit edilmedi'."""
    return zero_text(n, "gömülü PDL action", read=read, scope="incelenen PDL'lerde")


# ---------------- QA kalıpları (qa.qa_zero_safety bunları kullanır) ----------------
_SUBJ = (r"(?:SIMATIC\s+)?(?:BATCH|Route\s+Control|PDM|F-Systems?|Process\s+Historian|Information\s+Server|Web\s+Navigator|"
         r"Logic\s+Matrix|Safety\s+Matrix|SFC(?:\s+Visualization)?|CFC)")
_NEG = r"(?:yok|kullanılmıyor|kullanılmamaktadır|kullanılmaz|bulunmuyor|mevcut\s+değil)"
# 'BATCH yok', 'F-System: yok', '**PDM:** kullanılmıyor', "Route Control'de yok"; tablo hücreleri ('|' ile ayrık) kapsam dışı
ABSOLUTE_SUBSYSTEM = re.compile(rf"(?<![\w-])(?P<subj>{_SUBJ})(?:['’]\w+)?\**\s*:?\**\s*(?:[-–]\s*)?(?P<neg>{_NEG})\b", re.I)
# '0 script', '0 VBS', 'script yok'
ABSOLUTE_ZERO = re.compile(r"(?<![\w.,/-])0\s+(?:script(?:'?ler)?|VBS(?:\s+\w+)?|C\s+action|global\s+action|instance(?:'?lar)?)\b|"
                           r"\bscript(?:'?ler)?\s*:?\s*(?:yok|bulunmuyor)\b|"
                           r"(?<!AS'te )\binstance\s*:?\s*bulunmuyor\b|(?<!AS'te )\binstance\s+yok\b|\binstance\s+DB['’]?si\s+yok\b", re.I)
# aynı cümlede kapsam / sınır ifadesi varsa iddia kapsamlıdır (veya reddedilmiştir)
SCOPE_QUALIFIER = re.compile(
    r"tespit\s+edilmedi|okunan|okundu|okunamad|incelen|teyit|kontrol\s+edilmedi|dosya\s+sisteminde|backup['’]ta\s+izi|"
    r"denmez|denemez|anlamına\s+gelmez|söylenemez|iddia|\bdeğil\b|"
    r"\btüm\b[^.;|\n]{0,60}(?:export|klasör|kaynak|HW|proje)|\d+\s*/\s*\d+\s+(?:kaynak|klasör|export)", re.I)


def _sentences(text: str):
    for part in re.split(r"(?<=[.;])\s+|\n", text):
        if part.strip():
            yield part


def absolute_claims(text: str) -> list[str]:
    """Kapsamsız 'yok / kullanılmıyor / 0 script' iddiaları (eşleşen parçalar). Kapsam ifadeli cümle iddia sayılmaz."""
    out = []
    for s in _sentences(text):
        if SCOPE_QUALIFIER.search(s):
            continue
        for pat in (ABSOLUTE_SUBSYSTEM, ABSOLUTE_ZERO):
            m = pat.search(s)
            if m:
                out.append(m.group().strip())
    return out


def negative_counters(evidence) -> dict:
    """{alt sistem: NegativeEvidence.counters()} (DAHİLİ JSON; sıra alt sistem adına göre sabit)."""
    return {e.subsystem: e.counters() for e in sorted(evidence, key=lambda e: e.subsystem)}


__all__ = ["NegativeEvidence", "negative_counters", "instance_count_text", "instance_tag", "zero_text", "embedded_pdl_text", "absolute_claims", "SUBSYSTEM_EVIDENCE", "SEPARATE_BACKUP",
           "FOUND", "ABSENT", "PARTIAL", "UNREAD"]
