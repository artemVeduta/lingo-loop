"""The command that copies the history of the old product into the memory."""

from __future__ import annotations

from pathlib import Path

import click

from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import open_memory
from lingo_loop.old_history import read_old_history
from lingo_loop.terminal.output import Result, prints_result

_STAYS = (
    "Sessions, checkpoints, summaries, costs and the other records stay in the old folder.",
    "The old commands still write to the old folder, and those later writes do not move.",
)


@click.command()
@click.argument("old_folder", type=click.Path(path_type=Path))
@prints_result("I am copying your history.")
def command(old_folder: Path) -> Result:
    """Copy your history from OLD_FOLDER one time, and leave that folder unchanged."""
    folder = current_folder()
    with open_memory(folder) as memory:
        history = read_old_history(old_folder.expanduser().absolute())
        moved = memory.take_over(history)
    return Result(
        True,
        f"Copied your history to {folder.shown}."
        f" Answers: {moved.answers} of {history.answer_count}."
        f" Mistakes: {moved.mistakes} of {history.mistake_count}."
        " The old folder is unchanged; delete it when you want.",
        [f"Words: {moved.words}.", *history.left_out, *_STAYS],
        "Nothing else is necessary.",
    )
