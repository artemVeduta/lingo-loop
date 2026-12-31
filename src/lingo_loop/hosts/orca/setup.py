"""The files that make the folder of an Orca bot the same teacher, and the bots of Orca."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.hosts.base import Check, MadeFile
from lingo_loop.hosts.claude_code.setup import (
    agent_file,
    claude_files,
    fill_marks,
    json_text,
    read_object,
)
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.teaching import teaching_text

_AGENT_BODY = "Your rules are the complete text of `SOUL.md`, so follow them.\n"


@dataclass(frozen=True)
class Bot:
    """One bot of Orca on this computer."""

    id: str
    name: str
    agent: str
    folder: Path
    telegram: bool


def orca_program(commands: HostCommands) -> str | None:
    """Give the program of Orca, where `orca-ide` is first because `orca` can be a screen reader."""
    return next((name for name in ("orca-ide", "orca") if commands.which(name)), None)


def _folders() -> dict[object, Path]:
    """Give the folder of each bot by its id, because `orca bot list` gives no folder."""
    files = sorted((Path.home() / ".orca" / "bots").glob("*/bot.json"))
    return {read_object(file).get("id"): file.parent for file in files}


def bots(commands: HostCommands) -> list[Bot]:
    """Give each bot of this computer that has a folder."""
    program = orca_program(commands)
    if program is None:
        raise TutorError("Orca is not on this computer.", "Install Orca, then try again.")
    raw = commands.run([program, "bot", "list", "--json"])
    folders = _folders()
    try:
        listed = cast("list[dict[str, object]]", json.loads(raw)["result"]["bots"])
        return [
            Bot(
                str(entry["id"]),
                str(entry["name"]),
                str(entry["agent"]),
                folders[entry["id"]],
                any(link.startswith("Telegram") for link in cast("list[str]", entry["linked"])),
            )
            for entry in listed
            if entry["id"] in folders
        ]
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise TutorError(
            "I cannot read the list of bots of Orca.",
            "Update Orca and lingo-loop, then try again.",
        ) from error


class OrcaSetup:
    """The bot of Orca, which runs Claude Code in its own folder."""

    name = "orca"
    label = "Your Orca bot"

    def __init__(self, bot: Bot | None = None) -> None:
        """Take the bot of an install, or none to use the bot whose id the learner folder keeps."""
        self._bot = bot

    def _find_bot(self, folder: LearnerFolder, commands: HostCommands) -> Bot | None:
        if self._bot:
            return self._bot
        stored = read_object(folder.bot).get("id")
        if stored is None:
            return None
        return next((bot for bot in bots(commands) if bot.id == stored), None)

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        if orca_program(commands) is None:
            return False
        try:
            return self._find_bot(folder, commands) is not None
        except TutorError:
            return False

    def included(self, folder: LearnerFolder) -> bool:
        return folder.bot.exists()

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        bot = self._find_bot(folder, commands)
        if bot is None:
            raise TutorError("The bot of the teacher is not in Orca.", "Run `tutor bot install`.")
        settings, server = claude_files(bot.folder, folder, program, commands, self.name)
        texts = {
            bot.folder / "SOUL.md": fill_marks(teaching_text(), folder, "Orca"),
            bot.folder / ".claude/agents/teacher.md": agent_file(_AGENT_BODY),
            bot.folder / ".claude/settings.local.json": json_text(settings),
            bot.folder / ".mcp.json": json_text(server),
            folder.bot: json_text({"id": bot.id}),
        }
        return [MadeFile(path, text) for path, text in texts.items()]

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        return []

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return ["Start a new chat with your bot in Orca."]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        return []
