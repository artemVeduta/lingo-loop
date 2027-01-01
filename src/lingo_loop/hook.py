"""One hook event: the input of a host goes in, and the text for the model comes out."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress

from lingo_loop.hosts.claude_code import events as claude_code
from lingo_loop.hosts.codex import events as codex
from lingo_loop.hosts.hermes import events as hermes
from lingo_loop.hosts.openclaw import events as openclaw
from lingo_loop.hosts.orca import events as orca
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import (
    CANNOT_KEEP,
    CANNOT_READ,
    NO_OPENER,
    NOT_OWNER,
    Clock,
    MemoryUnavailable,
    open_memory,
    system_clock,
)

_READERS = {
    "claude_code": claude_code.read_event,
    "codex": codex.read_event,
    "hermes": hermes.read_event,
    "openclaw": openclaw.read_event,
    "orca": orca.read_event,
}


def failure_line(event: str, error: Exception | None = None) -> str:
    """Give the status line of a failed event, which is empty for a reply."""
    if event == "reply":
        return ""
    if event != "message":
        return CANNOT_READ
    return error.status_line if isinstance(error, MemoryUnavailable) else CANNOT_KEEP


def run_hook(
    event: str,
    host: str,
    folder: LearnerFolder,
    raw: str,
    clock: Clock = system_clock,
    at_limit: Callable[[str], None] = lambda line: None,
) -> str:
    """Give one event to the memory, and never raise, because a hook must not harm the chat."""
    failed_opener = ""
    try:
        found = _READERS[host](event, raw)
        if found is None:
            return failure_line(event)
        if found.kind == "nobody":
            return ""
        if found.kind in ("other", "stranger"):
            line = NOT_OWNER if found.kind == "stranger" else ""
            # The line does not depend on the memory, also when the time limit stops the save.
            at_limit(line)
            with suppress(Exception), open_memory(folder, clock) as memory:
                memory.take_event(found)
            return line
        if found.kind == "opener":
            # The check before the next opener cannot see an opener that the memory did not record.
            failed_opener = NO_OPENER
            at_limit(NO_OPENER)
        with open_memory(folder, clock) as memory:
            return memory.take_event(found) or ""
    except Exception as error:
        return failed_opener or failure_line(event, error)
