from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import threading
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Protocol

from lingo_loop.errors import TutorError

RUN_SECONDS = 30
ASK_SECONDS = 10


class HostCommands(Protocol):
    """The programs of a host."""

    def which(self, program: str) -> Path | None: ...

    def run(
        self, args: list[str], cwd: Path | None = None, seconds: float = RUN_SECONDS
    ) -> str:
        """Give the standard output, or raise `TutorError`."""
        ...

    def ask(self, args: list[str], lines: list[str], accepts: Callable[[str], bool]) -> str:
        """Write the lines, keep the input open, and give the first output line that `accepts`."""
        ...


class RealHostCommands:
    """The programs that are on this computer."""

    def which(self, program: str) -> Path | None:
        found = shutil.which(program)
        return Path(found) if found else None

    def run(
        self, args: list[str], cwd: Path | None = None, seconds: float = RUN_SECONDS
    ) -> str:
        try:
            done = subprocess.run(
                args,
                cwd=cwd,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=seconds,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise TutorError(
                f"The command `{args[0]}` failed.",
                f"Run `{shlex.join(args)}` in a terminal to see the cause.",
            ) from error
        return done.stdout

    def ask(self, args: list[str], lines: list[str], accepts: Callable[[str], bool]) -> str:
        failed = TutorError(
            f"The command `{args[0]}` gave no answer.",
            f"Run `{shlex.join(args)}` in a terminal to see the cause.",
        )
        try:
            # A broken pipe can also come when the pipes close.
            with subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            ) as process:

                def stop() -> None:
                    # The group, because a launcher can start a second program with our pipes.
                    with suppress(OSError):
                        os.killpg(process.pid, signal.SIGKILL)

                timer = threading.Timer(ASK_SECONDS, stop)
                timer.start()
                try:
                    assert process.stdin and process.stdout
                    process.stdin.write("".join(f"{line}\n" for line in lines))
                    process.stdin.flush()
                    for line in process.stdout:
                        if accepts(line := line.rstrip("\n")):
                            return line
                finally:
                    timer.cancel()
                    stop()
        except OSError as error:
            raise failed from error
        raise failed
