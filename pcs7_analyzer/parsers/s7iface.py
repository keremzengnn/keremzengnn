"""
FB plaintext interface metni (SUBBLK.DBF SUBBLKTYP 00004, MC5CODE memo = 'VAR_INPUT ... END_VAR' metni) çözümleyicisi.

İki iş:
  1. Multi-instance çağrıları: VAR (STAT) bölümündeki `ad : FB n;` / `ad : SFB n;` satırları (FB başka bir FB'yi kendi instance
     DB'sinin içinde çağırır; ayrı instance DB'si yoktur). Kaynak: gerçek PCS 7 projesi (FB850 içinde FB675 vb.).
  2. VAR_INPUT'un baştaki SKALER parametrelerinin instance DB içindeki yerleşimi (S7 hizalama kuralı):
       BOOL bit (ardışık BOOL'lar aynı byte'ı paylaşır; BOOL koşusu bitince sonraki byte'a geçilir),
       BYTE / CHAR 1 byte (hizalama yok), WORD / INT / DATE / S5TIME / TIMER / COUNTER / BLOCK_* 2 byte (çift adres),
       DWORD / DINT / REAL / TIME / TOD 4 byte (çift adres).
     STRUCT / ARRAY / STRING / ANY / bilinmeyen tipte durulur (sonrası okunmaz). Yerleşim gerçek projede ID / R_ID değerleriyle
     doğrulandı (SEND_R, S7_3_SND, S7H4_SND); başka tipte block'ta hizalama farkı olabilir -> parametre değeri ÇIKARIM.
Saf fonksiyonlar, dosya okumaz (stdlib only).
"""
from __future__ import annotations

import re
import struct
from dataclasses import dataclass

_ATTR = re.compile(r"\{[^{}]*\}")
_LINE_COMMENT = re.compile(r"//[^\n]*")
_BLOCK_COMMENT = re.compile(r"\(\*.*?\*\)", re.S)
_SECTION = re.compile(r"\b(VAR_INPUT|VAR_OUTPUT|VAR_IN_OUT|VAR_TEMP|VAR)\b(.*?)\bEND_VAR\b", re.S | re.I)
_MULTI = re.compile(r"^\s*([A-Za-z_#][\w#]*(?:\s*,\s*[A-Za-z_#][\w#]*)*)\s*:\s*(S?FB)\s*(\d+)\s*(?::=.*)?$",
                    re.S | re.I)
_DECL = re.compile(r"^\s*([A-Za-z_#][\w#]*(?:\s*,\s*[A-Za-z_#][\w#]*)*)\s*:\s*(.+?)\s*$", re.S)

# tip -> (boyut byte, işaretli?, struct kodu); BOOL ayrıca ele alınır
_SCALARS = {
    "BYTE": (1, False, ">B"), "CHAR": (1, False, ">B"),
    "WORD": (2, False, ">H"), "INT": (2, True, ">h"), "DATE": (2, False, ">H"), "S5TIME": (2, False, ">H"),
    "TIMER": (2, False, ">H"), "COUNTER": (2, False, ">H"),
    "BLOCK_FB": (2, False, ">H"), "BLOCK_FC": (2, False, ">H"), "BLOCK_DB": (2, False, ">H"), "BLOCK_SDB": (2, False, ">H"),
    "DWORD": (4, False, ">I"), "DINT": (4, True, ">i"), "REAL": (4, True, ">f"), "TIME": (4, True, ">i"),
    "TIME_OF_DAY": (4, False, ">I"), "TOD": (4, False, ">I"),
}


@dataclass(frozen=True)
class IfaceParam:
    name: str
    type: str          # BOOL / WORD / DWORD / ...
    offset: int        # instance DB içindeki byte ofseti
    bit: int | None = None   # BOOL için bit (0-7)

    @property
    def size(self) -> int:
        return 0 if self.type == "BOOL" else _SCALARS[self.type][0]


def clean(text: str) -> str:
    """Yorum ve {attribute} bloklarını (içlerinde ':=' / ';' olabilir) çıkarır."""
    t = _BLOCK_COMMENT.sub(" ", text or "")
    t = _LINE_COMMENT.sub("", t)
    prev = None
    while prev != t:                      # iç içe olmayan ama ardışık attribute blokları
        prev = t
        t = _ATTR.sub(" ", t)
    return t


def sections(text: str) -> list[tuple[str, str]]:
    """[(bölüm adı büyük harf, gövde)] — metindeki sırayla."""
    return [(m.group(1).upper(), m.group(2)) for m in _SECTION.finditer(clean(text))]


def multi_instances(text: str) -> list[tuple[str, int]]:
    """VAR (STAT) bölümündeki multi-instance çağrıları: [('FB'|'SFB', numara)] — her deklarasyon (ad) bir kayıt.
    Bölüm işareti hiç yoksa (bozuk / kısa metin) tüm metin taranır."""
    secs = [body for name, body in sections(text) if name == "VAR"]
    bodies = secs or ([clean(text)] if not sections(text) else [])
    out: list[tuple[str, int]] = []
    for body in bodies:
        for piece in body.split(";"):
            m = _MULTI.match(piece)
            if m:
                kind = m.group(2).upper()
                n = len([x for x in m.group(1).split(",") if x.strip()])
                out.extend([(kind, int(m.group(3)))] * n)
    return out


def _type_of(raw: str) -> str:
    t = raw.split(":=", 1)[0].strip().upper()
    return re.sub(r"\s+", " ", t)


def input_layout(text: str, section: str = "VAR_INPUT") -> list[IfaceParam]:
    """Bölümün baştaki skaler parametreleri ve instance DB ofsetleri. STRUCT / ARRAY / bilinmeyen tipte durur."""
    body = next((b for n, b in sections(text) if n == section), None)
    if body is None:
        return []
    out: list[IfaceParam] = []
    byte, bit = 0, 0            # bit > 0: son byte'ta kullanılan bit sayısı (açık BOOL koşusu)
    for piece in body.split(";"):
        if not piece.strip():
            continue
        m = _DECL.match(piece)
        if not m:
            break
        names = [x.strip() for x in m.group(1).split(",") if x.strip()]
        typ = _type_of(m.group(2))
        if typ == "BOOL":
            for nm in names:
                out.append(IfaceParam(nm, "BOOL", byte, bit))
                bit += 1
                if bit == 8:
                    byte, bit = byte + 1, 0
            continue
        if typ not in _SCALARS:
            break
        size = _SCALARS[typ][0]
        for nm in names:
            if bit:
                byte, bit = byte + 1, 0
            if size > 1 and byte % 2:
                byte += 1
            out.append(IfaceParam(nm, typ, byte))
            byte += size
    return out


def decode(layout: list[IfaceParam], data: bytes) -> dict:
    """{param adı: değer}; veri ofseti aşılırsa parametre atlanır. BOOL -> bool, REAL -> float, diğerleri int."""
    vals: dict = {}
    for p in layout:
        if p.type == "BOOL":
            if p.offset < len(data):
                vals[p.name] = bool(data[p.offset] >> p.bit & 1)
            continue
        size, _signed, fmt = _SCALARS[p.type]
        if p.offset + size <= len(data):
            vals[p.name] = struct.unpack(fmt, data[p.offset:p.offset + size])[0]
    return vals


_ID_NAME = re.compile(r"^ID_?(\d*)$", re.I)
_RID_NAME = re.compile(r"^R_?ID_?(\d*)$", re.I)


def id_pairs(layout: list[IfaceParam]) -> list[tuple[str, str | None]]:
    """[(ID parametresi, R_ID parametresi | None)] — ID WORD, R_ID DWORD; son ek rakamı eşleştirir (ID_0 / R_ID0).
    ID veya R_ID adında bilinen biçim dışı parametre yok sayılır. Boş = ID parametresi yok."""
    ids = {}
    rids = {}
    for p in layout:
        if p.type == "WORD" and (m := _ID_NAME.match(p.name)):
            ids.setdefault(m.group(1), p.name)
        elif p.type == "DWORD" and (m := _RID_NAME.match(p.name)):
            rids.setdefault(m.group(1), p.name)
    return [(nm, rids.get(suf)) for suf, nm in sorted(ids.items(), key=lambda kv: (kv[0] == "", kv[0]))]


def is_comm_interface(layout: list[IfaceParam]) -> bool:
    """Bağlantı ID + R_ID'si olan (SEND_R / REC_R / S7_3_SND tipi) interface mi? ID tek başına yetmez (R_ID şart)."""
    return any(r for _i, r in id_pairs(layout))
