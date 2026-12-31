from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LearnerFolder:
    """The folder of one learner and the paths in it."""

    root: Path

    @property
    def shown(self) -> str:
        """Give the folder as a person reads it, with `~` for the home folder."""
        home = Path.home()
        if self.root.is_relative_to(home):
            return f"~/{self.root.relative_to(home).as_posix()}"
        return str(self.root)

    @property
    def memory(self) -> Path:
        return self.root / "memory.sqlite3"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def bot(self) -> Path:
        """Give the made file that has the id of the Orca bot."""
        return self.root / "bot.json"

    @property
    def made_files(self) -> Path:
        return self.root / "made-files.json"


def current_folder() -> LearnerFolder:
    """Give the folder of `LINGO_LOOP_HOME`, else `~/lingo-loop`, as an absolute path."""
    home = os.environ.get("LINGO_LOOP_HOME") or "~/lingo-loop"
    return LearnerFolder(Path(home).expanduser().absolute())
