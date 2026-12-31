from __future__ import annotations

import sqlite3
from contextlib import closing
from random import Random

import pytest
from pydantic import ValidationError

from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import CANNOT_KEEP, ForgetCall, HostEvent, MemoryUnavailable, RememberCall
from lingo_loop.memory.database import copy_memory, open_cleanup, write
from lingo_loop.memory.text_filter import fingerprint

from .conftest import add_setting, call, insert, memory_at, rows, source, take, yes_import

MORNING = "2026-03-02T10:00:00Z"
NOON = "2026-03-02T12:00:00Z"
STORY = "My neighbour play trumpet in night and I am very angry."
FACT = "the neighbour plays the trumpet at night"
YES = "Yes, forget it."


def forget(**call: object) -> str:
    with memory_at(NOON) as memory:
        return memory.forget(ForgetCall.model_validate(call))


def remember(**call: object) -> str:
    with memory_at(MORNING) as memory:
        return memory.remember(RememberCall.model_validate(call))


def tables() -> list[list[tuple[object, ...]]]:
    names = ("chats", "messages", "items", "uses", "facts", "levels", "teacher_texts", "settings")
    return [rows(f"SELECT * FROM {name}") for name in names]


def mistake(
    quote: str, pattern: str = "article-first-mention", **more: object
) -> dict[str, object]:
    return {"quote": quote, "better": f"the {quote}", "pattern": pattern} | more


def holds(part: bytes) -> bool:
    """Tell if a file below the learner folder has the bytes."""
    return any(part in p.read_bytes() for p in current_folder().root.rglob("*") if p.is_file())


def story(answer: str = YES) -> None:
    """Store the story with 2 mistakes, 1 fact and a teacher text, then the answer of the learner."""
    # A host gives an id of its own, so the default id of `take` would keep the story.
    take(MORNING, "message", STORY, message_id="story")
    remember(
        messages=[STORY],
        mistakes=[
            mistake(
                "neighbour play trumpet", "agreement-third-person-s", label="x", tag="agreement"
            ),
            mistake("in night"),
        ],
        facts=[{"kind": "story", "text": FACT, "message": STORY}],
    )
    take(MORNING, "reply", "Oh, a trumpet at night!")
    take(NOON, "message", answer, chat="2")


def test_forget_a_story() -> None:
    story()
    with memory_at(NOON) as memory:
        copy_memory(memory.db, memory.folder, 1, memory.clock())
    assert holds(b"trumpet")

    answer = forget(facts=[FACT], yes="forget it")

    assert answer == "forgotten: 1 message, 2 mistakes, 1 fact, 0 words"
    assert rows("SELECT text, state FROM messages ORDER BY id LIMIT 1") == [("", "forgotten")]
    for table in ("items", "uses", "facts", "teacher_texts"):
        assert rows(f"SELECT * FROM {table}") == []
    assert rows("SELECT DISTINCT state_at, state_day FROM chats") == [(None, None)]
    assert not holds(b"trumpet")


def test_no_copy_of_a_moved_row_stays() -> None:
    # With this seed and these sizes, the file keeps a copy when it is not written again.
    random = Random(68)
    take(MORNING, "reply", "Hello.")
    add = (
        "INSERT INTO messages (chat_id, host_message_id, origin, text, sent_at, day)"
        " VALUES (1, ?, 'live', ?, ?, '2026-03-02')"
    )
    with memory_at(MORNING) as memory:
        for number in range(60):
            if number == 30:
                memory.db.execute(add, ("story", "My trumpet " + "trumpet " * 30, "1"))
            memory.db.execute(add, (f"m{number}", "x" * random.randint(5, 900), "1"))
            if number and random.random() < 0.5:
                memory.db.execute(
                    "UPDATE messages SET text = ? WHERE host_message_id = ?",
                    ("y" * random.randint(5, 1500), f"m{random.randrange(number)}"),
                )
        memory.db.execute(add, ("yes", "yes", "2"))
        memory.forget(ForgetCall(messages=["My trumpet trumpet"], yes="yes"))

    assert not holds(b"trumpet")


def test_a_forgotten_message_stays_empty() -> None:
    story()
    forget(messages=["My neighbour play trumpet in"], yes="forget it")

    take(NOON, "message", STORY, message_id="story")

    assert rows("SELECT text, state FROM messages ORDER BY id LIMIT 1") == [("", "forgotten")]


def test_a_forgotten_message_keeps_a_fingerprint() -> None:
    long, short = "I has a very old red bicycle", "I has a trumpet now"
    take(MORNING, "message", long)
    take(MORNING, "message", short)
    take(NOON, "message", YES, chat="2")

    forget(messages=[long, short], yes="forget it")

    assert rows("SELECT text, state, fingerprint FROM messages ORDER BY id LIMIT 2") == [
        ("", "forgotten", fingerprint(long)),
        ("", "forgotten", None),
    ]
    assert fingerprint(long) is not None


@pytest.mark.parametrize("yes", ["yes forget it", "", "n", "👍", " ", "!"])
def test_a_yes_that_the_learner_did_not_write(yes: str) -> None:
    story("no")
    before = tables()

    answer = forget(facts=[FACT], yes=yes)

    assert answer.startswith("Nothing is removed")
    assert tables() == before


def test_forget_with_a_locked_memory() -> None:
    story()
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(MemoryUnavailable) as failure:
            forget(facts=[FACT], yes="forget it")

    assert failure.value.status_line == CANNOT_KEEP


def cleanup_open() -> bool:
    with memory_at(NOON) as memory:
        return memory.health().cleanup_open


def test_a_locked_file_after_the_delete_still_answers_forgotten() -> None:
    story()
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:

        def lock(statement: str) -> None:
            if statement == "VACUUM":
                other.execute("BEGIN IMMEDIATE")

        with memory_at(NOON) as memory:
            memory.db.set_trace_callback(lock)
            answer = memory.forget(ForgetCall(facts=[FACT], yes="forget it"))

    assert answer == "forgotten: 1 message, 2 mistakes, 1 fact, 0 words"
    assert cleanup_open()

    assert remember(settings=[{"name": "corrections", "value": "more"}]) == "ok"

    assert not holds(b"trumpet")
    assert not cleanup_open()


def test_a_reader_that_holds_the_log() -> None:
    story()
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:
        other.execute("BEGIN")
        other.execute("SELECT count(*) FROM messages").fetchone()
        assert forget(facts=[FACT], yes="forget it").startswith("forgotten: 1 message")
        assert cleanup_open()

    assert "fits no row" in forget(facts=[FACT], yes="forget it")

    assert not holds(b"trumpet")
    assert not cleanup_open()


def test_a_delete_of_another_chat_during_the_cleanup_keeps_its_mark() -> None:
    story()
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:

        def delete(statement: str) -> None:
            if statement.startswith("PRAGMA wal_checkpoint"):
                with write(other):
                    open_cleanup(other)

        with memory_at(NOON) as memory:
            memory.db.set_trace_callback(delete)
            memory.forget(ForgetCall(facts=[FACT], yes="forget it"))

    assert cleanup_open()


def test_a_delete_that_stops_opens_no_cleanup() -> None:
    story()
    before = tables()
    (current_folder().backups / "x").mkdir(parents=True)

    with pytest.raises(MemoryUnavailable) as failure:
        forget(facts=[FACT], yes="forget it")

    assert failure.value.status_line == CANNOT_KEEP
    assert tables() == before
    assert not cleanup_open()


def test_forget_with_no_yes_only_says() -> None:
    story()
    before = tables()

    answer = forget(facts=[FACT])

    assert '2026-03-02: "My neighbour play trumpet in"' in answer
    assert "2 mistakes, 1 fact, 0 words" in answer
    assert tables() == before


def first_story() -> None:
    """Store the story of the first message with the call of the second turn."""
    take(MORNING, "message", "My neighbour had a zebra party.", message_id="story")
    take(MORNING, "message", "why?")
    remember(
        messages=["My neighbour had a zebra", "why?"],
        facts=[
            {
                "kind": "story",
                "text": "The neighbour had a party",
                "message": "My neighbour had a zebra",
            }
        ],
    )
    take(NOON, "message", YES, chat="2")


def test_a_story_of_an_older_message_goes_by_its_fact() -> None:
    first_story()

    answer = forget(facts=["The neighbour had a party"], yes="yes")

    assert answer == "forgotten: 1 message, 0 mistakes, 1 fact, 0 words"
    assert not holds(b"zebra")
    assert rows("SELECT text FROM messages WHERE text = 'why?'") == [("why?",)]


def test_the_preview_names_the_message_of_the_story() -> None:
    first_story()

    answer = forget(facts=["The neighbour had a party"])

    assert '"My neighbour had a zebra"' in answer
    assert "why?" not in answer


def test_a_name_that_fits_two_facts() -> None:
    take(MORNING, "message", "My exam is in May.")
    told = {"message": "My exam is in May"}
    remember(
        messages=["My exam is in May"],
        facts=[
            {"kind": "goal", "text": "the exam is in May"} | told,
            {"kind": "situation", "text": "the exam room is new"} | told,
        ],
    )
    take(NOON, "message", YES)
    before = tables()

    answer = forget(facts=["exam"], yes="forget it")

    assert '"exam" fits more than one row' in answer
    assert tables() == before


def test_a_name_that_fits_no_row_stops_the_others() -> None:
    story()
    before = tables()

    answer = forget(facts=[FACT], words=["bargain"], yes="forget it")

    assert '"bargain" fits no row' in answer
    assert tables() == before


def test_a_fact_that_is_no_story_keeps_its_message() -> None:
    take(MORNING, "message", "I like jazz very much.")
    remember(
        messages=["I like jazz"],
        facts=[{"kind": "interest", "text": "likes jazz", "message": "I like jazz"}],
    )
    take(NOON, "message", YES)

    assert forget(facts=["likes jazz"], yes="forget it").startswith("forgotten: 0 messages")

    assert rows("SELECT count(*) FROM facts") == [(0,)]
    assert rows("SELECT count(*) FROM messages WHERE state = 'forgotten'") == [(0,)]


def test_the_same_text_two_times_goes_two_times() -> None:
    take(MORNING, "message", STORY, message_id="story")
    take(NOON, "message", STORY, chat="2", message_id="again")
    take(NOON, "message", YES)

    forget(messages=["My neighbour play trumpet in"], yes="forget it")

    assert not holds(b"trumpet")


def test_a_word_goes_with_its_uses() -> None:
    take(MORNING, "message", PHONE)
    remember(
        messages=[PHONE],
        words=[{"word": "bargain"}],
        mistakes=[mistake("a bargan", word="bargain")],
    )
    take(NOON, "message", YES)

    assert forget(words=["a Bargain"], yes="forget it") == (
        "forgotten: 0 messages, 0 mistakes, 0 facts, 1 word"
    )

    assert rows("SELECT kind FROM items") == [("pattern",)]
    assert rows("SELECT count(*) FROM uses") == [(1,)]
    assert rows("SELECT state FROM messages ORDER BY id LIMIT 1") == [("checked",)]


PHONE = "Yesterday I bought new phone, a bargan."


def test_a_pattern_with_another_use_stays() -> None:
    story()
    take(NOON, "message", "I sleep bad in night.")
    remember(messages=["I sleep bad"], mistakes=[mistake("sleep bad in night")])
    take(NOON, "message", YES)

    forget(messages=["My neighbour play trumpet in"], yes="forget it")

    assert rows("SELECT key FROM items") == [("article-first-mention",)]
    assert rows("SELECT quote FROM uses") == [("sleep bad in night",)]


def test_a_word_with_a_use_elsewhere_loses_its_sentence() -> None:
    take(MORNING, "message", "The trumpet is loud.")
    remember(messages=["The trumpet"], words=[{"word": "loud"}, {"word": "trumpet"}])
    take(MORNING, "message", "It is loud here.")
    remember(messages=["It is loud"], right_uses=[{"quote": "loud here", "item": "loud"}])
    insert("levels", skill="writing", band="B1", source="texts", message_id=1, created_at="x")
    with memory_at(MORNING) as memory:
        memory.db.execute("UPDATE items SET sentence = 'The trumpet is loud.'")
    take(NOON, "message", YES)

    forget(messages=["The trumpet is loud"], yes="forget it")

    assert rows("SELECT key, sentence, message_id FROM items") == [("loud", None, None)]
    assert rows("SELECT count(*) FROM levels") == [(0,)]


def test_a_call_needs_a_name() -> None:
    with pytest.raises(ValidationError):
        ForgetCall.model_validate({"yes": "yes"})


@pytest.mark.parametrize(
    "correction", [{"replaces": FACT}, {"replaces": FACT, "text": FACT, "on_day": "2026-05-10"}]
)
def test_forget_a_corrected_fact_removes_the_message_that_told_it(
    correction: dict[str, object],
) -> None:
    take(MORNING, "message", STORY, message_id="story")
    told: dict[str, object] = {"kind": "story", "text": FACT, "message": STORY}
    remember(messages=[STORY], facts=[told])
    take(MORNING, "message", "No, it is a drum.", message_id="correction")
    fact = told | {"text": "the neighbour plays the drum", "message": "No, it is a drum"}
    fact |= correction
    remember(messages=["No, it is a drum"], facts=[fact])
    take(NOON, "message", YES, chat="2")

    forget(facts=[fact["text"]], yes="forget it")

    assert not holds(b"trumpet in night")


def test_one_quote_with_two_patterns_is_two_mistakes() -> None:
    text = "My brother work at night"
    take(MORNING, "message", text)
    remember(
        messages=[text],
        mistakes=[
            mistake("brother work", "agreement-third-person-s", label="x", tag="agreement"),
            mistake("brother work"),
        ],
    )
    take(NOON, "message", YES)

    assert forget(messages=[text], yes="forget it") == (
        "forgotten: 1 message, 2 mistakes, 0 facts, 0 words"
    )


@pytest.mark.parametrize("yes", ["👍", "👍\ufe0f"])
def test_a_yes_that_is_only_an_emoji(yes: str) -> None:
    story(yes)

    assert forget(facts=[FACT], yes=yes).startswith("forgotten: 1 message")


@pytest.mark.parametrize(
    "message, yes",
    [("👍🏽", "👍"), ("👍", "👍🏽"), ("👍\ufe0f", "👍"), ("👍", "👍\ufe0f")],
)
def test_an_emoji_yes_with_another_skin_tone(message: str, yes: str) -> None:
    story(message)

    assert forget(facts=[FACT], yes=yes).startswith("forgotten: 1 message")


@pytest.mark.parametrize(
    "message, yes",
    [("👎", "👍"), ("👍 but wait", "👍"), ("\ufe0f", "\ufe0f"), ("🏽", "🏽"), ("👍", "\ufe0f")],
)
def test_an_emoji_that_is_no_yes(message: str, yes: str) -> None:
    story(message)
    before = tables()

    assert forget(facts=[FACT], yes=yes).startswith("Nothing is removed")
    assert tables() == before


def test_a_short_complete_message_goes_by_its_name() -> None:
    take(MORNING, "message", "I am tired")
    take(MORNING, "message", "I am tired of my job")
    take(NOON, "message", YES)

    answer = forget(messages=["I am tired"], yes="forget it")

    assert answer.startswith("forgotten: 1 message")
    assert rows("SELECT text FROM messages WHERE state != 'forgotten' ORDER BY id") == [
        ("I am tired of my job",),
        (YES,),
    ]


def test_five_words_that_fit_two_messages_change_nothing() -> None:
    take(MORNING, "message", "I am tired of work")
    take(MORNING, "message", "I am tired of work today")
    take(NOON, "message", YES)

    answer = forget(messages=["I am tired of work"], yes="forget it")

    assert '"I am tired of work" fits more than one row' in answer


@pytest.mark.parametrize(
    "yes, machine_text, answer",
    [
        ("no", "<a-b>yes forget it now</a-b>", "Nothing is removed"),
        (YES, "<a-b>done</a-b>", "forgotten: 1 message"),
    ],
)
def test_a_machine_message_is_no_yes(yes: str, machine_text: str, answer: str) -> None:
    story(yes)
    machine = HostEvent("message", "claude_code", "2", "machine", machine_text, unknown_form=True)
    with memory_at("2026-03-02T12:01:00Z") as memory:
        memory.take_event(machine)

    assert forget(facts=[FACT], yes="forget it").startswith(answer)


LATER = "2026-03-02T13:00:00Z"
IMPORTED_TEXTS = [f"I am agree with plan number {n}." for n in range(3)]
PIANO = "I has a very old red piano."
BICYCLE = "I has a very old red bicycle"
TRUMPET = "My neighbour plays the trumpet at night"
ROWS = "SELECT text, state FROM messages WHERE origin = 'imported' ORDER BY id"


def imported_with_a_mistake() -> None:
    """Import 3 messages, store one mistake and a teacher text, then the yes of the learner."""
    yes_import(source("codex", *IMPORTED_TEXTS))
    add_setting("import_offer", '"2026-03-02"')
    remember(batches=[1], mistakes=[mistake("am agree")])
    take(MORNING, "reply", "You agree with the plan!")
    take(NOON, "message", YES, chat="2")


def import_again(*texts: str, name: str = "codex") -> str:
    take(LATER, "message", "yes, import again")
    return call(source(name, *texts), action="import", sources=[name], yes="yes, import again")


def test_forget_the_imported_messages() -> None:
    imported_with_a_mistake()
    before = tables()

    preview = forget(imported=True)

    assert "3 imported messages\n1 mistake, 0 facts, 0 words" in preview
    assert "agree" not in preview
    assert tables() == before

    answer = forget(imported=True, yes="forget it")

    assert answer == "forgotten: 3 messages, 1 mistake, 0 facts, 0 words"
    assert rows(ROWS) == []
    for table in ("uses", "items", "teacher_texts"):
        assert rows(f"SELECT * FROM {table}") == []
    assert rows("SELECT * FROM chats WHERE host_chat_id = 'import'") == []
    assert rows("SELECT name FROM settings WHERE name LIKE 'import%' ORDER BY name") == [
        ("import_offer",)
    ]
    assert not holds(b"agree with plan")


def test_a_new_yes_imports_them_again() -> None:
    imported_with_a_mistake()
    forget(imported=True, yes="forget it")

    assert import_again(*IMPORTED_TEXTS).startswith("stored: 3\n")

    assert sorted(rows(ROWS)) == [(text, "unchecked") for text in IMPORTED_TEXTS]


def test_a_message_forgotten_alone_stays_forgotten() -> None:
    yes_import(source("codex", BICYCLE, PIANO))
    take(NOON, "message", YES, chat="2")
    forget(messages=[BICYCLE], yes="forget it")

    assert forget(imported=True, yes="forget it").startswith("forgotten: 1 message,")
    assert rows("SELECT count(*) FROM chats WHERE host_chat_id = 'import'") == [(1,)]
    import_again(BICYCLE, PIANO)

    assert rows(ROWS) == [("", "forgotten"), (PIANO, "unchecked")]


def test_a_name_in_the_same_call_keeps_the_fingerprint() -> None:
    yes_import(source("codex", BICYCLE, PIANO))
    take(NOON, "message", YES, chat="2")

    answer = forget(messages=[BICYCLE], imported=True, yes="forget it")

    assert answer.startswith("forgotten: 2 messages,")
    assert rows("SELECT fingerprint FROM messages WHERE origin = 'imported'") == [
        (fingerprint(BICYCLE),)
    ]


@pytest.mark.parametrize(
    "found",
    [
        (TRUMPET, BICYCLE),
        ("MY NEIGHBOUR plays the trumpet - at night!", "i has a very old, red bicycle?"),
    ],
    ids=["same form", "other capitals and marks"],
)
def test_a_forgotten_text_comes_back_from_no_source(found: tuple[str, str]) -> None:
    take(MORNING, "message", TRUMPET, message_id="live")
    yes_import(source("codex", BICYCLE))
    take(NOON, "message", YES, chat="2")
    forget(messages=[TRUMPET, BICYCLE], yes="forget it")

    later = source("claude_code", *found)
    assert call(later, action="count").startswith("Claude Code: 0\n")
    assert import_again(*found, name="claude_code").startswith("stored: 0\n")

    assert not holds(b"trumpet")
    assert not holds(b"bicycle")


def test_no_imported_message() -> None:
    take(MORNING, "message", TRUMPET, message_id="live")
    take(NOON, "message", YES)

    answer = forget(imported=True, yes="forget it")

    assert answer == "forgotten: 0 messages, 0 mistakes, 0 facts, 0 words"
    assert rows("SELECT text FROM messages ORDER BY id") == [(TRUMPET,), (YES,)]
