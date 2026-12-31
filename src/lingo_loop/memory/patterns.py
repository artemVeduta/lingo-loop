"""The error tags and the list of common error patterns."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class ErrorTag(StrEnum):
    ARTICLES = "articles"
    PREPOSITIONS = "prepositions"
    TENSE = "tense"
    VERB_FORM = "verb_form"
    AGREEMENT = "agreement"
    COUNTABILITY = "countability"
    PRONOUNS = "pronouns"
    WORD_ORDER = "word_order"
    VOCABULARY = "vocabulary"
    COLLOCATION = "collocation"
    SPELLING = "spelling"
    PUNCTUATION = "punctuation"
    UNCATEGORIZED = "uncategorized"


@dataclass(frozen=True)
class Pattern:
    """One common error with its plain label and one example."""

    key: str
    label: str
    tag: ErrorTag
    wrong: str
    right: str


def _read() -> dict[str, Pattern]:
    with (Path(__file__).parent / "patterns.toml").open("rb") as file:
        entries = tomllib.load(file)
    return {
        key: Pattern(key, e["label"], ErrorTag(e["tag"]), e["wrong"], e["right"])
        for key, e in entries.items()
    }


PATTERNS: dict[str, Pattern] = _read()
