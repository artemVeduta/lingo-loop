"""The files that make the folder of an Orca bot the same teacher, and the bots of Orca."""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.hosts.base import Check, MadeFile
from lingo_loop.hosts.claude_code.setup import (
    EFFORT,
    MODEL,
    agent_file,
    claude_files,
    fill_marks,
    json_text,
    read_object,
)
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import PRECHECK_SECONDS
from lingo_loop.teaching import fixed_copy, teaching_text

TEACHER_BOT = "English Teacher"
AUTOMATION = "lingo-loop opener"
_DEVELOPER_BOT = "lingo-loop"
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


def _orca(commands: HostCommands, *args: str) -> str:
    program = orca_program(commands)
    if program is None:
        raise TutorError("Orca is not on this computer.", "Install Orca, then try again.")
    return commands.run([program, *args])


def bots(commands: HostCommands) -> list[Bot]:
    """Give each bot of this computer that has a folder."""
    raw = _orca(commands, "bot", "list", "--json")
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


def _refusal(why: str, action: str) -> TutorError:
    return TutorError(f"Nothing was changed, because {why}.", action)


def teacher_bot(folder: LearnerFolder, found: list[Bot], name: str | None) -> Bot:
    """Give the bot to install, or say why no bot can be the teacher."""
    stored = read_object(folder.bot).get("id")
    present = next((bot for bot in found if bot.id == stored), None)
    if present and name not in (None, present.name):
        raise _refusal(
            f'the teacher is already the bot "{present.name}"',
            "Run `tutor bot install` with no `--bot`.",
        )
    wanted = present.name if present else name or TEACHER_BOT
    if wanted.casefold() == _DEVELOPER_BOT:
        raise _refusal(
            f'the bot "{wanted}" is the developer bot',
            f'Make a bot "{TEACHER_BOT}" for the lessons, then run `tutor bot install`.',
        )
    same = [bot for bot in found if bot.name == wanted]
    if not same:
        steps = (
            "In the Orca app, select + in the section Bots, then New bot.",
            f"Give it the name {wanted} and select the agent Claude Code.",
            "Select Create, then run `tutor bot install` again.",
            "When an agent in Orca makes the bot for you, accept its card first.",
        )
        raise TutorError(
            f'There is no bot with the name "{wanted}" on this computer. Nothing was changed.',
            "\n".join(steps),
        )
    if len(same) > 1:
        raise _refusal(
            f'two bots have the name "{wanted}"',
            "Give one of them another name in the Orca app, then run `tutor bot install` again.",
        )
    if same[0].agent != "claude":
        raise _refusal(
            f'the bot "{wanted}" does not run on Claude Code',
            "Select the agent Claude Code in its settings, then run `tutor bot install` again.",
        )
    return same[0]


def _wanted(folder: LearnerFolder, program: Path, bot: Bot) -> dict[str, str]:
    """Give each flag of the automation with its correct value."""
    check = [str(program), "nudge", "check", "--folder", str(folder.root)]
    return {
        "--name": AUTOMATION,
        "--bot": bot.name,
        "--runs-in": "chat",
        "--results-to": "owner" if bot.telegram else "chat",
        "--trigger": "0 * * * *",
        "--precheck": shlex.join(check),
        "--precheck-timeout": str(PRECHECK_SECONDS),
        "--prompt": fixed_copy("opener_prompt"),
    }


def _present(commands: HostCommands, bot: Bot) -> tuple[str, dict[str, object]] | None:
    """Give the id and the values of the automation of this bot."""
    raw = _orca(commands, "automations", "list", "--json")
    try:
        listed = cast("list[dict[str, object]]", json.loads(raw)["result"]["automations"])
        for entry in listed:
            link = cast("dict[str, object]", entry.get("bot") or {})
            if entry.get("name") != AUTOMATION or link.get("botId") != bot.id:
                continue
            precheck = cast("dict[str, object]", entry.get("precheck") or {})
            return str(entry["id"]), {
                "--name": AUTOMATION,
                "--bot": bot.name,
                "--runs-in": link.get("runsIn"),
                "--results-to": link.get("resultsTo"),
                "--trigger": entry.get("rrule"),
                "--precheck": precheck.get("command"),
                "--precheck-timeout": str(precheck.get("timeoutSeconds")),
                "--prompt": entry.get("prompt"),
            }
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise TutorError(
            "I cannot read the list of automations of Orca.",
            "Update Orca and lingo-loop, then try again.",
        ) from error
    return None


def _different(wanted: dict[str, str], present: dict[str, object]) -> dict[str, str]:
    return {flag: value for flag, value in wanted.items() if present.get(flag) != value}


def automation_faults(
    folder: LearnerFolder, program: Path, commands: HostCommands, bot: Bot
) -> list[str]:
    """Give the name of each value that is different, which is each name with no automation."""
    found = _present(commands, bot)
    different = _different(_wanted(folder, program, bot), found[1] if found else {})
    return [flag.removeprefix("--") for flag in different]


def _set_automation(
    folder: LearnerFolder, program: Path, commands: HostCommands, bot: Bot
) -> None:
    """Make the automation, or correct only its different values."""
    wanted = _wanted(folder, program, bot)
    found = _present(commands, bot)
    if found is None:
        verb, values = ["create"], wanted
    else:
        verb, values = ["edit", found[0]], _different(wanted, found[1])
    if values:
        flags = [word for pair in values.items() for word in pair]
        _orca(commands, "automations", *verb, *flags, "--json")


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

    def _required_bot(self, folder: LearnerFolder, commands: HostCommands) -> Bot:
        bot = self._find_bot(folder, commands)
        if bot is None:
            raise TutorError("The bot of the teacher is not in Orca.", "Run `tutor bot install`.")
        return bot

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
        bot = self._required_bot(folder, commands)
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
        """Set the model and the automation, and give the steps that Orca did not do."""
        bot = self._required_bot(folder, commands)
        steps: list[str] = []
        try:
            _orca(commands, "bot", "set", "--bot", bot.name, "--model", MODEL, "--effort", EFFORT)
        except TutorError:
            steps.append(
                "Orca did not set the model. In the settings of the bot, "
                f"select the model {MODEL} and the effort {EFFORT}."
            )
        try:
            _set_automation(folder, program, commands, bot)
        except TutorError as error:
            raise TutorError(
                "The bot cannot write first yet, because Orca did not set up its automation.",
                "Run `tutor bot install` again.",
            ) from error
        return steps

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return ["Start a new chat with your bot in Orca."]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        return []
