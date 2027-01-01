from __future__ import annotations

import json
import random
import time
from datetime import timedelta

import pytest
from pydantic import ValidationError

from lingo_loop.memory import ForgetCall, FoundMessage, FoundSource

from .conftest import OLD, call, memory_at, rows, source, take, yes_import

MORNING = "2026-03-02T10:00:00Z"
IMPORTED = "SELECT count(*) FROM messages WHERE origin = 'imported'"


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
        "Fix src/app/user_views/list_page.py please",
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

    days = [(OLD + timedelta(days=n)).date() for n in range(150)]
    shown = [f"- {day}: {text}" for day, text in zip(days, texts, strict=True)][:-21:-1]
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


def sent(*messages: tuple[float, str]) -> FoundSource:
    """Make a source from the hour and the text of each message."""
    return FoundSource(
        "codex", tuple(FoundMessage(text, OLD + timedelta(hours=hour)) for hour, text in messages)
    )


def stored() -> list[object]:
    return [
        text for (text,) in rows("SELECT text FROM messages WHERE origin = 'imported' ORDER BY id")
    ]


LONG = (
    "Yesterday I has read the report about the new design of the login page, and I think that"
    " the second part need more work. The table with prices is too wide for a small screen, so"
    " please to make it narrow, and then show me how it look on a phone before we send it."
)


@pytest.mark.parametrize(
    ("older", "newest"),
    [
        ("I has a idea for the", "I has a idea for the new page, and it need your help today."),
        ("I has a idea for the new page, and it need your help.", "I has a idea for the new page"),
        ("I has a idea for the new pge", "I has a idea for the new page and for its big table"),
        ("I has a idea for you today", "I have an idea for you today"),
        ("Please merge it when checks is clean", "Hi, please merge it when the checks are clean"),
        (LONG, LONG.replace("has read", "read").replace("please to make", "please make")),
    ],
)
def test_only_the_newest_version_of_a_message(older: str, newest: str) -> None:
    found = sent((0, older), (1, "Can somebody explain me this strange error?"), (2, newest))

    assert call(found, action="count").startswith("Codex: 2\n")
    yes_import(found)

    assert stored() == [newest, "Can somebody explain me this strange error?"]


@pytest.mark.parametrize(
    ("first", "second", "hours"),
    [
        ("yes, merge it when the checks are clean", "no, do not merge it now", 1),
        ("I has a idea for the new page", "I has a question about the old table", 1),
        ("Please check the plan for this week", "Please check the plan for this week now", 24),
    ],
)
def test_two_messages_are_not_versions(first: str, second: str, hours: float) -> None:
    assert call(sent((0, first), (hours, second)), action="count").startswith("Codex: 2\n")


def test_versions_in_two_sources_both_stay() -> None:
    text = "I has a idea for the new page"
    counted = call(source("claude_code", text), source("codex", f"{text} today"), action="count")

    assert counted.startswith("Claude Code: 1\nCodex: 1\n")


def test_a_forgotten_newest_version_does_not_bring_its_draft_back() -> None:
    found = sent((0, "I has a trumpet in my hous"), (1, "I has a trumpet in my house."))
    yes_import(found)
    take(MORNING, "message", "yes")
    with memory_at(MORNING) as memory:
        memory.forget(ForgetCall(messages=["I has a trumpet in"], yes="yes"))

    assert call(found, action="count").startswith("Codex: 0\n")


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("Проверь этот большой план сегодня вечером в Orca", 0),
        ("请 你 今天 检查 这个 计划 和 plan", 0),
        ("Проверь план и пришли ответ password: hunter2x", 0),
        ("Please explain me what does the word привет mean", 1),
        ("The café in Kraków have a très good naïve menu", 1),
    ],
)
def test_a_text_with_mostly_other_letters_is_left_out(text: str, count: int) -> None:
    assert call(sent((0, text)), action="count").startswith(f"Codex: {count}\n")


def test_a_live_text_with_mostly_other_letters_is_stored_as_before() -> None:
    take(MORNING, "message", "Проверь этот большой план сегодня вечером в Orca")

    assert rows("SELECT state FROM messages") == [("unchecked",)]


def test_a_count_of_many_messages_is_not_slow() -> None:
    """Fail when each message is compared with all others, which takes minutes."""
    words = [a + b + c for a in "bdfgklmnprst" for b in "aeiou" for c in "bdfgklmnprst"]
    pick = random.Random(36)
    many = [(n / 20, " ".join(pick.choices(words, k=pick.randint(6, 40)))) for n in range(26_000)]
    found = sent(*many)

    begin = time.perf_counter()
    answer = call(found, action="count")

    assert time.perf_counter() - begin < 30
    assert answer.startswith("Codex: 26000\n")
