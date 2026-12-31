from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import click
import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import doctor, init
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import tutor_program
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import database
from tests.lingo_loop.commands.test_bot import install_bot, make_folder
from tests.lingo_loop.fakes import FakeHostCommands, FakeHostSetup, FakeOrca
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
    monkeypatch.setattr(init, "has_terminal", lambda: True)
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
    monkeypatch.setattr(init, "has_terminal", lambda: terminal)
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


INIT = ["init", "--yes"]
ORCA = ["init", "--provider", "orca", "--yes"]
NOT_CHANGED = "Your Orca bot was not changed. Run `tutor doctor` to see why."
BOT_NOT_CHANGED = "Your Orca bot was not changed.\nRun `tutor doctor` to see why."


@pytest.fixture
def orca(home: Path) -> FakeOrca:
    make_folder(home, "bot-1", "English Teacher")
    return FakeOrca(("bot-1", "English Teacher"))


@pytest.fixture
def installed(computer: Computer, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give the bot folder of a computer that has Claude Code and an installed bot."""
    computer(orca=orca)
    assert _run(monkeypatch, args=YES).exit_code == 0
    install_bot(FakeHostCommands(orca=orca), tutor_program())
    return current_folder().root.parent / ".orca" / "bots" / "bot-1"


def test_no_line_about_a_bot(
    home: Path,
    computer: Computer,
    orca: FakeOrca,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    computer(orca=orca)
    monkeypatch.setattr(doctor, "RealHostCommands", lambda: FakeHostCommands(orca=orca))
    bot_folder = home / ".orca" / "bots" / "bot-1"
    before = sorted(bot_folder.rglob("*"))
    for result in (_run(monkeypatch, ENTER, args=INIT), _run(monkeypatch, args=["doctor"])):
        assert "bot" not in result.stdout.lower().replace(str(home).lower(), "")
    assert sorted(bot_folder.rglob("*")) == before and orca.calls == []
    result = _run(monkeypatch, args=ORCA)
    assert result.exit_code == 1
    assert result.stdout == (
        "Nothing was changed, because the bot is not set up.\nRun `tutor bot install`.\n"
    )


def test_the_bot_is_repaired(
    installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = json.loads(json.dumps(orca.automations))
    orca.automations[0] |= {"rrule": "0 0 * * *", "precheck": {"command": "true"}}
    soul = installed / "SOUL.md"
    made = soul.read_text(encoding="utf-8")
    soul.write_text("mine", encoding="utf-8")
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 0, result.output
    assert orca.automations == good
    assert soul.read_text(encoding="utf-8") == made
    assert (installed / "SOUL.md.old").read_text(encoding="utf-8") == "mine"
    moved = f"The file {soul} had another text. I made it again, and the old text is in {soul}.old."
    assert moved in result.stdout
    assert "Start a new chat with your bot in Orca." in result.stdout
    assert NOT_CHANGED not in result.stdout


def test_a_moved_folder(
    home: Path, installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = current_folder().root
    new = old.rename(home / "moved")
    monkeypatch.setenv("LINGO_LOOP_HOME", str(new))
    result = _run(monkeypatch, ENTER, args=INIT)
    assert result.exit_code == 0, result.output
    made = [*installed.rglob("*.*"), *new.rglob("*.json"), *new.rglob("*.md")]
    assert all(str(old) not in path.read_text(encoding="utf-8") for path in made if path.is_file())
    assert str(new) in (new / ".claude" / "agents" / "teacher.md").read_text(encoding="utf-8")
    command = str(orca.automations[0]["precheck"])
    assert str(new) in command and str(old) not in command


def _silent(orca: FakeOrca) -> None:
    orca.answers = False


def _damaged(orca: FakeOrca) -> None:
    current_folder().bot.write_text("{", encoding="utf-8")


def _gone(orca: FakeOrca) -> None:
    orca.bots = []


@pytest.mark.parametrize("change", [_silent, _damaged, _gone])
def test_orca_does_not_answer(
    installed: Path,
    orca: FakeOrca,
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[FakeOrca], None],
) -> None:
    agent = current_folder().root / ".claude" / "agents" / "teacher.md"
    agent.unlink()
    change(orca)
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 0, result.output
    assert agent.exists()
    lines = result.stdout.splitlines()
    # An indented line is an item of the menu and not a line about the result.
    about = [line for line in lines if "bot" in line and not line.startswith("  ")]
    assert about == [NOT_CHANGED]


NO_AUTOMATION = (
    "The bot cannot write first yet, because Orca did not set up its automation. "
    "Run `tutor bot install` again."
)


def _finish_fails(orca: FakeOrca) -> None:
    orca.automations.clear()
    orca.refuses = {"automations create"}


def test_the_automation_fails(
    installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    _finish_fails(orca)
    soul = installed / "SOUL.md"
    soul.write_text("mine", encoding="utf-8")
    result = _run(monkeypatch, args=ORCA)
    assert result.exit_code == 0, result.output
    assert NO_AUTOMATION in result.stdout.splitlines()
    assert f"The file {soul} had another text. I made it again" in result.stdout
    assert "Start a new chat with your bot in Orca." in result.stdout
    assert "was not changed" not in result.stdout


def test_the_automation_fails_with_good_files(
    installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    _finish_fails(orca)
    result = _run(monkeypatch, args=ORCA)
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines()[0] == "Each file is up to date."
    assert NO_AUTOMATION in result.stdout.splitlines()


def test_a_silent_orca_and_only_the_bot(
    installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    orca.answers = False
    result = _run(monkeypatch, args=ORCA)
    assert result.exit_code == 1
    assert result.stdout == f"{BOT_NOT_CHANGED}\n"


@pytest.mark.parametrize("name", ["English Teacher", "english teacher"])
def test_two_bots_of_one_name(
    home: Path, installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    orca.bots.append(orca.bots[0] | {"id": "bot-2", "name": name})
    make_folder(home, "bot-2", name)
    (installed / "SOUL.md").write_text("mine", encoding="utf-8")
    before = {path: path.read_bytes() for path in installed.rglob("*") if path.is_file()}
    orca.calls.clear()

    result = _run(monkeypatch, args=ORCA)

    assert result.exit_code == 1
    assert result.stdout == f"{BOT_NOT_CHANGED}\n"
    assert {" ".join(call[:2]) for call in orca.calls} == {"bot list"}
    after = {path: path.read_bytes() for path in installed.rglob("*") if path.is_file()}
    assert after == before

    monkeypatch.setattr(doctor, "RealHostCommands", lambda: FakeHostCommands(orca=orca))
    lines = _run(monkeypatch, args=["doctor"]).stdout.splitlines()
    (at,) = [at for at, line in enumerate(lines) if "Two bots" in line]
    assert lines[at] == 'FAIL  Two bots in Orca have the name "English Teacher".'
    assert lines[at + 1].strip() == (
        "Give one of them another name in the Orca app, then run `tutor doctor` again."
    )


def test_only_the_bot_is_not_up_to_date(
    installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    (installed / "SOUL.md").write_text("mine", encoding="utf-8")
    orca.answers = False
    result = _run(monkeypatch, args=[*ORCA, "--provider", "claude_code"])
    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert lines[0] == "Your other apps are up to date."
    assert NOT_CHANGED in lines


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeHostSetup:
    host = FakeHostSetup()
    monkeypatch.setitem(HOSTS, host.name, host)
    return host


def test_the_host_is_prepared_after_the_question(
    fake: FakeHostSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = _run(monkeypatch, ENTER, ENTER)
    assert result.exit_code == 1 and fake.prepared == 0
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 0, result.output
    assert fake.prepared == 1 and fake.made.exists()
    assert f"  {fake.config} (only the settings of the teacher)\n" in result.stdout


def test_a_host_with_no_files_is_not_prepared(
    fake: FakeHostSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.files_fail = True
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 1, result.output
    assert fake.prepared == 0
    assert "The fake app has no answer." in result.stdout
    assert "Start the fake app." in result.stdout
    assert (current_folder().root / ".mcp.json").exists()


def test_a_prepare_that_fails_drops_only_its_host(
    fake: FakeHostSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.prepare_fails = True
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 1, result.output
    assert "The fake app was not prepared." in result.stdout
    assert "Start the fake app." in result.stdout
    assert not fake.made.exists() and not fake.config.exists()
    assert (current_folder().root / ".mcp.json").exists()


def test_no_host_left_writes_no_memory(
    home: Path, fake: FakeHostSetup, computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer(programs=())
    fake.prepare_fails = True
    result = _run(monkeypatch, ENTER, DOWN, ENTER)
    assert result.exit_code == 1
    assert "The fake app was not prepared." in result.stdout
    assert list(home.iterdir()) == []
