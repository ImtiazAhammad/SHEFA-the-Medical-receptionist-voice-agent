"""Replayed calls for the founder's ear: `shefa lab listen`.

Whether SHEFA sounds like a well-groomed receptionist is judged by listening, not by a score. This
plays scripted caller lines (`configs/lab/human-replays.yaml`) through the same path the
collector's live calls take (`VoicePipeline.handle_text`, the brain, the real model), against a
throwaway copy of the fictional শেফা ক্লিনিক, and writes what SHEFA said as audio, one file per
reply, with a page to listen from (`index.html`) and a transcript per call with an empty
`verdict:` line under each reply for marking.

A few regressions are flagged on the page, never as a pass or fail: a question about something
the caller already said, an English reply on a Bangla call, a clock read in minutes
("ত্রিশ মিনিট"), a stock phrase the conduct rules out. Nothing here opens production's stores.
"""

from __future__ import annotations

import html
import re
import tempfile
import wave
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from shefa.brain.state import CallState, track

if TYPE_CHECKING:
    from datetime import date

Agent = Callable[[str, str], Awaitable[dict[str, Any]]]
# text, language -> (16-bit mono PCM, sample rate), or None when the voice failed
Voice = Callable[[str, str], Awaitable[tuple[bytes, int] | None]]

REPLAYS = Path(__file__).resolve().parents[3] / "configs" / "lab" / "human-replays.yaml"


@dataclass(frozen=True)
class Replay:
    slug: str
    title: str
    turns: tuple[str, ...]


@dataclass
class Turn:
    said: str
    reply: str
    audio: str = ""
    flags: list[str] = field(default_factory=list)


@dataclass
class Call:
    replay: Replay
    greeting: str = ""
    greeting_audio: str = ""
    turns: list[Turn] = field(default_factory=list)
    error: str = ""


def load_replays(path: Path | str = REPLAYS) -> list[Replay]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    replays = [
        Replay(str(c["slug"]), str(c.get("title") or c["slug"]), tuple(str(t) for t in c["turns"]))
        for c in data.get("calls", [])
    ]
    slugs = [r.slug for r in replays]
    if len(set(slugs)) != len(slugs):
        raise ValueError("two replays share a slug")
    return replays


# --- the regressions flagged on the page ----------------------------------------------------------

_ASKS_DOCTOR = re.compile(r"কোন ডাক্তার|কার কাছে|কোন বিভাগ|কোন ডিপার্টমেন্ট")
_ASKS_DAY = re.compile(r"কবে আসতে|কোন দিন|কোন তারিখ")
_ASKS_PROBLEM = re.compile(r"সমস্যা(?:টা|টি)?\s*(?:কী|কি|বলুন|বলবেন|বলতে)")
_MINUTES = re.compile(r"(?:পনেরো|ত্রিশ|পঁয়তাল্লিশ)\s*মিনিট")
_STOCK = ("অ্যাপয়েন্টমেন্ট করে দেব?", "কার কাছে দেখাতে চান?", "কবে আসতে চান?")
_BANGLA = re.compile("[ঀ-৿]")
_LATIN = re.compile(r"[A-Za-z]")


def flags(reply: str, known: CallState) -> list[str]:
    """What in this reply a listener should look at, given what the caller had said before."""
    found = []
    if (known.booking.get("doctor") or known.booking.get("doctor_id")) and _ASKS_DOCTOR.search(
        reply
    ):
        found.append("asks for a doctor or department the caller already named")
    if known.booking.get("date") and _ASKS_DAY.search(reply):
        found.append("asks for a day the caller already gave")
    if known.problem and _ASKS_PROBLEM.search(reply):
        found.append("asks for the problem the caller already described")
    if known.language == "bn" and len(_LATIN.findall(reply)) > len(_BANGLA.findall(reply)):
        found.append("answers in English on a Bangla call")
    if _MINUTES.search(reply):
        found.append("reads a clock in minutes")
    found.extend(f"stock phrase: {phrase}" for phrase in _STOCK if phrase in reply)
    return found


# --- running the calls ---------------------------------------------------------------------------


def _write_wav(path: Path, audio: tuple[bytes, int]) -> None:
    pcm, rate = audio
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)


async def _spoken(voice: Voice | None, text: str, path: Path) -> str:
    """The reply as a WAV file next to the page; '' when there is no voice or it failed."""
    if voice is None or not text.strip():
        return ""
    audio = await voice(text, "bn" if _BANGLA.search(text) else "en")
    if audio is None:
        return ""
    _write_wav(path, audio)
    return path.name


async def play(
    replay: Replay, number: int, agent: Agent, voice: Voice | None, out_dir: Path, today: date
) -> Call:
    """One replayed call: each caller line through the agent, until the call ends."""
    call = Call(replay)
    folder = out_dir / f"{number:02d}-{replay.slug}"
    folder.mkdir(parents=True, exist_ok=True)
    known = CallState()
    call_sid = f"listen-{number:02d}-{replay.slug}"
    try:
        for index, said in enumerate(replay.turns, 1):
            out = await agent(call_sid, said)
            if index == 1:
                call.greeting = str(out.get("greeting") or "")
                call.greeting_audio = await _spoken(voice, call.greeting, folder / "00.wav")
            reply = str(out.get("reply") or "")
            turn = Turn(said, reply, flags=flags(reply, known))
            known = track(known, said, today=today)
            turn.audio = await _spoken(voice, reply, folder / f"{index:02d}.wav")
            call.turns.append(turn)
            if out.get("state", "active") != "active":
                break
    except Exception as error:  # noqa: BLE001 - one broken call never stops the rest
        call.error = f"{type(error).__name__}: {error}"
    return call


# --- the page and the transcripts ---------------------------------------------------------------


def _transcript(call: Call) -> str:
    lines = [f"# {call.replay.title}", "", f"SHEFA: {call.greeting}", ""]
    for turn in call.turns:
        lines += [f"Caller: {turn.said}", f"SHEFA: {turn.reply}"]
        lines += [f"  flag: {flag}" for flag in turn.flags]
        lines += ["verdict: ", ""]
    if call.error:
        lines.append(f"ERROR: {call.error}")
    return "\n".join(lines) + "\n"


def _audio_tag(folder: str, name: str) -> str:
    return f'<audio controls preload="none" src="{folder}/{name}"></audio>' if name else ""


def _page(calls: list[Call]) -> str:
    flagged = sum(1 for call in calls for turn in call.turns if turn.flags)
    rows = []
    for number, call in enumerate(calls, 1):
        folder = f"{number:02d}-{call.replay.slug}"
        rows.append(f"<section><h2>{number}. {html.escape(call.replay.title)}</h2>")
        rows.append(
            f'<p class="shefa">{html.escape(call.greeting)} '
            f"{_audio_tag(folder, call.greeting_audio)}</p>"
        )
        for turn in call.turns:
            rows.append(f'<p class="caller">{html.escape(turn.said)}</p>')
            rows.append(
                f'<p class="shefa">{html.escape(turn.reply)} {_audio_tag(folder, turn.audio)}</p>'
            )
            rows.extend(f'<p class="flag">{html.escape(flag)}</p>' for flag in turn.flags)
        if call.error:
            rows.append(f'<p class="flag">ERROR: {html.escape(call.error)}</p>')
        rows.append("</section>")
    return (
        '<!doctype html><html lang="bn"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>SHEFA listening</title><style>"
        "body{font-family:system-ui,'Noto Sans Bengali',sans-serif;max-width:46rem;"
        "margin:2rem auto;padding:0 1rem;line-height:1.6;background:#fbfaf7;color:#1d2321}"
        "section{border-top:1px solid #d9d5cc;padding:1rem 0}"
        ".caller{color:#5a6460}.caller::before{content:'কলার: '}"
        ".shefa::before{content:'SHEFA: ';font-weight:600}"
        ".flag{color:#9a3b1f;font-size:.9rem}audio{height:2rem;vertical-align:middle}"
        "</style></head><body>"
        f"<h1>SHEFA: {len(calls)} replayed calls</h1>"
        f"<p>{flagged} replies flagged. Listen, then mark each reply in its transcript "
        "(receptionist / AI slop).</p>" + "".join(rows) + "</body></html>"
    )


def write_report(calls: list[Call], out_dir: Path) -> Path:
    """index.html with every reply's audio, and NN-slug.md with a verdict line per reply."""
    for number, call in enumerate(calls, 1):
        (out_dir / f"{number:02d}-{call.replay.slug}.md").write_text(
            _transcript(call), encoding="utf-8"
        )
    index = out_dir / "index.html"
    index.write_text(_page(calls), encoding="utf-8")
    return index


async def run_listening(
    replays: list[Replay],
    out_dir: Path,
    *,
    agent: Agent,
    voice: Voice | None,
    today: date,
) -> list[Call]:
    out_dir.mkdir(parents=True, exist_ok=True)
    calls = [
        await play(replay, number, agent, voice, out_dir, today)
        for number, replay in enumerate(replays, 1)
    ]
    write_report(calls, out_dir)
    return calls


# --- the real thing: the product's pipeline on a throwaway শেফা ক্লিনিক ----------------------------


async def listen(replays: list[Replay], out_dir: Path, *, with_voice: bool = True) -> list[Call]:
    """Run the replays through the agent engine and the configured model and voice, with every
    store in a temporary folder seeded from `configs/clinic.shefa.yaml`."""
    from shefa.clinic import default as clinic_default
    from shefa.clinic.loader import import_directory_file
    from shefa.clinic.store import ClinicStore, clinic_today
    from shefa.collector.live import SANDBOX_CLINIC, use_sandbox_facilities
    from shefa.lab.scoring import isolate
    from shefa.models.registry import registry
    from shefa.pipeline.voice_pipeline import VoicePipeline
    from shefa.session.manager import SessionManager

    use_sandbox_facilities()  # before `isolate` seeds the knowledge base from them
    with tempfile.TemporaryDirectory(prefix="shefa-listen-") as work:
        undo = isolate(Path(work), "agent")
        previous = clinic_default._store  # noqa: SLF001 - put back as found, never opened here
        store = ClinicStore(Path(work) / "clinic.db")
        import_directory_file(store, SANDBOX_CLINIC)
        store.set_setting("name_bn", "শেফা ক্লিনিক")
        store.set_setting("name_en", "Shefa Clinic")
        clinic_default.set_default_clinic_store(store)
        pipeline = VoicePipeline(SessionManager())

        async def agent(call_sid: str, text: str) -> dict[str, Any]:
            out = await pipeline.handle_text(call_sid, text, "")
            session = await pipeline.session_for(call_sid)
            return {**out, "state": session.state if session else "active"}

        async def voice(text: str, language: str) -> tuple[bytes, int] | None:
            try:
                tts = await registry.get_tts()
                result = await tts.synthesize(text, language)
            except Exception:  # noqa: BLE001 - a reply without audio is still read
                return None
            return result.audio_bytes, result.sample_rate

        try:
            return await run_listening(
                replays, out_dir, agent=agent, voice=voice if with_voice else None,
                today=clinic_today(),
            )  # fmt: skip
        finally:
            clinic_default.set_default_clinic_store(previous)
            store.close()
            undo.restore()
            await registry.reset()
