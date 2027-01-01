"""The check that the hourly automation of Orca runs before the bot writes first."""

from __future__ import annotations

from pathlib import Path

import click

from lingo_loop.errors import TutorError
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import open_memory
from lingo_loop.terminal.output import Result, prints_result


@click.group()
def command() -> None:
    """Let the bot write first."""


@command.command()
@click.option("--folder", required=True, type=click.Path(path_type=Path))
@prints_result(None, error_exit=2)
def check(folder: Path) -> Result:
    """Exit with 0 when an opener can go out, with 1 when not, and with 2 for a memory failure."""
    try:
        with open_memory(LearnerFolder(folder.absolute())) as memory:
            decision = memory.opener_decision()
    except TutorError as error:
        # The reason and the action are one line, because this command prints one line.
        raise TutorError(f"{error.summary} {error.action}", "") from error
    return Result(decision.send, decision.reason)
