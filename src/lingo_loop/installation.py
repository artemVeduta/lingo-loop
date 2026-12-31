"""The plan of the made files, and the one place that writes it."""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast
from zoneinfo import ZoneInfo

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig, differences, merged
from lingo_loop.hosts.setup import HostSetup, MadeFile
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import Clock, Prepared, prepare_memory
from lingo_loop.old_skills import OldFiles, Removed, remove_old_files

LOCALTIME = Path("/etc/localtime")
NOT_FOUND = "not found on this computer"
State = Literal["ready to install", "installed", "needs repair", "not found on this computer"]


@dataclass(frozen=True)
class FileChange:
    """One made file, and what `apply` does with it."""

    path: Path
    text: str
    write: bool
    keep_old: bool


@dataclass(frozen=True)
class HostPlan:
    host: str
    label: str
    state: State
    files: list[FileChange]
    configs: list[HostConfig]
    """Only the configs with a difference."""
    blocked: TutorError | None
    """Why nothing of this host is written."""


@dataclass(frozen=True)
class Plan:
    folder: LearnerFolder
    hosts: list[HostPlan]
    old: OldFiles | None = None
    """The files of version 0.1, which only `tutor init` looks for."""


@dataclass(frozen=True)
class Applied:
    prepared: Prepared
    moved_aside: list[Path]
    changed: bool
    old: Removed = field(default_factory=Removed)


def computer_time_zone() -> str:
    """Give the zone of `TZ`, else of `/etc/localtime`, else UTC."""
    link = str(LOCALTIME.resolve()).partition("/zoneinfo/")[2]
    zone = os.environ.get("TZ", "").removeprefix(":") or link or "UTC"
    try:
        ZoneInfo(zone)
    except (ValueError, OSError, KeyError):
        return "UTC"
    return zone


def tutor_program() -> Path:
    return Path(sys.executable).parent / "tutor"


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _key(folder: LearnerFolder, path: Path) -> str:
    """Give the name of a file in the list, relative so that a moved folder keeps it."""
    return (path.relative_to(folder.root) if path.is_relative_to(folder.root) else path).as_posix()


def _read_made(folder: LearnerFolder) -> dict[str, str]:
    try:
        if not folder.made_files.exists():
            return {}
        return cast("dict[str, str]", dict(json.loads(folder.made_files.read_bytes())))
    except (OSError, ValueError, TypeError) as error:
        raise TutorError(
            f"The file {folder.made_files} cannot be read.",
            f"Ask for help with the file {folder.made_files}.",
        ) from error


def is_installed(
    folder: LearnerFolder, host: HostSetup, commands: HostCommands, program: Path
) -> bool:
    """Tell if `made-files.json` has a file of the host, or if the host cannot give its files."""
    recorded = _read_made(folder)
    try:
        made = host.files(folder, program, commands)
    except TutorError:
        return True  # The plan of the host then names the fault.
    # The last three parts drop the home folder, which can move, but keep the profile or the plugin.
    ends = {Path(name).parts[-3:] for name in recorded if Path(name).is_absolute()}
    names = [Path(_key(folder, file.path)) for file in made]
    return any(
        name.as_posix() in recorded or (name.is_absolute() and name.parts[-3:] in ends)
        for name in names
    )


def _change(made: MadeFile, recorded: str) -> FileChange:
    new = _hash(made.text.encode())
    disk = _hash(made.path.read_bytes()) if made.path.exists() else None
    keep_old = disk not in (None, new, recorded)
    return FileChange(made.path, made.text, disk != new, keep_old)


def _host_plan(
    folder: LearnerFolder,
    host: HostSetup,
    commands: HostCommands,
    program: Path,
    recorded: dict[str, str],
    take_over: bool,
) -> HostPlan:
    if not host.find(folder, commands):
        return HostPlan(host.name, host.label, NOT_FOUND, [], [], None)
    ours: list[MadeFile] = []
    files: list[FileChange] = []
    configs: list[HostConfig] = []
    blocked: TutorError | None = None
    try:
        made = host.files(folder, program, commands)
        ours = [file for file in made if _key(folder, file.path) in recorded]
        foreign = next((f.path for f in made if f not in ours and f.path.exists()), None)
        if foreign and not take_over:
            raise TutorError(
                f"{host.label} is not set up, because the file {foreign} is not from lingo-loop.",
                "Move that file to another place, then run `tutor init` again.",
            )
        found = host.configs(folder, program, commands)
        configs = [config for config in found if differences(config)]
        files = [_change(file, recorded.get(_key(folder, file.path), "")) for file in made]
    except TutorError as error:
        configs, blocked = [], error
    if not ours:
        state: State = "ready to install"
    elif blocked is None and not configs and not any(file.write for file in files):
        state = "installed"
    else:
        state = "needs repair"
    return HostPlan(host.name, host.label, state, files, configs, blocked)


def make_plan(
    folder: LearnerFolder,
    hosts: Sequence[HostSetup],
    commands: HostCommands,
    program: Path,
    *,
    take_over: bool = False,
) -> Plan:
    """Read and make all, change nothing, and with `take_over` replace also a foreign file."""
    recorded = _read_made(folder)
    try:
        plans = [_host_plan(folder, host, commands, program, recorded, take_over) for host in hosts]
    except OSError as error:
        raise TutorError(
            f"A file cannot be read: {error}.",
            "Examine the permissions, then run `tutor init` again.",
        ) from error
    return Plan(folder, plans)


def _write(path: Path, text: str, mode: int | None = None) -> None:
    """Replace the file in one step, so that a stopped run leaves no half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(text.encode())
        if mode is not None:
            os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _write_config(config: HostConfig) -> None:
    """Read the config again, so that a key that the host added after the plan stays."""
    text = merged(config)
    if text is None:
        return
    target = config.path.resolve()
    _write(target, text, target.stat().st_mode & 0o7777 if target.exists() else None)


def apply(plan: Plan, clock: Clock, time_zone: str) -> Applied:
    """Write exactly this plan, and remove its old files after all the writes."""
    folder = plan.folder
    prepared = prepare_memory(folder, clock, time_zone)
    files = [file for host in plan.hosts for file in host.files]
    configs = [config for host in plan.hosts for config in host.configs]
    recorded = _read_made(folder)
    made = recorded | {_key(folder, file.path): _hash(file.text.encode()) for file in files}
    moved: list[Path] = []
    try:
        if made != recorded:
            _write(folder.made_files, json.dumps(made, indent=2) + "\n")
        for file in files:
            if not file.write:
                continue
            if file.keep_old:
                # ponytail: only the last changed file stays, add numbers if persons edit more.
                os.replace(file.path, file.path.with_name(f"{file.path.name}.old"))
                moved.append(file.path)
            _write(file.path, file.text)
        for config in configs:
            _write_config(config)
    except OSError as error:
        raise TutorError(
            f"A file could not be written: {error}.",
            "Examine the disk space and the permissions, then run `tutor init` again.",
        ) from error
    # The old files go last, so that a failed write removes nothing.
    old = remove_old_files(plan.old.remove) if plan.old is not None else Removed()
    written = bool(configs) or any(file.write for file in files)
    changed = prepared.state != "ready" or made != recorded or written or bool(old.removed)
    return Applied(prepared, moved, changed, old)
