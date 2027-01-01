from __future__ import annotations

import json
import multiprocessing
import sqlite3
from contextlib import closing
from multiprocessing.synchronize import Barrier
from pathlib import Path

import pytest

from lingo_loop.hook import _READERS  # pyright: ignore[reportPrivateUsage]
from lingo_loop.hosts.claude_code.events import read_event
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import CANNOT_READ, HostEvent, MemoryUnavailable, events, open_memory

from .conftest import add_setting, entries, memory_at, rows, take
from .test_remember import PHONE, mistake, remember

MORNING = "2026-03-02T10:00:00Z"
LATER = "2026-03-02T11:00:00Z"


def test_same_event_twice_is_one_row() -> None:
    take(MORNING, "message", "I have new laptop", message_id="m1")
    take(LATER, "message", "I have new laptop", message_id="m1")

    assert rows("SELECT text, state, day FROM messages") == [
        ("I have new laptop", "unchecked", "2026-03-02")
    ]


def _save_at_the_barrier(folder: LearnerFolder, host: str, barrier: Barrier) -> None:
    with open_memory(folder) as memory:
        barrier.wait(timeout=30)
        memory.take_event(HostEvent("message", host, "1", "m1", "I have new laptop"))


def test_two_hosts_at_the_same_moment() -> None:
    memory_at(MORNING).db.close()
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    hosts = [
        context.Process(target=_save_at_the_barrier, args=(current_folder(), host, barrier))
        for host in ("claude_code", "codex")
    ]
    for process in hosts:
        process.start()
    for process in hosts:
        process.join(timeout=60)

    assert [process.exitcode for process in hosts] == [0, 0]
    assert rows("SELECT count(*) FROM messages") == [(2,)]


def test_unchecked_message_of_a_closed_chat_shows() -> None:
    take(MORNING, "message", "Yesterday I bought new phone.")

    state = take(LATER, "start", chat="2")

    assert state is not None
    assert entries(state, "NOT CHECKED") == ["Yesterday I bought new phone."]


def test_task_and_goodbye_both_show() -> None:
    take(MORNING, "reply", "Write to the landlord about the heating.")
    take(MORNING, "message", "bye")
    take(MORNING, "reply", "See you! Tell me what he said.")

    state = take(LATER, "start", chat="2")

    assert state is not None
    exchange = entries(state, "LAST EXCHANGE")
    assert any("Write to the landlord about the heating." in entry for entry in exchange)
    assert any("See you! Tell me what he said." in entry for entry in exchange)
    assert any(entry.endswith("Learner: bye") for entry in exchange)


def test_only_three_replies_stay() -> None:
    take(MORNING, "reply", "other chat", chat="2")
    for number in range(1, 5):
        take(MORNING, "reply", f"reply {number}")

    assert rows("SELECT text FROM teacher_texts ORDER BY id") == [
        ("other chat",),
        ("reply 2",),
        ("reply 3",),
        ("reply 4",),
    ]


def test_current_state_prints_nothing() -> None:
    assert take(MORNING, "start") is not None

    assert take(LATER, "message", "I have new laptop") is None


def test_write_of_another_chat_makes_the_state_old() -> None:
    take(MORNING, "start")
    take(LATER, "message", "I have new laptop", chat="2")

    state = take("2026-03-02T12:00:00Z", "message", "Hello again")

    assert state is not None
    assert "I have new laptop" in entries(state, "NOT CHECKED")
    assert take("2026-03-02T13:00:00Z", "message", "One more") is None


def test_new_learner_day_prints_a_new_state() -> None:
    # Lisbon is at UTC+1 in summer.
    take("2026-07-01T22:50:00Z", "start")

    state = take("2026-07-01T23:10:00Z", "message", "I can not sleep")

    assert state is not None
    assert entries(state, "TODAY") == [
        "2026-07-02, Thursday, 00:10. New learner. Host: Claude Code. "
        "AI provider: not known, set up in Claude Code."
    ]


def test_chat_with_no_state_gets_it_with_the_message() -> None:
    state = take(MORNING, "message", "I have new laptop", host="codex")

    assert state is not None
    assert entries(state, "TODAY") == [
        "2026-03-02, Monday, 10:00. New learner. Host: Codex. AI provider: not known, set up in Codex."
    ]
    assert "I have new laptop" not in state


def test_pasted_log_is_not_evidence() -> None:
    log = "\n".join(f"2026-03-02 10:00:{second:02} worker failed" for second in range(40))
    take(MORNING, "message", log)

    assert rows("SELECT state, text FROM messages") == [("not_evidence", "[removed]")]


def test_other_script_and_emoji_are_not_evidence() -> None:
    take(MORNING, "message", "Здравей")
    take(MORNING, "message", "👍")

    assert rows("SELECT state FROM messages") == [("not_evidence",), ("not_evidence",)]


def test_the_same_reply_twice_is_one_row() -> None:
    take(MORNING, "reply", "Tell me about your day.")
    take(LATER, "reply", "Tell me about your day.")

    assert rows("SELECT count(*) FROM teacher_texts") == [(1,)]


def test_state_still_prints_when_the_memory_is_locked() -> None:
    take(MORNING, "message", "Yesterday I bought new phone.")
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        state = take(LATER, "start", chat="2")

    assert state is not None
    assert "Yesterday I bought new phone." in state
    assert rows("SELECT state_at FROM chats WHERE host_chat_id = '2' AND state_at NOT NULL") == []


def test_strange_texts(home: Path) -> None:
    for text in ("\ud800 hi", "👍", "x " * 50_000):
        take(MORNING, "message", text, message_id=str(len(text)))
    take(MORNING, "reply", "\ud800 " + "y\n" * 50_000)

    state = take(LATER, "start", chat="2")

    assert rows("SELECT count(*) FROM messages") == [(3,)]
    assert rows("SELECT text FROM messages ORDER BY id LIMIT 1") == [("? hi",)]
    assert state is not None
    assert len(state) <= 8000


def test_after_a_compaction_the_texts_of_this_chat_show() -> None:
    take(MORNING, "reply", "Write to the landlord.")
    take(LATER, "reply", "Tell me about the match.", chat="2")

    state = take("2026-03-02T12:00:00Z", "start", compacted=True)

    assert state is not None
    exchange = entries(state, "LAST EXCHANGE")
    assert exchange == ["Teacher, 2026-03-02 10:00: Write to the landlord."]


def test_an_unknown_form_is_stored_and_counted() -> None:
    prompt = "<task-notification>\n<status>completed</status>\n</task-notification>"
    raw = json.dumps({"session_id": "1", "prompt_id": "a", "prompt": prompt})
    event = read_event("message", raw)
    assert event is not None

    with memory_at(MORNING) as memory:
        memory.take_event(event)
        assert memory.health().unknown_form == 1

    assert rows("SELECT state, text FROM messages") == [("unknown_form", prompt)]
    state = take(LATER, "start", chat="2")
    assert state is not None
    assert "completed" not in state


LANDLORD = "Did the landlord ever answer?"
NOTICE = "Bot notice, one time, also in the first reply. Opener hour: 18:00."


def _bot(
    moment: str, event: str, text: str = "", kind: str = "learner", host: str = "orca"
) -> str | None:
    """Give one event of the main chat of the bot."""
    return take(moment, event, text, chat="bot", host=host, kind=kind)


def _opener(moment: str, text: str = LANDLORD) -> None:
    """Make one opener run with its text."""
    _bot(moment, "message", kind="opener")
    _bot(moment, "reply", text)


def _texts() -> list[tuple[object, ...]]:
    # An opener run with no stored text has an empty row.
    return rows("SELECT kind, text FROM teacher_texts WHERE text != '' ORDER BY id")


def test_an_opener_run_gets_the_state() -> None:
    assert _bot(MORNING, "message", "Hello") is not None

    state = _bot(LATER, "message", "Write your opener now.", kind="opener")

    assert state is not None
    assert state.startswith("LEARNER STATE.")
    assert rows("SELECT text FROM messages") == [("Hello",)]
    assert rows("SELECT turn FROM chats") == [("opener",)]


def test_the_reply_has_the_kind_of_its_turn() -> None:
    _opener(MORNING)
    _bot(LATER, "message", "No, he is silent.")
    _bot(LATER, "reply", "And then?")

    assert _texts() == [("opener", LANDLORD), ("reply", "And then?")]


@pytest.mark.parametrize("text", ["", "  \n", "NO_REPLY", " NO_REPLY\n"])
def test_no_opener_from_an_empty_text(text: str) -> None:
    _opener(MORNING, text)

    assert _texts() == []


def test_the_retry_after_an_empty_text_gives_the_opener() -> None:
    _opener(MORNING, "")
    _bot(LATER, "reply", LANDLORD)

    assert _texts() == [("opener", LANDLORD)]


def test_one_opener_for_one_run() -> None:
    _opener(MORNING)
    _bot(LATER, "reply", LANDLORD)

    assert _texts() == [("opener", LANDLORD)]


def test_two_runs_with_one_text_are_two_openers() -> None:
    _opener(MORNING)
    _opener("2026-03-04T18:00:00Z")

    assert _texts() == [("opener", LANDLORD)] * 2


@pytest.mark.parametrize(
    ("first", "kinds"), [(LANDLORD, ["opener", "reply"]), ("NO_REPLY", ["reply"])]
)
def test_a_reply_after_the_opener_run_is_no_opener(first: str, kinds: list[str]) -> None:
    _opener(MORNING, first)
    _bot(LATER, "reply", "The update is finished.")

    assert [kind for kind, _ in _texts()] == kinds


def test_a_message_during_an_opener_run() -> None:
    _bot(MORNING, "message", kind="opener")
    _bot(MORNING, "message", "I have new laptop")
    _bot(LATER, "reply", "Nice! What do you use it for?")

    assert _texts() == [("reply", "Nice! What do you use it for?")]


def _foreign(moment: str, reply: str = "Nothing is waiting.", kind: str = "other") -> None:
    """Make one turn that is not of the lesson, with its reply."""
    _bot(moment, "message", kind=kind)
    _bot(moment, "reply", reply)


def test_a_foreign_run_before_the_first_message_keeps_the_bot_notice() -> None:
    _foreign(MORNING)

    state = _bot(LATER, "message", "hi")

    assert not _notice_is_stored()
    assert state is not None
    assert NOTICE in entries(state, "PERMITTED NOW")


def test_foreign_replies_keep_the_open_task() -> None:
    _bot(MORNING, "message", "Hello")
    _bot("2026-03-02T10:01:00Z", "reply", "Write to the landlord.")
    for _ in range(3):
        _foreign("2026-03-02T10:30:00Z")

    state = _bot(LATER, "start")

    assert state is not None
    assert entries(state, "LAST EXCHANGE") == [
        "Learner: Hello",
        "Teacher, 2026-03-02 10:01: Write to the landlord.",
    ]


def test_a_foreign_run_after_a_broken_opener_run_stores_no_opener() -> None:
    _bot(MORNING, "message", kind="opener")
    _foreign(LATER)

    assert _texts() == []


@pytest.mark.parametrize("line", ["This bot is private", "This bot is private."])
def test_the_reply_to_a_stranger_is_not_kept(line: str) -> None:
    _foreign(MORNING, line, "stranger")

    assert _texts() == []


@pytest.mark.parametrize("line", ["This bot is private", "This bot is private.\n"])
def test_the_private_line_is_not_kept_when_the_stranger_was_not_recorded(line: str) -> None:
    _bot(MORNING, "message", "hi")
    _bot(LATER, "reply", line)

    assert _texts() == []


def test_an_opener_run_with_no_stored_text_does_not_show() -> None:
    _bot(MORNING, "message", "Hello")
    _bot("2026-03-02T10:01:00Z", "reply", "Write to the landlord.")
    _bot(LATER, "message", kind="opener")

    state = take(LATER, "start", chat="other")

    assert state is not None
    assert entries(state, "LAST OPENER") == []
    assert entries(state, "LAST EXCHANGE") == [
        "Learner: Hello",
        "Teacher, 2026-03-02 10:01: Write to the landlord.",
    ]


@pytest.mark.parametrize(
    ("kind", "line"), [("other", "Nothing is waiting."), ("stranger", "This bot is private.")]
)
def test_a_double_end_of_a_foreign_turn_stores_nothing(kind: str, line: str) -> None:
    _foreign(MORNING, line, kind)
    _bot(MORNING, "reply", line)

    assert _texts() == []
    assert not _notice_is_stored()

    _bot(LATER, "message", "hi")
    _bot(LATER, "reply", "Hello! What is new?")

    assert _texts() == [("reply", "Hello! What is new?")]
    assert _notice_is_stored()


def test_an_opener_run_ends_a_foreign_turn() -> None:
    _foreign(MORNING)
    _opener(LATER)

    assert _texts() == [("opener", LANDLORD)]


def test_an_empty_reply_keeps_a_foreign_turn() -> None:
    _foreign(MORNING, "")
    _bot(LATER, "reply", "Nothing is waiting.")

    assert _texts() == []


@pytest.mark.parametrize("reply", ["Nothing is waiting.", "NO_REPLY"])
def test_the_lesson_goes_on_after_a_foreign_turn(reply: str) -> None:
    _foreign(MORNING, reply)

    _bot(LATER, "message", "hi")
    _bot(LATER, "reply", "Hello! What is new?")

    assert rows("SELECT text FROM messages") == [("hi",)]
    assert _texts() == [("reply", "Hello! What is new?")]


def test_a_new_opener_deletes_the_answered_ones() -> None:
    _opener("2026-03-02T18:00:00Z", "one")
    _opener("2026-03-04T18:00:00Z", "two")
    take("2026-03-05T10:00:00Z", "message", "Hello again", host="codex")

    _opener("2026-03-06T18:00:00Z", "three")

    assert _texts() == [("opener", "three")]


def test_a_new_opener_keeps_the_unanswered_ones() -> None:
    _bot("2026-03-01T10:00:00Z", "message", "Hello")
    _opener("2026-03-02T18:00:00Z", "one")
    _opener("2026-03-04T18:00:00Z", "two")

    _opener("2026-03-08T18:00:00Z", "three")

    assert _texts() == [("opener", "one"), ("opener", "two"), ("opener", "three")]


def _notice_is_stored() -> bool:
    return bool(rows("SELECT 1 FROM settings WHERE name = 'bot_notice'"))


def test_the_bot_notice_is_given_one_time() -> None:
    state = _bot(MORNING, "message", "Hello")
    assert state is not None
    assert NOTICE in entries(state, "PERMITTED NOW")

    _bot(LATER, "reply", "Hi! What do you want to write today?")

    assert rows("SELECT value, updated_at FROM settings WHERE name = 'bot_notice'") == [
        ("2026-03-02T11:00:00.000000Z", "2026-03-02T11:00:00.000000Z")
    ]
    state = _bot("2026-03-02T12:00:00Z", "start")
    assert state is not None
    assert "Bot notice" not in state

    _bot("2026-03-02T13:00:00Z", "reply", "See you!")
    assert rows("SELECT value FROM settings WHERE name = 'bot_notice'") == [
        ("2026-03-02T11:00:00.000000Z",)
    ]


def test_no_bot_notice_while_the_openers_are_off() -> None:
    add_setting("openers", "off")

    state = _bot(MORNING, "message", "hi there")

    assert state is not None
    assert "Bot notice" not in state


def test_an_opener_and_another_host_do_not_give_the_bot_notice() -> None:
    _opener(MORNING)
    _bot(LATER, "reply", "What is new?", host="claude_code")

    assert not _notice_is_stored()
    state = _bot(LATER, "start", host="claude_code")
    assert state is not None
    assert "Bot notice" not in state


def test_a_new_bot_chat_gets_the_state_with_its_first_message() -> None:
    assert _bot(MORNING, "start") is None

    state = _bot(MORNING, "message", "Hello")

    assert state is not None
    assert state.startswith("LEARNER STATE.")


def test_a_compacted_bot_chat_of_the_learner_gets_the_state() -> None:
    _bot(MORNING, "message", "Hello")

    assert take(LATER, "start", chat="bot", host="orca", compacted=True) is not None


@pytest.mark.parametrize("text", [LANDLORD, ""], ids=["stored", "in progress"])
def test_a_bot_chat_with_an_opener_run_gets_the_state(text: str) -> None:
    _opener(MORNING, text)

    assert _bot(LATER, "start") is not None


def test_a_locked_memory_that_cannot_be_read_gives_only_that_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    memory_at(MORNING).db.close()

    def broken(*args: object, **fields: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(events, "read_state", broken)
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        with pytest.raises(MemoryUnavailable) as error:
            _bot(MORNING, "message", "Hello")

    assert error.value.status_line == CANNOT_READ


def test_the_notes_with_a_locked_memory_name_the_channel_of_the_message() -> None:
    _foreign(MORNING)
    with closing(sqlite3.connect(current_folder().memory, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        state = take(LATER, "message", "Hello", chat="bot", host="orca", channel="telegram")

    assert state is not None
    assert state.startswith("MEMORY STATUS: cannot keep\nLEARNER STATE.")
    assert "Channel: telegram." in state


def test_two_hosts_use_one_pattern() -> None:
    lamp = "I bought new lamp."
    take(MORNING, "message", PHONE, host="codex")
    remember(MORNING, messages=[PHONE], mistakes=[mistake()])
    _bot(LATER, "message", lamp)
    remember(LATER, messages=[lamp], mistakes=[mistake("new lamp")])

    assert rows("SELECT key FROM items") == [("article-first-mention",)]
    assert rows("SELECT count(*) FROM uses JOIN items ON items.id = uses.item_id") == [(2,)]


def test_a_mistake_of_another_chat_makes_the_bot_state_old() -> None:
    _bot("2026-03-02T08:00:00Z", "message", "Good morning")
    take("2026-03-02T08:30:00Z", "message", PHONE)
    remember("2026-03-02T08:31:00Z", messages=[PHONE], mistakes=[mistake()])

    first = _bot(MORNING, "message", "Hello")
    second = _bot(LATER, "message", "I am back")

    assert first is not None
    assert PHONE in first
    assert "article-first-mention" in first
    assert second is None
    assert rows("SELECT state_at, state_day FROM chats WHERE host = 'orca'") == [
        ("2026-03-02T10:00:00.000000Z", "2026-03-02")
    ]


def _recorded(moment: str, host: str, event: str) -> str | None:
    """Give one saved hook input of a host to the memory."""
    path = Path(__file__).parents[1] / "fixtures" / host / f"{event}.json"
    found = _READERS[host](event, path.read_text(encoding="utf-8"))
    assert found is not None
    with memory_at(moment) as memory:
        return memory.take_event(found)


NEW_HOSTS = ["codex", "hermes", "openclaw"]


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_a_mistake_of_another_host_comes_back(host: str) -> None:
    take("2026-03-01T10:00:00Z", "message", PHONE)
    remember("2026-03-01T10:01:00Z", messages=[PHONE], mistakes=[mistake()])

    state = _recorded(MORNING, host, "message")

    assert state is not None
    assert any("article-first-mention" in e for e in entries(state, "BRING BACK"))


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_another_chat_makes_the_state_old(host: str) -> None:
    assert _recorded(MORNING, host, "message") is not None
    take(LATER, "message", "I have new laptop", chat="2")

    state = take("2026-03-02T12:00:00Z", "message", "Hello again", chat="s-1", host=host)

    assert state is not None
    assert "I have new laptop" in state


@pytest.mark.parametrize("host", ["hermes", "openclaw"])
def test_a_compaction_in_a_plugin_host(host: str) -> None:
    assert _recorded(MORNING, host, "message") is not None

    assert _recorded(LATER, host, "start") is None

    assert rows("SELECT state_at, state_day FROM chats") == [(None, None)]
    assert take(LATER, "message", "Hello again", chat="s-1", host=host) is not None
    assert take(LATER, "message", "One more", chat="s-1", host=host) is None


@pytest.mark.parametrize("host", ["hermes", "openclaw"])
def test_a_start_of_an_unknown_chat_makes_nothing(host: str) -> None:
    assert _recorded(MORNING, host, "start") is None

    assert rows("SELECT count(*) FROM chats") == [(0,)]


def test_a_start_of_codex_prints_the_state() -> None:
    state = _recorded(MORNING, "codex", "start")

    assert state is not None
    assert state.startswith("LEARNER STATE.")
