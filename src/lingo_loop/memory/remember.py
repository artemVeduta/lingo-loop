"""The save of one `remember` call: each good entry in one transaction."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import get_args
from zoneinfo import available_timezones

from lingo_loop.memory.calls import (
    Band,
    Fact,
    Level,
    Mistake,
    Offer,
    OldMistake,
    RememberCall,
    RightUse,
    Setting,
    Word,
)
from lingo_loop.memory.database import clean, learner_day, time_text, write
from lingo_loop.memory.names import (
    by_first_words,
    by_text,
    holds,
    language_name,
    pattern_key,
    same_text,
    word_key,
)
from lingo_loop.memory.numbers import (
    FACT_CHARACTERS,
    PATTERNS_IN_LESSON,
    TEACHER_WORDS_IN_DAY,
    WORDS_IN_LESSON,
)
from lingo_loop.memory.patterns import PATTERNS, ErrorTag
from lingo_loop.memory.schedule import free_day
from lingo_loop.memory.text_filter import REMOVED

# True for a use when an equal old mistake of its message has a pattern.
HAS_SORTED_TWIN = (
    "EXISTS (SELECT 1 FROM uses AS twin WHERE twin.message_id = uses.message_id"
    " AND twin.quote = uses.quote AND twin.old_tag IS NOT NULL AND twin.item_id IS NOT NULL)"
)
_NO_MESSAGE = "there is no message for it"
_NO_QUOTE = "the quote is in no message that this call names"
_REMOVED_FORM = f"{same_text(REMOVED)} "
_DATE = re.compile(r"\d{4}(-\d\d(-\d\d)?)?")
_OFFER_SETTINGS: dict[Offer, str] = {
    "import": "import_offer",
    "test": "test_offer",
    "new_test": "new_test_offer",
    "language": "language_question",
}


def _is_date(text: str) -> bool:
    """Tell if the text is a day, a month or a year."""
    if not _DATE.fullmatch(text):
        return False
    try:
        date.fromisoformat(f"{text}-01-01"[:10])
    except ValueError:
        return False
    return True


@dataclass
class _Message:
    id: int
    chat_id: int
    origin: str
    state: str
    day: str
    sent_at: str
    text: str
    batch: int | None

    @cached_property
    def form(self) -> str:
        return same_text(self.text)

    @property
    def age(self) -> tuple[str, int]:
        return self.sent_at, self.id

    def form_for(self, words: str) -> str:
        """Give the form without a first removed paste if the words start it there."""
        rest = self.form.removeprefix(_REMOVED_FORM)
        return rest if f"{rest} ".startswith(f"{words} ") else self.form


def _fits(words: str, messages: Iterable[_Message]) -> list[_Message]:
    """Give the messages that the first words can name."""
    return by_first_words(words, ((m, m.form_for(words)) for m in messages))


def spread_day(db: sqlite3.Connection, kind: str, today: date) -> str:
    """Give the first day after today that can take one more item of the kind from an old message."""
    taken = {
        date.fromisoformat(day): count
        for day, count in db.execute(
            "SELECT first_due, count(*) FROM items"
            " WHERE kind = ? AND first_due IS NOT NULL GROUP BY first_due",
            (kind,),
        )
    }
    limit = PATTERNS_IN_LESSON if kind == "pattern" else WORDS_IN_LESSON
    return free_day(taken, today + timedelta(days=1), limit).isoformat()


class _Save:
    """One call in its transaction, with the entries that are not stored."""

    def __init__(self, db: sqlite3.Connection, now: datetime) -> None:
        self.db = db
        self.now = now
        self.refused: list[str] = []
        self.named: list[_Message] = []
        # Apart from `named`, because words, facts and levels belong to a message of a chat.
        self.batched: list[_Message] = []
        # ponytail: each call reads all messages; search in SQL if a large import makes it slow.
        self.messages = [
            _Message(*row)
            for row in db.execute(
                "SELECT id, chat_id, origin, state, day, sent_at, text, batch FROM messages"
                " WHERE state != 'forgotten' ORDER BY sent_at, id"
            )
        ]

    @property
    def today(self) -> date:
        # Not stored one time, because this call can change the time zone.
        return learner_day(self.db, self.now)

    def refuse(self, entry: str, reason: str) -> None:
        line = " ".join(f"{entry}: {reason}".split())
        self.refused.append(f"- {line}")

    def newest_live(self) -> _Message | None:
        """Give the newest message that the learner typed in a chat."""
        typed = (
            m for m in reversed(self.messages) if m.origin == "live" and m.state != "unknown_form"
        )
        return next(typed, None)

    def owner(self) -> _Message | None:
        """Give the message that words and levels belong to."""
        return max(self.named, key=lambda m: m.age) if self.named else self.newest_live()

    def teller(self, first_words: str) -> _Message | None:
        """Give the newest message that this call names and that fits the first words."""
        words = same_text(first_words)
        found = _fits(words, self.named) if words else []
        return max(found, key=lambda m: m.age, default=None)

    def check_message(self, first_words: str) -> None:
        """Check one unchecked message that fits, or find one that is checked already."""
        words = same_text(first_words)
        if not words:
            self.refuse(first_words, "there are no words to find a message")
            return
        # With the named ones, so that a longer message does not take the place of a named one.
        fits = _fits(
            words,
            (m for m in self.messages if m.state in ("unchecked", "checked", "not_evidence")),
        )
        found = [m for m in fits if m not in self.named]
        if not found:
            if not any(holds(m.form, words) for m in self.named):
                self.refuse(first_words, "no message starts with these words")
            return
        unchecked = [m for m in found if m.state == "unchecked"]
        # Live, then moved, the oldest first; then imported, the newest first as the state shows them.
        queue = sorted(
            (m for m in unchecked if m.origin != "imported"), key=lambda m: m.origin != "live"
        ) + [m for m in reversed(unchecked) if m.origin == "imported"]
        message = queue[0] if queue else found[-1]
        self._mark_checked(message)
        self.named.append(message)

    def check_batch(self, batch: int) -> None:
        found = [m for m in self.messages if m.batch == batch]
        if not found:
            self.refuse(f"batch {batch}", "no stored message has this batch")
        for message in found:
            self._mark_checked(message)
        self.batched += found

    def _mark_checked(self, message: _Message) -> None:
        if message.state == "unchecked":
            self.db.execute("UPDATE messages SET state = 'checked' WHERE id = ?", (message.id,))
            message.state = "checked"

    def set_value(self, setting: Setting) -> None:
        name, value = setting.name, " ".join(setting.value.split())
        if name == "native_language":
            value = language_name(value)
        if name == "opener_hour":
            value = _full_hour(value) or value
        valid = {
            "native_language": bool(value),
            "time_zone": value in available_timezones(),
            "target_level": value in get_args(Band),
            "corrections": value in ("fewer", "usual", "more"),
            "openers": value in ("on", "off"),
            "opener_hour": _full_hour(value) == value,
        }
        if not valid[name]:
            self.refuse(f"{name} {value}", "this value is not permitted")
            return
        self.db.execute(
            "INSERT INTO settings (name, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (name) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at WHERE value != excluded.value",
            (name, value, time_text(self.now)),
        )

    def offer(self, offer: Offer) -> None:
        """Store the time of an offer, and change it only on a later learner day."""
        name = _OFFER_SETTINGS[offer]
        made = self.db.execute("SELECT updated_at FROM settings WHERE name = ?", (name,)).fetchone()
        if made and learner_day(self.db, datetime.fromisoformat(made[0])) >= self.today:
            return
        self.db.execute(
            "INSERT INTO settings (name, value, updated_at) VALUES (?1, ?2, ?2)"
            " ON CONFLICT (name) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at",
            (name, time_text(self.now)),
        )

    def take_back(self, quote: str) -> None:
        form = same_text(quote)
        found = [
            (use, item, kind, message)
            for use, item, kind, message, text in self.db.execute(
                "SELECT uses.id, item_id, kind, uses.message_id, quote FROM uses"
                " LEFT JOIN items ON items.id = item_id WHERE result = 'wrong' ORDER BY uses.id DESC"
            )
            if same_text(text) == form
        ]
        if not found:
            self.refuse(quote, "no stored mistake has these words")
            return
        newest = [row for row in found if row[3] == found[0][3]]
        # One mistake with a saved word has the row of the pattern and the row of the word.
        pattern = next((row for row in newest if row[2] != "word"), None)
        gone = [row for row in newest if row is pattern or row[2] == "word"]
        self.db.executemany("DELETE FROM uses WHERE id = ?", [(row[0],) for row in gone])
        self.db.executemany(
            "DELETE FROM items WHERE id = ? AND kind = 'pattern'"
            " AND NOT EXISTS (SELECT 1 FROM uses WHERE item_id = items.id)",
            [(row[1],) for row in gone],
        )

    def _item(self, kind: str, key: str) -> int | None:
        row = self.db.execute(
            "SELECT id FROM items WHERE kind = ? AND key = ?", (kind, key)
        ).fetchone()
        return None if row is None else row[0]

    def _first_due(self, kind: str, origin: str) -> str | None:
        """Spread the items of old messages over the next days, and give no day to live ones."""
        return None if origin == "live" else spread_day(self.db, kind, self.today)

    def _new_item(
        self,
        kind: str,
        key: str,
        label: str,
        message_id: int | None,
        first_due: str | None,
        *,
        tag: str | None = None,
        meaning: str | None = None,
        added_by: str | None = None,
    ) -> int:
        row = self.db.execute(
            "INSERT INTO items (kind, key, label, tag, meaning, added_by, message_id, first_due,"
            " created_day) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                kind,
                key,
                label,
                tag,
                meaning,
                added_by,
                message_id,
                first_due,
                self.today.isoformat(),
            ),
        )
        assert row.lastrowid is not None
        return row.lastrowid

    def _new_pattern(self, key: str, label: str | None, tag: str | None) -> tuple[str, str] | str:
        """Give the label and the tag of a pattern that is not stored, or why it cannot be."""
        if listed := PATTERNS.get(key):
            return listed.label, listed.tag
        label = " ".join((label or "").split())
        if not key or not label or tag is None:
            return "a new pattern needs a key, a label and a tag"
        if tag not in set(ErrorTag):
            return f'"{tag}" is not one of the error tags'
        return label, tag

    def _quoted(self, quote: str) -> list[_Message]:
        """Give the messages that can own a quote, the newest one last."""
        form = same_text(quote)
        # A message that is not evidence can be a pasted log, so no use comes from it.
        named = sorted(
            (
                m
                for m in (*self.named, *self.batched)
                if m.state != "not_evidence" and holds(m.form, form)
            ),
            key=lambda m: m.age,
        )
        if named:
            return named[-1:]
        today = self.today.isoformat()
        return [
            m
            for m in self.messages
            if m.state == "checked" and m.day == today and holds(m.form, form)
        ]

    def _stored(self, item: int, messages: Sequence[_Message], result: str, quote: str) -> bool:
        form = same_text(quote)
        return any(
            same_text(text) == form
            for m in messages
            for (text,) in self.db.execute(
                "SELECT quote FROM uses WHERE message_id = ? AND item_id = ? AND result = ?",
                (m.id, item, result),
            )
        )

    def _add_use(
        self,
        item: int,
        messages: Sequence[_Message],
        result: str,
        quote: str,
        *,
        helped: bool,
        better: str | None = None,
        changes_meaning: bool = False,
    ) -> None:
        """Store one use for the newest of the messages, if none of them has it."""
        if self._stored(item, messages, result, quote):
            return
        message = messages[-1]
        wrong_before = self.db.execute(
            "SELECT 1 FROM uses JOIN messages ON messages.id = message_id"
            " WHERE item_id = ? AND result = 'wrong' AND day = ? AND (sent_at, messages.id) <= (?, ?)",
            (item, message.day, *message.age),
        ).fetchone()
        unaided = not helped and message.origin == "live" and wrong_before is None
        self.db.execute(
            "INSERT INTO uses (item_id, message_id, result, quote, better, changes_meaning,"
            " unaided) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (item, message.id, result, quote, better, changes_meaning, unaided),
        )

    def _explain(self, item: int) -> None:
        self.db.execute("UPDATE items SET explained = 1 WHERE id = ? AND explained = 0", (item,))

    def mistake(self, entry: Mistake) -> tuple[list[_Message], Mistake] | None:
        """Store the use, and give the messages of a stored use."""
        messages = self._quoted(entry.quote)
        key = pattern_key(entry.pattern)
        item = self._item("pattern", key)
        if not messages:
            self.refuse(entry.quote, _NO_QUOTE)
            return None
        if item is None:
            made = self._new_pattern(key, entry.label, entry.tag)
            if isinstance(made, str):
                self.refuse(entry.quote, made)
                return None
            label, tag = made
            message = messages[-1]
            item = self._new_item(
                "pattern",
                key,
                label,
                message.id,
                self._first_due("pattern", message.origin),
                tag=tag,
            )
        self._add_use(
            item,
            messages,
            "wrong",
            entry.quote,
            helped=entry.helped,
            better=entry.better,
            changes_meaning=entry.changes_meaning,
        )
        if entry.explained:
            self._explain(item)
        return messages, entry

    def word_mistake(self, messages: list[_Message], entry: Mistake) -> None:
        """Store the second row of a mistake that used a saved word wrong."""
        assert entry.word is not None
        item = self._item("word", word_key(entry.word))
        if item is None:
            self.refuse(entry.word, "this is not a saved word, but the mistake is stored")
            return
        self._add_use(
            item,
            messages,
            "wrong",
            entry.quote,
            helped=entry.helped,
            better=entry.better,
            changes_meaning=entry.changes_meaning,
        )

    def old_mistake(self, entry: OldMistake) -> None:
        """Give a pattern to each moved mistake with this tag and this quote."""
        form = same_text(entry.quote)
        tagged = [
            (use, done, same_text(quote))
            for use, done, quote in self.db.execute(
                f"SELECT id, item_id IS NOT NULL OR {HAS_SORTED_TWIN}, quote FROM uses"
                " WHERE old_tag = ?",
                (entry.tag,),
            )
        ]
        found = [row for row in tagged if row[2] == form]
        if not found and form:
            # The state text cuts a very long quote, also inside a word.
            found = [row for row in tagged if row[2].startswith(form)]
            if len({stored for _, _, stored in found}) > 1:
                found = []
        unsorted = [use for use, done, _ in found if not done]
        if not unsorted:
            if not found:
                self.refuse(entry.quote, "no old mistake has this tag and these words")
            return
        key = pattern_key(entry.pattern)
        item = self._item("pattern", key)
        if item is None:
            made = self._new_pattern(key, entry.label, entry.pattern_tag or entry.tag)
            if isinstance(made, str):
                self.refuse(entry.quote, made)
                return
            label, tag = made
            first_due = self._first_due("pattern", "moved")
            item = self._new_item("pattern", key, label, None, first_due, tag=tag)
        # Two equal old rows of one message cannot both get the pattern.
        self.db.executemany(
            "UPDATE OR IGNORE uses SET item_id = ? WHERE id = ?",
            [(item, use) for use in unsorted],
        )

    def explain(self, pattern: str) -> None:
        item = self._item("pattern", pattern_key(pattern))
        if item is None:
            self.refuse(pattern, "no stored pattern has this key")
            return
        self._explain(item)

    def word(self, entry: Word) -> None:
        key = word_key(entry.word)
        meaning = " ".join((entry.meaning or "").split()) or None
        if not key:
            self.refuse(entry.word, "there is no word")
            return
        item = self._item("word", key)
        if item is not None:
            self.db.execute(
                "UPDATE items SET meaning = ? WHERE id = ? AND meaning IS NULL AND ? IS NOT NULL",
                (meaning, item, meaning),
            )
            return
        message = self.owner()
        if message is None:
            self.refuse(entry.word, _NO_MESSAGE)
            return
        if not entry.asked:
            (chosen,) = self.db.execute(
                "SELECT count(*) FROM items WHERE added_by = 'teacher' AND created_day = ?",
                (self.today.isoformat(),),
            ).fetchone()
            if chosen >= TEACHER_WORDS_IN_DAY:
                self.refuse(
                    entry.word, f"{TEACHER_WORDS_IN_DAY} words of your choice are stored today"
                )
                return
        self._new_item(
            "word",
            key,
            " ".join(entry.word.split()),
            message.id,
            self._first_due("word", message.origin),
            meaning=meaning,
            added_by="learner" if entry.asked else "teacher",
        )

    def right_use(self, entry: RightUse) -> None:
        # The exact key goes first, because a pattern and a word can have the same letters.
        forms = (
            ("pattern", entry.item),
            ("word", word_key(entry.item)),
            ("pattern", pattern_key(entry.item)),
        )
        item = next((i for kind, key in forms if (i := self._item(kind, key)) is not None), None)
        if item is None:
            self.refuse(entry.quote, f"{entry.item} is not an open pattern or word")
            return
        messages = self._quoted(entry.quote)
        if not messages:
            self.refuse(entry.quote, _NO_QUOTE)
            return
        self._add_use(item, messages, "right", entry.quote, helped=entry.helped)

    def _facts(self, name: str, *, closed: bool) -> tuple[list[int], list[int]]:
        """Give the facts with a text equal to the name, and the ones that only contain it."""
        found = self.db.execute(
            "SELECT id, text FROM facts WHERE (closed_at IS NOT NULL) = ?", (closed,)
        )
        return by_text(name, found)

    def _closed_fact(self, kind: str, form: str) -> bool:
        """Tell if a closed fact of the kind has this text."""
        closed = self.db.execute(
            "SELECT text FROM facts WHERE kind = ? AND closed_at IS NOT NULL", (kind,)
        )
        return any(same_text(text) == form for (text,) in closed)

    def fact(self, entry: Fact) -> None:
        text = " ".join(entry.text.split())
        form = same_text(text)
        if not form or len(text) > FACT_CHARACTERS:
            self.refuse(text, f"a fact has 1 to {FACT_CHARACTERS} characters")
            return
        if entry.on_day is not None and (len(entry.on_day) != 10 or not _is_date(entry.on_day)):
            self.refuse(text, "the day must have the form YYYY-MM-DD")
            return
        message = self.teller(entry.message)
        if message is None:
            self.refuse(text, "its message is not one that this call names")
            return
        equal, containing = self._facts(entry.replaces or "", closed=False)
        old = equal[0] if equal else containing[0] if len(containing) == 1 else None
        # A closed fact of the same message is also the same fact, for a second call.
        same = next(
            (
                fact
                for fact, stored, closed_at, message_id in self.db.execute(
                    "SELECT id, text, closed_at, message_id FROM facts WHERE kind = ?",
                    (entry.kind,),
                )
                if same_text(stored) == form and (closed_at is None or message_id == message.id)
            ),
            None,
        )
        if same is not None:
            if equal and equal[0] != same:
                self._close(equal[0])
            # A corrected fact keeps its first message, so that "forget that" removes it.
            self.db.execute(
                "UPDATE facts SET on_day = ?1, message_id = coalesce(message_id, ?2)"
                " WHERE id = ?3 AND ?1 IS NOT NULL AND on_day IS NOT ?1",
                (entry.on_day, message.id, same),
            )
        elif entry.replaces is None:
            self.db.execute(
                "INSERT INTO facts (kind, text, on_day, message_id, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (entry.kind, text, entry.on_day, message.id, time_text(self.now)),
            )
        elif old is None:
            # The first of two equal calls can also have closed the new fact.
            done = not containing and self._closed_fact(entry.kind, form)
            if not done:
                self.refuse(text, "no one fact fits the old text")
        else:
            self.db.execute(
                "UPDATE facts SET kind = ?, text = ?, on_day = ?,"
                " message_id = coalesce(message_id, ?) WHERE id = ?",
                (entry.kind, text, entry.on_day, message.id, old),
            )

    def _close(self, fact: int) -> None:
        self.db.execute("UPDATE facts SET closed_at = ? WHERE id = ?", (time_text(self.now), fact))

    def close(self, name: str) -> None:
        equal, containing = self._facts(name, closed=False)
        was_equal, was_containing = self._facts(name, closed=True)
        if equal:
            self._close(equal[0])
        elif was_equal:
            return
        elif len(containing) == 1:
            self._close(containing[0])
        elif containing or not was_containing:
            self.refuse(name, "no one fact fits these words")

    def level(self, entry: Level) -> None:
        name = f"{entry.skill} {entry.band}"
        test_name = " ".join((entry.test_name or "").split()) or None
        if entry.source == "texts" and entry.skill != "writing":
            self.refuse(name, "an estimate from texts is for writing only")
            return
        if entry.source == "texts" and (test_name or entry.taken_on):
            self.refuse(name, "an estimate from texts has no test name and no date")
            return
        if entry.taken_on is not None and not _is_date(entry.taken_on):
            self.refuse(name, "the date must be a day, a month or a year, as YYYY-MM-DD")
            return
        message = self.owner()
        if message is None:
            self.refuse(name, _NO_MESSAGE)
            return
        values = (entry.skill, entry.band, entry.source, entry.taken_on, message.id)
        stored = self.db.execute(
            "SELECT 1 FROM levels WHERE skill = ? AND band = ? AND source = ? AND taken_on IS ?"
            " AND message_id = ?",
            values,
        ).fetchone()
        if stored is None:
            self.db.execute(
                "INSERT INTO levels (skill, band, source, taken_on, message_id, test_name,"
                " unaided_task, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, test_name, entry.unaided_task, time_text(self.now)),
            )

    def run(self, call: RememberCall) -> None:
        """Store the entries in the one sequence that lets a later one use an earlier one."""
        before = self.db.total_changes
        # Before the messages, so that an unchecked chat message wins over one of a batch.
        for batch in call.batches:
            self.check_batch(batch)
        for first_words in call.messages:
            self.check_message(first_words)
        for setting in call.settings:
            self.set_value(setting)
        for offer in call.offers_made:
            self.offer(offer)
        for quote in call.taken_back:
            self.take_back(quote)
        of_words: list[tuple[list[_Message], Mistake]] = []
        for mistake in call.mistakes:
            stored = self.mistake(mistake)
            if stored is not None and mistake.word is not None:
                of_words.append(stored)
        for old_mistake in call.old_mistakes:
            self.old_mistake(old_mistake)
        # After the mistakes, so that a pattern of this call has its key.
        for pattern in call.explained:
            self.explain(pattern)
        for word in call.words:
            self.word(word)
        # A word can be saved by the same call that says it was used wrong.
        for messages, mistake in of_words:
            self.word_mistake(messages, mistake)
        for right_use in call.right_uses:
            self.right_use(right_use)
        for fact in call.facts:
            self.fact(fact)
        for name in call.closed:
            self.close(name)
        for level in call.levels:
            self.level(level)
        newest = self.newest_live()
        if newest is not None and self.db.total_changes != before:
            self.db.execute(
                "UPDATE chats SET changed_at = ? WHERE id = ?",
                (time_text(self.now), newest.chat_id),
            )


def remember(db: sqlite3.Connection, now: datetime, call: RememberCall) -> str:
    """Store the good entries, and name each entry that is not stored."""
    with write(db):
        save = _Save(db, now)
        save.run(call)
    clean(db)
    return "\n".join(["ok, but not stored:", *save.refused]) if save.refused else "ok"


def _full_hour(value: str) -> str | None:
    """Give the nearest full hour of an `H:MM` time, or None for another text."""
    try:
        moment = datetime.strptime(value, "%H:%M")
    except ValueError:
        return None
    return f"{moment + timedelta(minutes=30):%H}:00"
