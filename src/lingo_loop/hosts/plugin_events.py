"""The reader of the hook input of our plugins, and what the readers of the new hosts share."""

from __future__ import annotations

import json
from typing import Literal, cast
from urllib.parse import urlsplit

from lingo_loop.memory import HostEvent

PROFILE = "english-teacher"
PLUGIN = "lingo-loop"

_KEYS = {"event", "chat_id", "message_id", "text", "provider", "channel"}
_OPENAI = ("openai.com", "chatgpt.com")
_COMPANY_DOMAINS = {
    "anthropic": ("anthropic.com",),
    "openai": _OPENAI,
    "openai-api": _OPENAI,
    "openai-codex": _OPENAI,
}


def setting(data: object, *keys: str) -> object:
    """Give the value below the keys, or nothing where the data has no such table."""
    for key in keys:
        if not isinstance(data, dict):
            return None
        data = cast("dict[str, object]", data).get(key)
    return data


def company_of(provider: object, address: object) -> str | None:
    """Give the provider, or nothing when the address sends the text to another place."""
    if not isinstance(provider, str):
        return None
    if address is None or address == "":
        return provider
    if not isinstance(address, str):
        return None
    try:
        host = urlsplit(address).hostname or ""
    except ValueError:
        return None
    domains = _COMPANY_DOMAINS.get(provider, ())
    known = any(host == domain or host.endswith(f".{domain}") for domain in domains)
    return provider if known else None


def is_hermes_note(text: str) -> bool:
    """Tell if Hermes put a note of its own in brackets before the text of the person."""
    return text.lstrip().startswith("[")


def read_event(host: str, event: str, raw: str) -> HostEvent | None:
    """Give the event of the plugin input, or nothing for an input of another form."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or set(cast("dict[str, object]", data)) != _KEYS:
        return None
    match cast("dict[str, object]", data):
        case {
            "event": "start" | "message" | "reply" as kind,
            "chat_id": str(chat),
            "message_id": str() | None as key,
            "text": str(text),
            "provider": str() | None as provider,
            "channel": "app" | "telegram" as channel,
        } if kind == event and (key is not None) == (kind == "message"):
            if kind == "start" and text:
                return None
            note = host == "hermes" and kind == "message" and is_hermes_note(text)
            return HostEvent(
                cast('Literal["start", "message", "reply"]', kind),
                host,
                chat,
                key,
                text,
                unknown_form=note,
                provider=provider,
                channel=cast('Literal["app", "telegram"]', channel),
            )
        case _:
            return None
