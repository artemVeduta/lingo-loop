"""The parts that the readers of the histories use."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import cast


class CannotRead(Exception):
    """Nothing in the history of a source can be read."""


def json_object(raw: str | bytes) -> dict[str, object] | None:
    """Give the JSON object of a text, or nothing for another text."""
    try:
        value = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def json_lines(
    files: Iterable[Path], skips: Callable[[Path, bytes], bool] = lambda path, line: False
) -> Iterator[tuple[Path, dict[str, object]]]:
    """Give each good record of the files, and raise `CannotRead` when no content was good."""
    content = good = False
    for path in files:
        try:
            with path.open("rb") as lines:
                for line in lines:
                    if not line.strip():
                        continue
                    content = True
                    # A skipped object counts as good, because a parse costs most of the time.
                    if line.startswith(b"{") and skips(path, line):
                        good = True
                        continue
                    record = json_object(line)
                    if record is not None:
                        good = True
                        yield path, record
        except OSError:
            content = True
    if content and not good:
        raise CannotRead


def blocks(content: object) -> list[dict[str, object]]:
    """Give the blocks of a content that is a list."""
    items = cast("list[object]", content) if isinstance(content, list) else []
    return [cast("dict[str, object]", item) for item in items if isinstance(item, dict)]


def block_text(content: object) -> str:
    """Give the joined text of the text blocks of a content."""
    texts = (block.get("text") for block in blocks(content) if block.get("type") == "text")
    return "\n".join(text for text in texts if isinstance(text, str))


def iso_time(value: object) -> datetime | None:
    """Give the time of an ISO 8601 text with a time zone, or nothing."""
    try:
        time = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return time if time.tzinfo else None


def millisecond_time(value: object) -> datetime | None:
    """Give the time of a number of milliseconds since 1970, or nothing."""
    if not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except (ValueError, OverflowError, OSError):
        return None
