"""The save of one host event."""

from __future__ import annotations

import re
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from lingo_loop.memory.database import (
    CANNOT_KEEP,
    MemoryUnavailable,
    learner_day,
    reading,
    storable,
    time_text,
    write,
)
from lingo_loop.memory.names import holds, same_text
from lingo_loop.memory.numbers import KEPT_REPLIES
from lingo_loop.memory.openers import delete_answered
from lingo_loop.memory.state_text import read_state, render
from lingo_loop.memory.text_filter import REMOVED, clean_text

_PRIVATE = "This bot is private."
NOT_OWNER = f'NOT THE OWNER. Say only: "{_PRIVATE}"'
# Orca posts nothing for this text.
_NO_REPLY = "NO_REPLY"
NO_OPENER = f"NO OPENER. Write only: {_NO_REPLY}"
_ENGLISH_LETTER = re.compile("[A-Za-z]")
# The emoji style mark and the 5 skin tones, which do not change what an emoji says.
_EMOJI_VARIANT = re.compile("[\ufe0f\U0001f3fb-\U0001f3ff]")
# These hosts add text to a message only, so their start cannot give the state text.
_STATE_WITH_MESSAGE = ("hermes", "openclaw")


@dataclass(frozen=True)
class HostEvent:
    """One event of a chat, in the form that each host reader gives."""

    event: Literal["start", "message", "reply"]
    host: str
    chat_id: str
    message_id: str | None = None
    text: str = ""
    compacted: bool = False
    unknown_form: bool = False
    provider: str | None = None
    kind: Literal["learner", "opener", "nobody", "other", "stranger"] = "learner"
    channel: Literal["app", "telegram"] = "app"


def take_event(db: sqlite3.Connection, path: Path, now: datetime, event: HostEvent) -> str | None:
    """Save the event, and give the state text when the model needs it."""
    if event.event == "reply":
        _save_reply(db, now, event)
        return None
    if event.event == "start":
        if event.host in _STATE_WITH_MESSAGE:
            # A start can follow a compaction, so the next message gives the state text again.
            with write(db):
                db.execute(
                    "UPDATE chats SET state_at = NULL, state_day = NULL"
                    " WHERE host = ? AND host_chat_id = ?",
                    (event.host, event.chat_id),
                )
            return None
        with reading(path):
            chat = _find_chat(db, event.host, event.chat_id)
            # Anybody can open a bot chat, so its start gives no notes before the lesson is in it.
            if event.host == "orca" and not _has_lesson(db, chat):
                return None
        return _print_state(db, path, now, event, chat, present=None)
    if event.kind == "opener":
        chat = _begin_run(db, now, event, "opener")
        return _print_state(db, path, now, event, chat, present=None)
    if event.kind in ("other", "stranger"):
        _begin_run(db, now, event, "other")
        return None
    try:
        chat, message = _save_message(db, now, event)
    except MemoryUnavailable as error:
        if event.host != "orca" or error.status_line != CANNOT_KEEP:
            raise
        with reading(path):
            if _has_lesson(db, _find_chat(db, event.host, event.chat_id)):
                raise
        # Only a read of no stored chat: a second lock wait is too long, and the channel is not saved.
        return f"{CANNOT_KEEP}\n{_read_text(db, path, now, event, None, present=None)}"
    with reading(path):
        if not _is_old(db, now, chat):
            return None
    return _print_state(db, path, now, event, chat, present=message)


def _find_chat(db: sqlite3.Connection, host: str, chat_id: str) -> int | None:
    row = db.execute(
        "SELECT id FROM chats WHERE host = ? AND host_chat_id = ?", (host, chat_id)
    ).fetchone()
    return None if row is None else row[0]


def _has_lesson(db: sqlite3.Connection, chat: int | None) -> bool:
    """Tell if the learner wrote in this chat, or if an opener run is in it."""
    found = db.execute(
        "SELECT 1 FROM chats WHERE id = ?1 AND (turn = 'opener'"
        " OR EXISTS (SELECT 1 FROM messages WHERE chat_id = ?1 AND origin = 'live')"
        " OR EXISTS (SELECT 1 FROM teacher_texts WHERE chat_id = ?1 AND kind = 'opener'))",
        (chat,),
    ).fetchone()
    return found is not None


def chat_row(db: sqlite3.Connection, host: str, chat_id: str, now: datetime) -> int:
    """Give the row of a chat, and make it first if it is not there."""
    db.execute(
        "INSERT INTO chats (host, host_chat_id, changed_at) VALUES (?, ?, ?)"
        " ON CONFLICT (host, host_chat_id) DO NOTHING",
        (host, chat_id, time_text(now)),
    )
    chat = _find_chat(db, host, chat_id)
    assert chat is not None
    return chat


def mark_changed(db: sqlite3.Connection, chat: int, now: datetime) -> None:
    db.execute("UPDATE chats SET changed_at = ? WHERE id = ?", (time_text(now), chat))


def first_state(text: str) -> str:
    """Give the state of a new message from its filtered text."""
    return "unchecked" if _ENGLISH_LETTER.search(text.replace(REMOVED, "")) else "not_evidence"


def said(db: sqlite3.Connection, yes: str) -> bool:
    """Tell if the newest live message of the learner has these words."""
    newest = db.execute(
        "SELECT text FROM messages WHERE origin = 'live' AND state != 'unknown_form'"
        " ORDER BY sent_at DESC, id DESC LIMIT 1"
    ).fetchone()
    if newest is None:
        return False
    if not any(c.isalnum() for c in yes):
        # Marks and emoji have no words, so they must be the complete message.
        emoji = _EMOJI_VARIANT.sub("", yes).strip()
        return bool(emoji) and emoji == _EMOJI_VARIANT.sub("", newest[0]).strip()
    return holds(same_text(newest[0]), same_text(yes))


def _begin_run(
    db: sqlite3.Connection, now: datetime, event: HostEvent, turn: Literal["opener", "other"]
) -> int:
    """Record whose turn starts with no message of the learner, and give the id of the chat."""
    with write(db):
        chat = chat_row(db, event.host, event.chat_id, now)
        db.execute("UPDATE chats SET turn = ? WHERE id = ?", (turn, chat))
        if turn == "opener":
            # The host can send an opener whose text this memory never gets, so the run counts now.
            _add_teacher_text(db, chat, "opener", "", now)
    return chat


def _add_teacher_text(
    db: sqlite3.Connection, chat: int, kind: Literal["opener", "reply"], text: str, now: datetime
) -> None:
    db.execute(
        "INSERT INTO teacher_texts (chat_id, kind, text, sent_at, day) VALUES (?, ?, ?, ?, ?)",
        (chat, kind, text, time_text(now), learner_day(db, now).isoformat()),
    )


def _delete_empty_opener(db: sqlite3.Connection, chat: int) -> None:
    """Delete the row that the newest opener run of the chat made at its start."""
    db.execute(
        "DELETE FROM teacher_texts WHERE id ="
        " (SELECT max(id) FROM teacher_texts WHERE chat_id = ? AND kind = 'opener' AND text = '')",
        (chat,),
    )


def _begin_learner_turn(db: sqlite3.Connection, chat: int, channel: str) -> None:
    """Record the turn and its channel, and ask for a new state text when the channel is new."""
    db.execute("UPDATE chats SET turn = 'learner' WHERE id = ?", (chat,))
    db.execute(
        "UPDATE chats SET channel = ?1, state_at = NULL, state_day = NULL"
        " WHERE id = ?2 AND channel != ?1",
        (channel, chat),
    )


def _save_message(db: sqlite3.Connection, now: datetime, event: HostEvent) -> tuple[int, int]:
    """Store the message one time, and give the ids of its chat and of its row."""
    text = clean_text(storable(event.text))
    state = "unknown_form" if event.unknown_form else first_state(text)
    with write(db):
        chat = chat_row(db, event.host, event.chat_id, now)
        # Not `OR IGNORE`, which also hides a message with no id.
        added = db.execute(
            "INSERT INTO messages"
            " (chat_id, host_message_id, origin, state, text, sent_at, day)"
            " VALUES (?, ?, 'live', ?, ?, ?, ?) ON CONFLICT (chat_id, host_message_id) DO NOTHING",
            (
                chat,
                event.message_id,
                state,
                text,
                time_text(now),
                learner_day(db, now).isoformat(),
            ),
        ).rowcount
        if added:
            _begin_learner_turn(db, chat, event.channel)
            mark_changed(db, chat, now)
        (message,) = db.execute(
            "SELECT id FROM messages WHERE chat_id = ? AND host_message_id = ?",
            (chat, event.message_id),
        ).fetchone()
    return chat, message


def _end_turn(db: sqlite3.Connection, chat: int) -> str:
    """Give whose turn the reply is in, and end an opener run, so that it gives one opener."""
    (turn,) = db.execute("SELECT turn FROM chats WHERE id = ?", (chat,)).fetchone()
    # A host can report the end of one turn two times, so a reply does not end the turn `other`.
    db.execute("UPDATE chats SET turn = 'learner' WHERE id = ? AND turn = 'opener'", (chat,))
    return turn


def _save_reply(db: sqlite3.Connection, now: datetime, event: HostEvent) -> None:
    """Store the reply or the opener, and keep only the last replies of its chat."""
    text = storable(event.text)
    # An empty text does not end the turn, because Orca then asks for the text again.
    if not text.strip():
        return
    # A lock can hide from the memory that the turn is of a stranger.
    if text.strip().removesuffix(".") == _PRIVATE.removesuffix("."):
        return
    with write(db):
        chat = chat_row(db, event.host, event.chat_id, now)
        turn = _end_turn(db, chat)
        if turn == "opener":
            _delete_empty_opener(db, chat)
        if turn == "other" or text.strip() == _NO_REPLY:
            return
        kind = "opener" if turn == "opener" else "reply"
        newest = db.execute(
            "SELECT text FROM teacher_texts WHERE chat_id = ? ORDER BY id DESC LIMIT 1", (chat,)
        ).fetchone()
        # A host can report the end of one turn two times, but each opener run is a new opener.
        if kind == "reply" and newest == (text,):
            return
        if kind == "opener":
            delete_answered(db)
        elif event.host == "orca":
            db.execute(
                "INSERT INTO settings (name, value, updated_at) VALUES ('bot_notice', ?1, ?1)"
                " ON CONFLICT (name) DO NOTHING",
                (time_text(now),),
            )
        _add_teacher_text(db, chat, kind, text, now)
        db.execute(
            "DELETE FROM teacher_texts WHERE chat_id = ?1 AND kind = 'reply' AND id NOT IN ("
            "SELECT id FROM teacher_texts WHERE chat_id = ?1 AND kind = 'reply'"
            " ORDER BY id DESC LIMIT ?2)",
            (chat, KEPT_REPLIES),
        )
        mark_changed(db, chat, now)


def _is_old(db: sqlite3.Connection, now: datetime, chat: int) -> bool:
    """Tell if the model in this chat needs a new state text."""
    state_at, state_day = db.execute(
        "SELECT state_at, state_day FROM chats WHERE id = ?", (chat,)
    ).fetchone()
    if state_at is None or state_day != learner_day(db, now).isoformat():
        return True
    later = db.execute(
        "SELECT 1 FROM chats WHERE id != ? AND changed_at > ?", (chat, state_at)
    ).fetchone()
    return later is not None


def _read_text(
    db: sqlite3.Connection,
    path: Path,
    now: datetime,
    event: HostEvent,
    chat: int | None,
    *,
    present: int | None,
) -> str:
    """Make the state text, and write nothing."""
    with reading(path):
        stored = db.execute("SELECT channel FROM chats WHERE id = ?", (chat,)).fetchone()
        state = read_state(
            db,
            now,
            chat,
            host=event.host,
            provider=event.provider,
            compacted=event.compacted,
            present=present,
            channel=event.channel if stored is None else stored[0],
        )
    return render(state)


def _print_state(
    db: sqlite3.Connection,
    path: Path,
    now: datetime,
    event: HostEvent,
    chat: int | None,
    *,
    present: int | None,
) -> str:
    """Make the state text, and record that this chat has it."""
    text = _read_text(db, path, now, event, chat, present=present)
    # The text is still good when only this record fails, and the next message prints it again.
    with suppress(MemoryUnavailable), write(db):
        db.execute(
            "INSERT INTO chats (host, host_chat_id, changed_at, state_at, state_day)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT (host, host_chat_id)"
            " DO UPDATE SET state_at = excluded.state_at, state_day = excluded.state_day",
            (
                event.host,
                event.chat_id,
                time_text(now),
                time_text(now),
                learner_day(db, now).isoformat(),
            ),
        )
    return text
