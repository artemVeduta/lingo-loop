from __future__ import annotations

from pathlib import Path

import pytest

from lingo_loop.errors import TutorError
from lingo_loop.learner_folder import LearnerFolder, current_folder


def test_folder_gives_its_paths(home: Path) -> None:
    folder = LearnerFolder(home)
    assert folder.memory == home / "memory.sqlite3"
    assert folder.backups == home / "backups"
    assert folder.made_files == home / "made-files.json"


def test_setting_and_default(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert current_folder().root == home / "lingo-loop"
    monkeypatch.setenv("LINGO_LOOP_HOME", "~/other")
    assert current_folder().root == home / "other"
    monkeypatch.chdir(home)
    monkeypatch.setenv("LINGO_LOOP_HOME", "relative")
    assert current_folder().root == home / "relative"
    monkeypatch.setenv("LINGO_LOOP_HOME", "~invented-nobody/x")
    with pytest.raises(TutorError, match="no user invented-nobody"):
        current_folder()
    monkeypatch.delenv("LINGO_LOOP_HOME")
    assert current_folder().root == home / "lingo-loop"
