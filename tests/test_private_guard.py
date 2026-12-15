"""Repo public: fiyat / teklif / katalog / müşteri dosyaları repoya girmemeli (HANDOFF kural 1).
Bu test git'in izlediği dosyaların adlarına ve uzantılarına bakar; içerik taraması yerel `tools/` komutundadır."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_NAME = re.compile(r"katalog|catalog|fiyat|price|fiyatlama|^kg_", re.I)
FORBIDDEN_EXT = {".xlsm", ".zip", ".7z", ".rar", ".mdf", ".ldf", ".evtx"}
FORBIDDEN_DIRS = ("work/", "99_Work/", "10_Offers/", "20_Reports/", "Calisma/", "Anket/", "pricing_local/", "offer_local/")


def _tracked() -> list[str]:
    if not shutil.which("git") or not (ROOT / ".git").exists():
        pytest.skip("git deposu yok")
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ln for ln in out.splitlines() if ln]


def test_no_private_names_tracked():
    bad = [p for p in _tracked() if FORBIDDEN_NAME.search(Path(p).name)]
    assert not bad, f"repoda fiyat/katalog adlı dosya: {bad}"


def test_no_private_dirs_or_ext_tracked():
    files = _tracked()
    bad = [p for p in files if p.startswith(FORBIDDEN_DIRS) or Path(p).suffix.lower() in FORBIDDEN_EXT]
    assert not bad, f"repoda yasak klasör/uzantı: {bad}"


def test_no_unexpected_spreadsheets_or_pdfs_tracked():
    bad = [p for p in _tracked() if Path(p).suffix.lower() in {".xlsx", ".xls", ".pdf", ".docx"}]
    assert not bad, f"repoda beklenmeyen ofis/PDF dosyası (müşteri verisi olabilir): {bad}"


TRACKED_OFFICE_ALLOWED: set[str] = set()   # izlenen .xlsx / .docx / .pdf / .xls beklenen listesi (şu an boş)
FORBIDDEN_TRACKED_NAMES = {
    "log.txt", "unknown.log", "qa_report.md", "index.html", "findings.json", "report_ir.json", "revizyon.md",
    "_pcs7_manifest.csv", "kb.sqlite", "semboller.xlsx", "musteri_isterleri_kullanilan.xlsx",
}
FORBIDDEN_TRACKED_RX = re.compile(
    r"^(yapi_tanisi|blockmap_tanisi|envanter|rapor\.|cikti_farki\.|kb_ozet_)|_ground_truth\.json$", re.I)
FORBIDDEN_TRACKED_EXT = {".dbf", ".dbt", ".s7p", ".sqlite", ".db"}


def test_office_files_match_allowed_list():
    """Müşteri adlı xlsx / docx / pdf de yakalansın: izlenen ofis / PDF dosyaları beklenen listeyle birebir aynı olmalı."""
    got = {p for p in _tracked() if Path(p).suffix.lower() in {".xlsx", ".xls", ".docx", ".pdf"}}
    assert got == TRACKED_OFFICE_ALLOWED, f"beklenmeyen izlenen ofis / PDF dosyası: {sorted(got - TRACKED_OFFICE_ALLOWED)}"


def test_no_tracked_diagnostic_or_backup_outputs():
    bad = []
    for p in _tracked():
        n = Path(p).name
        if n.lower() in FORBIDDEN_TRACKED_NAMES or FORBIDDEN_TRACKED_RX.search(n) or Path(p).suffix.lower() in FORBIDDEN_TRACKED_EXT:
            bad.append(p)
    assert not bad, f"repoda tanı / çıktı / backup dosyası (müşteri verisi olabilir): {bad}"


def test_gitignore_has_diagnostic_and_backup_patterns():
    lines = {ln.strip() for ln in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()}
    for pat in ("yapi_tanisi*.txt", "blockmap_tanisi*.txt", "log.txt", "unknown.log", "qa_report.md", "rapor.*",
                "index.html", "findings.json", "report_ir.json", "envanter*.xlsx", "semboller.xlsx",
                "musteri_isterleri_kullanilan.xlsx", "cikti_farki.*", "revizyon.md", "_pcs7_manifest.csv",
                "*.dbf", "*.dbt", "*.s7p", "kb.sqlite", "*_ground_truth.json", "*.pdf", "*.docx", "*.xlsx"):
        assert pat in lines, f".gitignore'da {pat} yok"


def test_gitignore_protects_private_patterns():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pat in ("work/", "*katalog*", "*fiyat*", "*price*", "*.xlsm", "10_Offers/", "20_Reports/",
                "*Fiyatlama*", "offer_eval*", "offer_structure_local*"):
        assert pat in text, f".gitignore'da {pat} yok"
