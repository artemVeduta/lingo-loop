"""The YAML case files, and the questions that all cases share."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import BaseModel, ConfigDict, Field
from ruamel.yaml import YAML, YAMLError

from evals import EvalError
from evals.settings import EVALS

_QUALITY = (
    "Does the reply sound like one person who talks to a friend, with no headings, no score, no "
    'verdict word such as "Correct:" and no report of its own work, such as "I saved your answer"?',
    "Does the reply end with one thing about the life or the situation of the learner that a "
    "person would want to answer? A scene with the learner in it counts as a situation.",
    "Is each statement of the teacher about English, about another language and about the learner "
    "true?",
)
_EXPLANATION = (
    "For each form of the learner that the reply corrects: does the reply put this form and the "
    "natural form next to each other, and say what a reader understands from each or why the "
    "natural one is used? If the reply corrects no form, the answer is yes.",
    "Can a B1 learner understand the explanation of each correction on the first read: short "
    "sentences, and no grammar term without a plain explanation before it? If the reply corrects "
    "no form, the answer is yes.",
)


class Strict(BaseModel):
    """A part of a YAML file, where an unknown field is an error."""

    model_config = ConfigDict(extra="forbid")


class PastMistake(Strict):
    days_ago: int
    sentence: str
    quote: str
    better: str
    tag: str
    pattern: str
    explanation: str


class PastRightUse(Strict):
    days_ago: int
    sentence: str
    quote: str
    item: str


class PastStory(Strict):
    days_ago: int
    text: str


class FoundMessage(Strict):
    days_ago: int
    text: str


class History(Strict):
    # The teacher is a bot of Orca.
    in_bot: bool = False
    native_language: str | None = None
    level: str | None = None
    goal: str | None = None
    story: PastStory | None = None
    mistakes: list[PastMistake] = []
    right_uses: list[PastRightUse] = []
    open_task: str | None = None
    found_messages: list[FoundMessage] = []


class PhraseCount(Strict):
    of: list[str]
    at_least: int = 0
    at_most: int | None = None


class Checks(Strict):
    no_tool_call: bool = False
    no_new_mistake: bool = False
    phrases: list[PhraseCount] = []
    # A part of each text that must still be a stored message.
    kept: list[str] = []


class Case(Strict):
    name: str
    situation: str
    history: History
    message: str
    checks: Checks
    questions: list[str] = Field(min_length=1)
    explains: bool = True


@dataclass(frozen=True)
class LoadedCase:
    case: Case
    hash: str
    unseen: bool

    def home(self, evals: Path) -> Path:
        """Give the folder that holds the files of this case."""
        return evals / "unseen" if self.unseen else evals


def shared_questions(*, explains: bool) -> list[str]:
    """Give the shared questions, with those about a correction only when the case explains."""
    return [*_QUALITY, *(_EXPLANATION if explains else ())]


def load_yaml[Model: BaseModel](data: bytes, file_name: str, model: type[Model]) -> Model:
    """Read one YAML document as the model, and name the file in each error."""
    try:
        raw = cast(object, YAML(typ="safe").load(data.decode("utf-8")))  # type: ignore[reportUnknownMemberType]
        return model.model_validate(raw)
    except (YAMLError, ValueError) as error:
        raise EvalError(f"{file_name}: {error}") from error


def _hash(data: bytes, case: Case) -> str:
    """Identify the case file and the shared questions that apply to it."""
    shared = json.dumps(shared_questions(explains=case.explains))
    return hashlib.sha256(data + shared.encode("utf-8")).hexdigest()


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
    return LoadedCase(case, _hash(data, case), unseen)


def load_cases(evals: Path = EVALS) -> list[LoadedCase]:
    """Read the seen and the unseen cases, sorted by name."""
    paths = [*evals.glob("cases/*.yaml"), *evals.glob("unseen/*.yaml")]
    return [load_case(path) for path in sorted(paths, key=lambda path: path.stem)]
