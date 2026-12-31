"""The openers, which are the texts that the bot writes first."""

from __future__ import annotations

import sqlite3

# A live message of any state shows that the learner wrote.
_NEWEST_MESSAGE = "(SELECT max(sent_at) FROM messages WHERE origin = 'live' AND id IS NOT ?)"


def unanswered(db: sqlite3.Connection, present: int | None = None) -> list[tuple[str, str, str]]:
    """Give the time, day and text of each opener after the newest live message, not `present`."""
    return db.execute(
        "SELECT sent_at, day, text FROM teacher_texts WHERE kind = 'opener'"
        f" AND sent_at > coalesce({_NEWEST_MESSAGE}, '') ORDER BY sent_at, id",
        (present,),
    ).fetchall()


def delete_answered(db: sqlite3.Connection) -> None:
    """Delete each opener that is older than the newest live message."""
    db.execute(
        f"DELETE FROM teacher_texts WHERE kind = 'opener' AND sent_at <= {_NEWEST_MESSAGE}",
        (None,),
    )
