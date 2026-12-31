"""The writers of invented histories for the tests of the readers."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

WORK = "/invented/work"
STAMP = "2026-03-01T09:00:00.000Z"
MILLISECONDS = 1_772_355_600_000

Record = dict[str, object]


@contextmanager
def closed(path: Path) -> Iterator[None]:
    """Take the access to a folder away, and give it back also after a failure."""
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


def json_file(path: Path, records: Sequence[object]) -> Path:
    """Write one record for each line, where a text is a line as it is."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = (r if isinstance(r, str) else json.dumps(r) for r in records)
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return path


def claude_history(root: Path, *display: str | Record) -> None:
    """Write `history.jsonl`, where a record changes or adds fields."""
    base: Record = {"timestamp": MILLISECONDS, "project": WORK, "pastedContents": {}}
    json_file(
        root / "history.jsonl",
        [base | ({"display": d} if isinstance(d, str) else d) for d in display],
    )


def claude_transcript(root: Path, *records: object, name: str = "chat.jsonl") -> None:
    json_file(root / "projects" / "-invented-work" / name, records)


def typed(content: object, **fields: object) -> Record:
    """Give the record of a message that the person typed in the terminal."""
    return {
        "type": "user",
        "entrypoint": "cli",
        "origin": {"kind": "human"},
        "cwd": WORK,
        "timestamp": STAMP,
        "message": {"role": "user", "content": content},
    } | fields


def queued(prompt: object, entrypoint: str = "orca", **fields: object) -> Record:
    return {
        "type": "attachment",
        "entrypoint": entrypoint,
        "cwd": WORK,
        "timestamp": STAMP,
        "attachment": {"type": "queued_command", "commandMode": "prompt", "prompt": prompt}
        | fields,
    }


def codex_meta(**fields: object) -> Record:
    payload: Record = {"cwd": WORK, "source": "cli", "thread_source": "user"}
    return {"type": "session_meta", "timestamp": STAMP, "payload": payload | fields}


def codex_item(text: str) -> Record:
    item = {"type": "UserMessage", "id": "1", "content": [{"type": "text", "text": text}]}
    return {
        "type": "event_msg",
        "timestamp": STAMP,
        "payload": {"type": "item_completed", "item": item},
    }


def codex_message(text: str, **fields: object) -> Record:
    payload: Record = {"type": "user_message", "message": text}
    return {"type": "event_msg", "timestamp": STAMP, "payload": payload | fields}


def codex_session(
    root: Path, meta: object, *records: object, name: str = "sessions/2026/03/01/a.jsonl"
) -> None:
    json_file(root / name, [meta, *records])


def opencode_database(
    root: Path,
    sessions: Sequence[Record] = ({"id": "s1"},),
    messages: Sequence[tuple[str, str, object]] = (),
    parts: Sequence[tuple[str, object]] = (),
    old: bool = False,
) -> Path:
    """Make a database with messages of (session, type, data) and, when old, parts of them."""
    path = root / "opencode" / "opencode.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    session, message = ("session", "message") if old else ("session_v2", "session_message")
    db = sqlite3.connect(path)
    db.execute(f"CREATE TABLE {session} (id, parent_id, directory, permission)")
    db.execute(f"CREATE TABLE {message} (id, session_id, type, time_created, data)")
    for row in sessions:
        full = {"parent_id": None, "directory": WORK, "permission": None} | row
        db.execute(f"INSERT INTO {session} VALUES (:id, :parent_id, :directory, :permission)", full)
    for number, (chat, kind, data) in enumerate(messages):
        db.execute(
            f"INSERT INTO {message} VALUES (?, ?, ?, ?, ?)",
            (f"m{number}", chat, kind, MILLISECONDS, _data(data)),
        )
    if old:
        db.execute("CREATE TABLE part (id, message_id, data)")
        for number, (owner, data) in enumerate(parts):
            db.execute("INSERT INTO part VALUES (?, ?, ?)", (f"p{number}", owner, _data(data)))
    db.commit()
    db.close()
    return path


def _data(data: object) -> str:
    return data if isinstance(data, str) else json.dumps(data)
