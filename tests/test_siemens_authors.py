"""Gerçek projelerde custom sanılan Siemens library author'ları (kullanıcı geri bildirimi, 2026-12-09)."""
from types import SimpleNamespace as N

import pytest

from pcs7_analyzer.parsers import subblk as sb


@pytest.mark.parametrize("author, lib", [
    ("TECHN71", "PCS 7 Library V7.1"), ("BASIS71", "PCS 7 Library V7.1"), ("CHN71", "PCS 7 Library V7.1"),
    ("RED_IO52", "Redundant IO library"), ("BASIS60", "PCS 7 Library V6.x"), ("TECHN60", "PCS 7 Library V6.x"),
    ("DRVPCS7", "Drive ES PCS 7 library"), ("SEA", "Siemens library (SEA)"), ("sea", "Siemens library (SEA)"),
])
def test_siemens_author_libraries(author, lib):
    assert sb.classify_author(author) == lib
    assert sb.is_siemens_author(author)


@pytest.mark.parametrize("author", ["RED_IO52", "BASIS60", "TECHN60", "DRVPCS7", "ES_SFC", "SEA"])
def test_siemens_protected_blocks_not_listed(author):
    h = N(kind="FB", number=500, family="", name="X", version="1.0", author=author, lang="00004")
    assert sb.block_category(h, True) is None          # şifreli olsa da 'Bloklar' listesinde yok
