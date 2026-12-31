"""The reader of the history of OpenClaw."""

from __future__ import annotations

from collections.abc import Iterator

from lingo_loop.hosts.history import database_rows, json_object, millisecond_time, paths_in
from lingo_loop.hosts.openclaw.events import openclaw_home
from lingo_loop.memory import FoundMessage

_AUTOMATED = {"cron", "hook", "subagent"}
# The search table has the complete text of each message, and a long event is compressed.
_QUERY = (
    "SELECT (SELECT e.event_json FROM transcript_events e WHERE e.session_id = f.session_id"
    " ORDER BY e.seq LIMIT 1), n.session_key, f.text, f.timestamp"
    " FROM session_transcript_fts f"
    " JOIN session_windows w ON w.session_id = f.session_id"
    " JOIN session_nodes n ON n.session_key = w.session_key"
    " WHERE f.role = 'user' AND n.spawned_by IS NULL"
    " AND IFNULL(n.created_via, 'operator') IN ('operator', 'channel')"
    " AND w.spawned_by IS NULL AND w.hook_external_content_source IS NULL"
    " AND IFNULL(w.chat_type, 'direct') = 'direct' ORDER BY f.timestamp"
)


def read_history() -> Iterator[tuple[str | None, FoundMessage]]:
    """Give each typed message of each agent of the default profile with its folder."""
    agents = paths_in(openclaw_home() / ".openclaw" / "agents")
    databases = [agent / "agent" / "openclaw-agent.sqlite" for agent in agents]
    for event, key, text, time in database_rows(databases, _QUERY):
        if _AUTOMATED & set(str(key).split(":")):
            continue
        folder = (json_object(event or "") or {}).get("cwd")
        sent_at = millisecond_time(time)
        if sent_at is not None and isinstance(text, str) and text.strip():
            yield folder if isinstance(folder, str) else None, FoundMessage(text.strip(), sent_at)
