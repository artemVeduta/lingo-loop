"""The rule that finds the older versions of one message that was edited and sent again."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from functools import cached_property
from itertools import islice

from lingo_loop.memory.numbers import (
    DRAFT_HOURS,
    DRAFT_NEIGHBORS,
    DRAFT_SAME_PERCENT,
    DRAFT_START_CHARACTERS,
    DRAFT_START_PERCENT,
)


@dataclass(frozen=True)
class _Sent:
    """One text with its time."""

    text: str
    at: datetime

    @cached_property
    def words(self) -> frozenset[str]:
        return frozenset(self.text.split())


def _same_start(one: str, other: str) -> bool:
    """Tell if one text starts with most of the other."""
    shorter = min(len(one), len(other))
    start = max(DRAFT_START_CHARACTERS, shorter * DRAFT_START_PERCENT // 100)
    return shorter >= start and one[:start] == other[:start]


def _share_words(one: _Sent, other: _Sent) -> bool:
    """Tell if the texts share half of their words, which is a much faster check than `difflib`."""
    return 2 * len(one.words & other.words) >= max(len(one.words), len(other.words))


def _has_newer_version(sent: _Sent, later: Iterable[_Sent]) -> bool:
    # With `autojunk`, `difflib` ignores the common letters of a long text.
    matcher = SequenceMatcher(None, "", sent.text, autojunk=False)
    for newer in later:
        if newer.at - sent.at >= timedelta(hours=DRAFT_HOURS):
            return False
        if _same_start(sent.text, newer.text):
            return True
        if _share_words(sent, newer):
            matcher.set_seq1(newer.text)
            # The two quick ratios are upper limits of the slow one.
            checks = (matcher.real_quick_ratio, matcher.quick_ratio, matcher.ratio)
            if all(100 * check() > DRAFT_SAME_PERCENT for check in checks):
                return True
    return False


def without_drafts(newest: Mapping[str, datetime]) -> dict[str, datetime]:
    """Give the texts of one source and their times, with only the newest version of each."""
    sent = sorted((_Sent(text, at) for text, at in newest.items()), key=lambda one: one.at)
    # ponytail: a version after more than DRAFT_NEIGHBORS other texts stays; a higher limit finds it.
    return {
        one.text: one.at
        for number, one in enumerate(sent, 1)
        if not _has_newer_version(one, islice(sent, number, number + DRAFT_NEIGHBORS))
    }
