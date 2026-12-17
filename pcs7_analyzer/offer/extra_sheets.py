"""Kullanıcının şablona eklediği isteğe bağlı sayfalar: 'SIDSI' ve 'Lisans'.

İlke: sayfa şablonda VARSA doldurulur, yoksa hiçbir şey yapılmaz (yeni sayfa eklenmez). Başlık bulunamazsa yazılmaz (uyarı).
Formüllü ya da dolu hücreye yazılmaz. Fiyat sayfaları (`pricing.FORBIDDEN_SHEETS`), 'Teklif' ve 'Sipariş' sayfalarına asla
dokunulmaz. Ad eşleşmesi TAM ad: 'Lisans' sayfası 'Lisanslar' ile karışmaz.

Arayüz (pricing.py bağlantısı ayrı pakette): `collect(an, draft, isterler) -> ExtraData`, `fill(book, data, res) -> None`.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SIDSI_ITEM = "SIDSI Backup & Restore"
KEEP_TEXT = "mevcut korunur"
_NEVER = {"teklif", "sipariş", "siparis"}          # fiyat / sipariş sayfaları (FORBIDDEN_SHEETS'e ek savunma)
_MAX_SPAN = 200                                     # başlıktan sonra aranan en fazla satır


@dataclass
class ExtraData:
    sidsi: list[tuple[str, int | None]] = field(default_factory=list)          # (ürün açıklaması, adet)
    licenses: list[tuple[str, str, str]] = field(default_factory=list)         # (kalem, mevcut, hedef)
    notes: list[str] = field(default_factory=list)                             # teyit maddeleri / notlar

    @property
    def empty(self) -> bool:
        return not self.sidsi and not self.licenses


def collect(an, draft, isterler) -> ExtraData:
    """Yalnız var olan alanlar kullanılır; ister boşsa SIDSI üretilmez, hedef 'mevcut korunur' olur."""
    data = ExtraData()
    ist = isterler if isterler is not None else getattr(an, "isterler", None)
    if ist is not None and getattr(ist, "yes", None) and ist.yes("sidsi_yedekleme"):
        data.sidsi.append((SIDSI_ITEM, None))
        data.notes.append("SIDSI Backup & Restore: MLFB ve adet ekip tarafından belirlenecek.")
    try:
        from .. import isterler as _ist
        cur = _ist.existing_counts(an)
        tgt = ist.target_counts() if ist is not None and hasattr(ist, "target_counts") else {}
    except Exception:                              # okuyucu hatası bölümü düşürmez: lisans satırı üretilmez
        cur, tgt = {}, {}
    from ..isterler import TARGET_LABELS
    for key, label in TARGET_LABELS.items():
        have, want = cur.get(key), tgt.get(key)
        if have is None and want is None:
            continue
        if have in (0, None) and want is None:
            continue
        data.licenses.append((label, "belirlenmedi" if have is None else str(have),
                              str(want) if want is not None else KEEP_TEXT))
    return data


# ---------------------------------------------------------------------------
def _exact(book, name: str) -> dict | None:
    from ..pricing import FORBIDDEN_SHEETS, _norm
    for s in book.sheets:
        n = _norm(s["name"])
        if n in FORBIDDEN_SHEETS or n in _NEVER or s["hidden"]:
            continue
        if n == name:
            return s
    return None


def _value(v: str):
    v = str(v)
    return int(v) if v.isdigit() else v


def _write_rows(sh, hdr: int, cols: dict[str, str], key: str, rows: list[dict], label: str, res) -> int:
    """rows: [{sütun anahtarı: değer}]; ilk sütun (key) boş ve satırın yazılacak hücreleri boş / formülsüz satıra yazar."""
    done, n = 0, hdr + 1
    for row in rows:
        while n <= hdr + _MAX_SPAN and not all(sh.is_empty(cols[k], n) and not sh.has_formula(sh.cell(cols[k], n))
                                               for k in row if k in cols):
            n += 1
        if n > hdr + _MAX_SPAN:
            res.warnings.append(f"'{label}' sayfasında yazılacak boş satır kalmadı; kalan maddeler yazılmadı.")
            break
        for k, v in row.items():
            if k in cols and v is not None:
                sh.put(cols[k], n, v)
        done += 1
        n += 1
    return done


def fill(book, data: ExtraData, res) -> None:
    from ..pricing import _header
    if data is None or data.empty:
        return
    # ---- SIDSI
    if data.sidsi:
        ent = _exact(book, "sidsi")
        if ent is not None:
            sh = book.sheet(ent)
            h = _header(sh, {"desc": ("ürün açıklaması", "urun aciklamasi", "açıklama"), "qty": ("adet",)})
            if h is None:
                res.warnings.append("SIDSI sayfasında 'Ürün Açıklaması' / 'Adet' başlığı bulunamadı: sayfa yazılmadı.")
            else:
                hdr, cols = h
                present = {sh.text(c).strip() for r in sh.rows if r.n > hdr for c in r.cells if c.col == cols["desc"]}
                rows = [{"desc": d, "qty": q} for d, q in data.sidsi if d not in present]
                k = _write_rows(sh, hdr, cols, "desc", rows, "SIDSI", res)
                if k:
                    res.written["sidsi"] = k
    # ---- Lisans
    if data.licenses:
        ent = _exact(book, "lisans")
        if ent is not None:
            sh = book.sheet(ent)
            h = _header(sh, {"kalem": ("kalem", "ürün", "urun"), "mevcut": ("mevcut",), "hedef": ("hedef",)})
            if h is None:
                res.warnings.append("Lisans sayfasında 'Kalem / Ürün' ve 'Mevcut' başlığı bulunamadı: sayfa yazılmadı.")
            else:
                hdr, cols = h
                if "hedef" not in cols:
                    res.warnings.append("Lisans sayfasında 'Hedef' başlığı yok: hedef bilgisi yazılmadı.")
                present = {sh.text(c).strip() for r in sh.rows if r.n > hdr for c in r.cells if c.col == cols["kalem"]}
                rows = [{"kalem": a, "mevcut": _value(b), "hedef": _value(c)} for a, b, c in data.licenses
                        if a not in present]
                k = _write_rows(sh, hdr, cols, "kalem", rows, "Lisans", res)
                if k:
                    res.written["lisans"] = k
