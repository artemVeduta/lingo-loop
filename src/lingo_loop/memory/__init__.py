"""The memory core, and the only part of it that callers use."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Self

from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory.calls import (
    Band,
    Fact,
    ForgetCall,
    ImportCall,
    Level,
    Mistake,
    OldMistake,
    RecallCall,
    RememberCall,
    RightUse,
    Setting,
    Word,
)
from lingo_loop.memory.database import (
    CANNOT_KEEP,
    CANNOT_READ,
    Clock,
    MemoryDamaged,
    MemoryUnavailable,
    Prepared,
    check,
    cleanup_is_open,
    connect_current,
    needed_version,
    prepare_memory,
    reading,
    system_clock,
)
from lingo_loop.memory.events import NO_OPENER, NOT_OWNER, HostEvent, take_event
from lingo_loop.memory.forget import forget
from lingo_loop.memory.imports import FoundMessage, FoundSource, import_messages, store_counts
from lingo_loop.memory.names import language_name, word_key
from lingo_loop.memory.numbers import HOOK_SECONDS, HOST_HOOK_SECONDS, PRECHECK_SECONDS
from lingo_loop.memory.openers import OpenerDecision, OpenerTimes, decide, times
from lingo_loop.memory.patterns import PATTERNS, ErrorTag
from lingo_loop.memory.recall import recall
from lingo_loop.memory.remember import remember
from lingo_loop.memory.take_over import (
    MoveCounts,
    OldAnswer,
    OldHistory,
    OldMistakeRow,
    OldProfile,
    OldReview,
    OldWord,
    take_over,
)
from lingo_loop.memory.text_filter import REMOVED

__all__ = [
    "CANNOT_KEEP",
    "CANNOT_READ",
    "HOOK_SECONDS",
    "HOST_HOOK_SECONDS",
    "NOT_OWNER",
    "NO_OPENER",
    "PATTERNS",
    "REMOVED",
    "Band",
    "Clock",
    "ErrorTag",
    "Fact",
    "ForgetCall",
    "FoundMessage",
    "FoundSource",
    "Health",
    "HostEvent",
    "ImportCall",
    "Level",
    "Memory",
    "MemoryDamaged",
    "MemoryUnavailable",
    "Mistake",
    "MoveCounts",
    "OldAnswer",
    "OldHistory",
    "OldMistake",
    "OldMistakeRow",
    "OldProfile",
    "OldReview",
    "OldWord",
    "OpenerDecision",
    "OpenerTimes",
    "PRECHECK_SECONDS",
    "Prepared",
    "RecallCall",
    "RememberCall",
    "RightUse",
    "Setting",
    "Word",
    "language_name",
    "needed_version",
    "open_memory",
    "prepare_memory",
    "system_clock",
    "word_key",
]


@dataclass(frozen=True)
class Health:
    """The facts of the memory for `tutor doctor`."""

    messages: int
    unknown_form: int
    moved: bool
    cleanup_open: bool


class Memory:
    """One open memory, which closes its connection at the end of its `with` block."""

    def __init__(self, db: sqlite3.Connection, folder: LearnerFolder, clock: Clock) -> None:
        self.db = db
        self.folder = folder
        self.clock = clock

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.db.close()

    def take_event(self, event: HostEvent) -> str | None:
        """Save one host event, and give the state text when the model needs it."""
        return take_event(self.db, self.folder.memory, self.clock(), event)

    def remember(self, call: RememberCall) -> str:
        """Store what the model reports before its reply, and give the answer for the model."""
        return remember(self.db, self.clock(), call)

    def forget(self, call: ForgetCall) -> str:
        """Say what the call removes, and remove it when the learner said yes."""
        return forget(self.db, self.folder, call)

    def recall(self, call: RecallCall, host: str, provider: str | None) -> str:
        """Give the model what it asks to read."""
        return recall(self.db, self.folder.memory, self.clock(), call, host, provider)

    def import_messages(
        self, call: ImportCall, found: Sequence[FoundSource], host: str, provider: str | None
    ) -> str:
        """Count the found messages, or import them after the yes of the learner."""
        return import_messages(
            self.db, self.folder.memory, self.clock(), call, found, host, provider
        )

    def store_counts(self, found: Sequence[FoundSource]) -> None:
        """Store the number of usable messages of each source, and no text."""
        store_counts(self.db, self.folder.memory, self.clock(), found)

    def take_over(self, history: OldHistory) -> MoveCounts:
        """Copy the old history into the memory one time, and give what is now in it."""
        return take_over(self.db, self.folder, self.clock(), history)

    def opener_decision(self) -> OpenerDecision:
        """Tell if the bot writes first now, and only read."""
        with reading(self.folder.memory):
            return decide(self.db, self.clock())

    def opener_times(self) -> OpenerTimes:
        """Give the time zone and the opener hour of the learner."""
        with reading(self.folder.memory):
            return times(self.db)

    def health(self) -> Health:
        check(self.db, self.folder.memory)
        with reading(self.folder.memory):
            messages, unknown_form, moved = self.db.execute(
                "SELECT count(*), count(*) FILTER (WHERE state = 'unknown_form'),"
                " EXISTS (SELECT 1 FROM chats WHERE host = 'old_lingo_loop') FROM messages"
            ).fetchone()
            open_now = cleanup_is_open(self.db)
        return Health(messages, unknown_form, bool(moved), open_now)


def open_memory(folder: LearnerFolder, clock: Clock = system_clock) -> Memory:
    """Open the memory that `tutor init` made, and never make or change one."""
    return Memory(connect_current(folder.memory), folder, clock)
