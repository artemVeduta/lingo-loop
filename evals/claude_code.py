"""The one part that starts Claude Code without a screen and reads its output."""

import json
import os
import shutil
import signal
import subprocess
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path

from pydantic import BaseModel

from evals import EvalError

# Seconds between SIGTERM and SIGKILL.
_KILL_SECONDS = 5
_KEPT_ENV = (
    "HOME",
    "USER",
    "LOGNAME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_OAUTH_TOKEN",
)


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: str


@dataclass(frozen=True)
class ClaudeRun:
    text: str
    tool_calls: list[ToolCall]
    denied: list[str]
    usd: float | None
    models: list[str]
    host_version: str
    stopped: str | None
    structured: object | None
    raw: str


Runner = Callable[..., ClaudeRun]


class _Block(BaseModel):
    type: str
    text: str = ""
    name: str = ""
    input: object = None


class _Message(BaseModel):
    content: list[_Block] | str


class _Denial(BaseModel):
    tool_name: str
    tool_input: dict[str, object]


class _Line(BaseModel):
    """The known fields of one line of the stream."""

    type: str
    subtype: str = ""
    claude_code_version: str = ""
    parent_tool_use_id: str | None = None
    message: _Message | None = None
    is_error: bool = False
    api_error: object = None
    api_error_type: object = None
    api_error_status: object = None
    total_cost_usd: float | None = None
    permission_denials: list[_Denial] = []
    modelUsage: dict[str, object] = {}
    structured_output: object = None


def _lines(raw: str) -> list[_Line]:
    lines: list[_Line] = []
    for text in raw.splitlines():
        # A line that is not JSON, or that a kill cut, is not part of the run.
        with suppress(ValueError):
            lines.append(_Line.model_validate_json(text))
    return lines


def _denied(denial: _Denial) -> str:
    what = denial.tool_input.get("command") or json.dumps(denial.tool_input)
    return f"{denial.tool_name}: {what}"


def _stop_reason(result: _Line | None) -> str | None:
    if result is None:
        return "no result line"
    if result.is_error or result.subtype != "success":
        # Not `result`, whose text can have a private host, while the ledger is public.
        return str(
            result.api_error or result.api_error_type or result.api_error_status or result.subtype
        )
    return None


def parse_stream(raw: str) -> ClaudeRun:
    """Read the `stream-json` output of one run."""
    lines = _lines(raw)
    result = next((line for line in reversed(lines) if line.type == "result"), None)
    blocks = [
        block
        for line in lines
        if line.type == "assistant" and line.parent_tool_use_id is None
        if line.message is not None and isinstance(line.message.content, list)
        for block in line.message.content
    ]
    return ClaudeRun(
        text="\n\n".join(block.text for block in blocks if block.type == "text"),
        tool_calls=[
            ToolCall(block.name, json.dumps(block.input))
            for block in blocks
            if block.type == "tool_use"
        ],
        denied=[_denied(denial) for denial in result.permission_denials] if result else [],
        usd=result.total_cost_usd if result else None,
        models=list(result.modelUsage) if result else [],
        host_version=next((x.claude_code_version for x in lines if x.claude_code_version), ""),
        stopped=_stop_reason(result),
        structured=result.structured_output if result else None,
        raw=raw,
    )


def clean_env(folder_bin: Path | None, extra: dict[str, str]) -> dict[str, str]:
    """Build the environment of a run, so that nothing of the current session reaches it."""
    claude = shutil.which("claude")
    if claude is None:
        raise EvalError("claude is not on PATH")
    uv = shutil.which("uv")
    folders = [
        str(folder_bin) if folder_bin else None,
        os.path.dirname(claude),
        os.path.dirname(uv) if uv else None,
        "/usr/bin",
        "/bin",
    ]
    env = {name: os.environ[name] for name in _KEPT_ENV if name in os.environ}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    env["PATH"] = os.pathsep.join(dict.fromkeys(folder for folder in folders if folder))
    return env | extra


def _signal_group(process: subprocess.Popen[str], sent: signal.Signals) -> None:
    with suppress(ProcessLookupError):
        os.killpg(process.pid, sent)


def _finish(process: subprocess.Popen[str], seconds: int) -> tuple[str, str, bool]:
    """Wait for the output, and stop the process group at the time limit."""
    try:
        return *process.communicate(timeout=seconds), False
    except subprocess.TimeoutExpired:
        _signal_group(process, signal.SIGTERM)
    try:
        return *process.communicate(timeout=_KILL_SECONDS), True
    except subprocess.TimeoutExpired:
        _signal_group(process, signal.SIGKILL)
    return *process.communicate(), True


def run_claude(
    prompt: str,
    *,
    folder: Path,
    model: str,
    effort: str,
    max_usd: float,
    seconds: int,
    options: list[str],
    env: dict[str, str],
) -> ClaudeRun:
    """Run one prompt in the folder with the given complete environment."""
    command = [
        *("claude", "-p", prompt, "--model", model, "--effort", effort),
        *("--max-budget-usd", str(max_usd), "--setting-sources", "project"),
        *("--strict-mcp-config", "--permission-mode", "dontAsk", "--no-session-persistence"),
        *("--output-format", "stream-json", "--verbose", *options),
    ]
    with subprocess.Popen(
        command,
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        start_new_session=True,
    ) as process:
        try:
            output, errors, late = _finish(process, seconds)
        finally:
            # An interrupt does not reach the new session, so a paid run must not stay alive.
            if process.returncode is None:
                _signal_group(process, signal.SIGKILL)
    run = parse_stream(output)
    if late:
        return replace(run, stopped="time limit")
    if run.usd is None and errors.strip():
        return replace(run, stopped=f"{run.stopped}: {errors.strip()}")
    return run
