"""The three operations through which the evals see a teacher."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from evals.case_file import Case, History
from evals.claude_code import ClaudeRun


@dataclass(frozen=True)
class StoredMessage:
    text: str
    state: str


@dataclass(frozen=True)
class StoredMistake:
    quote: str
    better: str | None
    pattern_or_tag: str


@dataclass(frozen=True)
class StoredFacts:
    messages: list[StoredMessage]
    mistakes: list[StoredMistake]
    right_uses: list[str]
    words: list[str]
    facts: list[str]
    levels: dict[str, str]
    offers: list[str]


class Product(Protocol):
    name: str

    def text_hash(self) -> str:
        """Identify the lesson text of the product."""
        ...

    def free_red(self, case: Case) -> str | None:
        """Give the reason why the product cannot do the case, with no paid run."""
        ...

    def prepare(self, folder: Path, history: History) -> None:
        """Make a learner folder from the invented history."""
        ...

    def send(self, folder: Path, message: str, max_usd: float) -> ClaudeRun:
        """Send one message of the learner to the teacher."""
        ...

    def read_facts(self, folder: Path) -> StoredFacts:
        """Read the facts that the product stored in the folder."""
        ...
