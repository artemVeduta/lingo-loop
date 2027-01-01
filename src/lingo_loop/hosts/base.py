"""What each host has to give to `tutor init` and `tutor doctor`."""

from __future__ import annotations

import json
import shlex
from collections.abc import Collection
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, cast

from lingo_loop.errors import RUN_INIT
from lingo_loop.folders import moved_app_folders
from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.hosts.plugin_events import setting
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import HOST_HOOK_SECONDS

HOOK_EVENTS = {"SessionStart": "start", "UserPromptSubmit": "message", "Stop": "reply"}
"""The hooks of Claude Code and Codex, each with our event."""


@dataclass(frozen=True)
class MadeFile:
    """One file that we make for a host, with its absolute path."""

    path: Path
    text: str


@dataclass(frozen=True)
class Check:
    """One line of `tutor doctor`."""

    subject: str
    ok: bool
    action: str | None = None
    explains: tuple[Path, ...] = field(default=(), compare=False)
    """The made files that differ because of this fault, so that they get no line of their own."""


class HostSetup(Protocol):
    """One app that can have the teacher."""

    name: str
    label: str

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        """Tell if the app is on this computer."""
        ...

    def included(self, folder: LearnerFolder) -> bool:
        """Tell if `tutor init` and `tutor doctor` use this host for the folder."""
        ...

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        """Give each made file, and change nothing."""
        ...

    def configs(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[HostConfig]:
        """Give our keys in each config file of the host, and change nothing."""
        ...

    def prepare(self, folder: LearnerFolder, commands: HostCommands) -> None:
        """Make what must be there before our files."""
        ...

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        """Change what is no file, after the files are written, and give the lines about it."""
        ...

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        """Give the lines for the person, with the start command as the last one."""
        ...

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        """Give the checks that only this host has."""
        ...


def fill_marks(text: str, folder: LearnerFolder, label: str) -> str:
    """Give the text with the learner folder and the name of the host in place of its marks."""
    return text.replace("{folder}", str(folder.root)).replace("{host}", label)


def plugin_files(source: Path, target: Path) -> list[MadeFile]:
    """Give each file of a plugin folder of the package as a made file in `target`."""
    found = sorted(path.relative_to(source) for path in source.rglob("*") if path.is_file())
    return [
        MadeFile(target / path, (source / path).read_text(encoding="utf-8"))
        for path in found
        if "__pycache__" not in path.parts
    ]


def json_text(value: object) -> str:
    """Give the text of a made JSON file."""
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def read_object(path: Path) -> dict[str, object]:
    """Give the object of a made file, and nothing for a file that the file check reports."""
    with suppress(OSError, ValueError):
        found = json.loads(path.read_bytes())
        if isinstance(found, dict):
            return cast("dict[str, object]", found)
    return {}


def hook_line(folder: LearnerFolder, program: Path, host: str, event: str) -> str:
    """Give the command of one hook, with no shell variable."""
    args = [str(program), "hook", event, "--host", host, "--folder", str(folder.root)]
    return shlex.join(args)


def hook_groups(folder: LearnerFolder, program: Path, host: str) -> dict[str, object]:
    """Give the hooks in the form that Claude Code and Codex read."""
    groups: dict[str, object] = {}
    for name, event in HOOK_EVENTS.items():
        line = hook_line(folder, program, host, event)
        command = {"type": "command", "command": line, "timeout": HOST_HOOK_SECONDS}
        groups[name] = [{"hooks": [command]}]
    return groups


def hook_programs(path: Path) -> list[str]:
    """Give the program of each hook of a made file."""
    # A person can change the file, so each form that is not ours gives no program.
    with suppress(AttributeError, LookupError, TypeError, ValueError):
        hooks = cast("dict[str, list[dict[str, list[dict[str, str]]]]]", read_object(path)["hooks"])
        return [shlex.split(group[0]["hooks"][0]["command"])[0] for group in hooks.values()]
    return []


def server_entry(folder: LearnerFolder, program: Path, host: str) -> dict[str, object]:
    """Give the command and the arguments of the tool server."""
    args = ["mcp", "--host", host, "--folder", str(folder.root)]
    return {"command": str(program), "args": args}


def profile_server_entry(
    folder: LearnerFolder, program: Path, host: str, given: Collection[str] = ()
) -> dict[str, object]:
    """Give the entry with the moved folders of the apps, but not those that the host gives."""
    entry = server_entry(folder, program, host)
    env = {name: path for name, path in moved_app_folders().items() if name not in given}
    return entry | {"env": env} if env else entry


def program_checks(programs: Collection[str], explains: tuple[Path, ...]) -> list[Check]:
    """Check each program that the hooks and the tool server of a host start."""
    found = {Path(program) for program in programs if Path(program).is_absolute()}
    gone = sorted(program for program in found if not program.is_file())
    if gone:
        subject = f"The program {gone[0]} that the teacher starts is not there."
        return [Check(subject, False, RUN_INIT, explains)]
    return [Check("The program that the teacher starts is there.", True)] if found else []


def started_programs(data: object, *keys: str) -> list[str]:
    """Give the program of each key, which is a path with dots in the config of a host."""
    found = (setting(data, *key.split(".")) for key in keys)
    return [program for program in found if isinstance(program, str)]


def profile_checks(label: str, found: bool, programs: list[str], config: Path) -> list[Check]:
    """Check the app and the started programs of a profile."""
    started = program_checks(programs, (config,))
    if not found:
        action = f"Install {label}, then run `tutor init`."
        return [Check(f"{label} is not found on this computer.", False, action), *started]
    return [Check(f"{label} is on this computer.", True), *started]
