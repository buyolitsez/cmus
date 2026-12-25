#!/usr/bin/env python3
"""repaired() in contrib/cmus_b2.py undoes each kind of broken Cyrillic and leaves real accented names alone."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "contrib"))
from cmus_b2 import repaired  # noqa: E402


def misread(data, codec):
    """bytes read as codec, those it does not define kept as they are"""
    return "".join(bytes([b]).decode(codec, "ignore") or chr(b) for b in data)


for text in ("Июнь", "Чёрный человек – ещё раз", "Не буду спорить (Acapella Version)", "babangida - вам"):
    for real, wrong in (("cp1251", "latin1"), ("cp1251", "cp1252"), ("utf-8", "cp1251"), ("utf-8", "cp1252"), ("utf-8", "latin1")):
        assert repaired(misread(text.encode(real), wrong)) == text, (text, real, wrong)
for text in ("Группа крови", "Café del Mar", "Sigur Rós – Ágætis byrjun", "Ø", "À la carte", "Mötley Crüe", "宮村優子", "Vol. ²", ""):
    assert repaired(text) is None, text
assert repaired("ß") is None and repaired("ß", short=True) == "Я"
