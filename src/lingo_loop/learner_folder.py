from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LearnerFolder:
    """The folder of one learner and the paths in it."""

    root: Path

    @property
    def memory(self) -> Path:
        return self.root / "memory.sqlite3"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def made_files(self) -> Path:
        return self.root / "made-files.json"


def current_folder() -> LearnerFolder:
    """Give the folder of `LINGO_LOOP_HOME`, else `~/lingo-loop`, as an absolute path."""
    home = os.environ.get("LINGO_LOOP_HOME") or "~/lingo-loop"
    return LearnerFolder(Path(home).expanduser().absolute())
