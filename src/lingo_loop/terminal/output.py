from __future__ import annotations

import functools
import json
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass, field

import click

from lingo_loop.errors import TutorError

SLOW_SECONDS = 2.0


@dataclass(frozen=True)
class Result:
    """What one command tells a person."""

    ok: bool
    summary: str
    details: list[str] = field(default_factory=list[str])
    action: str | None = None


def _print(result: Result, as_json: bool, summary_last: bool) -> None:
    if as_json:
        click.echo(json.dumps(asdict(result), ensure_ascii=False))
        return
    text = [result.summary, *result.details]
    if summary_last:
        text = [*result.details, result.summary]
    for line in (*text, result.action):
        if line:
            click.echo(line)


@contextmanager
def says_when_slow(working: str) -> Generator[None]:
    """Print `working` when the block takes longer than `SLOW_SECONDS`."""
    timer = threading.Timer(SLOW_SECONDS, click.echo, [working], {"err": True})
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


def prints_result[**P](
    working: str | None, *, summary_last: bool = False, error_exit: int = 1
) -> Callable[[Callable[P, Result]], Callable[..., None]]:
    """Print the `Result` of a click command, with exit code `error_exit` for a `TutorError`."""

    def decorate(function: Callable[P, Result]) -> Callable[..., None]:
        @functools.wraps(function)
        def command(*args: P.args, **kwargs: P.kwargs) -> None:
            as_json = bool(kwargs.pop("as_json"))
            code = 1
            try:
                with says_when_slow(working) if working else nullcontext():
                    result = function(*args, **kwargs)
            except TutorError as error:
                result = Result(False, error.summary, action=error.action or None)
                code = error_exit
            _print(result, as_json, summary_last)
            if not result.ok:
                raise click.exceptions.Exit(code)

        return click.option("--json", "as_json", is_flag=True, help="Print one JSON object.")(
            command
        )

    return decorate
