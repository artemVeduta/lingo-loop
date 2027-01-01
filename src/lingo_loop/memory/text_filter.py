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
    PASSWORD_WORDS,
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
_SECRET_NAME = re.compile(
    r"(?<![^\W_])(?P<name>password|passwort|passcode|pin|token|secret|api[ _-]?key)\b"
    r"(?:\s+is\b(?:\s*(?P<mark>[:=]))?|\s*(?P<sign>[:=]))\s*",
    re.IGNORECASE,
)
# The limit of words keeps the time linear.
_VALUE = re.compile(r"[^\s,;]+(?:[^\S\n]+[^\s,;]+){0,11}")
_PASSWORDS = ("password", "passwort", "passcode")
# These nouns are also ordinary words, so a sentence can go on with any word after "is".
_ORDINARY_NAMES = ("pin", "token", "secret")
_QUOTES = "\"'`«“„‘»”’"
_SENTENCE_END = re.compile(rf"[.!?]+[{_QUOTES})\]]*")
_ORDINARY_WORD = re.compile(r"[^\W\d_]+(?:['’-][^\W\d_]+)*")
_TOKEN = re.compile(r"[A-Za-z0-9+_=-]+")
_MARKS = re.compile(rf"{re.escape(REMOVED)}(?:\s*{re.escape(REMOVED)})+")
_AROUND_A_WORD = "\"'()[]{}<>.!?:…«»“”‘’"
# A word of this list after "password is" is a part of a sentence and not a secret.
_COMMON_TEXT = """
    a about accepted after again all already also always am an and any anymore are as at bad bag
    be because been before best better big blocked broken but by called can changed correct could
    damaged dead did difficult different disabled do does easy empty enough even every everywhere
    expired failing false fine for forgotten from gone good had hard has have he hidden his her
    here how i if important in incorrect invalid is it its just key kind like locked long lost
    many maybe me missing more most much my name never new nice no not now of ok okay old on one
    only or our over patience please practice practise private probably quite rejected required
    right safe same saved secret secure she short should simple since so some something still
    strong stupid than that the their them then there these they thing this those to today
    tomorrow too true under unknown until us valid very was we weak were what when where which
    who why will with without word working would wrong yesterday you your
"""
_COMMON_WORDS = frozenset(_COMMON_TEXT.split())


def _is_common(word: str) -> bool:
    bare = word.strip(_AROUND_A_WORD)
    return not bare or bare.lower() in _COMMON_WORDS


def _first(words: list[str], fits: Callable[[str], bool]) -> int:
    """Give the number of the first word that fits, or the number of all words."""
    return next((number for number, word in enumerate(words) if fits(word)), len(words))


def _password_words(words: list[str], marked: bool) -> int:
    """Count the first words that are one password, which can have several words."""
    closed = _first(words, lambda word: word.rstrip(".!?:")[-1:] in tuple(_QUOTES)) + 1
    quoted = words[0][0] in _QUOTES and closed <= len(words)
    words = words[
        : closed if quoted else _first(words, lambda word: bool(_SENTENCE_END.search(word))) + 1
    ]
    if quoted or marked:
        return 0 if all(map(_is_common, words)) else len(words)
    if not _is_common(words[0]):
        return _first(words, _is_common)
    # Three words that say no usual thing about a password are a part of it.
    after = _first(words[1:], _is_common)
    return 1 + after if after >= PASSWORD_WORDS else 0


def _secret_words(name: str, marked: bool, words: list[str]) -> int:
    """Count the first words after the name of a secret that are this secret."""
    if REMOVED in words[0]:
        return 0
    if name in _PASSWORDS:
        return _password_words(words, marked)
    word = words[0].strip(_AROUND_A_WORD)
    # ponytail: a short secret of letters only stays here; a word list of English would find it.
    ordinary = len(word) < SECRET_CHARACTERS and _ORDINARY_WORD.fullmatch(word)
    if _is_common(word) or (name in _ORDINARY_NAMES and not marked and ordinary):
        return 0
    return 1 + _first(words[1:], lambda word: not word.strip(_AROUND_A_WORD).isdigit())


def _remove_named(text: str) -> str:
    """Put the mark in the place of each secret that comes after its name."""
    parts: list[str] = []
    done = 0
    while name := _SECRET_NAME.search(text, done):
        parts.append(text[done : name.end()])
        done = name.end()
        if (value := _VALUE.match(text, done)) is None:
            continue
        words = list(re.finditer(r"\S+", value[0]))
        marked = bool(name["mark"] or name["sign"])
        count = _secret_words(name["name"].lower(), marked, [word[0] for word in words])
        if count:
            found = value[0][: words[count - 1].end()]
            parts.append(found.replace(found.strip(_AROUND_A_WORD), REMOVED, 1))
            done += len(found)
    return "".join([*parts, text[done:]])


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
    text = _remove_named(_KNOWN_SECRET.sub(REMOVED, text))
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
