"""The days on which items return, with no database and no clock."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta


def free_day(taken: Mapping[date, int], tomorrow: date, limit: int) -> date:
    """Give the first day from tomorrow that has fewer than `limit` items."""
    day = tomorrow
    while taken.get(day, 0) >= limit:
        day += timedelta(days=1)
    return day
