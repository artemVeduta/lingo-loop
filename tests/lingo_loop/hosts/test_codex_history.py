from __future__ import annotations

from pathlib import Path

import pytest

from lingo_loop.hosts.codex.history import read_history
from lingo_loop.hosts.history import CannotRead
from lingo_loop.learner_folder import current_folder
from lingo_loop.message_sources import find_messages

from ..histories import WORK, codex_item, codex_message, codex_meta, codex_session
from ..memory.conftest import call


@pytest.fixture
def root(home: Path) -> Path:
    return home / ".codex"


def texts() -> list[str]:
    return [message.text for _, message in read_history()]


def test_only_typed_records_count(root: Path) -> None:
    response = {
        "type": "response_item",
        "timestamp": "2026-03-01T09:00:00Z",
        "payload": {"type": "message", "role": "user", "content": []},
    }
    codex_session(
        root,
        codex_meta(),
        codex_item("typed"),
        response,
        codex_message("context", kind="environment_context"),
    )
    codex_session(root, codex_meta(source="exec"), codex_item("no"), name="sessions/b.jsonl")
    codex_session(
        root,
        codex_meta(source={"subagent": "review"}, thread_source=None),
        codex_item("no"),
        name="sessions/c.jsonl",
    )
    codex_session(
        root, codex_meta(thread_source="subagent"), codex_item("no"), name="sessions/d.jsonl"
    )

    assert texts() == ["typed"]
    assert [folder for folder, _ in read_history()] == [WORK]


def test_both_formats_and_the_archive(root: Path) -> None:
    same = "I am agree with the same plan."
    old = "Yesterday we was late for the meeting."
    codex_session(root, codex_meta(source="vscode"), codex_item(same), codex_message(same))
    codex_session(
        root,
        codex_meta(thread_source=None),
        codex_message(f"# Context from my IDE setup:\nx\n## My request for Codex:\n{old}"),
        name="archived_sessions/b.jsonl",
    )

    assert texts() == [same, same, old]
    answer = call(*find_messages(current_folder(), ["codex"]), action="count")
    assert answer.startswith("Codex: 2\n")


def test_a_record_with_no_time_is_skipped(root: Path) -> None:
    codex_session(root, codex_meta(), codex_item("no") | {"timestamp": None}, codex_item("yes"))

    assert texts() == ["yes"]


def test_one_broken_line(root: Path) -> None:
    codex_session(root, codex_meta(), codex_item("one"), '{"broken', codex_item("two"))

    assert texts() == ["one", "two"]


def test_a_file_with_no_first_record_is_dropped(root: Path) -> None:
    codex_session(root, '{"broken', codex_item("no"))

    assert texts() == []


def test_nothing_can_be_read(root: Path) -> None:
    codex_session(root, "no json")

    with pytest.raises(CannotRead):
        texts()


def test_no_folder(root: Path) -> None:
    with pytest.raises(FileNotFoundError):
        texts()
