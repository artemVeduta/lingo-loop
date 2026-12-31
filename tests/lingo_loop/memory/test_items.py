from __future__ import annotations

from datetime import date

from lingo_loop.memory.items import Item, by_need, read_items

from .conftest import insert, memory_at, take
from .test_remember import mistake, remember

PHONE = "Hello. Yesterday I bought new phone."


def _read() -> tuple[Item, ...]:
    with memory_at("2026-03-03T10:00:00Z") as memory:
        return read_items(memory.db)


def test_items_come_newest_first_with_their_uses() -> None:
    take("2026-03-02T10:00:00Z", "message", PHONE)
    remember(
        "2026-03-02T10:00:00Z",
        messages=[PHONE],
        mistakes=[mistake()],
        words=[{"word": "phone"}],
    )

    word, pattern = _read()

    assert (word.kind, word.key, word.uses) == ("word", "phone", ())
    assert pattern.wrong == pattern.uses
    (use,) = pattern.uses
    assert use.sentence == "Yesterday I bought new phone."
    assert (use.day, use.origin, use.right, use.unaided) == (date(2026, 3, 2), "live", False, True)


def test_only_uses_before_the_day_count() -> None:
    take("2026-03-02T10:00:00Z", "message", PHONE)
    remember("2026-03-02T10:00:00Z", messages=[PHONE], mistakes=[mistake()])
    (pattern,) = _read()

    assert pattern.standing(before=date(2026, 3, 2)) is None
    found = pattern.standing()
    assert found is not None
    assert found.next_day == date(2026, 3, 3)


def test_equal_items_keep_the_order_of_their_making() -> None:
    for key in ("first", "second"):
        insert(
            "items",
            kind="word",
            key=key,
            label=key,
            added_by="learner",
            created_day="2026-03-01",
        )

    assert [item.key for item in by_need(_read(), date(2026, 3, 3))] == ["first", "second"]
