"""The own profile of Hermes that is the teacher."""

from __future__ import annotations

import shlex
from contextlib import suppress
from pathlib import Path

from ruamel.yaml import YAML, YAMLError

from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.hosts.base import (
    Check,
    MadeFile,
    fill_marks,
    plugin_files,
    program_checks,
    server_entry,
)
from lingo_loop.hosts.hermes.events import profile_folder
from lingo_loop.hosts.plugin_events import PLUGIN, PROFILE, setting
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.teaching import teaching_text

_PLUGIN_SOURCE = Path(__file__).parent / "plugin"
_SERVER = "mcp_servers.tutor"
_SETTINGS = f"plugins.entries.{PLUGIN}.settings"


def _rules() -> Path:
    return profile_folder() / "SOUL.md"


def _config() -> Path:
    return profile_folder() / "config.yaml"


def _workspace() -> Path:
    """Give the empty start folder, so that no rules file of a project comes into the prompt."""
    return profile_folder() / "workspace"


def _plugin() -> list[MadeFile]:
    return plugin_files(_PLUGIN_SOURCE, profile_folder() / "plugins" / PLUGIN)


def _programs(config: Path) -> list[str]:
    """Give each program that the plugin and the tool server start."""
    found: list[str] = []
    try:
        data: object = YAML(typ="safe", pure=True).load(config)  # pyright: ignore[reportUnknownMemberType]
    except (OSError, ValueError, YAMLError):
        return found
    for keys in ((*_SERVER.split("."), "command"), (*_SETTINGS.split("."), "program")):
        with suppress(TypeError):
            found.append(str(Path(setting(data, *keys))))  # pyright: ignore[reportArgumentType]
    return found


class HermesSetup:
    """Hermes, which has one profile for the teacher."""

    name = "hermes"
    label = "Hermes"

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        return commands.which("hermes") is not None

    def included(self, folder: LearnerFolder) -> bool:
        return True

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        return [MadeFile(_rules(), fill_marks(teaching_text(), folder, self.label)), *_plugin()]

    def configs(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[HostConfig]:
        values: dict[str, object] = {
            _SERVER: server_entry(folder, program, self.name),
            "platform_toolsets.cli": ["tutor"],
            "platform_toolsets.telegram": ["tutor"],
            "tools.tool_search.enabled": False,
            "terminal.cwd": str(_workspace()),
            "memory.memory_enabled": False,
            "memory.user_profile_enabled": False,
            "memory.nudge_interval": 0,
            "agent.disabled_toolsets": ["memory", "session_search", "skills"],
            "agent.task_completion_guidance": False,
            "agent.parallel_tool_call_guidance": False,
            "agent.environment_probe": False,
            "skills.creation_nudge_interval": 0,
            "skills.external_dirs": [],
            "auxiliary.background_review.enabled": False,
            "curator.enabled": False,
            "display.tool_progress": "off",
            _SETTINGS: {"folder": str(folder.root), "program": str(program)},
        }
        return [HostConfig(_config(), "yaml", values, {"plugins.enabled": PLUGIN})]

    def prepare(self, folder: LearnerFolder, commands: HostCommands) -> None:
        """Let Hermes make the profile, because it takes a folder that is there as a profile."""
        profile = profile_folder()
        if not profile.exists():
            commands.run(
                ["hermes", "-p", "default", "profile", "create", PROFILE]
                + ["--no-skills", "--no-alias"]
            )
            # The default text of Hermes is not a text of the person.
            _rules().unlink(missing_ok=True)
        _workspace().mkdir(parents=True, exist_ok=True)

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        return []

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return [f"hermes -p {PROFILE} --in {shlex.quote(str(_workspace()))} chat"]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        """Check the app and the started programs of a profile that has our files."""
        if not any(file.path.exists() for file in self.files(folder, program, commands)):
            return []
        started = program_checks(_programs(_config()), (_config(),))
        if not self.find(folder, commands):
            action = "Install Hermes, then run `tutor init`."
            return [Check("Hermes is not found on this computer.", False, action), *started]
        return [Check("Hermes is on this computer.", True), *started]
