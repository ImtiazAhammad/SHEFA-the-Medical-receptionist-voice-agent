"""Reading days and clock times out of what the caller said, in code.

The router wrote ``"time": "09:00"`` for "সকাল দশটায়" and a Monday in the past for "সোমবার". A
model is poor at this arithmetic; code is exact. When the caller's latest words contain an
explicit day or time, that is what the tool gets, whatever the router proposed. When they contain
none (a plain "yes"), the router's value stands.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from shefa.bangla import _BN_0_99, MONTHS_BN, WEEKDAYS_BN

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_WORD_NUMBERS: dict[str, int] = {word: n for n, word in enumerate(_BN_0_99)}
# Spellings people actually say and the speech model actually writes. "তিরিশ" is the everyday
# word for 30: with only "ত্রিশ" known, "দশটা তিরিশ মিনিটে" read as plain 10:00 and booked the
# wrong time.
_WORD_NUMBERS.update(
    {
        "ছ": 6,  # "ছটা", "সাড়ে ছটায়": how six o'clock is said
        "তিরিশ": 30,
        "ত্রিস": 30,
        "তিরিস": 30,
        "পনের": 15,
        "ষোল": 16,
        "সতের": 17,
        "আঠার": 18,
        "এগার": 11,
        "তের": 13,
        "উনত্রিশ": 29,
        "উনত্রিস": 29,
        "ঊনত্রিস": 29,
        "পঁচিস": 25,
        "পচিশ": 25,
        "ছাব্বিস": 26,
        "সাতাস": 27,
        "আটাস": 28,
        "চল্লিস": 40,
        "পয়তাল্লিশ": 45,
        "পঁয়তাল্লিস": 45,
        "পয়ত্রিশ": 35,
        "পঞ্চাস": 50,
        "উনচল্লিশ": 39,
        "উনপঞ্চাশ": 49,
        "বাইস": 22,
        "তেইস": 23,
        "চব্বিস": 24,
        "একুস": 21,
    }  # fmt: skip
)
_WORD_NUMBERS.update(
    {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "eleven": 11,
        "twelve": 12,
    }  # fmt: skip
)
_NUMBER = (
    r"(\d{1,2}|"
    + "|".join(sorted((re.escape(w) for w in _WORD_NUMBERS), key=len, reverse=True))
    + ")"
)

_PERIODS = {"ভোর": "dawn", "সকাল": "morning", "দুপুর": "noon", "বিকেল": "afternoon",
            "সন্ধ্যা": "evening", "সন্ধ্যায়": "evening", "রাত": "night", "রাতে": "night"}  # fmt: skip
_BN_CLOCK = re.compile(
    rf"(?P<fraction>সাড়ে|সোয়া|পৌনে)?\s*(?P<hour>{_NUMBER})\s*টা(?:য়|র)?"
    rf"(?:\s*(?P<minute>{_NUMBER})\s*মিনিট)?"
)
# "একটা" is also the article "a"; the word means one o'clock only at noon or at night.
_ONE_OCLOCK_PERIODS = frozenset({"noon", "night"})
# A bare "একটা" with a word after it that is no clock word ("একটা সিরিয়াল") is the article.
_ARTICLE_AFTER = re.compile(r"(?<=টা)\s+(?!বাজে|বাজ|থেকে|পর্যন্ত|নাগাদ|দিকে|এর|র\b)[ঀ-৿]")
_EN_CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", re.IGNORECASE)
# Half past one and two have words of their own: "দেড়টা" is 1:30, "আড়াইটা" 2:30.
_BN_HALF_CLOCK = re.compile(r"(?P<half>দেড়|আড়াই)\s*টা(?:য়|র)?")


def _int(token: str) -> int | None:
    token = token.strip().translate(_BN_DIGITS)
    if token.isdigit():
        return int(token)
    return _WORD_NUMBERS.get(token)


def _to_24h(hour: int, period: str | None) -> int | None:
    if period is None or not 1 <= hour <= 12:
        return None
    if period in ("dawn", "morning"):
        return 0 if hour == 12 else hour
    if period == "noon":
        return 12 if hour == 12 else hour + 12 if hour < 6 else hour
    if period in ("afternoon", "evening"):
        return hour if hour == 12 else hour + 12
    return 0 if hour == 12 else hour + 12 if hour >= 6 else hour  # night: 8 -> 20, 1 -> 1


def _period_before(text: str, position: int) -> str | None:
    """The period word ("সকাল", "বিকেল"...) nearest before ``position``."""
    best, best_at = None, -1
    for word, period in _PERIODS.items():
        at = text.rfind(word, 0, position)
        if at > best_at:
            best, best_at = period, at
    return best


def parse_time(text: str) -> str | None:
    """'HH:MM' from "সকাল সাড়ে দশটায়" or "4:30 pm"; None when there is no clear time.

    If several times are mentioned the last one wins: a correction ("না, বিকেল চারটা") or the
    place a booking is being moved to comes after the one it replaces.
    """
    candidates: list[tuple[int, str]] = []
    for english in _EN_CLOCK.finditer(text):
        hour, minute, meridiem = int(english[1]), int(english[2] or 0), english[3].lower()
        if 1 <= hour <= 12 and minute <= 59:
            if meridiem.startswith("a"):
                hour = 0 if hour == 12 else hour
            else:
                hour = 12 if hour == 12 else hour + 12
            candidates.append((english.start(), f"{hour:02d}:{minute:02d}"))
    digits = text.translate(_BN_DIGITS)
    for match in _BN_CLOCK.finditer(digits):
        hour = _int(match["hour"])
        period = _period_before(digits, match.start())
        if hour is None or not 1 <= hour <= 12 or period is None:
            continue
        if match["hour"].strip() == "এক" and (
            period not in _ONE_OCLOCK_PERIODS
            or (not match["fraction"] and _ARTICLE_AFTER.match(digits, match.end()))
        ):
            continue  # "সকালে একটা সিরিয়াল", "রাতে একটা অ্যাপয়েন্টমেন্ট": "a", not one o'clock
        if not match["minute"] and "মিনিট" in digits[match.end() : match.end() + 24]:
            continue  # "ten, <something I cannot read> minutes": not ten o'clock sharp
        minute = _int(match["minute"]) if match["minute"] else 0
        fraction = match["fraction"]
        if fraction == "সাড়ে":
            minute = 30
        elif fraction == "সোয়া":
            minute = 15
        elif fraction == "পৌনে":
            hour, minute = (hour - 1) or 12, 45
        clock = _to_24h(hour, period)
        if clock is not None and minute is not None and minute <= 59:
            candidates.append((match.start(), f"{clock:02d}:{minute:02d}"))
    for match in _BN_HALF_CLOCK.finditer(digits):
        period = _period_before(digits, match.start())
        clock = _to_24h(1 if match["half"] == "দেড়" else 2, period)
        if clock is not None:
            candidates.append((match.start(), f"{clock:02d}:30"))
    return max(candidates)[1] if candidates else None


_HM = re.compile(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)")


def clock_readings(text: str, *, every: bool = False) -> list[str]:
    """Every 'HH:MM' the last clock said can mean: one when a part of the day goes with it
    ("বিকেল পাঁচটায়"), both halves of the day when none does ("পাঁচটায় দিন" is 05:00 or
    17:00). ``every``: the readings of every clock in the text, not only the last ("সকাল দশটা
    আর সোয়া দশটায়"). Only for matching a time already offered, never for booking on its own."""
    if not every and (exact := parse_time(text)) is not None:
        return [exact]
    digits = text.translate(_BN_DIGITS)
    found: list[tuple[int, int, int]] = []  # (position, hour 1-12, minute)
    for match in _BN_CLOCK.finditer(digits):
        hour = _int(match["hour"])
        if hour is None or not 1 <= hour <= 12:
            continue
        article = match["hour"].strip() == "এক" and not match["fraction"]
        if article and _ARTICLE_AFTER.match(digits, match.end()):
            continue
        minute = _int(match["minute"]) if match["minute"] else 0
        if match["fraction"] == "সাড়ে":
            minute = 30
        elif match["fraction"] == "সোয়া":
            minute = 15
        elif match["fraction"] == "পৌনে":
            hour, minute = (hour - 1) or 12, 45
        if minute is not None and minute <= 59:
            found.append((match.start(), hour, minute))
    for match in _BN_HALF_CLOCK.finditer(digits):
        found.append((match.start(), 1 if match["half"] == "দেড়" else 2, 30))
    for match in _HM.finditer(digits):
        hour, minute = int(match[1]), int(match[2])
        if 1 <= hour <= 12 and minute <= 59:
            found.append((match.start(), hour, minute))
    if not found:
        return []
    chosen = sorted(found) if every else [max(found)]
    return [f"{h:02d}:{m:02d}" for _, hour, m in chosen for h in (hour % 12, hour % 12 + 12)]


_EN_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_EN_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
              "september", "october", "november", "december")  # fmt: skip
_EN_RELATIVE = (("day after tomorrow", 2), ("tomorrow", 1), ("today", 0))


def _explicit_dates(text: str, today: date) -> list[tuple[int, date]]:
    lowered = text.lower().translate(_BN_DIGITS)
    found: list[tuple[int, date]] = []
    for index, month in enumerate(MONTHS_BN, start=1):
        for match in re.finditer(rf"{_NUMBER}\s*{month}", lowered):
            day = _int(match[1])
            result = _calendar(today, index, day) if day else None
            if result:
                found.append((match.start(), result))
    for index, month in enumerate(_EN_MONTHS, start=1):
        for pattern in (
            rf"(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:of\s*)?{month}",
            rf"{month}\s*(\d{{1,2}})",
        ):
            for match in re.finditer(pattern, lowered):
                result = _calendar(today, index, int(match[1]))
                if result:
                    found.append((match.start(), result))
    return found


def _calendar(today: date, month: int, day: int) -> date | None:
    for year in (today.year, today.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            return None
        if candidate >= today:
            return candidate
    return None


_BN_LETTER = "\u0980-\u09ff"
# "কাল" is also the end of "সকাল": a relative word must stand alone (a suffix like -কে is fine).
_BN_RELATIVE_RE = tuple(
    (re.compile(rf"(?<![{_BN_LETTER}]){word}(?:কে|ই)?(?![{_BN_LETTER}])"), offset)
    for word, offset in (("আগামীকাল", 1), ("পরশু", 2), ("পরশুদিন", 2), ("কাল", 1), ("আজ", 0))
)


_DAY_OF_MONTH = re.compile(
    r"(?<![\d:.])(\d{1,2})\s*(?:তারিখ|তারিখে|তারিখের|th\b|st\b|nd\b|rd\b)", re.IGNORECASE
)


def _day_of_month(text: str, today: date) -> str | None:
    """ "১০ তারিখ" / "the 10th": the next time that day of the month comes round (today counts)."""
    match = _DAY_OF_MONTH.search(text.translate(_BN_DIGITS))
    if not match:
        return None
    day = int(match[1])
    if not 1 <= day <= 31:
        return None
    year, month = today.year, today.month
    for _ in range(13):
        try:
            candidate = date(year, month, day)
        except ValueError:
            candidate = None
        if candidate is not None and candidate >= today:
            return candidate.isoformat()
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return None


# Hours (24h, start inclusive, end exclusive) a caller means by a part of the day.
_PERIOD_HOURS = (
    (re.compile(r"ভোর|\bdawn\b"), (4, 7)),
    (re.compile(r"সকাল|\bmorning\b"), (6, 12)),
    (re.compile(r"দুপুর|\bnoon\b|\bmidday\b"), (11, 16)),
    (re.compile(r"বিকাল|বিকেল|\bafternoon\b"), (14, 18)),
    (re.compile(r"সন্ধ্যা|সন্ধ্যায়|\bevening\b"), (17, 21)),
    (re.compile(r"রাত|\bnight\b"), (19, 24)),
)


def parse_period(text: str) -> tuple[int, int] | None:
    """The hours of "সন্ধ্যার দিকে" / "in the morning"; None when no part of the day is named."""
    for pattern, hours in _PERIOD_HOURS:
        if pattern.search(text.lower()):
            return hours
    return None


def in_period(clock: str, period: tuple[int, int]) -> bool:
    hour = int(clock.split(":")[0])
    return period[0] <= hour < period[1]


def parse_date(text: str, today: date) -> str | None:
    """ISO date from "কাল", "সোমবার", "৯ নভেম্বর" or "next Friday"; None when there is none.

    An explicit date beats a relative word, which beats a weekday ("আজ রবিবার" is today); within
    one kind the last mention wins ("Monday... no, Wednesday"; "move the 15th to the 9th").
    """
    explicit = _explicit_dates(text, today)
    if explicit:
        return max(explicit)[1].isoformat()
    lowered = text.lower()
    relative: list[tuple[int, date]] = []
    for word, offset in _EN_RELATIVE:
        at = lowered.rfind(word)
        if at >= 0:
            relative.append((at, today + timedelta(days=offset)))
    if "গতকাল" not in text:
        for pattern, offset in _BN_RELATIVE_RE:
            for match in pattern.finditer(text):
                relative.append((match.start(), today + timedelta(days=offset)))
    if relative:
        return max(relative)[1].isoformat()
    if (monthday := _day_of_month(text, today)) is not None:
        return monthday
    weekdays: list[tuple[int, date]] = []
    for index in range(7):
        at = text.rfind(WEEKDAYS_BN[index])
        for match in re.finditer(rf"\b{_EN_WEEKDAYS[index]}\b", lowered):
            at = max(at, match.start())
        if at >= 0:
            gap = (index - today.weekday()) % 7 or 7  # "Sunday" on a Sunday is the next one
            weekdays.append((at, today + timedelta(days=gap)))
    return max(weekdays)[1].isoformat() if weekdays else None


_DAY_KEYS = {"book_appointment": ("date", "time"), "check_appointment_slots": ("date", None),
             "reschedule_appointment": ("new_date", "new_time")}  # fmt: skip


def ground_arguments(
    tool_name: str, arguments: dict[str, Any], said: str, today: date
) -> dict[str, Any]:
    """The tool's arguments, with any explicit day or time in ``said`` written over the router's."""
    keys = _DAY_KEYS.get(tool_name)
    if keys is None:
        return arguments
    grounded = dict(arguments)
    day_key, time_key = keys
    if (day := parse_date(said, today)) is not None:
        grounded[day_key] = day
    if time_key and (clock := parse_time(said)) is not None:
        grounded[time_key] = clock
    return grounded
