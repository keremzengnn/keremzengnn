"""PK-1b: 'multiproject dışı proje' etiketi rapor (AS envanteri MP sütunu + Proje bilgileri) ve envanter 'Projeler' sayfasında."""
import copy

import pytest

from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.discovery import DiscoveryResult
from pcs7_analyzer.inventory import Inventory, _projects
from pcs7_analyzer.report import STANDALONE_LABEL, _as_rows, _version_bullets


@pytest.fixture(scope="module")
def an(tmp_path_factory):
    root = tmp_path_factory.mktemp("solo_demo")
    return analyze(build_demo_project(root), released_csv=root / "released_demo.csv")


def test_report_label_only_with_s7f_elsewhere(an):
    base_rows, base_bul = _as_rows(an), _version_bullets(an)
    assert not any(STANDALONE_LABEL in r[1] for r in base_rows)
    assert not any(STANDALONE_LABEL.capitalize() in b for b in base_bul)      # eski kopya (ESKI_BACKUP) 'dışı' sayılmaz
    a = copy.deepcopy(an)
    a.discovery.multiprojects = ["BASKA_MP/BASKA_MP.s7f"]          # demo projeleri bu MP'nin altında değil
    rows, bul = _as_rows(a), _version_bullets(a)
    assert len(rows) == len(base_rows) and all(len(r) == 5 for r in rows)      # sütun düzeni aynı
    assert any(r[1] == STANDALONE_LABEL for r in rows)
    assert any(b.lstrip("*").startswith(STANDALONE_LABEL.capitalize()) for b in bul)
    assert not any(w in b for b in bul for w in ("ÇIKARIM", "heuristic", "belirsiz"))


def test_inventory_projects_sheet_label():
    d = DiscoveryResult(root="x", multiprojects=["MP/MP.s7f"], projects=["MP/A/A.s7p", "Diger/Solo/Solo.s7p"])

    class _Src:
        entries: list = []

    inv = Inventory(source="x", created="", discovery=d)
    _projects(_Src(), d, inv)
    sh = inv.sheet("Projeler")
    assert sh.headers == ["Tür", "Ad", "Multiproject", "En yeni tarih", "Rol", "Yol"]
    mp_col = {r[1]: r[2] for r in sh.rows if r[0] == "Proje"}
    assert mp_col["Solo"] == "multiproject dışı proje" and mp_col["A"] == "MP"
