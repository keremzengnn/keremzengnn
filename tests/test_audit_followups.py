"""Denetim 2026-12-13 yarım kalanları (sentetik): OS_LANGUAGE tek bulgu, fark aracında Tablo 1, içeriği pakette olmayan SUBBLK."""
import json
import zipfile
from types import SimpleNamespace as NS

from pcs7_analyzer import checks
from pcs7_analyzer.model import Confidence
from pcs7_analyzer.outdiff import compare_outputs, render


# --- (1) OS_LANGUAGE: OS başına değil tek bulgu, aynı dil bilgisi tekrar etmez --------------------------------------------
def _os(name, role="client"):
    return NS(info=NS(name=name, project="P", path=f"P/{name}", is_library=False), role=role, in_es=True, role_note="", license_role="")


def _lang_an(alg):
    return NS(os_projects=[_os("OS_SRV1", "server"), _os("OSC01"), _os("OSC02"), _os("OSC03")], wincc_alg=alg, wincc_mdf=[])


def test_os_language_single_finding_grouped():
    en = {"ENU": {"rows": 100, "filled": 99}, "DEU": {"rows": 100, "filled": 3}}
    alg = {n: {"languages": en, "source": f"P/{n}/x_Alg.mdf"} for n in ("OS_SRV1", "OSC01", "OSC02")}
    alg["OSC03"] = {"languages": {**en, "CHS": {"rows": 100, "filled": 90}}, "source": "P/OSC03/x_Alg.mdf"}
    c = checks.get_check("OS_LANGUAGE")
    f = c.func(c, _lang_an(alg))
    lang = [x for x in f if x.confidence == Confidence.HIGH]
    assert len(lang) == 1                                    # eskiden OS başına bir bulgu
    d = lang[0].detail
    assert d.count("OS alarm dilleri: ENU (+ DEU sistem metinleri); Asya dili yok") == 1
    assert "(OS: OS_SRV1, OSC01, OSC02)" in d and "Asya dili var (CHS)" in d and "(OS: OSC03)" in d
    alg.pop("OSC03")
    f = c.func(c, NS(os_projects=[_os("OS_SRV1", "server"), _os("OSC01"), _os("OSC02")], wincc_alg=alg, wincc_mdf=[]))
    assert len([x for x in f if x.confidence == Confidence.HIGH]) == 1 and f[0].severity == checks.Severity.LOW


# --- (2) fark: Tablo 1 'Genel değerlendirme' ------------------------------------------------------------------------------
def _out(d, note):
    d.mkdir(parents=True)
    (d / "rapor.json").write_text(json.dumps({"pcs7_family": "V8.1", "stations": [], "os_projects": [], "block_folders": []}),
                                  encoding="utf-8")
    ir = {"sections": [{"blocks": [{"caption": "Tablo 1: Genel değerlendirme", "columns": ["Konu", "Durum", "Not"],
                                    "rows": [{"cells": [{"text": "AS hardware (CPU, CP, I/O)"}, {"text": "Uygun"}, {"text": note}]},
                                             {"cells": [{"text": "Proje migration"}, {"text": "Dikkat"}, {"text": "V8.1 → V10.0 SP2"}]}]}]}]}
    (d / "report_ir.json").write_text(json.dumps(ir, ensure_ascii=False), encoding="utf-8")
    return d


def test_fark_includes_table1_rows(tmp_path):
    a = _out(tmp_path / "a", "Tüm modüller Released Modules listesinde.")
    b = _out(tmp_path / "b", "HW'de görünen modüllerin tümü listede; F-I/O modülleri HW export'ta görünmüyor, bu kontrole girmedi.")
    rows, meta = compare_outputs(a, b)
    t1 = [r for r in rows if r.section == "Genel değerlendirme"]
    assert len(t1) == 1 and t1[0].key == "AS hardware (CPU, CP, I/O)" and "F-I/O" in t1[0].b and t1[0].kind == "farklı"
    md = render(rows, meta)
    assert "## Genel değerlendirme (1)" in md and "| Genel değerlendirme | 2 | 2 | 1 |" in md
    rows, _ = compare_outputs(a, _out(tmp_path / "c", "Tüm modüller Released Modules listesinde."))
    assert rows == []
    (b / "report_ir.json").unlink()                         # eski çıktı (report_ir yok): çökmez, satırlar 'sadece A'
    rows, _ = compare_outputs(a, b)
    assert {r.kind for r in rows if r.section == "Genel değerlendirme"} == {"sadece A"}


def test_eval_set_optional_isterler_column(tmp_path):
    from pcs7_analyzer.offer import eval as ev
    (tmp_path / "eslesme.csv").write_text("teklif,backup,kapsam,isterler\nt1.xlsx,b1.zip,hedef_konfig_degisti,ist1.xlsx\n"
                                          "t2.xlsx,b1.zip,yalniz_upgrade,\n", encoding="utf-8")
    rows = ev.read_set(tmp_path)
    assert rows[0]["isterler"] == tmp_path / "ist1.xlsx" and rows[1]["isterler"] is None
    (tmp_path / "eslesme.csv").write_text("teklif,backup,kapsam\nt1.xlsx,b1.zip,yalniz_upgrade\n", encoding="utf-8")
    assert ev.read_set(tmp_path)[0]["isterler"] is None              # eski dosya biçimi geçerli


# --- (3) paket: manifestte listeli, içeriği olmayan SUBBLK.DBT / DBF --------------------------------------------------------
def _package_without(tmp_path, ext):
    from pcs7_analyzer.collect import MANIFEST, collect
    from pcs7_analyzer.demo import build_demo_project
    root = build_demo_project(tmp_path / "d")
    z = tmp_path / "p.zip"
    collect(root, z, log=lambda m: None)
    z2 = tmp_path / "p2.zip"
    target = f"DEMO_MP/AS01/ombstx/offline/00000001/SUBBLK.{ext}"
    with zipfile.ZipFile(z) as a, zipfile.ZipFile(z2, "w") as b:
        for n in a.namelist():
            data = a.read(n)
            if n == MANIFEST:
                data = "\n".join(ln.rsplit(",", 1)[0] + ",0" if ln.startswith(target + ",") else ln
                                 for ln in data.decode("utf-8").splitlines()).encode("utf-8") + b"\n"
            elif n.endswith(target):
                continue
            b.writestr(n, data)
    return z2, root


def test_package_missing_dbt_warns_no_false_unused(tmp_path):
    from pcs7_analyzer.analyze import analyze
    z, root = _package_without(tmp_path, "DBT")
    an = analyze(z, released_csv=root.parent / "released_demo.csv")
    w = [x for x in an.warnings if "SUBBLK.DBT içeriği pakette yok" in x]
    assert len(w) == 1
    assert any("SUBBLK.DBT içeriği pakette yok" in str(r) for r in an.unknown.rows())
    bf = next(b for b in an.block_folders if b.info.path.endswith("00000001"))
    assert bf.counts and not bf.memo_available                      # block sayımı yapılır, instance eşlemesi yok
    assert not [f for f in an.findings if f.check_id == "BLK_UNUSED" and "AS01" in (f.scope or "")]


def test_package_missing_dbf_warns_and_continues(tmp_path):
    from pcs7_analyzer.analyze import analyze
    z, root = _package_without(tmp_path, "DBF")
    an = analyze(z, released_csv=root.parent / "released_demo.csv")
    assert any("SUBBLK.DBF içeriği pakette yok" in x for x in an.warnings)
    assert any(b.counts for b in an.block_folders)                  # diğer klasörler analiz edildi
