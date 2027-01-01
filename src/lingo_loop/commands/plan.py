"""What `tutor init` and `tutor bot install` both do with a plan: show it, ask and apply it."""

from __future__ import annotations

import sys

import click

from lingo_loop.errors import TutorError
from lingo_loop.installation import Applied, Plan, apply, computer_time_zone
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import open_memory, system_clock
from lingo_loop.message_sources import find_messages
from lingo_loop.old_skills import OldFiles
from lingo_loop.teaching import fixed_copy
from lingo_loop.terminal.menu import confirm
from lingo_loop.terminal.output import Result

PRIVACY_PAGE = "https://github.com/artemVeduta/lingo-loop/blob/main/docs/privacy.md"
STOPPED = Result(False, "Nothing was changed.")
WHY_KEPT = "because it was changed, is a link or cannot be read"


def has_terminal() -> bool:
    return sys.stdin.isatty()


def check_can_ask(command_with_yes: str) -> None:
    """Stop when there is no person to ask, because a question cannot be in one JSON object."""
    if not has_terminal() or click.get_current_context().params["as_json"]:
        raise TutorError(
            "Nothing was changed, because this command cannot ask you here.",
            f"Run `{command_with_yes}`.",
        )


def blocked_lines(plan: Plan) -> list[str]:
    return [host.blocked.summary for host in plan.hosts if host.blocked]


def hidden_lines(old: OldFiles) -> list[str]:
    return [f"I cannot look for old files in this folder: {path}." for path in old.hidden]


def _old_plan_lines(plan: Plan) -> list[str]:
    if plan.old is None:
        return []
    lines: list[str] = []
    if plan.old.remove:
        lines.append("I will remove these old files of lingo-loop 0.1:")
        lines += [f"  {path}" for path in plan.old.remove]
    lines += [f"I will leave this old file, {WHY_KEPT}: {path}" for path in plan.old.kept]
    return lines + hidden_lines(plan.old)


def plan_lines(plan: Plan, new_memory: bool) -> list[str]:
    made = [f"  {plan.folder.memory}"] if new_memory else []
    made += [f"  {file.path}" for host in plan.hosts for file in host.files if file.write]
    made += [
        f"  {config.path} (only the settings of the teacher)"
        for host in plan.hosts
        for config in host.configs
    ]
    lines = ["I will write these files:", *made] if made else []
    return lines + _old_plan_lines(plan) + blocked_lines(plan)


def writes(plan: Plan, new_memory: bool) -> bool:
    """Tell if the plan writes or removes a file, which needs a yes."""
    removes = plan.old is not None and bool(plan.old.remove)
    return (
        new_memory
        or removes
        or any(host.configs or any(file.write for file in host.files) for host in plan.hosts)
    )


def memory_notice(folder: LearnerFolder) -> list[str]:
    """Give the lines that a person reads before the memory is made."""
    return [fixed_copy("init_notice", folder=folder.shown), f"Privacy: {PRIVACY_PAGE}"]


def approves(lines: list[str]) -> bool:
    """Print the plan and ask one time."""
    for line in lines:
        click.echo(line)
    return bool(confirm("Do you want to apply this plan?"))


def set_up(plan: Plan) -> Applied:
    """Apply the plan and store the number of the found messages."""
    applied = apply(plan, system_clock, computer_time_zone())
    with open_memory(plan.folder) as memory:
        memory.store_counts(find_messages(plan.folder))
    return applied


def moved_lines(applied: Applied) -> list[str]:
    return [
        f"The file {path} had another text. I made it again, and the old text is in {path}.old."
        for path in applied.moved_aside
    ]
