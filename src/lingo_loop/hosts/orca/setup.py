"""The files that make the folder of an Orca bot the same teacher, and the bots of Orca."""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple, cast

from lingo_loop.errors import RUN_BOT_INSTALL, TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.hosts.base import (
    Check,
    MadeFile,
    fill_marks,
    json_text,
    program_checks,
    read_object,
)
from lingo_loop.hosts.claude_code.setup import (
    EFFORT,
    MODEL,
    agent_file,
    claude_files,
    plugin_checks,
    started_programs,
)
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import PRECHECK_SECONDS
from lingo_loop.teaching import fixed_copy, teaching_text

TEACHER_BOT = "English Teacher"
AUTOMATION = "lingo-loop opener"
_DEVELOPER_BOT = "lingo-loop"
_AGENT_BODY = "Your rules are the complete text of `SOUL.md`, so follow them.\n"
_TURNED_OFF = "The automation of the bot is turned off."
_TURN_ON = "Turn it on in Orca."
_SETTINGS = ".claude/settings.local.json"
_SERVER = ".mcp.json"
_SKIPPED = ("skipped_precheck", "skipped_missed")
_QUEUED = "earlierRunQueued"
_NO_FAILURE = ("completed", "pending", "dispatching", "dispatched")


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


def _is_shared(found: list[Bot], name: str) -> bool:
    """Tell if two bots have this name, because a command of Orca names a bot only by its name."""
    return sum(bot.name.casefold() == name.casefold() for bot in found) > 1


def teacher_bot(folder: LearnerFolder, found: list[Bot], name: str | None) -> Bot:
    """Give the bot to install, or say why no bot can be the teacher."""
    stored = read_object(folder.bot).get("id")
    present = next((bot for bot in found if bot.id == stored), None)
    if present and name and name.casefold() != present.name.casefold():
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
    same = [bot for bot in found if bot.name.casefold() == wanted.casefold()]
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
    if _is_shared(found, wanted):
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


class _Automation(NamedTuple):
    id: str
    enabled: bool
    values: dict[str, object]


def _present(commands: HostCommands, bot: Bot) -> _Automation | None:
    """Give the automation of this bot."""
    raw = _orca(commands, "automations", "list", "--json")
    try:
        listed = cast("list[dict[str, object]]", json.loads(raw)["result"]["automations"])
        for entry in listed:
            link = cast("dict[str, object]", entry.get("bot") or {})
            if entry.get("name") != AUTOMATION or link.get("botId") != bot.id:
                continue
            precheck = cast("dict[str, object]", entry.get("precheck") or {})
            values = {
                "--name": AUTOMATION,
                "--bot": bot.name,
                "--runs-in": link.get("runsIn"),
                "--results-to": link.get("resultsTo"),
                "--trigger": entry.get("rrule"),
                "--precheck": precheck.get("command"),
                "--precheck-timeout": str(precheck.get("timeoutSeconds")),
                "--prompt": entry.get("prompt"),
            }
            return _Automation(str(entry["id"]), entry.get("enabled") is not False, values)
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise TutorError(
            "I cannot read the list of automations of Orca.",
            "Update Orca and lingo-loop, then try again.",
        ) from error
    return None


def _different(wanted: dict[str, str], present: dict[str, object]) -> dict[str, str]:
    return {flag: value for flag, value in wanted.items() if present.get(flag) != value}


def _set_automation(folder: LearnerFolder, program: Path, commands: HostCommands, bot: Bot) -> bool:
    """Make the automation or correct only its different values, and tell if it is turned on."""
    wanted = _wanted(folder, program, bot)
    found = _present(commands, bot)
    if found is None:
        verb, values = ["create"], wanted
    else:
        verb, values = ["edit", found.id], _different(wanted, found.values)
    if values:
        flags = [word for pair in values.items() for word in pair]
        _orca(commands, "automations", *verb, *flags, "--json")
    return found is None or found.enabled


def _is_skipped(run: dict[str, object]) -> bool:
    """Tell if Orca did not start the run, and the person has nothing to correct."""
    return run["status"] in _SKIPPED or run.get("errorCode") == _QUEUED


def _run_check(commands: HostCommands, automation: str) -> Check:
    """Tell if the newest run that was not skipped failed."""
    args = ("automations", "runs", "--id", automation, "--limit", "100", "--json")
    raw = _orca(commands, *args)
    try:
        runs = cast("list[dict[str, object]]", json.loads(raw)["result"]["runs"])
        last = next((run for run in runs if not _is_skipped(run)), None)
        if last is None or last["status"] in _NO_FAILURE:
            return Check("The newest opener run of the bot has no failure.", True)
        reason = last.get("error") or last["status"]
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        raise TutorError(
            "I cannot read the list of runs of Orca.",
            "Update Orca and lingo-loop, then try again.",
        ) from error
    subject = f"The last opener run of the bot failed: {reason}."
    return Check(subject, False, "Open the automation in the Orca app and correct the cause.")


def _automation_checks(
    folder: LearnerFolder, program: Path, commands: HostCommands, bot: Bot, program_is_there: bool
) -> list[Check]:
    found = _present(commands, bot)
    if found is None:
        subject = "The bot has no automation, so it cannot write first."
        return [Check(subject, False, RUN_BOT_INSTALL)]
    different = _different(_wanted(folder, program, bot), found.values)
    faults = {flag.removeprefix("--"): found.values.get(flag) for flag in different}
    if not program_is_there:
        faults.pop("precheck", None)  # A program that moved has its own line.
    checks: list[Check] = []
    if faults:
        named = ", ".join(f"{name} is {value}" for name, value in faults.items())
        subject = f"The automation of the bot is not as I made it: {named}."
        checks.append(Check(subject, False, RUN_BOT_INSTALL))
    elif program_is_there:
        checks.append(Check("The automation of the bot is correct.", True))
    if not found.enabled:
        checks.append(Check(_TURNED_OFF, False, _TURN_ON))
    return [*checks, _run_check(commands, found.id)]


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
        found = bots(commands)
        bot = next((bot for bot in found if bot.id == stored), None)
        if bot and _is_shared(found, bot.name):
            raise TutorError(
                f'Two bots in Orca have the name "{bot.name}".',
                "Give one of them another name in the Orca app, then run `tutor doctor` again.",
            )
        return bot

    def _required_bot(self, folder: LearnerFolder, commands: HostCommands) -> Bot:
        bot = self._find_bot(folder, commands)
        if bot is None:
            raise TutorError("The bot of the teacher is not in Orca.", RUN_BOT_INSTALL)
        return bot

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        return self.fault(folder, commands) is None

    def fault(self, folder: LearnerFolder, commands: HostCommands) -> str | None:
        """Say why the bot cannot be used, or nothing for a good bot."""
        try:
            self._required_bot(folder, commands)
        except TutorError as error:
            return error.summary
        return None

    def included(self, folder: LearnerFolder) -> bool:
        return folder.bot.exists()

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        bot = self._required_bot(folder, commands)
        settings, server = claude_files(bot.folder, folder, program, commands, self.name)
        texts = {
            bot.folder / "SOUL.md": fill_marks(teaching_text(), folder, "Orca"),
            bot.folder / ".claude/agents/teacher.md": agent_file(_AGENT_BODY),
            bot.folder / _SETTINGS: json_text(settings),
            bot.folder / _SERVER: json_text(server),
            folder.bot: json_text({"id": bot.id}),
        }
        return [MadeFile(path, text) for path, text in texts.items()]

    def configs(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[HostConfig]:
        return []

    def prepare(self, folder: LearnerFolder, commands: HostCommands) -> None:
        return None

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
            if not _set_automation(folder, program, commands, bot):
                steps.append(f"{_TURNED_OFF} {_TURN_ON}")
        except TutorError as error:
            raise TutorError(
                "The bot cannot write first yet, because Orca did not set up its automation.",
                "Run `tutor bot install` again.",
            ) from error
        return steps

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return ["Start a new chat with your bot in Orca."]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        """Check the bot, its program and plugins, its automation and the last opener run."""
        bot = self._required_bot(folder, commands)
        settings = bot.folder / _SETTINGS
        server = bot.folder / _SERVER
        started = program_checks(started_programs(settings, server), (settings, server))
        there = all(check.ok for check in started)
        return [
            Check(f"The bot {bot.name} is in Orca.", True),
            *started,
            *plugin_checks(settings, commands),
            *_automation_checks(folder, program, commands, bot, there),
        ]
