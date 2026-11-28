"""The call's first words, and who is speaking them.

A front-desk officer picks up with the same short line every time: a salaam, who they are, and
an offer to help. There is nothing for a model to decide before the caller has spoken, so the
greeting is fixed text, chosen by the persona's voice (`brain.persona_voice`): SHEFA for a
woman's voice, SHAFI for a man's. It does not announce an assistant or a transcript: the caller
is told the truth when they ask, and the collector's consent page covers the recording.

The goodbye is the model's own, like every other reply (the end_call tool hands it a note).
"""

from __future__ import annotations

from shefa.config.settings import settings

_GREETINGS = {
    "female": {
        "bn": "আসসালামু আলাইকুম, শেফা বলছিলাম, কীভাবে সহযোগিতা করতে পারি?",
        "en": "Assalamu alaikum, this is Shefa speaking. How can I help you?",
    },
    "male": {
        "bn": "আসসালামু আলাইকুম, শেফা ক্লিনিক থেকে শাফি বলছি, কীভাবে সহযোগিতা করতে পারি?",
        "en": "Assalamu alaikum, this is Shafi from Shefa Clinic. How can I help you?",
    },
}
_NAMES = {"female": "শেফা (SHEFA)", "male": "শাফি (SHAFI)"}


def persona_name() -> str:
    """The persona's name for the prompt: 'শেফা (SHEFA)' or 'শাফি (SHAFI)'."""
    return _NAMES[settings.brain.persona_voice]


def greeting(language: str) -> str:
    """The fixed opening line for the persona's voice, in the call's language."""
    lines = _GREETINGS[settings.brain.persona_voice]
    return lines.get(language) or lines["en"]
