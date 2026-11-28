"""Who is in today: the model is told the date and each doctor's leave, and a reply that says a
doctor is in today must rest on that doctor sitting on today's weekday and not being away."""

from __future__ import annotations

from datetime import date

import pytest

from shefa.brain import engine
from shefa.brain.check import check_sentence
from shefa.brain.prompt import DIRECTORY_HEADER, compose
from shefa.brain.state import CallState
from shefa.clinic import default as clinic_default
from shefa.clinic.brief import directory_brief
from shefa.clinic.store import ClinicStore
from shefa.session.manager import CallSession

TODAY = date(2026, 11, 28)  # a Saturday
SATURDAY, SUNDAY, MONDAY = 5, 6, 0  # ClinicStore weekdays: Monday is 0


@pytest.fixture
def store(tmp_path):
    store = ClinicStore(tmp_path / "c.db")
    urology = store.add_department("Urology", "ইউরোলজি")
    molla = store.add_doctor("Molla", urology, name_bn="মোল্লা", profile={"designation": "Professor"})
    saha = store.add_doctor(
        "Saha", urology, name_bn="সাহা", profile={"designation": "Assistant Professor"}
    )
    bashar = store.add_doctor("Bashar", urology, name_bn="বাশার")
    store.add_schedule(molla, SATURDAY, "10:00", "13:00", 15)
    store.add_schedule(saha, SUNDAY, "17:00", "20:00", 15)
    store.add_schedule(bashar, SATURDAY, "16:00", "19:00", 15)
    store.add_schedule(bashar, MONDAY, "16:00", "19:00", 15)
    store.add_leave(bashar, "2026-11-28", "2026-11-29")
    store.add_leave(saha, "2026-11-01", "2026-11-03")  # over: never mentioned
    old = clinic_default._store
    clinic_default.set_default_clinic_store(store)
    yield store
    clinic_default.set_default_clinic_store(old)


def test_the_directory_says_who_is_on_leave_and_until_when(store):
    text = directory_brief(store, "bn", today=TODAY)
    bashar = next(line for line in text.splitlines() if "Bashar" in line)
    assert "on leave today, back after 2026-11-29" in bashar
    saha = next(line for line in text.splitlines() if "Saha" in line)
    assert "leave" not in saha
    assert "Professor" in next(line for line in text.splitlines() if "Molla" in line)


def test_a_leave_ahead_is_named_with_its_dates(store):
    text = directory_brief(store, "bn", today=date(2026, 11, 25))
    bashar = next(line for line in text.splitlines() if "Bashar" in line)
    assert "on leave 2026-11-28 to 2026-11-29" in bashar


def test_the_prompt_says_what_day_today_is(store):
    messages = compose(CallState(), {"prompt.persona": "P", "prompt.conduct": "C"}, [], "", [],
                       today=TODAY)  # fmt: skip
    assert "Today: Saturday 2026-11-28 (শনিবার)" in messages[0]["content"]


def _verdict(sentence: str, store: ClinicStore):
    directory = directory_brief(store, "bn", header=DIRECTORY_HEADER, today=TODAY)
    grounds = engine._grounds(
        CallSession(call_sid="today"), CallState(), [], directory, "ইউরোলজিতে আজ কে আছেন?", TODAY
    )
    return check_sentence(sentence, grounds, goal="information", language="bn")


@pytest.mark.parametrize(
    ("sentence", "ok"),
    [
        ("আজ ইউরোলজিতে প্রফেসর ডাক্তার মোল্লা আছেন।", True),
        ("আজ ডাক্তার সাহা বসবেন।", False),  # Saha sits on Sundays
        ("আজকে ডাক্তার বাশার আছেন।", False),  # Bashar sits Saturdays but is on leave today
        ("ডাক্তার সাহা আজ নেই, উনি রবিবার বসেন।", True),
        ("আজ শনিবার, ডাক্তার সাহা রবিবার বসেন।", True),
    ],
)
def test_a_doctor_in_today_rests_on_today_weekday_and_no_leave(store, sentence, ok):
    assert _verdict(sentence, store).ok is ok
