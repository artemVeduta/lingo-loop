from __future__ import annotations

import re

import pytest
from click.testing import CliRunner

from lingo_loop.cli import main


def test_the_list_of_commands() -> None:
    result = CliRunner().invoke(main, ["--help"])

    assert result.exit_code == 0, result.output
    listed = re.findall(r"^  (\S+)", result.output.split("Commands:\n")[1], re.MULTILINE)
    assert listed == ["bot", "doctor", "hook", "init", "mcp", "move", "nudge"]


@pytest.mark.parametrize("words", [["book", "list"], ["nothing"]], ids=" ".join)
def test_an_unknown_command(words: list[str]) -> None:
    result = CliRunner().invoke(main, words)

    assert result.exit_code == 2
    assert "No such command" in result.output
