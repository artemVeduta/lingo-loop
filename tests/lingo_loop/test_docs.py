"""The pages of the new product show real commands and the facts that a person needs."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import click
import pytest
from click.testing import CliRunner
from ruamel.yaml import YAML

from lingo_loop.cli import main
from lingo_loop.hosts.setup import HOSTS

ROOT = Path(__file__).resolve().parents[2]
CLAUDE = ROOT / "docs" / "install" / "claude.md"
BOT = ROOT / "docs" / "install" / "bot.md"
CODEX = ROOT / "docs" / "install" / "codex.md"
HERMES = ROOT / "docs" / "install" / "hermes.md"
OPENCLAW = ROOT / "docs" / "install" / "openclaw.md"
PAGES = (
    CLAUDE,
    BOT,
    CODEX,
    HERMES,
    OPENCLAW,
    ROOT / "docs" / "cli" / "index.md",
    ROOT / "README.md",
)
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
        command = [name]
        group = main.get_command(click.Context(main), name)
        if isinstance(group, click.Group) and rest and not rest[0].startswith("-"):
            command.append(rest.pop(0))
        help_run = CliRunner().invoke(main, [*command, "--help"])
        assert help_run.exit_code == 0, help_run.output
        for place, word in enumerate(rest):
            if word.startswith("--"):
                assert word in help_run.output, f"`tutor {' '.join(command)}` has no flag {word}"
            if word == "--provider":
                assert rest[place + 1] in HOSTS


def _words(page: Path) -> str:
    return " ".join(page.read_text(encoding="utf-8").split())


@pytest.mark.parametrize(
    "fact",
    [
        "cd ~/lingo-loop && claude",
        "LINGO_LOOP_HOME=~/english tutor init",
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
        "counts the messages that you typed to other AI tools and keeps only the numbers",
        "An import needs your yes in the chat",
        "a fingerprint of a forgotten message stays, and it is not the text",
        "forget the messages you imported",
        "a short paste that the app did not mark",
        "Messages in that chat go through Telegram, also when the teacher quotes your earlier",
    ],
)
def test_privacy_page_has(fact: str) -> None:
    assert fact in _words(ROOT / "docs" / "privacy.md")


def test_privacy_page_does_not_deny_the_bot() -> None:
    assert "This version has no bot." not in _words(ROOT / "docs" / "privacy.md")


@pytest.mark.parametrize(
    "fact",
    [
        "tutor bot install",
        "English Teacher",
        "SOUL.md.old",
        "/clear",
        "Telegram is not tested yet",
        "## Remove the bot",
        "orca automations remove",
        ".claude/settings.local.json",
    ],
)
def test_the_bot_page_has(fact: str) -> None:
    assert fact in _words(BOT)


_PLUGIN_HOST_FACTS = (
    "Connect no group",
    "`english-teacher`",
    "Telegram is tested only with a saved input",
)
_HOST_PAGES = {
    CODEX: (
        "tutor init --provider codex --yes",
        "cd ~/lingo-loop && codex",
        "answer yes to trust the folder",
        "trust the hooks",
        "Codex keeps its shell",
        "read-only sandbox",
    ),
    HERMES: (
        "tutor init --provider hermes --yes",
        "hermes -p english-teacher --in ~/.hermes/profiles/english-teacher/workspace chat",
        "`--in` is necessary",
        "A reply of a real model in Hermes is not tested",
        *_PLUGIN_HOST_FACTS,
    ),
    OPENCLAW: (
        "tutor init --provider openclaw --yes",
        "openclaw --profile english-teacher chat",
        "openclaw --profile english-teacher configure",
        "has only its four tools",
        "A reply of a real model in OpenClaw is not tested",
        *_PLUGIN_HOST_FACTS,
    ),
}
_EACH_HOST_FACTS = ("tested only with `claude-sonnet-5-6` in Claude Code", "## Remove the teacher")


@pytest.mark.parametrize(
    ("page", "fact"),
    [(page, fact) for page, own in _HOST_PAGES.items() for fact in (*own, *_EACH_HOST_FACTS)],
    ids=lambda value: value.stem if isinstance(value, Path) else value,
)
def test_the_page_of_each_new_host_has(page: Path, fact: str) -> None:
    assert fact in _words(page)


TERMS = [p for p in sorted((ROOT / "docs" / "glossary").glob("*.md")) if p.name != "index.md"]


@pytest.mark.parametrize("page", TERMS, ids=lambda page: page.stem)
def test_the_front_matter_of_a_term_is_yaml(page: Path) -> None:
    _, front, _ = page.read_text(encoding="utf-8").split("---\n", 2)
    found = YAML(typ="safe").load(front)
    assert isinstance(found["description"], str)


LINK_RE = re.compile(r"(?<!\!)\[[^\]]+\]\(([^)]+)\)")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+\-.]*:", re.IGNORECASE)
LINKED_PAGES = (*sorted((ROOT / "docs" / "install").glob("*.md")), ROOT / "README.md")


def _link_targets(text: str) -> Iterator[str]:
    for match in LINK_RE.finditer(text):
        yield match.group(1).strip()


@pytest.mark.parametrize("page", LINKED_PAGES, ids=lambda page: page.name)
def test_relative_links_resolve(page: Path) -> None:
    broken: list[str] = []
    for raw in _link_targets(page.read_text(encoding="utf-8")):
        target = raw.split()[0]  # A title can follow the path.
        path = target.split("#", 1)[0]
        if not path or SCHEME_RE.match(target):
            continue
        # A link that starts with `/` is relative to the docs bundle, and each other link to its page.
        found = ROOT / "docs" / path.lstrip("/") if path.startswith("/") else page.parent / path
        if not found.exists():
            broken.append(target)
    assert not broken
