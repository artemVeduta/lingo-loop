"""The fake of the programs of a host, which is the only fake of the tests."""

from __future__ import annotations

import json
from pathlib import Path

from lingo_loop.errors import TutorError


class FakeHostCommands:
    """A computer with the named programs and plugins."""

    def __init__(
        self,
        programs: tuple[str, ...] = ("claude",),
        plugins: tuple[str, ...] = ("coding@market",),
        fails: bool = False,
    ) -> None:
        self.programs = programs
        self.plugins = plugins
        self.fails = fails

    def which(self, program: str) -> Path | None:
        return Path("/usr/bin") / program if program in self.programs else None

    def run(self, args: list[str], cwd: Path | None = None) -> str:
        assert args == ["claude", "plugin", "list", "--json"]
        if self.fails:
            raise TutorError("The command `claude` failed.", "Run it in a terminal.")
        return json.dumps([{"id": plugin} for plugin in self.plugins])
