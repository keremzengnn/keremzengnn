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


def _special(inv):
    """{(tür, no): (satır, 'FB1990 ad' metni)} — toplu detayın Block'lar hücresinden (her block bir kez)."""
    out = {}
    for r in inv.sheet("Blok detayı").rows:
        for t in r[2].split(" · "):
            m = re.match(r"([A-Z]+)(\d+)", t)
            if m:
                key = (m.group(1), int(m.group(2)))
                assert key not in out                                 # her block tek satırda, bir kez
                out[key] = (r, t)
    return out


def test_only_block_sheets(inv):
    assert [s.name for s in inv.sheets] == ["Block klasörleri", "Bloklar", "Blok detayı"]
    assert inv.blockmap_diag and inv.block_data


def test_folders_compact(inv):
    sh = inv.sheet("Block klasörleri")
    assert sh.headers == ["Proje", "AS", "Block sayısı", "Library'ler", "Dikkat edilecek block",
                          "CFC / SFC"]                                  # demo'da ES_MAP kayıtları var -> sütun eklenir
    assert "Program boyutu" not in sh.headers                            # kullanıcı isteği: program boyutu sütunu yok
    assert sh.note == ""                                                 # sheet notu yok, sadece tablo
    assert not any("00000002" in str(r) for r in sh.rows)                # boş klasör satırı yok
    as01 = next(r for r in sh.rows if r[0] == "DEMO_MP/AS01")
    assert as01[1] == "-"                                                # demo AS01: ID zinciri yok
    assert re.fullmatch(r"(FB \d+)( · FC \d+)?( · DB \d+)?( · OB \d+)?", as01[2])    # tek 'Block sayısı'
    libs = as01[3].split(" · ")                                          # yalnız ad + sürüm: sayı / 'block tipi' yok
    assert "block tipi" not in as01[3] and "diğer Siemens" not in as01[3] and "karışık" not in as01[3]
    assert "APL V8.0 / V8.1 / V8.2 / V9.1 / V10.0" in libs               # karışık sürüm: sayısal sıralı, ' / ' ile (V10.0 teyitli)
    assert "Basis V8.1 / V10.0" in libs and "PCS 7 Library V7.1" in libs and "Logic Matrix" in libs
    assert "CFC ELEMENTA" not in as01[3] and "ES_MAP" not in as01[3] and "CFC generated" not in as01[3]
    assert as01[4].startswith("Custom ") and " · tanınmayan author " in as01[4] and "Logic Matrix 2" in as01[4]
    assert " 0" not in as01[4] and as01[4].endswith("V7.1 1")            # sıfırlı kategori yok
    assert re.fullmatch(r"(\d+ runtime group · \d+ instance)?( · )?(SFC \d+)?", as01[5]) and "SFC 2" in as01[5]   # kısa
    as02 = next(r for r in sh.rows if r[0] == "AS02")
    assert "F-System 4" in as02[4] and "Custom" not in as02[4] and "tanınmayan" not in as02[4]
    # AS02: çapraz kontrol (HW export station adı / symbol table) geçti -> doğrulanmış; AS hücresi kısa
    assert as02[1] == "AS02 · CPU 414-5H" and "DEMO_MP/AS02/ombstx/offline/0000000A" in inv.folder_as
    assert "S7 program" not in as02[1] and "rack" not in as02[1]
    assert any(c.topic == "Block klasörü ↔ AS" for c in inv.confirm)


def test_special_blocks_custom_and_comm(inv):
    s = _special(inv)        # {(tür, no): (satır [author, dil, Block'lar, Nerede], metin)}
    r, t = s[("FB", 1990)]
    assert r[0] == "BM" and r[1] == "SCL" and t == "FB1990 SINAMICS_G120" and r[3] == "AS01"   # 'inst.' yok
    assert s[("FB", 1993)][0][0] == "BM" and s[("FB", 1993)][0][1] == "STL"
    assert s[("FB", 1990)][0] is not s[("FB", 1993)][0]                  # farklı dil -> farklı satır
    hl = s[("FB", 2500)]
    assert hl[0][0] == "(header'sız)" and hl[1] == "FB2500 E_AUTSIMRST"   # '(symbol)' işareti yok
    # yalnız özel library: haberleşme / V7.1 / Logic Matrix / F-System kategorileri bu sayfada yok
    for key in (("SFB", 14), ("FB", 60), ("FB", 1700)) + tuple(k for k in s if k[1] in (351, 352, 353)):
        assert key not in s
    assert not any("inst." in r[2] or "(symbol)" in r[2] for r in inv.sheet("Blok detayı").rows)


def test_special_summary_first(inv):
    sm = inv.sheet("Bloklar")
    assert sm.headers == ["Kategori", "Adet", "Block numaraları"]
    cats = [r[0] for r in sm.rows]
    order = I._cat_order()
    assert cats == sorted(cats, key=lambda c: order.get(c, 99))          # _cat_order sırası
    custom = next(r for r in sm.rows if r[0] == "Custom")
    assert "FB1990" in custom[2] and custom[1] >= 2
    sh = inv.sheet("Blok detayı")
    assert sh.headers == ["Library (author)", "Dil", "Block'lar", "Nerede"] and not sh.note
    assert all(len(r) == 4 for r in sh.rows)
    assert len({tuple(r[:2]) for r in sh.rows}) == len(sh.rows)           # (author, dil) başına tek satır
    assert "Standart library" not in inv.sheet("Bloklar").note and "listelenmez" not in inv.sheet("Bloklar").note
    assert "Klasörler (satır" not in inv.sheet("Block klasörleri").note


def test_summary_and_detail_no_truncation():
    cats = {"Custom": 40}
    nums = {"Custom": [f"FB{i}" for i in range(40)]}
    row = I._special_summary(__import__("collections").Counter(cats), nums)[0]
    assert row[1] == 40 and row[2].endswith("+25") and "FB14" in row[2] and "FB15" not in row[2]
    detail = [("L", "BM", "SCL", ("FB", i), I._block_text("FB", i, f"N{i}")) for i in range(40)]
    det = I._special_detail_rows(detail)
    assert len(det) == 1 and det[0][:2] == ["BM", "SCL"] and det[0][3] == "L"
    items = det[0][2].split(" · ")
    assert len(items) == 40 and items[0] == "FB0 N0" and items[1] == "FB1 N1" and "+" not in det[0][2]


def test_detail_aggregated_once_across_as_and_library():
    """Aynı (author, dil): AS'ler + library projesi tek satır; block bir kez; Nerede hepsi, library sonda; boş author sonda."""
    d = []
    for where in ("AS02", "Soda_lib (library)", "AS01", "AS03"):
        for nr, nm in ((675, "MOT_SC"), (678, "VAL_SC")):
            d.append((where, "SC", "SCL", ("FB", nr), I._block_text("FB", nr, nm)))
    d.append(("AS01", "", "STL", ("FC", 5), "FC5 X"))
    d.append(("AS01", "ABC", "STL", ("FB", 9), "FB9 Y"))
    rows = I._special_detail_rows(d)
    assert rows[0] == ["ABC", "STL", "FB9 Y", "AS01"]
    sc = next(r for r in rows if r[0] == "SC")
    assert sc == ["SC", "SCL", "FB675 MOT_SC · FB678 VAL_SC", "AS01, AS02, AS03, Soda_lib (library)"]
    assert rows[-1][0] == "(header'sız)"


def test_standard_libraries_not_listed(inv):
    rows = inv.sheet("Blok detayı").rows
    authors = {r[0] for r in rows}
    assert not authors & {"AdvLib80", "AdvLib81", "AdvLib82", "DRIVER81", "ES_MAP", "AdvLb100", "TECHN71", "CHN71"}
    s = _special(inv)
    for key in (("FB", 1827), ("FB", 1851), ("FC", 256), ("FC", 1)):
        assert key not in s


def test_f_system_not_in_detail(inv):
    assert not any("FB351" in r[2] for r in inv.sheet("Blok detayı").rows)   # F-System 'Bloklar' özetinde, detayda yok
    assert "F-System" in {r[0] for r in inv.sheet("Bloklar").rows}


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
    unk = {r[0] for r in inv.sheet("Blok detayı").rows}
    assert "ZZINTEG" in unk and not [c for c in inv.confirm if c.topic == "Block author'ları"]
    assert "Tanınmayan author'lar" not in inv.sheet("Bloklar").note
    assert "Tanınmayan author'lar" not in inv.sheet("Blok detayı").note


def test_source_status_column(tmp_path_factory):
    """'Blok detayı' 'Kaynak durumu' sütunu: derlenmiş ≠ kaynak, 'bozuk' denmez; veri yoksa sütun yok."""
    src = open_source(build_demo_project(tmp_path_factory.mktemp("invsrc")))
    d = discover_source(src)
    inv2 = I.Inventory(source="demo", created="", discovery=d)
    I._blocks(src, d, inv2, lambda m: None)
    before = list(inv2.sheet("Blok detayı").headers)
    I._block_source_status(src, d, inv2)
    sh = inv2.sheet("Blok detayı")
    if sh.rows:
        assert sh.headers == before + ["Kaynak durumu"]
        assert all(len(r) == len(sh.headers) for r in sh.rows)
        assert all("bozuk" not in str(r[-1]) and r[-1] for r in sh.rows)
    else:
        assert sh.headers == before
