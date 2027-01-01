from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import closing, contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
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


def run(folder: LearnerFolder, host: str, event: str, raw: str) -> str:
    return run_hook(event, host, folder, raw, clock)


def hook(folder: LearnerFolder, event: str, raw: str) -> str:
    return run(folder, "claude_code", event, raw)


NEW_HOSTS = ["codex", "hermes", "openclaw"]


def recorded(host: str, name: str) -> str:
    return (FIXTURES.parent / host / f"{name}.json").read_text(encoding="utf-8")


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


def orca_fixture(name: str) -> str:
    return (FIXTURES.parent / "orca" / f"{name}.json").read_text(encoding="utf-8")


def with_a_failed_memory(folder: LearnerFolder, broken: str, name: str) -> tuple[int, bytes]:
    """Give one message of the bot to the hook while the memory is damaged, slow or locked."""
    code = TUTOR
    if broken == "damaged":
        folder.memory.write_bytes(b"not a database" * 100)
    elif broken == "slow":
        code = (
            "import time\n"
            "from lingo_loop.memory import Memory\n"
            "Memory.take_event = lambda self, event: time.sleep(5)\n"
        ) + TUTOR
    with write_lock(folder) if broken == "locked" else nullcontext():
        result = command(folder, "message", "--host", "orca", raw=orca_fixture(name), code=code)
    return result.returncode, result.stdout


@pytest.mark.parametrize(("name", "out"), NOT_OF_THE_LESSON, ids=["stranger", "other"])
@pytest.mark.parametrize("broken", ["damaged", "slow", "locked"])
def test_a_failed_memory_gives_no_status_line_for_a_stranger_or_a_foreign_run(
    folder: LearnerFolder, broken: str, name: str, out: str
) -> None:
    make(folder)
    assert with_a_failed_memory(folder, broken, name) == (0, out.encode())


@pytest.mark.parametrize("broken", ["damaged", "slow", "locked"])
def test_an_opener_run_with_a_failed_memory_sends_nothing(
    folder: LearnerFolder, broken: str
) -> None:
    make(folder)
    assert with_a_failed_memory(folder, broken, "opener") == (
        0,
        b"NO OPENER. Write only: NO_REPLY\n",
    )


def test_the_answer_of_an_opener_run_with_a_locked_memory_is_not_stored(
    folder: LearnerFolder,
) -> None:
    make(folder)
    with_a_failed_memory(folder, "locked", "opener")
    reply = {**json.loads(orca_fixture("reply")), "last_assistant_message": "NO_REPLY"}

    assert command(folder, "reply", "--host", "orca", raw=json.dumps(reply)).returncode == 0

    assert test_database.query(folder.memory, "SELECT count(*) FROM teacher_texts") == [(0,)]


@contextmanager
def write_lock(folder: LearnerFolder) -> Generator[None]:
    """Hold the write lock of the memory in another process."""
    holder = (
        "import sqlite3, sys, time\n"
        "db = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
        "db.execute('BEGIN IMMEDIATE')\n"
        "print('locked', flush=True)\n"
        "time.sleep(30)\n"
    )
    with subprocess.Popen(
        [sys.executable, "-c", holder, str(folder.memory)], stdout=subprocess.PIPE
    ) as other:
        try:
            assert other.stdout is not None
            assert other.stdout.readline().strip() == b"locked"
            yield
        finally:
            other.kill()


def test_locked_memory(folder: LearnerFolder) -> None:
    make(folder)
    with write_lock(folder):
        began = time.monotonic()
        result = command(folder, "message", "--host", "claude_code", raw=fixture("message"))
        assert time.monotonic() - began < 2
    assert (result.returncode, result.stdout) == (0, f"{CANNOT_KEEP}\n".encode())
    assert result.stderr == b""


OPENER = "How did your demo go?"


def bot_message(folder: LearnerFolder, chat: str, text: str) -> str:
    """Give one message of the learner in a bot chat to the hook in its own process."""
    raw = json.dumps({"session_id": chat, "prompt_id": text, "prompt": text})
    began = time.monotonic()
    result = command(folder, "message", "--host", "orca", raw=raw)
    assert time.monotonic() - began < 2
    assert (result.returncode, result.stderr) == (0, b"")
    return result.stdout.decode()


def with_an_opener(folder: LearnerFolder) -> None:
    make(folder)
    with open_memory(folder, clock) as memory:
        memory.take_event(HostEvent("message", "orca", "timer", kind="opener"))
        memory.take_event(HostEvent("reply", "orca", "timer", text=OPENER))


def test_a_new_bot_chat_with_a_locked_memory_gets_the_notes(folder: LearnerFolder) -> None:
    with_an_opener(folder)

    with write_lock(folder):
        outputs = [bot_message(folder, "new", text) for text in ("Hi, I'm back.", "Hello?")]

    for output in outputs:
        assert output.startswith(f"{CANNOT_KEEP}\nLEARNER STATE.")
        assert OPENER in output.split("LAST OPENER\n")[1].splitlines()[0]
    assert test_database.query(folder.memory, "SELECT count(*) FROM messages") == [(0,)]
    assert test_database.query(folder.memory, "SELECT host_chat_id FROM chats") == [("timer",)]


def test_a_known_bot_chat_with_a_locked_memory_gets_the_status_line(folder: LearnerFolder) -> None:
    with_an_opener(folder)

    with write_lock(folder):
        assert bot_message(folder, "timer", "Hi, I'm back.") == f"{CANNOT_KEEP}\n"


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


def test_a_new_bot_chat_with_a_damaged_memory_gets_the_status_line(folder: LearnerFolder) -> None:
    make(folder)
    folder.memory.write_bytes(b"not a database" * 100)

    assert bot_message(folder, "new", "Hi, I'm back.") == f"{CANNOT_READ}\n"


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


@pytest.mark.parametrize("host", ["claude_code", "orca", *NEW_HOSTS])
def test_light_start(folder: LearnerFolder, host: str) -> None:
    make(folder)
    # A new bot chat gets the state with its first message and not at its start.
    event = "start" if host in ("claude_code", "codex") else "message"
    raw = fixture(event) if host in ("claude_code", "orca") else recorded(host, event)
    result = command(folder, event, "--host", host, raw=raw, flags=("-X", "importtime"))
    assert b"LEARNER STATE." in result.stdout
    loaded = {line.rsplit("|", 1)[-1].strip() for line in result.stderr.decode().splitlines()}
    assert "lingo_loop.hook" in loaded
    assert not {name for name in loaded if name.split(".")[0] in {"mcp", "ruamel", "language_tutor"}}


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
    found = tuple(
        FoundMessage(f"I has the dog number {n} at home", NOW - timedelta(days=n))
        for n in range(640)
    )
    with open_memory(folder, clock) as memory:
        memory.store_counts([FoundSource("claude_code", found)])

    state = hook(folder, "start", fixture("start"))

    assert (
        f"- Import offer, one time. Found: Claude Code 640. Limit: 300. AI provider: {provider}.\n"
        in state + "\n"
    )
    assert ("Anthropic" in state) is (provider == "Anthropic")


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_the_reply_is_only_saved(folder: LearnerFolder, host: str) -> None:
    make(folder)

    assert run(folder, host, "reply", recorded(host, "reply")) == ""

    assert test_database.query(folder.memory, "SELECT kind, text FROM teacher_texts") == [
        ("reply", "Nice. What phone did you buy?")
    ]


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_the_same_message_again_is_one_row(folder: LearnerFolder, host: str) -> None:
    make(folder)
    for _ in range(2):
        run(folder, host, "message", recorded(host, "message"))

    assert test_database.query(folder.memory, "SELECT count(*) FROM messages") == [(1,)]


@pytest.mark.parametrize("host", NEW_HOSTS)
@pytest.mark.parametrize(("broken", "out"), [("damaged", CANNOT_READ), ("locked", CANNOT_KEEP)])
def test_a_failed_memory_gives_one_status_line(
    folder: LearnerFolder, host: str, broken: str, out: str
) -> None:
    make(folder)
    if broken == "damaged":
        folder.memory.write_bytes(b"not a database" * 100)
    with write_lock(folder) if broken == "locked" else nullcontext():
        result = command(folder, "message", "--host", host, raw=recorded(host, "message"))

    assert (result.returncode, result.stdout, result.stderr) == (0, f"{out}\n".encode(), b"")
