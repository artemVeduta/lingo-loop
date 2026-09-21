from __future__ import annotations

import pytest

from language_tutor.dal.repositories import TutorRepository
from language_tutor.dal.sqlite_store import connect
from language_tutor.errors import TutorError
from language_tutor.schemas import (
    Confidence,
    ErrorSpan,
    ErrorTag,
    FeedbackEnvelope,
    Severity,
    Verdict,
)


def _feedback() -> FeedbackEnvelope:
    return FeedbackEnvelope(
        verdict=Verdict.PARTIAL,
        severity=Severity.LOW,
        confidence=Confidence.MEDIUM,
        error_spans=[
            ErrorSpan(text="foo", tag=ErrorTag.CASE, severity=Severity.LOW, explanation="case"),
        ],
        explanation="Close.",
        next_drill_hint="Practice.",
    )


def test_save_pending_answer_stores_pending_row_without_feedback(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
        )
        conn.commit()
        assert attempt.duplicate is False
        row = conn.execute("SELECT outcome, feedback_envelope_json FROM answer_events WHERE id = ?", (attempt.id,)).fetchone()
        assert row["outcome"] == "pending"
        assert row["feedback_envelope_json"] is None
    finally:
        conn.close()


def test_save_pending_answer_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        first = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
        )
        conn.commit()
        second = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
        )
        conn.commit()
        assert first.id == second.id
        assert second.duplicate is True
        count = conn.execute("SELECT COUNT(*) AS c FROM answer_events").fetchone()
        assert int(count["c"]) == 1
    finally:
        conn.close()


def test_pending_attempts_lists_then_empties_after_attach(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
        )
        conn.commit()

        pending = repo.pending_attempts(session_id="s1")
        assert [p.id for p in pending] == [attempt.id]
        assert pending[0].learner_answer == "my essay"

        feedback = _feedback()
        repo.attach_feedback(
            attempt_id=attempt.id,
            outcome="partial",
            feedback=feedback,
            safe_spans=feedback.error_spans,
        )
        conn.commit()

        assert repo.pending_attempts(session_id="s1") == []
    finally:
        conn.close()


def test_attach_feedback_updates_same_row(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
        )
        conn.commit()

        feedback = _feedback()
        result = repo.attach_feedback(
            attempt_id=attempt.id,
            outcome="partial",
            feedback=feedback,
            safe_spans=feedback.error_spans,
        )
        conn.commit()

        assert result.attempt.id == attempt.id
        assert result.outcome == "partial"
        assert result.persisted_mistakes == 1
        assert result.duplicate is False

        row_count = conn.execute("SELECT COUNT(*) AS c FROM answer_events").fetchone()
        assert int(row_count["c"]) == 1

        row = conn.execute("SELECT outcome FROM answer_events WHERE id = ?", (attempt.id,)).fetchone()
        assert row["outcome"] == "partial"
    finally:
        conn.close()


def test_attach_feedback_twice_is_idempotent(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
        )
        conn.commit()

        feedback = _feedback()
        first = repo.attach_feedback(
            attempt_id=attempt.id,
            outcome="partial",
            feedback=feedback,
            safe_spans=feedback.error_spans,
        )
        conn.commit()
        second = repo.attach_feedback(
            attempt_id=attempt.id,
            outcome="partial",
            feedback=feedback,
            safe_spans=feedback.error_spans,
        )
        conn.commit()

        assert first.duplicate is False
        assert second.duplicate is True
        assert second.attempt.id == attempt.id
        assert second.feedback == feedback

        mistake_count = conn.execute("SELECT COUNT(*) AS c FROM mistake_events").fetchone()
        assert int(mistake_count["c"]) == 1
    finally:
        conn.close()


def test_attach_feedback_unknown_id_raises(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        feedback = _feedback()
        with pytest.raises(TutorError):
            repo.attach_feedback(
                attempt_id="ans_missing",
                outcome="partial",
                feedback=feedback,
                safe_spans=feedback.error_spans,
            )
    finally:
        conn.close()
