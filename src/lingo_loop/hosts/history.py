"""The parts that the readers of the histories use."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from stat import S_ISDIR
from typing import Any, cast

from lingo_loop.folders import app_folder


class CannotRead(Exception):
    """Nothing in the history of a source can be read."""


def source_folder(variable: str) -> Path:
    """Give the folder of a source, and raise `FileNotFoundError` when there is none."""
    folder = app_folder(variable)
    # `Path.is_dir` hides a permission error in newer versions of Python.
    if not S_ISDIR(folder.stat().st_mode):
        raise FileNotFoundError(folder)
    return folder


def paths_in(folder: Path) -> list[Path]:
    """Give the paths in a folder, or the folder itself when it cannot be listed."""
    try:
        return sorted(folder.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError:
        # The read of a path below it fails too, so the caller counts it as content.
        return [folder]


def decoded(raw: bytes) -> str:
    """Give the text of a database value, also when it is not good UTF-8."""
    return raw.decode(errors="replace")


def database_rows(databases: Iterable[Path], query: str) -> list[tuple[Any, ...]]:
    """Give the rows of each database that can be read, and never change a file."""
    rows: list[tuple[Any, ...]] = []
    read = failed = False
    for path in databases:
        try:
            # `Path.is_file` hides a permission error in newer versions of Python.
            path.stat()
            with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True)) as db:
                db.text_factory = decoded
                rows += db.execute(query).fetchall()
            read = True
        except (FileNotFoundError, NotADirectoryError):
            continue
        except (OSError, sqlite3.Error):
            failed = True
    if read:
        return rows
    if failed:
        raise CannotRead
    raise FileNotFoundError


def jsonl_files(folder: Path, level: int | None = None) -> Iterator[Path]:
    """Give the `.jsonl` files of all levels or of one, and each folder that cannot be listed."""
    paths = paths_in(folder)
    if paths == [folder]:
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
    # A parse costs most of the time, so after the first good line a skipped one is not parsed.
    content = good = False
    for path in files:
        try:
            with path.open("rb") as lines:
                for line in lines:
                    if not line.strip():
                        continue
                    content = True
                    if line.startswith(b"{") and skips(path, line):
                        good = good or json_object(line) is not None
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
