"""The list of checks of `tutor doctor`, which changes nothing."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from lingo_loop.errors import RUN_INIT, TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import differences
from lingo_loop.hosts.setup import HOSTS, Check, HostSetup
from lingo_loop.installation import HostPlan, is_installed, make_plan
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import MemoryDamaged, needed_version, open_memory

_TROUBLESHOOTING_PAGE = (
    "https://github.com/artemVeduta/lingo-loop/blob/main/docs/troubleshooting.md"
)


def _guarded(checks: Callable[[], list[Check]]) -> list[Check]:
    """Give a fault of the checks as one line, so that the other checks still run."""
    try:
        return checks()
    except TutorError as error:
        return [Check(error.summary, False, error.action)]
    except OSError as error:
        action = "Examine the permissions, then run `tutor doctor` again."
        return [Check(f"A file cannot be read: {error}.", False, action)]


def _folder(folder: LearnerFolder) -> list[Check]:
    mode = folder.root.stat().st_mode & 0o777
    if mode != 0o700:
        subject = f"The learner folder {folder.root} has mode {mode:04o} and not 0700."
        return [Check(subject, False, RUN_INIT)]
    return [Check(f"The learner folder {folder.root} is private.", True)]


def _memory(folder: LearnerFolder) -> list[Check]:
    try:
        with open_memory(folder) as memory:
            health = memory.health()
    except MemoryDamaged:
        copies = sorted(folder.backups.glob("memory-v*"))
        action = (
            f'Follow "The memory is damaged" in {_TROUBLESHOOTING_PAGE} to restore the copy'
            f" {copies[-1]} as the file {folder.memory}."
            if copies
            else f"Ask for help with the file {folder.memory}."
        )
        return [Check(f"The memory {folder.memory} is damaged.", False, action)]
    subject = (
        f"The memory is good: version {needed_version()}, "
        f"messages of an unknown form: {health.unknown_form}."
    )
    checks = [Check(subject, True)]
    if health.cleanup_open:
        rest = f"A text that you removed can still be in the file {folder.memory}."
        checks.append(Check(rest, False, "Answer the teacher one time in your next lesson."))
    return checks


def _made_files(plan: HostPlan, explained: set[Path]) -> list[Check]:
    if plan.blocked:
        return [Check(plan.blocked.summary, False, plan.blocked.action)]
    checks: list[Check] = []
    for file in plan.files:
        if not file.write:
            checks.append(Check(f"The file {file.path} is as I made it.", True))
        elif file.path not in explained:
            fault = "is not as I made it" if file.path.exists() else "is not there"
            checks.append(Check(f"The file {file.path} {fault}.", False, RUN_INIT))
    checks += [
        Check(f"The key {key} in {config.path} is not as I set it.", False, RUN_INIT)
        for config in plan.configs
        for key in differences(config)
    ]
    return checks


def _host(
    host: HostSetup, folder: LearnerFolder, commands: HostCommands, program: Path
) -> list[Check]:
    """Give the checks of a host that has the teacher, and nothing for another host."""

    def checks() -> list[Check]:
        if not is_installed(folder, host, commands, program):
            return []
        own = _guarded(lambda: host.checks(folder, program, commands))
        explained = {path for check in own if not check.ok for path in check.explains}
        made = _guarded(
            lambda: _made_files(make_plan(folder, [host], commands, program).hosts[0], explained)
        )
        return own + made

    return _guarded(checks)


def run_checks(folder: LearnerFolder, commands: HostCommands, program: Path) -> list[Check]:
    """Give each check of the folder, the memory and each host that has the teacher."""
    if not folder.root.is_dir():
        return [Check(f"There is no learner folder {folder.root}.", False, RUN_INIT)]
    checks = _guarded(lambda: _folder(folder)) + _guarded(lambda: _memory(folder))
    hosts = [
        check
        for host in HOSTS.values()
        if host.included(folder)
        for check in _host(host, folder, commands, program)
    ]
    if not hosts:
        hosts = [Check("No app has the teacher yet.", False, RUN_INIT)]
    # One cause can stop two checks of a host, and it gets one line.
    return list(dict.fromkeys(checks + hosts))
