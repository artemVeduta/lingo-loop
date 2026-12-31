"""The own profile of Hermes that is the teacher."""

from __future__ import annotations

import shlex
import shutil
from pathlib import Path

from ruamel.yaml import YAML, YAMLError

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.hosts.base import (
    Check,
    MadeFile,
    fill_marks,
    plugin_files,
    profile_checks,
    server_entry,
    started_programs,
)
from lingo_loop.hosts.hermes.events import profile_folder
from lingo_loop.hosts.plugin_events import PLUGIN, PROFILE
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.teaching import teaching_text

_PLUGIN_SOURCE = Path(__file__).parent / "plugin"
_SERVER = "mcp_servers.tutor"
_SETTINGS = f"plugins.entries.{PLUGIN}.settings"
# Hermes installs its own plugins in a new profile, and waits up to 120 seconds for them.
_CREATE_SECONDS = 180
# Hermes applies this list to each platform, also to one that has no list of its own.
_TOOLSETS = [
    "web",
    "browser",
    "terminal",
    "file",
    "code_execution",
    "vision",
    "video",
    "image_gen",
    "video_gen",
    "x_search",
    "tts",
    "stt",
    "skills",
    "todo",
    "kanban",
    "memory",
    "context_engine",
    "session_search",
    "connections",
    "clarify",
    "delegation",
    "cronjob",
    "discord",
    "discord_admin",
    "computer_use",
    # A plugin that Hermes installs in a new profile adds this one.
    "mobile_device",
]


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
    try:
        data: object = YAML(typ="safe", pure=True).load(config)  # pyright: ignore[reportUnknownMemberType]
    except (OSError, ValueError, YAMLError):
        return []
    return started_programs(data, f"{_SERVER}.command", f"{_SETTINGS}.program")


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
            "agent.disabled_toolsets": _TOOLSETS,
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
            try:
                commands.run(
                    ["hermes", "-p", "default", "profile", "create", PROFILE]
                    + ["--no-skills", "--no-alias"],
                    seconds=_CREATE_SECONDS,
                )
            except BaseException as stop:
                # A profile that was stopped can have no key, and no person wrote in it.
                shutil.rmtree(profile, ignore_errors=True)
                if isinstance(stop, TutorError):
                    # The failed command, run by hand, makes a profile that `tutor init` blocks.
                    action = "Run `hermes doctor` to see the cause, then run `tutor init` again."
                    raise TutorError(stop.summary, action) from stop
                raise
            # The default text of Hermes is not a text of the person.
            _rules().unlink(missing_ok=True)
        _workspace().mkdir(parents=True, exist_ok=True)

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        return []

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return [f"hermes -p {PROFILE} --in {shlex.quote(str(_workspace()))} chat"]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        files = self.files(folder, program, commands)
        found = self.find(folder, commands)
        return profile_checks(self.label, files, found, _programs(_config()), _config())
