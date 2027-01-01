from __future__ import annotations

import shutil
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from lingo_loop.errors import TutorError
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import (
    CANNOT_KEEP,
    CANNOT_READ,
    Health,
    MemoryUnavailable,
    Prepared,
    database,
    open_memory,
    prepare_memory,
)

NOW = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)


def clock() -> datetime:
    return NOW


@pytest.fixture
def folder(home: Path) -> LearnerFolder:
    return LearnerFolder(home / "lingo-loop")


def prepare(folder: LearnerFolder) -> Prepared:
    return prepare_memory(folder, clock, "Asia/Tokyo")


def query(path: Path, sql: str) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        return db.execute(sql).fetchall()


def rows(path: Path) -> list[str]:
    with closing(sqlite3.connect(path)) as db:
        return list(db.iterdump())


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _step_two(
    folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch, more: str = ""
) -> None:
    """Make a memory of version 1, then give the program the second step."""
    second = (database.STEPS / "002.sql").read_text(encoding="utf-8")
    steps = home / "steps"
    steps.mkdir()
    shutil.copy(database.STEPS / "001.sql", steps)
    monkeypatch.setattr(database, "STEPS", steps)
    prepare(folder)
    (steps / "002.sql").write_text(second + more, encoding="utf-8")


@pytest.fixture
def step_two(folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _step_two(folder, home, monkeypatch)


@pytest.fixture
def broken_step_two(folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _step_two(folder, home, monkeypatch, "ALTER TABLE nothing ADD COLUMN extra TEXT;\n")


def test_new_memory_is_private(folder: LearnerFolder) -> None:
    assert prepare(folder) == Prepared("made", None)
    assert mode(folder.root) == 0o700
    assert mode(folder.memory) == 0o600
    assert query(folder.memory, "PRAGMA user_version") == [(4,)]
    assert query(folder.memory, "PRAGMA journal_mode") == [("wal",)]
    assert query(folder.memory, "SELECT name, value FROM settings") == [("time_zone", "Asia/Tokyo")]
    with open_memory(folder, clock) as memory:
        assert memory.health() == Health(
            messages=0, unknown_form=0, moved=False, cleanup_open=False
        )


def test_second_prepare_is_ready(folder: LearnerFolder) -> None:
    prepare(folder)
    before = rows(folder.memory)
    assert prepare_memory(folder, clock, "Europe/Paris") == Prepared("ready", None)
    assert rows(folder.memory) == before


def test_open_never_makes_a_file(folder: LearnerFolder) -> None:
    with pytest.raises(MemoryUnavailable) as error:
        open_memory(folder, clock)
    assert error.value.status_line == CANNOT_READ
    assert error.value.action == "Run `tutor init`."
    assert not folder.root.exists()


def test_newer_memory_is_refused(folder: LearnerFolder) -> None:
    prepare(folder)
    query(folder.memory, "PRAGMA user_version = 99")
    before = rows(folder.memory)
    for call in (lambda: open_memory(folder, clock), lambda: prepare(folder)):
        with pytest.raises(MemoryUnavailable) as error:
            call()
        assert error.value.status_line == CANNOT_READ
        assert error.value.action == "Update lingo-loop."
    assert rows(folder.memory) == before
    assert not folder.backups.exists()


def test_older_memory_is_refused(folder: LearnerFolder, step_two: None) -> None:
    with pytest.raises(MemoryUnavailable) as error:
        open_memory(folder, clock)
    assert error.value.status_line == CANNOT_READ
    assert error.value.action == "Run `tutor init`."
    assert query(folder.memory, "PRAGMA user_version") == [(1,)]


def test_change_makes_a_copy_first(folder: LearnerFolder, step_two: None) -> None:
    result = prepare(folder)
    (copy,) = folder.backups.iterdir()
    assert result == Prepared("changed", copy)
    assert copy.name == "memory-v1-20260302T100000000000Z.sqlite3"
    assert mode(folder.backups) == 0o700
    assert mode(copy) == 0o600
    assert query(copy, "PRAGMA user_version") == [(1,)]
    assert query(folder.memory, "PRAGMA user_version") == [(2,)]


def test_step_two_keeps_the_items(folder: LearnerFolder, step_two: None) -> None:
    for key in ("one", "two", "three"):
        query(
            folder.memory,
            "INSERT INTO items (kind, key, label, tag, created_day)"
            f" VALUES ('pattern', '{key}', '{key}', 'articles', '2026-03-01')",
        )
    result = prepare(folder)
    assert result.copy is not None
    assert query(folder.memory, "PRAGMA user_version") == [(2,)]
    assert query(folder.memory, "SELECT explained FROM items") == [(0,), (0,), (0,)]
    assert query(result.copy, "PRAGMA user_version") == [(1,)]


def test_step_three_keeps_the_messages(
    folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = home / "steps"
    steps.mkdir()
    for name in ("001.sql", "002.sql"):
        shutil.copy(database.STEPS / name, steps)
    third = (database.STEPS / "003.sql").read_text(encoding="utf-8")
    monkeypatch.setattr(database, "STEPS", steps)
    prepare(folder)
    query(
        folder.memory,
        "INSERT INTO chats (id, host, host_chat_id, changed_at) VALUES (1, 'codex', 'c', 't')",
    )
    for text in ("one", "two", "three"):
        query(
            folder.memory,
            "INSERT INTO messages (chat_id, host_message_id, origin, text, sent_at, day)"
            f" VALUES (1, '{text}', 'live', '{text}', 't', 'd')",
        )
    (steps / "003.sql").write_text(third, encoding="utf-8")
    prepare(folder)
    assert query(folder.memory, "PRAGMA user_version") == [(3,)]
    assert query(folder.memory, "SELECT text, fingerprint FROM messages ORDER BY id") == [
        ("one", None),
        ("two", None),
        ("three", None),
    ]


def test_step_four_keeps_the_chats(
    folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = home / "steps"
    steps.mkdir()
    for name in ("001.sql", "002.sql", "003.sql"):
        shutil.copy(database.STEPS / name, steps)
    fourth = (database.STEPS / "004.sql").read_text(encoding="utf-8")
    monkeypatch.setattr(database, "STEPS", steps)
    prepare(folder)
    query(
        folder.memory,
        "INSERT INTO chats (host, host_chat_id, changed_at) VALUES ('codex', 'c', 't')",
    )
    (steps / "004.sql").write_text(fourth, encoding="utf-8")
    prepare(folder)
    assert query(folder.memory, "SELECT host_chat_id, turn FROM chats") == [("c", "learner")]
    query(folder.memory, "UPDATE chats SET turn = 'other'")
    with pytest.raises(sqlite3.IntegrityError):
        query(folder.memory, "UPDATE chats SET turn = 'nobody'")


def test_only_the_newest_copy_stays(folder: LearnerFolder) -> None:
    prepare(folder)
    with closing(sqlite3.connect(folder.memory)) as db:
        database.copy_memory(db, folder, 1, NOW)
        newest = database.copy_memory(db, folder, 1, NOW + timedelta(seconds=1))
    assert list(folder.backups.iterdir()) == [newest]


def test_failed_step_leaves_all_as_before(folder: LearnerFolder, broken_step_two: None) -> None:
    before = rows(folder.memory)
    with pytest.raises(MemoryUnavailable) as error:
        prepare(folder)
    assert error.value.status_line == CANNOT_KEEP
    assert query(folder.memory, "PRAGMA user_version") == [(1,)]
    assert rows(folder.memory) == before


def test_failed_first_step_leaves_no_file(
    folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps = home / "steps"
    steps.mkdir()
    (steps / "001.sql").write_text("CREATE TABLE a (x); nonsense;", encoding="utf-8")
    monkeypatch.setattr(database, "STEPS", steps)
    with pytest.raises(MemoryUnavailable):
        prepare(folder)
    assert list(folder.root.iterdir()) == []


@pytest.mark.parametrize("content", [b"not a database", b""])
def test_foreign_file_is_not_changed(folder: LearnerFolder, content: bytes) -> None:
    folder.root.mkdir()
    folder.memory.write_bytes(content)
    with pytest.raises(TutorError) as error:
        prepare(folder)
    assert str(folder.memory) in error.value.summary
    assert folder.memory.read_bytes() == content


def test_damaged_file_is_not_changed(folder: LearnerFolder) -> None:
    prepare(folder)
    data = bytearray(folder.memory.read_bytes())
    middle = len(data) // 2
    data[middle - 2048 : middle + 2048] = b"\xa5" * 4096
    folder.memory.write_bytes(bytes(data))
    with pytest.raises(MemoryUnavailable) as error, open_memory(folder, clock) as memory:
        memory.health()
    assert error.value.status_line == CANNOT_READ
    with pytest.raises(MemoryUnavailable) as error:
        prepare(folder)
    assert str(folder.memory) in error.value.summary
    assert folder.memory.read_bytes() == bytes(data)


def test_locked_memory_cannot_keep(folder: LearnerFolder) -> None:
    prepare(folder)
    with closing(sqlite3.connect(folder.memory, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        with (
            open_memory(folder, clock) as memory,
            pytest.raises(MemoryUnavailable) as error,
            database.write(memory.db),
        ):
            pass
    assert error.value.status_line == CANNOT_KEEP


def test_write_is_all_or_nothing_and_the_schema_holds(folder: LearnerFolder) -> None:
    prepare(folder)
    chat = "INSERT INTO chats (host, host_chat_id, changed_at) VALUES (?, 'c', 't')"
    with open_memory(folder, clock) as memory:
        with pytest.raises(sqlite3.IntegrityError), database.write(memory.db):
            memory.db.execute(chat, ("codex",))
            memory.db.execute(chat, ("other",))
        assert memory.db.execute("SELECT count(*) FROM chats").fetchone() == (0,)


def test_learner_day_uses_the_stored_zone(folder: LearnerFolder) -> None:
    prepare(folder)
    moment = datetime(2026, 3, 2, 23, 30, tzinfo=UTC)
    with open_memory(folder, clock) as memory:
        assert database.learner_day(memory.db, moment) == date(2026, 3, 3)
    assert database.time_text(moment) == "2026-03-02T23:30:00.000000Z"


def test_moved_mistake_keeps_a_tag_that_is_not_ours(folder: LearnerFolder) -> None:
    prepare(folder)
    with open_memory(folder, clock) as memory, database.write(memory.db):
        memory.db.execute(
            "INSERT INTO chats (id, host, host_chat_id, changed_at)"
            " VALUES (1, 'old_lingo_loop', 'c', 't')"
        )
        memory.db.execute(
            "INSERT INTO messages (id, chat_id, host_message_id, origin, text, sent_at, day)"
            " VALUES (1, 1, 'm', 'moved', 'I saw cat', 't', 'd')"
        )
        memory.db.execute(
            "INSERT INTO uses (message_id, result, quote, unaided, old_tag)"
            " VALUES (1, 'wrong', 'saw cat', 0, 'article')"
        )
    assert query(folder.memory, "SELECT item_id, old_tag FROM uses") == [(None, "article")]


def test_remainder_of_a_stopped_run_is_removed(folder: LearnerFolder) -> None:
    folder.root.mkdir()
    for suffix in (".new", ".new-wal", ".new-shm"):
        folder.root.joinpath(f"memory.sqlite3{suffix}").write_bytes(b"half made")
    assert prepare(folder) == Prepared("made", None)
    assert [path.name for path in folder.root.iterdir()] == ["memory.sqlite3"]


def test_killed_run_leaves_no_memory(folder: LearnerFolder) -> None:
    code = """
import os, sys
from pathlib import Path
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import database
database._store_time_zone = lambda *args: os._exit(9)
database.prepare_memory(LearnerFolder(Path(sys.argv[1])), database.system_clock, "Asia/Tokyo")
"""
    stopped = subprocess.run([sys.executable, "-c", code, str(folder.root)], check=False)
    assert stopped.returncode == 9
    assert not folder.memory.exists()
    assert prepare(folder) == Prepared("made", None)
    assert [path.name for path in folder.root.iterdir()] == ["memory.sqlite3"]
    assert mode(folder.memory) == 0o600
    assert query(folder.memory, "PRAGMA user_version") == [(4,)]
    assert query(folder.memory, "PRAGMA journal_mode") == [("wal",)]
