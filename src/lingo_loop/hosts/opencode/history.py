"""The reader of the history of OpenCode."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, suppress

from lingo_loop.folders import app_folder
from lingo_loop.hosts.history import CannotRead, blocks, decoded, json_object, millisecond_time
from lingo_loop.memory import FoundMessage

# `opencode run` of the older tables denies these three, and the newer tables have no such mark.
_RUN_DENIES = {"question", "plan_enter", "plan_exit"}

_Row = tuple[str | None, str, object]  # folder, text, milliseconds


def _is_run(permission: object) -> bool:
    found = json_object(f'{{"rules": {permission}}}') if permission else None
    denied = [
        str(rule.get("permission"))
        for rule in blocks((found or {}).get("rules"))
        if rule.get("action") == "deny"
    ]
    return set(denied) >= _RUN_DENIES


def _dropped_sessions(db: sqlite3.Connection, table: str) -> set[object]:
    """Give each session of a subagent or of a headless run."""
    sessions = [dict(row) for row in db.execute(f"SELECT * FROM {table}")]
    return {
        session["id"]
        for session in sessions
        if session["parent_id"] is not None or _is_run(session.get("permission"))
    }


def _new_rows(db: sqlite3.Connection, dropped: set[object]) -> Iterator[_Row | None]:
    """Give each user message of the newer tables, or nothing for a bad one."""
    for session, folder, time, data in db.execute(
        "SELECT s.id, s.directory, m.time_created, m.data FROM session_message m"
        " JOIN session_v2 s ON s.id = m.session_id WHERE m.type = 'user' ORDER BY m.time_created"
    ):
        match json_object(data):
            case {"text": str(text)}:
                if session not in dropped:
                    yield folder, text, time
            case _:
                yield None


def _old_rows(db: sqlite3.Connection, dropped: set[object]) -> Iterator[_Row | None]:
    """Give each user message of the older tables with its typed parts, or nothing for a bad one."""
    messages: dict[str, tuple[str | None, list[str], object]] = {}
    for message, session, folder, time, info, data in db.execute(
        "SELECT m.id, s.id, s.directory, m.time_created, m.data, p.data FROM part p"
        " JOIN message m ON m.id = p.message_id JOIN session s ON s.id = m.session_id"
        " ORDER BY m.time_created, m.id, p.id"
    ):
        head, part = json_object(info), json_object(data)
        if head is None or part is None:
            yield None
            continue
        if session in dropped or head.get("role") != "user":
            continue
        match part:
            case {"type": "text", "text": str(text)} if not (
                part.get("synthetic") or part.get("ignored")
            ):
                messages.setdefault(message, (folder, [], time))[1].append(text)
            case _:
                pass
    for folder, texts, time in messages.values():
        yield folder, "\n".join(texts), time


_LAYOUTS = (
    ({"session_v2", "session_message"}, _new_rows),
    ({"session", "message", "part"}, _old_rows),
)


def read_history() -> Iterator[tuple[str | None, FoundMessage]]:
    """Give each typed message of the database with its folder, and never change the file."""
    path = app_folder("XDG_DATA_HOME") / "opencode" / "opencode.db"
    # `Path.is_file` hides a permission error in newer versions of Python.
    path.stat()
    rows: list[_Row | None] = []
    read = False
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            db.text_factory = decoded
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_master")}
            dropped: set[object] = set()
            # A fault in the tables of one layout must not lose the rows of the other one.
            for table in tables & {"session", "session_v2"}:
                try:
                    dropped |= _dropped_sessions(db, table)
                except (sqlite3.Error, KeyError):
                    tables.remove(table)
            for needed, layout in _LAYOUTS:
                if needed <= tables:
                    with suppress(sqlite3.Error):
                        rows += list(layout(db, dropped))
                        read = True
    except sqlite3.Error as error:
        raise CannotRead from error
    if not read or (rows and not any(rows)):
        raise CannotRead
    for row in filter(None, rows):
        folder, text, time = row
        sent_at = millisecond_time(time)
        if sent_at is not None and text.strip():
            yield folder, FoundMessage(text.strip(), sent_at)
