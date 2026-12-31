"""What each host has to give to `tutor init` and `tutor doctor`."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from lingo_loop.host_commands import HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.learner_folder import LearnerFolder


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

    def checks(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[Check]:
        """Give the checks that only this host has."""
        ...
