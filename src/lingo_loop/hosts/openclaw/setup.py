"""The own profile of OpenClaw that is the teacher."""

from __future__ import annotations

import os
from pathlib import Path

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
from lingo_loop.hosts.openclaw.events import (
    config_path,
    openclaw_home,
    profile_folder,
    read_config,
)
from lingo_loop.hosts.plugin_events import PLUGIN, PROFILE, setting
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.teaching import teaching_text

_PLUGIN_SOURCE = Path(__file__).parent / "plugin"
_SERVER = "mcp.servers.tutor"
_ENTRY = f"plugins.entries.{PLUGIN}"
# Each of these wins over `--profile`, so OpenClaw would not read our files.
_NO_OWN_PROFILE = ("OPENCLAW_STATE_DIR", "OPENCLAW_CONFIG_PATH")


def _workspace() -> Path:
    return profile_folder() / "workspace"


def _plugin() -> Path:
    return profile_folder() / f"{PLUGIN}-plugin"


def _check_own_profile() -> None:
    found = [name for name in _NO_OWN_PROFILE if os.environ.get(name, "").strip()]
    if not found:
        return
    verb = "takes" if len(found) == 1 else "take"
    without = " ".join(f"-u {name}" for name in found)
    raise TutorError(
        f"OpenClaw is not set up, because {' and '.join(found)} {verb} the place"
        " of its own profile.",
        f"Remove the variable for the teacher: run `env {without} tutor init`,"
        " and start the lesson in the same way.",
    )


def _server(folder: LearnerFolder, program: Path, host: str) -> dict[str, object]:
    """Give the entry of the tool server, which does not get `OPENCLAW_HOME` from OpenClaw."""
    entry = server_entry(folder, program, host)
    home = openclaw_home()
    return entry if home == Path.home() else entry | {"env": {"OPENCLAW_HOME": str(home)}}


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
        # Not in `files`, which must still tell `tutor doctor` if the teacher is there.
        _check_own_profile()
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
            _SERVER: _server(folder, program, self.name),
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
        found = self.find(folder, commands)
        programs = started_programs(read_config(), f"{_SERVER}.command", f"{_ENTRY}.config.program")
        return profile_checks(self.label, found, programs, config_path())
