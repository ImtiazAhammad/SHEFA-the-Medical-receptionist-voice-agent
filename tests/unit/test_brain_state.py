"""Call state: goal, mood and booking slots from the caller's words, by code rules."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import pytest

from shefa.brain.state import GOALS, MOODS, CallState, Cues, load, save, summary, track
from shefa.clinic import default as clinic_default
from shefa.clinic.store import ClinicStore
from shefa.models.base import Language
from shefa.session.manager import CallSession

TODAY = date(2026, 11, 25)  # a Wednesday


@pytest.fixture(autouse=True)
def clinic(tmp_path):
    store = ClinicStore(tmp_path / "c.db")
    cardio = store.add_department("Cardiology", "হৃদরোগ")
    medicine = store.add_department("Medicine", "মেডিসিন")
    store.add_doctor("Rahman", cardio, name_bn="রহমান")
    store.add_doctor("Hossain", medicine, name_bn="হোসেন")
    old = clinic_default._store
    clinic_default.set_default_clinic_store(store)
    yield store
    clinic_default.set_default_clinic_store(old)


def after(said: str, **kw) -> CallState:
    return track(CallState(), said, today=TODAY, **kw)


def test_the_names_the_later_tasks_rely_on():
    assert GOALS == (
        "information", "booking", "change", "lookup", "complaint", "small_talk", "unknown"
    )  # fmt: skip
    assert MOODS == ("calm", "anxious", "upset", "angry", "confused", "rushed", "chatty", "quiet")
    state = CallState()
    assert (state.goal, state.mood, state.language) == ("unknown", "calm", "bn")
    assert state.booking == {} and state.done == [] and state.pending is None
    assert (state.repeats, state.angry_turns, state.boundaries, state.turn) == (0, 0, 0, 0)
    assert state.last_offer == "" and state.asked_list is False
    assert Cues() == Cues(None, None, False)


@pytest.mark.parametrize(
    ("said", "goal"),
    [
        ("আমি একটা অ্যাপয়েন্টমেন্ট নিতে চাই", "booking"),
        ("I want to book an appointment with Dr Rahman", "booking"),
        ("আমার সিরিয়ালটা বাতিল করে দিন", "change"),
        ("please cancel it", "change"),
        ("can you reschedule to Friday", "change"),
        ("আমার সিরিয়াল কবে", "lookup"),
        ("when is my appointment", "lookup"),
        ("কবে আমার সিরিয়াল", "lookup"),
        ("আমি অভিযোগ করতে চাই", "complaint"),
        ("I want to complain about the wait", "complaint"),
        ("আমি রাগ করে বলছি, কেউ ধরেনি", "complaint"),
        ("ডাক্তারের ফি কত", "information"),
        ("what is the address", "information"),
        ("আপনাদের ঠিকানা কোথায়", "information"),
        ("is there a lab here", "information"),
        ("হ্যালো", "small_talk"),
        ("hello, how are you", "small_talk"),
        ("ধন্যবাদ", "small_talk"),
        ("hmm", "unknown"),
    ],
)
def test_the_goal_comes_from_what_the_caller_names(said, goal):
    assert after(said).goal == goal


def test_a_later_turn_moves_the_goal_only_when_it_names_a_new_one():
    state = after("ডাক্তারের ফি কত")
    assert state.goal == "information"
    state = track(state, "ঠিক আছে", today=TODAY)
    assert state.goal == "information"
    state = track(state, "বুক করে দিন", today=TODAY)
    assert state.goal == "booking"
    state = track(state, "ধন্যবাদ", today=TODAY)
    assert state.goal == "booking"  # chatter after a goal does not undo it


def test_the_doctor_date_time_and_period_are_picked_out():
    state = after("আমি ডাক্তার রহমানকে কাল বিকেল চারটায় দেখাতে চাই")
    assert state.booking["doctor"] == "Dr. Rahman"
    assert state.booking["doctor_id"] == "1"
    assert state.booking["date"] == "2026-11-26"
    assert state.booking["time"] == "16:00"
    assert state.booking["period"] == "14-18"


def test_a_doctor_said_in_english_is_found():
    assert after("book Dr Hossain please").booking["doctor"] == "Dr. Hossain"


def test_earlier_slots_are_kept_unless_a_new_one_is_given():
    state = after("ডাক্তার রহমান কাল")
    state = track(state, "বিকেল চারটায়", today=TODAY)
    assert state.booking["doctor"] == "Dr. Rahman"
    assert state.booking["date"] == "2026-11-26"
    assert state.booking["time"] == "16:00"
    state = track(state, "না, পরশু", today=TODAY)
    assert state.booking["date"] == "2026-11-27"
    assert state.booking["doctor"] == "Dr. Rahman"
    state = track(state, "ডাক্তার হোসেন", today=TODAY)
    assert state.booking["doctor"] == "Dr. Hossain"
    assert state.booking["doctor_id"] == "2"


def test_a_talkative_caller_giving_doctor_day_and_name_in_one_breath_keeps_all_three():
    state = after("আমার নাম করিম, আমি ডাক্তার রহমানকে কাল দেখাতে চাই")
    assert state.goal == "booking"
    assert state.booking["name"] == "করিম"
    assert state.booking["doctor"] == "Dr. Rahman"
    assert state.booking["date"] == "2026-11-26"
    state = after("my name is Karim Uddin and I need Dr Rahman tomorrow")
    assert state.booking["name"] == "Karim Uddin"
    assert state.booking["doctor"] == "Dr. Rahman"
    assert state.booking["date"] == "2026-11-26"


def test_a_word_that_is_no_name_gives_no_doctor():
    assert "doctor" not in after("আমি কাল আসতে চাই").booking


@pytest.mark.parametrize(
    ("said", "mood"),
    [
        ("এটা ফালতু সার্ভিস", "angry"),
        ("কী সার্ভিস আপনাদের", "angry"),
        ("this is ridiculous", "angry"),
        ("you are useless", "angry"),
        ("আমি বলছি কেউ ধরছে না!!", "angry"),
        ("আমার খুব ভয় লাগছে", "anxious"),
        ("মা-র জন্য চিন্তা হচ্ছে", "anxious"),
        ("I am so worried", "anxious"),
        ("he is scared", "anxious"),
        ("সে কান্না করছে", "upset"),
        ("আমার খুব কষ্ট হচ্ছে", "upset"),
        ("I am upset", "upset"),
        ("তাড়াতাড়ি একটা সিরিয়াল দিন", "rushed"),
        ("quick please", "rushed"),
        ("I'm in a hurry", "rushed"),
        ("ডাক্তার সাহেব কখন বসেন", "calm"),
    ],
)
def test_the_mood_comes_from_word_lists(said, mood):
    assert after(said).mood == mood


def test_anger_beats_worry_and_a_single_exclamation_is_not_anger():
    assert after("আমি ভয় পাচ্ছি, কী সার্ভিস").mood == "angry"
    assert after("ধন্যবাদ!").mood == "calm"


def test_a_caller_repeating_a_question_is_confused_and_counted():
    first = after("ডাক্তার রহমান কখন বসেন")
    again = track(first, "ডাক্তার রহমান কখন বসেন", previous="ডাক্তার রহমান কখন বসেন", today=TODAY)
    assert again.mood == "confused" and again.repeats == 1
    third = track(again, "ডাক্তার রহমান কখন বসেন?", previous="ডাক্তার রহমান কখন বসেন", today=TODAY)
    assert third.repeats == 2
    other = track(third, "ফি কত", previous="ডাক্তার রহমান কখন বসেন", today=TODAY)
    assert other.mood != "confused" and other.repeats == 2


def test_a_long_talk_is_chatty():
    said = " ".join(["আমার"] * 45)
    assert after(said).mood == "chatty"
    assert after(" ".join(["আমার"] * 40)).mood != "chatty"


def test_two_short_turns_in_a_row_are_quiet():
    assert after("জি", previous="হ্যাঁ").mood == "quiet"
    assert after("জি", previous="আমি ডাক্তার রহমানকে দেখাতে চাই").mood == "calm"
    assert after("জি").mood == "calm"  # nothing before it to be quiet against


def test_a_loud_voice_turns_calm_into_upset_but_not_other_moods():
    assert after("ডাক্তার সাহেব কখন বসেন", cues=Cues(loudness_ratio=1.5)).mood == "upset"
    assert after("ডাক্তার সাহেব কখন বসেন", cues=Cues(loudness_ratio=1.2)).mood == "calm"
    assert after("তাড়াতাড়ি", cues=Cues(loudness_ratio=2.0)).mood == "rushed"
    assert after("ডাক্তার সাহেব কখন বসেন", cues=Cues()).mood == "calm"


def test_angry_turns_count_only_consecutive_angry_turns():
    state = after("এটা ফালতু")
    assert state.angry_turns == 1
    state = track(state, "বাজে সার্ভিস", today=TODAY)
    assert state.angry_turns == 2
    state = track(state, "ঠিক আছে বলুন", today=TODAY)
    assert state.angry_turns == 0


@pytest.mark.parametrize(
    "said",
    ["সব ডাক্তার কারা", "কোন কোন ডাক্তার আছেন", "কী কী টেস্ট হয়", "list the doctors", "all the doctors"],
)
def test_asking_for_a_list_holds_for_that_turn_only(said):
    state = after(said)
    assert state.asked_list is True
    # the next turn asks for no list, so the two-sentence limit applies again
    assert track(state, "ঠিক আছে", today=TODAY).asked_list is False


def test_no_list_word_leaves_it_unset():
    assert after("ডাক্তার রহমান কখন বসেন").asked_list is False


def test_the_call_stays_in_bangla_while_the_caller_speaks_english():
    state = after("I want to see a doctor tomorrow")
    assert (state.turn, state.language) == (1, "bn")
    state = track(state, "Can you tell me the fee please", today=TODAY)
    assert (state.turn, state.language) == (2, "bn")


@pytest.mark.parametrize(
    "asked",
    ["please speak in English", "Can you talk English?", "ইংরেজিতে বলুন", "ইংলিশে কথা বলেন প্লিজ"],
)
def test_english_only_when_the_caller_asks_for_it_and_bangla_again_on_request(asked):
    state = after(asked)
    assert state.language == "en"
    state = track(state, "what is the fee", today=TODAY)
    assert state.language == "en"  # it stays English until asked back
    state = track(state, "বাংলায় বলুন", today=TODAY)
    assert state.language == "bn"


def test_the_problem_and_the_patient_are_remembered():
    state = after("আচ্ছা আমার বাসার এক ফিমেল ফ্যামিলি মেম্বারের প্রসাবে জ্বালা পোড়া আমি কোন বিভাগে দেখাইতে পারি")
    assert "প্রসাবে জ্বালা পোড়া" in state.problem
    assert "ফ্যামিলি মেম্বার" in state.patient
    later = track(state, "ইউরোলজি বিভাগে দেখাইতে চাই", today=TODAY)
    assert later.problem == state.problem  # the first description is kept
    known = summary(later)
    assert "Problem:" in known and "প্রসাবে জ্বালা পোড়া" in known
    assert "Patient:" in known


@pytest.mark.parametrize(
    ("said", "patient"),
    [
        ("আমার মায়ের হাঁটুতে ব্যথা", "মা"),
        ("my son has a fever", "son"),
        ("আমার জ্বর", ""),
    ],
)
def test_who_the_patient_is(said, patient):
    state = after(said)
    assert (patient in state.patient) if patient else state.patient == ""
    assert state.problem


def test_track_does_not_mutate_its_input():
    state = CallState(booking={"doctor": "Dr. Hossain"}, done=[{"kind": "booked"}])
    before = replace(state, booking=dict(state.booking), done=[dict(d) for d in state.done])
    new = track(state, "ডাক্তার রহমান কাল, আমার নাম করিম", today=TODAY)
    assert state == before
    assert new is not state
    assert new.booking is not state.booking and new.done is not state.done
    new.booking["x"] = "y"
    new.done.append({})
    assert state == before


def test_summary_says_what_is_known_in_one_line():
    assert summary(CallState()) == ""
    state = CallState(booking={"doctor": "Dr. Rahman", "date": "2026-11-29"})
    assert summary(state) == "Booking so far: doctor Dr. Rahman, date 2026-11-29."
    state.done.append(
        {"kind": "booked", "doctor": "Dr. Rahman", "date": "2026-11-29", "time": "18:00"}
    )
    assert summary(state) == (
        "Booking so far: doctor Dr. Rahman, date 2026-11-29. "
        "Done: booked Dr. Rahman 2026-11-29 18:00."
    )
    only_done = CallState(
        done=[{"kind": "cancelled", "doctor": "Dr. Hossain", "date": "2026-11-30"}]
    )
    assert summary(only_done) == "Done: cancelled Dr. Hossain 2026-11-30."


def test_save_and_load_round_trip_through_plain_json():
    session = CallSession(call_sid="S1", language=Language.BANGLA)
    assert load(session) == CallState()
    state = after("আমার নাম করিম, ডাক্তার রহমান কাল", cues=Cues(loudness_ratio=1.0))
    state.pending = {"action": "book", "slots": {"time": "16:00"}}
    state.done.append({"kind": "booked", "doctor": "Dr. Rahman"})
    save(session, state)
    json.dumps(session.metadata)  # must not raise: sessions are persisted
    assert isinstance(session.metadata["brain"], dict)
    assert load(session) == state


def test_load_ignores_unknown_or_broken_stored_state():
    session = CallSession(call_sid="S2")
    session.metadata["brain"] = {"goal": "booking", "mood": "angry", "future_field": 1}
    state = load(session)
    assert (state.goal, state.mood) == ("booking", "angry")
    session.metadata["brain"] = "garbage"
    assert load(session) == CallState()


def test_an_information_question_does_not_pull_a_booking_off_its_goal():
    state = after("আমি ডাক্তার রহমানকে কাল দেখাতে চাই")
    assert state.goal == "booking"
    state = track(state, "ফি কত?", today=TODAY)
    assert state.goal == "booking"
    assert state.booking["doctor"] == "Dr. Rahman" and state.booking["date"] == "2026-11-26"


@pytest.mark.parametrize("first", ["আমার সিরিয়ালটা বাতিল করে দিন", "আমি অভিযোগ করতে চাই"])
def test_other_set_goals_also_hold_against_an_information_question(first):
    state = after(first)
    assert track(state, "ফি কত?", today=TODAY).goal == state.goal


def test_an_unknown_or_small_talk_caller_asking_about_fees_becomes_information():
    assert after("ফি কত?").goal == "information"
    greeted = after("হ্যালো")
    assert greeted.goal == "small_talk"
    assert track(greeted, "ফি কত?", today=TODAY).goal == "information"


def test_set_goals_still_move_to_each_other_when_named():
    state = after("আমি একটা অ্যাপয়েন্টমেন্ট নিতে চাই")
    state = track(state, "না, বাতিল করুন", today=TODAY)
    assert state.goal == "change"
    assert track(state, "আমার সিরিয়াল কবে", today=TODAY).goal == "lookup"


def test_a_lone_yes_said_twice_is_an_answer_not_a_repeat():
    state = track(CallState(), "হ্যাঁ", previous="হ্যাঁ", today=TODAY)
    assert state.mood != "confused" and state.repeats == 0


def test_bangla_vowel_signs_and_hasanta_survive_the_repeat_check():
    from shefa.brain.state import _norm

    assert _norm("ডাক্তার রহমান কখন বসেন?") == "ডাক্তার রহমান কখন বসেন"
    assert _norm("হ্যাঁ!") == "হ্যাঁ"


def test_two_different_bangla_questions_are_not_a_repeat():
    # Before the fix both were cut to the same scraps of letters and looked alike.
    state = track(CallState(), "ডাক্তার রহমান কখন বসেন", previous="ডাক্তার হোসেন কোথায় বসেন", today=TODAY)
    assert state.mood != "confused" and state.repeats == 0
    state = track(CallState(), "ফি কত", previous="ফি কখন", today=TODAY)
    assert state.mood != "confused"


def test_a_repeated_bangla_question_is_still_a_repeat():
    state = track(CallState(), "ডাক্তার রহমান কখন বসেন?", previous="ডাক্তার রহমান কখন বসেন", today=TODAY)
    assert state.mood == "confused" and state.repeats == 1


def test_doctor_named_is_public_and_the_old_name_still_works():
    from shefa.brain import state as state_module

    assert state_module.doctor_named is state_module._doctor_named


# --- Task 7b fix round 1: a department named in a question is a question --------------------------


@pytest.fixture
def example_clinic():
    from pathlib import Path

    from shefa.clinic import default_clinic_store
    from shefa.clinic.loader import import_directory_file

    root = Path(__file__).resolve().parents[2]
    import_directory_file(default_clinic_store(), root / "configs" / "clinic.example.yaml")


@pytest.mark.parametrize(
    "said",
    [
        "Which days does the child specialist see patients?",  # e-days
        "শিশু ডাক্তার কোন কোন দিন বসেন?",
        "When does the cardiology doctor sit?",
    ],
)
def test_a_department_named_in_a_question_stays_information(said, example_clinic):
    assert track(CallState(), said, today=date(2026, 11, 28)).goal == "information"


@pytest.mark.parametrize(
    "said",
    [
        "শিশু ডাক্তার দেখাতে চাই",
        "I want to book the child specialist on Monday",
        "শিশু ডাক্তার দেখাতে চাই, কবে আসব?",
    ],
)
def test_a_department_with_a_booking_verb_is_still_booking(said, example_clinic):
    assert track(CallState(), said, today=date(2026, 11, 28)).goal == "booking"


def test_a_need_without_a_booking_verb_is_left_to_the_router(example_clinic):
    # Round 4: the words give booking only on an explicit booking verb. A wrong "booking" lets a
    # push be spoken; a wrong "information" only drops one sentence, and the engine waits for
    # the router's goal before it drops a push (test_brain_engine).
    said = "I need the heart doctor tomorrow, is that ok?"
    assert track(CallState(), said, today=date(2026, 11, 28)).goal == "information"


@pytest.mark.parametrize(
    "said",
    [
        "I want to know which days the heart doctor sits.",
        "আমি জানতে চাই হৃদরোগের ডাক্তার কবে বসেন।",
        "I'd like to ask about Dr Rahman's fee.",
        "I want the child doctor's schedule.",  # N4
        "I need the heart doctor's days.",  # N4
        "I need the heart doctor.",
        "আমার একজন হৃদরোগের ডাক্তার লাগবে।",
    ],
)
def test_wanting_to_know_is_information(said, example_clinic):
    assert track(CallState(), said, today=date(2026, 11, 28)).goal == "information"


# --- a patient's name is a name, never a doctor (2026-11-30 replays) ------------------------------


@pytest.fixture
def shefa_clinic():
    from shefa.clinic import default_clinic_store
    from shefa.clinic.loader import import_directory_file
    from shefa.collector.live import SANDBOX_CLINIC

    import_directory_file(default_clinic_store(), SANDBOX_CLINIC)


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("রোগীর নাম সালেহা বেগম", "সালেহা বেগম"),  # Dr Rokeya Begum is in the directory
        ("নাম মিতু আক্তার", "মিতু আক্তার"),  # and Dr Nasrin Akter
        ("জি, নাম হলো মিতু আক্তার", "মিতু আক্তার"),
        ("পেশেন্টের নাম রাশেদ", "রাশেদ"),
        ("মায়ের নাম সালেহা বেগম", "সালেহা বেগম"),
        ("আমার বাবার নাম আব্দুল হাই", "আব্দুল হাই"),
    ],
)
def test_a_patients_name_is_taken_and_never_read_as_a_doctor(said, name, shefa_clinic):
    state = after(said)
    assert state.booking.get("name") == name
    assert "doctor" not in state.booking and "doctor_id" not in state.booking


def test_a_doctor_named_beside_the_patients_name_is_still_the_doctor(shefa_clinic):
    state = after("রোগীর নাম সালেহা বেগম, ডাক্তার রোকেয়া বেগমের কাছে দেখাতে চাই")
    assert state.booking["name"] == "সালেহা বেগম"
    assert state.booking["doctor"] == "Dr. Rokeya Begum"


@pytest.mark.parametrize(
    "said",
    ["নাম কী বলতে হবে?", "ডাক্তারের নাম রহমান", "নাম মনে নেই", "নাম বলুন", "আপনার নাম কী?"],
)
def test_words_about_a_name_are_no_patients_name(said, shefa_clinic):
    assert "name" not in after(said).booking


def test_a_new_department_replaces_a_doctor_from_another(shefa_clinic):
    state = after("ডাক্তার শহিদুল মোল্লার কাছে দেখাতে চাই")
    assert state.booking["doctor"] == "Dr. Shahidul Molla"
    state = track(state, "না, গাইনি ডাক্তার দেখাবো", today=TODAY)
    assert state.booking["department"] == "Obstetrics & Gynaecology"
    assert "doctor" not in state.booking and "doctor_id" not in state.booking


def test_the_doctors_own_department_keeps_the_doctor(shefa_clinic):
    state = after("ডাক্তার শহিদুল মোল্লার কাছে দেখাতে চাই")
    state = track(state, "উনি তো ইউরোলজির ডাক্তার, তাই না?", today=TODAY)
    assert state.booking["doctor"] == "Dr. Shahidul Molla"


@pytest.mark.parametrize(
    "said", ["যেকোনো ডাক্তার হলেই হবে", "যে কোনো ডাক্তার", "সবচেয়ে আগে যার কাছে পাওয়া যায়", "anyone is fine",
            "মেডিসিনের যে কেউ হলেই হবে"]
)
def test_anyone_will_do_is_kept(said, shefa_clinic):
    assert after(said).booking.get("anyone") == "yes"


@pytest.mark.parametrize(
    ("said", "department"),
    [
        ("গাইনি ডাক্তার দেখাতে চাই", "Obstetrics & Gynaecology"),
        ("আমার মায়ের হাঁটুতে ব্যথা, একটা সিরিয়াল দিতে চাই", "Orthopaedics"),
        ("প্রেগনেন্সি চেকআপের জন্য একজন লেডি ডাক্তার লাগবে, কে আছেন?", "Obstetrics & Gynaecology"),
    ],
)
def test_the_department_the_caller_needs_is_kept(said, department, shefa_clinic):
    assert after(said).booking.get("department") == department


def test_a_problem_two_departments_see_names_neither(shefa_clinic):
    # Medicine and Urology both list burning urination: the model asks, code does not guess.
    assert "department" not in after("প্রসাবে জ্বালা পোড়া হচ্ছে").booking


def test_a_named_doctor_leaves_no_department(shefa_clinic):
    assert "department" not in after("ডাক্তার রোকেয়া বেগমের কাছে দেখাতে চাই").booking


# --- the caller picks one of the times just offered ----------------------------------------------

OFFERED = [
    "imran hossain|2026-12-01|17:00",
    "imran hossain|2026-12-01|17:15",
    "rafiqul islam|2026-12-01|17:00",
    "rafiqul islam|2026-12-01|17:30",
]


def test_a_doctor_and_a_bare_hour_pick_one_offered_slot(shefa_clinic):
    from shefa.brain.state import take_pick

    state = after("ইমরান সাহেবের কাছে পাঁচটায় দিন")
    take_pick(state, "ইমরান সাহেবের কাছে পাঁচটায় দিন", OFFERED)
    assert state.booking["doctor"] == "Dr. Imran Hossain"
    assert (state.booking["date"], state.booking["time"]) == ("2026-12-01", "17:00")


def test_a_time_only_one_doctor_has_picks_that_doctor(shefa_clinic):
    from shefa.brain.state import take_pick

    state = after("সাড়ে পাঁচটারটা দিন")
    take_pick(state, "সাড়ে পাঁচটারটা দিন", OFFERED)
    assert state.booking["doctor"] == "Dr. Rafiqul Islam" and state.booking["time"] == "17:30"


def test_a_pick_two_slots_fit_settles_nothing(shefa_clinic):
    from shefa.brain.state import take_pick

    state = after("পাঁচটায় দিন")
    take_pick(state, "পাঁচটায় দিন", OFFERED)
    assert "time" not in state.booking and "doctor" not in state.booking


def test_a_common_surname_alone_names_no_doctor(shefa_clinic):
    # "বেগম" is half the women in the country, not Dr Rokeya Begum.
    assert "doctor" not in after("রোগী সালেহা বেগম, বয়স ষাট").booking
    assert after("রোকেয়া বেগম ম্যাডামের কাছে দেখাবো").booking["doctor"] == "Dr. Rokeya Begum"
    assert after("ডাক্তার বেগমের কাছে দেখাবো").booking["doctor"] == "Dr. Rokeya Begum"


def test_go_ahead_after_a_recommended_doctor_takes_that_doctor(shefa_clinic):
    from shefa.brain.state import take_offer

    state = after("জি দিয়ে দেন")
    offer = "মঙ্গলবার ডাক্তার রফিকুল ইসলামের সাথে দেখা করতে পারেন।"
    take_offer(state, offer, "জি দিয়ে দেন", TODAY)
    assert state.booking["doctor"] == "Dr. Rafiqul Islam"


def test_a_plain_ok_to_a_statement_takes_nothing(shefa_clinic):
    from shefa.brain.state import take_offer

    state = after("জি")
    take_offer(state, "ডাক্তার রফিকুল ইসলাম মঙ্গলবার বসেন।", "জি", TODAY)
    assert "doctor" not in state.booking


def test_a_go_ahead_to_a_statement_never_takes_its_day(shefa_clinic):
    # "জি দেন" to the model's wrong "আজ" kept the caller's "কাল" out (2026-11-30 rerun).
    from shefa.brain.state import take_offer

    state = after("কাল সকালে নাক কান গলার ডাক্তার দেখাতে চাই")
    take_offer(state, "ডাক্তার জাহাঙ্গীর কবির আজ সকালে বসেন।", "জি দেন", TODAY)
    assert state.booking["date"] == "2026-11-26"  # TODAY is the 25th
    assert state.booking["doctor"] == "Dr. Jahangir Kabir"


def test_a_go_ahead_to_one_doctors_times_takes_the_earliest(shefa_clinic):
    from shefa.brain.state import take_pick

    offered = ["nasrin akter|2026-11-30|10:15", "nasrin akter|2026-11-30|10:00"]
    state = after("ঠিক আছে ওইটাই দেন")
    reply = "ডাক্তার নাসরিন আক্তার সকাল দশটা আর সোয়া দশটায় ফাঁকা।"
    take_pick(state, reply, offered, first=True)
    assert state.booking["time"] == "10:00" and state.booking["date"] == "2026-11-30"


@pytest.mark.parametrize(
    ("said", "agreed"),
    [
        ("জি দিন", True), ("দিয়ে দিন", True), ("সিরিয়াল দিন", True), ("ঠিক আছে ওইটাই দেন", True),
        ("কোন দিন বসেন?", False), ("অন্য দিন হবে?", False), ("দুই দিন পরে আসব", False),
        ("দিনে কয়জন দেখেন", False), ("ওই দিন", False),
    ],
)  # fmt: skip
def test_din_is_a_go_ahead_only_as_one(said, agreed):
    from shefa.brain.state import agrees

    assert agrees(said) is agreed


@pytest.mark.parametrize("said", ["ডাক্তারের ফি কত টাকা?", "ডাক্তার কত টাকা নেন?"])
def test_taka_is_not_tika(said, shefa_clinic):
    assert "department" not in after(said).booking


def test_a_childs_vaccine_is_still_paediatrics(shefa_clinic):
    assert after("বাচ্চার টিকার জন্য ডাক্তার লাগবে").booking["department"] == "Paediatrics"
