"""The reader of the hook input of Codex."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import cast

from lingo_loop.errors import TutorError
from lingo_loop.folders import app_folder
from lingo_loop.hosts.plugin_events import company_of, setting
from lingo_loop.memory import HostEvent

_HOST = "codex"


def codex_home() -> Path:
    """Give the folder of the settings of Codex."""
    return app_folder("CODEX_HOME")


def ai_provider() -> str | None:
    """Give the provider of the settings, or nothing when they send the text to another place."""
    try:
        config: object = tomllib.loads((codex_home() / "config.toml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        config = {}
    except (OSError, ValueError, TutorError):
        return None
    name = setting(config, "model_provider")
    provider = "openai" if name is None else name
    if not isinstance(provider, str):
        return None
    if provider == "openai":
        return company_of(provider, setting(config, "openai_base_url"))
    return company_of(provider, setting(config, "model_providers", provider, "base_url"))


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
        case "message", {"session_id": str(chat), "turn_id": str(key), "prompt": str(text)}:
            return HostEvent("message", _HOST, chat, key, text, provider=provider)
        case "reply", {"session_id": str(chat), "last_assistant_message": str(text)}:
            return HostEvent("reply", _HOST, chat, text=text, provider=provider)
        case _:
            return None
