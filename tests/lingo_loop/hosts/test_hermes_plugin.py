from __future__ import annotations

import ast
import importlib.util
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from lingo_loop.hook import run_hook
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import Fact, RememberCall, open_memory
from tests.lingo_loop.fakes import calls_of, fake_program
from tests.lingo_loop.hosts.test_plugin_events import ADDRESSES, MESSAGE, PHONE
from tests.lingo_loop.memory import test_database
from tests.lingo_loop.test_hook import make

folder = test_database.folder
PLUGIN_FOLDER = Path(__file__).parents[3] / "src" / "lingo_loop" / "hosts" / "hermes" / "plugin"
Hooks = dict[str, Callable[..., Any]]


@pytest.fixture(autouse=True)
def no_hermes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "hermes_cli.config", None)


def hermes_config(monkeypatch: pytest.MonkeyPatch, model: object) -> None:
    config = ModuleType("hermes_cli.config")
    config.load_config = lambda: {"model": model}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "hermes_cli", ModuleType("hermes_cli"))
    monkeypatch.setitem(sys.modules, "hermes_cli.config", config)


def load() -> ModuleType:
    """Load the plugin from its file, as Hermes does."""
    spec = importlib.util.spec_from_file_location(
        "lingo_loop_plugin", PLUGIN_FOLDER / "__init__.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Context:
    def __init__(self, **settings: str) -> None:
        self.settings = settings
        self.hooks: Hooks = {}

    def get_config(self, key: str) -> str | None:
        return self.settings.get(key)

    def register_hook(self, name: str, function: Callable[..., Any]) -> None:
        self.hooks[name] = function


def register(program: Path, folder: Path) -> Hooks:
    context = Context(program=str(program), folder=str(folder))
    load().register(context)
    return context.hooks


def message(hooks: Hooks, text: object = PHONE, platform: str = "cli") -> Any:
    return hooks["pre_llm_call"](
        session_id="s-1", turn_id="turn-7", user_message=text, platform=platform, model="m"
    )


def reply(hooks: Hooks, platform: str = "cli") -> Any:
    return hooks["post_llm_call"](
        session_id="s-1", turn_id="turn-7", assistant_response="Nice.", platform=platform
    )


def compaction(hooks: Hooks, new: str = "s-2", old: str = "s-1") -> Any:
    return hooks["post_compaction"](session_id=new, old_session_id=old, kind="summarize")


def test_the_state_text_reaches_the_model(folder: LearnerFolder) -> None:
    make(folder)
    story = "I adopted a grey cat."
    run_hook("message", "hermes", folder, json_of(text=story))
    with open_memory(folder) as memory:
        memory.remember(
            RememberCall(messages=[story], facts=[Fact(kind="story", text=story, message=story)])
        )
    run_hook("start", "hermes", folder, json_of(event="start", message_id=None, text=""))

    result = message(register(Path(sys.executable).with_name("tutor"), folder.root))

    assert set(result) == {"context"}
    assert story in result["context"]


def test_the_packages_of_hermes_do_not_reach_tutor(
    folder: LearnerFolder, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(folder)
    (home / "click.py").write_text("raise ImportError\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(home))

    result = message(register(Path(sys.executable).with_name("tutor"), folder.root))

    assert result["context"].startswith("LEARNER STATE.")


def json_of(**changes: object) -> str:
    return json.dumps({**MESSAGE, **changes})


def test_the_form_of_the_events(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hermes_config(monkeypatch, {"provider": "anthropic"})
    program = fake_program(home / "tutor", prints="Said.")
    hooks = register(program, home / "learner")

    assert message(hooks) == {"context": "Said."}
    assert reply(hooks) is None
    assert compaction(hooks) is None

    calls = calls_of(program)
    assert [args for args, _ in calls] == [
        ["hook", event, "--host", "hermes", "--folder", str(home / "learner")]
        for event in ("message", "reply", "start")
    ]
    assert [sent for _, sent in calls] == [
        MESSAGE,
        {**MESSAGE, "event": "reply", "message_id": None, "text": "Nice."},
        {**MESSAGE, "event": "start", "chat_id": "s-2", "message_id": None, "text": ""},
    ]


@pytest.mark.parametrize(
    ("parts", "text"),
    [
        (
            [
                {"type": "text", "text": PHONE},
                {"type": "image_url", "image_url": {"url": "data:,"}},
                {"type": "text", "text": "It is fast."},
            ],
            f"{PHONE}\nIt is fast.",
        ),
        ([{"type": "image_url", "image_url": {"url": "data:,"}}], ""),
    ],
)
def test_the_typed_parts(home: Path, parts: list[object], text: str) -> None:
    program = fake_program(home / "tutor")

    assert message(register(program, home), parts) is None

    assert calls_of(program)[0][1]["text"] == text


@pytest.mark.parametrize(
    ("platform", "channel"), [("telegram", "telegram"), ("cli", "app"), ("discord", "app")]
)
def test_the_channel(home: Path, platform: str, channel: str) -> None:
    program = fake_program(home / "tutor")

    message(register(program, home), platform=platform)

    assert calls_of(program)[0][1]["channel"] == channel


@pytest.mark.parametrize(
    "platform", ["cron", "subagent", "curator", "webhook", "push", "kanban", "tool"]
)
def test_no_person_wrote(home: Path, platform: str) -> None:
    program = fake_program(home / "tutor", prints="Said.")
    hooks = register(program, home)

    assert message(hooks, platform=platform) is None
    reply(hooks, platform=platform)
    compaction(hooks)
    compaction(hooks, new="s-3", old="s-2")

    assert calls_of(program) == []


@pytest.mark.parametrize(
    "fault", [None, {"sleeps": 3}, {"exit_code": 1}], ids=["missing", "slow", "error"]
)
def test_the_chat_goes_on(home: Path, fault: dict[str, int] | None) -> None:
    program = home / "tutor"
    if fault is not None:
        fake_program(program, prints="Said.", **fault)
    hooks = register(program, home)
    start = time.monotonic()

    assert message(hooks) is None

    assert time.monotonic() - start < 2.5


@pytest.mark.parametrize(
    ("model", "provider"),
    [
        ({"provider": "anthropic"}, "anthropic"),
        ({"provider": "anthropic", "base_url": "https://proxy.example/v1"}, None),
        ("some-model", None),
    ],
)
def test_the_provider(
    home: Path, monkeypatch: pytest.MonkeyPatch, model: object, provider: str | None
) -> None:
    hermes_config(monkeypatch, model)
    program = fake_program(home / "tutor")

    message(register(program, home))

    assert calls_of(program)[0][1]["provider"] == provider


def test_no_provider_with_no_module(home: Path) -> None:
    program = fake_program(home / "tutor")

    message(register(program, home))

    assert calls_of(program)[0][1]["provider"] is None


@pytest.mark.parametrize(("provider", "address", "company"), ADDRESSES)
def test_the_address_rule(provider: str, address: object, company: str | None) -> None:
    assert load()._company_of(provider, address) == company


def test_a_path_with_a_space(home: Path) -> None:
    program = fake_program(home / "my programs" / "tutor", prints="Said.")
    hooks = register(program, home / "my folder")

    assert message(hooks) == {"context": "Said."}
    assert calls_of(program)[0][0][-1] == str(home / "my folder")


def test_only_the_stdlib() -> None:
    tree = ast.parse((PLUGIN_FOLDER / "__init__.py").read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "." for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]

    assert {name.split(".")[0] for name in names} <= sys.stdlib_module_names
    assert "name: lingo-loop\n" in (PLUGIN_FOLDER / "plugin.yaml").read_text(encoding="utf-8")
