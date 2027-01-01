from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import Awaitable, Callable
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from mcp import types
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from lingo_loop.hosts.setup import HOSTS
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import CANNOT_KEEP, CANNOT_READ, FoundMessage, FoundSource, open_memory
from lingo_loop.teaching import fixed_copy
from lingo_loop.tool_server import PROVIDERS
from tests.lingo_loop.fakes import FakeHostCommands
from tests.lingo_loop.histories import claude_history, hermes_database, openclaw_database
from tests.lingo_loop.memory import test_database
from tests.lingo_loop.test_hook import TUTOR, clock, hook, make

folder = test_database.folder


def _args(folder: LearnerFolder, code: str = TUTOR, host: str = "claude_code") -> list[str]:
    return ["-c", code, "mcp", "--host", host, "--folder", str(folder.root)]


def session[T](args: list[str], use: Callable[[Client], Awaitable[T]]) -> T:
    """Start the real command, and give its client to `use`."""
    server = StdioServerParameters(command=sys.executable, args=args, env=dict(os.environ))

    async def run() -> T:
        async with Client(server, mode="legacy") as client:
            return await use(client)

    return asyncio.run(run())


def answers(
    folder: LearnerFolder,
    *calls: tuple[str, dict[str, Any]],
    code: str = TUTOR,
    args: list[str] | None = None,
) -> list[tuple[bool, str]]:
    async def use(client: Client) -> list[tuple[bool, str]]:
        found: list[tuple[bool, str]] = []
        for name, arguments in calls:
            result = await client.call_tool(name, arguments)
            (content,) = result.content
            assert isinstance(content, types.TextContent)
            found.append((bool(result.is_error), content.text))
        return found

    return session(args or _args(folder, code), use)


def dump(folder: LearnerFolder) -> list[str]:
    with closing(sqlite3.connect(folder.memory)) as db:
        return list(db.iterdump())


def test_four_tools(folder: LearnerFolder) -> None:
    async def use(client: Client) -> list[types.Tool]:
        return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in session(_args(folder, TUTOR), use)}
    assert list(tools) == ["remember", "recall", "forget", "import_messages"]
    remember = tools["remember"]
    assert remember.title == "Remembering this"
    # Claude Code takes the label of a call from the annotations only.
    for tool in tools.values():
        assert tool.annotations and tool.annotations.title == tool.title
    assert "article-first-mention" in (remember.description or "")
    for tool in tools.values():
        schema = tool.input_schema
        for part in (schema, *schema.get("$defs", {}).values()):
            assert all(field.get("description") for field in part["properties"].values())


def test_an_old_memory_is_not_read(folder: LearnerFolder) -> None:
    make(folder)
    test_database.query(folder.memory, "PRAGMA user_version = 1")
    ((_, text),) = answers(folder, ("recall", {"what": "state"}))
    assert text.startswith(CANNOT_READ)
    assert test_database.query(folder.memory, "PRAGMA user_version") == [(1,)]


def test_remember_and_recall_use_the_memory(folder: LearnerFolder) -> None:
    make(folder)
    setting = {"name": "native_language", "value": "pl"}
    remembered, state = answers(
        folder, ("remember", {"settings": [setting]}), ("recall", {"what": "state"})
    )
    assert remembered == (False, "ok")
    assert state[0] is False
    assert state[1].startswith("LEARNER STATE.")
    assert "Polish" in state[1]


def _with_counts(folder: LearnerFolder) -> None:
    """Make a memory that counted enough messages for the import offer."""
    make(folder)
    found = tuple(
        FoundMessage(f"I has the dog number {n} at home", clock() - timedelta(days=n))
        for n in range(50)
    )
    with open_memory(folder, clock) as memory:
        memory.store_counts([FoundSource("codex", found)])


def test_the_state_of_the_bot_host(folder: LearnerFolder) -> None:
    _with_counts(folder)
    args = _args(folder, host="orca")
    ((is_error, state),) = answers(folder, ("recall", {"what": "state"}), args=args)
    assert not is_error
    assert "Host: Orca. AI provider: Anthropic." in state
    assert "Channel:" not in state
    assert "Import offer" not in state


def test_the_state_of_claude_code_keeps_the_import_offer(folder: LearnerFolder) -> None:
    _with_counts(folder)
    ((_, state),) = answers(folder, ("recall", {"what": "state"}))
    assert "Import offer, one time. Found: Codex 50." in state


@pytest.mark.parametrize(
    ("what", "text"),
    [
        ("progress", "no pair yet"),
        ("about_me", "- Time zone: Europe/Lisbon."),
        ("level", "- Writing level: unknown."),
        ("imported", "no imported message is left to read"),
    ],
)
def test_recall_gives_each_text(folder: LearnerFolder, what: str, text: str) -> None:
    make(folder)
    ((is_error, answer),) = answers(folder, ("recall", {"what": what}))
    assert not is_error
    assert text in answer.split("\n")


def test_recall_gives_the_facts_of_the_learner(folder: LearnerFolder) -> None:
    make(folder)
    sql = "INSERT INTO facts (kind, text, created_at) VALUES ('interest', 'Old maps', '2026-03-01')"
    test_database.query(folder.memory, sql)
    ((_, answer),) = answers(folder, ("recall", {"what": "about_me"}))
    assert "Old maps" in answer


def test_unknown_field(folder: LearnerFolder) -> None:
    make(folder)
    before = dump(folder)
    ((is_error, text),) = answers(folder, ("remember", {"mood": "happy"}))
    assert is_error
    assert text == "mood: Extra inputs are not permitted"
    assert dump(folder) == before


def test_wrong_type_names_the_field(folder: LearnerFolder) -> None:
    make(folder)
    mistake = {"quote": 7471, "better": "b", "pattern": "p"}
    found = answers(
        folder,
        ("remember", {"messages": "zebra words"}),
        ("remember", {"mistakes": [mistake]}),
        ("recall", {"what": "zebra"}),
        ("recall", {"what": "lesson"}),
        ("forget", {}),
    )
    assert [is_error for is_error, _ in found] == [True] * 5
    texts = [text for _, text in found]
    assert texts[0] == "messages: Input should be a valid list"
    assert texts[1] == "mistakes.0.quote: Input should be a valid string"
    assert texts[2].startswith("what: ")
    assert texts[3].startswith("what: ")
    assert texts[4] == "name at least one of messages, facts, words and imported"
    assert not any("zebra" in text or "7471" in text for text in texts)


OLD_TEXT = "I am agree with this plan."
SIX_HERMES = "I am agree with this idea."
SIX_OPENCLAW = "She have two cats at home."


def test_count_and_import(folder: LearnerFolder) -> None:
    make(folder)
    claude_history(folder.root.parent / ".claude", OLD_TEXT, "She have two cats at home.")
    ((is_error, counted),) = answers(folder, ("import_messages", {"action": "count"}))
    assert not is_error
    assert counted.splitlines() == [
        "Claude Code: 2",
        "Codex: not found",
        "OpenCode: not found",
        "Hermes: not found",
        "OpenClaw: not found",
        "limit: 300",
        "AI provider: Anthropic",
    ]
    typed = {"session_id": "s", "prompt_id": "p", "prompt": "yes please"}
    hook(folder, "message", json.dumps(typed))
    call = {"action": "import", "sources": ["claude_code"], "yes": "yes please"}
    ((is_error, imported),) = answers(folder, ("import_messages", call))
    assert not is_error
    assert "stored: 2" in imported.splitlines()
    assert f"- 2026-03-01: {OLD_TEXT}" in imported
    assert "- 2026-02-28: She have two cats at home." in imported
    assert "Codex" not in imported


def test_the_made_files_start_the_server(folder: LearnerFolder) -> None:
    make(folder)
    made = HOSTS["claude_code"].files(folder, Path("/invented/tutor"), FakeHostCommands())
    (server,) = [file.text for file in made if file.path.name == ".mcp.json"]
    args = ["-c", TUTOR, *json.loads(server)["mcpServers"]["tutor"]["args"]]
    ((_, text),) = answers(folder, ("import_messages", {"action": "count"}), args=args)
    assert "AI provider: Anthropic" in text.splitlines()


def test_import_needs_a_yes(folder: LearnerFolder) -> None:
    make(folder)
    claude_history(folder.root.parent / ".claude", OLD_TEXT)
    # A read of a history would change the error of the input into the plain failure line.
    unread = (
        "import lingo_loop.tool_server as server\n"
        "def fail(*args): raise RuntimeError\n"
        "server.find_messages = fail\n"
    )
    call = {"action": "import", "sources": ["claude_code"]}
    ((is_error, text),) = answers(folder, ("import_messages", call), code=unread + TUTOR)
    assert is_error
    assert text == "yes: give the words of yes of the learner"


def test_locked_memory_gives_the_status_line(folder: LearnerFolder) -> None:
    make(folder)
    with closing(sqlite3.connect(folder.memory, isolation_level=None)) as holder:
        holder.execute("BEGIN IMMEDIATE")
        found = answers(folder, ("forget", {"messages": ["forget that"], "yes": "yes"}))
    assert found == [(False, CANNOT_KEEP)]


def test_missing_memory_gives_the_status_line(folder: LearnerFolder) -> None:
    found = answers(folder, ("recall", {"what": "state"}), ("remember", {}))
    assert found == [(False, CANNOT_READ)] * 2
    assert not folder.root.exists()


def test_other_fault_gives_a_plain_line(folder: LearnerFolder) -> None:
    make(folder)
    broken = (
        "from lingo_loop.memory import Memory\n"
        "def fail(self, *args): raise RuntimeError('/secret/path')\n"
        "Memory.recall = fail\n"
    )
    found = answers(
        folder,
        ("recall", {"what": "state"}),
        ("other", {}),
        ("remember", {}),
        code=broken + TUTOR,
    )
    assert found == [(True, "The tool failed."), (True, "The tool failed."), (False, "ok")]


def test_text_with_a_lone_surrogate_does_not_stop_the_server(folder: LearnerFolder) -> None:
    make(folder)

    def request(number: int, method: str, params: dict[str, Any]) -> str:
        return json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params})

    hello = {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    }
    fact = {"facts": [{"kind": "interest", "text": "chess \ud800", "message": "chess"}]}
    lines = [
        request(1, "initialize", hello),
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
        request(2, "tools/call", {"name": "remember", "arguments": fact}),
        request(3, "tools/call", {"name": "import_messages", "arguments": {"action": "count"}}),
    ]
    with subprocess.Popen(
        [sys.executable, *_args(folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as server:
        assert server.stdin is not None and server.stdout is not None
        try:
            server.stdin.write("".join(f"{line}\n" for line in lines).encode("ascii"))
            server.stdin.flush()
            replies: dict[int, Any] = {}
            while 3 not in replies:
                line = server.stdout.readline()
                assert line, "the server stopped"
                reply = json.loads(line)
                replies[reply.get("id")] = reply
        finally:
            server.kill()
    assert replies[3]["result"]["content"][0]["text"].startswith("Claude Code: not found")


def test_the_provider_of_codex_in_a_count(folder: LearnerFolder) -> None:
    make(folder)
    args = _args(folder, host="codex")

    ((_, text),) = answers(folder, ("import_messages", {"action": "count"}), args=args)

    assert "AI provider: OpenAI" in text.splitlines()


def test_import_from_hermes_and_openclaw(folder: LearnerFolder) -> None:
    make(folder)
    home = folder.root.parent
    plain = "I has two question about it."
    secret = "My password is hunter2x and I am agree."
    typed = [SIX_HERMES, secret]
    hermes_database(
        home / ".hermes",
        [{"id": "s1", "cwd": "/invented/work"}],
        [{"content": text} for text in typed]
        + [{"role": role, "content": plain} for role in ("assistant", "tool")],
    )
    openclaw_database(
        home / ".openclaw",
        messages=[{"text": SIX_OPENCLAW}, {"text": secret.replace("agree", "sure")}]
        + [{"role": role, "text": plain} for role in ("assistant", "toolResult")],
    )
    ((_, counted),) = answers(folder, ("import_messages", {"action": "count"}))
    assert {"Hermes: 2", "OpenClaw: 2"} <= set(counted.splitlines())
    hook(folder, "message", json.dumps({"session_id": "s", "prompt_id": "p", "prompt": "yes ok"}))
    call = {"action": "import", "sources": ["hermes", "openclaw"], "yes": "yes ok"}
    ((is_error, imported),) = answers(folder, ("import_messages", call))
    assert not is_error
    assert "stored: 4" in imported.splitlines()
    with closing(sqlite3.connect(folder.memory)) as db:
        found = db.execute("SELECT text FROM messages WHERE origin = 'imported'").fetchall()
    assert sorted(text for (text,) in found) == sorted(
        [
            SIX_HERMES,
            SIX_OPENCLAW,
            "My password is [removed] and I am agree.",
            "My password is [removed] and I am sure.",
        ]
    )


def test_an_import_of_no_source_is_refused(folder: LearnerFolder) -> None:
    make(folder)
    call = {"action": "import", "sources": [], "yes": "yes please"}
    ((is_error, text),) = answers(folder, ("import_messages", call))
    assert is_error
    assert text == "sources: name at least one source to import"


def test_the_sentences_about_the_new_hosts() -> None:
    assert fixed_copy("import_nothing") == (
        "I looked for messages from Claude Code, Codex, OpenCode, Hermes and OpenClaw, and"
        " there's nothing I can use. What you write here is enough."
    )
    for host in ("Hermes", "OpenClaw"):
        assert fixed_copy("import_skipped", source=host) == (
            f"I couldn't open the {host} messages, so I skipped them."
        )


def _provider_config(host: str, home: Path, provider: str) -> None:
    """Write the config of a host that names the provider."""
    path, text = {
        "codex": (".codex/config.toml", f'model_provider = "{provider}"\n'),
        "hermes": (
            ".hermes/profiles/english-teacher/config.yaml",
            f"model:\n  provider: {provider}\n",
        ),
        "openclaw": (
            ".openclaw-english-teacher/openclaw.json",
            json.dumps({"agents": {"defaults": {"model": f"{provider}/invented"}}}),
        ),
    }[host]
    (home / path).parent.mkdir(parents=True)
    (home / path).write_text(text, encoding="utf-8")


@pytest.mark.parametrize("host", ["codex", "hermes", "openclaw"])
@pytest.mark.parametrize(
    ("provider", "named"), [("anthropic", "Anthropic"), ("my-proxy", "not known, set up in {}")]
)
def test_the_provider_of_a_host_in_a_count(
    folder: LearnerFolder, host: str, provider: str, named: str
) -> None:
    make(folder)
    _provider_config(host, folder.root.parent, provider)
    args = _args(folder, host=host)

    ((_, text),) = answers(folder, ("import_messages", {"action": "count"}), args=args)

    label = {"codex": "Codex", "hermes": "Hermes", "openclaw": "OpenClaw"}[host]
    assert f"AI provider: {named.format(label)}" in text.splitlines()


def test_each_host_has_a_provider() -> None:
    assert {"codex", "hermes", "openclaw"} <= set(PROVIDERS)
