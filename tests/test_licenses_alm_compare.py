"""Lisans: ALM çekirdek lisans sürümünden upgrade başlangıcı (proje yolundan bağımsız). Yalnız sentetik değerler."""
from types import SimpleNamespace

from pcs7_analyzer import licenses
from pcs7_analyzer.licenses import ExistingLicense


def _an(**alm):
    return SimpleNamespace(manual=SimpleNamespace(alm_existing={k: ExistingLicense(k, 1, v, "1") for k, v in alm.items()}))


def test_licensed_family_is_lowest_core_license():
    assert licenses.licensed_family(_an(es="V10.0", os_server="V8.2")) == "V8.2"
    assert licenses.licensed_family(_an(os_server="V10.0", os_client="V10.0")) == "V10.0"


def test_licensed_family_ignores_non_core_and_missing():
    assert licenses.licensed_family(_an(openpcs="V7.1")) is None
    assert licenses.licensed_family(SimpleNamespace(manual=SimpleNamespace(alm_existing=None))) is None
    assert licenses.licensed_family(_an(es="")) is None


def test_licensed_family_drives_chain():
    fam = licenses.licensed_family(_an(os_server="V8.2"))
    assert licenses.chain_text(fam) == "V8.x → V9.1 → V10.0"
