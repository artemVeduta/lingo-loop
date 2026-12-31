from __future__ import annotations

import json
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import cast

import click
import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import bot, plan
from lingo_loop.hosts.orca.setup import OrcaSetup, bots
from lingo_loop.installation import apply, make_plan
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import system_clock
from lingo_loop.teaching import fixed_copy
from tests.lingo_loop.fakes import FakeHostCommands, FakeOrca
from tests.lingo_loop.histories import claude_history
from tests.lingo_loop.memory import test_database

ESC, CTRL_C, ENTER, DOWN = "\x1b", "\x03", "\r", "\x1b[B"
YES = ["bot", "install", "--yes"]
PROGRAM = Path("/opt/lingo loop/bin/tutor")
CHOICE = [["bot", "list", "--json"]]
ZONE_LINE = (
    "Time zone: Etc/UTC. The bot writes first around 08:00. "
    "If this is wrong, tell your teacher your city or a better hour."
)
LAST_STEPS = [
    "Last step: start a new chat with your bot in Orca and write 'hi'. "
    "After that it can write to you first.",
    "Do this in the Home Chat of the bot: send /clear there first, which starts a new one.",
]
TELEGRAM_STEP = (
    "Want it in Telegram too? Connect Telegram in the bot settings, turn topics off, "
    "and run this command again."
)
TELEGRAM_NOTICE = "Messages in that chat go through Telegram, also when the teacher quotes your earlier sentences."


def make_folder(home: Path, id: str, name: str) -> Path:
    path = home / ".orca" / "bots" / id
    path.mkdir(parents=True)
    (path / "bot.json").write_text(json.dumps({"id": id, "name": name}), encoding="utf-8")
    (path / "SOUL.md").write_text("Old purpose", encoding="utf-8")
    return path


def install_bot(computer: FakeHostCommands, program: Path) -> None:
    """Do the work of `tutor bot install` with no command."""
    (teacher,) = bots(computer)
    host, folder = OrcaSetup(teacher), current_folder()
    plan = make_plan(folder, [host], computer, program, take_over=True)
    apply(plan, system_clock, "UTC")
    host.finish(folder, program, computer)


@pytest.fixture
def orca(home: Path) -> FakeOrca:
    make_folder(home, "bot-1", "English Teacher")
    return FakeOrca(("bot-1", "English Teacher"))


@pytest.fixture(autouse=True)
def computer(orca: FakeOrca, monkeypatch: pytest.MonkeyPatch) -> FakeHostCommands:
    commands = FakeHostCommands(orca=orca)
    monkeypatch.setattr(bot, "RealHostCommands", lambda: commands)
    monkeypatch.setattr(bot, "tutor_program", lambda: PROGRAM)
    monkeypatch.setattr(plan, "has_terminal", lambda: True)
    monkeypatch.setenv("TZ", "Etc/UTC")
    return commands


Run = Callable[..., Result]


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch) -> Run:
    def call(*args: str, keys: tuple[str, ...] = ()) -> Result:
        pressed = iter(keys)
        monkeypatch.setattr(click, "getchar", lambda: next(pressed))
        return CliRunner().invoke(main, list(args or YES))

    return call


def _files(home: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in home.rglob("*") if path.is_file()}


def _ok(result: Result) -> str:
    assert result.exit_code == 0, result.output
    return result.stdout


def _calls(orca: FakeOrca, command: str) -> list[list[str]]:
    return [call for call in orca.calls if " ".join(call[:2]) == command]


def _refused(home: Path, orca: FakeOrca, run: Run, *args: str) -> str:
    before = _files(home)
    result = run(*YES, *args)
    assert result.exit_code == 1, result.output
    assert _files(home) == before
    assert not current_folder().root.exists()
    assert orca.calls == CHOICE
    return result.stdout


def test_no_orca(home: Path, computer: FakeHostCommands, run: Run) -> None:
    computer.orca = None
    before = _files(home)
    result = run()
    assert result.exit_code == 1
    assert result.stdout == (
        "Orca is not on this computer. Nothing was changed. "
        "Your lessons in the other apps work without it.\n"
    )
    assert _files(home) == before and not current_folder().root.exists()


def test_orca_does_not_answer(home: Path, orca: FakeOrca, run: Run) -> None:
    orca.answers = False
    assert _refused(home, orca, run) == "The command `orca-ide` failed.\nRun it in a terminal.\n"


def test_no_bot(home: Path, orca: FakeOrca, run: Run) -> None:
    orca.bots = []
    out = _refused(home, orca, run)
    assert 'no bot with the name "English Teacher"' in out
    for line in (
        "In the Orca app, select + in the section Bots, then New bot.",
        "Give it the name English Teacher and select the agent Claude Code.",
        "Select Create, then run `tutor bot install` again.",
        "When an agent in Orca makes the bot for you, accept its card first.",
    ):
        assert line in out


def _elsewhere(orca: FakeOrca) -> None:
    orca.clients = [{"name": "other", "bots": [{"id": "bot-1", "name": "English Teacher"}]}]
    orca.bots = []


def _two(orca: FakeOrca) -> None:
    orca.bots.append(orca.bots[0] | {"id": "bot-2"})
    make_folder(Path.home(), "bot-2", "English Teacher")


def _two_capitals(orca: FakeOrca) -> None:
    _two(orca)
    orca.bots[1]["name"] = "english teacher"


def _not_claude(orca: FakeOrca) -> None:
    orca.bots[0]["agent"] = "codex"


@pytest.mark.parametrize(
    "change, args, why",
    [
        (_elsewhere, (), 'There is no bot with the name "English Teacher" on this computer.'),
        (_two, (), 'two bots have the name "English Teacher"'),
        (_two_capitals, (), 'two bots have the name "English Teacher"'),
        (_not_claude, (), "does not run on Claude Code"),
        (None, ("--bot", "lingo-loop"), "is the developer bot"),
        (None, ("--bot", "Lingo-Loop"), "is the developer bot"),
    ],
    ids=["elsewhere", "two", "two_capitals", "not_claude", "developer", "developer_capitals"],
)
def test_a_bot_that_is_refused(
    home: Path,
    orca: FakeOrca,
    run: Run,
    change: Callable[[FakeOrca], None] | None,
    args: tuple[str, ...],
    why: str,
) -> None:
    if change:
        change(orca)
    assert why in _refused(home, orca, run, *args)


def _stored() -> object:
    return json.loads(current_folder().bot.read_bytes())["id"]


def test_another_name(home: Path, orca: FakeOrca, run: Run) -> None:
    folder = make_folder(home, "bot-2", "Ms Reed")
    orca.bots = FakeOrca(("bot-2", "Ms Reed")).bots
    _ok(run(*YES, "--bot", "Ms Reed"))
    assert _stored() == "bot-2"
    assert (folder / "SOUL.md").read_text(encoding="utf-8") != "Old purpose"


def test_the_id_wins(home: Path, orca: FakeOrca, run: Run) -> None:
    _ok(run())
    orca.bots[0]["name"] = "Ms Reed"
    soul = home / ".orca" / "bots" / "bot-1" / "SOUL.md"
    soul.write_text("changed", encoding="utf-8")
    assert "I set up the bot Ms Reed." in _ok(run())
    assert soul.read_text(encoding="utf-8") != "changed"


def test_a_second_bot_is_refused(home: Path, orca: FakeOrca, run: Run) -> None:
    _ok(run())
    make_folder(home, "bot-2", "Ms Reed")
    orca.bots += FakeOrca(("bot-2", "Ms Reed")).bots
    before = _files(home)
    orca.calls.clear()
    result = run(*YES, "--bot", "Ms Reed")
    assert result.exit_code == 1
    assert '"English Teacher"' in result.stdout
    assert _files(home) == before and orca.calls == CHOICE
    del orca.bots[0]
    _ok(run(*YES, "--bot", "Ms Reed"))
    assert _stored() == "bot-2"


def test_the_plan_and_one_question(home: Path, run: Run) -> None:
    out = _ok(run("bot", "install", keys=(DOWN, ENTER)))
    assert out.count("Do you want to apply this plan?\n  > No") == 1
    plan = out[: out.index("Do you want to apply this plan?")]
    assert "English Teacher" in plan
    folder = home / ".orca" / "bots" / "bot-1"
    for path in (
        current_folder().memory,
        current_folder().bot,
        folder / "SOUL.md",
        folder / ".claude/agents/teacher.md",
        folder / ".claude/settings.local.json",
        folder / ".mcp.json",
    ):
        assert f"  {path}\n" in plan
    assert plan.count("are kept on this computer") == 1
    assert out.count("are kept on this computer") == 1


@pytest.mark.parametrize("keys", [(ENTER,), (ESC,), (CTRL_C,)], ids=["no", "esc", "ctrl_c"])
def test_a_stop_changes_nothing(
    home: Path, orca: FakeOrca, run: Run, keys: tuple[str, ...]
) -> None:
    before = _files(home)
    result = run("bot", "install", keys=keys)
    assert result.exit_code == 1
    assert "Traceback" not in result.output
    assert _files(home) == before and orca.calls == CHOICE


@pytest.mark.parametrize("terminal, args", [(False, ()), (True, ("--json",))])
def test_no_terminal_and_no_yes(
    home: Path,
    orca: FakeOrca,
    run: Run,
    monkeypatch: pytest.MonkeyPatch,
    terminal: bool,
    args: tuple[str, ...],
) -> None:
    monkeypatch.setattr(plan, "has_terminal", lambda: terminal)
    before = _files(home)
    result = run("bot", "install", *args)
    assert result.exit_code == 1
    assert "Nothing was changed, because this command cannot ask you here." in result.stdout
    assert "tutor bot install --yes" in result.stdout
    assert _files(home) == before and orca.calls == []


def test_the_automation_is_made(
    home: Path, orca: FakeOrca, run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LINGO_LOOP_HOME", str(home / "Ann's lingo loop"))
    _ok(run())
    (call,) = _calls(orca, "automations create")
    command = call[call.index("--precheck") + 1]
    assert call[2:] == [
        "--name", "lingo-loop opener",
        "--bot", "English Teacher",
        "--runs-in", "chat",
        "--results-to", "chat",
        "--trigger", "0 * * * *",
        "--precheck", command,
        "--precheck-timeout", "10",
        "--prompt", fixed_copy("opener_prompt"),
        "--json",
    ]  # fmt: skip
    folder = str(current_folder().root)
    assert shlex.split(command) == [str(PROGRAM), "nudge", "check", "--folder", folder]


def test_telegram_comes_later(orca: FakeOrca, run: Run) -> None:
    _ok(run())
    orca.bots[0]["linked"] = ["Telegram @invented"]
    _ok(run())
    (edit,) = _calls(orca, "automations edit")
    assert edit[2:] == ["automation-1", "--results-to", "owner", "--json"]
    assert len(orca.automations) == 1
    orca.calls.clear()
    _ok(run())
    assert not _calls(orca, "automations edit") and not _calls(orca, "automations create")


def test_an_automation_that_is_turned_off(orca: FakeOrca, run: Run) -> None:
    _ok(run())
    orca.automations[0]["enabled"] = False
    out = _ok(run())
    assert "3. The automation of the bot is turned off. Turn it on in Orca." in out


def test_the_name_of_the_bot_in_other_letters(orca: FakeOrca, run: Run) -> None:
    orca.bots[0]["name"] = "english teacher"
    assert "I set up the bot english teacher." in _ok(run())
    assert _calls(orca, "bot set")[0][3] == "english teacher"


def test_an_automation_of_another_bot_stays(orca: FakeOrca, run: Run) -> None:
    other = {"id": "other", "name": "lingo-loop opener", "bot": {"botId": "bot-9"}}
    orca.automations.append(dict(other))
    _ok(run())
    assert orca.automations[0] == other
    assert len(orca.automations) == 2


def test_the_model_is_set(orca: FakeOrca, run: Run) -> None:
    out = _ok(run())
    assert _calls(orca, "bot set") == [
        ["bot", "set", "--bot", "English Teacher", "--model", "claude-sonnet-5-6",
         "--effort", "medium"]
    ]  # fmt: skip
    assert "claude-sonnet-5-6" not in out


def test_the_model_is_refused(orca: FakeOrca, run: Run) -> None:
    orca.refuses = {"bot set"}
    out = _ok(run())
    assert "3. Orca did not set the model." in out
    assert "claude-sonnet-5-6" in out and "effort medium" in out
    assert len(orca.automations) == 1


def test_a_stop_before_the_automation(home: Path, orca: FakeOrca, run: Run) -> None:
    orca.refuses = {"automations create"}
    result = run()
    assert result.exit_code == 1
    assert "The bot cannot write first yet" in result.stdout
    assert "Run `tutor bot install` again." in result.stdout
    assert "I wrote these files:" in result.stdout
    assert str(home / ".orca/bots/bot-1/SOUL.md.old") in result.stdout
    assert "are kept on this computer" in result.stdout
    orca.refuses = set()
    _ok(run())
    assert len(orca.automations) == 1


def test_the_lines_for_the_person(home: Path, run: Run) -> None:
    lines = _ok(run()).splitlines()
    assert lines[0] == "I set up the bot English Teacher."
    written = f"  {home / '.orca/bots/bot-1/SOUL.md'}"
    steps = [
        '1. Share the bot with nobody: leave "Who can ask" in its settings empty.',
        '2. Turn off "Look around" and "Memory upkeep" in its settings.',
        *LAST_STEPS,
        TELEGRAM_STEP,
    ]
    zone = ZONE_LINE.replace("08:00", "18:00")
    places = [lines.index(line) for line in (written, zone, *steps)]
    assert places == sorted(places)
    assert TELEGRAM_NOTICE not in lines


def test_the_lines_with_telegram(orca: FakeOrca, run: Run) -> None:
    orca.bots[0]["linked"] = ["Telegram @invented"]
    lines = _ok(run()).splitlines()
    assert TELEGRAM_NOTICE in lines and TELEGRAM_STEP not in lines
    assert "Send /clear in the Telegram chat too, because an old chat keeps the old rules." in lines
    assert orca.automations[0]["bot"] == {
        "botId": "bot-1",
        "runsIn": "chat",
        "resultsTo": "owner",
    }


def _set(name: str, value: str) -> None:
    test_database.query(
        current_folder().memory,
        "INSERT INTO settings (name, value, updated_at)"
        f" VALUES ('{name}', '{value}', '2026-03-01T09:00:00.000000Z')",
    )


def test_the_line_of_the_time_is_from_the_memory(run: Run) -> None:
    _ok(run())
    _set("opener_hour", "08:00")
    assert ZONE_LINE in _ok(run()).splitlines()


def test_a_second_install_keeps_the_wishes(run: Run) -> None:
    _ok(run())
    _set("opener_hour", "07:00")
    _set("openers", "off")
    out = _ok(run())
    assert "around 07:00" in out and "Each file was up to date." in out
    sql = "SELECT name, value FROM settings WHERE name IN ('opener_hour', 'openers') ORDER BY name"
    assert test_database.query(current_folder().memory, sql) == [
        ("opener_hour", "07:00"),
        ("openers", "off"),
    ]


def test_the_memory_is_made(home: Path, run: Run) -> None:
    claude_history(home / ".claude", *(f"I am here since {n} days." for n in range(12)))
    found = json.loads(_ok(run(*YES, "--json")))
    assert found["ok"] is True
    assert any("are kept on this computer" in line for line in cast("list[str]", found["details"]))
    sql = "SELECT value FROM settings WHERE name = 'import_counts'"
    ((value,),) = test_database.query(current_folder().memory, sql)
    assert json.loads(str(value))["sources"] == {"claude_code": 12}
    assert test_database.query(current_folder().memory, "SELECT count(*) FROM messages") == [(0,)]
