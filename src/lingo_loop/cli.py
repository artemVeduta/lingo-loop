from __future__ import annotations

from importlib import import_module
from typing import ClassVar

import click


class RootGroup(click.Group):
    """The root command, which loads the module of a command only when the command runs."""

    COMMANDS: ClassVar[dict[str, str]] = {
        "bot": "bot",
        "doctor": "doctor",
        "hook": "hook",
        "init": "init",
        "mcp": "mcp",
        "move": "move",
        "nudge": "nudge",
    }

    def list_commands(self, ctx: click.Context) -> list[str]:
        from language_tutor.cli import main as old

        return sorted({*self.COMMANDS, *old.list_commands(ctx)})

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        if cmd_name in self.COMMANDS:
            return import_module(f"lingo_loop.commands.{self.COMMANDS[cmd_name]}").command
        from language_tutor.cli import main as old

        return old.get_command(ctx, cmd_name)


@click.group(cls=RootGroup)
def main() -> None:
    """Local-first language teacher."""
