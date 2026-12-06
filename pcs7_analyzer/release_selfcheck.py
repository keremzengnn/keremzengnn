"""Release öz-kontrolü (`release-check --self`): sürüm senkronu + CHANGELOG + demo analiz + QA.

Müşteri backup'ı gerekmez (sentetik demo). Repo dışında (exe) pyproject / CHANGELOG yoksa o kontrol atlanır (başarısız sayılmaz)."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_version(root: Path = ROOT) -> tuple[bool, str]:
    from . import __version__
    py = root / "pyproject.toml"
    if not py.is_file():
        return True, f"pyproject.toml yok, atlandı (sürüm {__version__})"
    m = re.search(r'^version\s*=\s*"([^"]+)"', py.read_text(encoding="utf-8"), re.M)
    got = m.group(1) if m else ""
    return got == __version__, f"__version__ {__version__}, pyproject {got or 'okunamadı'}"


def check_changelog(root: Path = ROOT) -> tuple[bool, str]:
    from . import __version__
    cl = root / "CHANGELOG.md"
    if not cl.is_file():
        return True, "CHANGELOG.md yok, atlandı"
    m = re.search(r"^##\s*\[([^\]]+)\]", cl.read_text(encoding="utf-8"), re.M)
    got = m.group(1) if m else ""
    return got == __version__, f"CHANGELOG ilk başlık {got or 'bulunamadı'}, __version__ {__version__}"


def check_demo_qa(work: Path | None = None) -> tuple[bool, str]:
    """Demo projeyi üretir, analiz + QA koşar; QA'da 0 HATA beklenir."""
    from .cli import run
    from .demo import build_demo_project
    from .qa import run_qa
    with tempfile.TemporaryDirectory(prefix="pcs7_rc_") as tmp:
        base = Path(work) if work else Path(tmp)
        src = build_demo_project(base / "demo")
        out = base / "rapor"
        run(src, out, log=lambda m: None)
        issues, _ = run_qa(out)
        errs = [i for i in issues if i.level == "HATA"]
    return not errs, f"demo analiz + QA: {len(errs)} HATA" + (f" (ilk: {errs[0]})" if errs else "")


def run_selfcheck(root: Path = ROOT, demo: bool = True) -> list[tuple[str, bool, str]]:
    res = []
    for name, fn in (("sürüm senkronu", lambda: check_version(root)), ("CHANGELOG", lambda: check_changelog(root)),
                     *((("demo + QA", check_demo_qa),) if demo else ())):
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001 - kontrol çökmesi başarısızlık sayılır
            ok, detail = False, f"{type(e).__name__}: {e}"
        res.append((name, ok, detail))
    return res


def main(demo: bool = True) -> int:
    res = run_selfcheck(demo=demo)
    for name, ok, detail in res:
        print(f"{'GEÇTİ' if ok else 'KALDI'}  {name} — {detail}")
    failed = sum(1 for _, ok, _ in res if not ok)
    print(f"Toplam {len(res)} kontrol, {failed} kaldı.")
    return 1 if failed else 0
