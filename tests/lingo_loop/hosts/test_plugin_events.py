from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest

from lingo_loop.hosts.hermes import events as hermes
from lingo_loop.hosts.openclaw import events as openclaw
from lingo_loop.hosts.plugin_events import PLUGIN, PROFILE, company_of
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import FoundMessage, FoundSource, open_memory
from tests.lingo_loop.memory import test_database
from tests.lingo_loop.test_hook import FIXTURES, NOW, clock, make, run

folder = test_database.folder
PHONE = "Yesterday I bought new phone."
READERS = {"hermes": hermes.read_event, "openclaw": openclaw.read_event}
MESSAGE: dict[str, object] = {
    "event": "message",
    "chat_id": "s-1",
    "message_id": "turn-7",
    "text": PHONE,
    "provider": "anthropic",
    "channel": "app",
}
ADDRESSES: list[tuple[str, object, str | None]] = [
    ("anthropic", None, "anthropic"),
    ("anthropic", "", "anthropic"),
    ("anthropic", "https://api.anthropic.com", "anthropic"),
    ("anthropic", "https://API.Anthropic.com:443/v1", "anthropic"),
    ("anthropic", "https://chatgpt.com/backend-api", None),
    ("openai", "https://api.openai.com/v1", "openai"),
    ("openai-codex", "https://chatgpt.com/backend-api", "openai-codex"),
    ("openai", "https://api.anthropic.com", None),
    ("my-proxy", None, "my-proxy"),
    ("my-proxy", "https://api.openai.com/v1", None),
    ("anthropic", "https://proxy.example/v1", None),
    ("anthropic", "https://api.anthropic.com.proxy.example", None),
    ("anthropic", "https://notanthropic.com", None),
    ("anthropic", "http://[", None),
    ("anthropic", 5, None),
]


def stored(folder: LearnerFolder) -> list[tuple[object, ...]]:
    return test_database.query(folder.memory, "SELECT origin, state, text, day FROM messages")


@pytest.mark.parametrize("host", ["codex", "hermes", "openclaw"])
def test_the_day_of_a_recorded_message(folder: LearnerFolder, host: str) -> None:
    make(folder)
    raw = (FIXTURES.parent / host / "message.json").read_text(encoding="utf-8")

    run(folder, host, "message", raw)

    assert stored(folder) == [("live", "unchecked", PHONE, "2026-03-02")]


@pytest.mark.parametrize(("host", "state"), [("hermes", "unknown_form"), ("openclaw", "unchecked")])
def test_a_note_in_brackets_is_no_english(folder: LearnerFolder, host: str, state: str) -> None:
    make(folder)
    raw = json.dumps({**MESSAGE, "text": "[voice message] I goed home."})

    run(folder, host, "message", raw)

    assert stored(folder) == [("live", state, "[voice message] I goed home.", "2026-03-02")]


@pytest.mark.parametrize("host", ["hermes", "openclaw"])
@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        json.dumps({k: v for k, v in MESSAGE.items() if k != "provider"}),
        json.dumps({**MESSAGE, "more": 1}),
        json.dumps({**MESSAGE, "channel": "mail"}),
        json.dumps({**MESSAGE, "text": 5}),
        json.dumps({**MESSAGE, "message_id": None}),
        json.dumps({**MESSAGE, "provider": 5}),
        json.dumps({**MESSAGE, "event": "reply", "message_id": None}),
    ],
)
def test_another_form_gives_nothing(folder: LearnerFolder, host: str, raw: str) -> None:
    make(folder)

    assert READERS[host]("message", raw) is None
    run(folder, host, "message", raw)
    assert stored(folder) == []


@pytest.mark.parametrize("host", ["hermes", "openclaw"])
@pytest.mark.parametrize(("name", "channel"), [("message", "app"), ("telegram", "telegram")])
def test_the_saved_input_of_telegram(
    folder: LearnerFolder, host: str, name: str, channel: str
) -> None:
    make(folder)
    found = tuple(
        FoundMessage(f"I has the dog number {n} at home", NOW - timedelta(days=n))
        for n in range(640)
    )
    with open_memory(folder, clock) as memory:
        memory.store_counts([FoundSource("claude_code", found)])
    raw = (FIXTURES.parent / host / f"{name}.json").read_text(encoding="utf-8")

    state = run(folder, host, "message", raw)

    assert f"Channel: {channel}." in state
    assert ("Import offer" in state) is (channel == "app")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_the_names() -> None:
    assert (PROFILE, PLUGIN) == ("english-teacher", "lingo-loop")


def test_the_folders(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    profile = home / ".hermes" / "profiles" / "english-teacher"
    assert (hermes.hermes_home(), hermes.profile_folder()) == (home / ".hermes", profile)
    assert openclaw.profile_folder() == home / ".openclaw-english-teacher"
    monkeypatch.setenv("HERMES_HOME", str(home / "h" / "profiles" / "other"))
    assert hermes.hermes_home() == home / "h"


def test_the_home_of_openclaw(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def of(value: str) -> Path:
        monkeypatch.setenv("OPENCLAW_HOME", value)
        assert openclaw.profile_folder() == openclaw.openclaw_home() / ".openclaw-english-teacher"
        return openclaw.openclaw_home()

    for value in ("", "  ", "undefined", "null"):
        assert of(value) == home
    assert of("~/svc") == home / "svc"
    assert of(str(home / "other")) == home / "other"
    monkeypatch.chdir(home)
    assert of("relative") == Path.cwd() / "relative"


@pytest.mark.parametrize("in_profile", [False, True])
@pytest.mark.parametrize(
    ("config", "provider"),
    [
        ("model:\n  provider: anthropic\n", "anthropic"),
        ("model:\n  provider: anthropic\n  base_url: https://proxy.example/v1\n", None),
        ("model: some-model\n", None),
        ("model: [", None),
        (None, None),
    ],
)
def test_the_provider_of_a_hermes_profile(
    monkeypatch: pytest.MonkeyPatch, config: str | None, provider: str | None, in_profile: bool
) -> None:
    if config is not None:
        write(hermes.profile_folder() / "config.yaml", config)
    if in_profile:
        monkeypatch.setenv("HERMES_HOME", str(hermes.profile_folder()))

    assert hermes.ai_provider() == provider


def of_model(model: object, **more: object) -> str:
    return json.dumps({"agents": {"defaults": {"model": model}}, **more})


@pytest.mark.parametrize(
    ("config", "provider"),
    [
        (of_model({"primary": "anthropic/some-model"}), "anthropic"),
        (of_model("anthropic/some-model"), "anthropic"),
        (of_model("some-model"), None),
        (
            of_model(
                "anthropic/some-model",
                models={"providers": {"anthropic": {"baseUrl": "https://proxy.example"}}},
            ),
            None,
        ),
        ("{}", None),
        ("{", None),
        (None, None),
    ],
)
def test_the_provider_of_an_openclaw_profile(config: str | None, provider: str | None) -> None:
    if config is not None:
        write(openclaw.profile_folder() / "openclaw.json", config)

    assert openclaw.ai_provider() == provider


@pytest.mark.parametrize(("provider", "address", "company"), ADDRESSES)
def test_company_of(provider: str, address: object, company: str | None) -> None:
    assert company_of(provider, address) == company
