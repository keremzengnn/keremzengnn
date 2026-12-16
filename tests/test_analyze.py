"""Uçtan uca: sahte demo backup'ı (klasör ve zip) üzerinde analiz + rapor."""
import json
import re

import pytest

from pcs7_analyzer.analyze import analyze, staged_path_from
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.model import Severity
from pcs7_analyzer.report import render_html, render_json, render_markdown


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    root = tmp_path_factory.mktemp("demo")
    bk = build_demo_project(root)
    return bk, root / "released_demo.csv"


@pytest.fixture(scope="module")
def an(demo):
    bk, rel = demo
    return analyze(bk, released_csv=rel)


def _ids(an):
    return {f.check_id for f in an.findings}


def test_versions(an):
    assert an.pcs7_family == "V8.1"
    assert any("V5.5 SP4" in v.value for v in an.versions)
    assert any("WinCC V7.3" in v.value for v in an.versions)


def test_stale_backup_excluded(an):
    assert an.stale_dirs == ["ESKI_BACKUP/DEMO_MP/AS01"]
    assert not any(b.info.path.startswith("ESKI_BACKUP") for b in an.block_folders)
    assert "CONS_BACKUP_DATES" not in _ids(an)           # farklı tarihli backup bulgusu hiçbir çıktıda yok


def test_stations_and_hsync_not_found(an):
    names = sorted(s.name for s in an.stations)
    assert names == ["AS01", "AS02"]
    hs = [m for m in an.hw_matches if "960-1AA06" in m.order]
    assert hs and hs[0].status.startswith("bulunamadı")
    assert "HW_RELEASED" in _ids(an)


def test_block_folders(an):
    as01 = next(b for b in an.block_folders if b.as_label == "AS01")
    assert as01.counts == {"FB": 16, "FC": 4, "DB": 23, "OB": 4}
    assert as01.fb_instances[1827] == 5
    assert as01.fb_instances[1990] == 1           # >= 0x80 byte'lı FB numarası
    assert set(as01.mixed_versions["APL"]) == {"V8.0 (1)", "V8.1 (2)", "V8.2 (1)", "V9.1 (1)", "V10.0 (1)"}
    assert {"Logic Matrix", "SFC", "PCS 7 Lib V7.1"} <= set(as01.features)
    # Siemens library block'ları (AdvLib91 / AdvLb100 / DRIVR100, şifreli olsa da) custom değil
    assert {c.number for c in as01.custom_blocks} == {1990, 1993, 2500, 2501, 2502, 2503}
    assert as01.protected == ["FB2502"] and as01.protected_siemens == 2      # FB1861 + FC257 (OB40 header'sız kayıt)
    assert as01.unknown_authors == ["ZZINTEG"]
    assert {c.number: c.category for c in as01.custom_blocks}[2503] == "Tanınmayan author"
    assert as01.symbol_only == ["FB1994 E_AS_PUT"]
    assert "(symbol)" in next(c.name for c in as01.custom_blocks if c.number == 2500)
    assert any(b.info.is_empty for b in an.block_folders)


def test_f_system_detected_from_symbols(an):
    as02 = next(b for b in an.block_folders if b.as_label == "AS02")
    assert "F-System" in as02.features
    assert as02.f_driver_instances == 6          # F_CH_DI ×4 + F_CH_DO ×2
    assert not as02.custom_blocks                 # header'sız F-block'lar custom sayılmaz
    f = [x for x in an.findings if x.check_id == "HW_F_EXPORT_MISSING"]
    assert f and "AS02" in f[0].detail


def test_os_consistency(an):
    (d,) = [x for x in an.os_diffs if x.kind == "copy"]
    assert d.b_label == "PC_KOPYALARI/SRV1"
    assert "GraCS/Tank_2.pdl" in d.newer_b
    assert {"GraCS/Tank_New.pdl", "ScriptAct/Global_new.bac"} <= set(d.only_b)
    assert not any("@" in f for f in d.only_a + d.only_b + d.newer_a + d.newer_b)
    assert "GraCS/Tank_3.pdl" in d.newer_a
    assert not any("pas" in x.lower() for x in d.only_a + d.only_b)   # PC adı klasörü normalize
    f = next(x for x in an.findings if x.check_id == "CONS_ES_SERVER" and "OS PC kopyası" in x.detail)
    assert f.severity is Severity.HIGH
    assert "reconciliation" not in f.detail and "master" not in f.detail


def test_client_groups(an):
    assert len(an.client_groups) == 2            # OSC01+OSC02+OSC03 (ref; '@' dosyası farkı sayılmaz), OS1000
    ref = next(g for g in an.client_groups if g.is_reference)
    assert sorted(m.rsplit("/", 1)[-1] for m in ref.members) == ["OSC01", "OSC02", "OSC03"]
    assert not any("@" in f for g in an.client_groups for f in g.only_in_group + g.missing_in_group)


def test_os_details(an):
    srv = next(o for o in an.os_projects if o.info.name == "OS_SRV1" and o.in_es)
    assert srv.role == "server"
    assert not hasattr(srv, "custom_typicals")           # '@' ile başlayan hiçbir dosya custom değil
    assert srv.pictures.get("typicals", 0) >= 1 and "custom_typicals" not in srv.pictures
    assert srv.f_faceplates == ["@PG_SWC_MOS1.pdl"]
    assert srv.opc_folder == ["opc/dataaccess"]          # klasör kanıt değil
    assert srv.opc == ["OPC bağlantısı ×2 (tag export)"]  # kanıt: export'taki OPC bağlantıları


def test_expected_checks(an):
    assert {"LIB_APL_V8", "LIB_LOGIC_MATRIX", "LIB_SFC", "LIB_PCS7_V71", "LIB_F_SYSTEM", "BLK_CUSTOM",
            "BLK_SYMBOL_MISMATCH", "COMM_AS_AS", "OS_OPC", "HW_GSD_3RD_PARTY",
            "CONS_CLIENTS"} <= _ids(an)
    assert not {"OS_CUSTOM_TYPICALS", "AS_STOP_NO_TCIR"} & _ids(an)
    assert not any("PCS7TypicalsDemoAPL" in f.detail or "iç prosedürde" in f.detail for f in an.findings)
    # demo'da master data library (.s7l) yok: LIB_MASTERDATA_DIFF 'kontrol edilmedi' (iç sınıf A) tek beklenen madde
    # PK-4 OS_ check'leri: demo OS .mdf'leri yok -> 'kontrol edilmedi'
    os_nc = {"OS_PICTURE_TREE_PH", "OS_TIME_SYNC", "OS_CUSTOM_PDL_SCRIPT", "OS_LANG_MISMATCH", "OS_CONN_TYPES",
             "OS_TEMPLATE_CONTROL", "OS_TAG_KIND", "OS_LIFEBEAT", "OS_WEB_OPTION", "OS_USER_ADMIN"}
    assert {c for c, _ in an.not_checked} - os_nc in (set(), {"LIB_MASTERDATA_DIFF"})
    assert not os_nc & {f.check_id for f in an.findings}      # demo'da bu check'lerden bulgu üretilmez


def test_report_structure(an):
    md = render_markdown(an)
    order = ["**ÖZET**", "## Sonuç: Proje upgrade edilebilir, zorluklar var", "Tablo 1: Genel değerlendirme",
             "**PROJE ENVANTERİ**", "## Proje bilgileri", "Tablo 2: AS envanteri", "Tablo 3: OS yapısı",
             "Tablo 4: WinCC yapısı", "Tablo 5: Yazılım içeriği", "**RİSKLER**", "## Zorluklar",
             "Tablo 6: Zorluklar ve etkileri", "## Upgrade hazırlık listesi", "## Manuel girişler",
             "## Teklif öncesi netleşmesi gerekenler", "## Referans dokümanlar"]
    pos = [md.index(h) for h in order]
    assert pos == sorted(pos)
    assert "Upgrade yaklaşımı" not in md
    assert "AS STOP" not in md and "Planlı duruş" not in md and "Duruş zaten" not in md
    assert "Farklı tarihli backup'lar:" not in md and "Aynı projenin farklı tarihli" not in md
    assert not re.search(r"@\w+\.pdl[^\n]*(custom|standart dışı)", md, re.I)
    assert "| AS02 F-System | Yüksek |" in md
    assert "| AS01 opsiyonları | Düşük–Orta |" in md       # Logic Matrix kurulu ama kullanılmıyor -> Düşük
    assert "| AS02 F-System | Aksiyon gerekli |" in md
    html = render_html(an)
    assert "#000028" in html and "#009999" in html
    assert 'class="badge high"' in html
    json.loads(render_json(an))


def test_zip_gives_same_result(demo, an, tmp_path):
    bk, rel = demo
    z = tmp_path / "b.zip"
    import zipfile
    with zipfile.ZipFile(z, "w") as zf:
        for p in sorted(bk.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(bk).as_posix())
    az = analyze(z, released_csv=rel)
    assert sorted((f.check_id, f.detail) for f in az.findings) == sorted((f.check_id, f.detail) for f in an.findings)


def test_source_not_modified(tmp_path):
    bk = build_demo_project(tmp_path)
    snap = sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in bk.rglob("*"))
    analyze(bk)
    assert sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in bk.rglob("*")) == snap


def test_without_released_list(demo, monkeypatch):
    import pcs7_analyzer.analyze as A
    monkeypatch.setattr(A, "data_dirs", lambda: [])
    bk, _ = demo
    a = analyze(bk)
    assert ("HW_RELEASED", "data/released_modules_<versiyon>.csv yok") in a.not_checked
    assert "kontrol edilmedi" in render_markdown(a).lower()


def test_empty_source(tmp_path):
    a = analyze(tmp_path)
    md = render_markdown(a)
    assert "Sonuç: Mevcut versiyon tespit edilemedi" in md


@pytest.mark.parametrize("fam, path", [("V8.1", ["V8.2 SP1", "V9.1 SP2", "V10.0 SP2"]),
                                       ("V8.2", ["V9.1 SP2", "V10.0 SP2"]), ("V9.0", ["V9.1 SP2", "V10.0 SP2"]),
                                       ("V9.1", ["V10.0 SP2"]), (None, ["V8.2 SP1", "V9.1 SP2", "V10.0 SP2"])])
def test_staged_path(fam, path):
    assert staged_path_from(fam) == path


def test_nested_zip_backup(tmp_path):
    """Eski backup bir iç zip'in içinde: açılıp taranmalı, farklı tarihli kopya olarak ayrılmalı."""
    import shutil
    import zipfile
    bk = build_demo_project(tmp_path)
    old = bk / "ESKI_BACKUP"
    with zipfile.ZipFile(bk / "eski.zip", "w") as zf:
        for p in sorted(old.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(old).as_posix())
    shutil.rmtree(old)
    outer = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer, "w") as zf:
        for p in sorted(bk.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(bk).as_posix())
    for src in (bk, outer):
        a = analyze(src, released_csv=tmp_path / "released_demo.csv")
        assert a.stale_dirs == ["eski.zip!/DEMO_MP/AS01"], src
        assert any("İç içe arşivler açılıp tarandı" in w for w in a.warnings)
        assert sorted(b.as_label for b in a.block_folders if b.counts) == ["AS01", "AS02"]


def test_interface_change_check(an):
    f = [x for x in an.findings if x.check_id == "LIB_INTERFACE" and x.scope == "AS01"]
    assert f and "Intlk16 ×5" in f[0].detail and "APL:" in f[0].detail


def test_im_drv_and_box_rtx(an):
    import copy
    from pcs7_analyzer.checks import box_rtx, get_check, im_drv
    a = copy.deepcopy(an)
    a.block_folders[0].block_names.append("IM_DRV")
    a.stations[0].station_text += " SIMATIC PCS 7 BOX RTX"
    assert im_drv(get_check("IM_DRV"), a)[0].scope == a.block_folders[0].as_label
    f = box_rtx(get_check("HW_BOX_RTX"), a)[0]
    assert f.blocking


def test_shipped_released_list(demo):
    """Gömülü Released Modules V10.0 SP2 listesi: demo'daki gerçek MLFB'ler listede, H-Sync aksesuar notuyla bulunamadı."""
    bk, _ = demo
    a = analyze(bk)
    st = {m.order: m for m in a.hw_matches}
    assert st["6ES7 414-5HM06-0AB0"].status == "listede"          # V6.0 ~ V6.x
    assert st["6GK7 443-1EX30-0XE0"].status == "listede"          # V3.0 ~ V3.x
    assert st["6ES7 960-1AA06-0XA0"].status.startswith("bulunamadı")
    assert "aksesuar" in st["6ES7 960-1AA06-0XA0"].note
