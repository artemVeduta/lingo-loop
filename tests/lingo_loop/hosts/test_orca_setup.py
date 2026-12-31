from __future__ import annotations

import json
import shlex
from pathlib import Path

import pytest

from lingo_loop.errors import TutorError
from lingo_loop.hosts.claude_code import setup as claude_code
from lingo_loop.hosts.orca import setup as orca
from lingo_loop.hosts.orca.events import OPENER_MARK
from lingo_loop.hosts.orca.setup import Bot, OrcaSetup, bots, orca_program
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import Plan, apply, make_plan
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import system_clock
from lingo_loop.teaching import fixed_copy, teaching_text
from tests.lingo_loop.fakes import FakeHostCommands, FakeOrca

PROGRAM = Path("/opt/lingo loop/bin/tutor")
OF_ORCA = ("AGENTS.md", "CLAUDE.md", "MEMORY.md", "bot.json")
OF_US = ("SOUL.md", ".claude/agents/teacher.md", ".claude/settings.local.json", ".mcp.json")


@pytest.fixture
def bot_folder(home: Path) -> Path:
    path = home / ".orca" / "bots" / "english-teacher"
    path.mkdir(parents=True)
    (path / "bot.json").write_text(
        '{"id": "bot-1", "name": "English Teacher", "agent": "claude"}', encoding="utf-8"
    )
    for name in ("AGENTS.md", "CLAUDE.md", "MEMORY.md"):
        (path / name).write_text(f"Orca wrote {name}.\n", encoding="utf-8")
    (path / "SOUL.md").write_text("Old purpose", encoding="utf-8")
    return path


@pytest.fixture
def computer(bot_folder: Path) -> FakeHostCommands:
    return FakeHostCommands(orca=FakeOrca(("bot-1", "English Teacher")))


def _plan(computer: FakeHostCommands, *, take_over: bool = True) -> Plan:
    (bot,) = bots(computer)
    setups = [OrcaSetup(bot)]
    return make_plan(current_folder(), setups, computer, PROGRAM, take_over=take_over)


def _install(computer: FakeHostCommands) -> None:
    apply(_plan(computer), system_clock, "UTC")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_files_of_the_bot(bot_folder: Path, computer: FakeHostCommands) -> None:
    before = {name: (bot_folder / name).read_bytes() for name in OF_ORCA}
    (host,) = _plan(computer).hosts
    learner = current_folder()
    made = [bot_folder / name for name in OF_US] + [learner.bot]
    assert [file.path for file in host.files] == made
    _install(computer)
    assert json.loads(_read(learner.bot)) == {"id": "bot-1"}
    assert {name: (bot_folder / name).read_bytes() for name in OF_ORCA} == before


def test_one_copy_of_the_text(bot_folder: Path, computer: FakeHostCommands) -> None:
    _install(computer)
    folder = str(current_folder().root)
    soul = _read(bot_folder / "SOUL.md")
    assert soul == teaching_text().replace("{folder}", folder).replace("{host}", "Orca")
    front, body = _read(bot_folder / ".claude/agents/teacher.md").split("\n---\n", 1)
    tools = ", ".join(
        f"mcp__tutor__{name}" for name in ("remember", "recall", "forget", "import_messages")
    )
    assert f"tools: {tools}" in front.splitlines()
    comment, sentence = [line for line in body.splitlines() if line]
    assert comment.startswith("<!--")
    assert "`SOUL.md`" in sentence and sentence.count(". ") == 0 and sentence.endswith(".")
    assert not {line for line in soul.splitlines() if line} & set(body.splitlines())


def test_the_settings_of_the_bot(
    home: Path, bot_folder: Path, computer: FakeHostCommands
) -> None:
    _install(computer)
    learner = str(current_folder().root)
    settings = json.loads(_read(bot_folder / ".claude/settings.local.json"))
    for groups in settings["hooks"].values():
        args = shlex.split(groups[0]["hooks"][0]["command"])
        assert args[0] == str(PROGRAM)
        assert args[-4:] == ["--host", "orca", "--folder", learner]
    server = json.loads(_read(bot_folder / ".mcp.json"))["mcpServers"]["tutor"]
    assert server["args"] == ["mcp", "--host", "orca", "--folder", learner]
    rules = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md", ".claude/rules/**")
    above = [str(parent / rule) for parent in bot_folder.parents for rule in rules]
    assert settings["claudeMdExcludes"][2:] == above
    assert str(bot_folder / "CLAUDE.md") not in settings["claudeMdExcludes"]
    assert (settings["model"], settings["effortLevel"]) == ("claude-sonnet-5-6", "medium")
    assert settings["agent"] == "teacher"
    assert settings["enabledPlugins"] == {"coding@market": False}


def test_a_plugin_that_is_gone_stays_off(bot_folder: Path, computer: FakeHostCommands) -> None:
    computer.plugins = ("a@m", "b@m")
    _install(computer)
    computer.plugins = ("a@m",)
    assert _plan(computer).hosts[0].state == "installed"


def test_the_first_install_keeps_the_old_text(
    bot_folder: Path, computer: FakeHostCommands
) -> None:
    (blocked,) = _plan(computer, take_over=False).hosts
    assert blocked.blocked is not None and str(bot_folder / "SOUL.md") in blocked.blocked.summary
    assert blocked.files == []
    _install(computer)
    assert _read(bot_folder / "SOUL.md.old") == "Old purpose"


def test_the_stored_id_gives_the_bot(bot_folder: Path, computer: FakeHostCommands) -> None:
    _install(computer)
    assert computer.orca
    computer.orca.bots[0]["name"] = "Ms Reed"
    plan = make_plan(current_folder(), [HOSTS["orca"]], computer, PROGRAM)
    assert plan.hosts[0].state == "installed"


def test_a_changed_rule_comes_into_each_file(
    bot_folder: Path, computer: FakeHostCommands, monkeypatch: pytest.MonkeyPatch
) -> None:
    for module in (claude_code, orca):
        monkeypatch.setattr(module, "teaching_text", lambda: "A new rule.\n")
    _install(computer)
    hosts = [HOSTS["claude_code"]]
    apply(make_plan(current_folder(), hosts, computer, PROGRAM), system_clock, "UTC")
    assert "A new rule." in _read(current_folder().root / ".claude/agents/teacher.md")
    assert _read(bot_folder / "SOUL.md") == "A new rule.\n"


def test_bots(home: Path, bot_folder: Path, computer: FakeHostCommands) -> None:
    assert computer.orca
    computer.orca.clients = [
        {"name": "other", "onClient": True, "bots": [{"id": "bot-9", "name": "Far"}]}
    ]
    assert bots(computer) == [Bot("bot-1", "English Teacher", "claude", bot_folder, False)]
    computer.orca.bots[0]["linked"] = ["Telegram @invented"]
    assert bots(computer)[0].telegram


@pytest.mark.parametrize(
    "output",
    [
        "not JSON",
        "[]",
        '{"result": {}}',
        '{"result": {"bots": [{}]}}',
        '{"result": {"bots": 1}}',
    ],
)
def test_orca_does_not_answer(output: str) -> None:
    class Strange(FakeHostCommands):
        def run(self, args: list[str], cwd: Path | None = None) -> str:
            return output

    silent = FakeOrca()
    silent.answers = False
    for commands in (FakeHostCommands(orca=silent), Strange(orca=FakeOrca())):
        with pytest.raises(TutorError) as error:
            bots(commands)
        assert error.value.action


def test_the_program_of_orca() -> None:
    assert orca_program(FakeHostCommands(programs=("orca", "orca-ide"))) == "orca-ide"
    assert orca_program(FakeHostCommands(programs=("orca",))) == "orca"
    assert orca_program(FakeHostCommands()) is None


def test_find(home: Path, bot_folder: Path, computer: FakeHostCommands) -> None:
    folder = current_folder()
    assert not HOSTS["orca"].included(folder)
    assert not HOSTS["orca"].find(folder, computer)
    _install(computer)
    assert HOSTS["orca"].included(folder)
    assert HOSTS["orca"].find(folder, computer)
    assert not HOSTS["orca"].find(folder, FakeHostCommands())
    assert computer.orca
    computer.orca.answers = False
    assert not HOSTS["orca"].find(folder, computer)
    computer.orca.answers = True
    computer.orca.bots = []
    assert not HOSTS["orca"].find(folder, computer)


@pytest.mark.parametrize("text", ["{", "[]", "{}"])
def test_a_damaged_id_file(home: Path, computer: FakeHostCommands, text: str) -> None:
    folder = LearnerFolder(home / "lingo-loop")
    folder.root.mkdir()
    folder.bot.write_text(text, encoding="utf-8")
    assert not HOSTS["orca"].find(folder, computer)


def test_the_opener_prompt_has_the_mark() -> None:
    assert fixed_copy("opener_prompt").startswith(OPENER_MARK)
