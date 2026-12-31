from __future__ import annotations

from datetime import date, timedelta

from lingo_loop.memory.schedule import free_day


def test_free_day_spreads() -> None:
    tomorrow = date(2026, 3, 3)
    taken: dict[date, int] = {}
    for _ in range(7):
        day = free_day(taken, tomorrow, 3)
        taken[day] = taken.get(day, 0) + 1

    assert taken == {tomorrow: 3, tomorrow + timedelta(1): 3, tomorrow + timedelta(2): 1}
