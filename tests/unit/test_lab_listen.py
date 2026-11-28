"""`shefa lab listen`: replayed calls written as audio and transcripts, regressions flagged."""

from __future__ import annotations

import asyncio
import wave
from datetime import date

import pytest

from shefa.clinic import default as clinic_default
from shefa.clinic.loader import import_directory_file
from shefa.clinic.store import ClinicStore
from shefa.collector.live import SANDBOX_CLINIC
from shefa.lab import listen
from shefa.lab.listen import Replay

TODAY = date(2026, 11, 28)


@pytest.fixture(autouse=True)
def shefa_clinic(tmp_path):
    store = ClinicStore(tmp_path / "clinic.db")
    import_directory_file(store, SANDBOX_CLINIC)
    old = clinic_default._store
    clinic_default.set_default_clinic_store(store)
    yield store
    clinic_default.set_default_clinic_store(old)


class Agent:
    """Answers each line from a script; the call ends when `ends` is reached."""

    def __init__(self, replies: list[str], ends: int | None = None) -> None:
        self.replies, self.ends, self.seen = list(replies), ends, []

    async def __call__(self, call_sid: str, text: str) -> dict:
        self.seen.append((call_sid, text))
        out = {"reply": self.replies.pop(0), "greeting": "আসসালামু আলাইকুম।"}
        if self.ends is not None and len(self.seen) >= self.ends:
            out["state"] = "completed"
        return out


async def silence(text: str, language: str):
    return b"\x00\x00" * 160, 16000


def test_the_replay_file_loads_and_holds_the_founders_call():
    replays = listen.load_replays()
    assert len(replays) >= 25
    first = replays[0]
    assert first.slug == "burning-urination-2026-11-28"
    assert "প্রসাবে জ্বালা পোড়া" in first.turns[0]


def test_two_replays_with_one_slug_are_refused(tmp_path):
    path = tmp_path / "r.yaml"
    path.write_text("calls:\n- {slug: a, turns: [x]}\n- {slug: a, turns: [y]}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="slug"):
        listen.load_replays(path)


def test_each_call_is_written_as_audio_a_transcript_and_a_page(tmp_path):
    replays = [
        Replay("one", "First call", ("ডাক্তার মোল্লা কবে বসেন?", "ধন্যবাদ")),
        Replay("two", "Second call", ("ফি কত?",)),
    ]
    agent = Agent(["উনি শনিবার বসেন।", "ভালো থাকবেন।", "ফি ১৫০০ টাকা।"])
    run = listen.run_listening(replays, tmp_path, agent=agent, voice=silence, today=TODAY)
    calls = asyncio.run(run)
    assert [len(c.turns) for c in calls] == [2, 1]
    assert agent.seen[0][0] != agent.seen[2][0]  # each replay is its own call
    with wave.open(str(tmp_path / "01-one" / "01.wav")) as audio:
        assert (audio.getframerate(), audio.getnchannels()) == (16000, 1)
    assert (tmp_path / "01-one" / "00.wav").exists()  # the greeting
    transcript = (tmp_path / "01-one.md").read_text(encoding="utf-8")
    assert "Caller: ডাক্তার মোল্লা কবে বসেন?" in transcript
    assert transcript.count("verdict: ") == 2
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert 'src="01-one/01.wav"' in page and "উনি শনিবার বসেন।" in page


def test_a_call_that_ends_stops_its_replay(tmp_path):
    agent = Agent(["ভালো থাকবেন।", "unused"], ends=1)
    calls = asyncio.run(
        listen.run_listening([Replay("x", "x", ("রাখছি", "আর একটা কথা"))], tmp_path, agent=agent,
                        voice=None, today=TODAY)
    )  # fmt: skip
    assert len(calls[0].turns) == 1 and calls[0].turns[0].audio == ""


def test_a_broken_call_is_reported_and_the_rest_still_run(tmp_path):
    async def broken(call_sid, text):
        raise ConnectionError("vLLM is down")

    calls = asyncio.run(
        listen.run_listening([Replay("x", "x", ("হ্যালো",))], tmp_path, agent=broken, voice=None,
                        today=TODAY)
    )  # fmt: skip
    assert calls[0].error == "ConnectionError: vLLM is down"
    assert "ERROR: ConnectionError" in (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "ERROR: ConnectionError" in (tmp_path / "01-x.md").read_text(encoding="utf-8")


def test_a_voice_that_fails_leaves_the_reply_without_audio(tmp_path):
    async def mute(text, language):
        return None

    calls = asyncio.run(
        listen.run_listening([Replay("x", "x", ("ফি কত?",))], tmp_path, agent=Agent(["ফি ৭০০ টাকা।"]),
                        voice=mute, today=TODAY)
    )  # fmt: skip
    assert calls[0].turns[0].audio == "" and calls[0].greeting_audio == ""


@pytest.mark.parametrize(
    ("caller_before", "reply", "flag"),
    [
        ("ইউরোলজি বিভাগে ডাক্তার মোল্লার কাছে দেখাতে চাই", "কোন ডাক্তার দেখাবেন?", "doctor"),
        ("কাল আসতে চাই", "কবে আসতে চান?", "day"),
        ("আমার জ্বর", "আপনার সমস্যা কী?", "problem"),
        ("হ্যালো", "Dr Molla sits on Saturday and Monday.", "English"),
        ("হ্যালো", "বিকেল পাঁচটা ত্রিশ মিনিটে সময় আছে।", "minutes"),
        ("হ্যালো", "অ্যাপয়েন্টমেন্ট করে দেব?", "stock phrase"),
    ],
)
def test_a_regression_is_flagged_for_the_listener(caller_before, reply, flag):
    from shefa.brain.state import CallState, track

    known = track(CallState(), caller_before, today=TODAY)
    assert any(flag in f for f in listen.flags(reply, known))


def test_a_good_reply_is_not_flagged():
    from shefa.brain.state import CallState, track

    known = track(CallState(), "ডাক্তার মোল্লার কাছে কাল দেখাতে চাই, আমার জ্বর", today=TODAY)
    assert listen.flags("জি, কাল সকাল সাড়ে দশটায় ডাক্তার মোল্লার সিরিয়াল আছে, দিয়ে দেব?", known) == []


# --- the command ------------------------------------------------------------------------------


def test_the_command_replays_the_chosen_calls(tmp_path, monkeypatch, capsys):
    from shefa import cli

    seen = {}

    async def fake_listen(replays, out_dir, *, with_voice):
        seen.update(slugs=[r.slug for r in replays], out=out_dir, voice=with_voice)
        return [listen.Call(replays[0], turns=[listen.Turn("x", "y", flags=["f"])], error="")]

    monkeypatch.setattr(listen, "listen", fake_listen)
    out = tmp_path / "out"
    code = cli.main(["lab", "listen", "--out", str(out), "--only", "are-you-human", "--no-voice"])
    assert code == 0
    assert seen == {"slugs": ["are-you-human"], "out": out, "voice": False}
    assert "1 calls replayed, 1 replies flagged, 0 broken." in capsys.readouterr().out


def test_the_command_refuses_an_unknown_slug_or_a_bad_file(tmp_path, capsys):
    from shefa import cli

    assert cli.main(["lab", "listen", "--out", str(tmp_path), "--only", "nope"]) == 2
    assert "Unknown replay" in capsys.readouterr().err
    missing = tmp_path / "missing.yaml"
    assert cli.main(["lab", "listen", "--out", str(tmp_path), "--replays", str(missing)]) == 2
    assert "Cannot read" in capsys.readouterr().err
