"""The delete of messages, facts and words on the word of the learner."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory.calls import ForgetCall
from lingo_loop.memory.database import clean, delete_copies, open_cleanup, reading, write
from lingo_loop.memory.events import said
from lingo_loop.memory.names import by_first_words, by_text, same_text, word_key
from lingo_loop.memory.numbers import NAME_WORDS
from lingo_loop.memory.text_filter import fingerprint

_NOTHING = "Nothing is removed."
_NO_YES = f"{_NOTHING} The newest message of the learner does not have these words of yes."


@dataclass(frozen=True)
class _Found:
    """The rows that one call removes or changes, and the names that do not fit."""

    messages: list[tuple[int, str, str]]
    # None when the call does not ask for the imported messages.
    imported: list[int] | None
    uses: list[int]
    mistakes: int
    facts: list[int]
    words: list[int]
    kept_words: list[int]
    patterns: list[int]
    problems: list[str]

    def numbers(self) -> str:
        counts = (
            (self.mistakes, "mistake"),
            (len(self.facts), "fact"),
            (len(self.words), "word"),
        )
        return ", ".join(_count(number, name) for number, name in counts)


def _count(number: int, name: str) -> str:
    return f"{number} {name}" if number == 1 else f"{number} {name}s"


def _one[T](name: str, fits: Sequence[tuple[T, str]], problems: list[str]) -> list[T]:
    """Give the rows of the one text that fits, because no name can part equal texts."""
    texts = {form for _, form in fits}
    if len(texts) == 1:
        return [row for row, _ in fits]
    reason = "fits more than one row" if texts else "fits no row"
    problems.append(f"- {' '.join(f'"{name}" {reason}'.split())}")
    return []


def _find(db: sqlite3.Connection, call: ForgetCall) -> _Found:
    """Find the rows of a call, for the preview and for the delete."""
    problems: list[str] = []
    stored: dict[int, tuple[str, str]] = {
        row: (day, text)
        for row, day, text in db.execute(
            "SELECT id, day, text FROM messages WHERE state != 'forgotten' ORDER BY sent_at, id"
        )
    }
    forms = {row: same_text(text) for row, (_, text) in stored.items()}
    messages: set[int] = set()
    for name in call.messages:
        start = same_text(name)
        fits = by_first_words(start, forms.items()) if start else []
        if len(start.split()) < NAME_WORDS:
            # A short name is the complete message, so a longer one does not fit.
            fits = [row for row in fits if forms[row] == start] or fits
        messages.update(_one(name, [(row, forms[row]) for row in fits], problems))
    imported: set[int] = set()
    if call.imported:
        sql = "SELECT id FROM messages WHERE origin = 'imported' AND state != 'forgotten'"
        imported = {row for (row,) in db.execute(sql)}
    facts: set[int] = set()
    all_facts = db.execute("SELECT id, kind, text, message_id FROM facts").fetchall()
    for name in call.facts:
        equal, containing = by_text(name, ((fact, fact[2]) for fact in all_facts))
        fits = [(fact, same_text(fact[2])) for fact in equal or containing]
        for fact, kind, _, message in _one(name, fits, problems):
            facts.add(fact)
            if kind == "story" and message in stored:
                messages.add(message)
    # A message that is also named keeps its row and its fingerprint.
    named, messages = messages, messages | imported
    facts.update(fact for fact, _, _, message in all_facts if message in messages)
    words: set[int] = set()
    all_words = db.execute("SELECT id, key, message_id FROM items WHERE kind = 'word'").fetchall()
    for name in call.words:
        key = word_key(name)
        fits = [(word, stored_key) for word, stored_key, _ in all_words if stored_key == key]
        words.update(_one(name, fits, problems))
    uses = db.execute("SELECT id, item_id, message_id, result FROM uses").fetchall()
    used_elsewhere = {item for _, item, message, _ in uses if message not in messages}
    from_messages = {word for word, _, message in all_words if message in messages} - words
    words |= from_messages - used_elsewhere
    gone = [use for use in uses if use[2] in messages or use[1] in words]
    kinds = dict(db.execute("SELECT id, kind FROM items"))
    return _Found(
        messages=[(row, *stored[row]) for row in stored if row in named],
        imported=sorted(imported - named) if call.imported else None,
        uses=[use for use, *_ in gone],
        # The row of a saved word repeats the mistake of a pattern.
        mistakes=sum(
            result == "wrong" and kinds.get(item) != "word" for _, item, _, result in gone
        ),
        facts=sorted(facts),
        words=sorted(words),
        kept_words=sorted(from_messages & used_elsewhere),
        patterns=sorted({item for _, item, *_ in gone if kinds.get(item) == "pattern"}),
        problems=problems,
    )


def _delete(db: sqlite3.Connection, found: _Found) -> None:
    imported = found.imported or []
    messages = [(row,) for row in [*(row for row, _, _ in found.messages), *imported]]
    db.executemany(
        "UPDATE messages SET text = '', state = 'forgotten', fingerprint = ? WHERE id = ?",
        [(fingerprint(text), row) for row, _, text in found.messages],
    )
    db.executemany("DELETE FROM levels WHERE message_id = ?", messages)
    db.executemany("DELETE FROM uses WHERE id = ?", [(use,) for use in found.uses])
    db.executemany("DELETE FROM facts WHERE id = ?", [(fact,) for fact in found.facts])
    db.executemany("DELETE FROM items WHERE id = ?", [(word,) for word in found.words])
    db.executemany(
        "UPDATE items SET sentence = NULL, message_id = NULL WHERE id = ?",
        [(word,) for word in found.kept_words],
    )
    db.executemany(
        "DELETE FROM items WHERE id = ? AND NOT EXISTS"
        " (SELECT 1 FROM uses WHERE item_id = items.id)",
        [(pattern,) for pattern in found.patterns],
    )
    # A teacher text can repeat the story, and a state text in a chat can show it.
    db.execute("DELETE FROM teacher_texts")
    db.execute("UPDATE chats SET state_at = NULL, state_day = NULL")
    if found.imported is None:
        return
    chats = {
        db.execute("DELETE FROM messages WHERE id = ? RETURNING chat_id", (row,)).fetchone()
        for row in imported
    }
    db.executemany(
        "DELETE FROM chats WHERE id = ?"
        " AND NOT EXISTS (SELECT 1 FROM messages WHERE chat_id = chats.id)",
        chats,
    )
    db.execute("DELETE FROM settings WHERE name = 'import_consent'")


def _preview(found: _Found) -> str:
    lines = [f"{_NOTHING} With the yes of the learner, this goes:"]
    for _, day, text in found.messages:
        lines.append(f'- message of {day}: "{" ".join(text.split()[:NAME_WORDS])}"')
    if found.imported is not None:
        lines.append(f"- {_count(len(found.imported), 'imported message')}")
    lines.append(found.numbers())
    return "\n".join(lines)


def _forget_now(db: sqlite3.Connection, folder: LearnerFolder, call: ForgetCall, yes: str) -> str:
    """Delete the rows of the call in the open transaction, and give the answer."""
    if not said(db, yes):
        return _NO_YES
    found = _find(db, call)
    if found.problems:
        return "\n".join([_NOTHING, *found.problems])
    _delete(db, found)
    open_cleanup(db)
    # Before the commit, so that a copy that stays stops the whole delete.
    delete_copies(folder)
    gone = len(found.messages) + len(found.imported or [])
    return f"forgotten: {_count(gone, 'message')}, {found.numbers()}"


def forget(db: sqlite3.Connection, folder: LearnerFolder, call: ForgetCall) -> str:
    """Say what a call removes, and remove it when the learner said yes."""
    if call.yes is None:
        with reading(folder.memory):
            found = _find(db, call)
        return "\n".join([_NOTHING, *found.problems]) if found.problems else _preview(found)
    with write(db):
        answer = _forget_now(db, folder, call, call.yes)
    # Also after a refusal, so that a second equal call finishes an open cleanup.
    clean(db)
    return answer
