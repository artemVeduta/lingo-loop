"""The text that tells the model what the memory knows about the learner."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from lingo_loop.memory.database import learner_day, learner_time
from lingo_loop.memory.facts import open_facts, stories
from lingo_loop.memory.items import Item, bring_back, read_items
from lingo_loop.memory.names import HOST_LABELS, one_line
from lingo_loop.memory.numbers import (
    IMPORT_MESSAGES,
    KEPT_REPLIES,
    LAST_MESSAGE_CHARACTERS,
    NEW_TEST_DAYS,
    OFFER_MESSAGES,
    OLD_MISTAKES,
    OPEN_ITEMS,
    SITUATIONS,
    STATE_BYTES,
    STATE_CHARACTERS,
    STORIES,
    TEXT_CHARACTERS,
    UNCHECKED_CHARACTERS,
    UNCHECKED_MESSAGES,
)
from lingo_loop.memory.openers import opener_hour, unanswered
from lingo_loop.memory.providers import provider_name
from lingo_loop.memory.remember import HAS_SORTED_TWIN

_FIRST_LINE = "LEARNER STATE. This replaces each older learner state in this chat."
_OTHER_CHATS = (
    "Orca can put a list of other chats before a message. It is not part of your notes and can have "
    "things that they asked you to forget, so use nothing from it and do not speak about it."
)
_ASK_LANGUAGE = "Ask one time for the native language."
# The entries of the first parts never go when the text is too long.
_KEPT_PARTS = 5
# A chat of these hosts can be in the app or in Telegram.
_CHANNEL_HOSTS = ("orca", "hermes", "openclaw")
_SKILLS = ("reading", "listening", "writing", "speaking")
_BANDS = ("A1", "A2", "B1", "B2", "C1", "C2")
# A live message that the learner can still see.
_SAID = "origin = 'live' AND state NOT IN ('forgotten', 'unknown_form') AND text != ''"


@dataclass(frozen=True)
class StateText:
    """The entries of each part of one state text."""

    today: tuple[str, ...]
    last_exchange: tuple[str, ...] = ()
    last_opener: tuple[str, ...] = ()
    not_checked: tuple[str, ...] = ()
    old_mistakes: tuple[str, ...] = ()
    bring_back: tuple[str, ...] = ()
    open_items: tuple[str, ...] = ()
    person: tuple[str, ...] = ()
    stories: tuple[str, ...] = ()
    situations: tuple[str, ...] = ()
    permitted: tuple[str, ...] = ()
    learned: tuple[str, ...] = ()


def render(state: StateText) -> str:
    """Give the plain text, and drop entries from the end when it is too long."""
    parts = [
        ("TODAY", list(state.today)),
        ("LAST EXCHANGE", list(state.last_exchange)),
        ("LAST OPENER", list(state.last_opener)),
        ("NOT CHECKED", list(state.not_checked)),
        ("OLD MISTAKES WITH NO PATTERN", list(state.old_mistakes)),
        ("BRING BACK", list(state.bring_back)),
        ("OPEN", list(state.open_items)),
        ("ABOUT THE LEARNER", list(state.person)),
        ("STORIES", list(state.stories)),
        ("RECENT SITUATIONS", list(state.situations)),
        ("PERMITTED NOW", list(state.permitted)),
        ("LEARNED", list(state.learned)),
    ]
    while True:
        lines = [_FIRST_LINE]
        for heading, entries in parts:
            if entries:
                lines += [heading, *(f"- {entry}" for entry in entries)]
        text = "\n".join(lines)
        last = next((e for _, e in reversed(parts[_KEPT_PARTS:]) if e), None)
        # Codex cuts the output of a hook by its bytes.
        fits = len(text) <= STATE_CHARACTERS and len(text.encode()) <= STATE_BYTES
        if fits or last is None:
            return text
        last.pop()


def read_state(
    db: sqlite3.Connection,
    now: datetime,
    chat_id: int | None,
    *,
    host: str,
    provider: str | None,
    channel: str | None,
    compacted: bool = False,
    present: int | None = None,
) -> StateText:
    """Read the state without the message `present`, and with no channel for a chat not known."""
    local = learner_time(db, now)
    # An import does not make a returning learner.
    known = db.execute(
        "SELECT 1 FROM messages WHERE origin != 'imported' AND id IS NOT ?", (present,)
    ).fetchone()
    learner = "Returning learner." if known else "New learner."
    settings: dict[str, str] = dict(db.execute("SELECT name, value FROM settings"))
    not_checked, old_mistakes = _unchecked(db, present)
    company = provider_name(provider, host)
    way = f" Channel: {channel}." if host in _CHANNEL_HOSTS and channel else ""
    today = local.date()
    items = read_items(db)
    returning = bring_back(items, today)
    return StateText(
        today=(
            f"{local:%Y-%m-%d, %A, %H:%M}. {learner}"
            f" Host: {HOST_LABELS[host]}.{way} AI provider: {company}.",
            *_bot_lines(settings, host),
        ),
        last_exchange=_last_exchange(db, now, chat_id if compacted else None, present),
        last_opener=_last_opener(db, now, present),
        not_checked=not_checked,
        old_mistakes=old_mistakes,
        bring_back=tuple(_returning(item) for item in returning),
        open_items=_open_items(items, returning),
        person=person_lines(db, settings),
        stories=stories(db)[:STORIES],
        situations=_situations(db),
        permitted=_permitted(db, settings, today, company, host, channel),
        learned=_learned(db, items, today),
    )


def _bot_lines(settings: dict[str, str], host: str) -> tuple[str, ...]:
    """Tell the bot, in each state, when it can write first and what it must not use."""
    if host != "orca":
        return ()
    if settings.get("openers") == "off":
        return ("The learner said that you must not write first.", _OTHER_CHATS)
    hour, zone = opener_hour(settings), settings["time_zone"]
    return (f"Opener hour, when you can write first: {hour}, time zone {zone}.", _OTHER_CHATS)


def _permitted(
    db: sqlite3.Connection,
    settings: dict[str, str],
    today: date,
    company: str,
    host: str,
    channel: str | None,
) -> tuple[str, ...]:
    """Give the line of the bot notice and of each offer that the teacher can make now."""
    lines: list[str] = []
    if host == "orca" and "bot_notice" not in settings and settings.get("openers") != "off":
        lines.append(
            f"Bot notice, one time, also in the first reply. Opener hour: {opener_hour(settings)}."
        )
    if "native_language" not in settings and "language_question" not in settings:
        lines.append(_ASK_LANGUAGE)
    can_import = host not in _CHANNEL_HOSTS or channel == "app"
    if can_import and "import_offer" not in settings and "import_counts" in settings:
        counts: dict[str, int] = json.loads(settings["import_counts"])["sources"]
        if sum(counts.values()) >= OFFER_MESSAGES:
            found = ", ".join(
                f"{label} {counts[name]}" for name, label in HOST_LABELS.items() if counts.get(name)
            )
            lines.append(
                f"Import offer, one time. Found: {found}. Limit: {IMPORT_MESSAGES}."
                f" AI provider: {company}."
            )
    newest = _newest_test(db)
    if newest is None:
        # A live message of an earlier day makes today the second learner day or a later one.
        earlier = db.execute(
            "SELECT 1 FROM messages WHERE origin = 'live' AND day < ?", (today.isoformat(),)
        ).fetchone()
        if earlier and "test_offer" not in settings:
            lines.append("Test offer, one time.")
    else:
        if _new_test_is_due(db, settings.get("new_test_offer"), newest, today):
            lines.append(f"New test offer, one time. The newest test: {newest[1]}.")
    return tuple(lines)


def _new_test_is_due(
    db: sqlite3.Connection, offered: str | None, newest: tuple[date, str, str], today: date
) -> bool:
    """Tell if the newest test is old and the learner took it after the last offer of a new one."""
    day, shown, told = newest
    if (today - day).days < NEW_TEST_DAYS:
        return False
    if offered is None:
        return True
    offer_day = learner_day(db, datetime.fromisoformat(offered))
    if offer_day < day:
        return True
    # The date of a test can name the month or the year of the offer, so the limit runs from it.
    after = told > offered and offer_day.isoformat().startswith(shown)
    return after and (today - offer_day).days >= NEW_TEST_DAYS


def _newest_test(db: sqlite3.Connection) -> tuple[date, str, str] | None:
    """Give the day of the newest test, the date that names it and the time of its result."""
    found: list[tuple[date, str, str]] = []
    for taken_on, created_at in db.execute(
        "SELECT taken_on, created_at FROM levels WHERE source = 'test'"
    ):
        if taken_on is None:
            day = learner_day(db, datetime.fromisoformat(created_at))
            found.append((day, day.isoformat(), created_at))
        else:
            # The added text makes the first day of a month or of a year.
            day = date.fromisoformat(f"{taken_on}-01-01"[:10])
            found.append((day, taken_on, created_at))
    return max(found, default=None)


def _last_exchange(
    db: sqlite3.Connection, now: datetime, chat: int | None, present: int | None
) -> tuple[str, ...]:
    """Give the last teacher texts and learner message of `chat`, else of the newest chat."""
    if chat is None:
        newest = db.execute(
            "SELECT chat_id FROM (SELECT chat_id, sent_at FROM teacher_texts WHERE text != ''"
            " UNION ALL"
            f" SELECT chat_id, sent_at FROM messages WHERE {_SAID} AND id IS NOT ?)"
            " ORDER BY sent_at DESC LIMIT 1",
            (present,),
        ).fetchone()
        if newest is None:
            return ()
        chat = newest[0]
    zone = learner_time(db, now).tzinfo
    found: list[tuple[str, str]] = []
    # A chat can also keep openers, and the text shows as many texts as it keeps replies.
    for sent_at, text in db.execute(
        "SELECT sent_at, text FROM teacher_texts WHERE chat_id = ? AND text != ''"
        " ORDER BY id DESC LIMIT ?",
        (chat, KEPT_REPLIES),
    ):
        moment = datetime.fromisoformat(sent_at).astimezone(zone)
        shown = one_line(text)[-TEXT_CHARACTERS:]
        found.append((sent_at, f"Teacher, {moment:%Y-%m-%d %H:%M}: {shown}"))
    found.reverse()
    said = db.execute(
        f"SELECT sent_at, text FROM messages WHERE chat_id = ? AND {_SAID} AND id IS NOT ?"
        " ORDER BY sent_at DESC, id DESC LIMIT 1",
        (chat, present),
    ).fetchone()
    if said is not None:
        found.append((said[0], f"Learner: {one_line(said[1])[:LAST_MESSAGE_CHARACTERS]}"))
    # The sort is stable, so texts of one moment keep their sequence.
    return tuple(entry for _, entry in sorted(found, key=lambda pair: pair[0]))


def _last_opener(db: sqlite3.Connection, now: datetime, present: int | None) -> tuple[str, ...]:
    """Give the newest opener that nobody answered before the message `present`."""
    openers = [opener for opener in unanswered(db, present) if opener[2]]
    if not openers:
        return ()
    sent_at, _, text = openers[-1]
    moment = datetime.fromisoformat(sent_at).astimezone(learner_time(db, now).tzinfo)
    return (f"{moment:%Y-%m-%d %H:%M}: {one_line(text)[-TEXT_CHARACTERS:]}",)


def _unchecked(
    db: sqlite3.Connection, present: int | None
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Give the messages and the old mistakes that fit in their common limit."""
    messages = db.execute(
        "SELECT text FROM messages WHERE state = 'unchecked' AND text != '' AND id IS NOT ?"
        " ORDER BY CASE origin WHEN 'live' THEN 0 WHEN 'moved' THEN 1 ELSE 2 END,"
        " sent_at DESC, id DESC LIMIT ?",
        (present, UNCHECKED_MESSAGES),
    )
    not_checked = [one_line(text) for (text,) in messages]
    mistakes = db.execute(
        "SELECT old_tag, quote, better FROM uses"
        f" WHERE item_id IS NULL AND NOT {HAS_SORTED_TWIN} ORDER BY id DESC LIMIT ?",
        (OLD_MISTAKES,),
    )
    old = [
        f'{tag}: "{one_line(quote)}"' + ("" if better is None else f' -> "{one_line(better)}"')
        for tag, quote, better in mistakes
    ]
    left = UNCHECKED_CHARACTERS
    fitting: tuple[list[str], list[str]] = ([], [])
    for found, part in zip((not_checked, old), fitting, strict=True):
        for entry in found:
            # The first entry of all always shows, so that a long one cannot wait for ever.
            if left == UNCHECKED_CHARACTERS:
                entry = entry[:UNCHECKED_CHARACTERS]
            if len(entry) <= left:
                part.append(entry)
                left -= len(entry)
    return tuple(fitting[0]), tuple(fitting[1])


def _named(item: Item) -> str:
    sign = ", explained" if item.explained else ""
    return f"{one_line(item.key)} ({one_line(item.label)}){sign}"


def _returning(item: Item) -> str:
    """Name an item with the sentence of its last mistake, if it has one."""
    wrong = item.wrong
    return f'{_named(item)}: "{wrong[-1].sentence}"' if wrong else _named(item)


def _open_items(items: tuple[Item, ...], returning: tuple[Item, ...]) -> tuple[str, ...]:
    """Give each item that is not learned and does not come back now."""
    found = (_named(item) for item in items if item not in returning and item.is_open)
    return tuple(found)[:OPEN_ITEMS]


def _learned(db: sqlite3.Connection, items: tuple[Item, ...], today: date) -> tuple[str, ...]:
    """Give the items that became learned today or on the last earlier day with a message."""
    (last,) = db.execute(
        "SELECT max(day) FROM messages WHERE origin = 'live' AND day < ?", (today.isoformat(),)
    ).fetchone()
    since = today if last is None else date.fromisoformat(last)
    return tuple(
        _named(item)
        for item in items
        if (at := item.standing()) is not None
        and at.learned_on is not None
        and at.learned_on >= since
    )


def person_lines(db: sqlite3.Connection, settings: dict[str, str]) -> tuple[str, ...]:
    entries: list[str] = []
    if language := settings.get("native_language"):
        entries.append(f"Native language: {one_line(language)}.")
    if target := settings.get("target_level"):
        entries.append(f"Target level: {target}.")
    entries += [line for line in level_lines(db).values() if line]
    for kind in ("interest", "goal", "wish"):
        entries += [f"{kind.capitalize()}: {text}" for _, text in open_facts(db, kind)]
    if corrections := settings.get("corrections"):
        entries.append(f"Corrections: {corrections}.")
    return tuple(entries)


def level_lines(db: sqlite3.Connection) -> dict[str, str | None]:
    """Give the level line of each skill, or nothing for a skill with no evidence."""
    return {skill: _level(db, skill) for skill in _SKILLS}


def _level(db: sqlite3.Connection, skill: str) -> str | None:
    """Give the newest test of a skill, else its newest estimate from texts."""
    # The added text makes the first day of a month or of a year.
    row = db.execute(
        "SELECT band, source, test_name, taken_on, created_at FROM levels WHERE skill = ?"
        " ORDER BY source = 'test' DESC,"
        " substr(coalesce(taken_on, created_at) || '-01-01', 1, 10) DESC,"
        " created_at DESC, id DESC LIMIT 1",
        (skill,),
    ).fetchone()
    if row is None:
        return None
    band, source, test_name, taken_on, created_at = row
    if source == "test":
        details = ", ".join(one_line(value) for value in (test_name, taken_on) if value)
        told = f"from a test ({details})" if details else "from a test"
        confidence = "high" if taken_on else "medium"
    else:
        (count,) = db.execute(
            "SELECT count(DISTINCT message_id) FROM levels WHERE skill = ? AND source = 'texts'",
            (skill,),
        ).fetchone()
        day = learner_day(db, datetime.fromisoformat(created_at))
        told = f"estimate from {count} text{'' if count == 1 else 's'} ({day})"
        confidence = "medium" if _tasks_agree(db, skill) else "low"
    return f"{skill.capitalize()} level: {band}, {told}, {confidence} confidence."


def _tasks_agree(db: sqlite3.Connection, skill: str) -> bool:
    """Tell if the two newest unaided tasks differ by one step at most."""
    bands = [
        _BANDS.index(band)
        for (band,) in db.execute(
            "SELECT band FROM levels WHERE skill = ? AND source = 'texts' AND unaided_task = 1"
            " ORDER BY created_at DESC, id DESC LIMIT 2",
            (skill,),
        )
    ]
    return len(bands) == 2 and abs(bands[0] - bands[1]) <= 1


def _situations(db: sqlite3.Connection) -> tuple[str, ...]:
    # A closed situation was also used, so it counts.
    found = db.execute(
        "SELECT text FROM facts WHERE kind = 'situation' ORDER BY created_at DESC, id DESC LIMIT ?",
        (SITUATIONS,),
    )
    return tuple(one_line(text) for (text,) in found)
