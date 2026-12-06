import pytest

from pcs7_analyzer import docrefs


@pytest.fixture
def synthetic():
    docrefs.use_data({"[1]": {"9": 60, "9.5": 70, "4.2": 10, "9.8": 90}, "[7]": {"7.3": 5}})
    yield
    docrefs.use_data(None)


def test_page_for_longest_match(synthetic):
    assert docrefs.page_for("[1]", "9.5") == 70
    assert docrefs.page_for("[1]", "9.5.3") == 70      # alt bölüm yok -> 9.5
    assert docrefs.page_for("1", "9.7.1") == 60        # -> 9
    assert docrefs.page_for("[1]", "12.1") is None
    assert docrefs.page_for("[3]", "5.2") is None


def test_with_page_patterns(synthetic):
    assert docrefs.with_page("[1, Bölüm 9.5.3]") == "[1, Bölüm 9.5.3, s. 70]"
    assert docrefs.with_page("[1] 9.5") == "[1] 9.5, s. 70"
    assert docrefs.with_page("[7] 7.3 ve devamı") == "[7] 7.3, s. 5 ve devamı"
    assert docrefs.with_page("[1, Bölüm 4.2, 9.8]") == "[1, Bölüm 4.2, s. 10; 9.8, s. 90]"


def test_with_page_unchanged_and_idempotent(synthetic):
    assert docrefs.with_page("[3] Basis Library Readme, 5.2") == "[3] Basis Library Readme, 5.2"
    assert docrefs.with_page("[1, Bölüm 12.1]") == "[1, Bölüm 12.1]"
    assert docrefs.with_page("[3, Bölüm 5.2]") == "[3, Bölüm 5.2]"
    once = docrefs.with_page("Kaynak [1, Bölüm 9.5.3] ve [1] 4.2.")
    assert once == "Kaynak [1, Bölüm 9.5.3, s. 70] ve [1] 4.2, s. 10."
    assert docrefs.with_page(once) == once


def test_real_data_known_sections():
    docrefs.use_data(None)
    # İçindekiler tablosundan elle teyit edildi
    assert docrefs.page_for("[1]", "9.5") == 75
    assert docrefs.page_for("[1]", "9.8") == 106
    assert docrefs.page_for("[7]", "7.3") == 54
    assert docrefs.with_page("[1, Bölüm 9.5]") == "[1, Bölüm 9.5, s. 75]"
