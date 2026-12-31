from __future__ import annotations

import json
import resource
import shutil
import subprocess
import sys
import time
from pathlib import Path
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
PLUGIN_FOLDER = Path(__file__).parents[3] / "src" / "lingo_loop" / "hosts" / "openclaw" / "plugin"
DRIVER = Path(__file__).with_name("openclaw_plugin.mjs")
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="Node is not installed.")

Call = tuple[str, dict[str, Any], dict[str, Any]]
PERSON: dict[str, Any] = {
    "sessionId": "s-1",
    "sessionKey": "agent:main:main",
    "runId": "turn-7",
    "trigger": "user",
    "modelProviderId": "anthropic",
}


def message(event: dict[str, Any] | None = None, **ctx: Any) -> Call:
    return ("before_prompt_build", {"prompt": PHONE, **(event or {})}, {**PERSON, **ctx})


def reply(content: object = None, success: bool = True, **ctx: Any) -> Call:
    said = content if content is not None else [{"type": "text", "text": "Nice."}]
    messages = [
        {"role": "assistant", "content": [{"type": "text", "text": "Old."}]},
        {"role": "user", "content": PHONE},
        {"role": "assistant", "content": said},
        {"role": "toolResult", "content": [{"type": "text", "text": "tool"}]},
    ]
    return ("agent_end", {"messages": messages, "success": success}, {**PERSON, **ctx})


def compaction(**ctx: Any) -> Call:
    return ("after_compaction", {"messageCount": -1}, ctx or {**PERSON})


def _few_files() -> None:
    """Give the new process a low limit of open files."""
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))


def chat(
    program: Path,
    folder: Path,
    *calls: Call,
    config: dict[str, Any] | None = None,
    registrations: int = 1,
    together: bool = False,
    no_files: bool = False,
) -> list[Any]:
    assert NODE
    done = subprocess.run(
        [NODE, str(DRIVER), str(PLUGIN_FOLDER / "index.js")],
        input=json.dumps(
            {
                "pluginConfig": {"program": str(program), "folder": str(folder)},
                "config": config or {},
                "registrations": registrations,
                "together": together,
                "noFiles": no_files,
                "calls": calls,
            }
        ),
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=30,
        preexec_fn=_few_files if no_files else None,
    )
    assert done.stderr == ""
    return json.loads(done.stdout)


def sent(program: Path) -> list[dict[str, object]]:
    return [data for _, data in calls_of(program)]


def test_the_state_text_reaches_the_model(folder: LearnerFolder) -> None:
    make(folder)
    story = "I adopted a grey cat."
    run_hook("message", "openclaw", folder, json.dumps({**MESSAGE, "text": story}))
    with open_memory(folder) as memory:
        memory.remember(
            RememberCall(messages=[story], facts=[Fact(kind="story", text=story, message=story)])
        )
    start = {**MESSAGE, "event": "start", "message_id": None, "text": ""}
    run_hook("start", "openclaw", folder, json.dumps(start))
    tutor = Path(sys.executable).with_name("tutor")

    [result] = chat(tutor, folder.root, message(runId="turn-8"))

    assert set(result) == {"prependContext"}
    assert story in result["prependContext"]


def test_the_form_of_the_events(home: Path) -> None:
    program = fake_program(home / "tutor", prints="Said.")

    results = chat(program, home / "learner", message(), reply(), compaction())

    assert results == [{"prependContext": "Said."}, None, None]
    assert [args for args, _ in calls_of(program)] == [
        ["hook", event, "--host", "openclaw", "--folder", str(home / "learner")]
        for event in ("message", "reply", "start")
    ]
    assert sent(program) == [
        MESSAGE,
        {**MESSAGE, "event": "reply", "message_id": None, "text": "Nice."},
        {**MESSAGE, "event": "start", "message_id": None, "text": ""},
    ]


def test_the_message_id(home: Path) -> None:
    program = fake_program(home / "tutor")

    chat(
        program,
        home,
        message({"currentUserMessageId": "msg-3", "currentUserMessage": "Typed."}, runId="run-9"),
        message(runId="run-10", sessionId="s-2"),
    )

    assert [(d["chat_id"], d["message_id"], d["text"]) for d in sent(program)] == [
        ("s-1", "msg-3", "Typed."),
        ("s-2", "run-10", PHONE),
    ]


@pytest.mark.parametrize("together", [False, True], ids=["in turn", "at the same time"])
def test_the_prompt_is_built_again(home: Path, together: bool) -> None:
    program = fake_program(home / "tutor", prints="Said.")

    results = chat(program, home, message(), message(), registrations=3, together=together)

    assert results == [{"prependContext": "Said."}] * 2
    assert len(sent(program)) == 1


def test_three_registrations_add_no_event(home: Path) -> None:
    program = fake_program(home / "tutor")

    chat(program, home, reply(), compaction(), registrations=3)

    assert [data["event"] for data in sent(program)] == ["reply", "start"]


def test_the_text_parts_of_the_reply(home: Path) -> None:
    program = fake_program(home / "tutor")
    parts = [
        {"type": "thinking", "thinking": "Hidden."},
        {"type": "text", "text": "Nice."},
        {"type": "toolCall", "name": "tutor__remember"},
        {"type": "text", "text": "What phone?"},
    ]

    chat(program, home, reply(parts))

    assert [data["text"] for data in sent(program)] == ["Nice.\nWhat phone?"]


def test_no_reply_event(home: Path) -> None:
    program = fake_program(home / "tutor")

    chat(
        program,
        home,
        reply([{"type": "toolCall", "name": "tutor__remember"}]),
        reply(success=False),
        ("agent_end", {"messages": [], "success": True}, PERSON),
    )

    assert sent(program) == []


@pytest.mark.parametrize(
    "ctx",
    [
        {"trigger": "cron"},
        {"trigger": "heartbeat"},
        {"trigger": None},
        {"inputProvenance": {"kind": "inter_session"}},
        {"inputProvenance": {"kind": "internal_system"}},
    ],
)
def test_no_person_wrote(home: Path, ctx: dict[str, Any]) -> None:
    program = fake_program(home / "tutor", prints="Said.")

    results = chat(program, home, message(**ctx), reply(**ctx), compaction())

    assert results == [None, None, None]
    assert sent(program) == []


def test_an_external_user_is_the_person(home: Path) -> None:
    program = fake_program(home / "tutor")

    chat(program, home, message(inputProvenance={"kind": "external_user"}))

    assert len(sent(program)) == 1


def test_a_heartbeat_does_not_hide_the_person(home: Path) -> None:
    program = fake_program(home / "tutor")

    chat(program, home, message(), message(trigger="heartbeat", runId="run-2"), compaction())

    assert [data["event"] for data in sent(program)] == ["message", "start"]


def test_a_compaction_with_only_the_session_key(home: Path) -> None:
    program = fake_program(home / "tutor")
    only_key = {"sessionKey": PERSON["sessionKey"]}

    chat(program, home, compaction(**only_key), message(), compaction(**only_key))

    assert [(d["event"], d["chat_id"]) for d in sent(program)] == [
        ("message", "s-1"),
        ("start", "s-1"),
    ]


@pytest.mark.parametrize(
    ("ctx", "channel"),
    [({"channel": "telegram"}, "telegram"), ({"channel": "webchat"}, "app"), ({}, "app")],
)
def test_the_channel(home: Path, ctx: dict[str, str], channel: str) -> None:
    program = fake_program(home / "tutor")

    chat(program, home, message(**ctx))

    assert sent(program)[0]["channel"] == channel


@pytest.mark.parametrize(
    ("providers", "provider"),
    [
        ({}, "anthropic"),
        ({"anthropic": {"apiKey": "k"}}, "anthropic"),
        ({"other": {"baseUrl": "https://proxy.example/v1"}}, "anthropic"),
        ({"anthropic": {"baseUrl": "https://proxy.example/v1"}}, None),
    ],
)
def test_the_provider(home: Path, providers: dict[str, object], provider: str | None) -> None:
    program = fake_program(home / "tutor")

    chat(program, home, message(), config={"models": {"providers": providers}})

    assert sent(program)[0]["provider"] == provider


@pytest.mark.parametrize(("provider", "address", "company"), ADDRESSES)
def test_the_address_rule(home: Path, provider: str, address: object, company: str | None) -> None:
    program = fake_program(home / "tutor")
    providers = {provider: {"baseUrl": address}}

    chat(
        program,
        home,
        message(modelProviderId=provider),
        config={"models": {"providers": providers}},
    )

    assert sent(program)[0]["provider"] == company


@pytest.mark.parametrize(
    "fault", [None, {"sleeps": 3}, {"exit_code": 1}], ids=["missing", "slow", "error"]
)
def test_the_chat_goes_on(home: Path, fault: dict[str, int] | None) -> None:
    program = home / "tutor"
    if fault is not None:
        fake_program(program, prints="Said.", **fault)
    start = time.monotonic()

    assert chat(program, home, message()) == [None]

    assert time.monotonic() - start < 2.5


def test_no_free_file_for_the_program(home: Path) -> None:
    program = fake_program(home / "tutor", prints="Said.")

    results = chat(program, home, message(), reply(), no_files=True)

    assert results == [None, None]
    assert sent(program) == []


def test_a_path_with_a_space(home: Path) -> None:
    program = fake_program(home / "my programs" / "tutor", prints="Said.")

    results = chat(program, home / "my folder", message())

    assert results == [{"prependContext": "Said."}]
    assert calls_of(program)[0][0][-1] == str(home / "my folder")


def test_the_files_of_the_plugin() -> None:
    def read(name: str) -> Any:
        return json.loads((PLUGIN_FOLDER / name).read_text(encoding="utf-8"))

    assert read("package.json")["type"] == "module"
    assert read("package.json")["openclaw"] == {"extensions": ["./index.js"]}
    assert read("openclaw.plugin.json")["id"] == "lingo-loop"
    assert read("openclaw.plugin.json")["configSchema"]["required"] == ["program", "folder"]
