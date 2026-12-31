"""The one filter for secrets and pastes, and the words and the fingerprint of a filtered text."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from itertools import groupby

from lingo_loop.memory.names import same_text
from lingo_loop.memory.numbers import (
    IMPORT_WORDS,
    MACHINE_LINES,
    PASTE_LINES,
    SECRET_CHARACTERS,
)

REMOVED = "[removed]"

# Each expression has no nested repeat over the same characters, so its time stays linear.
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL
)
_FENCE = re.compile(r"^[ \t]*```.*?(?:```|\Z)", re.DOTALL | re.MULTILINE)
_MACHINE_LINE = re.compile(
    r"\s*(?:"
    r"\[?(?:\d{4}-\d\d-\d\d[ T]\d\d:\d\d|\d\d:\d\d:\d\d|[A-Z][a-z]{2} [ \d]\d \d\d:\d\d:\d\d)"
    r"|Traceback|at |\$ |>>> |PS [A-Z]:\\|[\w.-]+@[\w.-]+:\S*[$#] )"
)
_URL_USER = re.compile(r"(?<=://)[^\s/?#]+(?=@)")
_KNOWN_SECRET = re.compile(
    r"(?<![A-Za-z0-9_-])(?:sk-|ghp_|gho_|github_pat_|xox[a-z]-|AKIA|AIza|glpat-)[A-Za-z0-9_-]{8,}"
)
_NAMED_SECRET = re.compile(
    r"(?<![^\W_])((?:password|passwort|passcode|pin|token|secret|api[ _-]?key)\b"
    r"(?:\s+is\b(?:\s*[:=])?|\s*[:=])\s*)([^\s,;]+)",
    re.IGNORECASE,
)
# These nouns are also ordinary words, so a sentence can go on with any word after "is".
_ORDINARY_START = re.compile(r"(?:pin|token|secret)\s+is\s*", re.IGNORECASE)
_ORDINARY_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_TOKEN = re.compile(r"[A-Za-z0-9+_=-]+")
_MARKS = re.compile(rf"{re.escape(REMOVED)}(?:\s*{re.escape(REMOVED)})+")
_AROUND_A_WORD = "\"'()[]{}<>.!?:…«»“”‘’"
# A word of this list after "password is" is a part of a sentence and not a secret.
_COMMON_TEXT = """
    a about after again all already also always an and any at bad bag because before best better
    big blocked broken but by called changed correct damaged dead difficult different disabled
    easy empty expired failing false fine for forgotten from gone good hard hidden his her here
    how important in incorrect invalid its just key kind like locked long lost maybe missing my
    name never new nice no not now of ok okay old on one only or our over patience practice
    practise private probably quite rejected required right safe same saved secret secure short
    simple so some something still strong stupid that the their them then there these thing
    this those to too true under unknown valid very weak what when where which who why with
    word working wrong your
"""
_COMMON_WORDS = frozenset(_COMMON_TEXT.split())


def _named(match: re.Match[str]) -> str:
    value = match[2]
    word = value.strip(_AROUND_A_WORD)
    if not word or word.lower() in _COMMON_WORDS or REMOVED in value:
        return match[0]
    # ponytail: a secret of letters only stays here; a word list of English would find it.
    if _ORDINARY_START.fullmatch(match[1]) and _ORDINARY_WORD.fullmatch(word):
        return match[0]
    return match[1] + value.replace(word, REMOVED, 1)


def _token(match: re.Match[str]) -> str:
    text = match[0]
    mixed = any(c.isalpha() for c in text) and any(c.isdigit() for c in text)
    return REMOVED if len(text) >= SECRET_CHARACTERS and mixed else text


def _mask(lines: list[str], belongs: Callable[[str], bool], least: int) -> list[str]:
    """Put one mark in the place of `least` or more lines in sequence that belong together."""
    result: list[str] = []
    for found, group in groupby(lines, belongs):
        block = list(group)
        result += [REMOVED] if found and len(block) >= least else block
    return result


def clean_text(text: str) -> str:
    """Give the text with the mark `[removed]` in the place of each secret and each paste."""
    text = _FENCE.sub(REMOVED, _PRIVATE_KEY.sub(REMOVED, text))
    lines = _mask(text.split("\n"), lambda line: bool(line.strip()), PASTE_LINES)
    lines = _mask(lines, lambda line: bool(_MACHINE_LINE.match(line)), MACHINE_LINES)
    text = _URL_USER.sub(REMOVED, "\n".join(lines))
    text = _NAMED_SECRET.sub(_named, _KNOWN_SECRET.sub(REMOVED, text))
    return _MARKS.sub(REMOVED, _TOKEN.sub(_token, text))


def word_count(text: str) -> int:
    """Count the parts between spaces that have a letter or a digit, without the marks."""
    parts = text.replace(REMOVED, " ").split()
    return sum(any(map(str.isalnum, part)) for part in parts)


def fingerprint(text: str) -> str | None:
    """Give the SHA-256 of the compare form of a filtered text, or `None` for a short text."""
    if word_count(text) < IMPORT_WORDS:
        return None
    return hashlib.sha256(same_text(text).encode()).hexdigest()
