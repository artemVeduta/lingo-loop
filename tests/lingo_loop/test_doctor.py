from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import doctor as command
from lingo_loop.doctor import run_checks
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import apply, make_plan
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import system_clock
from tests.lingo_loop.fakes import FakeHostCommands, FakeOrca


@pytest.fixture
def program(home: Path) -> Path:
    path = home / "bin" / "tutor"
    path.parent.mkdir()
    path.touch()
    return path


@pytest.fixture
def computer(monkeypatch: pytest.MonkeyPatch, program: Path) -> FakeHostCommands:
    """Give the command the fake programs and the `tutor` of the test."""
    fake = FakeHostCommands()
    monkeypatch.setattr(command, "RealHostCommands", lambda: fake)
    monkeypatch.setattr(command, "tutor_program", lambda: program)
    return fake


@pytest.fixture
def folder(computer: FakeHostCommands, program: Path) -> LearnerFolder:
    """Give a learner folder that `tutor init` set up."""
    folder = current_folder()
    _init(folder, computer, program)
    return folder


def _init(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    plan = make_plan(folder, [HOSTS["claude_code"]], computer, program)
    apply(plan, system_clock, "UTC")


def _doctor(*args: str) -> Result:
    return CliRunner().invoke(main, ["doctor", *args])


def _failures(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> list[str]:
    checks = run_checks(folder, computer, program)
    return [f"{check.subject} | {check.action}" for check in checks if not check.ok]


def _damage(folder: LearnerFolder) -> None:
    folder.memory.write_bytes(b"not a database " * 100)


def test_all_works(folder: LearnerFolder) -> None:
    result = _doctor()
    assert result.exit_code == 0, result.output
    *lines, last = result.stdout.splitlines()
    assert lines and all(line.startswith("OK  ") for line in lines)
    assert last == "Everything works."


def test_no_line_about_a_bot_that_is_not_installed(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.orca = FakeOrca(("bot-1", "English Teacher"))
    assert all("Orca" not in check.subject for check in run_checks(folder, computer, program))
    assert computer.orca.calls == []


def test_one_fault_exits_1(folder: LearnerFolder) -> None:
    (folder.root / ".mcp.json").unlink()
    result = _doctor()
    assert result.exit_code == 1
    lines = result.stdout.splitlines()
    (fail,) = [i for i, line in enumerate(lines) if line.startswith("FAIL  ")]
    assert ".mcp.json" in lines[fail]
    assert lines[fail + 1] == "Run `tutor init`."
    assert lines[-1] == "1 problem."


def test_json_has_four_fields(folder: LearnerFolder) -> None:
    found = json.loads(_doctor("--json").stdout)
    assert sorted(found) == ["action", "details", "ok", "summary"]
    assert found["summary"] == "Everything works."


def test_damaged_memory_with_no_copy(folder: LearnerFolder) -> None:
    _damage(folder)
    result = _doctor()
    assert result.exit_code == 1
    assert f"Ask for help with the file {folder.memory}.\n" in result.stdout
    assert "delete" not in result.stdout.lower()
    assert "move" not in result.stdout.lower()


def test_damaged_memory_with_a_copy(folder: LearnerFolder) -> None:
    folder.backups.mkdir()
    copy = folder.backups / "memory-v1-20260101T000000000000Z.sqlite3"
    copy.touch()
    _damage(folder)
    result = _doctor()
    page = "https://github.com/artemVeduta/lingo-loop/blob/main/docs/troubleshooting.md"
    action = (
        f'Follow "The memory is damaged" in {page} to restore the copy {copy}'
        f" as the file {folder.memory}.\n"
    )
    assert action in result.stdout
    assert "Ask for help" not in result.stdout


@pytest.mark.parametrize("version, action", [(99, "Update lingo-loop."), (0, "Ask for help")])
def test_a_memory_of_another_version(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path, version: int, action: str
) -> None:
    db = sqlite3.connect(folder.memory)
    db.execute(f"PRAGMA user_version = {version}")
    db.close()
    (failure,) = _failures(folder, computer, program)
    assert action in failure


def test_later_plugin(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    computer.plugins = ("coding@market", "later@market")
    (failure,) = _failures(folder, computer, program)
    assert "later@market" in failure and "coding@market" not in failure
    assert failure.endswith("| Run `tutor init`.")
    _init(folder, computer, program)
    assert _failures(folder, computer, program) == []


def test_no_folder(computer: FakeHostCommands, home: Path) -> None:
    before = sorted(home.rglob("*"))
    result = _doctor()
    assert result.exit_code == 1
    assert result.stdout.splitlines()[1:] == ["Run `tutor init`.", "1 problem."]
    assert sorted(home.rglob("*")) == before


def test_no_app_is_set_up(computer: FakeHostCommands) -> None:
    current_folder().root.mkdir(mode=0o700)
    result = _doctor()
    assert "FAIL  No app has the teacher yet.\nRun `tutor init`.\n" in result.stdout
    assert result.stdout.endswith("2 problems.\n")
    assert list(current_folder().root.iterdir()) == []


def test_a_folder_that_others_can_read(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    folder.root.chmod(0o755)
    (failure,) = _failures(folder, computer, program)
    assert "0755" in failure and failure.endswith("| Run `tutor init`.")


def test_program_that_moved(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path, home: Path
) -> None:
    program.unlink()
    (failure,) = _failures(folder, computer, home / "new" / "tutor")
    assert str(program) in failure and failure.endswith("| Run `tutor init`.")


def test_the_app_is_gone(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    computer.programs = ()
    (failure,) = _failures(folder, computer, program)
    assert "Claude Code" in failure and "Install Claude Code" in failure


def test_a_plugin_list_that_fails_is_one_line(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.fails = True
    assert _failures(folder, computer, program) == [
        "The command `claude` failed. | Run it in a terminal."
    ]


def test_messages_of_an_unknown_form_are_counted(folder: LearnerFolder) -> None:
    with sqlite3.connect(folder.memory) as db:
        db.execute(
            "INSERT INTO chats (id, host, host_chat_id, changed_at) VALUES (1, 'claude_code', 'c', 'x')"
        )
        db.executemany(
            "INSERT INTO messages (chat_id, host_message_id, origin, state, text, sent_at, day)"
            " VALUES (1, ?, 'live', ?, '', 'x', 'x')",
            [("1", "unknown_form"), ("2", "checked"), ("3", "unknown_form")],
        )
    db.close()
    assert "messages of an unknown form: 2." in _doctor().stdout


def test_an_open_cleanup_is_named(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    db = sqlite3.connect(folder.memory)
    db.execute("PRAGMA application_id = 1")
    db.close()
    assert _failures(folder, computer, program) == [
        f"A text that you removed can still be in the file {folder.memory}."
        " | Answer the teacher one time in your next lesson."
    ]
    assert "OK  The memory is good" in _doctor().stdout


def test_a_plugin_that_is_gone_is_no_fault(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.plugins = ("a@m", "b@m")
    _init(folder, computer, program)
    settings = folder.root / ".claude" / "settings.json"
    before = settings.read_bytes()
    computer.plugins = ("a@m",)
    assert _failures(folder, computer, program) == []
    _init(folder, computer, program)
    assert settings.read_bytes() == before
