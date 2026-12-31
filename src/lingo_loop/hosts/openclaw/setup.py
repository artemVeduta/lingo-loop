"""The own profile of OpenClaw that is the teacher."""

from __future__ import annotations

from pathlib import Path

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
from lingo_loop.hosts.openclaw.events import config_path, profile_folder, read_config
from lingo_loop.hosts.plugin_events import PLUGIN, PROFILE, setting
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.teaching import teaching_text

_PLUGIN_SOURCE = Path(__file__).parent / "plugin"
_SERVER = "mcp.servers.tutor"
_ENTRY = f"plugins.entries.{PLUGIN}"


def _workspace() -> Path:
    return profile_folder() / "workspace"


def _plugin() -> Path:
    return profile_folder() / f"{PLUGIN}-plugin"


class OpenClawSetup:
    """OpenClaw, which has one profile for the teacher."""

    name = "openclaw"
    label = "OpenClaw"

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        return commands.which("openclaw") is not None

    def included(self, folder: LearnerFolder) -> bool:
        return True

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        rules = fill_marks(teaching_text(), folder, self.label)
        return [
            MadeFile(_workspace() / "SOUL.md", rules),
            *plugin_files(_PLUGIN_SOURCE, _plugin()),
        ]

    def configs(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[HostConfig]:
        values: dict[str, object] = {
            "agents.defaults.workspace": str(_workspace()),
            "agents.defaults.skipBootstrap": True,
            "agents.defaults.skills": [],
            # The default limit of a file cuts the teaching text.
            "agents.defaults.bootstrapMaxChars": 60000,
            "agents.defaults.bootstrapTotalMaxChars": 80000,
            "agents.defaults.compaction.memoryFlush.enabled": False,
            "tools.allow": ["tutor__*"],
            "tools.toolSearch": False,
            _SERVER: server_entry(folder, program, self.name),
            "plugins.slots.memory": "none",
            _ENTRY: {
                "enabled": True,
                "hooks": {"allowConversationAccess": True},
                "config": {"folder": str(folder.root), "program": str(program)},
            },
        }
        members = {"plugins.load.paths": str(_plugin())}
        return [HostConfig(config_path(), "json", values, members)]

    def prepare(self, folder: LearnerFolder, commands: HostCommands) -> None:
        """Make the profile folder private before our files go into it."""
        profile_folder().mkdir(mode=0o700, parents=True, exist_ok=True)

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        return []

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        command = f"openclaw --profile {PROFILE}"
        start = f"{command} chat"
        if setting(read_config(), "agents", "defaults", "model") is not None:
            return [start]
        return [f"This profile has no model yet. Run this one time: {command} configure", start]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        files = self.files(folder, program, commands)
        found = self.find(folder, commands)
        programs = started_programs(read_config(), f"{_SERVER}.command", f"{_ENTRY}.config.program")
        return profile_checks(self.label, files, found, programs, config_path())
