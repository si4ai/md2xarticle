"""Tests for local md2xarticle CLI telemetry."""

from __future__ import annotations

import io
import json
import os
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from md2xarticle import __version__, cli, telemetry


class _OS:
    def __init__(self, **overrides):
        self.overrides = overrides

    def __getattr__(self, name):
        if name in self.overrides:
            return self.overrides[name]
        return getattr(os, name)


@pytest.fixture
def tel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    home = tmp_path / "home"
    home.mkdir()
    state = tmp_path / "state"
    log = tmp_path / "custom" / "events.jsonl"
    monkeypatch.delenv("AED_TELEMETRY_PATH", raising=False)
    monkeypatch.delenv("AED_AGENT", raising=False)
    monkeypatch.delenv("MILL_DESK", raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    monkeypatch.setenv("LOCALAPPDATA", str(state))
    return {"home": home, "state": state, "log": log, "default": state / "aed" / "telemetry.jsonl", "tmp": tmp_path}


def run_cli(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, "-m", "md2xarticle", *args],
        capture_output=True,
        timeout=60,
        env=dict(os.environ),
    )


def invoke(capsys, *args: str) -> tuple[int, str, str]:
    try:
        code = cli.main(list(args))
    except SystemExit as exc:
        code = 0 if exc.code is None else (exc.code if isinstance(exc.code, int) else 1)
    out, err = capsys.readouterr()
    return code, out, err


def events(path: Path) -> list[dict]:
    data = path.read_bytes()
    assert data.endswith(b"\n")
    assert b"\r" not in data
    return [json.loads(line) for line in data.decode("utf-8").splitlines()]


def test_default_state_path_when_unset_or_empty(tel):
    assert not tel["state"].exists()
    first = run_cli("--help")
    assert first.returncode == 0, first.stderr
    os.environ["AED_TELEMETRY_PATH"] = ""
    second = run_cli("--version")
    assert second.returncode == 0, second.stderr
    got = events(tel["default"])
    assert [e["exit_code"] for e in got] == [0, 0]
    assert got[0]["shown_bytes"] == len(first.stdout)
    assert list(tel["home"].iterdir()) == []


def test_home_fallback_when_state_directory_unset_or_empty(tel, capsys):
    expected = tel["home"] / ".local" / "state" / "aed" / "telemetry.jsonl"
    key = "LOCALAPPDATA" if os.name == "nt" else "XDG_STATE_HOME"
    for value in (None, ""):
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
        assert telemetry.telemetry_path() == expected
    assert invoke(capsys, "--help")[0] == 0
    assert len(events(expected)) == 1


def test_platform_defaults(tel):
    for name, key, other in (
        ("nt", "LOCALAPPDATA", "XDG_STATE_HOME"),
        ("posix", "XDG_STATE_HOME", "LOCALAPPDATA"),
    ):
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(telemetry, "os", _OS(name=name))
            os.environ[key] = str(tel["tmp"] / name)
            os.environ[other] = str(tel["tmp"] / "unused")
            assert telemetry.telemetry_path() == tel["tmp"] / name / "aed" / "telemetry.jsonl"
            os.environ[key] = ""
            assert telemetry.telemetry_path() == tel["home"] / ".local" / "state" / "aed" / "telemetry.jsonl"


def test_opt_out_is_complete_noop(tel, capsys):
    for value in ("off", "0", "false", "none", " OFF ", " False ", "\tNONE\n"):
        os.environ["AED_TELEMETRY_PATH"] = value
        assert telemetry.telemetry_path() is None
        assert invoke(capsys, "--help")[0] == 0
        proc = run_cli("--help")
        assert proc.returncode == 0, proc.stderr
        assert not tel["state"].exists()
        assert not tel["log"].parent.exists()


def test_custom_path_and_first_nonempty_entry(tel, capsys):
    second = tel["tmp"] / "second" / "events.jsonl"
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    assert not tel["log"].parent.exists()
    assert invoke(capsys, "--help")[0] == 0
    os.environ["AED_TELEMETRY_PATH"] = os.pathsep + str(tel["log"]) + os.pathsep + str(second)
    assert invoke(capsys, "--definitely-not-a-command")[0] == 2
    assert len(events(tel["log"])) == 2
    assert not second.parent.exists()
    assert not tel["state"].exists()

    os.environ["AED_TELEMETRY_PATH"] = os.pathsep + "~/custom.jsonl" + os.pathsep + str(second)
    assert run_cli("--help").returncode == 0
    assert len(events(tel["home"] / "custom.jsonl")) == 1
    assert not second.exists()


def test_schema_and_agent_precedence(tel):
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    cases = [
        ({}, ""),
        ({"MILL_DESK": "desk-a"}, "desk-a"),
        ({"MILL_DESK": "desk-a", "AED_AGENT": "reviewer"}, "reviewer"),
        ({"MILL_DESK": "desk-a", "AED_AGENT": ""}, "desk-a"),
    ]
    for extra, expected in cases:
        for key in ("AED_AGENT", "MILL_DESK"):
            os.environ.pop(key, None)
        os.environ.update(extra)
        proc = run_cli("--help")
        assert proc.returncode == 0, proc.stderr
        event = events(tel["log"])[-1]
        assert set(event) == {
            "ts", "tool", "tool_version", "cmd", "exit_code", "duration_ms",
            "shown_bytes", "raw_bytes", "agent", "host",
        }
        assert event["ts"].endswith("Z")
        ts = datetime.fromisoformat(event["ts"][:-1] + "+00:00")
        assert ts.utcoffset().total_seconds() == 0
        assert event["tool"] == "md2xarticle"
        assert event["tool_version"] == __version__
        assert event["cmd"] == "md2xarticle"
        assert type(event["exit_code"]) is int
        assert event["exit_code"] == 0
        assert type(event["duration_ms"]) is float
        assert event["duration_ms"] >= 0
        assert event["duration_ms"] == round(event["duration_ms"], 2)
        assert type(event["shown_bytes"]) is int
        assert type(event["raw_bytes"]) is int
        assert event["shown_bytes"] == len(proc.stdout)
        assert event["raw_bytes"] == event["shown_bytes"]
        assert event["agent"] == expected
        assert event["host"] == socket.gethostname()
    assert len(events(tel["log"])) == len(cases)


def test_commands_are_normalized_without_arguments(tel, capsys):
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    secret = "sensitive-argument-value"
    commands = [
        (("diagrams", secret, "--help"), "md2xarticle diagrams"),
        (("outline", secret, "--help"), "md2xarticle outline"),
        (("check", secret, "--help"), "md2xarticle check"),
        ((secret,), "md2xarticle"),
        ((), "md2xarticle"),
        (("--help",), "md2xarticle"),
    ]
    for args, expected in commands:
        code, _, _ = invoke(capsys, *args)
        event = events(tel["log"])[-1]
        assert event["cmd"] == expected
        assert event["exit_code"] == code
    assert len(events(tel["log"])) == len(commands)
    assert secret not in tel["log"].read_text(encoding="utf-8")


def test_usage_exit_code_is_recorded(tel):
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    proc = run_cli("diagrams")
    assert proc.returncode == 2
    got = events(tel["log"])
    assert got[-1]["cmd"] == "md2xarticle diagrams"
    assert got[-1]["exit_code"] == 2


def test_unwritable_destinations_fail_open(tel, capsys):
    os.environ["AED_TELEMETRY_PATH"] = "off"
    baseline = [invoke(capsys, *args) for args in (("--help",), (), ("diagrams",))]
    blocker = tel["tmp"] / "blocker"
    blocker.write_text("file", encoding="utf-8")
    for destination in (blocker / "nested" / "events.jsonl", tel["tmp"]):
        os.environ["AED_TELEMETRY_PATH"] = str(destination)
        actual = [invoke(capsys, *args) for args in (("--help",), (), ("diagrams",))]
        assert actual == baseline


def test_write_and_encoding_errors_fail_open(tel, capsys, monkeypatch):
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    baseline = invoke(capsys, "--help")
    failures = [
        ("open", PermissionError("denied")),
        ("open", OSError("read-only filesystem")),
        ("write", OSError("disk full")),
    ]
    for name, exc in failures:
        with monkeypatch.context() as mp:
            mp.setattr(telemetry.os, name, _raise(exc))
            assert invoke(capsys, "--help") == baseline
    with monkeypatch.context() as mp:
        mp.setattr(telemetry.socket, "gethostname", _raise(RuntimeError("unavailable")))
        assert invoke(capsys, "--help") == baseline


def _raise(exc):
    def raiser(*args, **kwargs):
        raise exc
    return raiser


def test_help_does_not_mention_telemetry(tel):
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    for args in (("--help",), ("-h",), ("diagrams", "--help"), ("outline", "--help"), ("check", "--help")):
        proc = run_cli(*args)
        text = (proc.stdout + proc.stderr).decode("utf-8").lower()
        for word in ("telemetry", "aed_telemetry_path", "aed_agent"):
            assert word not in text


def test_exceptions_preserve_original_behavior(tel):
    os.environ["AED_TELEMETRY_PATH"] = str(tel["log"])
    for exc, expected in (
        (RuntimeError("failure"), 1),
        (SystemExit(4), 4),
        (KeyboardInterrupt(), 130),
    ):
        def fail(argv=None, exc=exc):
            raise exc

        with pytest.raises(type(exc)):
            telemetry.recorded("0.2.0")(fail)([])
        assert events(tel["log"])[-1]["exit_code"] == expected
