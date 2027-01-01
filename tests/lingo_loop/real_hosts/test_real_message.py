"""Real messages in each new host, with the real program, plugin or hooks, `tutor` and memory."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from lingo_loop.teaching import teaching_text

from .stub_model import KEY, MODEL, REPLY, StubModel

pytestmark = pytest.mark.real_host

IMAGES = {
    "hermes": "nousresearch/hermes-agent:v1.1.2",
    "openclaw": "ghcr.io/openclaw/openclaw:2026.12.23",
}
MESSAGE = "Yesterday I bought new phone."
OLD_MESSAGE = "My sister live in a big house."
# The later messages of the same chat, and OpenClaw gets the last one in a new process.
LATER = {
    "hermes": ["It have a good camera."],
    "openclaw": ["It have a good camera.", "I take many photo with it."],
}
TOOLS = ("forget", "import_messages", "recall", "remember")
STATE = "LEARNER STATE. This replaces each older learner state in this chat."
# The fixture `home` changes these variables before each test.
REAL_CODEX_HOME = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _in_container(host: str, wheel: Path) -> dict[str, Any]:
    """Run `in_container.py` as this user, with nothing of this computer but three mounts."""
    uv = shutil.which("uv")
    assert uv
    name = f"gh42-{host}-{uuid.uuid4().hex[:8]}"
    env = {
        "HOME": "/tmp/home",
        "HERMES_HOME": "/tmp/home/.hermes",
        "LINGO_LOOP_HOME": "/tmp/learner",
        "TERM": "xterm-256color",
    }
    mounts = {
        wheel: f"/wheel/{wheel.name}",
        Path(uv).resolve(): "/uv",
        Path(__file__).parent: "/real_hosts",
    }
    command = ["docker", "run", "--rm", "--init", "--name", name, "--entrypoint", "python3"]
    command += ["--user", f"{os.getuid()}:{os.getgid()}", "--workdir", "/tmp"]
    for key, value in env.items():
        command += ["--env", f"{key}={value}"]
    for source, target in mounts.items():
        command += ["--volume", f"{source}:{target}:ro"]
    command += [IMAGES[host], "-B", "/real_hosts/in_container.py", host, OLD_MESSAGE, MESSAGE, *LATER[host]]
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=600, check=False)
    finally:
        stop = ["docker", "rm", "--force", "--volumes", name]
        subprocess.run(stop, capture_output=True, check=False)
    assert done.returncode == 0, done.stderr[-6000:]
    return json.loads(done.stdout.splitlines()[-1])


def _said(request: dict[str, Any]) -> list[tuple[str, str]]:
    """Give the role and the content of each message of the learner and of the teacher."""
    return [
        (message["role"], json.dumps(message["content"]))
        for message in request["messages"]
        if message["role"] in ("user", "assistant")
    ]


@pytest.mark.parametrize("host", IMAGES)
def test_one_chat_in_a_container(host: str, built_wheel: Path) -> None:
    found = _in_container(host, built_wheel)
    print(found["version"])

    sent = [MESSAGE, *LATER[host]]
    assert found["replies"] == [[REPLY]] * len(sent)
    assert found["messages"] == [["live", text] for text in sent]
    assert len(found["chats"]) == 1
    # The memory keeps one of two equal replies of a chat.
    assert found["teacher_texts"] == [["reply", REPLY]]

    request, *later = found["requests"]
    assert len(later) == len(LATER[host])
    # The host keeps the chat and its state text, so each later request has all that was said.
    turns = [turn for text in sent for turn in (("user", text), ("assistant", REPLY))]
    for number, following in enumerate(later, start=1):
        expected = turns[: 2 * number + 1]
        # OpenClaw puts a message of its own before the chat.
        said = _said(following)[-len(expected) :]
        assert [role for role, _ in said] == [role for role, _ in expected]
        assert all(text in content for (_, content), (_, text) in zip(said, expected, strict=True))
        assert json.dumps(following["messages"]).count(STATE) == 1
    prefix = "mcp__tutor__" if host == "hermes" else "tutor__"
    tools = sorted(tool["function"]["name"] for tool in request["tools"])
    assert tools == [prefix + name for name in TOOLS]
    texts = json.dumps(request["messages"])
    assert texts.count(teaching_text().strip().splitlines()[0]) == 1
    assert texts.count(STATE) == 1
    assert "WRONG-RULES" not in texts

    if host == "hermes":
        model = YAML(typ="safe", pure=True).load(found["settings"]["config.yaml"])["model"]
        assert (model["default"], model["api_key"]) == (MODEL, KEY)
        assert f"INVENTED_API_KEY={KEY}" in found["settings"][".env"]
        assert "discord" in found["platform_tools"]
        assert all(tools == ["tutor"] for tools in found["platform_tools"].values())

    assert found["doctor"]["summary"] == "Everything works."
    assert all(line.startswith("OK") for line in found["doctor"]["details"])
    assert found["again"]["summary"] == "Everything is up to date."
    assert found["imported"] == [OLD_MESSAGE]


def test_one_message_in_codex(home: Path) -> None:
    learner = home / "lingo-loop"
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "CODEX_HOME": str(home / ".codex"),
        "LINGO_LOOP_HOME": str(learner),
    }
    (home / ".codex").mkdir()
    tutor = Path(sys.executable).with_name("tutor")
    subprocess.run([tutor, "init", "--provider", "codex", "--yes"], env=env, check=True)

    config = REAL_CODEX_HOME / "config.toml"
    before = config.read_bytes() if config.exists() else None
    real = env | {"CODEX_HOME": str(REAL_CODEX_HOME)}
    login = subprocess.run(["codex", "login", "status"], env=real, capture_output=True, check=False)
    command = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config"]
    command += ["--dangerously-bypass-hook-trust", "-C", str(learner)]
    command += ["-c", f'projects={{"{learner}"={{trust_level="trusted"}}}}']
    print("The model is", "a real one." if login.returncode == 0 else "the stub.")
    if login.returncode != 0:
        real = env
        address = StubModel().address
        provider = f'{{name="stub", base_url="{address}", wire_api="responses"}}'
        command += ["-c", f"model_providers.stub={provider}", "-c", 'model_provider="stub"']
        command += ["-c", f'model="{MODEL}"']
    done = subprocess.run(
        [*command, MESSAGE],
        env=real,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    after = config.read_bytes() if config.exists() else None

    # No output of Codex is shown, because it can name what is in the real home.
    assert done.returncode == 0, "Codex gave an error."
    assert before == after, "The config of the person has other bytes."
    reply = done.stdout.strip()
    assert reply
    db = sqlite3.connect(learner / "memory.sqlite3")
    messages = db.execute("SELECT origin, text FROM messages").fetchall()
    texts = db.execute("SELECT kind, text FROM teacher_texts").fetchall()
    db.close()
    assert messages == [("live", MESSAGE)]
    assert texts == [("reply", reply)]
