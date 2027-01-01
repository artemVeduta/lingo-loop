from __future__ import annotations

import json
import shlex
import tomllib
from pathlib import Path

import pytest
from click.testing import CliRunner

from lingo_loop.cli import main
from lingo_loop.commands import init
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.teaching import teaching_text
from tests.lingo_loop.fakes import FakeHostCommands

PROGRAM = Path("/opt/lingo loop/bin/tutor")


def _files(folder: Path) -> dict[str, str]:
    made = HOSTS["codex"].files(LearnerFolder(folder), PROGRAM, FakeHostCommands())
    return {file.path.relative_to(folder).as_posix(): file.text for file in made}


def _trust_steps(folder: Path) -> list[str]:
    return [
        "Codex asks if you trust this folder. Answer yes.",
        "Codex asks you to review the hooks. Trust all three hooks.",
        "Codex asks both again when the learner folder has a new path, "
        "and only about the hooks when the program tutor has one.",
        f"cd {shlex.quote(str(folder))} && codex",
    ]


def test_the_made_files(home: Path) -> None:
    folder = home / "lingo-loop"
    files = _files(folder)
    assert list(files) == ["AGENTS.md", ".codex/hooks.json", ".codex/config.toml"]
    text = teaching_text().replace("{folder}", str(folder)).replace("{host}", "Codex")
    assert files["AGENTS.md"] == text


def test_the_text_is_below_the_limit(home: Path) -> None:
    files = _files(home / "lingo-loop")
    limit = tomllib.loads(files[".codex/config.toml"])["project_doc_max_bytes"]
    assert limit == 65536
    assert len(files["AGENTS.md"].encode()) < limit


def test_the_project_config(home: Path) -> None:
    folder = home / "lingo-loop"
    assert tomllib.loads(_files(folder)[".codex/config.toml"]) == {
        "project_doc_max_bytes": 65536,
        "sandbox_mode": "read-only",
        "web_search": "disabled",
        "skills": {"include_instructions": False},
        "features": {"memories": False},
        "memories": {"generate_memories": False, "use_memories": False},
        "mcp_servers": {
            "tutor": {
                "command": str(PROGRAM),
                "args": ["mcp", "--host", "codex", "--folder", str(folder)],
                "env_vars": [
                    "CODEX_HOME",
                    "CLAUDE_CONFIG_DIR",
                    "HERMES_HOME",
                    "XDG_DATA_HOME",
                    "OPENCLAW_HOME",
                ],
                "default_tools_approval_mode": "approve",
            }
        },
    }


def test_the_hooks(home: Path) -> None:
    folder = home / 'my "lessons" here'
    files = _files(folder)
    hooks = json.loads(files[".codex/hooks.json"])["hooks"]
    events = {"SessionStart": "start", "UserPromptSubmit": "message", "Stop": "reply"}
    assert list(hooks) == list(events)
    for name, event in events.items():
        ((hook,),) = [group["hooks"] for group in hooks[name]]
        assert hook["type"] == "command"
        assert hook["timeout"] == 2
        assert shlex.split(hook["command"]) == [
            str(PROGRAM), "hook", event, "--host", "codex", "--folder", str(folder)
        ]
    server = tomllib.loads(files[".codex/config.toml"])["mcp_servers"]["tutor"]
    assert server["command"] == str(PROGRAM)
    assert server["args"][-1] == str(folder)


def test_the_trust_steps_come_first(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = current_folder().root
    assert HOSTS["codex"].next_steps(current_folder()) == _trust_steps(old)
    monkeypatch.setattr(init, "RealHostCommands", lambda: FakeHostCommands(programs=("codex",)))
    args = ["init", "--provider", "codex", "--yes"]
    assert CliRunner().invoke(main, args).exit_code == 0
    new = old.rename(home / "it's moved")
    monkeypatch.setenv("LINGO_LOOP_HOME", str(new))
    result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert "\n".join(_trust_steps(new)) in result.stdout


def test_find(home: Path) -> None:
    folder = LearnerFolder(home / "lingo-loop")
    host = HOSTS["codex"]
    assert host.label == "Codex"
    assert host.included(folder)
    assert host.find(folder, FakeHostCommands(programs=("codex",)))
    assert not host.find(folder, FakeHostCommands())
