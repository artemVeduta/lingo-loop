"""The folders that a variable of the environment can move."""

from __future__ import annotations

import os
from pathlib import Path

from lingo_loop.errors import TutorError

# Each variable that moves the folder of an app, with the folder of the app when it is not set.
_APPS = {
    "CODEX_HOME": "~/.codex",
    "CLAUDE_CONFIG_DIR": "~/.claude",
    "HERMES_HOME": "~/.hermes",
    "XDG_DATA_HOME": "~/.local/share",
    "OPENCLAW_HOME": "~",
}
APP_VARIABLES = tuple(_APPS)
# OpenClaw reads the last two as no value.
_NO_VALUE = ("", "undefined", "null")


def named_folder(variable: str, default: str) -> Path:
    """Give the folder that the variable names, else the default, as an absolute path."""
    value = os.environ.get(variable, "").strip()
    folder = Path(default if value in _NO_VALUE else value)
    try:
        return folder.expanduser().absolute()
    except RuntimeError as error:
        raise TutorError(
            f"The variable {variable} names the folder {folder}, but this computer has no user"
            f" {folder.parts[0][1:]}.",
            f"Correct the variable {variable}, then run the command again.",
        ) from error


def app_folder(variable: str) -> Path:
    return named_folder(variable, _APPS[variable])


def moved_app_folders() -> dict[str, str]:
    """Give each variable that moves an app, for a tool server that does not get the variables."""
    folders = {name: (app_folder(name), Path(default)) for name, default in _APPS.items()}
    return {
        name: str(folder)
        for name, (folder, default) in folders.items()
        if folder != default.expanduser().absolute()
    }
