"""The count and the save of the messages that the message sources give."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from pathlib import Path
from typing import Literal

from lingo_loop.memory.calls import ImportCall
from lingo_loop.memory.database import (
    MemoryUnavailable,
    learner_day,
    reading,
    storable,
    time_text,
    write,
)
from lingo_loop.memory.events import chat_row, first_state, mark_changed, said
from lingo_loop.memory.names import HOST_LABELS
from lingo_loop.memory.numbers import (
    BATCH_CHARACTERS,
    IMPORT_BATCH,
    IMPORT_CHARACTERS,
    IMPORT_GROUP,
    IMPORT_MESSAGES,
)
from lingo_loop.memory.providers import provider_name
from lingo_loop.memory.state_text import one_line
from lingo_loop.memory.text_filter import clean_text, fingerprint

_CHAT = "import"
_NO_YES = "Nothing is imported. The newest message of the learner does not have these words of yes."


@dataclass(frozen=True)
class FoundMessage:
    """One message of the person, as a message source gives it."""

    text: str
    sent_at: datetime


@dataclass(frozen=True)
class FoundSource:
    """The messages of one source, or the reason why there are none."""

    name: str
    messages: tuple[FoundMessage, ...] = ()
    problem: Literal["not found", "cannot read"] | None = None


@dataclass(frozen=True)
class _Usable:
    """One filtered text of a source that an import can store."""

    source: str
    text: str
    sent_at: datetime

    @property
    def key(self) -> str:
        # The hash is of the filtered text, so that no hash of a secret is stored.
        return hashlib.sha256(f"{self.source}\0{self.text}".encode()).hexdigest()


def _usable(db: sqlite3.Connection, path: Path, found: Sequence[FoundSource]) -> list[_Usable]:
    """Give each different usable text of each source one time, with its newest time."""
    with reading(path):
        forgotten = {
            mark
            for (mark,) in db.execute(
                "SELECT fingerprint FROM messages WHERE fingerprint IS NOT NULL"
            )
        }
    newest: dict[tuple[str, str], datetime] = {}
    for source in found:
        for message in source.messages:
            text = clean_text(storable(message.text))
            mark = fingerprint(text)
            if (
                mark is None
                or mark in forgotten
                or len(text) > IMPORT_CHARACTERS
                or first_state(text) != "unchecked"
            ):
                continue
            entry = (source.name, text)
            newest[entry] = max(message.sent_at, newest.get(entry, message.sent_at))
    return [_Usable(source, text, sent_at) for (source, text), sent_at in newest.items()]


def _store_setting(db: sqlite3.Connection, now: datetime, name: str, value: object) -> None:
    db.execute(
        "INSERT INTO settings (name, value, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT (name) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (name, json.dumps(value), time_text(now)),
    )


def store_counts(
    db: sqlite3.Connection, path: Path, now: datetime, found: Sequence[FoundSource]
) -> dict[str, int]:
    """Store the number of usable messages of each source that can be read, and give them."""
    usable = _usable(db, path, found)
    numbers = {
        source.name: sum(entry.source == source.name for entry in usable)
        for source in found
        if source.problem is None
    }
    with write(db):
        old = db.execute("SELECT value FROM settings WHERE name = 'import_counts'").fetchone()
        sources: dict[str, int] = {} if old is None else json.loads(old[0])["sources"]
        for source in found:
            sources.pop(source.name, None)
        value = {"counted_at": time_text(now), "sources": sources | numbers}
        _store_setting(db, now, "import_counts", value)
    return numbers


def _problems(found: Sequence[FoundSource]) -> list[str]:
    return [f"{HOST_LABELS[s.name]}: {s.problem}" for s in found if s.problem is not None]


def batch_lines(batch: int, messages: Iterable[tuple[str, str]]) -> list[str]:
    """Give one batch as its number and one line for each day and text."""
    return [f"batch {batch}:", *(f"- {day}: {one_line(text)}" for day, text in messages)]


def _numbered(first: int, messages: Sequence[_Usable]) -> list[tuple[int, _Usable]]:
    """Give each message its batch, which has a limit of messages and of characters."""
    batch, count, characters = first, 0, 0
    result: list[tuple[int, _Usable]] = []
    for message in messages:
        if count == IMPORT_BATCH or characters + len(message.text) > BATCH_CHARACTERS:
            batch, count, characters = batch + 1, 0, 0
        count += 1
        characters += len(message.text)
        result.append((batch, message))
    return result


def _save(db: sqlite3.Connection, now: datetime, message: _Usable, batch: int) -> str | None:
    """Store a new message, and give its day."""
    chat = chat_row(db, message.source, _CHAT, now)
    day = learner_day(db, message.sent_at).isoformat()
    added = db.execute(
        "INSERT INTO messages"
        " (chat_id, host_message_id, origin, text, sent_at, day, batch)"
        " VALUES (?, ?, 'imported', ?, ?, ?, ?)"
        " ON CONFLICT (chat_id, host_message_id) DO NOTHING",
        (chat, message.key, message.text, time_text(message.sent_at), day, batch),
    ).rowcount
    if not added:
        return None
    mark_changed(db, chat, now)
    return day


def _keep_newest_time(db: sqlite3.Connection, message: _Usable) -> None:
    db.execute(
        "UPDATE messages SET sent_at = ?1, day = ?2"
        " WHERE host_message_id = ?3 AND origin = 'imported' AND sent_at < ?1"
        " AND state != 'forgotten'",
        (
            time_text(message.sent_at),
            learner_day(db, message.sent_at).isoformat(),
            message.key,
        ),
    )


def _import(
    db: sqlite3.Connection, path: Path, now: datetime, found: Sequence[FoundSource]
) -> list[str]:
    """Store the newest usable messages that are new, and give the lines of the answer."""
    usable = _usable(db, path, found)
    taken = sorted(usable, key=lambda message: message.sent_at, reverse=True)[:IMPORT_MESSAGES]
    with reading(path):
        stored_keys = {
            key
            for (key,) in db.execute(
                "SELECT host_message_id FROM messages WHERE origin = 'imported'"
            )
        }
        (first,) = db.execute("SELECT coalesce(max(batch), 0) + 1 FROM messages").fetchone()
    new = [message for message in taken if message.key not in stored_keys]
    added: list[tuple[int, str, str]] = []
    written = 0
    # A fault ends the import, and the groups before it stay.
    try:
        # A transaction for each group keeps the groups before a stop.
        for group in batched(_numbered(first, new), IMPORT_GROUP):
            with write(db):
                saved = [
                    (batch, day, message.text)
                    for batch, message in group
                    if (day := _save(db, now, message, batch)) is not None
                ]
            added += saved
            written += len(group)
        with write(db):
            for message in taken:
                if message.key in stored_keys:
                    _keep_newest_time(db, message)
    except (MemoryUnavailable, sqlite3.Error):
        pass
    failed = len(new) - written
    lines = [
        f"stored: {len(added)}",
        f"there already: {len(taken) - len(added) - failed}",
        f"failed: {failed}",
        *_problems(found),
    ]
    if added:
        newest = added[0][0]
        lines += batch_lines(newest, ((day, text) for b, day, text in added if b == newest))
    return lines


def import_messages(
    db: sqlite3.Connection,
    path: Path,
    now: datetime,
    call: ImportCall,
    found: Sequence[FoundSource],
    host: str,
    provider: str | None,
) -> str:
    """Count the found messages, or import the ones of the sources that the learner approved."""
    if call.action == "count":
        numbers = store_counts(db, path, now, found)
        lines = [
            f"{HOST_LABELS[s.name]}: {numbers[s.name] if s.problem is None else s.problem}"
            for s in found
        ]
        lines += [f"limit: {IMPORT_MESSAGES}", f"AI provider: {provider_name(provider, host)}"]
        return "\n".join(lines)
    assert call.yes is not None
    with write(db):
        if not said(db, call.yes):
            return _NO_YES
        consent = {"given_at": time_text(now), "sources": call.sources, "words": call.yes}
        _store_setting(db, now, "import_consent", consent)
    approved = [source for source in found if source.name in call.sources]
    return "\n".join(_import(db, path, now, approved))
