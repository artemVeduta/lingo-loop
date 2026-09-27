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
            ErrorSpan(text="foo", tag=ErrorTag.ARTICLES, severity=Severity.LOW, explanation="articles"),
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
            support="independent",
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
            support="independent",
        )
        conn.commit()
        second = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
            support="independent",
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
            support="independent",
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
            support="independent",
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
            support="independent",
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


def _graded_reading_answer(repo: TutorRepository, *, idempotency_key: str) -> str:
    feedback = _feedback()
    event, _ = repo.record_text_modality_answer(
        skill="reading",
        session_id="s2",
        prompt_ref="reading_xyz",
        learner_answer="a graded reading answer",
        outcome="partial",
        feedback=feedback,
        safe_spans=[],
        idempotency_key=idempotency_key,
    )
    return event.id


def test_save_pending_answer_ignores_keys_of_other_answer_paths(tmp_path) -> None:  # type: ignore[no-untyped-def]
    """A key used by a graded reading answer must not hijack a pending save."""
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        _graded_reading_answer(repo, idempotency_key="shared-key")
        conn.commit()

        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="shared-key",
            support="independent",
        )
        conn.commit()

        assert attempt.duplicate is False
        assert attempt.learner_answer == "my essay"
        assert attempt.skill == "writing"
        assert attempt.idempotency_key == "shared-key"
        count = conn.execute("SELECT COUNT(*) AS c FROM answer_events").fetchone()
        assert int(count["c"]) == 2
    finally:
        conn.close()


def test_save_pending_answer_rejects_reused_key_with_different_payload(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
            support="independent",
        )
        conn.commit()
        with pytest.raises(TutorError) as exc:
            repo.save_pending_answer(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="a different essay",
                idempotency_key="key-1",
                support="independent",
            )
        assert exc.value.code == "idempotency_key_reused"
        assert exc.value.repair_hint
    finally:
        conn.close()


def test_save_pending_answer_rejects_key_of_already_graded_attempt(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
            support="independent",
        )
        feedback = _feedback()
        repo.attach_feedback(
            attempt_id=attempt.id,
            outcome="partial",
            feedback=feedback,
            safe_spans=[],
        )
        conn.commit()
        with pytest.raises(TutorError) as exc:
            repo.save_pending_answer(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            )
        assert exc.value.code == "idempotency_key_reused"
    finally:
        conn.close()


def test_attach_feedback_rejects_id_of_answer_from_another_path(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        event_id = _graded_reading_answer(repo, idempotency_key="other-key")
        conn.commit()
        feedback = _feedback()
        with pytest.raises(TutorError) as exc:
            repo.attach_feedback(
                attempt_id=event_id,
                outcome="partial",
                feedback=feedback,
                safe_spans=[],
            )
        assert exc.value.code == "not_a_pending_attempt"
        assert exc.value.repair_hint
    finally:
        conn.close()


def test_discard_pending_answer_deletes_the_row(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
            support="independent",
        )
        conn.commit()

        discarded = repo.discard_pending_answer(attempt_id=attempt.id)
        conn.commit()

        assert discarded.attempt_id == attempt.id
        count = conn.execute("SELECT COUNT(*) AS c FROM answer_events").fetchone()
        assert int(count["c"]) == 0
    finally:
        conn.close()


def test_discard_pending_answer_refuses_unknown_and_graded_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        with pytest.raises(TutorError) as unknown:
            repo.discard_pending_answer(attempt_id="ans_missing")
        assert unknown.value.code == "attempt_not_found"

        event_id = _graded_reading_answer(repo, idempotency_key="other-key")
        conn.commit()
        with pytest.raises(TutorError) as graded:
            repo.discard_pending_answer(attempt_id=event_id)
        assert graded.value.code == "not_a_pending_attempt"
        count = conn.execute("SELECT COUNT(*) AS c FROM answer_events").fetchone()
        assert int(count["c"]) == 1
    finally:
        conn.close()


def test_pending_attempts_are_not_counted_as_completed_practice(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        repo.record_writing_answer("s1", "writing_graded", "graded essay", _feedback())
        repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="ungraded essay",
            idempotency_key="key-1",
            support="independent",
        )
        conn.commit()

        totals = repo.progress_answer_totals(["s1"])[0]
        assert totals.answers == 1
        assert totals.writing_answers == 1
        assert len(repo.answer_dates()) == 1
    finally:
        conn.close()


def test_discard_pending_answer_refuses_an_already_graded_attempt(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = repo.save_pending_answer(
            session_id="s1",
            skill="writing",
            prompt_ref="writing_abc",
            learner_answer="my essay",
            idempotency_key="key-1",
            support="independent",
        )
        feedback = _feedback()
        repo.attach_feedback(
            attempt_id=attempt.id,
            outcome="partial",
            feedback=feedback,
            safe_spans=[],
        )
        conn.commit()

        with pytest.raises(TutorError) as exc:
            repo.discard_pending_answer(attempt_id=attempt.id)
        assert exc.value.code == "attempt_already_graded"
        count = conn.execute("SELECT COUNT(*) AS c FROM answer_events").fetchone()
        assert int(count["c"]) == 1
    finally:
        conn.close()


def test_save_pending_answer_rejects_reused_key_with_different_support(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        repo.save_pending_answer(
            session_id="s1",
            skill="grammar",
            prompt_ref="day1/grammar/01",
            learner_answer="an answer",
            idempotency_key="key-1",
            support="independent",
        )
        conn.commit()
        with pytest.raises(TutorError) as exc:
            repo.save_pending_answer(
                session_id="s1",
                skill="grammar",
                prompt_ref="day1/grammar/01",
                learner_answer="an answer",
                idempotency_key="key-1",
                support="assisted",
            )
        assert exc.value.code == "idempotency_key_reused"
    finally:
        conn.close()
