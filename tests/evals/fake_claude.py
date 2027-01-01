"""A `claude` program for tests, which lists no plugin and answers stream-json lines with no model."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_TURN: dict[str, Any] = {"blocks": ["text"], "text": "Hello. What did you do today?"}


def install(folder: Path, monkeypatch: pytest.MonkeyPatch, *turns: dict[str, Any]) -> None:
    """Put the fake `claude` first on `PATH`, with one entry of `turns` for each message."""
    # The script runs by its path, so only the test process can import `evals`.
    from evals.settings import TEACHER_MODEL

    folder.mkdir(parents=True, exist_ok=True)
    (folder / "turns.json").write_text(json.dumps(turns), encoding="utf-8")
    (folder / "model").write_text(TEACHER_MODEL, encoding="utf-8")
    script = folder / "claude"
    script.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" "{__file__}" "{folder}" "$@"\n', encoding="utf-8"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder), prepend=":")


def _say(**line: object) -> None:
    print(json.dumps(line), flush=True)


def _block(name: str, text: str) -> dict[str, object]:
    if name == "text":
        return {"type": "text", "text": text}
    return {"type": "tool_use", "name": name, "input": {}}


def _serve(folder: Path, argv: list[str]) -> None:
    if argv[:2] == ["plugin", "list"]:
        print("[]")
        return
    (folder / "argv.json").write_text(json.dumps([str(Path.cwd()), *argv]), encoding="utf-8")
    (folder / "path").write_text(os.environ["PATH"], encoding="utf-8")
    turns = json.loads((folder / "turns.json").read_text(encoding="utf-8"))
    model = (folder / "model").read_text(encoding="utf-8")
    for number, raw in enumerate(sys.stdin):
        with (folder / "messages.jsonl").open("a", encoding="utf-8") as file:
            file.write(raw)
        turn = turns[number] if number < len(turns) else _TURN
        _say(type="system", subtype="init", claude_code_version="2.0.0", session_id="s")
        if "die" in turn:
            sys.exit(turn["die"])
        if "sleep" in turn:
            # A child that ignores SIGTERM, as a hook or a tool server can.
            child = subprocess.Popen(["sh", "-c", f"trap '' TERM; sleep {turn['sleep']}"])
            (folder / "child.pid").write_text(str(child.pid), encoding="utf-8")
            child.wait()
        content = [_block(name, turn.get("text", "")) for name in turn["blocks"]]
        _say(type="assistant", message={"content": content})
        _say(
            type="result",
            subtype=turn.get("subtype", "success"),
            total_cost_usd=turn.get("total", 0.01 * (number + 1)),
            permission_denials=[],
            modelUsage={model: {}},
        )


if __name__ == "__main__":
    _serve(Path(sys.argv[1]), sys.argv[2:])
