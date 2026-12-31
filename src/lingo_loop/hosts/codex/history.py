"""The reader of the history of Codex."""

from __future__ import annotations

import os
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from typing import cast

from lingo_loop.hosts.history import block_text, iso_time, json_lines
from lingo_loop.memory import FoundMessage

# The sources of a session in which a person types.
_INTERACTIVE = ("cli", "vscode", {"custom": "atlas"}, {"custom": "chatgpt"})
# The host puts its context before this line, and the words of the person after it.
_REQUEST = "## My request for Codex:"


def _session(record: dict[str, object]) -> tuple[bool, str | None]:
    """Tell from the first record if a person types in this session, and give its folder."""
    match record:
        case {"type": "session_meta", "payload": {"source": object() as source} as payload}:
            meta = cast("dict[str, object]", payload)
            typed = source in _INTERACTIVE and meta.get("thread_source") in (None, "user")
            folder = meta.get("cwd")
            return typed, folder if isinstance(folder, str) else None
        case _:
            return False, None


def _text(record: dict[str, object]) -> str | None:
    """Give the text of a typed message in the new or the old format, or nothing."""
    match record:
        case {"type": "event_msg", "payload": {"type": "user_message", "message": str(text)} as p}:
            kind = cast("dict[str, object]", p).get("kind")
            return text if kind in (None, "plain") else None
        case {
            "type": "event_msg",
            "payload": {
                "type": "item_completed",
                "item": {"type": "UserMessage", "content": object() as content},
            },
        }:
            return block_text(content)
        case _:
            return None


def read_history() -> Iterator[tuple[str | None, FoundMessage]]:
    """Give each typed message of the sessions and the archive with its folder."""
    root = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser()
    if not root.is_dir():
        raise FileNotFoundError(root)
    # ponytail: compressed `.jsonl.zst` files are not read; `compression.zstd` needs Python 3.14.
    files = chain.from_iterable(
        sorted(root.glob(f"{name}/**/*.jsonl")) for name in ("sessions", "archived_sessions")
    )
    sessions: dict[Path, tuple[bool, str | None]] = {}
    for path, record in json_lines(files):
        if path not in sessions:
            sessions[path] = _session(record)
        typed, folder = sessions[path]
        text = _text(record) if typed else None
        sent_at = iso_time(record.get("timestamp"))
        if text is None or sent_at is None:
            continue
        text = text.split(_REQUEST, 1)[-1].strip()
        if text:
            yield folder, FoundMessage(text, sent_at)
