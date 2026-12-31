from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from lingo_loop.hosts.history import CannotRead
from lingo_loop.hosts.opencode.history import read_history

from ..histories import WORK, opencode_database

RUN_RULES = json.dumps(
    [
        {"permission": name, "action": "deny", "pattern": "*"}
        for name in ("question", "plan_enter", "plan_exit")
    ]
)
SESSIONS = (
    {"id": "s1"},
    {"id": "child", "parent_id": "s1"},
    {"id": "run", "permission": RUN_RULES},
)


@pytest.fixture
def root(home: Path) -> Path:
    return home / ".local" / "share"


def texts() -> list[str]:
    return [message.text for _, message in read_history()]


def test_the_new_tables(root: Path) -> None:
    opencode_database(
        root,
        SESSIONS,
        [
            ("s1", "user", {"text": "typed"}),
            ("s1", "synthetic", {"text": "no"}),
            ("child", "user", {"text": "no"}),
            ("run", "user", {"text": "no"}),
        ],
    )

    assert texts() == ["typed"]
    assert [folder for folder, _ in read_history()] == [WORK]


def test_the_old_tables(root: Path) -> None:
    user = {"role": "user"}
    opencode_database(
        root,
        SESSIONS,
        [
            ("s1", "", user),
            ("s1", "", {"role": "assistant"}),
            ("child", "", user),
            ("run", "", user),
        ],
        [
            ("m0", {"type": "text", "text": "typed"}),
            ("m0", {"type": "text", "text": "no", "synthetic": True}),
            ("m0", {"type": "file"}),
            ("m0", {"type": "text", "text": "more"}),
            ("m1", {"type": "text", "text": "no"}),
            ("m2", {"type": "text", "text": "no"}),
            ("m3", {"type": "text", "text": "no"}),
        ],
        old=True,
    )

    assert texts() == ["typed\nmore"]


def test_a_run_of_the_old_tables_stays_out_of_the_new_tables(root: Path) -> None:
    path = opencode_database(root, SESSIONS, [("run", "", {"role": "user"})], old=True)
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE session_v2 (id, parent_id, directory, permission)")
    db.execute("CREATE TABLE session_message (id, session_id, type, time_created, data)")
    db.execute("INSERT INTO session_v2 VALUES ('run', NULL, '/invented/work', NULL)")
    db.execute("INSERT INTO session_message VALUES ('n', 'run', 'user', 1, '{\"text\": \"no\"}')")
    db.commit()
    db.close()

    assert texts() == []


@pytest.mark.parametrize("columns", ["id, title", "id, parent_id"])
def test_a_fault_of_the_old_tables_keeps_the_new_rows(root: Path, columns: str) -> None:
    path = opencode_database(root, messages=[("s1", "user", {"text": "typed"})])
    db = sqlite3.connect(path)
    db.execute(f"CREATE TABLE session ({columns})")
    db.execute("INSERT INTO session VALUES ('old', NULL)")
    db.execute("CREATE TABLE message (id)")
    db.execute("CREATE TABLE part (id)")
    db.commit()
    db.close()

    assert texts() == ["typed"]


def test_a_record_with_no_time_is_skipped(root: Path) -> None:
    path = opencode_database(
        root, messages=[("s1", "user", {"text": "no"}), ("s1", "user", {"text": "yes"})]
    )
    db = sqlite3.connect(path)
    db.execute("UPDATE session_message SET time_created = NULL WHERE id = 'm0'")
    db.commit()
    db.close()

    assert texts() == ["yes"]


def test_one_broken_line(root: Path) -> None:
    opencode_database(
        root,
        messages=[
            ("s1", "user", {"text": "one"}),
            ("s1", "user", "{broken"),
            ("s1", "user", {"text": "two"}),
        ],
    )

    assert texts() == ["one", "two"]


def test_opencode_in_use(root: Path) -> None:
    path = opencode_database(root, messages=[("s1", "user", {"text": "typed"})])
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("PRAGMA journal_mode = WAL")
    other.execute("BEGIN IMMEDIATE")
    other.execute("DELETE FROM session_message")
    before = path.read_bytes()

    assert texts() == ["typed"]
    assert path.read_bytes() == before
    other.close()


@pytest.mark.parametrize("content", [b"no database at all, only some text", b""])
def test_nothing_can_be_read(root: Path, content: bytes) -> None:
    (root / "opencode").mkdir(parents=True)
    (root / "opencode" / "opencode.db").write_bytes(content)

    with pytest.raises(CannotRead):
        texts()


def test_no_database(root: Path) -> None:
    with pytest.raises(FileNotFoundError):
        texts()
