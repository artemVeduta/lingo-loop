"""The command that a host starts to give the tools to the model."""

from __future__ import annotations

from pathlib import Path

import click

from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.tool_server import PROVIDERS, serve


@click.command()
@click.option(
    "--host",
    required=True,
    type=click.Choice(list(PROVIDERS)),
    help="The app that starts the server.",
)
@click.option("--folder", required=True, help="The folder of the learner.")
def command(host: str, folder: str) -> None:
    """Run the tool server on standard input and output."""
    serve(LearnerFolder(Path(folder).expanduser().absolute()), host)
