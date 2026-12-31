from __future__ import annotations

import functools
import json
import threading
from collections.abc import Callable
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


def _print(result: Result, as_json: bool) -> None:
    if as_json:
        click.echo(json.dumps(asdict(result), ensure_ascii=False))
        return
    for line in (result.summary, *result.details, result.action):
        if line:
            click.echo(line)


def prints_result[**P](working: str) -> Callable[[Callable[P, Result]], Callable[..., None]]:
    """Print the `Result` of a click command, and say `working` when the command is slow."""

    def decorate(function: Callable[P, Result]) -> Callable[..., None]:
        @functools.wraps(function)
        def command(*args: P.args, **kwargs: P.kwargs) -> None:
            as_json = bool(kwargs.pop("as_json"))
            timer = threading.Timer(SLOW_SECONDS, click.echo, [working], {"err": True})
            timer.daemon = True
            timer.start()
            try:
                result = function(*args, **kwargs)
            except TutorError as error:
                result = Result(False, error.summary, action=error.action)
            finally:
                timer.cancel()
            _print(result, as_json)
            if not result.ok:
                raise click.exceptions.Exit(1)

        return click.option("--json", "as_json", is_flag=True, help="Print one JSON object.")(
            command
        )

    return decorate
