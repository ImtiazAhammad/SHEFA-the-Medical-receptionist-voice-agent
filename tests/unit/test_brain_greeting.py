"""The fixed greeting and the persona's name follow the persona's voice."""

from __future__ import annotations

import pytest

from shefa.brain.config import defaults
from shefa.brain.greeting import greeting, persona_name
from shefa.config.settings import settings

FEMALE_BN = "আসসালামু আলাইকুম, শেফা বলছিলাম, কীভাবে সহযোগিতা করতে পারি?"
MALE_BN = "আসসালামু আলাইকুম, শেফা ক্লিনিক থেকে শাফি বলছি, কীভাবে সহযোগিতা করতে পারি?"


@pytest.mark.parametrize(
    ("voice", "bn", "en", "name"),
    [
        ("female", FEMALE_BN, "Assalamu alaikum, this is Shefa speaking. How can I help you?",
         "শেফা"),
        ("male", MALE_BN, "Assalamu alaikum, this is Shafi from Shefa Clinic. How can I help you?",
         "শাফি"),
    ],
)  # fmt: skip
def test_the_greeting_and_the_name_follow_the_voice(monkeypatch, voice, bn, en, name):
    monkeypatch.setattr(settings.brain, "persona_voice", voice)
    assert greeting("bn") == bn
    assert greeting("en") == en
    assert greeting("xx") == en
    assert name in persona_name()
    assert name in defaults()["prompt.persona"]
    assert "{persona_name}" not in defaults()["prompt.persona"]


def test_the_greeting_announces_no_assistant_and_no_transcript():
    for line in (FEMALE_BN, MALE_BN):
        assert "স্বয়ংক্রিয়" not in line and "লিখে রাখা" not in line


def test_the_persona_is_a_person_with_no_sentence_or_question_limits():
    persona = defaults()["prompt.persona"]
    assert "front-desk officer" in persona
    for gone in ("one or two short sentences", "one question at a time"):
        assert gone not in persona


def test_the_conduct_holds_the_nine_donts():
    conduct = defaults()["prompt.conduct"]
    for rule in (
        "automated assistant",  # 1: truthful only when asked
        "disease",  # 2
        "medicine",  # 2
        "not in the directory or a tool result",  # 3
        "clearly agreed",  # 4
        "already told you",  # 5
        "how you work",  # 6
        "explicitly asks for English",  # 7
        "কার কাছে দেখাতে চান?",  # 8
        "just that part",  # 9
        "999",
    ):
        assert rule in conduct, rule
