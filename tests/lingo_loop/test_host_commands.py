from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lingo_loop import host_commands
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


def test_a_run_can_have_its_own_time_limit() -> None:
    with pytest.raises(TutorError):
        RealHostCommands().run(_python("import time; time.sleep(5)"), seconds=0.1)


def _python(program: str) -> list[str]:
    return [sys.executable, "-c", program]


def test_ask_gives_the_first_accepted_line() -> None:
    # The program answers only while its input stays open.
    program = (
        "import sys\n"
        "for line in sys.stdin:\n"
        "    print('note', flush=True)\n"
        "    print('answer to ' + line.strip(), flush=True)\n"
    )
    answer = RealHostCommands().ask(
        _python(program), ["one", "two"], lambda line: line.startswith("answer to two")
    )
    assert answer == "answer to two"


@pytest.mark.parametrize("args", [["no-such-program"], _python("pass")])
def test_ask_with_no_answer_is_a_tutor_error(args: list[str]) -> None:
    with pytest.raises(TutorError) as caught:
        RealHostCommands().ask(args, ["one"] * 100_000, lambda line: True)
    assert args[0] in caught.value.summary


def test_a_silent_program_is_stopped(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert host_commands.ASK_SECONDS == 10
    monkeypatch.setattr(host_commands, "ASK_SECONDS", 0.2)
    pid = home / "pid"
    program = f"import os, time; open({str(pid)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    with pytest.raises(TutorError):
        RealHostCommands().ask(_python(program), ["one"], lambda line: True)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid.read_text()), 0)


def test_a_silent_child_of_the_program_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    # Codex is a launcher that starts a second program, which holds the same output.
    monkeypatch.setattr(host_commands, "ASK_SECONDS", 0.2)
    program = "import subprocess, sys; subprocess.run([sys.executable, '-c', 'import time; time.sleep(30)'])"
    started = time.monotonic()
    with pytest.raises(TutorError):
        RealHostCommands().ask(_python(program), [], lambda line: True)
    assert time.monotonic() - started < 10
