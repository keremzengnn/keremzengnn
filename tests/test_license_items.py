"""data/license_items_V10.0.csv (Katalog ST PCS 7 2024'ten türetilmiş ürün tablosu): şema, MLFB biçimi, fiyat yok, teslim sözlüğü."""
import csv
import re
from pathlib import Path

from pcs7_analyzer import licenses, pricing

DATA = Path(__file__).resolve().parent.parent / "pcs7_analyzer" / "data" / "license_items_V10.0.csv"
COLS = ["urun", "kategori", "tip", "from_version", "to_version", "teslim", "mlfb", "katalog_sayfa", "kaynak", "anahtar"]
KATEGORI = {"Engineering", "OS Single", "OS Server", "OS Client", "OS Server Redundancy", "AS RT PO", "OS RT PO", "SFC Visualization",
            "OpenPCS 7", "PDM", "F Systems", "Industry Library", "Logic Matrix", "Safety Matrix", "Web Navigator / Web server",
            "Process Historian / Information Server", "Archive", "Maintenance Station", "REDCONNECT / HARDNET", "diğer"}
MLFB = re.compile(r"^\d[A-Z]{2}\d{4}-\d[A-Z0-9]{2}\d{2}(-\d[A-Z0-9]{3})?$")


def _rows():
    with DATA.open(encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == COLS
        return list(rd)


def test_schema_and_no_price_column():
    rows = _rows()
    assert len(rows) > 150
    assert not any(re.search(r"price|fiyat|list|cost|maliyet", c, re.I) for c in COLS)
    for r in rows:
        assert r["mlfb"] and MLFB.match(r["mlfb"]), r
        assert r["urun"] and r["kaynak"]
        assert r["kategori"] in KATEGORI, r
        assert r["tip"] in {"tam", "upgrade", "runtime PO", "paket"}, r
        assert r["teslim"] in {"online", "goods", "ASIA", "SN ASIA"}, r
        assert not re.fullmatch(r"[\d.,]+", r["kaynak"])             # sayı (fiyat) sızmaz


def test_catalog_page_and_source_consistent():
    for r in _rows():
        if r["katalog_sayfa"]:
            assert re.fullmatch(r"\d{1,2}/\d{1,3}", r["katalog_sayfa"]), r
            assert r["kaynak"] == f"Katalog ST PCS 7 (2024), s. {r['katalog_sayfa']}", r
        else:                                                         # katalogda bulunamayan örnek / eski paket: açıkça işaretli
            assert "katalog" in r["kaynak"].lower() and ("bulunamadı" in r["kaynak"] or "yok" in r["kaynak"]), r


def test_unique_mlfb_and_keys():
    rows = _rows()
    m = [r["mlfb"] for r in rows]
    assert len(m) == len(set(m))
    keyed = {(r["anahtar"], r["teslim"]) for r in rows if r["anahtar"]}
    assert len(keyed) == sum(1 for r in rows if r["anahtar"])


def test_required_full_licenses_present():
    srv = pricing.item("os_server", "online")
    assert srv["mlfb"] == "6ES7658-2BA78-0YH0" and srv["katalog_sayfa"] == "5/9"
    assert pricing.item("os_server", "goods")["mlfb"] == "6ES7658-2BA78-0YA0"
    for k in ("es_single", "as_os_engineering", "os_single", "os_client", "os_server_redundancy", "os_ss_redundancy"):
        assert pricing.item(k, "online")["mlfb"] and pricing.item(k, "goods")["mlfb"]
    assert pricing.item("yok_boyle_bir_anahtar") is None


def test_upgrade_csv_has_no_redundancy_package():
    assert not any("redundan" in r.package.lower() for r in licenses._rows())


def test_delivery_suffix_dictionary():
    for s in ("0YK5", "0YK0", "0YH0", "0YH5", "0YE0", "2YH0", "6CE0"):
        assert s in licenses.DELIVERY
    assert "online" in licenses.delivery_text("6ES7651-5AX78-0YK5").lower()
    assert licenses.delivery_text("6ES7651-5AA78-6CE0").startswith("SN ASIA")
    assert licenses.delivery_text("6ES7999-0AA00-0ZZ9") == "" and licenses.delivery_text("") == ""
    for s in {r["mlfb"][-4:] for r in _rows() if r["katalog_sayfa"] and re.search(r"-\d[A-Z0-9]{3}$", r["mlfb"])}:
        assert s in licenses.DELIVERY, s                              # tablodaki her sonek açıklanmış
