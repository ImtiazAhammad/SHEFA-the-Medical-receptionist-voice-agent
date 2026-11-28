"""Phone numbers as callers say them: digits, Bangla digits, digit words, "double seven".

The model must never be the one to turn speech into a number: it dropped and invented digits.
Parsing and validation are plain code, and the number is read back digit by digit.
"""

from __future__ import annotations

import re

from shefa.clinic.store import normalize_phone

_WORDS: dict[str, str] = {}
for _digit, _names in enumerate(
    [
        "zero oh o শূন্য শুন্য জিরো জো",
        "one এক ওয়ান টান",
        "two দুই দুই টু",
        "three তিন থ্রি থ্রী ত্রি",
        "four চার ফোর",
        "five পাঁচ পাচ ফাইভ",
        "six ছয় ছয় সিক্স সেক্ট",
        "seven সাত সেভেন",
        "eight আট এইট এট",
        "nine নয় নাইন",
    ]
):
    for _name in _names.split():
        _WORDS[_name] = str(_digit)

_REPEAT = {"double": 2, "ডাবল": 2, "triple": 3, "ট্রিপল": 3}
_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_MOBILE = re.compile(r"^01[3-9]\d{8}$")
_SPLIT = re.compile(r"[\s,.;:!?()\-]+")
_EN_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]
_BN_WORDS = ["শূন্য", "এক", "দুই", "তিন", "চার", "পাঁচ", "ছয়", "সাত", "আট", "নয়"]
# English digit words in Bangla script: how a Bangla speaker says "zero one seven".
_EN_IN_BN = ["জিরো", "ওয়ান", "টু", "থ্রি", "ফোর", "ফাইভ", "সিক্স", "সেভেন", "এইট", "নাইন"]
# The words that mark English digits, in either script ("টান", "সেক্ট": how the speech model
# hears "one" and "six" said in Bangla speech).
_EN_STYLE = frozenset(
    [*_EN_WORDS, "oh", "জিরো", "জো", "ওয়ান", "টান", "টু", "থ্রি", "থ্রী", "ত্রি", "ফোর", "ফাইভ"]
    + ["সিক্স", "সেক্ট", "সেভেন", "এইট", "এট", "নাইন"]
)


def parse_spoken_digits(text: str) -> str:
    """The digits in ``text`` in order; words used for digits count, anything else is ignored."""
    digits: list[str] = []
    repeat = 1
    for token in _SPLIT.split(str(text).translate(_BN_DIGITS).lower()):
        if not token:
            continue
        if token in _REPEAT:
            repeat = _REPEAT[token]
            continue
        token = token.lstrip("+")
        found = token if token.isdigit() else _WORDS.get(token)
        if found is None:
            repeat = 1
            continue
        digits.extend(found * repeat if repeat > 1 else found)
        repeat = 1
    return "".join(digits)


def is_bd_mobile(number: str) -> bool:
    """True for a Bangladeshi mobile number in any common form (+880, 880, 1xxx, 01xxx)."""
    return bool(_MOBILE.match(normalize_phone(number)))


def digit_style(text: str) -> str:
    """'en' when the caller said their digits mostly as English words ("জিরো ওয়ান সেভেন"),
    else 'bn' (Bangla words, or digits, which say nothing about how they were spoken)."""
    english = bangla = 0
    for token in _SPLIT.split(str(text).lower()):
        if token in _EN_STYLE:
            english += 1
        elif token in _WORDS:
            bangla += 1
    return "en" if english > bangla else "bn"


def speak_digits(number: str, language: str, *, style: str | None = None) -> str:
    """A number as digit words, grouped 5 + 6 with a pause: for reading a number back. `style`
    'en' reads English digit words, in Bangla script on a Bangla call, as the caller said them."""
    bangla_call = _EN_IN_BN if style == "en" else _BN_WORDS
    words = bangla_call if language == "bn" else _EN_WORDS
    spoken = [words[int(ch)] for ch in number if ch.isdigit()]
    return " ".join(spoken[:5]) + (", " + " ".join(spoken[5:]) if len(spoken) > 5 else "")
