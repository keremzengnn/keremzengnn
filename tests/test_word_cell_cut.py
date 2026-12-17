"""Word hücresi kesme: kesim açık parantez içine düşmez, sonuç '(' ',' ';' ':' ile bitmez, kapanmamış parantez kalmaz."""
from types import SimpleNamespace as NS

import pytest

from pcs7_analyzer import report
from pcs7_analyzer.qa import qa_word_cell_cut

LONG = ("Yönetici yetkili kullanıcılar tespit edildi (OS1(1): 1 kullanıcı, 1 grup, 40 yetki; OS2(1): 1 kullanıcı, "
        "1 grup, 40 yetki; OS3(1): 2 kullanıcı, 3 grup, 12 yetki; OS4(1): 1 kullanıcı, 1 grup, 5 yetki)")


def _clean(t: str) -> bool:
    body = t.replace("…", "").rstrip()
    return (t.count("(") == t.count(")") and t.count("[") == t.count("]")
            and not body.endswith(("(", ",", ";", ":")))


@pytest.mark.parametrize("limit", range(6, 30))
def test_first_sentence_never_cuts_inside_paren(limit):
    out = report._first_sentence(LONG, limit)
    assert _clean(out), out


@pytest.mark.parametrize("n", range(5, 26))
def test_wcap_never_cuts_inside_paren(n):
    out = report._wcap(LONG, n)
    assert _clean(out), out


def test_short_text_unchanged():
    s = "Kısa metin (parantezli) değişmez."
    assert report._first_sentence(s, 30) == s
    assert report._wcap(s) == s


def test_boundary_before_open_paren():
    out = report._first_sentence("Aşağıdaki kullanıcılar listelendi (OS1(1): 1 kullanıcı, 1 grup, 40 yetki; OS2(1): 2 kullanıcı)", 9)
    assert out == "Aşağıdaki kullanıcılar listelendi …"


def test_qa_rule_accepts_cut_result():
    cut = report._first_sentence(LONG, 14)
    cells = [["Konu", "Etki", "Açıklama", "Aksiyon (sorumlu)"], ["OS", "Orta", cut, "Ekip [F-001]"]]
    q = NS(docx={"tables": [{"index": 6, "cells": cells}]})
    assert list(qa_word_cell_cut(q)) == []


def test_qa_rule_still_flags_open_paren():
    cells = [["Konu", "Etki", "Açıklama", "Aksiyon (sorumlu)"], ["OS", "Orta", "x (OS1(1): 1 kullanıcı; OS …", "Ekip [F-001]"]]
    q = NS(docx={"tables": [{"index": 6, "cells": cells}]})
    assert any(i.check == "WORD_CELL_CUT" for i in qa_word_cell_cut(q))
