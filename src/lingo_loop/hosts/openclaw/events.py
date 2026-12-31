"""The reader of the hook input of OpenClaw, and the settings of our profile."""

from __future__ import annotations

import json
import os
from functools import partial
from pathlib import Path

from lingo_loop.hosts import plugin_events

read_event = partial(plugin_events.read_event, "openclaw")


def openclaw_home() -> Path:
    """Give the folder that OpenClaw uses as the home folder."""
    named = os.environ.get("OPENCLAW_HOME", "").strip()
    if named in ("", "undefined", "null"):
        return Path.home()
    return Path(named).expanduser().absolute()


def profile_folder() -> Path:
    """Give the folder of our profile."""
    return openclaw_home() / f".openclaw-{plugin_events.PROFILE}"


def config_path() -> Path:
    """Give the config file of our profile."""
    return profile_folder() / "openclaw.json"


def read_config() -> object:
    """Give the config of our profile, or nothing when it cannot be read."""
    try:
        return json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ai_provider() -> str | None:
    """Give the provider of our profile, or nothing when it cannot name the company."""
    config = read_config()
    model = plugin_events.setting(config, "agents", "defaults", "model")
    primary = model if isinstance(model, str) else plugin_events.setting(model, "primary")
    if not isinstance(primary, str) or "/" not in primary:
        return None
    provider = primary.split("/", 1)[0]
    address = plugin_events.setting(config, "models", "providers", provider, "baseUrl")
    return plugin_events.company_of(provider, address)
