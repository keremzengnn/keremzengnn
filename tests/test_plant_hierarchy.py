"""Plant Hierarchy (AMDBase.db) okuyucu: tamamen UYDURMA sentetik Watcom sayfaları (gerçek ad / yapı değeri yok)."""
import struct

import pytest

from pcs7_analyzer.parsers import plant_hierarchy as phm
from pcs7_analyzer.parsers.plant_hierarchy import parse_amdbase

PS = 4096
CONT, LINK = 165, 166
TS = b"\x08" + b"\x11" * 8                 # CreationDate çapası (uydurma değer)


def _page(tid, rows, nxt=0, prev=0):
    pg = bytearray(PS)
    struct.pack_into("<HHIIH", pg, 6, len(rows), 0, prev, nxt, tid)
    end = PS
    for i, r in enumerate(rows):
        end -= len(r)
        pg[end:end + len(r)] = r
        struct.pack_into("<H", pg, 20 + 2 * i, end - 20)
    return bytes(pg)


def _systable_row(tid, count, first, name):
    body = b"\x00" + struct.pack("<IIIIIH", tid, count, first, first, 0, 1)
    body += bytes([len(name)]) + name.encode() + b"\x04BASE" + b"\x01N"
    return struct.pack("<H", len(body) + 2) + body


def _cont_row(obj_id, name, parent=None, children=0, objects=None, root=False, creator=None, comment=None):
    b0 = 0
    vals = []
    if root:
        b0 |= 0x80
    if children:
        b0 |= 0x20
    if parent is not None:
        b0 |= 0x08
    if objects is not None:
        b0 |= 0x02
    b1 = 0x10                                    # sabit 1 değerli sütun (gerçekte de hep 1 görüldü)
    b2 = 0x37 | (0x40 if creator is not None else 0) | (0x80 if comment is not None else 0)
    body = b"\x00" + bytes([b0, b1, b2, 0xDC])
    if root:
        body += b"\x10" + bytes(range(16))      # proje bağı (uydurma 16 bayt)
    for bit, v in ((5, children), (3, parent), (1, objects)):
        if b0 >> bit & 1:
            vals.append(v)
    body += b"".join(struct.pack("<I", v) for v in vals)
    body += struct.pack("<I", 1)                 # bayt 1 bit 4
    body += struct.pack("<I", obj_id) + bytes([len(name)]) + name.encode("latin1")
    for t in (creator, comment):
        if t is not None:
            body += bytes([len(t)]) + t.encode("latin1")
    body += TS + TS + b"\x00" * 40               # dolgu
    return struct.pack("<H", len(body) + 2) + body


def _link_row(src, rel, ttype, tid_, utype=0x1101001, uid=1):
    return struct.pack("<H7I", 30, 0x1101071, src, rel, ttype, tid_, utype, uid)


def _header(npages):
    pg = bytearray(PS)
    struct.pack_into("<I", pg, 8, PS - 20)
    struct.pack_into("<I", pg, 0x1C, npages)
    pg[0xCC:0xCC + 26] = b"WATCOM International Corp."
    return bytes(pg)


# Uydurma ağaç: 2 kök, 2. seviye 3 klasör, 3. seviye 1 klasör; chart bağlantıları.
TREE = [
    dict(obj_id=1, name="Tesis A", root=True, children=2),
    dict(obj_id=2, name="Bolum 1", parent=1, children=1, objects=2, comment="uydurma aciklama"),
    dict(obj_id=3, name="Bolum 2", parent=1, objects=1, creator="XY"),
    dict(obj_id=4, name="Alt 1", parent=2, objects=1),
    dict(obj_id=5, name="Tesis B", root=True, children=1),
    dict(obj_id=6, name="Bolum 3", parent=5, objects=0),
]
LINKS = [(2, 0x1101002, 0x10000001), (2, 0x1101003, 0x10000002), (3, 0x1101002, 0x20000003),
         (4, 0x1101002, 0x20000004)]


def _db(tmp_path, tree=TREE, links=LINKS, with_link=True, name="AMDBase.db", catalog_count=None):
    rows = [_cont_row(**d) for d in tree]
    pages = [_header(0)]
    cat = [_systable_row(CONT, catalog_count if catalog_count is not None else len(tree) + 1, 2, "FHContTable")]
    if with_link:
        cat.append(_systable_row(LINK, len(links), 4, "FHContLinkTable"))
    cat.append(_systable_row(170, 0, 9, "AMUserData"))
    pages.append(_page(1, cat))
    pages.append(_page(CONT, rows[:4], nxt=3))
    pages.append(_page(CONT, rows[4:], prev=2))
    lrows = [_link_row(s, phm.REL_OBJECT, t, i) for s, t, i in links]
    lrows += [_link_row(s, 0x1101086, 0x1101001, 1, 0, 0) for s in range(1, len(tree) + 1)]
    pages.append(_page(LINK if with_link else 0, lrows))
    pages.append(b"\x00" * PS)
    pages[0] = _header(len(pages))
    p = tmp_path / name
    p.write_bytes(b"".join(pages))
    return p


def test_tree_names_parents_and_levels(tmp_path):
    ph = parse_amdbase(_db(tmp_path))
    assert ph.error == "" and ph.engine == "watcom" and ph.page_size == PS
    assert ph.tree_ok and ph.object_count_match is True and ph.confidence == "high"
    assert [n.name for n in ph.roots] == ["Tesis A", "Tesis B"]
    assert [n.name for n in ph.children(1)] == ["Bolum 1", "Bolum 2"]
    assert ph.path_of(4) == "Tesis A\\Bolum 1\\Alt 1"
    assert ph.depth == 3 and ph.nodes[4].level == 3
    assert ph.nodes[2].comment == "uydurma aciklama" and ph.nodes[3].creator == "XY"
    assert ph.nodes[2].object_counts() == {"chart": 1, "sfc": 1}
    s = ph.summary()
    assert s["nodes"] == 6 and s["roots"] == 2 and s["levels"] == {1: 2, 2: 3, 3: 1}
    assert s["objects"] == {"chart": 3, "sfc": 1} and s["with_comment"] == 1
    assert "Tesis" not in str(s)                 # özet ad içermez


def test_child_count_mismatch_rejects_tree(tmp_path):
    bad = [dict(d) for d in TREE]
    bad[0]["children"] = 3                       # beyan 3, gerçek 2
    ph = parse_amdbase(_db(tmp_path, tree=bad))
    assert not ph.tree_ok and ph.depth == 0 and ph.confidence == "low"
    assert "alt klasör sayısı tutmuyor" in ph.problems
    assert len(ph.nodes) == 6                    # düz liste yine var


def test_object_count_mismatch_lowers_confidence(tmp_path):
    ph = parse_amdbase(_db(tmp_path, links=LINKS[:-1]))
    assert ph.tree_ok and ph.object_count_match is False and ph.confidence == "low"


def test_missing_parent_and_missing_link_table(tmp_path):
    bad = [dict(d) for d in TREE]
    bad[3]["parent"] = 99
    ph = parse_amdbase(_db(tmp_path, tree=bad, with_link=False))
    assert not ph.tree_ok and "ebeveyni bulunamayan düğüm" in ph.problems
    assert ph.links_total == 0 and ph.object_count_match is None


def test_catalog_gap_reported(tmp_path):
    ph = parse_amdbase(_db(tmp_path, catalog_count=20))
    assert any("katalogda 20 satır" in p for p in ph.problems)


@pytest.mark.parametrize("content", [b"", b"\x00" * 100, b"\xff" * (PS * 3), b"WATCOM" + b"\x00" * (PS * 2 + 7)])
def test_garbage_never_raises(tmp_path, content):
    p = tmp_path / "AMDBase.db"
    p.write_bytes(content)
    ph = parse_amdbase(p)
    assert not ph.tree_ok and (ph.error or ph.problems)


def test_truncated_and_corrupted_pages(tmp_path):
    p = _db(tmp_path)
    data = bytearray(p.read_bytes())
    for cut in (PS + 100, PS * 2 + 300, len(data) - PS - 5):
        q = tmp_path / f"cut{cut}.db"
        q.write_bytes(bytes(data[:cut]))
        parse_amdbase(q)                          # istisna yok
    for i in range(PS * 2, PS * 4, 97):          # satır alanlarına rastgele bozulma
        data[i] ^= 0x5A
    q = tmp_path / "bozuk.db"
    q.write_bytes(bytes(data))
    ph = parse_amdbase(q)
    assert isinstance(ph.nodes, dict)


def test_missing_file_and_size_limit(tmp_path):
    assert parse_amdbase(tmp_path / "yok.db").error
    p = _db(tmp_path)
    ph = parse_amdbase(p, max_bytes=PS)
    assert "büyük" in ph.error and not ph.nodes


def test_no_ph_table(tmp_path):
    pages = [_header(3), _page(1, [_systable_row(170, 0, 2, "AMUserData")]), b"\x00" * PS]
    p = tmp_path / "AMDBase.db"
    p.write_bytes(b"".join(pages))
    ph = parse_amdbase(p)
    assert not ph.nodes and "FHContTable yok (PH tablosu bulunamadı)" in ph.problems
