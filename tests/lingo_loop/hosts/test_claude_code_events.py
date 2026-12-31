from __future__ import annotations

from pathlib import Path

import pytest

from lingo_loop.hosts.claude_code.events import read_event
from lingo_loop.memory import HostEvent

FIXTURES = Path(__file__).parents[1] / "fixtures" / "claude_code"


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("start", HostEvent("start", "claude_code", "chat-1")),
        ("compact", HostEvent("start", "claude_code", "chat-1", compacted=True)),
        (
            "message",
            HostEvent(
                "message", "claude_code", "chat-1", "prompt-1", "Yesterday I bought new phone."
            ),
        ),
        (
            "reply",
            HostEvent("reply", "claude_code", "chat-1", text="You can say: I bought a new phone."),
        ),
    ],
)
def test_reader(name: str, expected: HostEvent) -> None:
    assert read_event(expected.event, fixture(name)) == expected


def test_paste_marks() -> None:
    event = read_event("message", fixture("paste"))
    assert event is not None
    assert event.text == "Is this ok? [removed]"


@pytest.mark.parametrize(
    ("event", "raw"),
    [
        ("start", ""),
        ("start", "{"),
        ("start", "[]"),
        ("start", "{}"),
        ("message", '{"session_id": "chat-1", "prompt": "Hello."}'),
        ("message", '{"session_id": "chat-1", "prompt_id": "prompt-1"}'),
        ("reply", '{"session_id": "chat-1", "last_assistant_message": null}'),
        ("other", '{"session_id": "chat-1"}'),
    ],
)
def test_input_of_another_form_gives_nothing(event: str, raw: str) -> None:
    assert read_event(event, raw) is None
