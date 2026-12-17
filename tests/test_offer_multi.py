"""WP-M1: çok hat = çok backup tek teklif (SENTETİK demo projeler, hat adları Hat-A / Hat-B)."""
import dataclasses

import pytest

from pcs7_analyzer import cli, pricing
from pcs7_analyzer.offer import multi
from pcs7_analyzer.offer.xlsxread import read_cells
from tests.test_pricing import _book, _sheet, _v11


@pytest.fixture(autouse=True)
def _no_auto_template(monkeypatch):
    from pcs7_analyzer import settings
    monkeypatch.setattr(settings, "offer_template_dirs", lambda: [])


def _analyze(root):
    from pcs7_analyzer.analyze import ManualInputs, analyze_source
    from pcs7_analyzer.source import open_source
    with open_source(root, lambda m: None) as s:
        return analyze_source(s, "V10.0SP2", None, lambda m: None, ManualInputs(), None)


@pytest.fixture(scope="module")
def demos(tmp_path_factory):
    from pcs7_analyzer.demo import build_demo_project
    return [build_demo_project(tmp_path_factory.mktemp(f"demo_m1_{i}")) for i in range(2)]


@pytest.fixture(scope="module")
def drafts(demos):
    return [pricing.build_draft(_analyze(r), {}) for r in demos]


def test_single_merge_equals_build_draft(drafts):
    """a) Tek taslak, hat adı boş: birleşik sonuç build_draft ile alan alan aynı."""
    d = drafts[0]
    m = multi.merge_drafts([("", d)])
    for f in dataclasses.fields(pricing.PricingDraft):
        assert getattr(m, f.name) == getattr(d, f.name), f.name
    # hat adı verilince yalnız önek eklenir: ürün sayısı / sırası aynı
    m2 = multi.merge_drafts([("Hat-A", d)])
    assert [p.mlfb for p in m2.products] == [p.mlfb for p in d.products]
    assert all(p.group.startswith("Hat-A") for p in m2.products)
    assert not any(c[0] == multi.SHARING_TOPIC for c in m2.confirm)        # tek hatta paylaşım sorusu yok


def test_two_lines_grouped_per_hat(drafts):
    """b) Gruplar hat başına ardışık, Mühendislik satırı toplamı, location dolu, teyit konusu önekli."""
    a, b = drafts
    m = multi.merge_drafts([("Hat-A", a), ("Hat-B", b)])
    assert len(m.products) == len(a.products) + len(b.products)
    groups = [p.group for p in m.products]
    heads = [g for i, g in enumerate(groups) if i == 0 or g != groups[i - 1]]
    assert len(heads) == len(set(heads))                                   # her grup tek kez, ardışık
    assert all(g.startswith(("Hat-A", "Hat-B")) for g in groups)
    first_b = next(i for i, g in enumerate(groups) if g.startswith("Hat-B"))
    assert all(g.startswith("Hat-A") for g in groups[:first_b]) and all(g.startswith("Hat-B") for g in groups[first_b:])
    assert len(m.engineering) == len(a.engineering) + len(b.engineering)
    assert [e.location for e in m.engineering] == ["Hat-A"] * len(a.engineering) + ["Hat-B"] * len(b.engineering)
    assert len({e.id for e in m.engineering}) == len(m.engineering)
    assert all(c[0].startswith(("Hat-A: ", "Hat-B: ")) or c[0] == multi.SHARING_TOPIC for c in m.confirm)
    assert any(c[0] == multi.SHARING_TOPIC for c in m.confirm)
    assert len(set(m.technical.siemens)) == len(m.technical.siemens)       # tekilleştirildi
    assert m.downtime and all(e.location in ("Hat-A", "Hat-B") for e in m.downtime)
    # girdi taslakları değişmedi
    assert not any(p.group.startswith("Hat-") for p in a.products)


def test_technical_dedup_and_prefix_when_different(drafts):
    a = dataclasses.replace(drafts[0], technical=pricing.Technical(["Ortak", "Sadece A"], ["M"], []))
    b = dataclasses.replace(drafts[1], technical=pricing.Technical(["Ortak", "Sadece B"], ["M"], []))
    m = multi.merge_drafts([("Hat-A", a), ("Hat-B", b)])
    assert m.technical.siemens == ["Ortak", "Hat-A: Sadece A", "Hat-B: Sadece B"]
    assert m.technical.customer == ["M"]


def test_location_column_template_gets_hat_name(drafts, tmp_path):
    """b) R5 tipi (Location sütunlu) sentetik şablonda E = hat adı."""
    m = multi.merge_drafts([("Hat-A", drafts[0]), ("Hat-B", drafts[1])])
    hdr = {"A": "Position", "B": "Type", "C": "Hours", "D": "Description", "E": "Location", "H": "Hourly Price"}
    n = len(m.engineering) + 2
    rows = {1: hdr}
    for i in range(n):                                                      # R5 düzeni (E = Location), satır sayısı büyütülmüş
        rows[i + 2] = {"A": f"{(i + 1) * 10:04d}", "B": "Other Type", "C": 0, "E": None, "F": None}
    rows[n + 2] = {"B": "Total Hours", "C": ("f", f"SUM(C2:C{n + 1})", 0)}
    tpl = _book(tmp_path / "t.xlsx", [("Mühendislik", _sheet(rows), False)])
    res = pricing.fill_template(m, tpl, tmp_path / "o.xlsx")
    eng = read_cells(tmp_path / "o.xlsx")["Mühendislik"]
    locs = [eng.get(("E", r)) for r in range(2, n + 2)]
    assert locs.count("Hat-A") == len(drafts[0].engineering) and locs.count("Hat-B") == len(drafts[1].engineering)
    assert res.written["mühendislik"] == len(m.engineering)


def test_run_multi_writes_single_offer(demos, tmp_path):
    out = tmp_path / "o"
    tpl = _v11(tmp_path / "tpl.xlsx")
    files = multi.run_multi(demos, ["Hat-A", "Hat-B"], out, tpl, "Test", lambda m: None)
    assert {p.name for p in files} == {"teklif_taslak.xlsx", "teklif_dayanak.xlsx", "teklif_proje.csv"}
    csv = (out / "teklif_proje.csv").read_text(encoding="utf-8-sig", errors="replace")
    assert "Hat-A: " in csv and "Hat-B: " in csv
    assert {"Dayanak", "Teyit"} <= set(read_cells(out / "teklif_dayanak.xlsx"))


def test_clean_errors(demos, tmp_path):
    """c) Hat adı yok / adet uyuşmazlığı / tekrar: temiz hata (ValueError, CLI'da argparse hatası)."""
    with pytest.raises(ValueError):
        multi.check_hats(demos, [])
    with pytest.raises(ValueError):
        multi.check_hats(demos, ["Hat-A"])
    with pytest.raises(ValueError):
        multi.check_hats(demos, ["Hat-A", "hat-a"])
    with pytest.raises(ValueError):
        multi.check_hats(demos, ["Hat-A", " "])
    for argv in (["teklif", str(demos[0]), str(demos[1]), "-o", str(tmp_path / "x")],
                 ["teklif", str(demos[0]), str(demos[1]), "--hat", "Hat-A", "-o", str(tmp_path / "x")]):
        with pytest.raises(SystemExit) as e:
            cli.main(argv)
        assert e.value.code == 2
    assert not (tmp_path / "x").exists()


def test_cli_multi_and_single_path(demos, tmp_path):
    tpl = _v11(tmp_path / "tpl.xlsx")
    out = tmp_path / "m"
    assert cli.main(["teklif", str(demos[0]), str(demos[1]), "--hat", "Hat-A", "--hat", "Hat-B",
                     "--template", str(tpl), "-o", str(out)]) == 0
    assert (out / "teklif_taslak.xlsx").exists()
    out1 = tmp_path / "s"
    assert cli.main(["teklif", str(demos[0]), "--template", str(tpl), "-o", str(out1)]) == 0
    csv = (out1 / "teklif_proje.csv").read_text(encoding="utf-8-sig", errors="replace")
    assert "Hat-" not in csv
