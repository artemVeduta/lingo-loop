"""The command that names each fault of the teacher with one action."""

from __future__ import annotations

import click

from lingo_loop.doctor import run_checks
from lingo_loop.host_commands import RealHostCommands
from lingo_loop.installation import tutor_program
from lingo_loop.learner_folder import current_folder
from lingo_loop.terminal.output import Result, prints_result


@click.command()
@prints_result("I am checking your teacher.", summary_last=True)
def command() -> Result:
    """Check your teacher, and name each fault with one action."""
    checks = run_checks(current_folder(), RealHostCommands(), tutor_program())
    lines: list[str] = []
    for check in checks:
        lines.append(f"{'OK' if check.ok else 'FAIL'}  {check.subject}")
        if check.action:
            lines.append(check.action)
    failed = sum(not check.ok for check in checks)
    problems = f"{failed} problem{'' if failed == 1 else 's'}."
    return Result(not failed, problems if failed else "Everything works.", lines)
