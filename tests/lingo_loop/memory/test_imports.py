from __future__ import annotations

from datetime import UTC, datetime, timedelta

from lingo_loop.memory import ForgetCall, FoundMessage

from .conftest import memory_at, rows, take

MORNING = "2026-03-02T10:00:00Z"
OLD = datetime(2026, 1, 5, 23, 30, tzinfo=UTC)


def add(*found: FoundMessage) -> int:
    with memory_at(MORNING) as memory:
        return memory.import_messages(list(found))


def found(text: str, days: int = 0, source: str = "codex") -> FoundMessage:
    return FoundMessage(source, text, OLD + timedelta(days=days))


def test_live_and_imported_secret() -> None:
    text = "my password is hunter2, can you check my text"
    take(MORNING, "message", text)

    assert add(found(text)) == 1

    assert (
        rows("SELECT text FROM messages")
        == [("my password is [removed], can you check my text",)] * 2
    )
    assert rows("SELECT host, host_chat_id FROM chats WHERE host = 'codex'") == [
        ("codex", "import")
    ]


def test_an_imported_text_two_times_is_one_row() -> None:
    assert add(found("I has a dog.", 3), found("I has a dog.")) == 1
    assert add(found("I has a dog.", 9)) == 0
    assert add(found("I has a dog.", 1)) == 0

    assert rows("SELECT origin, state, sent_at, day, batch FROM messages") == [
        ("imported", "unchecked", "2026-01-14T23:30:00.000000Z", "2026-01-14", 1)
    ]
    assert add(found("I has a dog.", source="claude_code")) == 1


def test_batches_are_newest_first_and_continue() -> None:
    assert add(*(found(f"I has {n} dogs.", n) for n in range(150))) == 150
    assert add(found("I has a cat."), found("🙂")) == 2

    assert rows(
        "SELECT batch, count(*), min(sent_at) FROM messages WHERE state = 'unchecked'"
        " GROUP BY batch ORDER BY batch"
    ) == [
        (1, 100, "2026-02-24T23:30:00.000000Z"),
        (2, 50, "2026-01-05T23:30:00.000000Z"),
        (3, 1, "2026-01-05T23:30:00.000000Z"),
    ]
    assert rows("SELECT state FROM messages WHERE text = '🙂'") == [("not_evidence",)]


def test_a_second_import_does_not_bring_a_forgotten_text_back() -> None:
    add(found("I has a trumpet."))
    take(MORNING, "message", "yes")
    with memory_at(MORNING) as memory:
        memory.forget(ForgetCall(messages=["I has a trumpet"], yes="yes"))

    assert add(found("I has a trumpet.", 5)) == 0

    assert rows("SELECT text, state, day FROM messages WHERE origin = 'imported'") == [
        ("", "forgotten", "2026-01-05")
    ]
