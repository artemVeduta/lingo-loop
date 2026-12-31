from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from collections.abc import Awaitable, Callable
from contextlib import closing
from typing import Any

import pytest
from mcp import types
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import CANNOT_KEEP, CANNOT_READ
from tests.lingo_loop.memory import test_database
from tests.lingo_loop.test_hook import TUTOR, make

folder = test_database.folder

NO_SOURCE = "No message source is connected yet."


def _args(folder: LearnerFolder, code: str = TUTOR) -> list[str]:
    return ["-c", code, "mcp", "--folder", str(folder.root)]


def session[T](
    folder: LearnerFolder, use: Callable[[Client], Awaitable[T]], code: str = TUTOR
) -> T:
    """Start the real command, and give its client to `use`."""
    server = StdioServerParameters(
        command=sys.executable, args=_args(folder, code), env=dict(os.environ)
    )

    async def run() -> T:
        async with Client(server, mode="legacy") as client:
            return await use(client)

    return asyncio.run(run())


def answers(
    folder: LearnerFolder, *calls: tuple[str, dict[str, Any]], code: str = TUTOR
) -> list[tuple[bool, str]]:
    async def use(client: Client) -> list[tuple[bool, str]]:
        found: list[tuple[bool, str]] = []
        for name, arguments in calls:
            result = await client.call_tool(name, arguments)
            (content,) = result.content
            assert isinstance(content, types.TextContent)
            found.append((bool(result.is_error), content.text))
        return found

    return session(folder, use, code)


def dump(folder: LearnerFolder) -> list[str]:
    with closing(sqlite3.connect(folder.memory)) as db:
        return list(db.iterdump())


def test_four_tools(folder: LearnerFolder) -> None:
    async def use(client: Client) -> list[types.Tool]:
        return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in session(folder, use)}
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


@pytest.mark.parametrize("what", ["progress", "about_me"])
def test_recall_gives_progress_and_about_me(folder: LearnerFolder, what: str) -> None:
    make(folder)
    ((is_error, _),) = answers(folder, ("recall", {"what": what}))
    assert not is_error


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


def test_import_has_no_source_yet(folder: LearnerFolder) -> None:
    make(folder)
    found = answers(
        folder,
        ("import_messages", {"action": "count"}),
        ("import_messages", {"action": "import", "sources": ["codex"], "yes": "yes"}),
    )
    assert found == [(False, NO_SOURCE)] * 2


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
    assert replies[3]["result"]["content"][0]["text"] == NO_SOURCE
