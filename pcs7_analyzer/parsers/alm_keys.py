"""ALM (Automation License Manager) 'License keys' export'u (CSV) okuyucusu.

Biçim (örnek export'tan, yalnız yapı): UTF-8 (BOM'lu olabilir; UTF-16 da desteklenir), ayraç ';', her hücre çift
tırnaklı. Başlık: Status; Family; Product; Version; Number of license keys; License key; License number; Standard
license type; License type; Validity; Article No.

GİZLİLİK: 'License key' ve 'License number' sütunları (lisans anahtarı / seri) HİÇ okunmaz / saklanmaz; çıktıya yalnız
başlık adları ve alan sınıfları yazılır (`FIELD_CLASSES`). Bu export mevcut lisansların KESİN kaynağıdır.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path

from .installed_sw import decode

NAME_RE = re.compile(r"licen[sc]e.*key|alm.*key|lizenz", re.I)

# başlık alanı -> sınıf (raporda yalnız bu yazılır, değer yazılmaz)
FIELD_CLASSES = {
    "status": "durum", "family": "ürün ailesi", "product": "ürün", "version": "sürüm",
    "number of license keys": "adet", "license key": "GİZLİ (okunmaz)", "license number": "GİZLİ (okunmaz)",
    "standard license type": "tip", "license type": "tip", "validity": "geçerlilik", "article no.": "sipariş no",
}
SECRET_FIELDS = ("license key", "license number")


@dataclass(frozen=True)
class LicenseKey:
    product: str
    qty: int = 1                 # 'Number of license keys'
    version: str = ""            # V10.0 ('-' -> '')
    type: str = ""               # License type (Unlimited / Countable objects / Trial ...)
    status: str = ""
    family: str = ""
    validity: str = ""
    key: str = ""                # licenses.py kalem anahtarı ('' = eşlenmedi / sayılmaz)
    po: int | None = None        # sayılabilir nesne (AS RT PO (10000) -> 10000)
    counted: bool = True         # False: trial / bozuk / süresi dolmuş (sayılmadı)
    reason: str = ""             # sayılmama / eşlenmeme nedeni

    @property
    def amount(self) -> int:
        """Eşleşen kalemin toplanacak miktarı: PO'lu ürünlerde PO x adet, diğerlerinde adet."""
        return (self.po or 0) * self.qty if self.po else self.qty


class AlmKeys(list):
    """list[LicenseKey] + üst veri."""

    def __init__(self, *a):
        super().__init__(*a)
        self.header: list[str] = []
        self.unknown: list[str] = []          # eşlenemeyen ürün adları (benzersiz)
        self.warnings: list[str] = []
        self.source_file = ""
        self.encoding = ""
        self.bad_rows = 0

    def field_classes(self) -> list[tuple[str, str]]:
        return [(h, FIELD_CLASSES.get(h.strip().lower(), "tanınmayan")) for h in self.header]

    def to_summary(self) -> dict:
        return {"source_file": self.source_file, "encoding": self.encoding, "fields": self.field_classes(),
                "rows": len(self), "mapped": sum(1 for k in self if k.key), "unmapped": len(self.unknown),
                "bad_rows": self.bad_rows}


# (ürün adı regex, lisans anahtarı, PO adı içinde mi). Anahtar '' = bilinen ama ayrı kalem değil (uyarı vermez).
_RULES: list[tuple[str, str]] = [
    (r"\bas rt po\b", "as_rt_po"),
    (r"\b(os|wincc) rt po\b|\bwincc rt po\b", "os_po"),
    (r"^pdm\s*\(\d+\)", "pdm_tags"),
    (r"archive.*\(\d+\)|\barchive tag", "archive_tags"),
    (r"^as engineering\b|^advancedes\b", "es"),
    (r"^os engineering\b", ""),                          # ES lisansının parçası (çift sayılmaz)
    (r"^os server\b", "os_server"),
    (r"^os client\b", "os_client"),
    (r"^os single( station)?\b", "os_single"),
    (r"^openpcs 7", "openpcs"),
    (r"webnavigator|^web server|^web client|\bweb option", "web"),
    (r"process historian|information server|^ph\b|^is\b", "ph_is"),
    (r"batch.*server", "batch_server"),
    (r"batch.*client", "batch_client"),
    (r"route control center", "route_control_center"),
    (r"^route control", "route_control"),
    (r"logic matrix", "logic_matrix"),
    (r"^simatic logon", "logon"),
    (r"^maintenance station runtime", "maintenance"),
    # Bilinen ama upgrade kademe tablosunda ayrı paketi olmayan ürün lisansları (key '' = listelenir, kalem toplamına girmez)
    (r"^(simatic )?step ?7\b|^s7[- ]|^cfc\b|^sfc\b|safety matrix|version cross manager|^pid-?tuner|^iea\b|^open os\b"
     r"|^wincc advanced process|^wincc ", ""),
]
_NOT_COUNTED_STATUS = re.compile(r"corrupt|expired|invalid", re.I)
_NOT_COUNTED_TYPE = re.compile(r"trial|test", re.I)


def map_product(product: str) -> str | None:
    """Ürün adı -> kalem anahtarı; '' bilinen-ayrı-kalem-değil; None eşlenemedi."""
    p = re.sub(r"\s+", " ", product.strip().lower())
    for rx, key in _RULES:
        if re.search(rx, p):
            return key
    return None


def _po(product: str, validity: str) -> int | None:
    m = re.search(r"\((\d{2,7})\)", product)
    if m:
        return int(m.group(1))
    m = re.match(r"\s*(\d{2,7})\b", validity or "")
    return int(m.group(1)) if m and "(" in product else None


def _qty(v: str) -> int:
    s = re.sub(r"\D", "", v or "")
    return int(s) if s else 1


def _version(v: str) -> str:
    v = (v or "").strip()
    return f"V{v}" if re.fullmatch(r"\d+(\.\d+)?", v) else ""


def looks_like(head: bytes) -> bool:
    if not head:
        return False
    first = decode(head)[0].lstrip().split("\n", 1)[0].lower()
    return "license key" in first and "product" in first and ("status" in first or "family" in first)


def is_name(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    return name.endswith((".csv", ".txt")) and bool(NAME_RE.search(name))


def parse(src, source_file: str = "") -> AlmKeys:
    if isinstance(src, (bytes, bytearray)):
        data = bytes(src)
    else:
        p = Path(src)
        source_file = source_file or p.name
        data = p.read_bytes()
    out = AlmKeys()
    out.source_file = source_file
    text, out.encoding = decode(data)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        out.warnings.append("ALM license keys dosyası boş.")
        return out
    first = next((ln for ln in text.split("\n") if ln.strip()), "")
    delim = max(";,\t", key=first.count)
    rows = csv.reader(io.StringIO(text), delimiter=delim)
    cols: dict[str, int] | None = None
    unknown: dict[str, int] = {}
    for row in rows:
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        low = [c.lower() for c in cells]
        if cols is None:
            if "product" in low:
                cols = {c: i for i, c in enumerate(low)}
                out.header = cells
                continue
            out.bad_rows += 1
            continue

        def cell(k: str) -> str:
            i = cols.get(k)
            return cells[i] if i is not None and i < len(cells) else ""
        product = cell("product")
        if not product:
            out.bad_rows += 1
            continue
        status, ltype = cell("status"), cell("license type")
        key = map_product(product)
        counted, reason = True, ""
        if _NOT_COUNTED_STATUS.search(status):
            counted, reason = False, f"durum: {status}"
        elif _NOT_COUNTED_TYPE.search(ltype) or re.search(r"trial|test", product, re.I):
            counted, reason = False, "trial / test lisansı"
        if key is None and not counted:
            key = ""
        if key is None:
            unknown[product] = unknown.get(product, 0) + 1
            key, reason = "", reason or "eşlenemedi"
        elif key == "":
            reason = reason or "ayrı kalem değil"
        po = _po(product, cell("validity")) if key in ("as_rt_po", "os_po", "pdm_tags", "archive_tags") else None
        out.append(LicenseKey(product=product, qty=_qty(cell("number of license keys")), version=_version(cell("version")),
                              type=ltype, status=status, family=cell("family"), validity=cell("validity"),
                              key=key if counted else "", po=po, counted=counted, reason=reason))
    if cols is None:
        out.warnings.append("ALM license keys: başlık satırı ('Product' sütunu) bulunamadı; biçim tanınmadı.")
    if out.bad_rows:
        out.warnings.append(f"ALM license keys: {out.bad_rows} satır okunamadı (atlandı).")
    out.unknown = sorted(unknown)
    if unknown:
        out.warnings.append(f"ALM license keys: {sum(unknown.values())} satır ({len(unknown)} ürün) lisans kalemine eşlenemedi; "
                            "listelenmedi, ham ürün adları 'unknown' alanında.")
    return out


def to_existing(keys: list[LicenseKey]) -> dict:
    """{kalem anahtarı: licenses.ExistingLicense}: sayılan satırlar toplanır (PO x adet / adet); sürüm = en yüksek."""
    from ..licenses import ExistingLicense
    tot: dict[str, int] = {}
    ver: dict[str, str] = {}
    for k in keys:
        if not k.key or not k.counted:
            continue
        tot[k.key] = tot.get(k.key, 0) + k.amount
        if k.version and (not ver.get(k.key) or _vkey(k.version) > _vkey(ver[k.key])):
            ver[k.key] = k.version
    return {key: ExistingLicense(key, n, ver.get(key, ""), str(n)) for key, n in tot.items()}


def other_rows(keys: list[LicenseKey]) -> list[list]:
    """Kademe tablosunda ayrı kalemi olmayan veya sayılmayan ALM satırları: [ürün, adet, sürüm, durum notu].
    Anahtar / seri yok; yalnız ürün, sürüm, adet, geçerlilik. Aynı ürün + sürüm birleştirilir (adet toplanır)."""
    acc: dict[tuple[str, str, str], int] = {}
    for k in keys:
        if k.key:
            continue
        if k.counted and k.reason == "eşlenemedi":
            note = "Ürün tanınmadı (lisans kalemine eşlenmedi)"
        elif k.counted:
            note = "Kurulu lisans (kademe tablosunda ayrı paket yok)"
        elif k.status and _NOT_COUNTED_STATUS.search(k.status):
            note = f"Sayılmadı: lisans durumu '{k.status}'"
        else:
            note = "Sayılmadı: test / trial lisansı"
        key = (k.product, k.version, note)
        acc[key] = acc.get(key, 0) + k.qty
    return [[p, q, v or "-", n] for (p, v, n), q in acc.items()]


def _vkey(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v))
