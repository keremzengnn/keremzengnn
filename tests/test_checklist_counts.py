"""docs/PROMPT_CHECKLIST.md ve docs/PROMPT_V2_CHECKLIST.md: sayım satırı tablodan türetilen sayılarla eşleşmeli,
her KISMEN / YOK satırında 'Bekliyor' metni dolu olmalı, kanıt sütununda anılan test adları gerçekten var olmalı."""
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V1 = ROOT / "docs" / "PROMPT_CHECKLIST.md"
V2 = ROOT / "docs" / "PROMPT_V2_CHECKLIST.md"
STATUSES = ("YAPILDI", "KISMEN", "YOK", "KAPSAM DIŞI")


def _tables(path: Path) -> dict[str, list[list[str]]]:
    """Başlık (## ...) -> veri satırları (başlık ve ayraç satırı atlanır), hücreler strip'li."""
    out: dict[str, list[list[str]]] = {}
    sec = None
    seen_sep = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            sec, seen_sep = line, False
            out.setdefault(sec, [])
        elif sec and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                seen_sep = True
            elif seen_sep:
                out[sec].append(cells)
    return out


def _section(path: Path, prefix: str) -> list[list[str]]:
    for k, rows in _tables(path).items():
        if k.startswith(prefix):
            return rows
    raise AssertionError(f"{path.name}: '{prefix}' bölümü yok")


def _count(rows, col: int) -> Counter:
    c = Counter(r[col] for r in rows)
    assert set(c) <= set(STATUSES), f"bilinmeyen durum: {set(c) - set(STATUSES)}"
    return c


def _line(path: Path, pattern: str) -> re.Match:
    m = re.search(pattern, path.read_text(encoding="utf-8"))
    assert m, f"{path.name}: sayım satırı bulunamadı: {pattern}"
    return m


def test_v1_counts_match_tables():
    a = _section(V1, "## Bölümler 0–75")
    b = _section(V1, "## Locator 0A–0AT")
    m = _line(V1, r"0–75: YAPILDI (\d+) · KISMEN (\d+) · YOK (\d+) · KAPSAM DIŞI (\d+) \((\d+) madde\)")
    ca = _count(a, 1)
    assert [ca["YAPILDI"], ca["KISMEN"], ca["YOK"], ca["KAPSAM DIŞI"], len(a)] == [int(x) for x in m.groups()]
    m = _line(V1, r"0A–0AT: YAPILDI (\d+) · KISMEN (\d+) · YOK (\d+) \((\d+) kod\)")
    cb = _count(b, 1)
    assert cb["KAPSAM DIŞI"] == 0
    assert [cb["YAPILDI"], cb["KISMEN"], cb["YOK"], len(b)] == [int(x) for x in m.groups()]


def test_v2_counts_match_table():
    rows = _section(V2, "## 3. Yeni / farklı maddeler")
    m = _line(V2, r"yeni / farklı (\d+) madde[^:]*: YAPILDI (\d+) · KISMEN (\d+) · YOK (\d+) · KAPSAM DIŞI (\d+) \(başlangıç")
    c = _count(rows, 2)
    assert [len(rows), c["YAPILDI"], c["KISMEN"], c["YOK"], c["KAPSAM DIŞI"]] == [int(x) for x in m.groups()]


def test_every_partial_or_missing_row_has_bekliyor_text():
    cases = [(V1, "## Bölümler 0–75", 1, 3), (V1, "## Locator 0A–0AT", 1, 3), (V2, "## 3. Yeni / farklı maddeler", 2, 4)]
    for path, sec, scol, wcol in cases:
        rows = _section(path, sec)
        head = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.startswith("|")]
        assert any("Bekliyor" in h for h in head), f"{path.name}: 'Bekliyor' sütun başlığı yok"
        for r in rows:
            if r[scol] in ("KISMEN", "YOK"):
                w = r[wcol].strip()
                assert w and w != "-", f"{path.name} {r[0]}: {r[scol]} satırında 'Bekliyor' boş"


def test_cited_test_names_exist():
    """Kanıt sütunundaki `test_...` adları (dosya ya da fonksiyon) tests/ altında bulunmalı: tahmini kanıt yazılmaz."""
    tdir = ROOT / "tests"
    files = {p.name for p in tdir.glob("*.py")}
    funcs = set()
    for p in tdir.glob("*.py"):
        funcs |= set(re.findall(r"^\s*def (test_\w+)", p.read_text(encoding="utf-8"), re.M))
    missing = []
    for path in (V1, V2):
        for tok in re.findall(r"`([^`]+)`", path.read_text(encoding="utf-8")):
            for part in re.split(r"[\s,;()]+", tok):
                part = part.split("::")[-1].strip(".:'\"")
                if not re.fullmatch(r"test_\w+(\.py)?", part):
                    continue
                if part.endswith(".py"):
                    ok = part in files
                else:
                    ok = part in funcs
                if not ok:
                    missing.append((path.name, part))
    # yeni dosya adı olarak planlanan (henüz yazılmamış) testler: P2-x paket tablosu (kabul testleri), kanıt değil
    planned = {"test_finding_model_v2.py", "test_forensics_v2.py", "test_verdict_dims_v2.py", "test_inputs_v2.py",
               "test_hw_depth.py"}
    missing = [m for m in missing if m[1] not in planned]
    assert not missing, missing
