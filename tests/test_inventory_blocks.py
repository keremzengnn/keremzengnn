"""Envanter: kompakt block sayfaları ('Block klasörleri' + 'Bloklar'); standart library'ler tek tek listelenmez."""
import re

import pytest

from pcs7_analyzer import inventory as I
from pcs7_analyzer.demo import build_demo_project
from pcs7_analyzer.discovery import discover_source
from pcs7_analyzer.parsers.subblk import BlockHeader
from pcs7_analyzer.source import open_source


@pytest.fixture(scope="module")
def inv(tmp_path_factory):
    src = open_source(build_demo_project(tmp_path_factory.mktemp("invb")))
    d = discover_source(src)
    inv = I.Inventory(source="demo", created="", discovery=d)
    I._blocks(src, d, inv, lambda m: None)
    I._programs(src, d, inv)            # no-op: zincir _blocks'ta çözüldü, ayrı sayfa yok
    return inv


def _special(inv, proj):
    """{(tür, no): (satır, 'FB1990 ad (n inst.)' metni)} — gruplu detayın Block'lar hücresinden."""
    out = {}
    for r in inv.sheet("Blok detayı").rows:
        if r[0] != proj:
            continue
        for t in r[5].split(" · "):
            m = re.match(r"([A-Z]+)(\d+)", t)
            if m:
                out[(m.group(1), int(m.group(2)))] = (r, t)
    return out


def test_only_block_sheets(inv):
    assert [s.name for s in inv.sheets] == ["Block klasörleri", "Bloklar", "Blok detayı"]
    assert inv.blockmap_diag and inv.block_data


def test_folders_compact(inv):
    sh = inv.sheet("Block klasörleri")
    assert sh.headers == ["Proje", "AS / S7 program", "Block sayısı", "Program boyutu", "Library'ler", "Dikkat edilecek block",
                          "CFC / SFC"]                                  # demo'da ES_MAP kayıtları var -> sütun eklenir
    assert sh.note == ""                                                 # sheet notu yok, sadece tablo
    assert not any("00000002" in str(r) for r in sh.rows)                # boş klasör satırı yok
    as01 = next(r for r in sh.rows if r[0] == "DEMO_MP/AS01")
    assert as01[1] == "-"                                                # demo AS01: ID zinciri yok
    assert re.fullmatch(r"(FB \d+)( · FC \d+)?( · DB \d+)?( · OB \d+)?", as01[2])    # tek 'Block sayısı'
    assert re.fullmatch(r"(kod [\d,]+ MB · veri [\d,]+ MB|-)", as01[3])                 # program boyutu (1 MB = 1e6 bayt)
    assert "APL V8.0 – 1 block tipi; APL V8.1 – 2 block tipi; APL V8.2 – 1 block tipi" in as01[4]
    pos = [as01[4].index(f"APL V{v} –") for v in ("8.0", "8.1", "8.2", "9.1")]
    assert pos == sorted(pos)                                            # sürümler sayısal sıralı
    assert "V10.0" in as01[4]                                            # AdvLb100 = APL V10.0 (kullanıcı teyitli)
    assert "(APL: karışık versiyon)" in as01[4] and "Basis Library V8.1 – 1 block tipi" in as01[4]
    assert "CFC ELEMENTA" not in as01[4] and "ES_MAP" not in as01[4] and "CFC generated" not in as01[4]
    assert as01[4].split("; ")[-1].startswith("diğer Siemens: ")       # en sonda tek 'diğer Siemens: N'
    assert as01[5].startswith("Custom ") and " · şifreli-tanınmayan author " in as01[5] and " · tanınmayan author " in as01[5]
    assert "Logic Matrix 2" in as01[5]
    as02 = next(r for r in sh.rows if r[0] == "AS02")
    assert "F-System 4" in as02[5]
    assert "Custom 0 · şifreli-tanınmayan author 0 · tanınmayan author 0" in as02[5]     # risk kategorileri hep görünür
    # AS02: çapraz kontrol (HW export station adı / symbol table) geçti -> doğrulanmış (analizle aynı mantık)
    assert as02[1].startswith("AS02 (S7 program AS02_Prog") and "DEMO_MP/AS02/ombstx/offline/0000000A" in inv.folder_as
    assert any(c.topic == "Block klasörü ↔ AS" for c in inv.confirm)


def test_special_blocks_custom_and_comm(inv):
    s = _special(inv, "DEMO_MP/AS01")        # {(tür, no): (satır [proje, AS, kategori, author, dil, Block'lar], metin)}
    r, t = s[("FB", 1990)]
    assert r[2] == "Custom" and r[3] == "BM" and r[4] == "SCL" and t == "FB1990 SINAMICS_G120 (1 inst.)"
    assert s[("FB", 1993)][0][2] == "Custom" and s[("FB", 1993)][0][4] == "STL"
    assert s[("FB", 1990)][0] is not s[("FB", 1993)][0]                  # farklı dil -> farklı satır
    assert s[("FB", 2500)][0][2] == "Header'sız" and "E_AUTSIMRST (symbol)" in s[("FB", 2500)][1]
    assert s[("SFB", 14)][0][2] == "Haberleşme" and s[("SFB", 14)][1] == "SFB14 GET (1 inst.)"
    assert s[("FB", 60)][0][2] == "PCS 7 Library V7.1"
    assert s[("FB", 1700)][0][2] == "Logic Matrix"


def test_special_summary_first(inv):
    sm = inv.sheet("Bloklar")
    assert sm.headers == ["Kategori", "Adet", "Block numaraları"]
    cats = [r[0] for r in sm.rows]
    order = I._cat_order()
    assert cats == sorted(cats, key=lambda c: order.get(c, 99))          # _cat_order sırası
    custom = next(r for r in sm.rows if r[0] == "Custom")
    assert "FB1990" in custom[2] and custom[1] >= 2
    sh = inv.sheet("Blok detayı")
    assert sh.headers == ["Proje", "Klasör / AS", "Kategori", "Author", "Dil", "Block'lar"] and not sh.note
    assert all(len(r) == 6 for r in sh.rows)
    assert len({tuple(r[:5]) for r in sh.rows}) == len(sh.rows)           # (proje, AS, kategori, author, dil) başına tek satır
    assert "Standart library" not in inv.sheet("Bloklar").note and "listelenmez" not in inv.sheet("Bloklar").note
    assert "Klasörler (satır" not in inv.sheet("Block klasörleri").note


def test_summary_and_detail_no_truncation():
    cats = {"Custom": 40}
    nums = {"Custom": [f"FB{i}" for i in range(40)]}
    row = I._special_summary(__import__("collections").Counter(cats), nums)[0]
    assert row[1] == 40 and row[2].endswith("+25") and "FB14" in row[2] and "FB15" not in row[2]
    detail = [("P", "L", "Custom", "BM", "SCL", ("FB", i), I._block_text("FB", i, f"N{i}", i % 3)) for i in range(40)]
    det = I._special_detail_rows(detail)
    assert len(det) == 1 and det[0][:5] == ["P", "L", "Custom", "BM", "SCL"]
    items = det[0][5].split(" · ")
    assert len(items) == 40 and items[0] == "FB0 N0" and items[1] == "FB1 N1 (1 inst.)" and "+" not in det[0][5]


def test_standard_libraries_not_listed(inv):
    rows = inv.sheet("Blok detayı").rows
    authors = {r[3] for r in rows}
    assert not authors & {"AdvLib80", "AdvLib81", "AdvLib82", "DRIVER81", "ES_MAP"}     # ES_SFC = SFC kategorisi (WP1)
    s = _special(inv, "DEMO_MP/AS01")
    for key in (("FB", 1827), ("FB", 1851), ("FC", 256), ("FC", 1)):
        assert key not in s


def test_f_system_summarized(inv):
    f = [r for r in inv.sheet("Blok detayı").rows if r[0] == "AS02" and r[2] == "F-System"]
    assert len(f) == 2                                                   # author başına tek satır
    hl = next(r for r in f if "FB351" in r[5])
    assert [t.split(" ")[0] for t in hl[5].split(" · ")] == ["FB351", "FB352", "FB353"]
    assert sum(int(m) for m in re.findall(r"\((\d+) inst\.\)", hl[5])) == 7


def _b(name="", author="", kind="FB", nr=1):
    return BlockHeader(kind, nr, "", name, "1.0", author, "00001")


@pytest.mark.parametrize("name,author,protected,symbol,cat", [
    ("MotL", "AdvLib91", False, "", None),
    ("IL_BS", "AdvLibIL", False, "", None),
    ("SEL_R", "DRIVER91", False, "", None),
    ("SFC_FB", "ES_SFC", False, "", None),              # SFC system block'u özel değil (kullanıcı)
    ("R_TRIG", "", False, "", None),
    ("TSEND", "", False, "", "Haberleşme"),
    ("PUT", "SIMATIC", False, "", "Haberleşme"),
    ("MB_CPCLI", "SIEMENS", False, "", "Modbus"),
    ("XYZ", "SIEMENS", False, "", "Siemens add-on"),
    ("LM_Node", "AdvLibLM", False, "", "Logic Matrix"),
    ("", "", False, "F_CH_DI", "F-System"),
    ("", "", False, "TCON", "Haberleşme"),
    ("", "", False, "", "Header'sız"),
    ("PUMP_CTRL", "BM", False, "", "Custom"),
    ("PUMP_CTRL", "BM", True, "", "Custom"),
    ("PUMP_CTRL", "ZZZ", True, "", "Şifreli, tanınmayan author"),
    ("PUMP_CTRL", "ZZZ", False, "", "Tanınmayan author"),
    ("F_TRIG", "", False, "", None),
])
def test_special_category(name, author, protected, symbol, cat):
    assert I.special_category(_b(name, author), protected, symbol) == cat


def test_unknown_authors_listed_in_sheet_not_in_confirm(inv):
    """Tanınmayan author'lar 'Blok detayı'nda yazılı; teyit maddesi değil (kullanıcı kararı, 2026-12-10)."""
    unk = {r[3] for r in inv.sheet("Blok detayı").rows if r[2] == "Tanınmayan author"}
    assert unk and not [c for c in inv.confirm if c.topic == "Block author'ları"]
    assert "Tanınmayan author'lar" not in inv.sheet("Bloklar").note
    assert "Tanınmayan author'lar" not in inv.sheet("Blok detayı").note
