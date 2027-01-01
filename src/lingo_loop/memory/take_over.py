"""The one-time save of the old history, in one transaction."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from lingo_loop.errors import TutorError
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory.database import (
    copy_memory,
    learner_day,
    needed_version,
    reading,
    storable,
    time_text,
    write,
)
from lingo_loop.memory.events import chat_row
from lingo_loop.memory.names import same_text
from lingo_loop.memory.remember import spread_day

_HOST = "old_lingo_loop"
_CHAT = "move"
_HELP = "Ask for help, and keep the old folder."


@dataclass(frozen=True)
class OldAnswer:
    id: str
    text: str
    state: Literal["checked", "unchecked", "not_evidence"]
    sent_at: datetime


@dataclass(frozen=True)
class OldMistakeRow:
    answer_id: str | None
    tag: str
    quote: str
    better: str | None
    note: str | None


@dataclass(frozen=True)
class OldReview:
    answer_id: str
    right: bool


@dataclass(frozen=True)
class OldWord:
    key: str
    label: str
    meaning: str | None
    sentence: str | None
    source: str | None
    due_at: datetime
    reviews: list[OldReview]


@dataclass(frozen=True)
class OldProfile:
    native_language: str | None
    target_level: str | None
    interests: list[str]
    wishes: list[str]


@dataclass(frozen=True)
class OldHistory:
    answers: list[OldAnswer]
    mistakes: list[OldMistakeRow]
    words: list[OldWord]
    profile: OldProfile
    answer_count: int
    mistake_count: int
    left_out: list[str]


@dataclass(frozen=True)
class MoveCounts:
    answers: int
    mistakes: int
    words: int


def _refuse_moved(db: sqlite3.Connection, folder: LearnerFolder) -> None:
    with reading(folder.memory):
        moved = db.execute("SELECT 1 FROM chats WHERE host = ?", (_HOST,)).fetchone()
    if moved:
        raise TutorError(
            f"Nothing was changed: {folder.shown} already has your old history.",
            "Nothing else is necessary.",
        )


def _message(ids: dict[str, int], answer_id: str | None) -> int:
    if answer_id is None or answer_id not in ids:
        raise TutorError(
            "Nothing was changed: a mistake or a review in the old history has no answer.", _HELP
        )
    return ids[answer_id]


def _save_answers(
    db: sqlite3.Connection, now: datetime, answers: list[OldAnswer]
) -> dict[str, int]:
    """Store each answer as a moved message, and give the message id of each answer id."""
    # The row of the chat is also the record that the move is done.
    chat = chat_row(db, _HOST, _CHAT, now)
    ids: dict[str, int] = {}
    for answer in answers:
        row = db.execute(
            "INSERT INTO messages"
            " (chat_id, host_message_id, origin, state, text, sent_at, day)"
            " VALUES (?, ?, 'moved', ?, ?, ?, ?)",
            (
                chat,
                answer.id,
                answer.state,
                answer.text,
                time_text(answer.sent_at),
                learner_day(db, answer.sent_at).isoformat(),
            ),
        )
        assert row.lastrowid is not None
        ids[answer.id] = row.lastrowid
    return ids


def _save_mistakes(
    db: sqlite3.Connection, ids: dict[str, int], mistakes: list[OldMistakeRow]
) -> None:
    for mistake in mistakes:
        db.execute(
            "INSERT INTO uses (message_id, result, quote, better, unaided, old_tag, note)"
            " VALUES (?, 'wrong', ?, ?, 0, ?, ?)",
            (
                _message(ids, mistake.answer_id),
                mistake.quote,
                None if mistake.better is None else storable(mistake.better),
                mistake.tag,
                None if mistake.note is None else storable(mistake.note),
            ),
        )


def _save_word(db: sqlite3.Connection, now: datetime, word: OldWord) -> int:
    """Make the word, or fill only the empty fields of a stored one, and give its item id."""
    fields = tuple(
        None if value is None else storable(value)
        for value in (word.meaning, word.sentence, word.source)
    )
    row = db.execute("SELECT id FROM items WHERE kind = 'word' AND key = ?", (word.key,)).fetchone()
    if row is not None:
        db.execute(
            "UPDATE items SET meaning = coalesce(meaning, ?), sentence = coalesce(sentence, ?),"
            " source = coalesce(source, ?) WHERE id = ?",
            (*fields, row[0]),
        )
        return row[0]
    today = learner_day(db, now)
    made = db.execute(
        "INSERT INTO items"
        " (kind, key, label, meaning, sentence, source, added_by, first_due, created_day)"
        " VALUES ('word', ?, ?, ?, ?, ?, 'moved', ?, ?)",
        (word.key, word.label, *fields, spread_day(db, "word", today), today.isoformat()),
    ).lastrowid
    assert made is not None
    return made


def _save_words(
    db: sqlite3.Connection, now: datetime, ids: dict[str, int], words: list[OldWord]
) -> None:
    # The longest overdue word gets the first free day.
    for word in sorted(words, key=lambda word: word.due_at):
        item = _save_word(db, now, word)
        for review in word.reviews:
            message = _message(ids, review.answer_id)
            db.execute(
                "INSERT INTO uses (item_id, message_id, result, quote, unaided)"
                " SELECT ?, id, ?, text, 0 FROM messages WHERE id = ?",
                (item, "right" if review.right else "wrong", message),
            )


def _save_profile(db: sqlite3.Connection, now: datetime, profile: OldProfile) -> None:
    """Store the facts and settings that the memory does not have, because its own are newer."""
    settings = (
        ("native_language", profile.native_language),
        ("target_level", profile.target_level),
    )
    for name, value in settings:
        if value:
            db.execute(
                "INSERT INTO settings (name, value, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT (name) DO NOTHING",
                (name, storable(value), time_text(now)),
            )
    for kind, texts in (("interest", profile.interests), ("wish", profile.wishes)):
        stored = {
            same_text(text)
            for (text,) in db.execute("SELECT text FROM facts WHERE kind = ?", (kind,))
        }
        for text in (" ".join(storable(text).split()) for text in texts):
            if same_text(text) and same_text(text) not in stored:
                stored.add(same_text(text))
                db.execute(
                    "INSERT INTO facts (kind, text, created_at) VALUES (?, ?, ?)",
                    (kind, text, time_text(now)),
                )


def _counts(db: sqlite3.Connection, words: list[OldWord]) -> MoveCounts:
    """Read from the memory what is in it now."""
    (answers,) = db.execute("SELECT count(*) FROM messages WHERE origin = 'moved'").fetchone()
    (mistakes,) = db.execute(
        "SELECT count(*) FROM uses JOIN messages ON messages.id = message_id"
        " WHERE origin = 'moved' AND result = 'wrong' AND item_id IS NULL"
    ).fetchone()
    (stored,) = db.execute(
        "SELECT count(*) FROM items"
        " WHERE kind = 'word' AND key IN (SELECT value FROM json_each(?))",
        (json.dumps([word.key for word in words]),),
    ).fetchone()
    return MoveCounts(answers, mistakes, stored)


def _compare(folder: LearnerFolder, history: OldHistory, counts: MoveCounts) -> None:
    for name, arrived, wanted in (
        ("answers", counts.answers, history.answer_count),
        ("mistakes", counts.mistakes, history.mistake_count),
    ):
        if arrived != wanted:
            raise TutorError(
                f"Stopped: {arrived} of {wanted} {name} arrived."
                f" {folder.shown} is not used, and the old folder is unchanged.",
                _HELP,
            )


def take_over(
    db: sqlite3.Connection, folder: LearnerFolder, now: datetime, history: OldHistory
) -> MoveCounts:
    """Copy the memory, then store the complete old history or nothing."""
    _refuse_moved(db, folder)
    # A copy cannot be made inside a transaction.
    copy_memory(db, folder, needed_version(), now)
    try:
        with write(db):
            # Another move can end between the first test and the lock.
            _refuse_moved(db, folder)
            ids = _save_answers(db, now, history.answers)
            _save_mistakes(db, ids, history.mistakes)
            _save_words(db, now, ids, history.words)
            _save_profile(db, now, history.profile)
            counts = _counts(db, history.words)
            _compare(folder, history, counts)
    except (sqlite3.Error, ValueError, OverflowError) as error:
        raise TutorError(
            f"Nothing was changed: the old history could not be written: {error}.", _HELP
        ) from error
    return counts
