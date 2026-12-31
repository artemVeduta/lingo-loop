"""The days on which items return, with no database and no clock."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from lingo_loop.memory import numbers


@dataclass(frozen=True)
class Standing:
    """The next return of an open item, or the day on which a learned item became learned."""

    next_day: date | None
    learned_on: date | None


def standing(
    unaided: Iterable[tuple[date, bool]], first_return: date, steps: Sequence[int]
) -> Standing:
    """Give where one item stands after its unaided uses, each as (learner day, right)."""
    days: dict[date, list[bool]] = {}
    for day, right in unaided:
        days.setdefault(day, []).append(right)
    step = 0
    next_day = first_return
    learned_on: date | None = None
    counted: dict[date, list[bool]] = {}
    for day, uses in sorted(days.items()):
        if all(uses):
            step = min(step + 1, len(steps) - 1)
            counted[day] = uses
            if learned_on is None and _is_learned(counted, day):
                learned_on = day
        else:
            step = 0
            # A use after a mistake of the same day is never unaided, so the right uses of this day came before it.
            before = [right for right in uses if right]
            if learned_on or (before and _is_learned({**counted, day: before}, day)):
                learned_on = None
                counted.clear()
            counted[day] = uses
        next_day = day + timedelta(days=steps[step])
    return Standing(None if learned_on else next_day, learned_on)


def _is_learned(counted: Mapping[date, list[bool]], end: date) -> bool:
    window = {
        day: uses for day, uses in counted.items() if (end - day).days < numbers.LEARNED_WINDOW_DAYS
    }
    right_days = [day for day, uses in window.items() if any(uses)]
    results = [right for uses in window.values() for right in uses]
    return (
        len(right_days) >= numbers.LEARNED_DAYS
        and (max(right_days) - min(right_days)).days >= numbers.LEARNED_SPAN_DAYS
        and 100 * sum(results) >= numbers.LEARNED_PERCENT * len(results)
    )


def free_day(taken: Mapping[date, int], tomorrow: date, limit: int) -> date:
    """Give the first day from tomorrow that has fewer than `limit` items."""
    day = tomorrow
    while taken.get(day, 0) >= limit:
        day += timedelta(days=1)
    return day
