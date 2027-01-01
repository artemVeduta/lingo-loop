"""The stored items with their uses, and which of them return."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from lingo_loop.memory import numbers
from lingo_loop.memory.names import sentence_with
from lingo_loop.memory.schedule import Standing, standing


@dataclass(frozen=True)
class ItemUse:
    """One use of one item, with the text of its message."""

    message_id: int
    sent_at: str
    day: date
    origin: str
    right: bool
    quote: str
    better: str | None
    changes_meaning: bool
    unaided: bool
    text: str

    @property
    def sentence(self) -> str:
        """Cut the sentence on each read, because a text shows only a few of the uses."""
        return sentence_with(self.text, self.quote)

    @property
    def age(self) -> tuple[str, int]:
        return self.sent_at, self.message_id


@dataclass(frozen=True)
class Item:
    """One pattern or saved word, with its uses from the oldest message."""

    kind: str
    key: str
    label: str
    explained: bool
    created_day: date
    first_due: date | None
    uses: tuple[ItemUse, ...]

    @property
    def wrong(self) -> tuple[ItemUse, ...]:
        return tuple(use for use in self.uses if not use.right)

    @property
    def is_open(self) -> bool:
        """Tell if the item has a standing and is not learned."""
        at = self.standing()
        return at is not None and at.learned_on is None

    def standing(self, before: date | None = None) -> Standing | None:
        """Give where the item stands, or None for a pattern with no wrong use."""
        uses = [use for use in self.uses if before is None or use.day < before]
        if self.kind == "word":
            start = self.created_day
        else:
            start = min((use.day for use in uses if not use.right), default=None)
            if start is None:
                return None
        first_return = self.first_due or start + timedelta(days=numbers.RETURN_STEPS[0])
        unaided = [(use.day, use.right) for use in uses if use.unaided]
        return standing(unaided, first_return, numbers.RETURN_STEPS)


def read_items(db: sqlite3.Connection) -> tuple[Item, ...]:
    """Give all items, the newest first."""
    uses: dict[int, list[ItemUse]] = {}
    for (
        item,
        message,
        sent_at,
        day,
        origin,
        result,
        quote,
        better,
        meaning,
        unaided,
        text,
    ) in db.execute(
        "SELECT item_id, message_id, sent_at, day, origin, result, quote, better,"
        " changes_meaning, unaided, text FROM uses JOIN messages ON messages.id = message_id"
        " WHERE item_id IS NOT NULL ORDER BY sent_at, message_id, uses.id"
    ):
        uses.setdefault(item, []).append(
            ItemUse(
                message_id=message,
                sent_at=sent_at,
                day=date.fromisoformat(day),
                origin=origin,
                right=result == "right",
                quote=quote,
                better=better,
                changes_meaning=bool(meaning),
                unaided=bool(unaided),
                text=text,
            )
        )
    return tuple(
        Item(
            kind=kind,
            key=key,
            label=label,
            explained=bool(explained),
            created_day=date.fromisoformat(created),
            first_due=None if first_due is None else date.fromisoformat(first_due),
            uses=tuple(uses.get(item, ())),
        )
        for item, kind, key, label, explained, created, first_due in db.execute(
            "SELECT id, kind, key, label, explained, created_day, first_due FROM items"
            " ORDER BY created_day DESC, id DESC"
        )
    )


def by_need(found: Iterable[Item], today: date) -> list[Item]:
    """Sort items, given newest first, in the order in which they return."""

    def need(item: Item) -> tuple[bool, int, date]:
        at = item.standing(before=today)
        next_day = date.max if at is None or at.next_day is None else at.next_day
        if item.kind == "word":
            return False, 0, next_day
        return not any(use.changes_meaning for use in item.wrong), -len(item.wrong), next_day

    # The sort is stable, so equal items stay with the oldest first.
    return sorted(reversed(tuple(found)), key=need)


def bring_back(found: Sequence[Item], today: date) -> tuple[Item, ...]:
    """Give the due patterns and then the due words that the limits of the day permit."""
    chosen: list[Item] = []
    limits = (("pattern", numbers.PATTERNS_IN_LESSON), ("word", numbers.WORDS_IN_LESSON))
    for kind, limit in limits:
        free: list[Item] = []
        for item in found:
            at = item.standing(before=today) if item.kind == kind else None
            if at is None or at.next_day is None or at.next_day > today:
                continue
            # A due item with a use today keeps its place in the limit of the day.
            if any(use.day == today for use in item.uses):
                limit -= 1
            else:
                free.append(item)
        chosen += by_need(free, today)[: max(limit, 0)]
    return tuple(chosen)
