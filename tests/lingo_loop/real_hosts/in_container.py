"""Real messages in one chat and one import in a real host, run in a throwaway container.

The arguments are the host, an old message for the import and the messages for the teacher.
The last line of the output is one JSON object with what was found.
"""

from __future__ import annotations

import fcntl
import json
import os
import pty
import select
import signal
import sqlite3
import struct
import subprocess
import sys
import termios
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from stub_model import KEY, MODEL, StubModel

HOME = Path(os.environ["HOME"])
LEARNER = Path(os.environ["LINGO_LOOP_HOME"])
TUTOR = HOME / ".local" / "bin" / "tutor"
# The import drops each chat in a temporary folder, so the old chat is not below `/tmp`.
WORK = Path("/dev/shm/work")


def run(*command: str | Path, cwd: Path = LEARNER) -> str:
    """Give the output of a program, and stop with its text when it fails."""
    done = subprocess.run(
        [str(part) for part in command],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=300,
        stdin=subprocess.DEVNULL,
    )
    print(f"$ {command}\n{done.stdout[-3000:]}{done.stderr[-3000:]}", file=sys.stderr)
    if done.returncode:
        raise SystemExit(f"{command} gave the exit code {done.returncode}")
    return done.stdout


def rows(path: Path, query: str) -> list[list[Any]]:
    """Give the rows of a database, or nothing while the host makes it."""
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return [list(row) for row in db.execute(query)]
        finally:
            db.close()
    except sqlite3.OperationalError:
        return []


def in_terminal(
    command: list[str], cwd: Path, ready: str, typed: list[tuple[str, Callable[[], bool]]]
) -> None:
    """Start a chat, and type each text of `typed` after the one before it is `done`."""
    pid, screen = pty.fork()
    if pid == 0:
        os.chdir(cwd)
        os.execvp(command[0], command)
    fcntl.ioctl(screen, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
    shown = b""

    def read(seconds: float, until: Callable[[], bool]) -> bool:
        nonlocal shown
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if until():
                return True
            if select.select([screen], [], [], 0.2)[0]:
                shown += os.read(screen, 65536)
        return False

    def wait_for(until: Callable[[], bool]) -> None:
        if not read(90, until):
            raise SystemExit(f"{command} did not go on:\n{shown[-3000:].decode(errors='replace')}")
        # The screen can still change, and a second reply of one message would come in this time.
        read(5, lambda: False)

    try:
        for text, done in typed:
            if text:
                wait_for(lambda: ready.encode() in shown)
                os.write(screen, text.encode())
                read(1, lambda: False)
                os.write(screen, b"\r")
            wait_for(done)
    finally:
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)


class Hermes:
    """The commands and the files of Hermes."""

    program = "hermes"
    home = HOME / ".hermes"
    profile = home / "profiles" / "english-teacher"
    history = profile / "state.db"
    old_history = home / "state.db"
    replies = "SELECT content FROM messages WHERE role = 'assistant'"
    ready = "Welcome to Hermes Agent"

    def set_up_default(self, address: str) -> None:
        self.home.mkdir(parents=True)
        model = {"default": MODEL, "provider": "custom", "base_url": address, "api_key": KEY}
        # Hermes asks about its telemetry before the first chat when there is no answer.
        answer = {"shared_metrics": {"enabled": False, "send": False, "offer_version": 2}}
        config = {"model": model, "telemetry": answer}
        (self.home / "config.yaml").write_text(json.dumps(config))
        (self.home / ".env").write_text(f"INVENTED_API_KEY={KEY}\n")

    def set_up_profile(self, address: str) -> None:
        """Do nothing, because Hermes copies the model of the default profile."""

    def chat(self, start: str, messages: list[str]) -> None:
        """Send the first message in a new chat, and the next one in a new process of it."""
        first, second = messages
        run("sh", "-c", f'{start} -q "{first}"')
        run("sh", "-c", f'{start} --continue -q "{second}"')

    def settings(self) -> dict[str, str]:
        files = {name: self.profile / name for name in ("config.yaml", ".env")}
        return {name: path.read_text() for name, path in files.items()}

    def platform_tools(self) -> dict[str, list[str]]:
        """Give the toolsets that Hermes gives to each of its platforms in our profile."""
        code = (
            "from hermes_cli.config import load_config;"
            "from hermes_cli.tools_config import PLATFORMS, _get_platform_tools; import json;"
            "print(json.dumps({p: sorted(_get_platform_tools(load_config(), p)) for p in PLATFORMS}))"
        )
        python = "/opt/hermes/.venv/bin/python3"
        command = ("env", f"HERMES_HOME={self.profile}", python, "-c", code)
        return json.loads(run(*command, cwd=Path("/opt/hermes")).splitlines()[-1])


class OpenClaw:
    """The commands and the files of OpenClaw."""

    program = "openclaw"
    home = HOME / ".openclaw"
    _database = Path("agents/main/agent/openclaw-agent.sqlite")
    history = HOME / ".openclaw-english-teacher" / _database
    old_history = home / _database
    replies = "SELECT text FROM session_transcript_fts WHERE role = 'assistant'"
    ready = "session main"

    def _model(self, address: str) -> dict[str, object]:
        model = {"id": MODEL, "name": "stub", "contextWindow": 200000, "maxTokens": 4096}
        return {
            "baseUrl": address,
            "apiKey": KEY,
            "api": "openai-completions",
            "models": [model],
        }

    def set_up_default(self, address: str) -> None:
        self.home.mkdir(parents=True)
        defaults = {
            "workspace": str(WORK),
            "skipBootstrap": True,
            "model": {"primary": f"stub/{MODEL}"},
        }
        config = {
            "models": {"providers": {"stub": self._model(address)}},
            "agents": {"defaults": defaults},
        }
        (self.home / "openclaw.json").write_text(json.dumps(config))

    def set_up_profile(self, address: str) -> None:
        """Set the model with the command of the host, as a person does."""
        values = [
            {"path": "models.providers.stub", "value": self._model(address)},
            {"path": "agents.defaults.model", "value": {"primary": f"stub/{MODEL}"}},
        ]
        config = ("openclaw", "--profile", "english-teacher", "config")
        run(*config, "validate")
        run(*config, "set", "--batch-json", json.dumps(values))
        run(*config, "validate")

    def chat(self, start: str, messages: list[str]) -> None:
        """Send two messages in one process, and the third in a new process of the same chat."""
        first, second, third = messages

        def replied(count: int) -> Callable[[], bool]:
            return lambda: len(rows(self.history, self.replies)) >= count

        def command(message: str) -> list[str]:
            return ["sh", "-c", f'exec {start} --message "{message}"']

        typed = [("", replied(1)), (second, replied(2))]
        in_terminal(command(first), LEARNER, self.ready, typed)
        in_terminal(command(third), LEARNER, self.ready, [("", replied(3))])

    def settings(self) -> dict[str, str]:
        return {}

    def platform_tools(self) -> dict[str, list[str]]:
        return {}


def main() -> None:
    name, old_message, *messages = sys.argv[1:]
    host = {"hermes": Hermes, "openclaw": OpenClaw}[name]()
    (wheel,) = Path("/wheel").iterdir()
    stub = StubModel()
    for folder in (LEARNER, WORK):
        folder.mkdir(parents=True)
    wrong_rules = LEARNER / "AGENTS.md"
    wrong_rules.write_text("WRONG-RULES\n")
    run("/uv", "tool", "install", "--python", "3.12", wheel)
    host.set_up_default(stub.address)
    # The person used the host before, so a process of the host can be active already.
    in_terminal(
        [host.program, "chat"],
        WORK,
        host.ready,
        [(old_message, lambda: bool(rows(host.old_history, host.replies)))],
    )
    stub.requests.clear()
    init = [TUTOR, "init", "--provider", host.program, "--yes", "--json"]
    first = json.loads(run(*init))
    host.set_up_profile(stub.address)
    start = next(line for line in first["details"] if line.startswith(host.program))
    host.chat(start, messages)
    # `tutor doctor` takes this file for a Codex teacher.
    wrong_rules.unlink()
    memory = LEARNER / "memory.sqlite3"
    found: dict[str, object] = {
        "version": run(host.program, "--version").strip(),
        "requests": list(stub.requests),
        "replies": rows(host.history, host.replies),
        "messages": rows(memory, "SELECT origin, text FROM messages"),
        "chats": rows(memory, "SELECT DISTINCT chat_id FROM messages"),
        "teacher_texts": rows(memory, "SELECT kind, text FROM teacher_texts"),
        "settings": host.settings(),
        "platform_tools": host.platform_tools(),
        "doctor": json.loads(run(TUTOR, "doctor", "--json")),
        "again": json.loads(run(*init)),
    }
    ask = (
        "from lingo_loop.learner_folder import current_folder as f;"
        "from lingo_loop.message_sources import find_messages as m; import json;"
        f"print(json.dumps([x.text for s in m(f(), ['{host.program}']) for x in s.messages]))"
    )
    python = HOME / ".local/share/uv/tools/lingo-loop/bin/python"
    found["imported"] = json.loads(run(python, "-c", ask))
    print(json.dumps(found))


if __name__ == "__main__":
    main()
