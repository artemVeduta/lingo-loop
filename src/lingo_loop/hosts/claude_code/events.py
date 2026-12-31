"""The reader of the hook input of Claude Code."""

from __future__ import annotations

import json
import re
from typing import cast

from lingo_loop.memory import REMOVED, HostEvent

_HOST = "claude_code"
_PASTE = re.compile(r'<pasted_content id="([^"]*)">.*?</pasted_content id="\1">', re.DOTALL)


def read_event(event: str, raw: str) -> HostEvent | None:
    """Give the event of the hook input, or nothing for an input of another form."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    fields = cast("dict[str, object]", data)
    match event, fields:
        case "start", {"session_id": str(chat)}:
            return HostEvent("start", _HOST, chat, compacted=fields.get("source") == "compact")
        case "message", {"session_id": str(chat), "prompt_id": str(key), "prompt": str(text)}:
            return HostEvent("message", _HOST, chat, key, _PASTE.sub(REMOVED, text))
        case "reply", {"session_id": str(chat), "last_assistant_message": str(text)}:
            return HostEvent("reply", _HOST, chat, text=text)
        case _:
            return None
