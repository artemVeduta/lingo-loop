from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import init
from lingo_loop.doctor import run_checks
from lingo_loop.errors import RUN_INIT
from lingo_loop.hosts import openclaw
from lingo_loop.hosts.base import Check
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import tutor_program
from lingo_loop.learner_folder import current_folder
from lingo_loop.teaching import teaching_text
from tests.lingo_loop.fakes import FakeHostCommands

PLUGIN_SOURCE = Path(openclaw.__file__).parent / "plugin"
PLUGIN_FILES = ["index.js", "openclaw.plugin.json", "package.json"]
ARGS = ["init", "--provider", "openclaw", "--yes"]
START = "openclaw --profile english-teacher chat"
MODEL_STEP = (
    "This profile has no model yet. Run this one time: "
    "openclaw --profile english-teacher configure"
)


@pytest.fixture
def computer(monkeypatch: pytest.MonkeyPatch) -> FakeHostCommands:
    fake = FakeHostCommands(programs=("openclaw",))
    monkeypatch.setattr(init, "RealHostCommands", lambda: fake)
    return fake


@pytest.fixture
def profile(home: Path) -> Path:
    return home / ".openclaw-english-teacher"


def _init() -> Result:
    result = CliRunner().invoke(main, ARGS)
    assert result.exit_code == 0, result.output
    return result


def _load(profile: Path) -> dict[str, Any]:
    return json.loads((profile / "openclaw.json").read_text(encoding="utf-8"))


def _dump(profile: Path, data: object) -> None:
    profile.mkdir(exist_ok=True)
    (profile / "openclaw.json").write_text(json.dumps(data), encoding="utf-8")


def _checks(computer: FakeHostCommands) -> list[Check]:
    return HOSTS["openclaw"].checks(current_folder(), tutor_program(), computer)


def test_the_made_files(computer: FakeHostCommands, home: Path, profile: Path) -> None:
    default = home / ".openclaw"
    default.mkdir()
    (default / "openclaw.json").write_text('{"my_key": 1}', encoding="utf-8")

    _init()

    folder = current_folder()
    text = teaching_text().replace("{folder}", str(folder.root)).replace("{host}", "OpenClaw")
    assert (profile / "workspace" / "SOUL.md").read_text(encoding="utf-8") == text
    made = profile / "lingo-loop-plugin"
    assert sorted(path.name for path in made.iterdir()) == PLUGIN_FILES
    for name in PLUGIN_FILES:
        assert (made / name).read_bytes() == (PLUGIN_SOURCE / name).read_bytes()
    assert {p.name: p.read_text(encoding="utf-8") for p in default.iterdir()} == {
        "openclaw.json": '{"my_key": 1}'
    }


def test_the_profile_is_private(computer: FakeHostCommands, profile: Path) -> None:
    _init()

    assert profile.stat().st_mode & 0o777 == 0o700


def test_a_profile_that_is_there_keeps_its_mode(
    computer: FakeHostCommands, profile: Path
) -> None:
    profile.mkdir()
    profile.chmod(0o755)

    _init()

    assert profile.stat().st_mode & 0o777 == 0o755


def test_the_install_in_another_home(
    computer: FakeHostCommands, home: Path, profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = home / "service"
    monkeypatch.setenv("OPENCLAW_HOME", str(other))

    _init()

    made = other / ".openclaw-english-teacher"
    assert (made / "workspace" / "SOUL.md").is_file()
    assert not profile.exists()
    assert _load(made)["mcp"]["servers"]["tutor"]["env"] == {"OPENCLAW_HOME": str(other)}
    assert all(check.ok for check in run_checks(current_folder(), computer, tutor_program()))


def test_the_moved_folders_of_the_other_apps(
    computer: FakeHostCommands, home: Path, profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CODEX_HOME", str(home / "cx"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "~/cl")

    _init()

    assert _load(profile)["mcp"]["servers"]["tutor"]["env"] == {
        "CODEX_HOME": str(home / "cx"),
        "CLAUDE_CONFIG_DIR": str(home / "cl"),
    }


def test_our_keys(computer: FakeHostCommands, profile: Path) -> None:
    folder = current_folder()
    program = Path("/opt/bin/tutor")
    (config,) = HOSTS["openclaw"].configs(folder, program, computer)
    assert config.path == profile / "openclaw.json"
    assert config.form == "json"
    args = ["mcp", "--host", "openclaw", "--folder", str(folder.root)]
    assert config.values == {
        "agents.defaults.workspace": str(profile / "workspace"),
        "agents.defaults.skipBootstrap": True,
        "agents.defaults.skills": [],
        "agents.defaults.bootstrapMaxChars": 60000,
        "agents.defaults.bootstrapTotalMaxChars": 80000,
        "agents.defaults.compaction.memoryFlush.enabled": False,
        "tools.allow": ["tutor__*"],
        "tools.toolSearch": False,
        "mcp.servers.tutor": {"command": str(program), "args": args},
        "plugins.slots.memory": "none",
        "plugins.entries.lingo-loop": {
            "enabled": True,
            "hooks": {"allowConversationAccess": True},
            "config": {"folder": str(folder.root), "program": str(program)},
        },
    }
    assert config.members == {"plugins.load.paths": str(profile / "lingo-loop-plugin")}


def test_the_text_is_below_the_limits(computer: FakeHostCommands, profile: Path) -> None:
    _init()
    defaults = _load(profile)["agents"]["defaults"]
    size = len((profile / "workspace" / "SOUL.md").read_text(encoding="utf-8"))
    assert size < defaults["bootstrapMaxChars"]
    assert size < defaults["bootstrapTotalMaxChars"]


def test_only_our_keys_change(computer: FakeHostCommands, profile: Path) -> None:
    own = {
        "my_key": 1,
        "meta": {"lastTouchedVersion": "1"},
        "agents": {"defaults": {"model": {"primary": "anthropic/test-model"}}},
        "plugins": {"load": {"paths": ["/other"]}},
    }
    _dump(profile, own)
    _init()
    data = _load(profile)
    assert data["my_key"] == 1 and data["meta"] == own["meta"]
    assert data["agents"]["defaults"]["model"] == {"primary": "anthropic/test-model"}
    assert data["plugins"]["load"]["paths"] == ["/other", str(profile / "lingo-loop-plugin")]


def test_a_changed_key_is_named(computer: FakeHostCommands, profile: Path) -> None:
    _init()
    data = _load(profile)
    data["tools"]["toolSearch"] = True
    _dump(profile, data)
    path = profile / "openclaw.json"
    checks = run_checks(current_folder(), computer, tutor_program())
    assert [(check.subject, check.action) for check in checks if not check.ok] == [
        (f"The key tools.toolSearch in {path} is not as I set it.", RUN_INIT)
    ]
    _init()
    assert all(check.ok for check in run_checks(current_folder(), computer, tutor_program()))


def test_the_model_step(computer: FakeHostCommands, profile: Path) -> None:
    lines = [line.strip() for line in _init().stdout.splitlines()]
    assert lines.index(MODEL_STEP) < lines.index(START)
    assert HOSTS["openclaw"].next_steps(current_folder()) == [MODEL_STEP, START]
    data = _load(profile)
    data["agents"]["defaults"]["model"] = "anthropic/test-model"
    _dump(profile, data)
    assert HOSTS["openclaw"].next_steps(current_folder()) == [START]


def test_the_checks(computer: FakeHostCommands) -> None:
    _init()
    there = Check("The program that the teacher starts is there.", True)
    assert _checks(computer) == [Check("OpenClaw is on this computer.", True), there]
    computer.programs = ()
    gone = Check(
        "OpenClaw is not found on this computer.",
        False,
        "Install OpenClaw, then run `tutor init`.",
    )
    assert _checks(computer) == [gone, there]


def test_the_checks_name_a_program_that_is_gone(
    computer: FakeHostCommands, profile: Path
) -> None:
    _init()
    data = _load(profile)
    data["mcp"]["servers"]["tutor"]["command"] = "/gone/tutor"
    _dump(profile, data)
    assert _checks(computer)[-1] == Check(
        "The program /gone/tutor that the teacher starts is not there.", False, RUN_INIT
    )
