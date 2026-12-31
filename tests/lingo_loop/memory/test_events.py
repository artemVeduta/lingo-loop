from __future__ import annotations

import json
import multiprocessing
import sqlite3
from contextlib import closing
from multiprocessing.synchronize import Barrier
from pathlib import Path

from lingo_loop.hosts.claude_code.events import read_event
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import HostEvent, open_memory

from .conftest import entries, memory_at, rows, take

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
