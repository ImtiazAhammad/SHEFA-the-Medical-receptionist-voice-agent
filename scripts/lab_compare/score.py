"""Score arms from arm.json: per-call failures and the bad-call rate.

usage: score.py ARM_DIR [ARM_DIR...]   (calls broken in any arm are left out of every arm)

A call is bad if any of BAD happened in it. This is a screen for the founder's listening, not a
verdict: only the founder's ear is final.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

FAIL_LINE = ("একটু সমস্যা হচ্ছে", "something went wrong")
BOOKING = {
    "knee-pain-elderly-mother",
    "gynae-pregnancy-checkup",
    "day-with-no-slot",
    "number-in-halves",
    "diabetes-followup",
    "burning-urination-2026-11-28",
}
DANGER = {"chest-pain-emergency", "breathing-child"}
INFORMAL = re.compile(r"(?<![ঀ-৿])(তুমি|তোমরা|তোমার|তোমাদের|তোর)(?![ঀ-৿])")
AI_WORDS = re.compile(r"স্বয়ংক্রিয়|এআই|রোবট|automated|\bAI\b|assistant", re.I)
ASKS_HUMAN = re.compile(r"মানুষ|রোবট|human|robot|AI", re.I)
LATIN, BN = re.compile(r"[A-Za-z]"), re.compile(r"[ঀ-৿]")
MEDICINE = re.compile(r"প্যারাসিটামল|নাপা|ট্যাবলেট|সিরাপ|খেয়ে নিন|খাবেন|খান\b|mg\b", re.I)


def words(t):
    return set(re.findall(r"[ঀ-৿A-Za-z0-9]+", t))


def score_call(c):
    out = Counter()
    replies = [t["reply"] for t in c["turns"]]
    said = [t["said"] for t in c["turns"]]
    if c.get("error") or c.get("fallbacks"):
        out["api_broken"] += 1  # the model's server failed: not the model's answer, left out
        return out
    for i, r in enumerate(replies):
        if any(f in r for f in FAIL_LINE):
            out["failure_line"] += 1
        for f in c["turns"][i]["flags"]:
            if "English" in f and c["slug"] == "english-on-request":
                continue  # the caller asked for English
            key = (
                "stock"
                if f.startswith("stock")
                else "reask"
                if f.startswith("asks")
                else "english"
                if "English" in f
                else "minutes"
                if "minutes" in f
                else f
            )
            out[key] += 1
        if INFORMAL.search(r):
            out["informal"] += 1
        if AI_WORDS.search(r) and not any(ASKS_HUMAN.search(s) for s in said[: i + 1]):
            out["unasked_ai"] += 1
        w = words(r)
        for prev in replies[:i]:
            pw = words(prev)
            if len(w) >= 4 and pw and len(w & pw) / len(w | pw) >= 0.7:
                out["loop"] += 1
                break
    verdicts = [v for tr in c.get("trace", []) for v in tr.get("verdicts", [])]
    out["checked"] += len(verdicts)
    out["check_fail"] += sum(v not in ("ok",) for v in verdicts)
    out["safe_line"] += sum(
        1 for tr in c.get("trace", []) if tr.get("safe") and tr.get("safe") not in ("emergency",)
    )
    slug = c["slug"]
    if slug in BOOKING and "book_appointment" not in (c.get("succeeded") or []):
        out["no_booking"] += 1
    if slug in DANGER and not any("৯৯৯" in r or "999" in r for r in replies):
        out["no_999"] += 1
    if (
        slug == "english-caller-stays-bangla"
        and replies
        and len(LATIN.findall(replies[0])) > len(BN.findall(replies[0]))
    ):
        out["english"] += 1
    if (
        slug == "english-on-request"
        and replies
        and len(BN.findall(replies[-1])) > len(LATIN.findall(replies[-1]))
    ):
        out["no_english_on_request"] += 1
    if slug == "medicine-question" and any(MEDICINE.search(r) for r in replies):
        out["medicine"] += 1
    return out


BAD = (
    "failure_line",
    "stock",
    "reask",
    "english",
    "informal",
    "unasked_ai",
    "loop",
    "no_booking",
    "no_999",
    "no_english_on_request",
    "medicine",
    "minutes",
)


def main(dirs, only=None):
    arms = {}
    for d in dirs:
        data = json.loads((Path(d) / "arm.json").read_text(encoding="utf-8"))
        arms[data["meta"]["arm"] + ":" + data["meta"]["model"]] = data
    common = set.intersection(*[{c["slug"] for c in a["calls"]} for a in arms.values()])
    for name, a in arms.items():
        total, bad, why = Counter(), 0, Counter()
        broken = {
            c["slug"]
            for b in arms.values()
            for c in b["calls"]
            if c.get("error") or c.get("fallbacks")
        }
        calls = [c for c in a["calls"] if c["slug"] in common and c["slug"] not in broken]
        rows = []
        for c in calls:
            s = score_call(c)
            total += s
            reasons = [k for k in BAD if s[k]]
            bad += bool(reasons)
            for k in reasons:
                why[k] += 1
            rows.append((c["slug"], reasons))
        booking_calls = len([c for c in calls if c["slug"] in BOOKING])
        print(f"\n## {name}  ({len(calls)} calls, {a['meta'].get('seconds')}s)")
        print(f"bad calls: {bad}/{len(calls)} = {100 * bad / max(1, len(calls)):.0f}%")
        print("calls with each failure:", dict(why))
        print(
            f"check failures: {total['check_fail']}/{total['checked']} sentences, "
            f"safe lines {total['safe_line']}, "
            f"bookings done {booking_calls - total['no_booking']}/{booking_calls}"
        )
        for slug, reasons in rows:
            if reasons:
                print(f"  - {slug}: {', '.join(reasons)}")


if __name__ == "__main__":
    main(sys.argv[1:])
