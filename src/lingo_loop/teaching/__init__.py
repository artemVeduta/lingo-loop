"""The teaching text of the teacher and the fixed sentences."""

from __future__ import annotations

import tomllib
from pathlib import Path
from string import Template

from lingo_loop.errors import TutorError
from lingo_loop.memory import numbers

TEACHER = Path(__file__).parent / "teacher.md"
_ACTION = "Install lingo-loop again."


def _sentences() -> dict[str, str]:
    with (Path(__file__).parent / "fixed_copy.toml").open("rb") as file:
        return tomllib.load(file)


def teaching_text() -> str:
    """Give the text of `teacher.md` with each `$` name filled in."""
    names = {name.lower(): value for name, value in vars(numbers).items() if name.isupper()}
    names.update({f"copy_{name}": sentence for name, sentence in _sentences().items()})
    try:
        return Template(TEACHER.read_text(encoding="utf-8")).substitute(names)
    except KeyError as error:
        summary = f"The teaching text has the unknown name ${error.args[0]}."
        raise TutorError(summary, _ACTION) from error
    except ValueError as error:
        raise TutorError("The teaching text has a single $ sign.", _ACTION) from error


def fixed_copy(name: str, **facts: str) -> str:
    """Give one fixed sentence with its facts filled in."""
    try:
        return _sentences()[name].format(**facts)
    except KeyError as error:
        summary = f"The fixed sentence {name} cannot be made without {error}."
        raise TutorError(summary, _ACTION) from error
