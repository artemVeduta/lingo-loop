"""The files that make the learner folder a teacher in Codex, and the trust of Codex."""

from __future__ import annotations

import json
import shlex
import tomllib
from contextlib import suppress
from pathlib import Path
from typing import Any, cast

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.hosts.base import (
    Check,
    MadeFile,
    fill_marks,
    hook_groups,
    hook_programs,
    json_text,
    program_checks,
    server_entry,
)
from lingo_loop.hosts.codex.events import codex_home
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.teaching import teaching_text

_RULES = "AGENTS.md"
_HOOKS = ".codex/hooks.json"
_CONFIG = ".codex/config.toml"
# Codex cuts `AGENTS.md` at 32 KiB, and the teaching text is longer.
_DOC_BYTES = 65536
_TRUSTED = ("trusted", "managed")
# Codex gives a tool server only a few variables, so name each one that finds the folder of an app.
_ENV_VARS = ["CODEX_HOME", "CLAUDE_CONFIG_DIR", "HERMES_HOME", "XDG_DATA_HOME"]


def _config_text(folder: LearnerFolder, program: Path, host: str) -> str:
    """Give the project config, where each JSON string or list is also TOML."""
    server = "".join(
        f"{key} = {json.dumps(value, ensure_ascii=False)}\n"
        for key, value in server_entry(folder, program, host).items()
    )
    return (
        f"project_doc_max_bytes = {_DOC_BYTES}\n"
        'sandbox_mode = "read-only"\n'
        'web_search = "disabled"\n'
        "\n[skills]\ninclude_instructions = false\n"
        "\n[features]\nmemories = false\n"
        "\n[memories]\ngenerate_memories = false\nuse_memories = false\n"
        f"\n[mcp_servers.tutor]\n{server}"
        f"env_vars = {json.dumps(_ENV_VARS)}\n"
        'default_tools_approval_mode = "approve"\n'
    )


def _programs(hooks: Path, config: Path) -> list[str]:
    """Give each program that the hooks and the tool server start."""
    found = hook_programs(hooks)
    with suppress(OSError, ValueError, LookupError, TypeError):
        data = tomllib.loads(config.read_text(encoding="utf-8"))
        found.append(str(data["mcp_servers"]["tutor"]["command"]))
    return found


def _start(folder: LearnerFolder) -> str:
    return f"cd {shlex.quote(str(folder.root))} && codex"


def _is_answer(line: str) -> bool:
    """Tell if the line answers the request of the hooks, and not another one."""
    try:
        data: object = json.loads(line)
    except ValueError:
        return False
    return isinstance(data, dict) and cast("dict[str, object]", data).get("id") == 2


def _hooks(folder: LearnerFolder, commands: HostCommands) -> list[tuple[str, bool]]:
    """Give the trust of each of our hooks and if it is on, which Codex tells with no model call."""
    requests: list[dict[str, object]] = [
        {
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "lingo-loop", "version": "0"}},
        },
        {"method": "initialized"},
        {"id": 2, "method": "hooks/list", "params": {"cwds": [str(folder.root)]}},
    ]
    lines = [json.dumps(request) for request in requests]
    answer = commands.ask(["codex", "app-server"], lines, _is_answer)
    ours = (folder.root / _HOOKS).resolve()
    try:
        hooks = cast("list[dict[str, Any]]", json.loads(answer)["result"]["data"][0]["hooks"])
        return [
            (h["trustStatus"], h["enabled"])
            for h in hooks
            if Path(h["sourcePath"]).resolve() == ours
        ]
    except (ValueError, LookupError, TypeError) as error:
        raise TutorError("I cannot read the hooks of Codex.", "Update Codex.") from error


def _trust_check(folder: LearnerFolder, commands: HostCommands) -> Check:
    try:
        hooks = _hooks(folder, commands)
    except TutorError:
        action = "Run `codex` in a terminal to see the cause, then run `tutor doctor` again."
        return Check("The trust of Codex could not be checked.", False, action)
    if not hooks:
        action = f"Run `{_start(folder)}` and answer yes to trust the folder."
        return Check("Codex does not trust the learner folder.", False, action)
    if any(status not in _TRUSTED for status, _ in hooks):
        action = f"Run `{_start(folder)}` and trust the hooks: all three."
        return Check("Codex does not trust the hooks of the teacher.", False, action)
    if not all(enabled for _, enabled in hooks):
        steps = "enter `/hooks`, and turn on all three hooks of the teacher."
        action = f"Run `{_start(folder)}`, {steps}"
        return Check("A hook of the teacher is turned off in Codex.", False, action)
    return Check("Codex trusts the learner folder and the hooks of the teacher.", True)


def _global_rules() -> list[Check]:
    """Name each global rules file of the person, because no setting of a project stops it."""
    paths = [codex_home() / name for name in ("AGENTS.md", "AGENTS.override.md")]
    return [
        Check(f"Codex also reads your global rules file {path}.", True)
        for path in paths
        if path.is_file()
    ]


class CodexSetup:
    """Codex, which reads its setup from the folder where it starts."""

    name = "codex"
    label = "Codex"

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        return commands.which("codex") is not None

    def included(self, folder: LearnerFolder) -> bool:
        return True

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        texts = {
            _RULES: fill_marks(teaching_text(), folder, self.label),
            _HOOKS: json_text({"hooks": hook_groups(folder, program, self.name)}),
            _CONFIG: _config_text(folder, program, self.name),
        }
        return [MadeFile(folder.root / path, text) for path, text in texts.items()]

    def configs(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[HostConfig]:
        return []

    def prepare(self, folder: LearnerFolder, commands: HostCommands) -> None:
        return None

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        return []

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return [
            "Codex asks if you trust this folder. Answer yes.",
            "Codex asks you to review the hooks. Trust all three hooks.",
            "Codex asks both again when the learner folder or the program tutor has a new path.",
            _start(folder),
        ]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        """Check the app, the started program and the trust of a folder that has our files."""
        hooks, config = folder.root / _HOOKS, folder.root / _CONFIG
        if not any(path.exists() for path in (folder.root / _RULES, hooks, config)):
            return []
        started = program_checks(_programs(hooks, config), (hooks, config))
        if not self.find(folder, commands):
            action = "Install Codex, then run `tutor init`."
            return [Check("Codex is not found on this computer.", False, action), *started]
        app = Check("Codex is on this computer.", True)
        # A missing hooks file has its own line, and Codex cannot tell its trust.
        trust = [_trust_check(folder, commands)] if hooks.exists() else []
        return [app, *started, *trust, *_global_rules()]
