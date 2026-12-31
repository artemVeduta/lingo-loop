from __future__ import annotations

import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Protocol

from lingo_loop.errors import TutorError

RUN_SECONDS = 30


class HostCommands(Protocol):
    """The programs of a host."""

    def which(self, program: str) -> Path | None: ...

    def run(self, args: list[str], cwd: Path | None = None) -> str:
        """Give the standard output, or raise `TutorError`."""
        ...


class RealHostCommands:
    """The programs that are on this computer."""

    def which(self, program: str) -> Path | None:
        found = shutil.which(program)
        return Path(found) if found else None

    def run(self, args: list[str], cwd: Path | None = None) -> str:
        try:
            done = subprocess.run(
                args,
                cwd=cwd,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=RUN_SECONDS,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise TutorError(
                f"The command `{args[0]}` failed.",
                f"Run `{shlex.join(args)}` in a terminal to see the cause.",
            ) from error
        return done.stdout
