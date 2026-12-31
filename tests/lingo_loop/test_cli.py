from __future__ import annotations

import sys
import types

import click
import pytest
from click.testing import CliRunner

from lingo_loop.cli import main


def test_unknown_command_goes_to_the_old_group() -> None:
    result = CliRunner().invoke(main, ["book", "list", "--help"])
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


def test_help_lists_new_and_old_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    module = types.ModuleType("lingo_loop.commands.fresh")
    module.command = click.Command("fresh", help="A new command.")  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setitem(main.COMMANDS, "fresh", "fresh")
    monkeypatch.setitem(main.COMMANDS, "doctor", "fresh")

    result = CliRunner().invoke(main, ["--help"])

    assert result.exit_code == 0, result.output
    assert "fresh" in result.output
    assert "book" in result.output
    assert main.list_commands(click.Context(main)).count("doctor") == 1
    assert main.get_command(click.Context(main), "doctor") is module.command
