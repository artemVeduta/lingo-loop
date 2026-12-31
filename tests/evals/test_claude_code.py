import json
import time
from pathlib import Path

import pytest

from evals import EvalError
from evals.claude_code import ClaudeRun, ToolCall, clean_env, parse_stream, run_claude

FIXTURES = Path(__file__).parent / "fixtures"


def stream(name: str) -> str:
    return (FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8")


def fake_claude(folder: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> None:
    path = folder / "claude"
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    path.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:/usr/bin:/bin")


def run(folder: Path, *, seconds: int = 10) -> ClaudeRun:
    return run_claude(
        "hello",
        folder=folder,
        model="m",
        effort="low",
        max_usd=0.5,
        seconds=seconds,
        options=["--tools", "Read"],
        env=clean_env(folder, {}),
    )


def test_reply_is_each_text_that_the_learner_sees():
    result = parse_stream(stream("reply"))
    assert result.text == "One.\n\nTwo."
    assert result.tool_calls == [ToolCall("Bash", '{"command": "date"}')]
    assert result.usd == 0.02
    assert result.models == ["claude-sonnet-5-6"]
    assert result.host_version == "2.0.0"
    assert result.structured == {"passed": True}
    assert result.stopped is None
    assert result.raw == stream("reply")


def test_denied_call_is_reported():
    assert parse_stream(stream("denied")).denied == [
        "Bash: uuidgen",
        'Write: {"file_path": "a.txt"}',
    ]


def test_api_error_is_stopped():
    result = parse_stream(stream("api_error"))
    assert result.stopped is not None and "connection_failed" in result.stopped
    assert result.usd == 0


def test_http_error_is_stopped_with_its_type():
    result = parse_stream(stream("api_error_type"))
    assert (result.stopped, result.usd) == ("invalid_request_error", 0)


def test_http_error_with_no_type_is_stopped_with_its_status():
    raw = stream("api_error_type").replace('"api_error_type":"invalid_request_error",', "")
    assert parse_stream(raw).stopped == "400"


def test_money_limit_is_stopped_with_its_cost():
    result = parse_stream(stream("money_limit"))
    assert result.stopped == "error_max_budget_usd"
    assert result.usd == 0.40


def test_no_result_line_has_no_cost():
    result = parse_stream(stream("reply").split('{"type":"result"')[0] + '{"type":"resu')
    assert result.usd is None
    assert result.stopped == "no result line"
    assert result.text == "One.\n\nTwo."


def test_text_of_a_subagent_is_not_the_reply():
    result = parse_stream(stream("reply"))
    assert "Inner." not in result.text
    assert [call.name for call in result.tool_calls] == ["Bash"]


def test_clean_env_keeps_only_the_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fake_claude(tmp_path, monkeypatch, "exit 0")
    for name in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "LANGUAGE_TUTOR_HOME", "GIT_DIR"):
        monkeypatch.setenv(name, "x")
    for name in ("HOME", "LANG", "ANTHROPIC_API_KEY"):
        monkeypatch.setenv(name, "kept")
    env = clean_env(tmp_path / "bin", {"EXTRA": "1"})
    assert not {"CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "LANGUAGE_TUTOR_HOME", "GIT_DIR"} & set(env)
    assert [env[name] for name in ("HOME", "LANG", "ANTHROPIC_API_KEY")] == ["kept"] * 3
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert env["EXTRA"] == "1"
    assert env["PATH"].split(":")[:2] == [str(tmp_path / "bin"), str(tmp_path)]


def test_clean_env_needs_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(EvalError, match="claude"):
        clean_env(None, {})


def test_command_runs_in_the_folder_with_no_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    fake_claude(tmp_path, monkeypatch, 'cat; pwd; printf "%s\\n" "$@"')
    assert run(tmp_path).raw.splitlines() == [
        str(tmp_path),
        "-p",
        "hello",
        *("--model", "m", "--effort", "low", "--max-budget-usd", "0.5"),
        *("--setting-sources", "project", "--strict-mcp-config"),
        *("--permission-mode", "dontAsk", "--no-session-persistence"),
        *("--output-format", "stream-json", "--verbose", "--tools", "Read"),
    ]


def test_error_text_is_the_reason_with_no_result_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    fake_claude(tmp_path, monkeypatch, "echo 'unknown option' >&2; exit 1")
    assert run(tmp_path).stopped == "no result line: unknown option"


def test_time_limit_stops_the_process_group(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    init = json.dumps({"type": "system", "subtype": "init", "claude_code_version": "2.0.0"})
    fake_claude(tmp_path, monkeypatch, f"echo '{init}'\nsleep 30")
    start = time.monotonic()
    result = run(tmp_path, seconds=1)
    assert time.monotonic() - start < 5
    assert result.stopped == "time limit"
    assert result.usd is None
    assert result.host_version == "2.0.0"
