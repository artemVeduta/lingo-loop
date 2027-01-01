"""The reader of the history of Hermes."""

from __future__ import annotations

from collections.abc import Iterator

from lingo_loop.hosts.hermes.events import hermes_home
from lingo_loop.hosts.history import (
    block_text,
    database_rows,
    json_object,
    millisecond_time,
    paths_in,
)
from lingo_loop.hosts.plugin_events import PROFILE, is_hermes_note
from lingo_loop.memory import FoundMessage

_AUTOMATED = {"cron", "webhook", "push", "kanban", "tool", "oneshot", "subagent", "curator"}
_DIRECT = (None, "", "dm", "direct", "private")
# Hermes writes a content with parts as this mark and the JSON list of the parts.
_PARTS = "\x00json:"
_QUERY = (
    "SELECT s.cwd, s.source, s.created_source, s.chat_type, m.content, m.timestamp"
    " FROM messages m JOIN sessions s ON s.id = m.session_id"
    " WHERE m.role = 'user' AND NOT m._compressed_summary ORDER BY m.timestamp"
)


def _typed(content: str) -> str:
    if not content.startswith(_PARTS):
        return content
    found = json_object(f'{{"parts": {content.removeprefix(_PARTS)}}}') or {}
    return block_text(found.get("parts"))


def read_history() -> Iterator[tuple[str | None, FoundMessage]]:
    """Give each typed message of the home and of each profile but ours, with its folder."""
    home = hermes_home()
    profiles = (path for path in paths_in(home / "profiles") if path.name != PROFILE)
    databases = [folder / "state.db" for folder in (home, *profiles)]
    for folder, source, created, chat, content, time in database_rows(databases, _QUERY):
        if {source, created} & _AUTOMATED or chat not in _DIRECT or not isinstance(content, str):
            continue
        text = _typed(content).strip()
        sent_at = millisecond_time(time * 1000) if isinstance(time, int | float) else None
        if sent_at is not None and text and not is_hermes_note(text):
            yield folder, FoundMessage(text, sent_at)
