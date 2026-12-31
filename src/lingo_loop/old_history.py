"""The read of the history of the old product, which changes nothing in its folder."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast, get_args

from pydantic import BaseModel
from ruamel.yaml import YAML, YAMLError

from lingo_loop.errors import TutorError
from lingo_loop.memory import (
    Band,
    OldAnswer,
    OldHistory,
    OldMistakeRow,
    OldProfile,
    OldReview,
    OldWord,
    language_name,
    word_key,
)

_DATABASE = "history.sqlite3"
_APP = "language-tutor"
_VERSIONS = range(1, 7)
_BOOK_VERSION = 5
# The cards that the old product made itself: prompt, lemma and accepted answers.
_SAMPLES = (
    ("hello", "привіт", ["привіт", "privit"]),
    ("thank you", "дякую", ["дякую", "diakuiu", "dyakuyu"]),
)
_HELP = "Ask for help, and keep the old folder."

Row = dict[str, Any]


class _Profile(BaseModel):
    native_language: str | None = None
    target_language: str = "uk"
    level_target: str | None = None
    interests: list[str] = []
    constraints: list[str] = []


@dataclass
class _Word:
    """One word while its cards and lookups come together."""

    label: str
    due_at: datetime
    meanings: list[str] = field(default_factory=list[str])
    sentence: str | None = None
    source: str | None = None
    reviews: list[OldReview] = field(default_factory=list[OldReview])


def _default_folders() -> tuple[Path, Path]:
    """Give the state folder and the config folder that the old product used with no setting."""
    if sys.platform == "darwin":
        folder = Path.home() / "Library" / "Application Support" / _APP
        return folder, folder
    if sys.platform == "win32":
        folder = Path(os.environ.get("LOCALAPPDATA", "~/AppData/Local")).expanduser() / _APP / _APP
        return folder, folder
    state = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    config = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(state).expanduser() / _APP, Path(config).expanduser() / _APP


def _locate(folder: Path) -> tuple[Path, Path] | None:
    """Give the database and the profile of an old folder."""
    if (folder / "state" / _DATABASE).is_file():
        return folder / "state" / _DATABASE, folder / "config" / "profile.yaml"
    state, config = _default_folders()
    if folder.resolve() == state.resolve() and (folder / _DATABASE).is_file():
        return folder / _DATABASE, config / "profile.yaml"
    return None


def _stamps(files: list[Path]) -> list[tuple[int, int]]:
    """Give the size and the modification time of each file that is there."""
    return [(found.st_size, found.st_mtime_ns) for found in (f.stat() for f in files if f.exists())]


@contextmanager
def _copied(database: Path) -> Generator[sqlite3.Connection]:
    """Open a copy of the database, because an open of the original can change its folder."""
    with tempfile.TemporaryDirectory() as temporary:
        source = database.resolve()
        parts = [Path(f"{source}{suffix}") for suffix in ("", "-wal", "-shm", "-journal")]
        # A reader also writes to `-shm`, so only the files with the data tell of a change.
        before = _stamps(parts[:2])
        for part in parts:
            if part.exists():
                shutil.copyfile(part, Path(temporary) / part.name)
        if _stamps(parts[:2]) != before:
            raise TutorError(
                "The old history changed during the copy.",
                "Close your old lessons, then run the command again.",
            )
        with closing(sqlite3.connect(Path(temporary) / source.name)) as db:
            db.row_factory = lambda cursor, row: {
                column[0]: value for column, value in zip(cursor.description, row, strict=True)
            }
            yield db


def _time(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _version(db: sqlite3.Connection, folder: Path) -> int:
    version = None
    if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'migration_records'").fetchone():
        version = db.execute("SELECT max(version) AS v FROM migration_records").fetchone()["v"]
    if version not in _VERSIONS:
        raise TutorError(
            f"Nothing was changed: the history in {folder} has an unknown version.", _HELP
        )
    return cast("int", version)


def _profile(path: Path) -> _Profile:
    try:
        return _Profile.model_validate(YAML(typ="safe", pure=True).load(path))  # pyright: ignore[reportUnknownMemberType]
    except (OSError, ValueError, YAMLError) as error:
        raise TutorError(
            f"Nothing was changed: the profile {path} cannot be read.", _HELP
        ) from error


def _answer(row: Row) -> OldAnswer:
    state: Literal["checked", "unchecked", "not_evidence"] = "checked"
    if row["outcome"] == "pending":
        state = "unchecked"
    elif row["skill"] == "vocab":
        state = "not_evidence"
    return OldAnswer(row["id"], row["learner_answer"], state, _time(row["recorded_at"]))


def _mistake(row: Row, answer: Row | None) -> OldMistakeRow:
    text: str = answer["learner_answer"] if answer else ""
    start, end = row["span_start"], row["span_end"]
    part = "" if start is None or end is None or not 0 <= start < end else text[start:end]
    raw: str = (answer["feedback_envelope_json"] if answer else None) or "null"
    feedback: Row = json.loads(raw) or {}
    return OldMistakeRow(
        row["answer_event_id"],
        row["tag"],
        row["span_text"] or part or text,
        feedback.get("corrected_answer") or None,
        row["explanation"] or None,
    )


def _is_english(language: str) -> bool:
    return language_name(language.split("-")[0]).casefold() == "english"


def _words(
    cards: list[Row], reviews: list[Row], lookups: list[Row], profile_english: bool
) -> tuple[list[OldWord], list[str]]:
    """Give one word for each key, and name what does not move."""
    words: dict[str, _Word] = {}
    keys: dict[str, str | None] = {}
    samples = other = empty = 0
    for card in cards:
        keys[card["id"]] = None
        accepted: list[str] = json.loads(card["accepted_answers_json"])
        if (card["prompt"], card["lemma"], accepted) in _SAMPLES:
            samples += 1
            continue
        if not _is_english(card["target_language"]):
            other += 1
            continue
        # The prompt of a cloze card is a sentence, and its first answer is the hidden word.
        cloze = card.get("card_type") == "cloze"
        shown = next(iter(accepted), "") if cloze else card["prompt"]
        label = " ".join((card["lemma"] or shown).split())
        key = word_key(label)
        if not key:
            empty += 1
            continue
        keys[card["id"]] = key
        due = _time(card["due_at"])
        word = words.setdefault(key, _Word(label, due))
        word.due_at = min(word.due_at, due)
        word.meanings += [a for a in accepted if a and a not in word.meanings]
    for review in reviews:
        if key := keys.get(review["vocabulary_item_id"]):
            words[key].reviews.append(
                OldReview(review["answer_event_id"], review["verdict"] == "correct")
            )
    other_looked_up: set[str] = set()
    for lookup in lookups:
        if lookup["vocab_item_id"] in keys:
            key = keys[lookup["vocab_item_id"]]
        elif lookup["kind"] == "word":
            label = " ".join(lookup["content"].split())
            key = word_key(label)
            if key and not profile_english:
                other_looked_up.add(key)
                key = None
            elif key:
                words.setdefault(key, _Word(label, _time(lookup["created_at"])))
        else:
            key = None
        if not key:
            continue
        # The lookups come with the newest first.
        word = words[key]
        if word.sentence is None and lookup["context"]:
            word.sentence, word.source = lookup["context"], lookup["title"]
        elif word.source is None:
            word.source = lookup["title"]
    left_out = [
        line
        for count, line in (
            (samples, f"Sample cards that did not move: {samples}."),
            (other, f"Cards of another language that did not move: {other}."),
            (empty, f"Cards with no word that did not move: {empty}."),
            (
                len(other_looked_up),
                f"Looked-up words of another language that did not move: {len(other_looked_up)}.",
            ),
        )
        if count
    ]
    moved = [
        OldWord(
            key,
            word.label,
            ", ".join(word.meanings) or None,
            word.sentence,
            word.source,
            word.due_at,
            word.reviews,
        )
        for key, word in words.items()
    ]
    return moved, left_out


def _read(db: sqlite3.Connection, folder: Path, profile_path: Path) -> OldHistory:
    if db.execute("PRAGMA quick_check").fetchall() != [{"quick_check": "ok"}]:
        raise sqlite3.DatabaseError("the database is damaged")
    version = _version(db, folder)
    profile = _profile(profile_path)
    answers = db.execute("SELECT * FROM answer_events ORDER BY recorded_at, rowid").fetchall()
    by_id = {row["id"]: row for row in answers}
    mistakes = db.execute("SELECT * FROM mistake_events ORDER BY created_at, rowid").fetchall()
    lookups: list[Row] = []
    if version >= _BOOK_VERSION:
        lookups = db.execute(
            "SELECT book_lookups.*, title FROM book_lookups"
            " LEFT JOIN book_sessions USING (book_session_id)"
            " ORDER BY created_at DESC, book_lookups.rowid DESC"
        ).fetchall()
    words, left_out = _words(
        db.execute("SELECT * FROM vocabulary_items ORDER BY created_at, id").fetchall(),
        db.execute("SELECT * FROM vocabulary_reviews ORDER BY reviewed_at, rowid").fetchall(),
        lookups,
        _is_english(profile.target_language),
    )
    level = (profile.level_target or "").strip()
    band = level.upper() if level.upper() in get_args(Band) else None
    if level and not band:
        left_out.append(f'The target level "{level}" is not a CEFR level and did not move.')
    native = " ".join((profile.native_language or "").split())
    return OldHistory(
        [_answer(row) for row in answers],
        [_mistake(row, by_id.get(row["answer_event_id"])) for row in mistakes],
        words,
        OldProfile(
            language_name(native) if native else None,
            band,
            profile.interests,
            profile.constraints,
        ),
        db.execute("SELECT count(*) AS n FROM answer_events").fetchone()["n"],
        db.execute("SELECT count(*) AS n FROM mistake_events").fetchone()["n"],
        left_out,
    )


def read_old_history(folder: Path) -> OldHistory:
    """Read an old folder of each version from 1 to 6 as plain records."""
    try:
        found = _locate(folder)
        if found is None:
            raise TutorError(
                f"Nothing was changed: there is no history in {folder}.",
                "Run `tutor move` with the folder of your old history.",
            )
        database, profile = found
        with _copied(database) as db:
            return _read(db, folder, profile)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, AttributeError) as error:
        raise TutorError(
            f"Nothing was changed: the history in {folder} cannot be read: {error}.", _HELP
        ) from error


def find_old_history() -> Path | None:
    """Give the old folder of this computer when it has one answer or more."""
    home = os.environ.get("LANGUAGE_TUTOR_HOME")
    folder = Path(home).expanduser().resolve() if home else _default_folders()[0]
    try:
        found = _locate(folder)
        if found is None:
            return None
        with _copied(found[0]) as db:
            answer = db.execute("SELECT 1 FROM answer_events LIMIT 1").fetchone()
    # A broken old history must not stop the setup of the teacher.
    except (OSError, sqlite3.Error, TutorError):
        return None
    return folder if answer else None
