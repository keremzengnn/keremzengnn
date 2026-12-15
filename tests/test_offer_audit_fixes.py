"""Teklif denetim düzeltmeleri (sentetik): APL / diğer library klasör sayısı ayrımı, risk cümlesi, multi-instance sayımı."""
from pathlib import Path

from pcs7_analyzer import pricing
from pcs7_analyzer.analyze import analyze
from pcs7_analyzer.parsers.subblk import BlockFolder, effective_instances
from test_as_kind import _proj


def test_facts_apl_klasor_only_apl_folders(tmp_path):
    _proj(tmp_path)
    an = analyze(tmp_path)
    f = pricing._facts(an, False)
    assert f["apl_n"] + f["diger_n"] == f["klasor_n"]
    assert f["apl_n"] >= 1                               # APL V8.1 block'lu klasör
    p = pricing._params(an, f)
    assert f"değişecek klasör {f['apl_n']}" in p["klasor"]
    assert f["apl_n"] <= f["klasor_n"]
    # APL'siz klasör APL sayısına girmez
    p2 = pricing._params(an, {**f, "apl_n": 0, "diger_n": 2, "klasor_n": 2})
    assert p2["klasor"] == "Basis / diğer library (APL dışı) 2 klasör"
    assert p2["etk_as"] == "etkilenen AS 2"                # etkilenen AS toplam kalır


def test_risk_sentence_matches_content():
    src = (Path(pricing.__file__)).read_text(encoding="utf-8")
    assert "teklif riskine eklendi" not in src            # Riskler sayfası yüzde / kalem yazmaz; cümle bunu iddia etmez
    assert "teyit edilmedi" not in src.split("Modbus TCP / Siemens add-on lisans kalemi")[1][:80]


def test_multi_instance_effective_count_is_per_block():
    bf = BlockFolder.__new__(BlockFolder)
    bf.instances_per_fb = {("FB", 1680): 5}
    bf.multi_instances = {("FB", 680): [("FB", 1680)]}
    # kapsayan FB'nin 5 DB'si içinde FB680 de 5 kez var: iki blok için ayrı doğru sayı; bunları toplamak çift sayımdır
    assert effective_instances(bf, ("FB", 1680)) == 5
    assert effective_instances(bf, ("FB", 680)) == 5
