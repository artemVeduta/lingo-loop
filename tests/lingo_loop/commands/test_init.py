from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import click
import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import init
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import database
from tests.lingo_loop.fakes import FakeHostCommands
from tests.lingo_loop.histories import claude_history, codex_session
from tests.lingo_loop.memory import test_database
from tests.lingo_loop.test_hook import fixture, hook

DOWN, ESC, ENTER, CTRL_C = "\x1b[B", "\x1b", "\r", "\x03"
YES = ["init", "--provider", "claude_code", "--yes"]
NO_HOST = (
    "I found no supported app on this computer.\n"
    "Install Claude Code, Codex, Hermes or OpenClaw, then run `tutor init` again.\n"
)

Computer = Callable[..., None]


@pytest.fixture(autouse=True)
def computer(monkeypatch: pytest.MonkeyPatch) -> Computer:
    """Give the command a computer with a terminal and the fake programs."""

    def has(**facts: object) -> None:
        monkeypatch.setattr(init, "RealHostCommands", lambda: FakeHostCommands(**facts))  # pyright: ignore[reportArgumentType]

    has()
    monkeypatch.setattr(init, "_has_terminal", lambda: True)
    return has


def _run(
    monkeypatch: pytest.MonkeyPatch, *keys: str, args: list[str] | None = None
) -> Result:
    pressed = iter(keys)
    monkeypatch.setattr(click, "getchar", lambda: next(pressed))
    return CliRunner().invoke(main, args or ["init"])


def test_new_install(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 0, result.output
    out = result.stdout
    assert out.index("are kept on this computer") < out.index("Do you want to apply this plan?")
    assert "docs/privacy.md" in out
    assert out.count("are kept on this computer") == 1
    assert "Claude Code asks if you trust this folder. Answer yes.\n" in out
    assert f"\ncd {current_folder().root} && claude\n" in out
    assert "Then write anything, for example: hi" in out
    assert "What you type in ~/lingo-loop and your teacher's latest replies" in " ".join(
        out.split()
    )
    assert current_folder().memory.exists()


@pytest.mark.parametrize(
    "keys",
    [(ESC,), (ENTER, ESC), (ENTER, ENTER), (CTRL_C,), (ENTER, CTRL_C)],
    ids=["esc_in_menu", "esc_at_question", "enter_on_no", "ctrl_c_in_menu", "ctrl_c_at_question"],
)
def test_a_stop_changes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch, keys: tuple[str, ...]
) -> None:
    result = _run(monkeypatch, *keys)
    assert result.exit_code == 1
    assert "Traceback" not in result.output
    assert list(home.iterdir()) == []


def test_no_host(home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer) -> None:
    computer(programs=())
    result = _run(monkeypatch)
    assert result.exit_code == 1
    assert result.stdout == NO_HOST
    assert "{" not in result.output
    assert list(home.iterdir()) == []


def test_a_second_run(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run(monkeypatch, args=YES).exit_code == 0
    start = f"cd {current_folder().root} && claude\n"
    for result in (_run(monkeypatch, args=YES), _run(monkeypatch, ENTER)):
        assert result.exit_code == 0, result.output
        assert result.stdout.endswith(f"Everything is up to date.\n{start}")
        assert "are kept on this computer" not in result.stdout


def test_the_path_without_a_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _run(monkeypatch, args=[*YES, "--json"])
    assert result.exit_code == 0, result.output
    found = json.loads(result.stdout)
    assert found["ok"] is True
    assert found["summary"] == "Your teacher is ready. Start a lesson:"
    assert any("are kept on this computer" in line for line in found["details"])


@pytest.mark.parametrize(
    "terminal, args",
    [
        (False, ["init"]),
        (False, ["init", "--provider", "claude_code"]),
        (False, ["init", "--yes"]),
        (True, ["init", "--json"]),
    ],
)
def test_no_terminal_and_no_yes(
    home: Path, monkeypatch: pytest.MonkeyPatch, terminal: bool, args: list[str]
) -> None:
    monkeypatch.setattr(init, "_has_terminal", lambda: terminal)
    result = _run(monkeypatch, args=args)
    assert result.exit_code == 1
    assert "tutor init --provider claude_code --yes" in result.stdout
    assert list(home.iterdir()) == []


def test_plugin_list_that_fails(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer
) -> None:
    computer(fails=True)
    result = _run(monkeypatch, args=YES)
    assert result.exit_code == 1
    assert result.stdout == "The command `claude` failed.\nRun it in a terminal.\n"
    assert list(home.iterdir()) == []


def test_a_file_in_the_way_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    mine = current_folder().root / ".mcp.json"
    mine.parent.mkdir()
    mine.write_text("mine", encoding="utf-8")
    result = _run(monkeypatch, args=YES)
    assert result.exit_code == 1
    assert str(mine) in result.stdout
    assert mine.read_text(encoding="utf-8") == "mine"
    assert not current_folder().memory.exists()


def test_a_changed_file_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    _run(monkeypatch, args=YES)
    settings = current_folder().root / ".claude" / "settings.json"
    settings.write_text("{}", encoding="utf-8")
    result = _run(monkeypatch, args=YES)
    assert result.exit_code == 0, result.output
    named = [line for line in result.stdout.splitlines() if "settings.json" in line]
    assert len(named) == 1 and f"{settings}.old" in named[0]


def test_help_names_the_path_without_a_menu() -> None:
    result = CliRunner().invoke(main, ["init", "--help"])
    assert "screen readers" in result.output


def _history(home: Path, number: int) -> None:
    texts = (f"I am here since {n} days." for n in range(number))
    claude_history(home / ".claude", *texts)


def _counts() -> object:
    sql = "SELECT value FROM settings WHERE name = 'import_counts'"
    ((value,),) = test_database.query(current_folder().memory, sql)
    return json.loads(str(value))["sources"]


def test_the_confirmed_init_counts(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _history(home, 640)
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 0, result.output
    assert "640" not in result.output
    assert _counts() == {"claude_code": 640}
    assert test_database.query(current_folder().memory, "SELECT count(*) FROM messages") == [(0,)]


def test_a_second_run_counts_again(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _history(home, 10)
    assert _run(monkeypatch, args=YES).exit_code == 0
    assert _counts() == {"claude_code": 10}
    _history(home, 25)
    codex_session(home / ".codex", "not JSON")
    result = _run(monkeypatch, args=YES)
    assert result.exit_code == 0, result.output
    assert _counts() == {"claude_code": 25}


def test_a_stop_counts_nothing(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _history(home, 25)
    assert _run(monkeypatch, ENTER, ESC).exit_code == 1
    assert not current_folder().memory.exists()


def test_an_older_memory_gets_the_offer(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = current_folder()
    steps = home / "steps"
    steps.mkdir()
    for name in ("001.sql", "002.sql"):
        shutil.copy(database.STEPS / name, steps)
    with monkeypatch.context() as old:
        old.setattr(database, "STEPS", steps)
        test_database.prepare(folder)
    at = "2026-03-01T09:00:00+00:00"
    test_database.query(
        folder.memory,
        "INSERT INTO chats (id, host, host_chat_id, changed_at)"
        f" VALUES (1, 'claude_code', 'old', '{at}')",
    )
    for lesson in range(3):
        test_database.query(
            folder.memory,
            "INSERT INTO messages (chat_id, host_message_id, origin, text, sent_at, day)"
            f" VALUES (1, '{lesson}', 'live', 'I has a dog.', '{at}', '2026-03-01')",
        )
    _history(home, 640)
    assert _run(monkeypatch, args=YES).exit_code == 0
    state = hook(folder, "start", fixture("start"))
    assert "Import offer, one time. Found: Claude Code 640." in state
