"""
WinCC OS alarm (<os>Alg.mdf) ve tag logging (<os>Tlg.mdf) veritabanı: dil tabloları, AS önekleri, archive tag sayısı.

SQL Server veri sayfası ham okuması (SQL Server gerekmez, sadece okuma). Tablo adı çözümü allocation unit zinciriyle:
auid = (m_indexId << 48) | (m_objId << 16) -> sysallocunits (nesne 7, type ofset 8, ownerid ofset 9) -> sysrowsets
(nesne 5, idmajor ofset 9) -> sysschobjs (nesne 34, ad). Kullanıcı tablolarının sayfa başlığı m_indexId = 256 taşır ve küçük
m_objId (30, 32 …) taşır. Ghost / forwarding kayıtları atlanır. Zincir doğrulanamazsa None döner (tahmin yok).

Müşteri verisi (alarm metni, tag adı) saklanmaz: sadece sayılar ve AS öneki (`AS01/@...` origin kalıbının ilk bölümü).
"""
from __future__ import annotations

import re
import struct
from collections import Counter

_PAGE = 8192
_USER_IDX = 256
_SYSALLOC, _SYSROWSETS, _SYSSCHOBJS = 7, 5, 34
_LANG_TABLE = re.compile(r"^ALGCSDATA([A-Z]{3})$")
_ARCHIVE_TABLE = "ARCHIVE"
_AS_ORIGIN = re.compile(r"^(AS\w+)/@")


def _page_header(d, pg: int):
    o = pg * _PAGE
    if d[o + 1] != 1:                       # sadece veri sayfaları
        return None
    return struct.unpack_from("<i", d, o + 24)[0], struct.unpack_from("<H", d, o + 6)[0]


def _page_rows(d, pg: int, want_vals: bool = True):
    """Sayfadaki birincil kayıtlar: (sabit_bayt, [değişken sütun baytları]). Değişken sütunsuz satır vals=[]."""
    o = pg * _PAGE
    n = struct.unpack_from("<H", d, o + 22)[0]
    for s in range(min(n, 4000)):
        try:
            off = struct.unpack_from("<H", d, o + _PAGE - 2 - 2 * s)[0]
            if off < 96 or off > 8000:
                continue
            st = d[o + off]
            if (st >> 1) & 7 != 0:
                continue
            fe = struct.unpack_from("<H", d, o + off + 2)[0]
            if fe < 4 or off + fe + 2 > _PAGE:
                continue
            fx = bytes(d[o + off + 4:o + off + fe])
            vals: list[bytes] = []
            if st & 0x20 and want_vals:
                nc = struct.unpack_from("<H", d, o + off + fe)[0]
                nb = (nc + 7) // 8
                vc = struct.unpack_from("<H", d, o + off + fe + 2 + nb)[0]
                offs = struct.unpack_from("<%dH" % vc, d, o + off + fe + 4 + nb)
                prev = off + fe + 4 + nb + 2 * vc
                for x in offs:
                    e = off + (x & 0x7FFF)
                    if e < prev or e > _PAGE:
                        vals = []
                        break
                    vals.append(bytes(d[o + prev:o + e]))
                    prev = e
            yield fx, vals
        except (struct.error, IndexError):
            continue


def table_keys(data) -> dict[str, tuple[int, int]] | None:
    """{TABLO ADI (büyük harf): (m_objId, m_indexId)} sadece kullanıcı tabloları (indexId 256). Zincir çözülemezse None."""
    n_pages = len(data) // _PAGE
    user_keys: set[tuple[int, int]] = set()
    au: dict[int, int] = {}
    rs: dict[int, int] = {}
    nm: dict[int, str] = {}
    for pg in range(n_pages):
        h = _page_header(data, pg)
        if h is None:
            continue
        obj, idx = h
        if idx == _USER_IDX:
            user_keys.add(h)
            continue
        if idx not in (0, 1) or obj not in (_SYSALLOC, _SYSROWSETS, _SYSSCHOBJS):
            continue
        for fx, vals in _page_rows(data, pg):
            if obj == _SYSALLOC and len(fx) >= 17 and fx[8] == 1:
                au.setdefault(struct.unpack_from("<Q", fx, 0)[0], struct.unpack_from("<Q", fx, 9)[0])
            elif obj == _SYSROWSETS and len(fx) >= 13:
                rs.setdefault(struct.unpack_from("<Q", fx, 0)[0], struct.unpack_from("<i", fx, 9)[0])
            elif obj == _SYSSCHOBJS and vals and len(fx) >= 4:
                try:
                    name = vals[0].decode("utf-16-le")
                except UnicodeDecodeError:
                    continue
                if name and name.isprintable():
                    nm.setdefault(struct.unpack_from("<i", fx, 0)[0], name)
    if not (au and rs and nm):
        return None
    out: dict[str, tuple[int, int]] = {}
    for obj, idx in user_keys:
        owner = au.get((idx << 48) | ((obj & 0xFFFFFFFF) << 16))
        oid = rs.get(owner) if owner is not None else None
        name = nm.get(oid) if oid is not None else None
        if name:
            out.setdefault(name.upper(), (obj, idx))
    return out or None


def _table_pages(data, key: tuple[int, int]):
    for pg in range(len(data) // _PAGE):
        if _page_header(data, pg) == key:
            yield pg


def _dec(v: bytes) -> str:
    return v.decode("utf-16-le", "replace")


def read_alg(path_or_bytes) -> dict | None:
    """<os>Alg.mdf -> {"languages": {KOD: {"rows": n, "filled": m}}, "as_prefixes": {AS: n}}; doğrulanamazsa None.

    rows = tablo satırı (birincil kayıt), filled = metin sütunu (3. sütun) dolu satır, as_prefixes = en çok satırlı
    dil tablosunda origin `AS<..>/@` önekine göre satır sayısı."""
    data = _load(path_or_bytes)
    keys = table_keys(data)
    if not keys:
        return None
    langs = {m.group(1): k for name, k in keys.items() if (m := _LANG_TABLE.match(name))}
    if not langs:
        return None
    languages: dict[str, dict] = {}
    prefixes: Counter = Counter()
    best = (-1, -1)
    for code, key in sorted(langs.items()):
        rows = filled = 0
        pre: Counter = Counter()
        for pg in _table_pages(data, key):
            for _fx, vals in _page_rows(data, pg):
                rows += 1
                if len(vals) > 2 and _dec(vals[2]).strip():
                    filled += 1
                if vals:
                    m = _AS_ORIGIN.match(_dec(vals[0]))
                    if m:
                        pre[m.group(1)] += 1
        languages[code] = {"rows": rows, "filled": filled}
        if (filled, rows) > best:       # AS dağılımı: en çok dolu metinli (genelde ENU) tablodan
            best, prefixes = (filled, rows), pre
    return {"languages": languages, "as_prefixes": dict(sorted(prefixes.items()))}


def read_tlg(path_or_bytes) -> dict | None:
    """<os>Tlg.mdf -> {"archive_tags": n} (tablo 'Archive' satırı); doğrulanamazsa None."""
    data = _load(path_or_bytes)
    keys = table_keys(data)
    if not keys or _ARCHIVE_TABLE not in keys:
        return None
    n = sum(1 for pg in _table_pages(data, keys[_ARCHIVE_TABLE]) for _ in _page_rows(data, pg, want_vals=False))
    return {"archive_tags": n}


def _load(x):
    if isinstance(x, (bytes, bytearray, memoryview)):
        return x
    from pathlib import Path
    return Path(x).read_bytes()
