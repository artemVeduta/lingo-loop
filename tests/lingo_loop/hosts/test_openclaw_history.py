from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lingo_loop.hosts.history import CannotRead
from lingo_loop.hosts.openclaw.history import read_history
from lingo_loop.learner_folder import current_folder
from lingo_loop.message_sources import find_messages

from ..histories import MILLISECONDS, WORK, Record, closed, openclaw_database


@pytest.fixture
def root(home: Path) -> Path:
    return home / ".openclaw"


def said(text: str, session: str = "s1", **fields: object) -> Record:
    return {"session_id": session, "text": text} | fields


def texts() -> list[str]:
    return [message.text for _, message in read_history()]


def test_each_agent_and_no_other_profile(root: Path) -> None:
    openclaw_database(root, messages=[said("main")])
    openclaw_database(root, messages=[said("work")], agent="work")
    openclaw_database(root.parent / ".openclaw-other", messages=[said("no")])

    assert texts() == ["main", "work"]


def test_the_history_of_another_home(
    root: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    openclaw_database(root, messages=[said("no")])
    openclaw_database(home / "service" / ".openclaw", messages=[said("typed")])
    monkeypatch.setenv("OPENCLAW_HOME", str(home / "service"))

    assert texts() == ["typed"]


def test_the_time_the_folder_and_a_long_text(root: Path) -> None:
    long = "I am here now. " * 162 + "I am here now"
    assert len(long) == 2443
    openclaw_database(root, messages=[said(long)])

    ((folder, message),) = read_history()

    assert (folder, message.text) == (WORK, long)
    assert message.sent_at == datetime.fromtimestamp(MILLISECONDS / 1000, UTC)


def test_only_typed_messages_of_direct_chats(root: Path) -> None:
    others: list[Record] = [
        {"id": "cron", "created_via": "cron"},
        {"id": "spawn", "created_via": "spawn"},
        {"id": "talk", "created_via": "talk"},
        {"id": "plugin", "created_via": "plugin"},
        {"id": "internal", "created_via": "internal"},
        {"id": "cron-key", "key": "agent:main:cron:one"},
        {"id": "webhook", "hook": "webhook"},
        {"id": "push", "hook": "gmail"},
        {"id": "hook-key", "key": "agent:main:hook:one"},
        {"id": "oneshot", "created_via": "run"},
        {"id": "subagent", "key": "agent:main:subagent:one"},
        {"id": "spawned", "spawned_by": "agent:main:main"},
        {"id": "group", "chat_type": "group"},
        {"id": "channel", "chat_type": "channel"},
    ]
    path = openclaw_database(
        root,
        [
            {"id": "s1"},
            {"id": "old", "chat_type": None},
            {"id": "control", "created_via": "operator"},
            {"id": "telegram", "created_via": "channel"},
            *others,
        ],
        [
            said("typed"),
            said("typed before", "old"),
            said("typed in the control page", "control"),
            said("typed in Telegram", "telegram"),
            said("no", role="assistant"),
            *(said("no", str(session["id"])) for session in others),
        ],
    )
    # A summary of a compaction is an event of its own type, with no row in the search table.
    summary = json.dumps({"type": "compaction", "summary": "## Goal\nno"})
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO transcript_events VALUES ('s1', 1, ?, NULL)", (summary,))

    assert texts() == ["typed", "typed before", "typed in the control page", "typed in Telegram"]


def test_the_folder_of_a_chat(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINGO_LOOP_HOME", "/invented/learner")
    folders = ("/tmp/x", "/invented/learner", str(Path.home() / ".orca" / "bots" / "one"), WORK)
    sessions: list[Record] = [{"id": folder, "cwd": folder} for folder in folders]
    sessions.append({"id": "run", "created_via": "run"})
    openclaw_database(root, sessions, [said("typed", str(s["id"])) for s in sessions])

    (found,) = find_messages(current_folder(), ["openclaw"])

    assert len(found.messages) == 1


@pytest.mark.parametrize("event", [None, "no JSON", '{"cwd": 7}'])
def test_a_chat_with_no_folder(root: Path, event: str | None) -> None:
    openclaw_database(root, [{"id": "s1", "event": event}], [said("typed")])

    assert [folder for folder, _ in read_history()] == [None]


def test_one_damaged_agent_beside_a_good_one(root: Path) -> None:
    openclaw_database(root, messages=[said("typed")])
    bad = root / "agents" / "work" / "agent"
    bad.mkdir(parents=True)
    (bad / "openclaw-agent.sqlite").write_text("this is no database", encoding="utf-8")

    assert texts() == ["typed"]


@pytest.mark.parametrize("folder", [".", "agents"])
def test_a_closed_folder(root: Path, folder: str) -> None:
    openclaw_database(root, messages=[said("typed")])

    with closed(root / folder), pytest.raises(CannotRead):
        texts()


@pytest.mark.parametrize("made", [False, True])
def test_no_database(root: Path, made: bool) -> None:
    if made:
        (root / "agents" / "main").mkdir(parents=True)

    with pytest.raises(FileNotFoundError):
        texts()
