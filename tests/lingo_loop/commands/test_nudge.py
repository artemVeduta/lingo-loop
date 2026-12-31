from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from click.testing import CliRunner

from lingo_loop.cli import main
from lingo_loop.commands import nudge
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import HostEvent, open_memory, prepare_memory

NOW = datetime(2026, 3, 2, 18, 0, tzinfo=UTC)
TUTOR = "from lingo_loop.cli import main; main()"


def clock() -> datetime:
    return NOW


def made() -> LearnerFolder:
    folder = current_folder()
    prepare_memory(folder, clock, "Etc/UTC")
    return folder


def permits() -> LearnerFolder:
    """Make a memory in which an opener is permitted at `NOW`."""
    folder = made()
    with open_memory(folder, lambda: NOW - timedelta(days=1)) as memory:
        memory.take_event(HostEvent("message", "orca", "bot", "1", "Hello."))
        memory.db.execute(
            "INSERT INTO facts (kind, text, created_at)"
            " VALUES ('story', 'Waits for the landlord.', '2026-03-01T18:00:00.000000Z')"
        )
    return folder


def check(
    folder: LearnerFolder, *flags: str, code: str = TUTOR
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code, "nudge", "check", "--folder", str(folder.root), *flags],
        capture_output=True,
        text=True,
        env=dict(os.environ),
        timeout=20,
        check=False,
    )


def invoke(folder: LearnerFolder, monkeypatch: pytest.MonkeyPatch, *flags: str) -> tuple[int, str]:
    monkeypatch.setattr(nudge, "open_memory", partial(open_memory, clock=clock))
    result = CliRunner().invoke(main, ["nudge", "check", "--folder", str(folder.root), *flags])
    return result.exit_code, result.output


def dump(folder: LearnerFolder) -> list[str]:
    with closing(sqlite3.connect(folder.memory)) as db:
        return list(db.iterdump())


def test_an_empty_memory_sends_nothing() -> None:
    result = check(made())
    assert result.returncode == 1
    assert len(result.stdout.splitlines()) == 1
    assert result.stderr == ""


@pytest.mark.parametrize("content", [None, b"not a database" * 100])
def test_a_memory_failure(content: bytes | None) -> None:
    folder = current_folder()
    if content is not None:
        folder.root.mkdir()
        folder.memory.write_bytes(content)
    result = check(folder)
    assert result.returncode == 2
    (line,) = result.stdout.splitlines()
    assert str(folder.memory) in line
    assert result.stderr == ""
    assert folder.root.exists() is (content is not None)


def test_json_has_four_fields() -> None:
    result = check(made(), "--json")
    assert result.returncode == 1
    assert set(json.loads(result.stdout)) == {"ok", "summary", "details", "action"}


def test_an_opener_is_permitted(monkeypatch: pytest.MonkeyPatch) -> None:
    code, output = invoke(permits(), monkeypatch, "--json")
    assert code == 0
    assert json.loads(output) == {
        "ok": True,
        "summary": "An opener can go out.",
        "details": [],
        "action": None,
    }


def test_the_check_only_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    folder = permits()
    before = dump(folder)
    assert invoke(folder, monkeypatch)[0] == 0
    assert dump(folder) == before


def test_nudge_loads_little() -> None:
    code = (
        "import atexit, sys\n"
        "atexit.register(lambda: print(sorted(m for m in sys.modules"
        " if m.split('.')[0] in ('mcp', 'language_tutor') or m.startswith('lingo_loop.hosts'))))\n"
        + TUTOR
    )
    assert check(made(), code=code).stdout.splitlines()[-1] == "[]"
