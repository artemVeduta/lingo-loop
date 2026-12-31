"""The reader of the history of Claude Code."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from typing import cast

from lingo_loop.hosts.claude_code.events import PASTE, WRAPPER
from lingo_loop.hosts.history import (
    block_text,
    blocks,
    iso_time,
    json_lines,
    millisecond_time,
)
from lingo_loop.memory import REMOVED, FoundMessage

# The marks that stand for a paste or an image in a typed text.
_MARK = re.compile(
    r"\[(?:Pasted text|Image|\.\.\.Truncated text) #\d+(?: \+\d+ lines)?(?:\.\.\.)?\]"
)
# Each transcript record that `_transcript` accepts has one of these.
_MARKS = (b'"user"', b'"queued_command"')
_NOT_TYPED = ("isSidechain", "isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")


def _text(content: object) -> str | None:
    """Give the text of a content, or nothing for the output of a tool."""
    if isinstance(content, str):
        return content
    if any(block.get("type") == "tool_result" for block in blocks(content)):
        return None
    return block_text(content)


def _by_person(item: dict[str, object], entrypoint: object, orca_mark: bool) -> bool:
    """Tell if the record has a certain mark of a message that the person typed."""
    origin = item.get("origin")
    if origin is None:
        return entrypoint == "orca" and orca_mark
    match origin:
        case {"kind": "human"}:
            return True
        case _:
            return False


def _transcript(record: dict[str, object]) -> str | None:
    """Give the typed text of one record of a transcript, or nothing."""
    entrypoint = record.get("entrypoint")
    # An entrypoint that starts with `sdk` is a headless run.
    if str(entrypoint).startswith("sdk") or any(record.get(name) for name in _NOT_TYPED):
        return None
    match record:
        case {"type": "user", "message": {"content": object() as content}}:
            sdk = record.get("promptSource") == "sdk"
            return _text(content) if _by_person(record, entrypoint, sdk) else None
        case {
            "type": "attachment",
            "attachment": {
                "type": "queued_command",
                "commandMode": "prompt",
                "prompt": object() as content,
            } as queued,
        }:
            item = cast("dict[str, object]", queued)
            typed = not item.get("isMeta") and _by_person(item, entrypoint, True)
            return _text(content) if typed else None
        case _:
            return None


def read_history() -> Iterator[tuple[str | None, FoundMessage]]:
    """Give each typed message of the terminal history and of the transcripts with its folder."""
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser()
    if not root.is_dir():
        raise FileNotFoundError(root)
    history = root / "history.jsonl"
    files = chain([history] if history.exists() else [], root.glob("projects/*/*.jsonl"))

    def skips(path: Path, line: bytes) -> bool:
        return path != history and not any(mark in line for mark in _MARKS)

    for path, record in json_lines(files, skips):
        if path == history:
            text, folder = record.get("display"), record.get("project")
            sent_at = millisecond_time(record.get("timestamp"))
        else:
            text, folder = _transcript(record), record.get("cwd")
            sent_at = iso_time(record.get("timestamp"))
        if not isinstance(text, str) or sent_at is None:
            continue
        text = _MARK.sub(REMOVED, PASTE.sub(REMOVED, text)).strip()
        if text and not WRAPPER.match(text):
            yield folder if isinstance(folder, str) else None, FoundMessage(text, sent_at)
