from __future__ import annotations

import shlex
from pathlib import Path
from typing import cast

import pytest
from click.testing import CliRunner, Result
from ruamel.yaml import YAML

from lingo_loop.cli import main
from lingo_loop.commands import init, plan
from lingo_loop.doctor import run_checks
from lingo_loop.errors import RUN_INIT, TutorError
from lingo_loop.hosts import hermes
from lingo_loop.hosts.base import Check
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import tutor_program
from lingo_loop.learner_folder import current_folder
from lingo_loop.teaching import teaching_text
from tests.lingo_loop.fakes import HERMES_TOOLSETS, FakeHostCommands

PLUGIN_SOURCE = Path(hermes.__file__).parent / "plugin"
ARGS = ["init", "--provider", "hermes", "--yes"]
CREATE = [
    "hermes",
    "-p",
    "default",
    "profile",
    "create",
    "english-teacher",
    "--no-skills",
    "--no-alias",
]
ENV = "ANTHROPIC_API_KEY=invented-key\n"
MODEL = {"default": "test-model", "provider": "anthropic"}


@pytest.fixture
def default(home: Path) -> Path:
    """Give the home of a Hermes with a model and a key."""
    root = home / ".hermes"
    root.mkdir()
    _dump(root / "config.yaml", {"model": MODEL})
    (root / ".env").write_text(ENV, encoding="utf-8")
    return root


@pytest.fixture
def computer(default: Path, monkeypatch: pytest.MonkeyPatch) -> FakeHostCommands:
    fake = FakeHostCommands(programs=(), hermes=True)
    monkeypatch.setattr(init, "RealHostCommands", lambda: fake)
    return fake


@pytest.fixture
def profile(default: Path) -> Path:
    return default / "profiles" / "english-teacher"


def _dump(path: Path, data: object) -> None:
    YAML(typ="safe", pure=True).dump(data, path)  # pyright: ignore[reportUnknownMemberType]


def _load(path: Path) -> dict[str, object]:
    return YAML(typ="safe", pure=True).load(path)  # pyright: ignore[reportUnknownMemberType]


def _init() -> Result:
    result = CliRunner().invoke(main, ARGS)
    assert result.exit_code == 0, result.output
    return result


def _checks(computer: FakeHostCommands) -> list[Check]:
    return HOSTS["hermes"].checks(current_folder(), tutor_program(), computer)


def test_the_profile_is_made_by_hermes(computer: FakeHostCommands, profile: Path) -> None:
    _init()
    assert _load(profile / "config.yaml")["model"] == MODEL
    assert (profile / ".env").read_text(encoding="utf-8") == ENV
    assert computer.hermes_calls == [CREATE]
    _init()
    assert computer.hermes_calls == [CREATE]


def test_the_made_files(computer: FakeHostCommands, profile: Path) -> None:
    result = _init()
    folder = current_folder()
    text = teaching_text().replace("{folder}", str(folder.root)).replace("{host}", "Hermes")
    assert (profile / "SOUL.md").read_text(encoding="utf-8") == text
    made = profile / "plugins" / "lingo-loop"
    for name in ("plugin.yaml", "__init__.py"):
        assert (made / name).read_bytes() == (PLUGIN_SOURCE / name).read_bytes()
    assert sorted(path.name for path in made.iterdir()) == ["__init__.py", "plugin.yaml"]
    assert list((profile / "workspace").iterdir()) == []
    assert not list(profile.rglob("*.old"))
    assert "Hermes was not" not in result.stdout


def test_our_keys(computer: FakeHostCommands, profile: Path) -> None:
    folder = current_folder()
    program = Path("/opt/bin/tutor")
    (config,) = HOSTS["hermes"].configs(folder, program, computer)
    assert config.path == profile / "config.yaml"
    assert config.form == "yaml"
    args = ["mcp", "--host", "hermes", "--folder", str(folder.root)]
    assert config.values == {
        "mcp_servers.tutor": {"command": str(program), "args": args},
        "platform_toolsets.cli": ["tutor"],
        "platform_toolsets.telegram": ["tutor"],
        "tools.tool_search.enabled": False,
        "terminal.cwd": str(profile / "workspace"),
        "memory.memory_enabled": False,
        "memory.user_profile_enabled": False,
        "memory.nudge_interval": 0,
        "agent.disabled_toolsets": HERMES_TOOLSETS,
        "agent.task_completion_guidance": False,
        "agent.parallel_tool_call_guidance": False,
        "agent.environment_probe": False,
        "skills.creation_nudge_interval": 0,
        "skills.external_dirs": [],
        "auxiliary.background_review.enabled": False,
        "curator.enabled": False,
        "display.tool_progress": "off",
        "plugins.entries.lingo-loop.settings": {
            "folder": str(folder.root),
            "program": str(program),
        },
    }
    assert config.members == {"plugins.enabled": "lingo-loop"}


def test_the_moved_folders_of_the_other_apps(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_DATA_HOME", "OPENCLAW_HOME"):
        monkeypatch.setenv(name, str(home / name))
    # Hermes itself gives this one to its tool servers.
    monkeypatch.setenv("HERMES_HOME", str(home / "hermes"))

    (config,) = HOSTS["hermes"].configs(current_folder(), tutor_program(), FakeHostCommands())

    server = cast("dict[str, object]", config.values["mcp_servers.tutor"])
    assert server["env"] == {
        name: str(home / name)
        for name in ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "XDG_DATA_HOME", "OPENCLAW_HOME")
    }


def test_only_our_keys_change(computer: FakeHostCommands, profile: Path) -> None:
    profile.mkdir(parents=True)
    own = {"my_key": 1, "_config_version": 7, "plugins": {"enabled": ["other"]}}
    _dump(profile / "config.yaml", own)
    _init()
    data = _load(profile / "config.yaml")
    assert data["my_key"] == 1 and data["_config_version"] == 7
    assert data["plugins"]["enabled"] == ["other", "lingo-loop"]  # pyright: ignore[reportIndexIssue, reportUnknownMemberType]
    assert computer.hermes_calls == []


def test_a_changed_key_is_named(computer: FakeHostCommands, profile: Path) -> None:
    _init()
    path = profile / "config.yaml"
    text = path.read_text(encoding="utf-8")
    assert "memory_enabled: false" in text
    changed = text.replace("memory_enabled: false", "memory_enabled: true")
    path.write_text(changed, encoding="utf-8")
    checks = run_checks(current_folder(), computer, tutor_program())
    assert [(check.subject, check.action) for check in checks if not check.ok] == [
        (f"The key memory.memory_enabled in {path} is not as I set it.", RUN_INIT)
    ]
    _init()
    assert all(check.ok for check in run_checks(current_folder(), computer, tutor_program()))


def test_a_stop_after_the_profile(
    computer: FakeHostCommands, profile: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stop(*args: object) -> None:
        raise TutorError("The disk is full.", RUN_INIT)

    with monkeypatch.context() as patch:
        patch.setattr(plan, "apply", stop)
        assert CliRunner().invoke(main, ARGS).exit_code == 1
    assert profile.is_dir()
    result = _init()
    assert "is not from lingo-loop" not in result.stdout
    assert (profile / "SOUL.md").exists() and not list(profile.rglob("*.old"))


FAILED = TutorError("The command `hermes` failed.", "Run `hermes profile create` in a terminal.")


@pytest.mark.parametrize("stop", [FAILED, KeyboardInterrupt()])
def test_a_stop_while_hermes_makes_the_profile(
    computer: FakeHostCommands, profile: Path, stop: BaseException
) -> None:
    computer.hermes_stops = stop
    failed = CliRunner().invoke(main, ARGS)
    assert failed.exit_code == 1
    if stop is FAILED:
        assert "Run `hermes doctor` to see the cause, then run `tutor init` again." in failed.output
        assert "profile create" not in failed.output
    assert not profile.exists()
    result = _init()
    assert computer.hermes_calls == [CREATE, CREATE]
    assert "is not from lingo-loop" not in result.stdout
    assert _load(profile / "config.yaml")["model"] == MODEL
    assert (profile / ".env").read_text(encoding="utf-8") == ENV
    assert not list(profile.rglob("*.old"))


def test_the_old_profile_stays(computer: FakeHostCommands, default: Path) -> None:
    old = default / "profiles" / "lingo-loop"
    (old / "plugins").mkdir(parents=True)
    for name in ("SOUL.md", "config.yaml", "plugins/old.py"):
        (old / name).write_text(f"old {name}\n", encoding="utf-8")

    def files() -> dict[Path, bytes]:
        return {path: path.read_bytes() for path in old.rglob("*") if path.is_file()}

    before = files()
    _init()
    assert files() == before


@pytest.mark.parametrize("name, in_profile", [(".hermes", False), ("my hermes", True)])
def test_the_start_command(
    home: Path, monkeypatch: pytest.MonkeyPatch, name: str, in_profile: bool
) -> None:
    root = home / name
    root.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(root / "profiles" / "work" if in_profile else root))
    fake = FakeHostCommands(programs=(), hermes=True)
    monkeypatch.setattr(init, "RealHostCommands", lambda: fake)
    result = _init()
    workspace = root / "profiles" / "english-teacher" / "workspace"
    assert workspace.is_dir()
    start = f"hermes -p english-teacher --in {shlex.quote(str(workspace))} chat"
    assert HOSTS["hermes"].next_steps(current_folder())[-1] == start
    assert start in result.stdout


def test_the_checks(computer: FakeHostCommands, profile: Path) -> None:
    _init()
    there = Check("The program that the teacher starts is there.", True)
    assert _checks(computer) == [Check("Hermes is on this computer.", True), there]
    computer.hermes = False
    gone = Check(
        "Hermes is not found on this computer.", False, "Install Hermes, then run `tutor init`."
    )
    assert _checks(computer) == [gone, there]


def test_the_checks_name_a_program_that_is_gone(computer: FakeHostCommands, profile: Path) -> None:
    _init()
    path = profile / "config.yaml"
    data = _load(path)
    data["mcp_servers"]["tutor"]["command"] = "/gone/tutor"  # pyright: ignore[reportIndexIssue]
    _dump(path, data)
    assert _checks(computer)[-1] == Check(
        "The program /gone/tutor that the teacher starts is not there.", False, RUN_INIT
    )
