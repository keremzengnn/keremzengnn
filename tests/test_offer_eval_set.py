"""Toplu teklif ölçümü (eval.run_set / build_summary / render_set_md): sentetik kalemler, anonimleştirme, compare-to."""
import json

from pcs7_analyzer.offer import eval as ev

PO = "6ES7653-2BA00-0XB5"      # PO paketi
SRV = "6ES7650-0XX00-0YE0"     # IPC-server (manuel)
OPT = "6ES7658-2XA00-0XB0"     # PO paketi (prefix kuralı)
OTH = "1XX0000-0AA00-0AA0"


def _entry(kapsam, real, tool, **kw):
    return {"kapsam": kapsam, "real": real, "tool": tool, "has_backup": tool is not None or kw.get("has_backup", False),
            "error": kw.get("error")}


def test_summary_classes_and_scopes():
    ents = [
        _entry("yalniz_upgrade", [(PO, 2), (SRV, 1)], [(PO, 3), (OTH, 1)]),
        _entry("hedef_konfig_degisti", [(PO, 1)], []),
        _entry("bilinmiyor", [(PO, 1)], None),                    # backup yok: yalnız dağılım
        _entry("yalniz_upgrade", [(PO, 1)], None, has_backup=True, error="analiz hatası: X"),
    ]
    s = ev.build_summary(ents)
    assert [t["id"] for t in s["teklifler"]] == ["T1", "T2", "T3", "T4"]
    assert s["ölçülen"] == 2
    assert s["teklifler"][2]["durum"] == "yalnız dağılım"
    assert s["teklifler"][3]["durum"] == "veri okunmuyor"
    cls = s["hata_sınıfı_sayısı"]
    assert cls["adet yanlış"] == 1          # PO 2 vs 3
    assert cls["manuel"] == 1               # IPC-server eksik
    assert cls["yanlış kalem / fazla"] == 1  # OTH
    assert cls["kural yok"] == 1            # hedef_konfig teklifinde PO, araç üretmedi
    assert cls["veri okunmuyor"] == 1
    # kapsam ayrımı: yalniz_upgrade toplamı hedef_konfig'i içermez
    up = ev._scope_total(s["toplam"]["yalniz_upgrade"])
    al = ev._scope_total(s["toplam"]["tümü"])
    assert up["gerçek"] == 2 and al["gerçek"] == 3
    assert s["kalem_tipi_dağılımı"]["PO paketi"] == 4


def test_render_and_anonymity(tmp_path):
    (tmp_path / "teklif").mkdir()
    (tmp_path / "eslesme.csv").write_text(
        "teklif,backup,kapsam\nteklif/musteriX_fiyat.xlsx,backup/musteriX.zip,yalniz_upgrade\n"
        "teklif/baska.xlsx,,bilinmiyor\nteklif/uc.xlsx,backup/musteriX.zip,hedef_konfig_degisti\n", encoding="utf-8")
    calls = []

    def fake_analyze(p):
        calls.append(p)
        return [(PO, 1)]
    real = {"musteriX_fiyat.xlsx": [(PO, 1)], "baska.xlsx": [(PO, 1), (SRV, 1)], "uc.xlsx": [(PO, 2)]}
    orig = ev.read_offer_items
    ev.read_offer_items = lambda p: real[p.name]
    try:
        s = ev.run_set(tmp_path, fake_analyze)
    finally:
        ev.read_offer_items = orig
    assert len(calls) == 1                   # aynı backup bir kez analiz edildi
    md = ev.render_set_md(s)
    js = json.dumps(s, ensure_ascii=False)
    for txt in (md, js):
        assert "musteriX" not in txt and ".xlsx" not in txt and ".zip" not in txt
    assert "T1" in md and "En sık 10 hata" in md and "yalniz_upgrade" in md


def test_compare_to():
    a = ev.build_summary([_entry("yalniz_upgrade", [(PO, 1), (OPT, 1)], [(PO, 1)])])
    b = ev.build_summary([_entry("yalniz_upgrade", [(PO, 1), (OPT, 1)], [(PO, 1), (OPT, 1), (OTH, 1)])])
    md = ev.render_set_md(b, json.loads(json.dumps(a)))
    assert "Önceki koşuya göre" in md
    assert "%50 → %100 (+50)" in md or "→ %100" in md
    assert "(+1)" in md


def test_single_render_unchanged():
    res = ev.compare([(PO, 1)], [(PO, 1)])
    assert "kapsama %100" in ev.render_md(res, [(PO, 1)])
