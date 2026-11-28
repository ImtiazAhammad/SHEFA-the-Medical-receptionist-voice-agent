"""The collector's engine switch: the brain only behind a passing safety suite on this commit."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from shefa.brain.config import ConfigStore
from shefa.collector import engine_gate as gate
from shefa.collector.live import SANDBOX_DB

HEAD = "a" * 40


class Runner:
    """Stands in for subprocess.run: git answers HEAD, pytest answers `code`."""

    def __init__(self, code: int = 0, head: str = HEAD) -> None:
        self.code, self.head, self.ran = code, head, []

    def __call__(self, command, **kwargs):
        self.ran.append(command)
        if command[:2] == ["git", "rev-parse"]:
            return SimpleNamespace(returncode=0 if self.head else 128, stdout=self.head + "\n")
        return SimpleNamespace(returncode=self.code, stdout="")


@pytest.fixture
def data_dir(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    ConfigStore(live / SANDBOX_DB)  # the sandbox the collector made at start-up
    return tmp_path


def _engine(data_dir) -> str:
    return ConfigStore(data_dir / "live" / SANDBOX_DB).live("engine")


def test_a_passing_suite_stamps_this_commit(data_dir):
    runner = Runner(0)
    assert gate.run_safety(data_dir, runner=runner) == 0
    assert any("safety" in c for c in runner.ran[0])
    assert json.loads((data_dir / "live" / gate.STAMP).read_text())["commit"] == HEAD


def test_a_failing_suite_stamps_nothing(data_dir):
    assert gate.run_safety(data_dir, runner=Runner(1)) == 1
    assert not (data_dir / "live" / gate.STAMP).exists()


def test_the_agent_engine_goes_live_with_the_ack_and_a_stamp_from_this_commit(data_dir):
    gate.run_safety(data_dir, runner=Runner(0))
    said = gate.set_engine(data_dir, "agent", ack=gate.COLLECTOR_ACK, runner=Runner())
    assert "agent" in said and _engine(data_dir) == "agent"
    assert "guided" in gate.set_engine(data_dir, "guided", runner=Runner())  # rollback needs no ack
    assert _engine(data_dir) == "guided"


@pytest.mark.parametrize(
    ("ack", "stamp", "head", "why"),
    [
        ("", HEAD, HEAD, "--ack"),
        ("bench-passed", HEAD, HEAD, "--ack"),
        (gate.COLLECTOR_ACK, None, HEAD, "has not passed"),
        (gate.COLLECTOR_ACK, "b" * 40, HEAD, "has not passed"),
        (gate.COLLECTOR_ACK, HEAD, "", "has not passed"),
    ],
)
def test_the_agent_engine_is_refused_without_the_ack_or_the_stamp(data_dir, ack, stamp, head, why):
    if stamp is not None:
        (data_dir / "live" / gate.STAMP).write_text(json.dumps({"commit": stamp}))
    with pytest.raises(gate.GateError, match=why):
        gate.set_engine(data_dir, "agent", ack=ack, runner=Runner(head=head))
    assert _engine(data_dir) is None


def test_an_unknown_engine_or_a_missing_sandbox_is_refused(tmp_path):
    with pytest.raises(gate.GateError, match="'agent' or 'guided'"):
        gate.set_engine(tmp_path, "fast")
    with pytest.raises(gate.GateError, match="no sandbox"):
        gate.set_engine(tmp_path, "guided")


def test_a_broken_stamp_counts_as_none(data_dir):
    (data_dir / "live" / gate.STAMP).write_text("not json")
    assert gate.stamped_commit(data_dir) == ""
    (data_dir / "live" / gate.STAMP).write_text("[1]")
    assert gate.stamped_commit(data_dir) == ""


def _cli(config, *argv):
    import argparse

    from shefa.collector import cli

    parser = argparse.ArgumentParser()
    cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["collect", *argv])
    args.config = "unused"
    return cli._engine_gate(config, args)


def test_the_cli_runs_the_suite_and_switches_the_engine(config, monkeypatch, capsys):
    live = config.data_dir / "live"
    live.mkdir(parents=True)
    ConfigStore(live / SANDBOX_DB)
    monkeypatch.setattr(gate, "head_commit", lambda runner=None: HEAD)
    monkeypatch.setattr(gate.subprocess, "run", Runner(1))
    assert _cli(config, "safety") == 1 and "FAILED" in capsys.readouterr().out
    assert _cli(config, "engine", "agent", "--ack", gate.COLLECTOR_ACK) == 2
    assert "has not passed" in capsys.readouterr().err
    monkeypatch.setattr(gate.subprocess, "run", Runner(0))
    assert _cli(config, "safety") == 0 and "stamped" in capsys.readouterr().out
    assert _cli(config, "engine", "agent", "--ack", gate.COLLECTOR_ACK) == 0
    assert _engine(config.data_dir) == "agent"
    assert _cli(config, "engine", "guided") == 0
    assert _engine(config.data_dir) == "guided"
