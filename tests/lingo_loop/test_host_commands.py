from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import RealHostCommands


def test_run_gives_the_standard_output(home: Path) -> None:
    program = "import os; print(os.getcwd())"
    assert RealHostCommands().run([sys.executable, "-c", program], cwd=home) == f"{home}\n"


def test_which_finds_a_program_or_nothing() -> None:
    assert RealHostCommands().which("sh") is not None
    assert RealHostCommands().which("no-such-program") is None


@pytest.mark.parametrize(
    "args", [["no-such-program"], [sys.executable, "-c", "raise SystemExit(3)"]]
)
def test_failed_run_is_a_tutor_error(args: list[str]) -> None:
    with pytest.raises(TutorError) as caught:
        RealHostCommands().run(args)
    assert args[0] in caught.value.summary


def test_slow_run_is_a_tutor_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def too_slow(*args: object, **kwargs: object) -> None:
        assert kwargs["timeout"] == 30
        raise subprocess.TimeoutExpired("slow", 30)

    monkeypatch.setattr(subprocess, "run", too_slow)
    with pytest.raises(TutorError):
        RealHostCommands().run(["slow"])
