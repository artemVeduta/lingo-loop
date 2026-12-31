"""The reading of the memory by the model."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from itertools import islice
from pathlib import Path

from lingo_loop.memory import numbers
from lingo_loop.memory.calls import RecallCall
from lingo_loop.memory.database import learner_time, reading
from lingo_loop.memory.imports import batch_lines
from lingo_loop.memory.items import Item, ItemUse, by_need, read_items
from lingo_loop.memory.state_text import (
    level_lines,
    one_line,
    person_lines,
    read_state,
    render,
    stories,
)


def recall(
    db: sqlite3.Connection,
    path: Path,
    now: datetime,
    call: RecallCall,
    host: str,
    provider: str | None,
) -> str:
    """Give what the call names."""
    with reading(path):
        match call.what:
            case "state":
                return render(read_state(db, now, None, host=host, provider=provider))
            case "progress":
                return _progress(db)
            case "level":
                return _levels(db)
            case "about_me":
                return _about_me(db, now)
            case "imported":
                return _imported(db)


def _levels(db: sqlite3.Connection) -> str:
    """Give one line for each skill, also for a skill with no evidence."""
    return "\n".join(
        f"- {line or f'{skill.capitalize()} level: unknown.'}"
        for skill, line in level_lines(db).items()
    )


def _imported(db: sqlite3.Connection) -> str:
    """Give the lowest batch that has unchecked messages, with the newest message first."""
    found: list[tuple[int, str, str]] = db.execute(
        "SELECT batch, day, text FROM messages WHERE state = 'unchecked' AND batch ="
        " (SELECT min(batch) FROM messages WHERE state = 'unchecked')"
        " ORDER BY sent_at DESC, id DESC"
    ).fetchall()
    if not found:
        return "no imported message is left to read"
    return "\n".join(batch_lines(found[0][0], ((day, text) for _, day, text in found)))


def _progress(db: sqlite3.Connection) -> str:
    """Give the pairs with the newest right use first, else the newest good messages."""
    pairs = [pair for item in read_items(db) if (pair := _pair(item)) is not None]
    pairs.sort(key=lambda pair: pair[2].age, reverse=True)
    if not pairs:
        return "\n".join(["no pair yet", *_good_messages(db)])
    return "\n".join(
        f'- {one_line(label)}: {old.day} "{old.sentence}"; {new.day} "{new.sentence}",'
        f" {'unaided' if new.unaided else 'not unaided'}"
        for label, old, new in pairs[: numbers.PROGRESS_PAIRS]
    )


def _pair(item: Item) -> tuple[str, ItemUse, ItemUse] | None:
    """Give the oldest mistake of a pattern and its newest live right use after the last one."""
    wrong = item.wrong
    if item.kind != "pattern" or not wrong:
        return None
    later = [u for u in item.uses if u.right and u.origin == "live" and u.age > wrong[-1].age]
    return (item.label, wrong[0], later[-1]) if later else None


def _good_messages(db: sqlite3.Connection) -> list[str]:
    """Give the newest checked live messages with no mistake that are long enough."""
    found = db.execute(
        "SELECT day, text FROM messages WHERE origin = 'live' AND state = 'checked'"
        " AND NOT EXISTS (SELECT 1 FROM uses WHERE message_id = messages.id AND result = 'wrong')"
        " ORDER BY sent_at DESC, id DESC"
    )
    long = (
        f"- {day}: {one_line(text)[: numbers.LAST_MESSAGE_CHARACTERS]}"
        for day, text in found
        if len(text.split()) >= numbers.PROGRESS_WORDS
    )
    return list(islice(long, numbers.PROGRESS_MESSAGES))


def _about_me(db: sqlite3.Connection, now: datetime) -> str:
    """Give the settings, levels, open facts and open patterns."""
    settings: dict[str, str] = dict(db.execute("SELECT name, value FROM settings"))
    today = learner_time(db, now).date()
    lines = [
        *person_lines(db, settings),
        f"Time zone: {one_line(settings['time_zone'])}.",
        *(f"Story: {story}" for story in stories(db)),
        *_hard_forms(read_items(db), today),
    ]
    return "\n".join(f"- {line}" for line in lines)


def _hard_forms(items: tuple[Item, ...], today: date) -> list[str]:
    """Name each open pattern with the sentence of its last mistake, in the order of need."""
    opened = (
        item
        for item in items
        if item.kind == "pattern" and (at := item.standing()) is not None and at.learned_on is None
    )
    lines: list[str] = []
    for item in by_need(opened, today)[: numbers.OPEN_ITEMS]:
        last = item.wrong[-1]
        better = "" if last.better is None else f' -> "{one_line(last.better)}"'
        lines.append(f'Hard form: {one_line(item.label)}: "{last.sentence}"{better}')
    return lines
