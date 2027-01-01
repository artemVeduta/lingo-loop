from __future__ import annotations

from pathlib import Path

import pytest

from lingo_loop.hosts.codex.events import ai_provider, codex_home, read_event

FIXTURES = Path(__file__).parents[1] / "fixtures" / "codex"


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(("name", "compacted"), [("start", False), ("compact", True)])
def test_a_start(name: str, compacted: bool) -> None:
    event = read_event("start", fixture(name))

    assert event is not None
    assert (event.host, event.chat_id, event.compacted) == ("codex", "s-1", compacted)


def test_a_message_and_a_reply() -> None:
    message = read_event("message", fixture("message"))
    reply = read_event("reply", fixture("reply"))

    assert message is not None
    assert (message.message_id, message.text) == ("turn-7", "Yesterday I bought new phone.")
    assert reply is not None
    assert reply.text == "Nice. What phone did you buy?"


@pytest.mark.parametrize("raw", ["{", "[]", '{"session_id": "s-1"}'])
def test_another_form_gives_nothing(raw: str) -> None:
    assert read_event("message", raw) is None


def test_the_home_of_codex(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert codex_home() == home / ".codex"
    monkeypatch.delenv("CODEX_HOME")
    assert codex_home() == home / ".codex"
    monkeypatch.setenv("CODEX_HOME", str(home / "other"))
    assert codex_home() == home / "other"


@pytest.mark.parametrize(
    ("config", "provider"),
    [
        (None, "openai"),
        ('model = "some-model"', "openai"),
        ('model_provider = "my-proxy"', "my-proxy"),
        ('openai_base_url = "https://proxy.example/v1"', None),
        ('openai_base_url = "https://api.openai.com/v1"', "openai"),
        (
            'model_provider = "anthropic"\n[model_providers.anthropic]\n'
            'base_url = "https://proxy.example/v1"',
            None,
        ),
        ("model_providers = 1\nmodel_provider = 'x'", "x"),
        ("model_provider = ", None),
    ],
)
def test_the_provider_of_codex(home: Path, config: str | None, provider: str | None) -> None:
    if config is not None:
        codex_home().mkdir()
        (codex_home() / "config.toml").write_text(config, encoding="utf-8")

    assert ai_provider() == provider
