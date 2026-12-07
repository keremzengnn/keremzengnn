"""
WinCC script analizi (düz metin kaynaklar): ScriptLib/*.bmo, ScriptAct/*.bac (VBS), <bilgisayar>/PAS/*.pas ve
Library/*.fct|*.h (C). Proje başına dosya sayısı, toplam satır ve risk kalıpları (sayı + ilk birkaç dosya adı).

Script İÇERİĞİ hiçbir yerde saklanmaz / raporlanmaz: sadece sayılar, kalıp adları ve ProgID dizeleri (bileşen adı).
Kaynak dosya düz metin değilse (ikili biçim, sıkıştırılmış) okunmaz -> unknown kaydı (biçim uydurulmaz).
Kalıp eşleşmesi satır bazlıdır; tam satır yorumları (' / REM / //) sayılmaz. ProgID'nin "3rd party" sınıfı ön ek listesine
göre bir ÇIKARIM'dır (Microsoft / Siemens ön ekleri dışındakiler 3rd party adayı).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_SCRIPT = 2 * 1024 * 1024
SHOW_FILES = 3

KINDS = {"vbs_module": "VBS modül (ScriptLib/*.bmo)", "vbs_action": "VBS global action (ScriptAct/*.bac)",
         "c_action": "C action (PAS/*.pas)", "c_library": "C library (Library/*.fct, *.h)"}

# kalıp kodu -> (etiket, regex). Hepsi satır bazlı, büyük/küçük harf duyarsız.
PATTERNS: dict[str, tuple[str, re.Pattern]] = {
    "dll_api": ("Dış DLL / API çağrısı (#pragma code, LoadLibrary, Declare)", re.compile(
        r"#\s*pragma\s+code\b|\bLoadLibrary[AW]?\b|^\s*(?:(?:Public|Private)\s+)?Declare\s+(?:PtrSafe\s+)?(?:Function|Sub)\b",
        re.I)),
    "createobject": ("CreateObject / GetObject", re.compile(r"\b(?:CreateObject|GetObject)\b", re.I)),
    "adodb_sql": ("ADODB / SQL bağlantısı", re.compile(
        r"\bADODB\.\w+|\bProvider\s*=|\bSQLOLEDB\b|\bSQLNCLI\d*\b|\bODBC\b|\bDriver\s*=\s*\{", re.I)),
    "filesystem": ("Dosya sistemi (FileSystemObject, fopen)", re.compile(
        r"\bFileSystemObject\b|\b_?w?fopen\s*\(", re.I)),
    "shell": ("Shell / process başlatma (WScript.Shell, ShellExecute, WinExec, system)", re.compile(
        r"\bWScript\.Shell\b|\bShell\.Application\b|\bWinExec\b|\bShellExecute\w*\b|\bCreateProcess\w*\b|\bsystem\s*\(",
        re.I)),
    "hmi_tags": ("HMIRuntime.Tags kullanımı", re.compile(r"\bHMIRuntime\s*\.\s*Tags\b", re.I)),
    "hmi_screens": ("HMIRuntime.Screens kullanımı", re.compile(r"\bHMIRuntime\s*\.\s*Screens?\b", re.I)),
}
# Check'in (WINCC_SCRIPT_RISK) doğrudan risk saydığı kalıplar; ProgID ayrıca (3rd party adayı)
RISK_PATTERNS = ("dll_api", "adodb_sql", "shell")

_PROGID_ARG = re.compile(r"""\b(?:CreateObject|GetObject)\b\s*\(?\s*(?:[^,"')]*,\s*)?["']([A-Za-z][\w.]*)["']""", re.I)
_VENDOR_PREFIXES = ("scripting.", "adodb.", "wscript.", "msxml", "microsoft.", "excel.", "word.", "outlook.", "shell.",
                    "internetexplorer.", "htmlfile", "vbscript.", "winmgmts", "wincc", "hmiruntime", "siemens.",
                    "simatic", "s7")


@dataclass
class PatternHit:
    count: int = 0                                   # toplam eşleşme (satır)
    n_files: int = 0
    files: list[str] = field(default_factory=list)   # ilk birkaç dosya adı

    def add(self, name: str, n: int) -> None:
        self.count += n
        self.n_files += 1
        if len(self.files) < SHOW_FILES:
            self.files.append(name)


@dataclass
class ScriptInfo:
    os_project: str
    files: dict[str, int] = field(default_factory=dict)        # tür -> dosya sayısı (KINDS anahtarları)
    lines: int = 0
    hits: dict[str, PatternHit] = field(default_factory=dict)  # kalıp kodu -> PatternHit
    progids: dict[str, int] = field(default_factory=dict)      # ProgID -> kullanım sayısı
    progids_3rd: list[str] = field(default_factory=list)       # ön ek listesi dışındakiler (3rd party adayı, ÇIKARIM)
    skipped: list[str] = field(default_factory=list)           # okunmayan dosya adları (büyük / ikili)
    n_read: int = 0
    n_binary: int = 0                                          # ikili (düz metin olmayan) script sayısı
    binary_bytes: int = 0                                      # ikili script toplam boyutu

    @property
    def n_files(self) -> int:
        return sum(self.files.values())

    def count(self, code: str) -> int:
        h = self.hits.get(code)
        return h.count if h else 0

    def risk_labels(self) -> list[str]:
        """Rapor için: 'kalıp etiketi: N (dosya, dosya)' satırları (script içeriği yok)."""
        out = []
        for code in RISK_PATTERNS:
            h = self.hits.get(code)
            if h:
                out.append(f"{PATTERNS[code][0]}: {h.count} ({', '.join(h.files)})")
        if self.progids_3rd:
            out.append("3rd party ProgID adayı: " + ", ".join(self.progids_3rd))
        return out

    @property
    def has_risk(self) -> bool:
        return bool(self.progids_3rd) or any(self.count(c) for c in RISK_PATTERNS)

    @property
    def has_direct_risk(self) -> bool:
        return any(self.count(c) for c in RISK_PATTERNS)


def script_kind(sub: str) -> str | None:
    """OS proje köküne göre göreli yol -> KINDS anahtarı (veya None)."""
    parts = sub.lower().split("/")
    n = parts[-1]
    if len(parts) == 2 and parts[0] == "scriptlib" and n.endswith(".bmo"):
        return "vbs_module"
    if len(parts) == 2 and parts[0] == "scriptact" and n.endswith(".bac"):
        return "vbs_action"
    if len(parts) >= 3 and parts[1] == "pas" and n.endswith(".pas"):
        return "c_action"
    if len(parts) == 2 and parts[0] == "library" and n.endswith((".fct", ".h")):
        return "c_library"
    return None


def decode_text(b: bytes) -> str | None:
    """Düz metin tespiti: BOM / UTF-16 (çok NUL) / latin1. İkili görünüyorsa None."""
    if b[:2] == b"\xff\xfe":
        return b[2:].decode("utf-16-le", "replace")
    if b[:2] == b"\xfe\xff":
        return b[2:].decode("utf-16-be", "replace")
    if b[:3] == b"\xef\xbb\xbf":
        return b[3:].decode("utf-8", "replace")
    if not b:
        return ""
    nul = b.count(0)
    if nul > len(b) // 4 and len(b) % 2 == 0:
        return b.decode("utf-16-le", "replace")
    if nul:
        return None
    ctrl = sum(1 for x in b[:65536] if x < 9 or 13 < x < 32)
    if ctrl > 0.05 * min(len(b), 65536):
        return None
    return b.decode("latin1")


def _is_comment(line: str) -> bool:
    s = line.lstrip()
    return s.startswith(("'", "//", "/*", "*")) or s[:4].upper() == "REM " or s.upper() == "REM"


def scan_text(text: str) -> tuple[int, dict[str, int], dict[str, int]]:
    """-> (satır sayısı, {kalıp: eşleşen satır sayısı}, {ProgID: sayı})"""
    n_lines = 0
    counts: dict[str, int] = {}
    progids: dict[str, int] = {}
    for line in text.splitlines():
        n_lines += 1
        if not line.strip() or _is_comment(line):
            continue
        for code, (_lab, rx) in PATTERNS.items():
            if rx.search(line):
                counts[code] = counts.get(code, 0) + 1
        for m in _PROGID_ARG.finditer(line):
            progids[m.group(1)] = progids.get(m.group(1), 0) + 1
    return n_lines, counts, progids


def is_third_party_progid(progid: str) -> bool:
    return not progid.lower().startswith(_VENDOR_PREFIXES)


def analyze_scripts(entries, os_dir: str, read_bytes, os_name: str, unknown=None) -> ScriptInfo | None:
    """OS projesindeki script dosyalarını tarar; hiç script yoksa None. Okuma hatası / ikili dosya unknown'a yazılır."""
    prefix = os_dir + "/" if os_dir else ""
    info = ScriptInfo(os_name)
    for e in sorted((x for x in entries if x.rel.startswith(prefix)), key=lambda x: x.rel):
        kind = script_kind(e.rel[len(prefix):])
        if not kind:
            continue
        info.files[kind] = info.files.get(kind, 0) + 1
        name = e.rel.rsplit("/", 1)[-1]
        if e.size > MAX_SCRIPT:
            info.skipped.append(name)
            if unknown is not None:
                unknown.add("wincc_scripts", e.rel, f"script {e.size} bayt > {MAX_SCRIPT}: okunmadı")
            continue
        try:
            text = decode_text(read_bytes(e.rel))
        except OSError as ex:
            info.skipped.append(name)
            if unknown is not None:
                unknown.add("wincc_scripts", e.rel, f"script okunamadı ({type(ex).__name__}: {ex})")
            continue
        if text is None:
            info.skipped.append(name)
            info.n_binary += 1
            info.binary_bytes += e.size
            if unknown is not None:
                unknown.add("wincc_scripts", e.rel, "script düz metin değil (ikili biçim); içerik analiz edilmedi")
            continue
        n_lines, counts, progids = scan_text(text)
        info.n_read += 1
        info.lines += n_lines
        for code, n in counts.items():
            info.hits.setdefault(code, PatternHit()).add(name, n)
        for p, n in progids.items():
            info.progids[p] = info.progids.get(p, 0) + n
    if not info.files:
        return None
    info.progids_3rd = sorted(p for p in info.progids if is_third_party_progid(p))
    return info
