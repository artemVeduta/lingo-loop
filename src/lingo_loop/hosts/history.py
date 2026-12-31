"""The parts that the readers of the histories use."""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from stat import S_ISDIR
from typing import cast


class CannotRead(Exception):
    """Nothing in the history of a source can be read."""


def source_folder(variable: str, default: str) -> Path:
    """Give the folder of a source, and raise `FileNotFoundError` when there is none."""
    folder = Path(os.environ.get(variable) or default).expanduser()
    # `Path.is_dir` hides a permission error in newer versions of Python.
    if not S_ISDIR(folder.stat().st_mode):
        raise FileNotFoundError(folder)
    return folder


def jsonl_files(folder: Path, level: int | None = None) -> Iterator[Path]:
    """Give the `.jsonl` files of all levels or of one, and each folder that cannot be listed."""
    try:
        paths = sorted(folder.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return
    except OSError:
        # The open of this path fails, so `json_lines` counts it as content that is not good.
        yield folder
        return
    for path in paths:
        if level in (None, 1) and path.name.endswith(".jsonl"):
            yield path
        elif level is None:
            # A link can make a loop when the number of levels has no limit.
            if not os.path.islink(path):
                yield from jsonl_files(path)
        elif level > 1:
            yield from jsonl_files(path, level - 1)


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
