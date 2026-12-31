"""The plugin of Lingo Loop for Hermes, which gives the events of a chat to `tutor hook`."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
from typing import Any, cast
from urllib.parse import urlsplit

# The plugin cannot import `lingo_loop`, so this is a copy of the address rule of `plugin_events`.
_OPENAI = ("openai.com", "chatgpt.com")
_COMPANY_DOMAINS = {
    "anthropic": ("anthropic.com",),
    "openai": _OPENAI,
    "openai-api": _OPENAI,
    "openai-codex": _OPENAI,
}
# Hermes names its own packages here, and `tutor` cannot start with them.
_HERMES_PYTHON = {"PYTHONPATH", "PYTHONHOME"}
# The platforms of Hermes where no person writes.
_NOBODY = {"cron", "subagent", "curator", "webhook", "push", "kanban", "tool"}


def _company_of(provider: object, address: object) -> str | None:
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


def _provider() -> str | None:
    """Give the provider of the model settings of Hermes, or nothing when they cannot be read."""
    try:
        model = importlib.import_module("hermes_cli.config").load_config()["model"]
        return _company_of(model.get("provider"), model.get("base_url"))
    except Exception:
        return None


def _typed(message: object) -> str:
    """Give the text that the person typed, without the other parts of the message."""
    if not isinstance(message, list):
        return message if isinstance(message, str) else ""
    parts = [
        cast("dict[str, str]", p) for p in cast("list[object]", message) if isinstance(p, dict)
    ]
    return "\n".join(part.get("text", "") for part in parts if part.get("type") == "text")


def register(ctx: Any) -> None:
    """Connect the hooks of Hermes to `tutor hook`."""
    program, folder = ctx.get_config("program"), ctx.get_config("folder")
    automated: set[object] = set()

    def send(
        event: str, platform: object, chat: object, message: object = None, text: object = ""
    ) -> str:
        """Give one event to `tutor`, and give nothing on any fault, so the chat goes on."""
        if platform in _NOBODY:
            automated.add(chat)
            return ""
        try:
            data = {
                "event": event,
                "chat_id": chat,
                "message_id": message,
                "text": text,
                "provider": _provider(),
                "channel": "telegram" if platform == "telegram" else "app",
            }
            done = subprocess.run(
                [program, "hook", event, "--host", "hermes", "--folder", folder],
                input=json.dumps(data),
                env={name: v for name, v in os.environ.items() if name not in _HERMES_PYTHON},
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=2,
                check=True,
            )
        except Exception:
            return ""
        return done.stdout.strip()

    def on_message(**call: Any) -> dict[str, str] | None:
        said = send(
            "message",
            call.get("platform"),
            call.get("session_id"),
            call.get("turn_id"),
            _typed(call.get("user_message")),
        )
        return {"context": said} if said else None

    def on_reply(**call: Any) -> None:
        text = call.get("assistant_response") or ""
        send("reply", call.get("platform"), call.get("session_id"), text=text)

    def on_compaction(**call: Any) -> None:
        # This hook names no platform, so the chat is known by its id from the other hooks.
        if automated & {call.get("session_id"), call.get("old_session_id")}:
            automated.add(call.get("session_id"))
        else:
            send("start", None, call.get("session_id"))

    ctx.register_hook("pre_llm_call", on_message)
    ctx.register_hook("post_llm_call", on_reply)
    ctx.register_hook("post_compaction", on_compaction)
