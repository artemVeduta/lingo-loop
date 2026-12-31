"""The reader of the hook input of Hermes, and the settings of our profile."""

from __future__ import annotations

import os
from functools import partial
from pathlib import Path

from lingo_loop.hosts import plugin_events

read_event = partial(plugin_events.read_event, "hermes")


def hermes_home() -> Path:
    """Give the home of Hermes, also when `HERMES_HOME` names one of its profiles."""
    home = Path(os.environ.get("HERMES_HOME") or "~/.hermes").expanduser()
    return home.parent.parent if home.parent.name == "profiles" else home


def profile_folder() -> Path:
    """Give the folder of our profile."""
    return hermes_home() / "profiles" / plugin_events.PROFILE


def ai_provider() -> str | None:
    """Give the provider of our profile, or nothing when it cannot name the company."""
    # The hook loads this module and must not load the YAML package.
    from ruamel.yaml import YAML, YAMLError

    try:
        config: object = YAML(typ="safe", pure=True).load(  # pyright: ignore[reportUnknownMemberType]
            profile_folder() / "config.yaml"
        )
    except (OSError, ValueError, YAMLError):
        return None
    return plugin_events.company_of(
        plugin_events.setting(config, "model", "provider"),
        plugin_events.setting(config, "model", "base_url"),
    )
