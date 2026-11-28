"""The fixed sentences said when a reply fails the check twice.

Each says only what is certainly true. `push` and `language` sentences are dropped rather than
spoken over, so they (and any unknown kind) get the line for "nothing passed at all".
"""

from __future__ import annotations

from shefa.config.settings import settings
from shefa.pipeline.clinic_questions import unsure

_FIXED = {
    "claim": {
        "bn": "দুঃখিত, এটা এখনো করা হয়নি। আপনি চাইলে আমি এখনই করে দিতে পারি।",
        "en": "Sorry, that has not been done yet. I can do it for you now if you like.",
    },
    "privacy": {
        "bn": "দুঃখিত, অন্য কারো তথ্য আমি জানাতে পারি না।",
        "en": "Sorry, I can't share anyone else's details.",
    },
    # A reply that claimed to be a person: the truth instead.
    "human": {
        "bn": "আমি শেফা ক্লিনিকের স্বয়ংক্রিয় সহকারী। চাইলে একজন স্টাফের সাথে কথা বলিয়ে দিতে পারি।",
        "en": "I am Shefa Clinic's automated assistant. I can put you through to a staff member.",
    },
}
_NOTHING = {
    "bn": "জি, বলুন, আর কীভাবে সাহায্য করতে পারি?",
    "en": "Yes, how else can I help you?",
}
_NO_ADVICE = {
    "bn": "আমি চিকিৎসা বিষয়ে পরামর্শ দিতে পারি না। দয়া করে ডাক্তারকে জিজ্ঞাসা করুন।",
    "en": "I am not able to give medical advice. Please ask the doctor.",
}


# A booking turn that failed its check: no fact, and a question that keeps the booking going
# instead of the information line's "I don't know that".
_BOOKING = {
    "bn": "একটু আবার দেখে নিচ্ছি। কোন দিন আপনার সুবিধা?",
    "en": "Let me check that again. Which day suits you?",
}
# Said once a call, after the caller has sounded angry two turns running.
_PERSON_OFFER = {
    "bn": "চাইলে 'মানুষ' বলুন, আমাদের একজন স্টাফের সাথে কথা বলিয়ে দেব।",
    "en": "If you would rather talk to someone, just say 'person'.",
}
# The hand-over. The emergency line comes before the transfer, so it promises none; "connecting"
# is said only once the transfer went through, the fallback when it did not (the escalated call
# is queued for a call-back, so that promise holds).
_EMERGENCY = {
    "bn": "কেউ বিপদে থাকলে এখনই ৯৯৯-এ ফোন করুন।",
    "en": "If anyone is in danger, please call 999 now.",
}
_CONNECTING = {
    "bn": "আপনাকে আমাদের একজন স্টাফের সাথে সংযোগ দিচ্ছি, একটু অপেক্ষা করুন।",
    "en": "I am connecting you to a person now. Please hold.",
}
_TRANSFER_FAILED = {
    "bn": "লাইনটা এখন দেওয়া যাচ্ছে না। জরুরি হলে এখনই ৯৯৯-এ ফোন করুন, আমাদের স্টাফ আপনাকে ফোন করবেন।",
    "en": "I can't put you through right now. If it is urgent, call 999 now; our staff will "
    "call you back.",
}
# The model itself failed (its server is down, or it errored): said once, then the call ends.
_FAILURE = {
    "bn": "দুঃখিত, একটু সমস্যা হচ্ছে, আমাদের স্টাফ আপনাকে কল করবেন।",
    "en": "Sorry, something went wrong. Our staff will call you back.",
}
# Kinds that keep their own sentence in a booking turn too: each says something truer than the
# booking line would.
_OWN_KIND = frozenset({"medical", "privacy", "claim", "human"})


def _pick(texts: dict[str, str], language: str) -> str:
    return texts.get(language) or texts.get("en") or ""


def failure_line(language: str) -> str:
    return _pick(_FAILURE, language)


def booking_sentence(language: str) -> str:
    return _pick(_BOOKING, language)


def person_offer(language: str) -> str:
    return _pick(_PERSON_OFFER, language)


def emergency_text(language: str) -> str:
    return _pick(_EMERGENCY, language)


def connecting(language: str) -> str:
    return _pick(_CONNECTING, language)


def transfer_failed(language: str) -> str:
    return _pick(_TRANSFER_FAILED, language)


_CALLBACK_SAVED = {
    "bn": "ঠিক আছে, আমাদের স্টাফ আপনাকে ফোন করবেন।",
    "en": "All right, our staff will phone you back.",
}


def callback_saved(language: str) -> str:
    """Said only once a call-back request was saved."""
    return _pick(_CALLBACK_SAVED, language)


def sentence(kind: str, language: str, *, booking: bool = False) -> str:
    """What to say instead of a reply that failed with `kind`; `booking` for a turn inside a
    booking, a change or a tool's answer."""
    if booking and kind not in _OWN_KIND:
        return booking_sentence(language)
    if kind in ("fact", "unsupported"):
        return unsure(language)
    if kind == "medical":
        return _pick(settings.escalation.medical_refusal, language) or _pick(_NO_ADVICE, language)
    if kind in _FIXED:
        return _pick(_FIXED[kind], language)
    return _pick(_NOTHING, language)
