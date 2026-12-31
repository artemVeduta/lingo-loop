"""The openers, which are the texts that the bot writes first."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from lingo_loop.memory.database import learner_time
from lingo_loop.memory.facts import stories
from lingo_loop.memory.items import read_items
from lingo_loop.memory.numbers import OPENER_HOUR, OPENER_WAIT_DAYS, OPENER_WINDOW_HOURS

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


@dataclass(frozen=True)
class OpenerDecision:
    """Tell if an opener goes out now, and why."""

    send: bool
    reason: str


@dataclass(frozen=True)
class OpenerTimes:
    """The time zone of the learner and the hour of the openers as `HH:MM`."""

    time_zone: str
    hour: str


def opener_hour(settings: dict[str, str]) -> str:
    return settings.get("opener_hour", f"{OPENER_HOUR:02}:00")


def _settings(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT name, value FROM settings"))


def times(db: sqlite3.Connection) -> OpenerTimes:
    settings = _settings(db)
    return OpenerTimes(settings["time_zone"], opener_hour(settings))


def decide(db: sqlite3.Connection, now: datetime) -> OpenerDecision:
    """Decide if the bot writes first now, and change nothing."""
    reason = _reason_not_to_send(db, now)
    return OpenerDecision(reason is None, reason or "An opener can go out.")


def _reason_not_to_send(db: sqlite3.Connection, now: datetime) -> str | None:
    settings = _settings(db)
    if settings.get("openers") == "off":
        return "The openers are off."
    if not db.execute(
        "SELECT 1 FROM messages JOIN chats ON chats.id = chat_id"
        " WHERE origin = 'live' AND host = 'orca'"
    ).fetchone():
        return "The learner wrote no message in the bot chat yet."
    local = learner_time(db, now)
    hour = int(opener_hour(settings)[:2])
    # The hour of the day does not wrap, so the window ends with the learner day.
    if not hour <= local.hour < hour + OPENER_WINDOW_HOURS:
        return "It is not the opener hour."
    today = local.date()
    if db.execute(
        "SELECT 1 FROM messages WHERE origin = 'live' AND day = ?", (today.isoformat(),)
    ).fetchone():
        return "The learner wrote today."
    if db.execute(
        "SELECT 1 FROM teacher_texts WHERE kind = 'opener' AND day = ?", (today.isoformat(),)
    ).fetchone():
        return "An opener went out today."
    if not stories(db) and not any(item.is_open for item in read_items(db)):
        return "No story, pattern or word is open."
    waiting = unanswered(db)
    if len(waiting) > len(OPENER_WAIT_DAYS):
        return f"The learner answered none of the last {len(waiting)} openers."
    if waiting:
        days = (today - date.fromisoformat(waiting[-1][1])).days
        if days < OPENER_WAIT_DAYS[len(waiting) - 1]:
            return "The bot waits for an answer to the last opener."
    return None
