"""What is known about the call so far: the caller's goal, mood and the booking they are building.

Rules over the caller's words, not a model call: a second model call per turn costs latency on
one card, and the label only steers tone. The word lists below are plain constants so they can be
extended; a classifier can replace `track` later behind the same signature. Facts never come from
here: the state says what the caller asked for, code and tools say what is true.
"""

from __future__ import annotations

import copy
import dataclasses
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import TYPE_CHECKING, Any

from shefa.clinic import default_clinic_store
from shefa.clinic.names import best_matches, rank_doctors, tokens
from shefa.pipeline.grounding import clock_readings, parse_date, parse_period, parse_time
from shefa.pipeline.guided import START, symptom_department, wants_to_book

if TYPE_CHECKING:
    from datetime import date

GOALS = ("information", "booking", "change", "lookup", "complaint", "small_talk", "unknown")
MOODS = ("calm", "anxious", "upset", "angry", "confused", "rushed", "chatty", "quiet")

# Bangla words start after a non-Bangla character, so "কত" does not fire inside a longer word.
_B = r"(?<![ঀ-৿])"


def _words(*words: str) -> re.Pattern[str]:
    return re.compile("|".join(words), re.IGNORECASE)


# --- goal word lists (checked in this order) -------------------------------------------------

COMPLAINT_WORDS = _words(_B + r"অভিযোগ", r"\bcomplain", _B + r"রাগ করে বলছি")
CHANGE_WORDS = _words(
    _B + r"(?:বাতিল|ক্যানসেল|ক্যান্সেল|সরান|সরিয়ে|পরিবর্তন|বদল|রিশিডিউল|পিছিয়ে|এগিয়ে)",
    r"\b(?:cancel|reschedule|postpone|move|change)\b",
)
LOOKUP_WORDS = _words(
    _B + r"আমার (?:সিরিয়াল|অ্যাপয়েন্টমেন্ট)",
    _B + r"কবে আমার",
    r"\bmy (?:appointment|serial|booking)s?\b",
)
INFORMATION_WORDS = _words(
    _B + r"(?:ফি|ভিজিট|কত|ঠিকানা|কোথায়|কখন|কয়টা|কয়টায়|বসেন|সময়|খোলা|বন্ধ|ডাক্তার)",
    _B + r"(?:টেস্ট|ল্যাব|পার্কিং|কোন|কী কী|কি কি)",
    r"\b(?:fees?|cost|how much|address|where|when|what time|hours|open|closed)\b",
    r"\b(?:doctors?|tests?|lab|parking|available|is there)\b",
)
SMALL_TALK_WORDS = _words(
    _B + r"(?:হ্যালো|হেলো|আসসালামু|সালাম|নমস্কার|ধন্যবাদ|শুভ|কেমন আছেন)",
    r"\b(?:hello|hi|hey|thanks|thank you|good (?:morning|afternoon|evening)|bye)\b",
)

# --- mood word lists (checked in this order) -------------------------------------------------

ANGRY_WORDS = _words(_B + r"(?:ফালতু|বাজে|কী সার্ভিস)", r"\b(?:ridiculous|useless)\b")
ANXIOUS_WORDS = _words(_B + r"(?:ভয়|চিন্তা|টেনশন)", r"\b(?:worried|worry|scared)\b")
UPSET_WORDS = _words(_B + r"(?:কান্না|খুব কষ্ট)", r"\bupset\b")
RUSHED_WORDS = _words(_B + r"(?:তাড়াতাড়ি|জলদি)", r"\b(?:quick|quickly|hurry)\b")
LIST_WORDS = _words(_B + r"(?:সব ডাক্তার|কোন কোন|কী কী|কি কি)", r"\blist\b", r"\ball the\b")

REPEAT_RATIO = 0.8
LOUD_RATIO = 1.5
CHATTY_WORDS = 40  # more than this many words in one turn
QUIET_WORDS = 2  # this many words or fewer, two turns in a row

# --- the caller's name -----------------------------------------------------------------------

# "আমার নাম", "রোগীর নাম", or a bare "নাম" answering the question ("নাম মিতু আক্তার").
_NAME_INTRO = re.compile(
    _B + r"(?:(?:আমার|রোগীর|পেশেন্টের|ওনার|উনার|ওর|ওঁর)\s+)?নাম(?:\s+(?:হলো|হল|হচ্ছে))?"
    r"\s+([^,।.?!]+)"
    r"|(?:my name is|the patient is|patient name is|patient's name is)\s+([^,।.?!]+)",
    re.IGNORECASE,
)
_PATIENT_PREFIX = re.compile(r"(?:আমার|রোগীর|পেশেন্টের|ওনার|উনার|ওর|ওঁর)\s")
# "যেকোনো ডাক্তার", "সবচেয়ে আগে", "anyone": the caller takes whoever is free first.
_ANYONE = _words(
    _B + r"(?:যেকোনো|যে কোনো|যেকোন|যে কোন)\s+(?:ডাক্তার|একজন)",
    _B + r"(?:যার কাছেই|সবচেয়ে আগে|যত তাড়াতাড়ি সম্ভব|যে কেউ|যেকেউ|যে কারো)",
    r"\b(?:anyone|any doctor|earliest|whoever)\b",
)
# Words that end a name said inside a longer sentence ("my name is Karim and I need Dr Rahman").
NAME_STOP_WORDS = frozenset(
    {
        "and", "i", "im", "i'm", "want", "need", "would", "like", "for", "to", "with", "see",
        "dr", "doctor", "ডাক্তার", "ডাঃ", "ডা", "ও", "এবং", "আর", "আমি", "চাই", "দেখাতে",
        "দেখা", "একটা", "আমরা", "কী", "কি", "বলতে", "বলব", "বলবো", "লাগবে", "দিতে", "দিব",
        "দেব", "কেন", "মনে", "বলুন", "বলেন", "নেই", "জানি", "জানেন",
    }
)  # fmt: skip
MAX_NAME_WORDS = 3

# The call is in Bangla until the caller asks for English, even while they speak it; then
# English until they ask for Bangla again.
_ASKS_ENGLISH = _words(
    _B + r"(?:ইংরেজি|ইংলিশ|ইংরেজী)(?:তে|য়|ে)?\s+(?:বলুন|বলেন|বলবেন|কথা)",
    r"\b(?:speak|talk|say it|reply|answer)\s+(?:in\s+)?english\b",
    r"\bin english,? please\b",
)
_ASKS_BANGLA = _words(
    _B + r"বাংলা(?:য়|তে)?\s+(?:বলুন|বলেন|বলবেন|কথা)",
    r"\b(?:speak|talk|say it|reply|answer)\s+(?:in\s+)?(?:bangla|bengali)\b",
)

# --- what the caller said about the patient ----------------------------------------------------

# A problem the caller describes; the clause that holds one is kept in their own words.
_PROBLEM_WORDS = _words(
    _B + r"(?:ব্যথা|ব্যাথা|জ্বালা|পোড়া|জ্বর|সমস্যা|কাশি|চুলকানি|র‍্যাশ|বমি|মাথা ঘোরা|"
    r"শ্বাসকষ্ট|ফোলা|রক্ত|প্রেশার|ডায়াবেটিস|অসুখ|অসুস্থ)",
    r"\b(?:pain|ache|aches|fever|problem|cough|itch|itching|rash|vomit\w*|dizz\w*|"
    r"swelling|bleeding|pressure|diabetes|sick|ill)\b",
)
_CLAUSE_END = re.compile(r"[,।?!.]+")
_KIN_BN = (
    r"(?:মা|বাবা|আম্মা|আব্বা|আম্মু|আব্বু|স্ত্রী|বউ|স্বামী|ছেলে|মেয়ে|ভাই|বোন|নানি|নানা|দাদি|দাদা|"
    r"চাচা|চাচি|খালা|খালু|মামা|মামি|ফুফু|শাশুড়ি|শ্বশুর|বাচ্চা|ফ্যামিলি মেম্বার|আত্মীয়)"
)
_PATIENT_BN = re.compile(
    _B + r"(?:আমার|আমাদের)\s+((?:\S+\s+){0,3}?" + _KIN_BN + r")(?:য়ের|য়েরও|ের|র|কে|য়)?(?![ঀ-৿])"
)
_PATIENT_EN = re.compile(
    r"\b(?:my|for my|our)\s+((?:\w+\s+){0,2}?(?:mother|mom|father|dad|wife|husband|son|"
    r"daughter|brother|sister|child|baby|kid|grandmother|grandfather|aunt|uncle|"
    r"family member|relative))\b",
    re.IGNORECASE,
)

_CASE_ENDINGS = ("দের", "কে", "ের", "র", "ে", "ও", "ই", "টা", "টি")


@dataclass
class Cues:
    """How the caller sounded; sub-project 3 fills it, text-only turns pass nothing."""

    loudness_ratio: float | None = None
    words_per_s: float | None = None
    interrupted: bool = False


@dataclass
class CallState:
    goal: str = "unknown"
    mood: str = "calm"
    language: str = "bn"
    # keys among doctor_id, doctor, department (its English name), date, time, period, name;
    # all strings
    booking: dict[str, str] = field(default_factory=dict)
    repeats: int = 0
    angry_turns: int = 0
    boundaries: int = 0
    last_offer: str = ""
    pending: dict[str, Any] | None = None
    # what finished: {"kind": a brain tool name ("book", "reschedule_booking", "cancel_booking"),
    # "doctor": "Dr. Rahman", "date": ISO date, "time": "HH:MM"}; "doctor_bn" (the directory's
    # Bangla name) is optional beside "doctor"
    done: list[dict[str, Any]] = field(default_factory=list)
    asked_list: bool = False
    turn: int = 0
    # The caller's own words for the problem (the first time they describe one), and who the
    # patient is when it is not the caller ("এক ফিমেল ফ্যামিলি মেম্বার"): never asked again.
    problem: str = ""
    patient: str = ""


def _books(said: str) -> bool:
    """A booking request: only an explicit booking verb ("book", "appointment", "সিরিয়াল দিতে",
    "দেখাতে চাই", the rest of `guided.START`) that `guided.wants_to_book` takes as a request.

    A need or a department alone ("I need the heart doctor", "শিশু ডাক্তার") is not booking here.
    The costs are not equal: a wrong "booking" lets a booking push be spoken to a caller who only
    asked, a wrong "information" only drops that push, and the engine waits for the router's
    goal before it drops one."""
    return bool(START.search(said)) and wants_to_book(said)


def _goal(said: str, current: str) -> str:
    """The goal this turn names, or the current one when it names none."""
    if COMPLAINT_WORDS.search(said):
        return "complaint"
    if CHANGE_WORDS.search(said):
        return "change"
    if LOOKUP_WORDS.search(said):
        return "lookup"
    if _books(said):
        return "booking"
    # A question about fees or times (or about a department) mid-booking does not end the
    # booking: only a caller with no goal yet (or chatting) becomes an information caller.
    asks = INFORMATION_WORDS.search(said) or wants_to_book(said)
    if asks and current in ("unknown", "small_talk", "information"):
        return "information"
    # Chatter after a real goal does not undo it.
    if current in ("unknown", "small_talk") and SMALL_TALK_WORDS.search(said):
        return "small_talk"
    return current


def _norm(text: str) -> str:
    """Lower-cased words without punctuation or symbols.

    Combining marks stay: `\\w` drops Bangla vowel signs and the hasanta, which turns "হ্যাঁ" into
    two letters and "ডাক্তার" into scraps."""
    kept = (" " if unicodedata.category(c)[0] in "PS" else c for c in text.lower())
    return " ".join("".join(kept).split())


def _is_repeat(said: str, previous: str) -> bool:
    a, b = _norm(said), _norm(previous)
    if len(a.split()) < 2 or not b:  # a lone "হ্যাঁ" twice is an answer, not a repeated question
        return False
    return SequenceMatcher(None, a, b).ratio() >= REPEAT_RATIO


def _mood(said: str, previous: str, cues: Cues | None) -> str:
    words = said.split()
    if said.count("!") >= 2 or ANGRY_WORDS.search(said):
        return "angry"
    if ANXIOUS_WORDS.search(said):
        return "anxious"
    if UPSET_WORDS.search(said):
        return "upset"
    if _is_repeat(said, previous):
        return "confused"
    if RUSHED_WORDS.search(said):
        return "rushed"
    if len(words) > CHATTY_WORDS:
        return "chatty"
    if previous.strip() and len(words) <= QUIET_WORDS and len(previous.split()) <= QUIET_WORDS:
        return "quiet"
    if cues is not None and cues.loudness_ratio is not None and cues.loudness_ratio >= LOUD_RATIO:
        return "upset"
    return "calm"


def doctor_named(said: str) -> dict[str, Any] | None:
    """The one doctor named anywhere in the sentence ("ডাক্তার রহমানকে কাল দেখাতে চাই")."""
    doctors = default_clinic_store().doctors()
    words = tokens(said)
    titled = {w for m in _TITLED.finditer(said) for w in tokens(m.group(1))}
    for size in (2, 1):  # a full name beats a single word
        found: dict[int, dict[str, Any]] = {}
        for start in range(len(words) - size + 1):
            gram = " ".join(words[start : start + size])
            variants = {gram}
            for ending in _CASE_ENDINGS:
                if gram.endswith(ending) and len(gram) - len(ending) >= 3:
                    variants.add(gram[: -len(ending)])
            plain_surname = False
            if size == 1 and variants & COMMON_SURNAMES:
                after = words[start + 1] if start + 1 < len(words) else ""
                plain_surname = gram not in titled and not after.startswith(_HONORIFICS)
            for variant in variants:
                ranked = rank_doctors(variant, doctors, floor=0.75)
                matches = best_matches(ranked, size)
                if len(matches) != 1:
                    continue
                # A surname alone names a doctor only when it is their whole name.
                if plain_surname and len(tokens(str(matches[0].get("name_bn") or ""))) > 1:
                    continue
                found.setdefault(matches[0]["id"], matches[0])
        if found:
            # Two different doctors in one sentence: say nothing rather than guess.
            return next(iter(found.values())) if len(found) == 1 else None
    return None


# The old private name, kept for code written against it.
_doctor_named = doctor_named


def _department_needed(said: str) -> tuple[dict[str, Any] | None, bool]:
    """The department the caller names ("গাইনি"), or whose doctors see the problem they
    describe ("হাঁটুতে ব্যথা"), and whether it was named outright. Only a line with a problem word
    is matched against the doctors' problems: "৮০০ টাকা তো?" came out as Paediatrics (টিকা)."""
    if (named := default_clinic_store().find_department(said)) is not None:
        return named, True
    if _PROBLEM_WORDS.search(said) or _NEED_WORDS.search(said):
        return symptom_department(said), False
    return None, False


# A line saying what the caller needs a doctor for ("প্রেগনেন্সি চেকআপের জন্য ডাক্তার লাগবে").
_NEED_WORDS = _words(
    _B + r"(?:ডাক্তার|দেখাতে|দেখাব|লাগবে|চেকআপ|চেক আপ)",
    r"\b(?:doctor|check-?up|see a)\b",
)
# Surnames half the callers share: alone they name no doctor ("সালেহা বেগম" is not Dr Rokeya
# Begum) unless a title goes with them ("ডাক্তার বেগম", "বেগম ম্যাডাম").
COMMON_SURNAMES = frozenset(
    {
        "বেগম", "খাতুন", "আক্তার", "আখতার", "আক্তারী", "ইসলাম", "উদ্দিন", "উদ্দীন", "হোসেন",
        "হোসাইন", "আহমেদ", "আহমদ", "চৌধুরী", "মিয়া", "সরকার", "শেখ", "খান", "রহমান", "আলী",
    }
)  # fmt: skip
_TITLED = re.compile(r"(?:ডাক্তার|ডাঃ|ডা\.|ডক্টর|\bdr\.?|\bdoctor)\s+(\S+)", re.IGNORECASE)
_HONORIFICS = ("ম্যাডাম", "স্যার", "সাহেব", "আপা")


def _caller_name(said: str, today: date) -> tuple[str, tuple[int, int]] | None:
    """The name the caller gives and where it sits in ``said``; None when they give none."""
    m = _NAME_INTRO.search(said)
    if m is None:
        return None
    group = 1 if m.group(1) is not None else 2
    before = said[: m.start()].split()
    if group == 1 and not _PATIENT_PREFIX.match(m.group()) and before:
        # "ডাক্তারের নাম রহমান", "আপনার নাম কী?": someone else's name, not the patient's.
        last = before[-1].strip(".,;:!?।")
        kin = re.fullmatch(_KIN_BN + r"(?:য়ের|ের|র)", last)
        if last.endswith("র") and last != "আর" and kin is None:
            return None
    name: list[str] = []
    for raw in m.group(group).split():
        word = raw.strip(".,;:!?।()\"'")
        if not word or word.lower() in NAME_STOP_WORDS:
            break
        if parse_date(word, today) is not None or parse_time(word) is not None:
            break
        name.append(word)
        if len(name) == MAX_NAME_WORDS:
            break
    if not name:
        return None
    start = m.start(group)
    end = said.find(name[-1], start) + len(name[-1])
    return " ".join(name), (start, end)


def _doctor_label(doctor: dict[str, Any]) -> str:
    name = str(doctor["name_en"])
    return name if name.lower().startswith("dr") else f"Dr. {name}"


def _slots(said: str, today: date, booking: dict[str, str]) -> None:
    """Add what this turn says to the booking; anything it does not say stays as it was."""
    given = _caller_name(said, today)
    # A patient called "সালেহা বেগম" is not Dr Rokeya Begum: the name's words never name a doctor.
    rest = said if given is None else said[: given[1][0]] + " " + said[given[1][1] :]
    doctor = doctor_named(rest)
    if doctor is not None:
        booking["doctor_id"] = str(doctor["id"])
        booking["doctor"] = _doctor_label(doctor)
    elif (found := _department_needed(rest))[0] is not None:
        department, outright = found
        # "গাইনি ডাক্তার", "হাঁটুতে ব্যথা": the desk offers that department's times, never
        # "কার কাছে দেখাতে চান?"
        booking["department"] = str(department["name_en"])
        had = booking.get("doctor_id")
        known = next((d for d in default_clinic_store().doctors() if str(d["id"]) == had), None)
        if outright and known is not None and known["department_id"] != department["id"]:
            # "না, গাইনি ডাক্তার": the doctor named before is no longer the one wanted.
            booking.pop("doctor_id", None)
            booking.pop("doctor", None)
    if _ANYONE.search(said):
        booking["anyone"] = "yes"
    if (day := parse_date(said, today)) is not None:
        booking["date"] = day
    if (clock := parse_time(said)) is not None:
        booking["time"] = clock
    if (period := parse_period(said)) is not None:
        booking["period"] = f"{period[0]}-{period[1]}"
    if given is not None:
        booking["name"] = given[0]


# "দিয়ে দেন", "করে দিন": go ahead with what was just said, question or not.
_GO_AHEAD = _words(
    _B + r"(?:দিয়ে দেন|দিয়ে দিন|করে দেন|করে দিন|বুক করুন|দেন)" + r"(?![ঀ-৿])",
    # "দিন" is also "day": a go-ahead only at the end of what is said, never after a word that
    # makes it a day ("কোন দিন", "অন্য দিন", "দুই দিন").
    r"(?<!কোন )(?<!অন্য )(?<!ওই )(?<!সেই )(?<!যে )(?<!এক )(?<!দুই )(?<!তিন )(?<!কয় )"
    r"(?<![ঀ-৿])দিন(?=\s*[,।.!]?\s*$)",
    r"\bbook it\b",
)


def take_offer(state: CallState, offer: str, said: str, today: date) -> None:
    """A yes to the slot SHEFA just offered ("কাল সন্ধ্যা ৬টায় বসবেন, দিয়ে দেব?" "হ্যাঁ") takes
    that slot: its doctor, day and time replace what the caller asked for before ("পরশু", when
    SHEFA had to offer Tuesday), unless this very line says its own. The booking is still read
    back before anything is booked."""
    if not agrees(said):
        return
    offered: dict[str, str] = {}
    _slots(offer, today, offered)
    offered.pop("name", None)
    own: dict[str, str] = {}
    _slots(said, today, own)
    if not offer.rstrip().endswith("?"):
        # "জি দিয়ে দেন" to "ডাক্তার রফিকুল দেখতে পারেন।": a statement gives its doctor only. Its
        # day or time may be the model's own slip ("আজ" for tomorrow); a time the caller takes
        # comes from the listing (`take_pick`).
        if not _GO_AHEAD.search(said):
            return  # "জি" to a plain statement is a nod, not a choice
        offered = {k: v for k, v in offered.items() if k in ("doctor", "doctor_id")}
    state.booking.update({k: v for k, v in offered.items() if k not in own})


def agrees(said: str) -> bool:
    """A yes ("জি", "হ্যাঁ ঠিক আছে") or a go-ahead ("ঠিক আছে ওইটাই দেন")."""
    from shefa.pipeline.confirm import yes_no

    return yes_no(said) is True or bool(_GO_AHEAD.search(said))


def take_pick(state: CallState, said: str, offered: list[str], *, first: bool = False) -> None:
    """The caller picks one of the times SHEFA just offered ("ইমরান সাহেবের কাছে পাঁচটায় দিন",
    "সাড়ে পাঁচটারটা"): when the doctor, day and hour they say fit exactly one offered slot
    ("doctor|YYYY-MM-DD|HH:MM", `brain.actions._slot`), that slot fills the booking. Two that fit
    settle nothing; the model asks, unless ``first``: a go-ahead to SHEFA's own line naming one
    doctor's times takes the earliest of them. The booking is read back before anything is
    booked, so the caller hears the slot and can say no."""
    readings = clock_readings(said, every=first)
    if not offered or not readings:
        return
    doctors = {str(d["name_en"]).lower(): d for d in default_clinic_store().doctors()}
    named = doctor_named(said)
    fits = []
    for slot in dict.fromkeys(offered):
        who, day, clock = slot.split("|")
        if clock not in readings or who not in doctors:
            continue
        if named is not None and doctors[who]["id"] != named["id"]:
            continue
        if named is None and state.booking.get("doctor_id") not in (None, str(doctors[who]["id"])):
            continue
        if state.booking.get("date") not in (None, day):
            continue
        fits.append((doctors[who], day, clock))
    if first and fits and len({d["id"] for d, _, _ in fits}) == 1:
        fits = sorted(fits, key=lambda f: (f[1], f[2]))[:1]  # "ওইটাই দেন" to one doctor's times
    if len(fits) != 1:
        return
    doctor, day, clock = fits[0]
    state.booking.update(
        doctor_id=str(doctor["id"]), doctor=_doctor_label(doctor), date=day, time=clock
    )


def _language(said: str, current: str) -> str:
    if _ASKS_ENGLISH.search(said):
        return "en"
    if _ASKS_BANGLA.search(said):
        return "bn"
    return current


def _problem(said: str) -> str:
    """The clause where the caller describes a problem, in their words; '' when there is none."""
    for clause in _CLAUSE_END.split(said):
        if _PROBLEM_WORDS.search(clause):
            return " ".join(clause.split())
    return ""


def _patient(said: str) -> str:
    """Who the patient is when the caller speaks for someone else ("আমার মায়ের" -> "মা")."""
    found = _PATIENT_BN.search(said) or _PATIENT_EN.search(said)
    return " ".join(found.group(1).split()) if found else ""


def track(
    state: CallState,
    said: str,
    *,
    previous: str = "",
    cues: Cues | None = None,
    today: date,
) -> CallState:
    """The state after one more thing the caller said; the input is left as it was."""
    new = copy.deepcopy(state)
    new.turn += 1
    new.language = _language(said, state.language)
    new.goal = _goal(said, state.goal)
    new.mood = _mood(said, previous, cues)
    if new.mood == "confused":
        new.repeats += 1
    new.angry_turns = state.angry_turns + 1 if new.mood == "angry" else 0
    # Only this turn: a list asked for once must not lift the two-sentence limit for the call.
    new.asked_list = bool(LIST_WORDS.search(said))
    _slots(said, today, new.booking)
    new.problem = state.problem or _problem(said)
    new.patient = state.patient or _patient(said)
    return new


_BOOKING_ORDER = ("doctor", "department", "date", "time", "period", "name")


def summary(state: CallState) -> str:
    """One short English line of what is known so far; empty when nothing is."""
    parts: list[str] = []
    if state.problem:
        parts.append(f"Problem: {state.problem}.")
    if state.patient:
        parts.append(f"Patient: the caller's {state.patient}.")
    known = [f"{key} {state.booking[key]}" for key in _BOOKING_ORDER if state.booking.get(key)]
    if known:
        parts.append(f"Booking so far: {', '.join(known)}.")
    if state.done:
        items = []
        for entry in state.done:
            detail = [str(entry[key]) for key in ("doctor", "date", "time") if entry.get(key)]
            items.append(" ".join([str(entry.get("kind", "done")), *detail]))
        parts.append(f"Done: {'; '.join(items)}.")
    return " ".join(parts)


def load(session: Any) -> CallState:
    """The state kept on the session; a fresh one when there is none or it cannot be read."""
    stored = session.metadata.get("brain")
    if not isinstance(stored, dict):
        return CallState()
    known = {f.name for f in dataclasses.fields(CallState)}
    try:
        return CallState(**copy.deepcopy({k: v for k, v in stored.items() if k in known}))
    except TypeError:
        return CallState()


def save(session: Any, state: CallState) -> None:
    """Keep the state on the session as plain JSON types (sessions are persisted)."""
    session.metadata["brain"] = dataclasses.asdict(state)
