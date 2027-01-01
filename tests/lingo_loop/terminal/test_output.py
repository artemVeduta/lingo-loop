from __future__ import annotations

import json
import threading

import click
import pytest
from click.testing import CliRunner

from lingo_loop.errors import TutorError
from lingo_loop.terminal import output
from lingo_loop.terminal.output import Result, prints_result


def _command(outcome: Result | TutorError, wait: float = 0) -> click.Command:
    @click.command()
    @prints_result("Working.")
    def command() -> Result:
        threading.Event().wait(wait)
        if isinstance(outcome, TutorError):
            raise outcome
        return outcome

    return command


def test_text_has_summary_details_and_action() -> None:
    command = _command(Result(True, "Done.", ["One.", "Two."], "Start a lesson."))
    result = CliRunner().invoke(command, [])
    assert result.exit_code == 0
    assert result.stdout == "Done.\nOne.\nTwo.\nStart a lesson.\n"
    assert result.stderr == ""


def test_json_has_exactly_four_fields() -> None:
    command = _command(Result(False, "It failed.", action="Try again."))
    result = CliRunner().invoke(command, ["--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout) == {
        "ok": False,
        "summary": "It failed.",
        "details": [],
        "action": "Try again.",
    }


def test_tutor_error_becomes_a_result() -> None:
    result = CliRunner().invoke(_command(TutorError("It failed.", "Try again.")), [])
    assert result.exit_code == 1
    assert result.stdout == "It failed.\nTry again.\n"
    assert "Traceback" not in result.output


def test_long_command_says_what_it_does(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(output, "SLOW_SECONDS", 0.01)
    result = CliRunner().invoke(_command(Result(True, "Done."), wait=0.2), ["--json"])
    assert result.stderr == "Working.\n"
    assert json.loads(result.stdout)["ok"] is True


def test_a_command_that_asks_has_no_line_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(output, "SLOW_SECONDS", 0.01)

    @click.command()
    @prints_result(None)
    def command() -> Result:
        threading.Event().wait(0.1)
        return Result(True, "Done.")

    assert CliRunner().invoke(command, []).output == "Done.\n"
