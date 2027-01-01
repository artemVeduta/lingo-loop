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
from tests.lingo_loop.old_releases import COMMITS, released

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
    ROOT / "docs" / "install" / "index.md",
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
        "A first message from the bot in Telegram",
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


DOCS = ROOT / "docs"
# The log is history, so its old names and links stay.
LIVE = tuple(page for page in sorted(DOCS.rglob("*.md")) if page != DOCS / "log.md")
_OLD_NAMES = (
    "language_tutor",
    "old product",
    "tutor-lesson",
    "tutor book",
    "tutor vocab",
    "tutor setup",
    "schemas/",
    "migrations/",
    "hermes-profile",
    "openclaw-plugin/",
)
_AMENDED = tuple(
    DOCS / "decisions" / f"{name}.md"
    for name in (
        "technology-stack",
        "english-error-tags",
        "one-teacher-with-quiet-memory",
        "new-memory-file",
    )
)
# The evals still run version 0.1, so these pages can name it.
_EVALS_PAGES = (DOCS / "evals" / "index.md", DOCS / "references" / "maintainer-guide.md")
_SUPERSEDED = {
    "specifications/architecture-overview.md": "/specifications/one-teacher.md",
    "specifications/internal-architecture.md": "/specifications/one-teacher.md",
    "glossary/attempt-support.md": "/glossary/unaided.md",
    "glossary/vocab-card.md": "/glossary/saved-word.md",
    "glossary/vocabulary-item.md": "/glossary/saved-word.md",
}


def _old_names(text: str) -> list[str]:
    return [name for name in _OLD_NAMES if name in text]


def test_no_page_speaks_about_the_old_product() -> None:
    found: dict[str, list[str]] = {}
    for page in (ROOT / "README.md", *LIVE):
        text = page.read_text(encoding="utf-8")
        if page in _AMENDED or "\nstatus: superseded\n" in text:
            continue
        names = _old_names(text)
        if page in _EVALS_PAGES:
            names = [name for name in names if name != "old product"]
        if names:
            found[str(page.relative_to(ROOT))] = names
    assert not found

    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog[: re.search(r"^## \[\d", changelog, re.MULTILINE).start()]  # type: ignore[union-attr]
    assert not _old_names(unreleased)
    assert "attempt save" not in unreleased


def test_each_superseded_page_names_its_successor() -> None:
    indexes = "".join(page.read_text(encoding="utf-8") for page in DOCS.rglob("index.md"))
    for name, successor in _SUPERSEDED.items():
        front = (DOCS / name).read_text(encoding="utf-8").split("---\n", 2)[1]
        assert f"status: superseded\nsuperseded_by: {successor}\n" in front, name
        assert (DOCS / successor.lstrip("/")).is_file()
        assert f"/{name})" not in indexes


_CODE = re.compile(r"^```.*?^```|`[^`\n]*`", re.MULTILINE | re.DOTALL)
LINK_RE = re.compile(r"(?<!\!)\[[^\]]+\]\(([^)]+)\)")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+\-.]*:", re.IGNORECASE)


def _link_targets(text: str) -> Iterator[str]:
    for match in LINK_RE.finditer(text):
        yield match.group(1).strip()


@pytest.mark.parametrize(
    "page", (*LIVE, ROOT / "README.md"), ids=lambda page: str(page.relative_to(ROOT))
)
def test_each_link_of_the_docs_resolves(page: Path) -> None:
    broken: list[str] = []
    # An example of a link in code is not a link, and a link text can be code.
    text = _CODE.sub("code", page.read_text(encoding="utf-8"))
    for raw in _link_targets(text):
        target = raw.split()[0]  # A title can follow the path.
        path = target.split("#", 1)[0]
        if not path or SCHEME_RE.match(target):
            continue
        # A link that starts with `/` is relative to the docs bundle, and each other link to its page.
        found = DOCS / path.lstrip("/") if path.startswith("/") else page.parent / path
        if not found.exists():
            broken.append(target)
    assert not broken


_OLD_PLUGINS = (
    (CLAUDE, "claude_code", "plugins/lingo-loop/plugin.json", "name", "plugin"),
    (CODEX, "codex", "plugins/lingo-loop/plugin.json", "name", "plugin"),
    (HERMES, "hermes", "profiles/lingo-loop/distribution.yaml", "name", "profile"),
    (OPENCLAW, "openclaw", "plugins/lingo-loop/openclaw.plugin.json", "id", "plugin"),
)


@pytest.mark.parametrize(
    ("page", "app", "manifest", "key", "kind"), _OLD_PLUGINS, ids=[row[1] for row in _OLD_PLUGINS]
)
def test_the_page_of_each_host_names_the_old_plugin(
    page: Path, app: str, manifest: str, key: str, kind: str
) -> None:
    words = _words(page)
    assert "`tutor init` removes the unchanged files of version 0.1" in words
    assert "plugin list of the app is a step for you" in words
    # A JSON manifest is also YAML, so one reader serves all four apps.
    names = {
        YAML(typ="safe").load(data)[key]
        for version in COMMITS
        if (data := released(app, manifest, version))
    }
    assert names
    for name in names:
        assert f"the {kind} `{name}`" in words
