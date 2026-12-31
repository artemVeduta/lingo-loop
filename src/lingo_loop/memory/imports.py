"""The save of the messages that an import found."""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched

from lingo_loop.memory.database import learner_day, storable, time_text, write
from lingo_loop.memory.events import chat_row, first_state, mark_changed
from lingo_loop.memory.numbers import IMPORT_BATCH, IMPORT_GROUP
from lingo_loop.memory.text_filter import clean_text

_CHAT = "import"


@dataclass(frozen=True)
class FoundMessage:
    """One message of the person, as a message source gives it."""

    source: str
    text: str
    sent_at: datetime


def _save(db: sqlite3.Connection, now: datetime, found: FoundMessage, batch: int) -> bool:
    """Store one text one time for each source, and tell if it is new."""
    text = clean_text(storable(found.text))
    # The hash is of the filtered text, so that no hash of a secret is stored.
    key = hashlib.sha256(f"{found.source}\0{text}".encode()).hexdigest()
    chat = chat_row(db, found.source, _CHAT, now)
    sent_at = time_text(found.sent_at)
    day = learner_day(db, found.sent_at).isoformat()
    added = db.execute(
        "INSERT INTO messages"
        " (chat_id, host_message_id, origin, state, text, sent_at, day, batch)"
        " VALUES (?, ?, 'imported', ?, ?, ?, ?, ?)"
        " ON CONFLICT (chat_id, host_message_id) DO NOTHING",
        (chat, key, first_state(text), text, sent_at, day, batch),
    ).rowcount
    if added:
        mark_changed(db, chat, now)
    else:
        db.execute(
            "UPDATE messages SET sent_at = ?1, day = ?2 WHERE chat_id = ?3"
            " AND host_message_id = ?4 AND sent_at < ?1 AND state != 'forgotten'",
            (sent_at, day, chat, key),
        )
    return bool(added)


def import_messages(db: sqlite3.Connection, now: datetime, found: Sequence[FoundMessage]) -> int:
    """Store the new messages with the newest first, and give their number."""
    stored = 0
    first: int | None = None
    newest_first = sorted(found, key=lambda message: message.sent_at, reverse=True)
    # A transaction for each group keeps the groups before a stop.
    for group in batched(newest_first, IMPORT_GROUP):
        with write(db):
            if first is None:
                (first,) = db.execute("SELECT coalesce(max(batch), 0) + 1 FROM messages").fetchone()
                assert first is not None
            added = 0
            for message in group:
                added += _save(db, now, message, first + (stored + added) // IMPORT_BATCH)
        stored += added
    return stored
