from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest

from lingo_loop import hook as hook_module
from lingo_loop.hook import run_hook
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import (
    CANNOT_KEEP,
    CANNOT_READ,
    NOT_OWNER,
    FoundMessage,
    FoundSource,
    HostEvent,
    open_memory,
    prepare_memory,
)
from tests.lingo_loop.memory import test_database

FIXTURES = Path(__file__).parent / "fixtures" / "claude_code"
TUTOR = "from lingo_loop.cli import main; main()"
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)

folder = test_database.folder
step_two = test_database.step_two


def clock() -> datetime:
    return NOW


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


def make(folder: LearnerFolder) -> None:
    prepare_memory(folder, clock, "Europe/Lisbon")


def hook(folder: LearnerFolder, event: str, raw: str) -> str:
    return run_hook(event, "claude_code", folder, raw, clock)


def command(
    folder: LearnerFolder,
    *args: str,
    raw: str = "",
    code: str = TUTOR,
    flags: tuple[str, ...] = (),
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, *flags, "-c", code, "hook", *args, "--folder", str(folder.root)],
        input=raw.encode("utf-8"),
        capture_output=True,
        env={**os.environ, **(env or {})},
        timeout=20,
        check=False,
    )


def test_message_is_saved(folder: LearnerFolder) -> None:
    make(folder)
    hook(folder, "message", fixture("message"))
    assert test_database.query(folder.memory, "SELECT origin, state, text, day FROM messages") == [
        ("live", "unchecked", "Yesterday I bought new phone.", "2026-03-02")
    ]


def test_start_gives_the_state_and_reply_nothing(folder: LearnerFolder) -> None:
    make(folder)
    assert "Host: " in hook(folder, "start", fixture("start"))
    assert hook(folder, "reply", fixture("reply")) == ""
    assert test_database.query(folder.memory, "SELECT count(*) FROM teacher_texts") == [(1,)]


@pytest.mark.parametrize("made", [True, False])
@pytest.mark.parametrize(
    ("kind", "out"),
    [
        ("nobody", ""),
        ("other", ""),
        ("stranger", 'NOT THE OWNER. Say only: "This bot is private."'),
    ],
)
def test_a_text_that_is_not_of_the_learner(
    folder: LearnerFolder,
    monkeypatch: pytest.MonkeyPatch,
    kind: Literal["nobody", "other", "stranger"],
    out: str,
    made: bool,
) -> None:
    def read(event: str, raw: str) -> HostEvent:
        return HostEvent("message", "orca", "bot", "m1", raw, kind=kind)

    monkeypatch.setitem(hook_module._READERS, "orca", read)  # pyright: ignore[reportPrivateUsage]
    if made:
        make(folder)

    assert run_hook("message", "orca", folder, "Hello there", clock) == out

    if made:
        turns = [] if kind == "nobody" else [("other",)]
        assert test_database.query(folder.memory, "SELECT turn FROM chats") == turns
        assert test_database.query(folder.memory, "SELECT count(*) FROM messages") == [(0,)]
    else:
        assert not folder.root.exists()
    assert NOT_OWNER == 'NOT THE OWNER. Say only: "This bot is private."'


NOT_OF_THE_LESSON = [("teammate_message", f"{NOT_OWNER}\n"), ("look_around", "")]


@pytest.mark.parametrize(("name", "out"), NOT_OF_THE_LESSON, ids=["stranger", "other"])
@pytest.mark.parametrize("broken", ["damaged", "slow"])
def test_a_failed_memory_gives_no_status_line_for_a_stranger_or_a_foreign_run(
    folder: LearnerFolder, broken: str, name: str, out: str
) -> None:
    make(folder)
    code = TUTOR
    if broken == "damaged":
        folder.memory.write_bytes(b"not a database" * 100)
    else:
        code = (
            "import time\n"
            "from lingo_loop.memory import Memory\n"
            "Memory.take_event = lambda self, event: time.sleep(5)\n"
        ) + TUTOR
    raw = (FIXTURES.parent / "orca" / f"{name}.json").read_text(encoding="utf-8")

    result = command(folder, "message", "--host", "orca", raw=raw, code=code)

    assert (result.returncode, result.stdout) == (0, out.encode())


def test_locked_memory(folder: LearnerFolder) -> None:
    make(folder)
    holder = (
        "import sqlite3, sys, time\n"
        "db = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
        "db.execute('BEGIN IMMEDIATE')\n"
        "print('locked', flush=True)\n"
        "time.sleep(10)\n"
    )
    with subprocess.Popen(
        [sys.executable, "-c", holder, str(folder.memory)], stdout=subprocess.PIPE
    ) as other:
        try:
            assert other.stdout is not None
            assert other.stdout.readline().strip() == b"locked"
            began = time.monotonic()
            result = command(folder, "message", "--host", "claude_code", raw=fixture("message"))
            assert time.monotonic() - began < 2
        finally:
            other.kill()
    assert (result.returncode, result.stdout) == (0, f"{CANNOT_KEEP}\n".encode())
    assert result.stderr == b""


@pytest.mark.parametrize(
    ("event", "name", "out"),
    [("start", "start", CANNOT_READ), ("message", "message", CANNOT_READ), ("reply", "reply", "")],
)
def test_damaged_memory_is_not_changed(
    folder: LearnerFolder, event: str, name: str, out: str
) -> None:
    folder.root.mkdir()
    folder.memory.write_bytes(b"not a database" * 100)
    assert hook(folder, event, fixture(name)) == out
    assert folder.memory.read_bytes() == b"not a database" * 100


def test_missing_memory_makes_nothing(folder: LearnerFolder) -> None:
    assert hook(folder, "start", fixture("start")) == CANNOT_READ
    assert hook(folder, "message", fixture("message")) == CANNOT_READ
    assert hook(folder, "reply", fixture("reply")) == ""
    assert not folder.root.exists()


def test_newer_memory(folder: LearnerFolder) -> None:
    make(folder)
    with closing(sqlite3.connect(folder.memory)) as db:
        db.execute("PRAGMA user_version = 99")
    before = folder.memory.read_bytes()
    assert hook(folder, "message", fixture("message")) == CANNOT_READ
    assert folder.memory.read_bytes() == before


def test_only_prepare_changes_the_version(folder: LearnerFolder, step_two: None) -> None:
    assert hook(folder, "message", fixture("message")) == CANNOT_READ
    assert test_database.query(folder.memory, "PRAGMA user_version") == [(1,)]
    assert not folder.backups.exists()
    make(folder)
    (copy,) = folder.backups.iterdir()
    assert test_database.query(copy, "PRAGMA user_version") == [(1,)]
    assert test_database.query(folder.memory, "PRAGMA user_version") == [(2,)]


@pytest.mark.parametrize(
    ("args", "raw", "out"),
    [
        (("start", "--host", "claude_code"), "{", CANNOT_READ),
        (("message", "--host", "claude_code"), "", CANNOT_KEEP),
        (("message", "--host", "claude_code"), "[" * 100_000, CANNOT_KEEP),
        (("start", "--host", "other"), "{}", CANNOT_READ),
        (("other", "--host", "claude_code"), "{}", CANNOT_READ),
        (("message", "--new", "value"), "{}", CANNOT_KEEP),
        (("reply", "--host", "claude_code"), "{", None),
    ],
)
def test_broken_input_prints_one_status_line(
    folder: LearnerFolder, args: tuple[str, ...], raw: str, out: str | None
) -> None:
    make(folder)
    result = command(folder, *args, raw=raw)
    assert result.returncode == 0
    assert result.stdout == (b"" if out is None else f"{out}\n".encode())
    assert result.stderr == b""


@pytest.mark.parametrize(("event", "out"), [("message", f"{CANNOT_KEEP}\n"), ("reply", "")])
def test_slow_memory_stops_at_the_limit(folder: LearnerFolder, event: str, out: str) -> None:
    make(folder)
    slow = (
        "import time\n"
        "from lingo_loop.memory import Memory\n"
        "Memory.take_event = lambda self, event: time.sleep(5)\n"
    )
    began = time.monotonic()
    result = command(folder, event, "--host", "claude_code", raw=fixture(event), code=slow + TUTOR)
    assert time.monotonic() - began < 2
    assert (result.returncode, result.stdout) == (0, out.encode())


def test_open_input_stops_at_the_limit(folder: LearnerFolder) -> None:
    args = ["hook", "start", "--host", "claude_code", "--folder", str(folder.root)]
    with subprocess.Popen(
        [sys.executable, "-c", TUTOR, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as run:
        try:
            assert run.wait(timeout=2) == 0
            assert run.stdout is not None
            assert run.stdout.read() == f"{CANNOT_READ}\n".encode()
        finally:
            run.kill()


def test_text_is_utf8_in_each_locale(folder: LearnerFolder) -> None:
    make(folder)
    raw = '{"session_id": "chat-1", "prompt_id": "prompt-1", "prompt": "I like the café."}'
    ascii_only = {"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONIOENCODING": "ascii"}
    command(folder, "message", "--host", "claude_code", raw=raw, env=ascii_only)
    assert test_database.query(folder.memory, "SELECT text FROM messages") == [
        ("I like the café.",)
    ]
    result = command(
        folder, "start", "--host", "claude_code", raw=fixture("compact"), env=ascii_only
    )
    assert "café" in result.stdout.decode("utf-8")


@pytest.mark.parametrize("host", ["claude_code", "orca"])
def test_light_start(folder: LearnerFolder, host: str) -> None:
    make(folder)
    # A new bot chat gets the state with its first message and not at its start.
    event = "message" if host == "orca" else "start"
    result = command(folder, event, "--host", host, raw=fixture(event), flags=("-X", "importtime"))
    assert b"LEARNER STATE." in result.stdout
    loaded = {line.rsplit("|", 1)[-1].strip() for line in result.stderr.decode().splitlines()}
    assert "lingo_loop.hook" in loaded
    assert not {name for name in loaded if name.split(".")[0] in {"mcp", "language_tutor"}}


@pytest.mark.parametrize(
    ("environment", "provider"),
    [
        ({}, "Anthropic"),
        ({"ANTHROPIC_BASE_URL": "https://proxy.example"}, "not known, set up in Claude Code"),
        ({"CLAUDE_CODE_USE_BEDROCK": "1"}, "not known, set up in Claude Code"),
        ({"CLAUDE_CODE_USE_VERTEX": "1"}, "not known, set up in Claude Code"),
    ],
)
def test_the_offer_names_the_provider(
    environment: dict[str, str],
    provider: str,
    folder: LearnerFolder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    make(folder)
    found = tuple(FoundMessage(f"I has the dog number {n} at home", NOW) for n in range(640))
    with open_memory(folder, clock) as memory:
        memory.store_counts([FoundSource("claude_code", found)])

    state = hook(folder, "start", fixture("start"))

    assert (
        f"- Import offer, one time. Found: Claude Code 640. Limit: 300. AI provider: {provider}.\n"
        in state + "\n"
    )
    assert ("Anthropic" in state) is (provider == "Anthropic")
