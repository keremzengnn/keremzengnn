"""LOADPROT.LOG -> `an.loadprot` (AS başına ES'te son yükleme) + envanter satırı + paket parity. Tamamen sentetik."""
import zipfile

from pcs7_analyzer.analyze import analyze, collect_loadprot, loadprot_by_label, loadprot_text
from pcs7_analyzer.collect import collect, needed
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import build_inventory
from pcs7_analyzer.source import open_source

H1 = " ***** Protocol Of Loading <MP\\AS02\\CPU 1\\AS02_Prog\\Charts> on 02/03/21 10:00:00"
H2 = " ***** Protocol Of Loading <MP\\AS02\\CPU 1\\AS02_Prog\\Charts> on 07/27/22 17:28:48"
LINES = [H1, "[10:00:01.1 AM] Blk_A [FC9] (OVERLOAD)", "", H2, "[5:28:50.2 PM] Blk_A [FC9] (OVERLOAD)",
         "[5:28:51.0 PM] Blk_B [FB9] (load failed)", "[5:28:52.0 PM] Blk_C [FB10] (Warning x)"]


def _put(bk, lines=LINES, rel="DEMO_MP/AS02/ES_LOC/1/GEN/LOADPROT.LOG"):
    p = bk / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin1"))
    return p


def _row(an_or_inv):
    return an_or_inv.loadprot


def test_analysis_loadprot(tmp_path):
    bk = build_demo_project(tmp_path / "d")
    assert analyze(bk).loadprot == {}                       # log yok: boş, hata yok
    _put(bk)
    an = analyze(bk)
    r = an.loadprot["AS02"]
    assert (r["first"][:10], r["last"][:10]) == ("2021-02-03", "2022-07-27")
    assert r["sections"] == 2 and r["errors"] == 1 and r["warnings"] == 1
    assert set(an.loadprot) == {"AS02"}                     # AS01 için log yok
    assert loadprot_text(an.loadprot) == "AS02: 2022-07-27"


def test_inventory_row_only_when_read(tmp_path):
    bk = build_demo_project(tmp_path / "d")
    inv = build_inventory(bk)
    cs = next(s for s in inv.sheets if s.name == "Mevcut durum")
    assert not any(r[1] == "Son yükleme (log)" for r in cs.rows)
    _put(bk)
    inv = build_inventory(bk)
    cs = next(s for s in inv.sheets if s.name == "Mevcut durum")
    rows = [r for r in cs.rows if r[1] == "Son yükleme (log)"]
    assert rows == [["Yükleme", "Son yükleme (log)", "AS02: 2022-07-27"]]


def test_package_parity(tmp_path):
    bk = build_demo_project(tmp_path / "d")
    _put(bk)
    assert needed("MP/AS02/ES_LOC/1/GEN/LOADPROT.LOG", 100_000)
    z = tmp_path / "paket.zip"
    st = collect(bk, z, log=lambda m: None)
    assert not st["errors"]
    with zipfile.ZipFile(z) as zf:
        assert any(n.endswith("LOADPROT.LOG") for n in zf.namelist())
    assert analyze(z).loadprot == analyze(bk).loadprot != {}
    a = next(s for s in build_inventory(bk).sheets if s.name == "Mevcut durum")
    b = next(s for s in build_inventory(z).sheets if s.name == "Mevcut durum")
    assert [r for r in a.rows if r[1] == "Son yükleme (log)"] == [r for r in b.rows if r[1] == "Son yükleme (log)"]


def test_isolation_and_edge_cases(tmp_path):
    bk = build_demo_project(tmp_path / "d")
    _put(bk, ["tanimsiz", "[x] y", H1.replace("02/03/21", "99/99/99")])        # tarih okunamıyor: AS yazılmaz
    an = analyze(bk)
    assert an.loadprot == {}
    # 16 MB üstü: kesik log tarih yazmaz, unknown.log'a düşer
    p = _put(bk, [H1] + ["[10:00:01.1 AM] Blk [FC9] (LOAD)"] * 10)
    with open(p, "ab") as f:
        f.write(b"x" * (17 * 1024 * 1024))
    src = open_source(bk)
    errors: list = []
    items = collect_loadprot(src, {"DEMO_MP/AS02"}, errors=errors)
    assert items == [] and errors and "16 MB" in errors[0][1]
    # başlık yolu 5 parça değil: eşlenemez
    _put(bk, [" ***** Protocol Of Loading <A\\B> on 02/03/21 10:00:00"])
    assert collect_loadprot(open_source(bk), {"DEMO_MP/AS02"}) == []


def test_label_matching_station_and_program():
    items = [{"project_dir": "P", "rel": "P/ES_LOC/1/GEN/LOADPROT.LOG", "station": "S1", "cpu": "C", "program": "Prg",
              "first": "2020-01-01 00:00:00", "last": "2021-01-01 00:00:00", "sections": 2, "errors": 0, "warnings": 0}]
    assert loadprot_by_label([("P", "AS01", "S1", "Prg")], items)["AS01"]["last"].startswith("2021")
    assert loadprot_by_label([("P", "AS02", "S2", "Prg2")], items) == {}
    assert loadprot_by_label([("Q", "AS01", "S1", "Prg")], items) == {}
