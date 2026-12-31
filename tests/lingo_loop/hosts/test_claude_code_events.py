from __future__ import annotations

import json
from pathlib import Path

import pytest

from lingo_loop.hosts.claude_code.events import ai_provider, read_event
from lingo_loop.memory import HostEvent

FIXTURES = Path(__file__).parents[1] / "fixtures" / "claude_code"


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("start", HostEvent("start", "claude_code", "chat-1", provider="anthropic")),
        (
            "compact",
            HostEvent("start", "claude_code", "chat-1", compacted=True, provider="anthropic"),
        ),
        (
            "message",
            HostEvent(
                "message",
                "claude_code",
                "chat-1",
                "prompt-1",
                "Yesterday I bought new phone.",
                provider="anthropic",
            ),
        ),
        (
            "reply",
            HostEvent(
                "reply",
                "claude_code",
                "chat-1",
                text="You can say: I bought a new phone.",
                provider="anthropic",
            ),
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


def _message(prompt: str) -> HostEvent:
    raw = json.dumps({"session_id": "chat-1", "prompt_id": "prompt-1", "prompt": prompt})
    event = read_event("message", raw)
    assert event is not None
    return event


@pytest.mark.parametrize(
    "prompt",
    [
        "<task-notification>\n<status>completed</status>\n</task-notification>",
        '<cross-session-message from="a">Hi</cross-session-message>',
        '\n<channel source="x">Hi</channel>',
    ],
)
def test_a_wrapper_of_the_host_is_an_unknown_form(prompt: str) -> None:
    event = _message(prompt)
    assert event.unknown_form
    assert event.text == prompt


@pytest.mark.parametrize(
    "prompt",
    [
        "I like <b>this</b> word.",
        "<b>Hello</b>",
        "<task-notification> is a strange word",
        "Look: <my-tag>a</my-tag>",
        '<pasted_content id="1">a</pasted_content id="1">',
    ],
)
def test_a_text_of_the_learner_is_a_known_form(prompt: str) -> None:
    assert not _message(prompt).unknown_form


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({}, "anthropic"),
        ({"ANTHROPIC_BASE_URL": "https://api.anthropic.com"}, "anthropic"),
        ({"ANTHROPIC_BASE_URL": "https://proxy.example"}, None),
        ({"ANTHROPIC_BASE_URL": "http://[broken"}, None),
        *(
            ({f"CLAUDE_CODE_USE_{name}": "1"}, None)
            for name in ("BEDROCK", "VERTEX", "FOUNDRY", "MANTLE", "ANTHROPIC_AWS", "GATEWAY")
        ),
        ({"CLAUDE_CODE_USE_BEDROCK": "0"}, "anthropic"),
        ({"CLAUDE_CODE_USE_POWERSHELL_TOOL": "1"}, "anthropic"),
    ],
)
def test_ai_provider(
    environment: dict[str, str], expected: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    assert ai_provider() == expected
