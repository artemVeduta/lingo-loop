from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from lingo_loop.cli import main
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import prepare_memory, system_clock


@pytest.fixture
def folder() -> LearnerFolder:
    """Give a learner folder with a new memory."""
    made = current_folder()
    prepare_memory(made, system_clock, "Europe/Lisbon")
    return made


def test_old_command_does_not_touch_the_memory(
    folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGUAGE_TUTOR_HOME", str(home / "old"))
    before = folder.memory.read_bytes()

    result = CliRunner().invoke(main, ["book", "list"])

    assert result.exit_code == 0, result.output
    assert any((home / "old").rglob("*"))
    assert folder.memory.read_bytes() == before
