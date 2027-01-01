"""The command that makes an Orca bot the teacher."""

from __future__ import annotations

import click

from lingo_loop.commands.plan import (
    STOPPED,
    approves,
    check_can_ask,
    memory_notice,
    moved_lines,
    plan_lines,
    set_up,
    writes,
)
from lingo_loop.errors import TutorError
from lingo_loop.host_commands import RealHostCommands
from lingo_loop.hosts.orca.setup import OrcaSetup, bots, orca_program, teacher_bot
from lingo_loop.installation import Applied, Plan, make_plan, tutor_program
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import OpenerTimes, open_memory
from lingo_loop.teaching import fixed_copy
from lingo_loop.terminal.output import Result, prints_result, says_when_slow

_NO_ORCA = Result(
    False,
    "Orca is not on this computer. Nothing was changed. "
    "Your lessons in the other apps work without it.",
)

_NO_TELEGRAM = (
    "Want it in Telegram too? Connect Telegram in the bot settings, turn topics off, "
    "and run this command again."
)
_TELEGRAM_LINES = [
    "Send /clear in the Telegram chat too, because an old chat keeps the old rules.",
    fixed_copy("telegram_notice"),
]


def _written_lines(plan: Plan, applied: Applied) -> list[str]:
    paths = [plan.folder.memory] if applied.prepared.state == "made" else []
    paths += [file.path for host in plan.hosts for file in host.files if file.write]
    if not paths:
        return ["Each file was up to date."]
    return ["I wrote these files:", *(f"  {path}" for path in paths), *moved_lines(applied)]


def _person_lines(times: OpenerTimes, orca_steps: list[str], telegram: bool) -> list[str]:
    """Give the line of the time and then what only the person can do."""
    steps = [
        'Share the bot with nobody: leave "Who can ask" in its settings empty.',
        'Turn off "Look around" and "Memory upkeep" in its settings.',
        *orca_steps,
    ]
    return [
        f"Time zone: {times.time_zone}. The bot writes first around {times.hour}. "
        "If this is wrong, tell your teacher your city or a better hour.",
        *(f"{number}. {step}" for number, step in enumerate(steps, 1)),
        "Last step: start a new chat with your bot in Orca and write 'hi'. "
        "After that it can write to you first.",
        "Do this in the Home Chat of the bot: send /clear there first, which starts a new one.",
        *(_TELEGRAM_LINES if telegram else [_NO_TELEGRAM]),
    ]


@click.group()
def command() -> None:
    """Set up your teacher in an Orca bot."""


@command.command()
@click.option("--bot", "name", help="The name of the bot, when it is not English Teacher.")
@click.option("--yes", is_flag=True, help="Do not ask before the changes.")
@prints_result(None)
def install(name: str | None, yes: bool) -> Result:
    """Make a bot of Orca the teacher, which can write to you first."""
    commands = RealHostCommands()
    if orca_program(commands) is None:
        return _NO_ORCA
    if not yes:
        check_can_ask("tutor bot install --yes")
    folder, program = current_folder(), tutor_program()
    with says_when_slow("I am looking at your computer."):
        bot = teacher_bot(folder, bots(commands), name)
        host = OrcaSetup(bot)
        plan = make_plan(folder, [host], commands, program, take_over=True)
    if blocked := plan.hosts[0].blocked:
        raise blocked
    new_memory = not folder.memory.exists()
    notice = memory_notice(folder) if new_memory else []
    if not yes and writes(plan, new_memory):
        title = f"I will set up the bot {bot.name}."
        if not approves([title, *plan_lines(plan, new_memory), *notice]):
            return STOPPED
        notice = []
    with says_when_slow("I am setting up your teacher."):
        applied = set_up(plan)
        with open_memory(folder) as memory:
            times = memory.opener_times()
        try:
            orca_steps = host.finish(folder, program, commands)
        except TutorError as error:
            written = [*_written_lines(plan, applied), *notice]
            return Result(False, error.summary, written, error.action)
    lines = [*_written_lines(plan, applied), *_person_lines(times, orca_steps, bot.telegram)]
    return Result(True, f"I set up the bot {bot.name}.", [*lines, *notice])
