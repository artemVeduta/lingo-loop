"""The message sources of the import, and the rules that are the same for all of them."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Collection, Iterator, Sequence
from pathlib import Path

from lingo_loop.hosts.claude_code import history as claude_code
from lingo_loop.hosts.codex import history as codex
from lingo_loop.hosts.hermes import history as hermes
from lingo_loop.hosts.openclaw import history as openclaw
from lingo_loop.hosts.opencode import history as opencode
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import FoundMessage, FoundSource

_Reader = Callable[[], Iterator[tuple[str | None, FoundMessage]]]

_READERS: dict[str, _Reader] = {
    "claude_code": claude_code.read_history,
    "codex": codex.read_history,
    "opencode": opencode.read_history,
    "hermes": hermes.read_history,
    "openclaw": openclaw.read_history,
}
_TEMPORARY = ("/tmp", "/var/tmp", "/private/tmp", "/var/folders", "/private/var/folders")
# A text with one of these starts is a command, or a note of a program and not of the person.
_NOT_PROSE = (
    "!",
    "[Orca",
    "──── From: ",
    "You are working inside Orca",
    "<orca_context",
    "[Since your last message:",
    "Your last turn ended without a written answer.",
    "Please carry out this task from my Orca coordinator",
    "Continue work from the prior Orca session",
)
_ORCHESTRATION = re.compile(r"You have \d+ orchestration messages?(?: \([^)]*\))?\. Run ")
# A command has one slash, and a path that starts a sentence has more.
_COMMAND = re.compile(r"/(?:/|[^\s/]*(?:\s|$))")
_AUTOMATION = "[Orca sent this automation run."


def _keeps(folder: str | None, text: str, dropped: Sequence[Path]) -> bool:
    start = text.lstrip()
    command = _COMMAND.match(start) or _ORCHESTRATION.match(start)
    if start.startswith(_NOT_PROSE) or command or _AUTOMATION in text:
        return False
    if folder is None:
        return True
    path = Path(os.path.normpath(folder))
    return not any(path.is_relative_to(root) for root in dropped)


def _find(name: str, read: _Reader, dropped: Sequence[Path]) -> FoundSource:
    try:
        messages = tuple(m for folder, m in read() if _keeps(folder, m.text, dropped))
    except FileNotFoundError:
        return FoundSource(name, problem="not found")
    # A fault of one source must not stop the others.
    except Exception:
        return FoundSource(name, problem="cannot read")
    return FoundSource(name, messages)


def find_messages(learner: LearnerFolder, names: Collection[str] = ()) -> list[FoundSource]:
    """Give the typed messages of the named sources, or of all sources for no name."""
    roots = [
        Path(tempfile.gettempdir()),
        *map(Path, _TEMPORARY),
        learner.root,
        Path.home() / ".orca" / "bots",
    ]
    # A host can record the real path of a folder that has a link in its path.
    dropped = [*roots, *(root.resolve() for root in roots)]
    return [
        _find(name, read, dropped) for name, read in _READERS.items() if not names or name in names
    ]
