from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from language_tutor.dal.migrations import apply_migrations
from language_tutor.dal.repositories import TutorRepository
from language_tutor.dal.sqlite_store import connect

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def _legacy_db(tmp_path: Path) -> Path:
    """Build a database at migration 005 that holds answers saved before `support` existed."""
    legacy_root = tmp_path / "legacy_migrations"
    legacy_root.mkdir()
    for path in sorted(MIGRATIONS.glob("00[1-5]_*.sql")):
        shutil.copy(path, legacy_root / path.name)
    db_path = tmp_path / "legacy.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        apply_migrations(conn, legacy_root)
        conn.executemany(
            """
            INSERT INTO answer_events(
              id, idempotency_key, session_id, skill, prompt_ref, learner_answer,
              outcome, feedback_envelope_json, recorded_at
            ) VALUES (?, ?, 's1', ?, ?, 'old answer', ?, NULL, '2026-09-01T00:00:00+00:00')
            """,
            [
                ("ans_pending", "attempt:old-key", "writing", "writing_old", "pending"),
                ("ans_one_step", "k1", "vocab", "vocab_1", "correct"),
            ],
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def test_006_keeps_support_null_for_rows_saved_before_the_migration(tmp_path: Path) -> None:
    migrated = connect(_legacy_db(tmp_path))
    try:
        supports = {
            row["id"]: row["support"]
            for row in migrated.execute("SELECT id, support FROM answer_events")
        }
        assert supports == {"ans_pending": None, "ans_one_step": None}
        [attempt] = TutorRepository(migrated).pending_attempts("s1")
        assert attempt.id == "ans_pending"
        assert attempt.support is None
    finally:
        migrated.close()


def test_006_rejects_an_unknown_support_value(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite3")
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO answer_events(
                  id, session_id, skill, prompt_ref, learner_answer, outcome, recorded_at, support
                ) VALUES ('a1', 's1', 'grammar', 'p', 'x', 'pending', '2026-09-01', 'partial')
                """
            )
    finally:
        conn.close()
