"""The command that makes the learner folder and the files of each host."""

from __future__ import annotations

import shlex
import sys
from dataclasses import replace

import click

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import RealHostCommands
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import (
    NOT_FOUND,
    Applied,
    Plan,
    apply,
    computer_time_zone,
    make_plan,
    tutor_program,
)
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import open_memory, system_clock
from lingo_loop.message_sources import find_messages
from lingo_loop.old_history import find_old_history
from lingo_loop.teaching import fixed_copy
from lingo_loop.terminal.menu import MenuItem, choose, confirm
from lingo_loop.terminal.output import Result, prints_result, says_when_slow

PRIVACY_PAGE = "https://github.com/artemVeduta/lingo-loop/blob/main/docs/privacy.md"
_NO_HOST = Result(
    False,
    "I found no supported app on this computer.",
    action="Install Claude Code, Codex, Hermes or OpenClaw, then run `tutor init` again.",
)
_STOPPED = Result(False, "Nothing was changed.")
_MOVE_FILE = "Move that file to another place, then run `tutor init` again."


def _has_terminal() -> bool:
    return sys.stdin.isatty()


def _blocked_lines(plan: Plan) -> list[str]:
    return [
        f"{host.label} is not set up, because the file {host.blocked} is not from lingo-loop."
        for host in plan.hosts
        if host.blocked
    ]


def _plan_lines(plan: Plan, new_memory: bool) -> list[str]:
    lines = ["I will write these files:"]
    if new_memory:
        lines.append(f"  {plan.folder.memory}")
    lines += [f"  {file.path}" for host in plan.hosts for file in host.files if file.write]
    return lines + _blocked_lines(plan)


def _done_lines(plan: Plan, applied: Applied) -> tuple[str, list[str]]:
    """Give the summary and the lines of the hosts that are set up."""
    hosts = [HOSTS[host.host] for host in plan.hosts if host.files]
    if not applied.changed:
        return "Everything is up to date.", [host.next_steps(plan.folder)[-1] for host in hosts]
    lines: list[str] = []
    for host in hosts:
        lines += [*host.next_steps(plan.folder), "Then write anything, for example: hi"]
    lines += [
        f"You changed the file {path}. I made it again, and your text is in {path}.old."
        for path in applied.moved_aside
    ]
    return "Your teacher is ready. Start a lesson:", lines


def _move_lines(folder: LearnerFolder) -> list[str]:
    """Name the move when there is an old history that the memory does not have."""
    old = find_old_history()
    if old is None:
        return []
    with open_memory(folder) as memory:
        if memory.health().moved:
            return []
    return [f"I found your old history. To copy it, run `tutor move {shlex.quote(str(old))}`."]


@click.command()
@click.option(
    "--provider",
    "providers",
    multiple=True,
    type=click.Choice(list(HOSTS)),
    help="An app to set up. With --yes there is no menu, for scripts and screen readers.",
)
@click.option("--yes", is_flag=True, help="Do not ask before the changes.")
@prints_result(None)
def command(providers: tuple[str, ...], yes: bool) -> Result:
    """Set up your teacher, and with --provider and --yes ask nothing, for scripts and screen readers."""
    commands = RealHostCommands()
    folder = current_folder()
    hosts = [HOSTS[name] for name in providers or HOSTS if HOSTS[name].included(folder)]
    if not any(host.find(folder, commands) for host in hosts):
        return _NO_HOST
    asks = not (providers and yes)
    # A menu and a question cannot be in one JSON object.
    if asks and (not _has_terminal() or click.get_current_context().params["as_json"]):
        raise TutorError(
            "Nothing was changed, because this command cannot ask you here.",
            "Run `tutor init --provider claude_code --yes`.",
        )
    with says_when_slow("I am looking at your computer."):
        plan = make_plan(folder, hosts, commands, tutor_program())
    if not providers:
        keys = choose(
            [
                MenuItem(h.host, h.label, h.state, h.state != NOT_FOUND, h.state != NOT_FOUND)
                for h in plan.hosts
            ]
        )
        if keys is None:
            return _STOPPED
        plan = replace(plan, hosts=[host for host in plan.hosts if host.host in keys])
    blocked = _blocked_lines(plan)
    if not any(host.files for host in plan.hosts):
        return Result(False, blocked[0], blocked[1:], _MOVE_FILE)
    new_memory = not folder.memory.exists()
    notice = (
        [fixed_copy("init_notice", folder=folder.shown), f"Privacy: {PRIVACY_PAGE}"]
        if new_memory
        else []
    )
    if not yes and (new_memory or any(f.write for host in plan.hosts for f in host.files)):
        for line in (*_plan_lines(plan, new_memory), *notice):
            click.echo(line)
        notice = []
        if not confirm("Do you want to apply this plan?"):
            return _STOPPED
    with says_when_slow("I am setting up your teacher."):
        applied = apply(plan, system_clock, computer_time_zone())
        with open_memory(folder) as memory:
            memory.store_counts(find_messages(folder))
    summary, lines = _done_lines(plan, applied)
    lines += _move_lines(folder)
    action = _MOVE_FILE if blocked else None
    return Result(not blocked, summary, [*lines, *blocked, *notice], action)
