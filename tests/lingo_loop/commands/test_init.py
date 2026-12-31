from __future__ import annotations

import json
import re
import shlex
import shutil
import tomllib
from collections.abc import Callable
from pathlib import Path

import click
import pytest
from click.testing import CliRunner, Result
from ruamel.yaml import YAML

from lingo_loop import teaching
from lingo_loop.cli import main
from lingo_loop.commands import doctor, init, plan
from lingo_loop.errors import TutorError
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import tutor_program
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import database
from lingo_loop.terminal.menu import KEY_LINE
from tests.lingo_loop.commands.test_bot import install_bot, make_folder
from tests.lingo_loop.fakes import HERMES_TOOLSETS, FakeHostCommands, FakeHostSetup, FakeOrca
from tests.lingo_loop.histories import claude_history, codex_session
from tests.lingo_loop.memory import test_database
from tests.lingo_loop.old_releases import write_old
from tests.lingo_loop.test_hook import fixture, hook
from tests.lingo_loop.test_old_skills import with_mode

DOWN, ESC, ENTER, CTRL_C = "\x1b[B", "\x1b", "\r", "\x03"
YES = ["init", "--provider", "claude_code", "--yes"]
NO_HOST = (
    "I found no supported app on this computer.\n"
    "Install Claude Code, Codex, Hermes or OpenClaw, then run `tutor init` again.\n"
)

Computer = Callable[..., FakeHostCommands]


@pytest.fixture(autouse=True)
def computer(monkeypatch: pytest.MonkeyPatch) -> Computer:
    """Give the command a computer with a terminal and the fake programs."""

    def has(**facts: object) -> FakeHostCommands:
        fake = FakeHostCommands(**facts)  # pyright: ignore[reportArgumentType]
        monkeypatch.setattr(init, "RealHostCommands", lambda: fake)
        return fake

    has()
    monkeypatch.setattr(plan, "has_terminal", lambda: True)
    return has


def _run(monkeypatch: pytest.MonkeyPatch, *keys: str, args: list[str] | None = None) -> Result:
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
    "terminal, args, names",
    [
        (False, ["init"], "claude_code"),
        (False, ["init", "--provider", "claude_code"], "claude_code"),
        (False, ["init", "--yes"], "claude_code"),
        (True, ["init", "--json"], "claude_code"),
        (False, ["init", "--provider", "codex"], "codex"),
        (False, ["init", "--provider", "codex", "--provider", "hermes"], "codex hermes"),
    ],
)
def test_no_terminal_and_no_yes(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    computer: Computer,
    terminal: bool,
    args: list[str],
    names: str,
) -> None:
    computer(programs=("claude", "codex"), hermes=True)
    monkeypatch.setattr(plan, "has_terminal", lambda: terminal)
    result = _run(monkeypatch, args=args)
    assert result.exit_code == 1
    asked = " ".join(f"--provider {name}" for name in names.split())
    assert f"tutor init {asked} --yes" in result.stdout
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


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (_silent, "The command `orca-ide` failed"),
        (_damaged, "The bot of the teacher is not in Orca."),
        (_gone, "The bot of the teacher is not in Orca."),
    ],
)
def test_orca_does_not_answer(
    installed: Path,
    orca: FakeOrca,
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[FakeOrca], None],
    reason: str,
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
    menu = next(line for line in lines if "Your Orca bot" in line)
    assert f"cannot be used: {reason}" in menu
    assert "not found on this computer" not in menu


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


NEW_HOSTS = ("codex", "hermes", "openclaw")
PROFILE_HOSTS = ("hermes", "openclaw")
READY = "Your teacher is ready. Start a lesson:"
UPDATED = "Everything is up to date."


def _three(computer: Computer) -> FakeHostCommands:
    """Give the command a computer with Codex, Hermes and OpenClaw."""
    return computer(programs=("codex", "openclaw"), hermes=True)


def _of(*hosts: str) -> list[str]:
    return ["init", *(word for host in hosts for word in ("--provider", host)), "--yes"]


def _profile(host: str) -> Path:
    if host == "hermes":
        return Path.home() / ".hermes" / "profiles" / "english-teacher"
    return Path.home() / ".openclaw-english-teacher"


def _soul(host: str) -> Path:
    return _profile(host) / ("SOUL.md" if host == "hermes" else "workspace/SOUL.md")


def _rules(host: str) -> Path:
    return current_folder().root / "AGENTS.md" if host == "codex" else _soul(host)


def _config(host: str) -> Path:
    if host == "codex":
        return current_folder().root / ".codex" / "config.toml"
    return _profile(host) / ("config.yaml" if host == "hermes" else "openclaw.json")


def _read(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".toml":
        return tomllib.loads(text)
    if path.suffix == ".json":
        return json.loads(text)
    return YAML(typ="safe", pure=True).load(text)  # pyright: ignore[reportUnknownMemberType]


def _value(data: object, key: str) -> object:
    for part in key.split("."):
        assert isinstance(data, dict), key
        data = data[part]  # pyright: ignore[reportUnknownVariableType]
    return data  # pyright: ignore[reportUnknownVariableType]


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _files(root: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


def _start(host: str) -> str:
    if host == "codex":
        return f"cd {shlex.quote(str(current_folder().root))} && codex"
    if host == "hermes":
        workspace = shlex.quote(str(_profile(host) / "workspace"))
        return f"hermes -p english-teacher --in {workspace} chat"
    return "openclaw --profile english-teacher chat"


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_the_result_of_each_host(
    monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    _three(computer)
    monkeypatch.setattr(plan, "has_terminal", lambda: False)
    result = _run(monkeypatch, args=_of(host))
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith(f"{READY}\n")
    assert f"\n{_start(host)}\nThen write anything, for example: hi\n" in result.stdout
    assert KEY_LINE not in result.stdout
    assert [h for h in NEW_HOSTS if _rules(h).exists()] == [host]


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_a_changed_rule_comes_into_the_file(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    _three(computer)
    assert _run(monkeypatch, args=_of(host)).exit_code == 0
    changed = _write(home / "teacher.md", "Speak slowly.\n")
    monkeypatch.setattr(teaching, "TEACHER", changed)
    result = _run(monkeypatch, args=_of(host))
    assert result.exit_code == 0, result.output
    assert "Speak slowly." in _rules(host).read_text(encoding="utf-8")


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_a_moved_folder_of_a_host(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    _three(computer)
    assert _run(monkeypatch, args=_of(host)).exit_code == 0
    old = current_folder().root
    new = old.rename(home / "moved")
    monkeypatch.setenv("LINGO_LOOP_HOME", str(new))
    result = _run(monkeypatch, ENTER, args=INIT)
    assert result.exit_code == 0, result.output
    texts = {p: data for p, data in _files(home).items() if p.suffix != ".sqlite3"}
    assert [path for path, data in texts.items() if str(old).encode() in data] == []
    assert str(new) in _config(host).read_text(encoding="utf-8")


def _codex_person() -> Path:
    text = 'model = "my-model"\nmodel_reasoning_effort = "high"\n'
    return _write(Path.home() / ".codex" / "config.toml", f"{text}[features]\nmemories = true\n")


def _hermes_person() -> Path:
    config = {
        "model": {"default": "my-model", "provider": "anthropic"},
        "agent": {"reasoning_effort": "high"},
        "memory": {"memory_enabled": True, "user_profile_enabled": True},
        "skills": {"external_dirs": ["~/.codex/skills"]},
    }
    return _write(_config("hermes"), json.dumps(config))


def _openclaw_person() -> Path:
    defaults = {
        "model": "anthropic/my-model",
        "thinkingDefault": "high",
        "skills": ["tutor-vocab"],
    }
    config = {"agents": {"defaults": defaults}, "plugins": {"slots": {"memory": "memory-core"}}}
    return _write(_config("openclaw"), json.dumps(config))


PERSONS = {
    "codex": (_codex_person, ["model", "model_reasoning_effort"]),
    "hermes": (_hermes_person, ["model.default", "agent.reasoning_effort"]),
    "openclaw": (_openclaw_person, ["agents.defaults.model", "agents.defaults.thinkingDefault"]),
}


def _names(data: object) -> list[str]:
    """Give the name of each key of a config, at each depth."""
    if not isinstance(data, dict):
        return []
    found: dict[str, object] = data  # pyright: ignore[reportUnknownVariableType]
    return [name for key, value in found.items() for name in (key, *_names(value))]


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_no_model_and_no_effort(
    monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    commands = _three(computer)
    make, keys = PERSONS[host]
    person = make()
    mine = [_value(_read(person), key) for key in keys]
    assert _run(monkeypatch, args=_of(host)).exit_code == 0

    assert [_value(_read(person), key) for key in keys] == mine
    folder, program = current_folder(), tutor_program()
    made = HOSTS[host].files(folder, program, commands)
    assert all("my-model" not in file.path.read_text(encoding="utf-8") for file in made)
    configs = HOSTS[host].configs(folder, program, commands)
    set_keys = [key for config in configs for key in _names(dict(config.values))]
    set_keys += [key for config in configs for key in (*config.values, *config.members)]
    for file in made:
        if file.path.suffix in (".toml", ".json"):
            set_keys += _names(_read(file.path))
    assert set_keys
    assert not [k for k in set_keys if re.search("model|effort|reasoning|thinking", k, re.I)]


OFF: dict[str, dict[str, object]] = {
    "codex": {
        "features.memories": False,
        "memories.generate_memories": False,
        "memories.use_memories": False,
        "skills.include_instructions": False,
    },
    "hermes": {
        "memory.memory_enabled": False,
        "memory.user_profile_enabled": False,
        "memory.nudge_interval": 0,
        "agent.disabled_toolsets": HERMES_TOOLSETS,
        "skills.creation_nudge_interval": 0,
        "skills.external_dirs": [],
        "auxiliary.background_review.enabled": False,
        "curator.enabled": False,
    },
    "openclaw": {
        "plugins.slots.memory": "none",
        "agents.defaults.compaction.memoryFlush.enabled": False,
        "agents.defaults.skills": [],
    },
}


@pytest.mark.parametrize("host", NEW_HOSTS)
def test_the_host_memory_and_the_old_skills_are_off(
    monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    _three(computer)
    PERSONS[host][0]()
    result = _run(monkeypatch, args=_of(host))
    assert result.exit_code == 0, result.output
    config = _read(_config(host))
    assert {key: _value(config, key) for key in OFF[host]} == OFF[host]


@pytest.mark.parametrize("host", PROFILE_HOSTS)
def test_no_host_config_in_the_list(
    monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    _three(computer)
    assert _run(monkeypatch, args=_of(host)).exit_code == 0
    assert _config(host).is_file()
    made = json.loads(current_folder().made_files.read_bytes())
    assert made
    assert not [key for key in made if key.endswith(("config.yaml", "openclaw.json"))]


@pytest.mark.parametrize("host", PROFILE_HOSTS)
def test_a_soul_of_the_person(
    monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str
) -> None:
    commands = computer(programs=("codex", "openclaw"), hermes=host == "hermes")
    soul = _write(_soul(host), "My own soul.")
    before = _files(_profile(host))
    result = _run(monkeypatch, ENTER, args=INIT)
    assert result.exit_code == 1, result.output
    assert f"the file {soul} is not from lingo-loop" in result.stdout
    assert _files(_profile(host)) == before
    assert commands.hermes_calls == []
    assert _rules("codex").is_file()
    assert _start("codex") in result.stdout


def test_a_named_app_that_is_absent(monkeypatch: pytest.MonkeyPatch, computer: Computer) -> None:
    computer(programs=("codex",))
    result = _run(monkeypatch, args=_of("codex", "hermes"))
    assert result.exit_code == 1, result.output
    assert _rules("codex").is_file()
    assert result.stdout.splitlines().count("Hermes is not found on this computer.") == 1
    assert "Install Hermes, then run `tutor init` again." in result.stdout
    assert not _profile("hermes").exists()

    result = _run(monkeypatch, args=_of("codex", "hermes"))
    assert result.exit_code == 1, result.output
    assert result.stdout.startswith("Your other apps are up to date.\n")

    result = _run(monkeypatch, args=_of("codex", "hermes", "hermes"))
    assert result.stdout.splitlines().count("Hermes is not found on this computer.") == 1


@pytest.mark.parametrize("variable", ["OPENCLAW_STATE_DIR", "OPENCLAW_CONFIG_PATH"])
def test_a_variable_with_no_own_profile(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer, variable: str
) -> None:
    computer(programs=("codex", "openclaw"))
    config = _write(home / "own" / "openclaw.json", '{"my_key": 1}')
    path = config.parent if variable == "OPENCLAW_STATE_DIR" else config
    monkeypatch.setenv(variable, str(path))

    result = _run(monkeypatch, args=_of("codex", "openclaw"))

    assert result.exit_code == 1, result.output
    assert f"OpenClaw is not set up, because {variable} takes the place" in result.stdout
    assert f"`env -u {variable} tutor init`" in result.stdout
    assert _files(config.parent) == {config: b'{"my_key": 1}'}
    assert not _profile("openclaw").exists()
    assert not (home / ".openclaw").exists()
    assert _rules("codex").is_file()


def test_both_variables_with_no_own_profile(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer
) -> None:
    computer(programs=("openclaw",))
    monkeypatch.setenv("OPENCLAW_STATE_DIR", str(home / "own"))
    monkeypatch.setenv("OPENCLAW_CONFIG_PATH", str(home / "own" / "openclaw.json"))

    result = _run(monkeypatch, args=_of("openclaw"))

    assert result.exit_code == 1, result.output
    assert "OPENCLAW_STATE_DIR and OPENCLAW_CONFIG_PATH take the place" in result.stdout
    assert (
        "Remove the variables for the teacher: run"
        " `env -u OPENCLAW_STATE_DIR -u OPENCLAW_CONFIG_PATH tutor init`"
    ) in result.stdout


def test_a_folder_of_a_user_that_is_not_there(
    monkeypatch: pytest.MonkeyPatch, computer: Computer
) -> None:
    computer(programs=("openclaw",))
    monkeypatch.setenv("OPENCLAW_HOME", "~invented-nobody/x")

    result = _run(monkeypatch, args=_of("openclaw"))

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit), result.exception
    assert result.stdout == (
        "The variable OPENCLAW_HOME names the folder"
        " ~invented-nobody/x, but this computer has no user invented-nobody.\n"
        "Correct the variable OPENCLAW_HOME, then run the command again.\n"
    )


def test_a_folder_that_cannot_be_made_stops_only_its_app(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer
) -> None:
    computer(programs=("codex", "openclaw"))
    # A file in the place of a parent folder stops each user, also root.
    monkeypatch.setenv("OPENCLAW_HOME", str(_write(home / "file", "mine") / "below"))

    result = _run(monkeypatch, args=_of("codex", "openclaw"))

    assert result.exit_code == 1, result.output
    assert isinstance(result.exception, SystemExit), result.exception
    why = "OpenClaw is not set up, because a file could not be written: "
    assert len([line for line in result.stdout.splitlines() if line.startswith(why)]) == 1, (
        result.stdout
    )
    assert "Examine the disk space and the permissions, then run `tutor init` again." in (
        result.stdout
    )
    assert _rules("codex").is_file()
    assert _start("codex") in result.stdout


def test_an_absent_and_a_blocked_app(monkeypatch: pytest.MonkeyPatch, computer: Computer) -> None:
    computer(programs=("codex", "openclaw"))
    soul = _write(_soul("openclaw"), "My own soul.")
    result = _run(monkeypatch, args=_of(*NEW_HOSTS))
    assert result.exit_code == 1, result.output
    lines = result.stdout.splitlines()
    assert len([line for line in lines if "Hermes is not found" in line]) == 1
    assert len([line for line in lines if f"the file {soul} is not from" in line]) == 1
    assert _rules("codex").is_file()


@pytest.mark.parametrize("hosts", [("hermes",), PROFILE_HOSTS], ids=["one", "two"])
def test_each_named_app_is_absent(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    computer: Computer,
    hosts: tuple[str, ...],
) -> None:
    computer(programs=("codex",))
    monkeypatch.setattr(plan, "has_terminal", lambda: False)
    result = _run(monkeypatch, args=_of(*hosts)[:-1])
    assert result.exit_code == 1, result.output
    labels = [HOSTS[host].label for host in hosts]
    assert result.stdout.splitlines() == [
        *(f"{label} is not found on this computer." for label in labels),
        *(f"Install {label}, then run `tutor init` again." for label in labels),
    ]
    assert list(home.iterdir()) == []


def test_a_silent_orca_and_an_absent_app(
    home: Path, installed: Path, orca: FakeOrca, monkeypatch: pytest.MonkeyPatch
) -> None:
    orca.answers = False
    before = _files(home)
    result = _run(monkeypatch, args=_of("orca", "hermes"))
    assert result.exit_code == 1, result.output
    assert result.stdout.splitlines() == [
        "Hermes is not found on this computer.",
        NOT_CHANGED,
        "Install Hermes, then run `tutor init` again.",
    ]
    assert _files(home) == before


def test_nothing_to_change(monkeypatch: pytest.MonkeyPatch, computer: Computer) -> None:
    _three(computer)
    assert _run(monkeypatch, args=_of(*NEW_HOSTS)).exit_code == 0
    result = _run(monkeypatch, ENTER)
    assert result.exit_code == 0, result.output
    starts = "".join(f"{_start(host)}\n" for host in NEW_HOSTS)
    assert result.stdout.endswith(f"{UPDATED}\n{starts}")


@pytest.mark.parametrize("key", [ESC, CTRL_C], ids=["esc", "ctrl_c"])
def test_escape_changes_nothing(
    home: Path, monkeypatch: pytest.MonkeyPatch, computer: Computer, key: str
) -> None:
    commands = _three(computer)
    result = _run(monkeypatch, key)
    assert result.exit_code == 1
    assert all(label in result.stdout for label in ("Codex", "Hermes", "OpenClaw"))
    assert list(home.iterdir()) == []
    assert commands.hermes_calls == []


@pytest.mark.parametrize(
    "host, made",
    [
        ("codex", "AGENTS.md"),
        ("hermes", "SOUL.md"),
        ("hermes", "plugins/lingo-loop/__init__.py"),
        ("openclaw", "workspace/SOUL.md"),
        ("openclaw", "lingo-loop-plugin/index.js"),
    ],
)
def test_a_note_in_a_made_file(
    monkeypatch: pytest.MonkeyPatch, computer: Computer, host: str, made: str
) -> None:
    _three(computer)
    assert _run(monkeypatch, args=_of(host)).exit_code == 0
    path = (current_folder().root if host == "codex" else _profile(host)) / made
    good = path.read_text(encoding="utf-8")
    path.write_text(f"{good}my note\n", encoding="utf-8")
    result = _run(monkeypatch, args=_of(host))
    assert result.exit_code == 0, result.output
    assert path.read_text(encoding="utf-8") == good
    assert len([line for line in result.stdout.splitlines() if f"{path}.old" in line]) == 1
    assert path.with_name(f"{path.name}.old").read_text(encoding="utf-8").endswith("my note\n")


PLAN_GO = "I will remove these old files of lingo-loop 0.1:"
PLAN_STAY = "I will leave this old file, because it was changed, is a link or cannot be read: "
WENT = "I removed these old files of lingo-loop 0.1:"
WRITE = "I will write these files:"
QUESTION = "Do you want to apply this plan?"
SAY_YES = (ENTER, DOWN, ENTER)


def _old(folder: str, app: str = "claude_code", skill: str = "tutor-setup") -> Path:
    """Write one unchanged old skill below a folder of the home."""
    (path,) = write_old(Path.home() / folder, app, "0.1.5", f"skills/{skill}/SKILL.md")
    return path


def _changed_old(skill: str = "tutor-book") -> Path:
    path = _old(".claude", skill=skill)
    path.write_text("my own skill\n", encoding="utf-8")
    return path


def _stays_line(path: Path) -> str:
    return (
        f"I left this old file, because it was changed, is a link or cannot be read: {path}. "
        "Delete it if you do not need it."
    )


def _hidden_line(folder: Path) -> str:
    return f"I cannot look for old files in this folder: {folder}."


def test_the_old_files_of_each_app_go(monkeypatch: pytest.MonkeyPatch) -> None:
    paths = [_old(".claude"), _old(".codex", "codex")]
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    plan, _, done = result.stdout.partition(QUESTION)
    lines = plan.splitlines()
    at = lines.index(PLAN_GO)
    assert lines[at + 1 : at + 3] == [f"  {path}" for path in paths]
    lines = done.splitlines()
    at = lines.index(WENT)
    assert lines[at + 1 : at + 3] == [f"  {path}" for path in paths]
    assert not any(path.exists() for path in paths)


@pytest.mark.parametrize(
    "app, default, variable, value, other",
    [
        ("claude_code", ".claude", "CLAUDE_CONFIG_DIR", "other", "other"),
        ("hermes", ".hermes", "HERMES_HOME", "other/profiles/work", "other/profiles/work"),
        ("openclaw", ".openclaw", "OPENCLAW_HOME", "other", "other/.openclaw"),
    ],
)
def test_the_folder_of_a_variable(
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    app: str,
    default: str,
    variable: str,
    value: str,
    other: str,
) -> None:
    monkeypatch.setenv(variable, str(home / value))
    paths = [_old(default, app), _old(other, app)]
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    assert not any(path.exists() for path in paths)


def test_only_old_files_are_left(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run(monkeypatch, args=YES).exit_code == 0
    path = _old(".claude")
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    assert f"{PLAN_GO}\n  {path}\n{QUESTION}" in result.stdout
    assert WRITE not in result.stdout
    assert READY in result.stdout
    assert not path.exists()


@pytest.mark.parametrize("keys", [(ENTER, ENTER), (ENTER, ESC)], ids=["no", "escape"])
def test_a_stop_removes_nothing(monkeypatch: pytest.MonkeyPatch, keys: tuple[str, ...]) -> None:
    paths = write_old(Path.home() / ".claude", "claude_code", "0.1.5", "skills/")
    result = _run(monkeypatch, *keys)
    assert result.exit_code == 1
    assert PLAN_GO in result.stdout
    assert all(path.exists() for path in paths)


@pytest.mark.parametrize(
    "programs, keys",
    [((), ()), (("claude",), (" ", ENTER, ESC))],
    ids=["no_app", "none_selected"],
)
def test_no_app_removes_nothing(
    monkeypatch: pytest.MonkeyPatch,
    computer: Computer,
    programs: tuple[str, ...],
    keys: tuple[str, ...],
) -> None:
    computer(programs=programs)
    path = _old(".claude")
    result = _run(monkeypatch, *keys)
    assert result.exit_code == 1, result.output
    assert str(path) not in result.stdout
    assert path.exists()


@pytest.mark.parametrize("fault", ["files_fail", "prepare_fails"])
def test_each_app_blocked_removes_nothing(
    fake: FakeHostSetup, computer: Computer, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    computer(programs=())
    setattr(fake, fault, True)
    path = _old(".claude")
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 1, result.output
    assert WENT not in result.stdout
    assert path.exists()


def test_the_json_names_each_old_file(monkeypatch: pytest.MonkeyPatch) -> None:
    path, changed = _old(".claude"), _changed_old()
    result = _run(monkeypatch, args=[*YES, "--json"])
    assert result.exit_code == 0, result.output
    details = json.loads(result.stdout)["details"]
    assert f"  {path}" in details
    assert details.count(_stays_line(changed)) == 1
    assert not path.exists() and changed.exists()


def test_a_file_that_changes_at_the_question_stays(monkeypatch: pytest.MonkeyPatch) -> None:
    path, changed = _old(".claude"), _changed_old()

    def yes_after_an_edit(lines: list[str]) -> bool:
        assert f"{PLAN_STAY}{changed}" in lines
        path.write_text("an edit\n", encoding="utf-8")
        return True

    monkeypatch.setattr(init, "approves", yes_after_an_edit)
    result = _run(monkeypatch, ENTER)
    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert [lines.count(_stays_line(p)) for p in (path, changed)] == [1, 1]
    assert WENT not in lines
    assert path.exists()


def test_a_file_that_cannot_go_does_not_stop_the_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    stuck, path = _old(".claude"), _old(".claude", skill="tutor-book")
    unlink = Path.unlink

    # A patch and not the rights of the folder, because they do not stop root.
    def refuses(self: Path, missing_ok: bool = False) -> None:
        if self == stuck:
            raise PermissionError("no right")
        unlink(self, missing_ok)

    monkeypatch.setattr(Path, "unlink", refuses)
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    line = f"I could not remove this old file: {stuck} (no right). Delete it yourself."
    assert line in result.stdout.splitlines()
    assert stuck.exists() and not path.exists()
    assert current_folder().memory.exists()
    again = _run(monkeypatch, args=YES)
    assert "Each file is up to date." in again.stdout and UPDATED not in again.stdout


def test_no_old_file_gives_no_line(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    assert not re.search(r"\bold\b", result.stdout.replace(str(home), ""))


def test_a_changed_old_file_is_left(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run(monkeypatch, args=YES).exit_code == 0
    changed = _changed_old()
    result = _run(monkeypatch, ENTER)
    assert result.exit_code == 0, result.output
    assert QUESTION not in result.stdout
    start = f"cd {current_folder().root} && claude"
    assert result.stdout.endswith(f"{UPDATED}\n{start}\n{_stays_line(changed)}\n")
    assert changed.exists()


def test_a_closed_folder_has_one_line(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _run(monkeypatch, args=YES).exit_code == 0
    folder = home / ".codex"
    folder.mkdir()
    with with_mode(folder, 0o000):
        result = _run(monkeypatch, args=YES)
    assert result.exit_code == 0, result.output
    assert UPDATED in result.stdout
    assert result.stdout.splitlines().count(_hidden_line(folder)) == 1
    assert "this old file" not in result.stdout


def test_the_plan_names_a_closed_folder(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, folder = _old(".claude"), home / ".codex"
    folder.mkdir()
    with with_mode(folder, 0o000):
        result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    plan, _, done = result.stdout.partition(QUESTION)
    assert [part.splitlines().count(_hidden_line(folder)) for part in (plan, done)] == [1, 1]
    assert not path.exists()


def test_an_old_file_that_cannot_be_read(monkeypatch: pytest.MonkeyPatch) -> None:
    path = _old(".claude", skill="tutor-book")
    with with_mode(path, 0o000):
        result = _run(monkeypatch, args=YES)
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines().count(_stays_line(path)) == 1
    assert path.exists()


@pytest.mark.parametrize("step", ["find_messages", "find_old_history"])
def test_a_later_fault_removes_no_old_file(monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    module = plan if step == "find_messages" else init
    path = _old(".claude")

    def fails(*_: object) -> None:
        raise TutorError("The step failed.", "Run it again.")

    monkeypatch.setattr(module, step, fails)
    result = _run(monkeypatch, args=YES)
    assert result.exit_code == 1
    assert "The step failed." in result.output
    assert path.exists()


def test_the_old_data_stays(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    kept = [
        _write(home / ".local" / "state" / "language-tutor" / "history.sqlite3", "a history"),
        _write(home / ".config" / "language-tutor" / "profile.yaml", "level_target: B1\n"),
        _write(home / ".config" / "language-tutor" / "preferences.yaml", "tone: calm\n"),
        _write(
            home / ".claude" / "plugins" / "installed_plugins.json",
            '{"plugins": {"lingo-loop@lingo-loop": []}}',
        ),
    ]
    before = [path.read_bytes() for path in kept]
    path = _old(".claude")
    result = _run(monkeypatch, *SAY_YES)
    assert result.exit_code == 0, result.output
    assert not path.exists()
    assert [path.read_bytes() for path in kept] == before
