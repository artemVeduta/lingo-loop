"""The command that a host starts for each hook event."""

from __future__ import annotations

import os
import sys
import threading
from contextlib import suppress
from pathlib import Path

import click

from lingo_loop.hook import failure_line, run_hook
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import HOOK_SECONDS


def _print(text: str) -> None:
    # A host that closed the output gets no traceback.
    with suppress(OSError):
        if text:
            sys.stdout.buffer.write(f"{text}\n".encode())
            sys.stdout.buffer.flush()


# Exit code 2 of a usage error stops the message of the learner, so no argument is an error.
@click.command(context_settings={"ignore_unknown_options": True, "allow_extra_args": True})
@click.argument("event", default="")
@click.option("--host", default="")
@click.option("--folder", default="")
def command(event: str, host: str, folder: str) -> None:
    """Give one event of a chat to the memory, and print the text for the model."""
    output = threading.Lock()
    # The last line is the one for the time limit, which the hook can change for its message.
    at_limit = [failure_line(event)]

    def stop() -> None:
        # The one who takes the lock first writes, and it is never released.
        if output.acquire(blocking=False):
            _print(at_limit[-1])
            os._exit(0)

    timer = threading.Timer(HOOK_SECONDS, stop)
    timer.daemon = True
    timer.start()
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        learner = LearnerFolder(Path(folder).expanduser().absolute())
        text = run_hook(event, host, learner, raw, at_limit=at_limit.append)
    except Exception:
        text = failure_line(event)
    output.acquire()
    timer.cancel()
    _print(text)
