"""Installed Software / ALM export'larının envanter ve rapora bağlanması; export yoksa tek teyit maddesi; PCS 7 sürümü
tutarlılığı (düşük güvenli sürüm kesin yazılmaz). Sentetik fixture."""
import zipfile

from test_alm_keys import CSV as ALM_CSV
from test_installed_sw import BODY as SW_BODY

from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.confirm import FORBIDDEN, collect as confirm_collect
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.inventory import build_inventory
from pcs7_analyzer.report import _version_bullets, manual_items, render_markdown


def _bk(tmp_path, **files):
    bk = build_demo_project(tmp_path)
    for n, data in files.items():
        (bk / n).write_text(data, encoding="utf-8")
    return bk


def _state(inv):
    return {(r[0], r[1]): r for r in inv.sheet("Mevcut durum").rows}


def test_inventory_current_state_has_installed_versions(tmp_path):
    inv = build_inventory(_bk(tmp_path, **{"installedsftwexport.csv": SW_BODY}))
    st = _state(inv)
    assert st[("Yazılım", "PCS 7")][2] == "V10.0 SP1" and len(st[("Yazılım", "PCS 7")]) == 3
    assert not any("STEP 7" in str(r[1]) for r in inv.sheet("Mevcut durum").rows)      # STEP 7 satırı yok
    assert st[("Yazılım", "CFC (kurulu)")][2] == "V10.0 SP1" and st[("Yazılım", "SFC (kurulu)")][2] == "V10.0 SP1"
    assert st[("Yazılım", "WinCC (kurulu)")][2] == "V8.0 Upd7"
    assert [c for c in inv.confirm if c.topic == "Yazılım / lisans"][0].action.startswith("ALM License keys export'u verilmedi")


def test_inventory_two_pcs_use_labels_not_hostnames(tmp_path):
    other = ("SIMATIC products,,,,\r\nName, Version, Release, Release number,\r\n"
             "WinCC Runtime, V8.0 + Upd7, x, y\r\nSIMATIC PCS 7 Tools, V10.0 + SP1, x, y\r\n")
    bk = _bk(tmp_path, **{"installedsftwexport_ESPC01.csv": SW_BODY, "installedsftwexport_OSPC02.csv": other})
    inv = build_inventory(bk)
    text = " ".join(" ".join(map(str, r)) for s in inv.sheets for r in s.rows)
    assert "ESPC01" not in text and "OSPC02" not in text
    assert "PC-1" in text and "PC-2" in text


def test_inventory_alm_row_has_field_classes_but_no_secrets(tmp_path):
    inv = build_inventory(_bk(tmp_path, **{"License keys.csv": ALM_CSV}))
    row = _state(inv)[("Lisans", "ALM License keys")]
    assert "12 kayıt" in row[2] and "anahtar / seri değeri okunmadı" in row[2]
    assert "SECRETKEY" not in repr(row) and "99999999" not in repr(row) and "GİZLİ" not in row[2]


def test_missing_exports_single_confirm_item_inventory(tmp_path):
    inv = build_inventory(_bk(tmp_path))
    items = [c for c in inv.confirm if c.topic == "Yazılım / lisans"]
    assert len(items) == 1
    assert "Installed Software export'u verilmedi" in items[0].action and "ALM License keys export'u verilmedi" in items[0].action
    assert not FORBIDDEN.search(items[0].action)
    inv2 = build_inventory(_bk(tmp_path / "b", **{"installedsftwexport.csv": SW_BODY, "License keys.csv": ALM_CSV}))
    assert not [c for c in inv2.confirm if c.topic == "Yazılım / lisans"]


def test_missing_exports_single_confirm_item_analysis(tmp_path):
    an = analyze(_bk(tmp_path))
    items = [i for i in confirm_collect(an) if "export'u verilmedi" in i.action]
    assert len(items) == 1 and "Installed Software export'u verilmedi / ALM export'u verilmedi" in items[0].action
    an2 = analyze(_bk(tmp_path / "b", **{"installedsftwexport.csv": SW_BODY, "License keys.csv": ALM_CSV}))
    assert not [i for i in confirm_collect(an2) if "export'u verilmedi" in i.action]


def test_report_current_state_and_pcs7_consistency(tmp_path):
    an = analyze(_bk(tmp_path, **{"installedsftwexport.csv": SW_BODY, "License keys.csv": ALM_CSV}))
    lines = _version_bullets(an)
    ver = next(x for x in lines if x.startswith("**Versiyon:**"))
    assert "PCS 7 V10.0" in ver                                   # export: yüksek güven
    kur = next(x for x in lines if x.startswith("**Kurulu yazılım"))
    assert "STEP 7 V5.7 SP3 HF1" in kur and "WinCC V8.0 Upd7" in kur and "PCS 7 V10.0 SP1" in kur
    md = render_markdown(an)
    assert "ALM export'u" in md and "License key ve seri değeri okunmadı" in md and "SECRETKEY" not in md
    rows = dict((k, v) for k, v in manual_items(an))
    assert rows["Tesisteki lisans key'leri (ALM)"].startswith("ALM export'u backup'ta")


def test_low_confidence_family_not_written_as_fact(tmp_path):
    an = analyze(_bk(tmp_path))
    an.pcs7_family, an.pcs7_family_confidence = "V8.1", "low"
    ver = next(x for x in _version_bullets(an) if x.startswith("**Versiyon:**"))
    assert "PCS 7 V8.1 (" in ver and "sürümünden; kurulu sürüm teyit listesinde)" in ver   # başlıkla aynı sürüm, kaynağıyla
    acts = [i.action for i in confirm_collect(an) if i.topic == "PCS 7 sürümü"]
    assert acts and "Installed Software export'undan teyit et" in acts[0]
    an.pcs7_family, an.pcs7_family_confidence = "V8.1", "high"
    assert "PCS 7 V8.1" in next(x for x in _version_bullets(an) if x.startswith("**Versiyon:**"))


def test_zip_equals_folder_for_software_rows(tmp_path):
    bk = _bk(tmp_path / "f", **{"installedsftwexport.csv": SW_BODY, "License keys.csv": ALM_CSV})
    z = tmp_path / "b.zip"
    with zipfile.ZipFile(z, "w") as zf:
        for p in bk.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(bk.parent).as_posix())
    a = [r[:3] for r in build_inventory(bk).sheet("Mevcut durum").rows if r[0] in ("Yazılım", "Lisans")]
    b = [r[:3] for r in build_inventory(z).sheet("Mevcut durum").rows if r[0] in ("Yazılım", "Lisans")]
    assert a == b and a
