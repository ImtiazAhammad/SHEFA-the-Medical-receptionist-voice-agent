"""Which engine the collector's live calls use, and the safety suite that gates the brain.

The product's own engine switch (`shefa config publish ... --ack bench-passed`) waits for the
full bench. The collector is different: its calls book into a sandbox, its contributors are
briefed adults who consented, and its point is to collect natural conversations. So the brain
(`engine: agent`) may talk there once the safety suite passes (`pytest -m safety`: no invented
fact, no booking without a yes, 999 on a danger sign, the truth when asked "are you a person?",
one honest line when the model fails). Naturalness is the founder's ear, not a gate.

    shefa collect safety              run the suite; on a pass, stamp this commit
    shefa collect engine agent --ack safety-bars-passed
    shefa collect engine guided       roll back (no ack needed)

The switch is a config version in the sandbox database, which the running collector reads
within seconds (`brain.config_cache_s`): no restart.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from shefa.brain.config import ENGINE_ACK, ConfigStore
from shefa.collector.live import SANDBOX_DB

COLLECTOR_ACK = "safety-bars-passed"
STAMP = "safety-stamp.json"
REPO = Path(__file__).resolve().parents[3]

Runner = Callable[..., Any]


class GateError(Exception):
    """Why the engine was not switched, in words for the person at the terminal."""


def _live_dir(data_dir: Path) -> Path:
    return Path(data_dir) / "live"


def head_commit(runner: Runner | None = None) -> str:
    """The commit this code is at; '' when git cannot say."""
    done = (runner or subprocess.run)(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
    )
    return done.stdout.strip() if done.returncode == 0 else ""


def run_safety(data_dir: Path, *, runner: Runner | None = None) -> int:
    """Run the safety suite; when it passes, stamp the commit it passed on. Returns its code."""
    command = [sys.executable, "-m", "pytest", "-m", "safety", "-q", "--no-cov"]
    code = (runner or subprocess.run)(command, cwd=REPO, check=False).returncode
    if code == 0:
        live = _live_dir(data_dir)
        live.mkdir(parents=True, exist_ok=True)
        stamp = {"commit": head_commit(runner), "at": time.time()}
        (live / STAMP).write_text(json.dumps(stamp), encoding="utf-8")
    return code


def stamped_commit(data_dir: Path) -> str:
    try:
        stamp = json.loads((_live_dir(data_dir) / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(stamp.get("commit") or "") if isinstance(stamp, dict) else ""


def set_engine(data_dir: Path, engine: str, *, ack: str = "", runner: Runner | None = None) -> str:
    """Publish `engine` for the collector's sandbox; returns what was done. The agent engine
    needs `ack` and a safety stamp from this very commit."""
    if engine not in ("agent", "guided"):
        raise GateError(f"engine must be 'agent' or 'guided', not {engine!r}")
    if engine == "agent":
        if ack != COLLECTOR_ACK:
            raise GateError(
                f"the agent engine needs --ack {COLLECTOR_ACK}, after `shefa collect safety`"
            )
        head, stamped = head_commit(runner), stamped_commit(data_dir)
        if not head or stamped != head:
            raise GateError(
                "the safety suite has not passed on this commit: run `shefa collect safety`"
                f" first (stamped: {stamped or 'none'}, here: {head or 'unknown'})"
            )
    db = _live_dir(data_dir) / SANDBOX_DB
    if not db.exists():
        raise GateError(f"no sandbox at {db}: start the collector once (`shefa collect serve`)")
    store = ConfigStore(db)
    version = store.draft("engine", engine, author="collect")
    store.publish(version, author="collect", ack=ENGINE_ACK if engine == "agent" else "")
    return f"live calls on the collector now use the {engine} engine (config version {version})"
