from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from lingo_loop.memory import ForgetCall, FoundMessage, FoundSource, ImportCall

from .conftest import memory_at, rows, take

MORNING = "2026-03-02T10:00:00Z"
OLD = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
IMPORTED = "SELECT count(*) FROM messages WHERE origin = 'imported'"


def source(name: str, *texts: str, after: timedelta = timedelta()) -> FoundSource:
    """Make a source with one minute between the messages and the last text as the newest."""
    return FoundSource(
        name,
        tuple(
            FoundMessage(text, OLD + after + timedelta(minutes=n)) for n, text in enumerate(texts)
        ),
    )


def call(*found: FoundSource, provider: str | None = "anthropic", **fields: object) -> str:
    with memory_at(MORNING) as memory:
        return memory.import_messages(
            ImportCall.model_validate(fields), found, "claude_code", provider
        )


def yes_import(*found: FoundSource) -> str:
    """Say yes in the chat, and import all the given sources."""
    take(MORNING, "message", "yes please")
    return call(*found, action="import", sources=[s.name for s in found], yes="yes please")


def plans(count: int, name: str = "plan") -> list[str]:
    return [f"I am agree with {name} number {n}." for n in range(count)]


def long_text(start: str, length: int) -> str:
    return f"{start} ".ljust(length, "x")


def setting(name: str) -> object:
    found = rows(f"SELECT value FROM settings WHERE name = '{name}'")
    return json.loads(str(found[0][0])) if found else None


def test_usable_messages() -> None:
    six = "I am agree with this plan."
    found = source(
        "claude_code",
        "I am agree with it.",
        "Please check the token sk-abcdefgh12345678 today",
        six,
        long_text("I am here now too", 2000),
        long_text("I am here now also", 2001),
        "Я хочу проверить этот очень длинный текст сегодня вечером",
        six,
    )

    assert call(found, action="count").startswith("Claude Code: 2\n")


def test_count_answer() -> None:
    answer = call(
        source("claude_code", *plans(3)),
        FoundSource("codex", problem="not found"),
        FoundSource("opencode", problem="cannot read"),
        provider=None,
        action="count",
    )

    assert answer == (
        "Claude Code: 3\nCodex: not found\nOpenCode: cannot read\nlimit: 300\n"
        "AI provider: not known, set up in Claude Code"
    )
    assert call(action="count").endswith("AI provider: Anthropic")


def test_count_stores_only_numbers() -> None:
    call(source("claude_code", *plans(3)), source("codex", *plans(2)), action="count")
    assert setting("import_counts") == {
        "counted_at": "2026-03-02T10:00:00.000000Z",
        "sources": {"claude_code": 3, "codex": 2},
    }
    assert rows("SELECT count(*) FROM messages") == [(0,)]

    with memory_at(MORNING) as memory:
        memory.store_counts([source("codex", *plans(4))])
    assert setting("import_counts")["sources"] == {"claude_code": 3, "codex": 4}  # pyright: ignore

    call(FoundSource("claude_code", problem="cannot read"), action="count")
    assert setting("import_counts")["sources"] == {"codex": 4}  # pyright: ignore


@pytest.mark.parametrize("total", [290, 340])
def test_only_the_approved_source(total: int) -> None:
    texts = plans(total)
    take(MORNING, "message", "yes, only Claude Code")

    answer = call(
        source("claude_code", *texts),
        source("codex", *plans(50, "idea"), after=timedelta(days=30)),
        action="import",
        sources=["claude_code"],
        yes="yes, only Claude Code",
    )

    taken = min(total, 300)
    assert answer.startswith(f"stored: {taken}\nthere already: 0\nfailed: 0\nbatch 1:\n")
    assert rows(
        "SELECT c.host, c.host_chat_id, count(*) FROM messages m JOIN chats c ON c.id = m.chat_id"
        " WHERE origin = 'imported' GROUP BY c.id"
    ) == [("claude_code", "import", taken)]
    assert rows(
        "SELECT batch, count(*) FROM messages WHERE origin = 'imported' GROUP BY batch"
    ) == [(1, 100), (2, 100), (3, taken - 200)]
    stored = {text for (text,) in rows("SELECT text FROM messages WHERE origin = 'imported'")}
    assert stored == set(texts[-300:])
    assert setting("import_consent") == {
        "given_at": "2026-03-02T10:00:00.000000Z",
        "sources": ["claude_code"],
        "words": "yes, only Claude Code",
    }


@pytest.mark.parametrize("newest", ["hmm, maybe later", "what is this?"])
def test_no_yes_no_row(newest: str) -> None:
    take(MORNING, "message", newest)
    found = source("claude_code", *plans(3))

    for fields, field in (
        ({"sources": ["claude_code"]}, "yes"),
        ({"sources": [], "yes": "yes please"}, "sources"),
    ):
        with pytest.raises(ValidationError) as error:
            call(found, action="import", **fields)
        assert error.value.errors()[0]["msg"].startswith(f"Value error, {field}: ")
    answer = call(found, action="import", sources=["claude_code"], yes="yes please")

    assert answer.startswith("Nothing is imported.")
    assert rows(IMPORTED) == [(0,)]
    assert setting("import_consent") is None


def test_a_stop_gives_the_real_number() -> None:
    found = source("claude_code", *plans(300))
    with memory_at(MORNING) as memory:
        memory.db.execute(
            "CREATE TRIGGER stop BEFORE INSERT ON messages WHEN NEW.origin = 'imported'"
            f" AND ({IMPORTED}) >= 120 BEGIN SELECT RAISE(ABORT, 'stop'); END"
        )

    answer = yes_import(found)

    assert answer.startswith("stored: 120\nthere already: 0\nfailed: 180\nbatch 1:\n")
    assert answer.count("\n- ") == 100
    assert rows(IMPORTED) == [(120,)]
    with memory_at(MORNING) as memory:
        memory.db.execute("DROP TRIGGER stop")
    assert yes_import(found).startswith("stored: 180\nthere already: 120\nfailed: 0\nbatch 3:\n")


def test_a_batch_has_a_character_limit() -> None:
    texts = [long_text(f"I am here with text {n:03}", 1000) for n in range(150)]

    answer = yes_import(source("claude_code", *texts))

    shown = [f"- 2026-01-05: {text}" for text in reversed(texts[-20:])]
    assert answer.split("\n")[3:] == ["batch 1:", *shown]


def test_a_second_import_adds_the_new_ones() -> None:
    texts = plans(310)
    yes_import(source("claude_code", *texts[:300]))
    found = source("claude_code", *texts)

    answer = yes_import(found)

    assert answer.startswith("stored: 10\nthere already: 290\nfailed: 0\nbatch 4:\n")
    assert answer.count("\n- ") == 10
    assert yes_import(found) == "stored: 0\nthere already: 300\nfailed: 0"


def test_a_source_with_a_problem_is_named() -> None:
    answer = yes_import(
        source("claude_code", *plans(2)), FoundSource("codex", problem="cannot read")
    )

    assert answer.startswith("stored: 2\nthere already: 0\nfailed: 0\nCodex: cannot read\n")


def test_a_text_with_line_breaks_is_one_entry() -> None:
    answer = yes_import(source("claude_code", "I am agree\nwith this\n- plan today."))

    assert answer.endswith("batch 1:\n- 2026-01-05: I am agree with this - plan today.")


def test_live_and_imported_secret() -> None:
    text = "my password is hunter2, can you check my text"
    take(MORNING, "message", text)

    assert yes_import(source("codex", text)).startswith("stored: 1\n")

    assert (
        rows("SELECT text FROM messages WHERE text LIKE 'my password%'")
        == [("my password is [removed], can you check my text",)] * 2
    )
    assert rows("SELECT host, host_chat_id FROM chats WHERE host = 'codex'") == [
        ("codex", "import")
    ]


def test_an_imported_text_two_times_is_one_row() -> None:
    text = "I has a dog in my house."
    assert yes_import(source("codex", text, text)).startswith("stored: 1\n")
    yes_import(source("codex", text, after=timedelta(days=9)))
    yes_import(source("codex", text))

    assert rows("SELECT state, sent_at, day, batch FROM messages WHERE origin = 'imported'") == [
        ("unchecked", "2026-01-14T12:00:00.000000Z", "2026-01-14", 1)
    ]
    assert yes_import(source("claude_code", text)).startswith("stored: 1\n")


def test_a_second_import_does_not_bring_a_forgotten_text_back() -> None:
    text = "I has a trumpet in my house."
    yes_import(source("codex", text))
    take(MORNING, "message", "yes")
    with memory_at(MORNING) as memory:
        memory.forget(ForgetCall(messages=["I has a trumpet in"], yes="yes"))

    later = source("codex", text, after=timedelta(days=5))
    answer = call(later, action="import", sources=["codex"], yes="yes")

    assert answer == "stored: 0\nthere already: 0\nfailed: 0"
    assert rows("SELECT text, state, day FROM messages WHERE origin = 'imported'") == [
        ("", "forgotten", "2026-01-05")
    ]
