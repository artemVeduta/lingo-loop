from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from lingo_loop.hosts.hermes.history import read_history
from lingo_loop.hosts.history import CannotRead
from lingo_loop.learner_folder import current_folder
from lingo_loop.message_sources import find_messages

from ..histories import MILLISECONDS, WORK, Record, closed, hermes_database


@pytest.fixture
def root(home: Path) -> Path:
    return home / ".hermes"


def said(content: object, session: str = "s1", **fields: object) -> Record:
    return {"session_id": session, "content": content} | fields


def texts() -> list[str]:
    return [message.text for _, message in read_history()]


def test_the_default_home_and_the_other_profiles(root: Path) -> None:
    hermes_database(root, messages=[said("default")])
    hermes_database(root / "profiles" / "work", messages=[said("work")])
    hermes_database(root / "profiles" / "english-teacher", messages=[said("no")])

    assert texts() == ["default", "work"]


def test_the_variable_can_name_a_profile(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other = root.parent / "other"
    hermes_database(other, messages=[said("default")])
    monkeypatch.setenv("HERMES_HOME", str(other / "profiles" / "work"))

    assert texts() == ["default"]


def test_the_time_and_the_folder(root: Path) -> None:
    hermes_database(root, messages=[said(" typed ")])

    ((folder, message),) = read_history()

    assert (folder, message.text) == (WORK, "typed")
    assert message.sent_at == datetime.fromtimestamp(MILLISECONDS / 1000, UTC)


def test_only_typed_messages_of_direct_chats(root: Path) -> None:
    automated = ("cron", "webhook", "push", "kanban", "tool", "oneshot", "subagent", "curator")
    sessions: list[Record] = [{"id": "s1"}, {"id": "phone", "source": "telegram"}]
    sessions += [{"id": name, "source": name, "created_source": None} for name in automated]
    sessions += [
        {"id": f"made-{name}", "source": "telegram", "created_source": name} for name in automated
    ]
    sessions += [{"id": kind, "chat_type": kind} for kind in ("group", "channel", "thread")]
    others = [said("no", str(session["id"])) for session in sessions[2:]]
    hermes_database(
        root,
        sessions,
        [
            said("typed"),
            said("from the phone", "phone"),
            said("no", role="assistant"),
            said("no", role="tool"),
            said("no", _compressed_summary=1),
            *others,
        ],
    )

    assert texts() == ["typed", "from the phone"]


def test_a_note_of_hermes_is_not_a_typed_message(root: Path) -> None:
    parts = [{"type": "text", "text": "[An image was sent.]"}]
    hermes_database(
        root,
        messages=[
            said("[The person sent a voice message.] I go home."),
            said("  [Invented note]"),
            said("\x00json:" + json.dumps(parts)),
            said("I wrote [sic] here."),
        ],
    )

    assert texts() == ["I wrote [sic] here."]


def test_a_chat_goes_on_after_a_compaction(root: Path) -> None:
    hermes_database(
        root,
        [
            {"id": "s1"},
            {"id": "next", "parent_session_id": "s1"},
            {"id": "helper", "parent_session_id": "s1", "source": "subagent"},
            {"id": "helper2", "parent_session_id": "s1", "created_source": "subagent"},
        ],
        [
            said("summary", "next", _compressed_summary=1),
            said("after", "next"),
            said("no", "helper"),
            said("no", "helper2"),
        ],
    )

    assert texts() == ["after"]


def test_a_message_with_parts_keeps_its_text(root: Path) -> None:
    parts = [
        {"type": "text", "text": "look at"},
        {"type": "image_url", "image_url": {"url": "data:invented"}},
        {"type": "text", "text": "this"},
    ]
    hermes_database(root, messages=[said("\x00json:" + json.dumps(parts)), said(None)])

    assert texts() == ["look at\nthis"]


def test_the_folder_of_a_chat(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINGO_LOOP_HOME", "/invented/learner")
    folders = ("/tmp/x", "/invented/learner", str(Path.home() / ".orca" / "bots" / "one"), WORK)
    sessions: list[Record] = [{"id": folder, "cwd": folder} for folder in folders]
    sessions.append({"id": "run", "source": "oneshot"})
    hermes_database(root, sessions, [said("typed", str(s["id"])) for s in sessions])

    (found,) = find_messages(current_folder(), ["hermes"])

    assert len(found.messages) == 1


def test_one_damaged_profile_beside_a_good_one(root: Path) -> None:
    hermes_database(root, messages=[said("typed")])
    bad = root / "profiles" / "work"
    bad.mkdir(parents=True)
    (bad / "state.db").write_text("this is no database", encoding="utf-8")

    assert texts() == ["typed"]


@pytest.mark.parametrize("folder", [".", "profiles"])
def test_a_closed_folder(root: Path, folder: str) -> None:
    hermes_database(root / "profiles" / "work", messages=[said("typed")])

    with closed(root / folder), pytest.raises(CannotRead):
        texts()


def test_the_database_is_not_changed(root: Path) -> None:
    path = hermes_database(root, messages=[said("typed")])
    other = sqlite3.connect(path, isolation_level=None)
    other.execute("PRAGMA journal_mode = WAL")
    other.execute("BEGIN IMMEDIATE")
    other.execute("DELETE FROM messages")
    before = path.read_bytes()

    assert texts() == ["typed"]
    assert path.read_bytes() == before
    other.close()


@pytest.mark.parametrize("made", [False, True])
def test_no_database(root: Path, made: bool) -> None:
    if made:
        (root / "profiles" / "work").mkdir(parents=True)

    with pytest.raises(FileNotFoundError):
        texts()
