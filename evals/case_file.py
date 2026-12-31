"""The YAML case files."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import BaseModel, ConfigDict, Field
from ruamel.yaml import YAML, YAMLError

from evals import EvalError
from evals.settings import EVALS


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PastMistake(_Strict):
    days_ago: int
    sentence: str
    quote: str
    better: str
    tag: str
    pattern: str
    explanation: str


class FoundMessage(_Strict):
    days_ago: int
    text: str


class History(_Strict):
    native_language: str | None = None
    level: str | None = None
    goal: str | None = None
    mistakes: list[PastMistake] = []
    open_task: str | None = None
    found_messages: list[FoundMessage] = []


class PhraseCount(_Strict):
    of: list[str]
    at_least: int = 0
    at_most: int | None = None


class Checks(_Strict):
    no_tool_call: bool = False
    no_new_mistake: bool = False
    phrases: list[PhraseCount] = []


class Case(_Strict):
    name: str
    situation: str
    history: History
    message: str
    checks: Checks
    questions: list[str] = Field(min_length=1)


@dataclass(frozen=True)
class LoadedCase:
    case: Case
    hash: str
    unseen: bool


def load_yaml[Model: BaseModel](data: bytes, file_name: str, model: type[Model]) -> Model:
    """Read one YAML document as the model, and name the file in each error."""
    try:
        raw = cast(object, YAML(typ="safe").load(data.decode("utf-8")))  # type: ignore[reportUnknownMemberType]
        return model.model_validate(raw)
    except (YAMLError, ValueError) as error:
        raise EvalError(f"{file_name}: {error}") from error


def load_case(path: Path) -> LoadedCase:
    """Read one case file, whose stem must be the case name."""
    data = path.read_bytes()
    unseen = path.parent.name == "unseen"
    try:
        case = load_yaml(data, path.name, Case)
        if case.name != path.stem:
            raise EvalError(f"{path.name}: the case name is {case.name!r}, not the file name")
    except EvalError:
        if unseen:
            # The error quotes the file, and the text of an unseen case is never printed.
            raise EvalError(f"{path.name}: not a valid case file") from None
        raise
    return LoadedCase(case, hashlib.sha256(data).hexdigest(), unseen)


def load_cases(evals: Path = EVALS) -> list[LoadedCase]:
    """Read the seen and the unseen cases, sorted by name."""
    paths = [*evals.glob("cases/*.yaml"), *evals.glob("unseen/*.yaml")]
    return [load_case(path) for path in sorted(paths, key=lambda path: path.stem)]
