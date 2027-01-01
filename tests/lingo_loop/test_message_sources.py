from __future__ import annotations

import tempfile
from contextlib import nullcontext
from pathlib import Path

import pytest

from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import FoundSource
from lingo_loop.message_sources import find_messages

from .histories import (
    claude_history,
    claude_transcript,
    closed,
    codex_item,
    codex_meta,
    codex_session,
    hermes_database,
    openclaw_database,
    opencode_database,
    typed,
)
from .memory.conftest import rows, yes_import

LEARNER = "/invented/home/lingo-loop"
SIX = "I am agree with this plan."


@pytest.fixture
def invented_home(home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give a home that is no temporary folder, with the histories in the folder of the test."""
    monkeypatch.setenv("HOME", "/invented/home")
    monkeypatch.setenv("LINGO_LOOP_HOME", LEARNER)
    return home


def counts(found: list[FoundSource]) -> list[tuple[str, int | str]]:
    return [(s.name, s.problem or len(s.messages)) for s in found]


@pytest.mark.parametrize(
    ("folder", "kept"),
    [
        ("/tmp/x", 0),
        (tempfile.gettempdir(), 0),
        ("/var/folders/ab/x", 0),
        (LEARNER, 0),
        (f"{LEARNER}/below", 0),
        ("/invented/home/.orca/bots/one", 0),
        ("/invented/home/lingo-loop-notes", 30),
        ("/invented/work", 30),
    ],
)
def test_folders_that_are_dropped(invented_home: Path, folder: str, kept: int) -> None:
    claude_history(invented_home / ".claude", *[{"display": SIX, "project": folder}] * 30)

    assert counts(find_messages(current_folder(), ["claude_code"])) == [("claude_code", kept)]


@pytest.mark.parametrize(
    "text",
    [
        "[Orca: a note] I am agree with this plan.",
        "──── From: a worker I am agree with this.",
        "You are working inside Orca and you must help.",
        "<orca_context>I am agree with this plan.</orca_context>",
        "[Since your last message: 2 automation results are here]",
        "Your last turn ended without a written answer. Answer now.",
        "Report now.\n\n[Orca sent this automation run. No person sent a new message.]",
        "You have 1 orchestration message. Run `orca orchestration check` now.",
        "You have 3 orchestration messages. Run `orca orchestration check` now.",
        "You have 1 orchestration message (msg_invented1). Run `orca orchestration check` now.",
        "Please carry out this task from my Orca coordinator: write the tests.",
        "Continue work from the prior Orca session and read its notes first.",
        "/review the code of this pull request now",
        "!ls all the files of this folder now",
        "/clear",
        "// a comment of a program is not my text",
    ],
)
def test_agent_notes_are_dropped(invented_home: Path, text: str) -> None:
    claude_transcript(invented_home / ".claude", typed(text), typed(SIX))

    (found,) = find_messages(current_folder(), ["claude_code"])

    assert [message.text for message in found.messages] == [SIX]


@pytest.mark.parametrize(
    "text",
    [
        "/invented/work/list.py have a error in second line.",
        "You have 1 orchestration message, but I not see it.",
        "Why the coordinator send me a orchestration message?",
    ],
)
def test_a_sentence_of_the_person_is_kept(invented_home: Path, text: str) -> None:
    claude_transcript(invented_home / ".claude", typed(text))

    (found,) = find_messages(current_folder(), ["claude_code"])

    assert [message.text for message in found.messages] == [text]


def histories(claude: Path, codex: Path, data: Path, count: int) -> None:
    claude_history(claude, *[SIX] * count)
    codex_session(codex, codex_meta(), *[codex_item(SIX)] * count)
    opencode_database(data, messages=[("s1", "user", {"text": SIX})] * count)


def test_the_variable_of_a_host_wins(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    histories(home / ".claude", home / ".codex", home / ".local" / "share", 5)
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME"):
        monkeypatch.setenv(name, str(home / "other" / name))
    histories(
        *(home / "other" / n for n in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME")), 1
    )

    assert counts(find_messages(current_folder())) == [
        ("claude_code", 1),
        ("codex", 1),
        ("opencode", 1),
        ("hermes", "not found"),
        ("openclaw", "not found"),
    ]


def test_the_folders_of_home(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(name)
    histories(home / ".claude", home / ".codex", home / ".local" / "share", 1)

    hermes_database(home / ".hermes", messages=[{"content": SIX}])
    openclaw_database(home / ".openclaw", messages=[{"text": SIX}])

    assert [count for _, count in counts(find_messages(current_folder()))] == [1] * 5


def test_problems_have_names(invented_home: Path) -> None:
    claude_history(invented_home / ".claude", SIX, SIX)
    database = invented_home / ".local" / "share" / "opencode" / "opencode.db"
    database.parent.mkdir(parents=True)
    database.write_text("this is no database", encoding="utf-8")

    assert counts(find_messages(current_folder())) == [
        ("claude_code", 2),
        ("codex", "not found"),
        ("opencode", "cannot read"),
        ("hermes", "not found"),
        ("openclaw", "not found"),
    ]


@pytest.mark.parametrize("name", ["hermes", "openclaw"])
@pytest.mark.parametrize("fault", ["damaged", "locked"])
def test_a_fault_of_a_new_host(home: Path, name: str, fault: str) -> None:
    claude_history(home / ".claude", *[SIX] * 25)
    path = (
        hermes_database(home / ".hermes")
        if name == "hermes"
        else openclaw_database(home / ".openclaw")
    )
    if fault == "damaged":
        path.write_text("this is no database", encoding="utf-8")

    with closed(path) if fault == "locked" else nullcontext():
        found = counts(find_messages(current_folder(), ["claude_code", name]))

    assert found == [("claude_code", 25), (name, "cannot read")]


@pytest.mark.parametrize(
    ("name", "folder"),
    [
        ("codex", ".codex"),
        ("codex", ".codex/sessions"),
        ("codex", ".codex/sessions/2026"),
        ("claude_code", ".claude"),
        ("claude_code", ".claude/projects"),
        ("claude_code", ".claude/projects/-invented-work"),
        ("opencode", ".local/share/opencode"),
        ("opencode", ".local/share"),
    ],
)
def test_a_closed_folder_cannot_be_read(home: Path, name: str, folder: str) -> None:
    codex_session(home / ".codex", codex_meta(), codex_item(SIX))
    claude_transcript(home / ".claude", typed(SIX))
    opencode_database(home / ".local" / "share", messages=[("s1", "user", {"text": SIX})])

    with closed(home / folder):
        assert counts(find_messages(current_folder(), [name])) == [(name, "cannot read")]


def test_a_closed_parent_is_not_a_missing_folder(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outer = home / "outer"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(outer / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(outer / "codex"))
    claude_transcript(outer / "claude", typed(SIX))
    codex_session(outer / "codex", codex_meta(), codex_item(SIX))

    with closed(outer):
        assert counts(find_messages(current_folder(), ["claude_code", "codex"])) == [
            ("claude_code", "cannot read"),
            ("codex", "cannot read"),
        ]


def test_a_closed_folder_beside_a_good_one(home: Path) -> None:
    root = home / ".codex"
    codex_session(root, codex_meta(), codex_item(SIX))
    codex_session(root, codex_meta(), codex_item(SIX), name="archived_sessions/b.jsonl")

    with closed(root / "sessions"):
        assert counts(find_messages(current_folder(), ["codex"])) == [("codex", 1)]


def test_the_filter_runs_on_an_imported_text(home: Path) -> None:
    paste = '<pasted_content id="1">Here is it.\n$ make deploy</pasted_content id="1">'
    claude_transcript(
        home / ".claude",
        typed(
            f"Please check my report before Friday. {paste}\n"
            "I has two question about it. password: hunter2x"
        ),
    )

    yes_import(*find_messages(current_folder()))

    assert rows("SELECT text FROM messages WHERE origin = 'imported'") == [
        (
            "Please check my report before Friday. [removed]\n"
            "I has two question about it. password: [removed]",
        )
    ]
