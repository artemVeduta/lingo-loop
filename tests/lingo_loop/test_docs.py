"""The pages of the new product show real commands and the facts that a person needs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from lingo_loop.cli import main
from lingo_loop.hosts.setup import HOSTS

ROOT = Path(__file__).resolve().parents[2]
CLAUDE = ROOT / "docs" / "install" / "claude.md"
PAGES = (CLAUDE, ROOT / "docs" / "cli" / "index.md", ROOT / "README.md")
_BLOCK = re.compile(r"^```(?:bash|shell|sh)?\n(.*?)^```", re.MULTILINE | re.DOTALL)
_INLINE = re.compile(r"`(tutor [^`\n]*)`")


def _examples(page: Path) -> list[list[str]]:
    """Give the words after `tutor` of each example in a shell block or in inline code."""
    text = page.read_text(encoding="utf-8")
    lines = [line for block in _BLOCK.findall(text) for line in block.splitlines()]
    lines += _INLINE.findall(_BLOCK.sub("", text))
    return [line.split()[1:] for line in lines if line.startswith("tutor ")]


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_each_example_is_a_command_of_the_new_product(page: Path) -> None:
    examples = _examples(page)
    assert examples
    for name, *rest in examples:
        assert name in main.COMMANDS, f"`tutor {name}` is not a command of the new product"
        help_run = CliRunner().invoke(main, [name, "--help"])
        assert help_run.exit_code == 0, help_run.output
        for place, word in enumerate(rest):
            if word.startswith("--"):
                assert word in help_run.output, f"`tutor {name}` has no flag {word}"
            if word == "--provider":
                assert rest[place + 1] in HOSTS


def _words(page: Path) -> str:
    return " ".join(page.read_text(encoding="utf-8").split())


@pytest.mark.parametrize(
    "fact",
    [
        "cd ~/lingo-loop && claude",
        "Yes, I trust this folder",
        "Called tutor",
        "Remembering this",
        "## Remove the teacher",
        "A plugin that you install after `tutor init`",
        "Hooks in your user settings",
    ],
)
def test_claude_page_has(fact: str) -> None:
    assert fact in _words(CLAUDE)


@pytest.mark.parametrize(
    "fact",
    [
        "only to the AI model that teaches you",
        "to Telegram when you connect it to the bot",
        "each message that you type",
        "~/lingo-loop/memory.sqlite3",
        "## Delete your data",
        "keeps its own transcript",
        "a copy of the text can stay in the file until the next lesson",
    ],
)
def test_privacy_page_has(fact: str) -> None:
    assert fact in _words(ROOT / "docs" / "privacy.md")
