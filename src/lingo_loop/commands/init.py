"""The command that makes the learner folder and the files of each host."""

from __future__ import annotations

import shlex
from dataclasses import replace
from pathlib import Path

import click

from lingo_loop.commands.plan import (
    STOPPED,
    WHY_KEPT,
    approves,
    blocked_lines,
    check_can_ask,
    hidden_lines,
    memory_notice,
    moved_lines,
    plan_lines,
    set_up,
    writes,
)
from lingo_loop.errors import RUN_BOT_INSTALL, TutorError
from lingo_loop.host_commands import HostCommands, RealHostCommands
from lingo_loop.hosts.orca.setup import OrcaSetup
from lingo_loop.hosts.setup import HOSTS, HostSetup
from lingo_loop.installation import (
    NOT_FOUND,
    Applied,
    HostPlan,
    Plan,
    make_plan,
    tutor_program,
)
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import open_memory
from lingo_loop.old_history import find_old_history
from lingo_loop.old_skills import OldFiles, Removed, find_old_files, remove_old_files
from lingo_loop.terminal.menu import MenuItem, choose
from lingo_loop.terminal.output import Result, prints_result, says_when_slow

_NO_HOST = Result(
    False,
    "I found no supported app on this computer.",
    action="Install Claude Code, Codex, Hermes or OpenClaw, then run `tutor init` again.",
)
_SEE_WHY = "Run `tutor doctor` to see why."
_BOT_NOT_CHANGED = Result(False, f"{OrcaSetup.label} was not changed.", action=_SEE_WHY)
_BOT_LINE = f"{_BOT_NOT_CHANGED.summary} {_SEE_WHY}"
_NOT_SET_UP = Result(
    False, "Nothing was changed, because the bot is not set up.", action=RUN_BOT_INSTALL
)


def _blocked_action(plan: Plan) -> str | None:
    actions = dict.fromkeys(host.blocked.action for host in plan.hosts if host.blocked)
    return "\n".join(actions) or None


def _old_lines(old: OldFiles, done: Removed) -> list[str]:
    """Name each old file that went, stayed or could not go."""
    lines: list[str] = []
    if done.removed:
        lines.append("I removed these old files of lingo-loop 0.1:")
        lines += [f"  {path}" for path in done.removed]
    lines += [
        f"I left this old file, {WHY_KEPT}: {path}. Delete it if you do not need it."
        for path in dict.fromkeys([*old.kept, *done.kept])
    ]
    lines += hidden_lines(old)
    return lines + [
        f"I could not remove this old file: {path} ({error}). Delete it yourself."
        for path, error in done.failed
    ]


def _absent(label: str) -> TutorError:
    return TutorError(
        f"{label} is not found on this computer.",
        f"Install {label}, then run `tutor init` again.",
    )


def _block_if_absent(host: HostPlan) -> HostPlan:
    """Block a named app that is absent, but not the bot, which has its own line."""
    if host.state != NOT_FOUND or host.host == OrcaSetup.name:
        return host
    return replace(host, blocked=_absent(host.label))


def _menu_state(host: HostPlan, folder: LearnerFolder, commands: HostCommands) -> str:
    """Give the state of a host for the menu, with the reason for a bot that cannot be used."""
    if host.state == NOT_FOUND and host.host == OrcaSetup.name:
        return f"cannot be used: {OrcaSetup().fault(folder, commands)}"
    return host.state


def _no_app(hosts: list[HostSetup], named: bool) -> Result:
    """Give the result when no host is there, with a line for each named one."""
    bot = any(host.name == OrcaSetup.name for host in hosts)
    absent = [_absent(host.label) for host in hosts if host.name != OrcaSetup.name]
    if not named or not absent:
        # An installed bot is included also when Orca does not answer.
        return _BOT_NOT_CHANGED if bot else _NO_HOST
    first, *others = [error.summary for error in absent] + ([_BOT_LINE] if bot else [])
    return Result(False, first, others, "\n".join(error.action for error in absent))


def _unwritten(label: str, error: OSError) -> TutorError:
    return TutorError(
        f"{label} is not set up, because a file could not be written: {error}.",
        "Examine the disk space and the permissions, then run `tutor init` again.",
    )


def _prepare(plan: Plan, commands: HostCommands) -> Plan:
    """Let each host with files make what must be there, and block a host that cannot."""
    hosts: list[HostPlan] = []
    for host in plan.hosts:
        if host.files:
            try:
                HOSTS[host.host].prepare(plan.folder, commands)
            except (OSError, TutorError) as error:
                blocked = _unwritten(host.label, error) if isinstance(error, OSError) else error
                host = replace(host, files=[], configs=[], blocked=blocked)
        hosts.append(host)
    return replace(plan, hosts=hosts)


def _nothing_to_set_up(plan: Plan) -> Result:
    first, *others = blocked_lines(plan)
    return Result(False, first, others, _blocked_action(plan))


def _finish(plan: Plan, commands: HostCommands, program: Path) -> tuple[list[str], list[str]]:
    """Let each set up host change what is no file, and give the open steps and the failures."""
    steps: list[str] = []
    failures: list[str] = []
    for host in plan.hosts:
        if host.files:
            try:
                steps += HOSTS[host.host].finish(plan.folder, program, commands)
            except TutorError as error:
                failures.append(f"{error.summary} {error.action}")
    return steps, failures


def _done_lines(plan: Plan, applied: Applied, unchanged: str) -> tuple[str, list[str]]:
    """Give the summary, which is `unchanged` for no new file, and the lines of the set up hosts."""
    hosts = [HOSTS[host.host] for host in plan.hosts if host.files]
    if not applied.changed:
        return unchanged, [host.next_steps(plan.folder)[-1] for host in hosts]
    lines: list[str] = []
    for host in hosts:
        lines += [*host.next_steps(plan.folder), "Then write anything, for example: hi"]
    lines += moved_lines(applied)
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
    providers = tuple(dict.fromkeys(providers))
    folder = current_folder()
    if not all(HOSTS[name].included(folder) for name in providers):
        return _NOT_SET_UP
    hosts = [HOSTS[name] for name in providers or HOSTS if HOSTS[name].included(folder)]
    if not any(host.find(folder, commands) for host in hosts):
        return _no_app(hosts, bool(providers))
    asks = not (providers and yes)
    if asks:
        named = " ".join(f"--provider {name}" for name in providers or ("claude_code",))
        check_can_ask(f"tutor init {named} --yes")
    program = tutor_program()
    with says_when_slow("I am looking at your computer."):
        plan = make_plan(folder, hosts, commands, program)
    if providers:
        plan = replace(plan, hosts=[_block_if_absent(host) for host in plan.hosts])
    # An absent bot does not make the result a failure, and the menu drops it from the plan.
    lost = [
        _BOT_LINE for host in plan.hosts if host.host == OrcaSetup.name and host.state == NOT_FOUND
    ]
    if not providers:
        keys = choose(
            [
                MenuItem(
                    host.host,
                    host.label,
                    _menu_state(host, folder, commands),
                    host.state != NOT_FOUND,
                    host.state != NOT_FOUND,
                )
                for host in plan.hosts
            ]
        )
        if keys is None:
            return STOPPED
        plan = replace(plan, hosts=[host for host in plan.hosts if host.host in keys])
    if not any(host.files for host in plan.hosts):
        return _nothing_to_set_up(plan)
    old = find_old_files()
    plan = replace(plan, old=old)
    new_memory = not folder.memory.exists()
    notice = memory_notice(folder) if new_memory else []
    if not yes and writes(plan, new_memory):
        if not approves([*plan_lines(plan, new_memory), *notice]):
            return STOPPED
        notice = []
    with says_when_slow("I am setting up your teacher."):
        plan = _prepare(plan, commands)
        if not any(host.files for host in plan.hosts):
            return _nothing_to_set_up(plan)
        applied = set_up(plan)
        steps, failures = _finish(plan, commands, program)
        moves = _move_lines(folder)
        # The old files go last, so that a fault before this removes nothing.
        removed = remove_old_files(old.remove)
    applied = replace(applied, changed=applied.changed or bool(removed.removed))
    blocked = blocked_lines(plan)
    unchanged = "Everything is up to date."
    if lost or blocked:
        unchanged = "Your other apps are up to date."
    elif failures or removed.failed:
        unchanged = "Each file is up to date."
    summary, lines = _done_lines(plan, applied, unchanged)
    lines += [*_old_lines(old, removed), *steps, *failures, *lost, *moves]
    return Result(not blocked, summary, [*lines, *blocked, *notice], _blocked_action(plan))
