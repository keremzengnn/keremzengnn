"""Rapordan bağımsız veri modeli (Markdown/JSON/Word renderer'ları bunu tüketir)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum


class Severity(str, Enum):
    HIGH = "Yüksek"
    MEDIUM = "Orta"
    LOW = "Düşük"


class Confidence(str, Enum):
    HIGH = "high"
    LOW = "low"          # heuristic / teyit edilmeli


# DAHİLİ bulgu modeli (docs/PROMPT_V2_CHECKLIST.md §1): yalnız findings.json / forensic_coverage.json / backup_map.json /
# unknown.log. Kullanıcı çıktısında (rapor, Excel, envanter, index, teklif) bu etiketler geçmez; `Confidence` / `verified` değişmez.
EVIDENCE_CLASSES = {
    "A": "VERIFIED PROJECT FACT", "B": "VERIFIED BACKUP FILE FACT", "C": "DOCUMENTED SIEMENS REQUIREMENT",
    "D": "ENGINEERING INTERPRETATION", "E": "RISK / HYPOTHESIS", "F": "CUSTOMER INPUT REQUIRED",
}
CONFIDENCE_LEVELS = ("HIGH", "MEDIUM", "LOW", "NOT VERIFIABLE")       # MEDIUM / NOT VERIFIABLE yalnız JSON'da türetilir
RISK_LEVELS = ("BLOCKER", "HIGH", "MEDIUM", "LOW", "INFORMATION", "NOT VERIFIED")
# LOW güvenli bulgu bu sınıfları alamaz (D / E asla A / B / C)
EVIDENCE_VERIFIED = ("A", "B", "C")


@dataclass
class Finding:
    check_id: str
    title: str
    severity: Severity
    detail: str
    sources: list[str] = field(default_factory=list)   # dosya yolları ve/veya manual bölümleri
    confidence: Confidence = Confidence.HIGH
    scope: str = ""          # AS etiketi (AS bazlı bulgu) veya "" (genel)
    blocking: bool = False   # upgrade'i engelleyen bulgu
    fid: str = ""            # deterministik Finding ID (F-001 …): rapordaki her satır buna bağlanır
    confirm_action: str = ""  # doğrulanamayan bulguda kullanıcının yapacağı iş (aksiyon cümlesi)
    # 131 / 143: DAHİLİ alanlar (yalnız findings.json; kullanıcı çıktısına girmez). Hepsi opsiyonel, eski çağrılar bozulmaz.
    project: str = ""        # proje adı (çok projeli backup'ta bulgunun ait olduğu proje)
    object: str = ""         # bulgunun ilgili olduğu nesne (block / modül / station adı)
    notes: str = ""          # serbest dahili not
    trace: list = field(default_factory=list)   # 143: [{"kind": "objid"|"subblk_record", "value": int|str, "path": str}]

    @property
    def verified(self) -> bool:
        """Ana tablolara girer: yalnız dosyada doğrudan görülen (HIGH) bulgu."""
        return self.confidence == Confidence.HIGH

    def to_dict(self) -> dict:
        d = asdict(self)
        d["severity"] = self.severity.value
        d["confidence"] = self.confidence.value
        return d
