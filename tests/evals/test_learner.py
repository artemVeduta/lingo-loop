"""The model learner, with a fake runner."""

import json
from typing import Any

import pytest

from evals.claude_code import ClaudeRun, parse_stream
from evals.learner import write_message


@pytest.fixture(autouse=True)
def no_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("evals.learner.clean_env", lambda folder, extra: {"PATH": "x"})


class FakeRun:
    def __init__(self, text: str = "I go home.") -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.text = text

    def __call__(self, prompt: str, **options: Any) -> ClaudeRun:
        assert list(options["folder"].iterdir()) == []
        self.calls.append((prompt, options))
        block = {"type": "text", "text": self.text}
        line = {"type": "assistant", "message": {"content": [block]}}
        return parse_stream(json.dumps(line))


def test_one_call_with_no_tools_and_no_config_of_the_user():
    fake = FakeRun()
    run = write_message(
        "You are Mila.", [("learner", "hi"), ("teacher", "Hello!")], "Answer.", run=fake
    )
    assert run.text == "I go home."
    ((prompt, options),) = fake.calls
    for text in ('"learner": "hi"', '"teacher": "Hello!"', "Answer."):
        assert text in prompt
    assert (options["model"], options["max_usd"]) == ("claude-haiku-5-5", 0.02)
    assert options["env"] == {"PATH": "x"}
    flags = options["options"]
    assert flags[:4] == ["--tools", "", "--disable-slash-commands", "--system-prompt"]
    assert "You are Mila." in flags[4] and len(flags) == 5


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (' "I go home."\n', "I go home."),
        ("“I go home.”", "I go home."),
        ('He said "go".', 'He said "go".'),
        ("  ", ""),
    ],
)
def test_the_message_has_no_quotation_marks_around_it(text: str, message: str):
    assert write_message("s", [], "t", run=FakeRun(text)).text == message
