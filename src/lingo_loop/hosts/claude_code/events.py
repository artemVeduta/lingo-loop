"""The reader of the hook input of Claude Code."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit

from lingo_loop.folders import app_folder
from lingo_loop.memory import REMOVED, HostEvent

_HOST = "claude_code"
PASTE = re.compile(r'<pasted_content id="([^"]*)">.*?</pasted_content id="\1">', re.DOTALL)

# A tag with a hyphen, or `channel`, is a wrapper of the host around a text that is not typed.
WRAPPER = re.compile(
    r"\s*<([a-z]+(?:-[a-z]+)+|channel)(?:\s[^>]*)?>.*?</\1>",
    re.DOTALL,
)

_CLOUDS = ("BEDROCK", "VERTEX", "FOUNDRY", "MANTLE", "ANTHROPIC_AWS", "GATEWAY")
# The values that Claude Code reads as a switch that is on.
_ON = {"1", "true", "yes", "on"}


def claude_home() -> Path:
    """Give the folder of the settings of Claude Code."""
    return app_folder("CLAUDE_CONFIG_DIR")


def ai_provider() -> str | None:
    """Give `anthropic`, or nothing when the settings send the text to another place."""
    if any(os.environ.get(f"CLAUDE_CODE_USE_{name}", "").lower() in _ON for name in _CLOUDS):
        return None
    address = os.environ.get("ANTHROPIC_BASE_URL")
    try:
        host = urlsplit(address).hostname if address else "api.anthropic.com"
    except ValueError:
        return None
    return "anthropic" if host == "api.anthropic.com" else None


def read_event(event: str, raw: str) -> HostEvent | None:
    """Give the event of the hook input, or nothing for an input of another form."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    fields = cast("dict[str, object]", data)
    provider = ai_provider()
    match event, fields:
        case "start", {"session_id": str(chat)}:
            compacted = fields.get("source") == "compact"
            return HostEvent("start", _HOST, chat, compacted=compacted, provider=provider)
        case "message", {"session_id": str(chat), "prompt_id": str(key), "prompt": str(text)}:
            typed = PASTE.sub(REMOVED, text)
            unknown = WRAPPER.match(text) is not None
            return HostEvent(
                "message", _HOST, chat, key, typed, unknown_form=unknown, provider=provider
            )
        case "reply", {"session_id": str(chat), "last_assistant_message": str(text)}:
            return HostEvent("reply", _HOST, chat, text=text, provider=provider)
        case _:
            return None
