"""One chat of many turns with a fake `claude`."""

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from evals.claude_code import ClaudeChat, clean_env
from tests.evals import fake_claude


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HOME", "CLAUDE_CONFIG_DIR", "LINGO_LOOP_HOME"):
        monkeypatch.setenv(name, str(tmp_path))


def chat(folder: Path, monkeypatch: pytest.MonkeyPatch, *turns: dict[str, Any]) -> ClaudeChat:
    fake_claude.install(folder / "fake", monkeypatch, *turns)
    return ClaudeChat(folder, max_usd=0.5, options=["--tools", "Read"], env=clean_env(None, {}))


def sent(folder: Path) -> list[str]:
    lines = (folder / "fake" / "messages.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line)["message"]["content"] for line in lines]


def is_gone(pid: int) -> bool:
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def test_two_turns_and_a_compaction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    turns = (
        {"blocks": ["text"], "text": "One.", "total": 0.01},
        {"blocks": ["mcp__tutor__remember", "text"], "text": "Two.", "total": 0.03},
        {"blocks": [], "total": 0.035},
    )
    with chat(tmp_path, monkeypatch, *turns) as running:
        first, second, third = running.send("hi"), running.send("I go"), running.compact()
    assert (first.usd, second.usd, third.usd) == pytest.approx((0.01, 0.02, 0.005))
    assert (first.blocks, second.blocks) == (("text",), ("mcp__tutor__remember", "text"))
    assert (first.text, second.text, third.text) == ("One.", "Two.", "")
    assert [call.name for call in second.tool_calls] == ["mcp__tutor__remember"]
    assert first.stopped is None and third.stopped is None
    assert '"One."' not in second.raw and '"Two."' in second.raw
    assert second.host_version == "2.0.0"
    assert sent(tmp_path) == ["hi", "I go", "/compact"]
    _, *argv = json.loads((tmp_path / "fake" / "argv.json").read_text(encoding="utf-8"))
    assert argv == [
        *("-p", "--input-format", "stream-json", "--max-budget-usd", "0.5"),
        *("--setting-sources", "project", "--strict-mcp-config"),
        *("--permission-mode", "dontAsk", "--no-session-persistence"),
        *("--output-format", "stream-json", "--verbose", "--tools", "Read"),
    ]


def test_a_turn_that_is_too_slow_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with chat(tmp_path, monkeypatch, {"blocks": ["text"]}, {"sleep": 30}) as running:
        assert running.send("hi").usd == pytest.approx(0.01)
        start = time.monotonic()
        late = running.send("again", seconds=2)
        assert time.monotonic() - start < 10
        assert (late.stopped, late.usd) == ("time limit", None)
        assert is_gone(int((tmp_path / "fake" / "child.pid").read_text(encoding="utf-8")))
        after = running.send("more")
    assert (after.stopped, after.usd) == ("the chat has ended", 0.0)
    assert sent(tmp_path) == ["hi", "again"]


def test_an_interrupt_leaves_no_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(KeyboardInterrupt), chat(tmp_path, monkeypatch) as running:
        running.send("hi")
        pid = running.pid
        raise KeyboardInterrupt
    assert is_gone(pid)


def test_no_message_goes_after_the_money_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with chat(tmp_path, monkeypatch, {"blocks": ["text"], "total": 0.5}) as running:
        assert running.send("hi").usd == 0.5
        after = running.send("more")
    assert (after.stopped, after.usd) == ("the chat has ended", 0.0)
    assert sent(tmp_path) == ["hi"]


def test_a_stopped_result_keeps_its_cost_and_ends_the_chat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    over = {"blocks": [], "subtype": "error_max_budget_usd", "total": 0.4}
    with chat(tmp_path, monkeypatch, {"blocks": ["text"], "total": 0.3}, over) as running:
        running.send("hi")
        second, third = running.send("more"), running.send("and more")
    assert (second.stopped, second.usd) == ("error_max_budget_usd", pytest.approx(0.1))
    assert third.stopped == "the chat has ended"


def test_a_process_that_ends_has_no_cost(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    with chat(tmp_path, monkeypatch, {"die": "unknown option"}) as running:
        run = running.send("hi")
    assert (run.stopped, run.usd) == ("no result line: unknown option", None)
