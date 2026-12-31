from __future__ import annotations

import json
import shutil
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import init, move
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import OldHistory, OldMistake, RememberCall
from lingo_loop.old_history import find_old_history, read_old_history
from tests.lingo_loop.fakes import FakeHostCommands
from tests.lingo_loop.memory.conftest import memory_at, rows, take

FIXTURES = Path(__file__).parent / "fixtures" / "old_history"
NOW = "2026-03-02T10:00:00Z"
MOVED_MESSAGES = "SELECT count(*) FROM messages WHERE origin = 'moved'"
MISTAKES = "SELECT count(*) FROM uses WHERE result = 'wrong' AND item_id IS NULL"


def _old(root: Path, version: int = 6) -> Path:
    """Make an old folder with the layout of `LANGUAGE_TUTOR_HOME`."""
    (root / "state").mkdir(parents=True)
    (root / "config").mkdir()
    with closing(sqlite3.connect(root / "state" / "history.sqlite3")) as db:
        db.executescript((FIXTURES / f"v{version}.sql").read_text(encoding="utf-8"))
    shutil.copyfile(FIXTURES / "profile.yaml", root / "config" / "profile.yaml")
    return root


def _sql(old: Path, *statements: str) -> None:
    with closing(sqlite3.connect(old / "state" / "history.sqlite3")) as db, db:
        for statement in statements:
            db.execute(statement)


def _card(number: int, prompt: str, meaning: str, language: str = "en") -> str:
    return (
        "INSERT INTO vocabulary_items (id, target_language, prompt, lemma, accepted_answers_json,"
        " tags_json, state, ease_factor, repetition_count, interval_days, due_at, created_at,"
        f" updated_at, dedupe_key) VALUES ('x{number}', '{language}', '{prompt}', NULL,"
        f" '[\"{meaning}\"]', '[]', 'learning', 2.5, 0, 0, '2026-03-{number % 28 + 1:02d}T00:00:00+00:00',"
        f" '2026-03-01T00:00:00+00:00', '2026-03-01T00:00:00+00:00', 'x{number}')"
    )


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def _ready() -> None:
    with memory_at(NOW):
        pass


def _move(old: Path, *args: str) -> Result:
    return CliRunner().invoke(main, ["move", str(old), *args])


def _moved(old: Path) -> str:
    _ready()
    result = _move(old)
    assert result.exit_code == 0, result.output
    return result.stdout


def _stopped(old: Path, text: str) -> None:
    result = _move(old)
    assert result.exit_code == 1, result.output
    assert text in result.stdout
    assert len(result.stdout.splitlines()) == 2
    assert "Traceback" not in result.output
    assert rows("SELECT count(*) FROM messages") == [(0,)]
    assert rows("SELECT count(*) FROM chats") == [(0,)]


@pytest.mark.parametrize("version", range(1, 7))
def test_each_version_moves(home: Path, version: int) -> None:
    out = _moved(_old(home / "old", version))
    assert out.startswith(
        "Copied your history to ~/lingo-loop. Answers: 12 of 12. Mistakes: 9 of 9."
        " The old folder is unchanged; delete it when you want.\n"
    )
    assert "Words: 2." in out
    assert "Sample cards that did not move: 2." in out
    assert "stay in the old folder" in out
    assert "old commands" not in out
    assert rows(MOVED_MESSAGES) == [(12,)]
    assert rows(MISTAKES) == [(9,)]
    assert rows("SELECT host, host_chat_id FROM chats") == [("old_lingo_loop", "move")]
    assert rows("SELECT state, count(*) FROM messages GROUP BY state ORDER BY state") == [
        ("checked", 9),
        ("not_evidence", 2),
        ("unchecked", 1),
    ]
    assert rows("SELECT host_message_id, sent_at, day FROM messages ORDER BY id LIMIT 1") == [
        ("answer-01", "2026-03-02T10:00:00.000000Z", "2026-03-02")
    ]
    assert rows("SELECT quote, better, note, unaided, old_tag FROM uses ORDER BY id LIMIT 1") == [
        ("bought new bicycle", "I bought a new bicycle last week.", "Note 1.", 0, "article")
    ]
    assert rows("SELECT quote FROM uses WHERE note IN ('Note 3.', 'Note 7.') ORDER BY id") == [
        ("He is engineer",),
        ("Yesterday I cook soup for my neighbour.",),
    ]
    # Two equal old mistakes of one answer both arrive.
    assert rows("SELECT count(*) FROM uses WHERE quote = 'brother work'") == [(2,)]
    assert rows("SELECT key, meaning, added_by, message_id FROM items ORDER BY key") == [
        ("deadline", "термін", "moved", None),
        ("postpone", "відкласти", "moved", None),
    ]
    assert rows("SELECT result, quote, unaided FROM uses WHERE item_id IS NOT NULL") == [
        ("right", "postpone", 0),
        ("wrong", "postpon", 0),
    ]
    assert take(NOW, "message", "hi")


def test_equal_reviews_and_old_word_errors(home: Path) -> None:
    old = _old(home / "old")
    _sql(
        old,
        "UPDATE answer_events SET learner_answer = 'postpone' WHERE id = 'answer-11'",
        "UPDATE vocabulary_reviews SET verdict = 'correct'",
    )
    _moved(old)
    assert rows("SELECT result, quote FROM uses WHERE item_id IS NOT NULL") == [
        ("right", "postpone"),
        ("right", "postpone"),
    ]


def test_the_old_folder_does_not_change(home: Path) -> None:
    old = _old(home / "old")
    before = _files(old)
    _moved(old)
    assert _files(old) == before


def test_rows_in_the_wal_file_move(home: Path) -> None:
    old = _old(home / "old")
    with closing(sqlite3.connect(old / "state" / "history.sqlite3")) as writer:
        writer.execute("PRAGMA journal_mode = WAL")
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute(
            "INSERT INTO answer_events (id, session_id, skill, prompt_ref, learner_answer,"
            " outcome, recorded_at) VALUES ('late', 's', 'writing', 'p', 'A late one.',"
            " 'correct', '2026-03-20T10:00:00+00:00')"
        )
        writer.commit()
        before = _files(old)
        assert before["state/history.sqlite3-wal"]
        assert "Answers: 13 of 13." in _moved(old)
        assert _files(old) == before


def test_the_default_folder_of_the_old_product(home: Path) -> None:
    made = _old(home / "made")
    state = home / ".local" / "state" / "language-tutor"
    config = home / ".config" / "language-tutor"
    state.mkdir(parents=True)
    config.mkdir(parents=True)
    shutil.copyfile(made / "state" / "history.sqlite3", state / "history.sqlite3")
    shutil.copyfile(made / "config" / "profile.yaml", config / "profile.yaml")
    assert find_old_history() == state
    assert "Answers: 12 of 12." in _moved(state)
    assert [p.name for p in state.iterdir()] == ["history.sqlite3"]


def test_a_second_move_stops(home: Path) -> None:
    old = _old(home / "old")
    _moved(old)
    dump = "SELECT (SELECT count(*) FROM messages), (SELECT count(*) FROM uses), (SELECT count(*) FROM facts)"
    before = rows(dump)
    result = _move(old)
    assert result.exit_code == 1
    assert result.stdout.startswith(
        "Nothing was changed: ~/lingo-loop already has your old history.\n"
    )
    assert rows(dump) == before


def test_a_mistake_with_no_answer(home: Path) -> None:
    old = _old(home / "old")
    _sql(old, "UPDATE mistake_events SET answer_event_id = NULL WHERE id = 'mistake-9'")
    _ready()
    _stopped(old, "has no answer")


def test_an_error_in_the_middle_takes_all_back(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object) -> None:
        raise sqlite3.IntegrityError("broken")

    # The package has a function with the name of this module.
    monkeypatch.setattr(sys.modules["lingo_loop.memory.take_over"], "_save_profile", fail)
    _ready()
    _stopped(_old(home / "old"), "Nothing was changed: the old history could not be written")


def test_cards_are_spread(home: Path) -> None:
    old = _old(home / "old")
    _sql(
        old,
        "DELETE FROM book_lookups",
        "DELETE FROM vocabulary_reviews",
        "DELETE FROM vocabulary_items WHERE id LIKE 'card-%'",
        *(_card(n, f"word{n}", "meaning") for n in range(40)),
    )
    _moved(old)
    assert rows("SELECT count(*) FROM items WHERE kind = 'word'") == [(40,)]
    assert rows("SELECT count(*) FROM items WHERE key IN ('hello', 'thank you')") == [(0,)]
    per_day = rows("SELECT first_due, count(*) FROM items GROUP BY first_due ORDER BY first_due")
    assert max(count for _, count in per_day) == 3  # pyright: ignore[reportArgumentType, reportUnknownVariableType]
    # The longest overdue word is first.
    assert rows("SELECT key FROM items ORDER BY first_due, id LIMIT 2") == [("word0",), ("word28",)]


def test_old_mistake_gets_its_pattern(home: Path) -> None:
    _moved(_old(home / "old"))
    with memory_at(NOW) as memory:
        answer = memory.remember(
            RememberCall(
                old_mistakes=[
                    OldMistake(
                        tag="article", quote="bought new bicycle", pattern="article-first-mention"
                    )
                ]
            )
        )
    assert answer == "ok"
    found = rows(
        "SELECT old_tag, key, first_due FROM uses JOIN items ON items.id = item_id"
        " WHERE quote = 'bought new bicycle'"
    )
    old_tag, key, first_due = found[0]
    assert (old_tag, key) == ("article", "article-first-mention")
    assert date.fromisoformat(str(first_due)) >= date(2026, 3, 3)


def _sort(pattern: str, **fields: str) -> str:
    entry = OldMistake(tag="agreement", quote="brother work", pattern=pattern, **fields)
    with memory_at(NOW) as memory:
        return memory.remember(RememberCall(old_mistakes=[entry]))


def test_the_equal_twin_of_a_sorted_mistake_is_not_open(home: Path) -> None:
    _moved(_old(home / "old"))
    assert 'agreement: "brother work"' in str(take(NOW, "message", "hi", chat="before"))
    assert _sort("third-person-s") == "ok"
    assert 'agreement: "brother work"' not in str(take(NOW, "message", "hello", chat="after"))
    assert _sort("other-key", label="Other", pattern_tag="agreement") == "ok"
    assert rows("SELECT count(*), count(item_id) FROM uses WHERE quote = 'brother work'") == [
        (2, 1)
    ]
    assert rows("SELECT count(*) FROM items WHERE key = 'other-key'") == [(0,)]


def test_new_pattern_for_an_old_tag_that_is_not_in_the_list(home: Path) -> None:
    _moved(_old(home / "old"))
    entry = OldMistake(
        tag="article", quote="bought new bicycle", pattern="new-bicycle", label="No article"
    )
    with memory_at(NOW) as memory:
        refused = memory.remember(RememberCall(old_mistakes=[entry]))
        assert "is not one of the error tags" in refused
        entry = entry.model_copy(update={"pattern_tag": "articles"})
        assert memory.remember(RememberCall(old_mistakes=[entry])) == "ok"
    assert rows(
        "SELECT old_tag, key, tag FROM uses JOIN items ON items.id = item_id"
        " WHERE old_tag = 'article'"
    ) == [("article", "new-bicycle", "articles")]


@pytest.mark.parametrize("changed", ["history.sqlite3", "history.sqlite3-wal"])
def test_a_history_that_changes_during_the_copy(
    home: Path, monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    old = _old(home / "old")
    copy = shutil.copyfile

    def copy_while_an_old_command_writes(source: Path, target: Path) -> None:
        copy(source, target)
        with (old / "state" / changed).open("ab") as file:
            file.write(b"later")

    _ready()
    monkeypatch.setattr(shutil, "copyfile", copy_while_an_old_command_writes)
    _stopped(old, "The old history changed during the copy.")
    assert find_old_history() is None


def test_no_memory(home: Path) -> None:
    result = _move(_old(home / "old"))
    assert result.exit_code == 1
    assert "tutor init" in result.stdout
    assert not current_folder().root.exists()


def test_wrong_path_with_json(home: Path) -> None:
    _ready()
    result = _move(home / "nothing", "--json")
    assert result.exit_code == 1
    printed = json.loads(result.stdout)
    assert printed["ok"] is False
    assert printed["summary"] == (
        f"Nothing was changed: there is no history in {home / 'nothing'}."
    )
    assert printed["action"]


def test_book_sentence(home: Path) -> None:
    _moved(_old(home / "old"))
    assert rows("SELECT sentence, source FROM items WHERE key = 'postpone'") == [
        ("They had to postpone the night train.", "Night Train")
    ]


def test_looked_up_word_with_no_card(home: Path) -> None:
    old = _old(home / "old")
    _sql(
        old,
        "INSERT INTO book_lookups VALUES ('l2', 'book-1', 'word', 'Lantern', 'lantern',"
        " 'He lit a lantern.', '{}', NULL, '2026-03-10T10:00:00+00:00')",
        "INSERT INTO book_lookups VALUES ('l3', 'book-1', 'sentence', 'A long sentence.', NULL,"
        " NULL, '{}', NULL, '2026-03-10T10:00:00+00:00')",
    )
    assert "Words: 3." in _moved(old)
    assert rows("SELECT label, meaning, sentence, source FROM items WHERE key = 'lantern'") == [
        ("Lantern", None, "He lit a lantern.", "Night Train")
    ]


def test_profile(home: Path) -> None:
    old = _old(home / "old")
    _moved(old)
    assert rows("SELECT name, value FROM settings WHERE name != 'time_zone' ORDER BY name") == [
        ("native_language", "Bulgarian"),
        ("target_level", "B2"),
    ]
    assert rows("SELECT kind, text, message_id FROM facts ORDER BY kind") == [
        ("interest", "cycling", None),
        ("wish", "short lessons", None),
    ]
    profile = old / "config" / "profile.yaml"
    profile.write_text(profile.read_text().replace("bg", "Bulgarian").replace("B2", "intermediate"))
    history = read_old_history(old)
    assert history.profile.native_language == "Bulgarian"
    assert history.profile.target_level is None
    assert any('"intermediate"' in line for line in history.left_out)


def test_live_messages_stay(home: Path) -> None:
    take(NOW, "message", "I has a dog.")
    take(NOW, "message", "It are big.")
    result = _move(_old(home / "old"))
    assert result.exit_code == 0, result.output
    assert rows("SELECT origin, count(*) FROM messages GROUP BY origin ORDER BY origin") == [
        ("live", 2),
        ("moved", 12),
    ]
    assert list(current_folder().backups.glob("memory-v*"))


def test_a_stored_word_and_setting_stay(home: Path) -> None:
    _ready()
    with memory_at(NOW) as memory:
        memory.db.execute(
            "INSERT INTO items (kind, key, label, meaning, added_by, created_day)"
            " VALUES ('word', 'postpone', 'postpone', 'put off', 'learner', '2026-03-02')"
        )
        memory.db.execute(
            "INSERT INTO settings (name, value, updated_at) VALUES ('target_level', 'C1', 'x')"
        )
    result = _move(_old(home / "old"))
    assert result.exit_code == 0, result.output
    assert rows(
        "SELECT meaning, source, added_by, first_due FROM items WHERE key = 'postpone'"
    ) == [("put off", "Night Train", "learner", None)]
    assert rows("SELECT value FROM settings WHERE name = 'target_level'") == [("C1",)]


def test_init_names_the_move(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(init, "RealHostCommands", FakeHostCommands)
    old = _old(home / "old")
    monkeypatch.setenv("LANGUAGE_TUTOR_HOME", str(old))
    before = _files(old)
    args = ["init", "--provider", "claude_code", "--yes"]
    first = CliRunner().invoke(main, args)
    assert first.exit_code == 0, first.output
    assert f"`tutor move {old}`" in first.stdout
    assert _files(old) == before
    assert _move(old).exit_code == 0
    assert "tutor move" not in CliRunner().invoke(main, args).stdout


def test_init_is_quiet_with_no_answer(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = _old(home / "old")
    monkeypatch.setenv("LANGUAGE_TUTOR_HOME", str(old))
    _sql(old, "DELETE FROM answer_events")
    assert find_old_history() is None
    (old / "state" / "history.sqlite3").write_bytes(b"not a database")
    assert find_old_history() is None


def test_counts_that_differ(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def one_less(folder: Path) -> OldHistory:
        history = read_old_history(folder)
        return replace(history, answers=history.answers[:11])

    monkeypatch.setattr(move, "read_old_history", one_less)
    _ready()
    _stopped(
        _old(home / "old"),
        "Stopped: 11 of 12 answers arrived. ~/lingo-loop is not used,"
        " and the old folder is unchanged.",
    )


@pytest.mark.parametrize(
    "statement",
    ["UPDATE migration_records SET version = 9 WHERE version = 6", "DROP TABLE migration_records"],
)
def test_unknown_version(home: Path, statement: str) -> None:
    old = _old(home / "old")
    _sql(old, statement)
    _ready()
    _stopped(old, "unknown version")


@pytest.mark.parametrize("text", [None, "", "interests: [", "interests: cycling"])
def test_profile_that_cannot_be_read(home: Path, text: str | None) -> None:
    old = _old(home / "old")
    profile = old / "config" / "profile.yaml"
    profile.unlink() if text is None else profile.write_text(text)
    _ready()
    _stopped(old, f"the profile {profile} cannot be read")


def test_a_database_that_cannot_be_read(home: Path) -> None:
    old = _old(home / "old")
    (old / "state" / "history.sqlite3").write_bytes(b"not a database")
    _ready()
    _stopped(old, "cannot be read")


def test_two_cards_with_one_word(home: Path) -> None:
    old = _old(home / "old")
    _sql(
        old,
        _card(1, "To  Postpone", "перенести"),
        "UPDATE vocabulary_reviews SET vocabulary_item_id = 'x1' WHERE id = 'review-2'",
    )
    _moved(old)
    assert rows("SELECT meaning FROM items WHERE key = 'postpone'") == [("перенести, відкласти",)]
    assert rows("SELECT count(*) FROM uses WHERE item_id IS NOT NULL") == [(2,)]


def test_words_of_another_language_are_named(home: Path) -> None:
    old = _old(home / "old")
    _sql(old, _card(1, "perro", "dog", "es"))
    assert "Cards of another language that did not move: 1." in _moved(old)
    assert rows("SELECT count(*) FROM items WHERE key = 'perro'") == [(0,)]
