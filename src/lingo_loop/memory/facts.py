"""The facts about the learner that are still open."""

from __future__ import annotations

import sqlite3

from lingo_loop.memory.names import one_line


def open_facts(db: sqlite3.Connection, kind: str) -> list[tuple[str | None, str]]:
    """Give the day and text of each open fact of one kind, the newest first."""
    found = db.execute(
        "SELECT on_day, text FROM facts WHERE kind = ? AND closed_at IS NULL"
        " ORDER BY created_at DESC, id DESC",
        (kind,),
    )
    return [(on_day, one_line(text)) for on_day, text in found]


def stories(db: sqlite3.Connection) -> tuple[str, ...]:
    """Give each open story, the newest first, with its day when it has one."""
    return tuple(
        text if on_day is None else f"{on_day}: {text}" for on_day, text in open_facts(db, "story")
    )
