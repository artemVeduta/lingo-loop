from __future__ import annotations

import pytest
from pydantic import ValidationError

from language_tutor.attempts import discard_attempt, grade_attempt, list_pending, save_attempt
from language_tutor.dal.repositories import TutorRepository
from language_tutor.dal.sqlite_store import connect
from language_tutor.errors import TutorError
from language_tutor.schemas import (
    Confidence,
    DiscardAttemptInput,
    ErrorSpan,
    ErrorTag,
    FeedbackEnvelope,
    GradeAttemptInput,
    PendingAttemptsInput,
    SaveAttemptInput,
    Severity,
    Verdict,
)


def _feedback(verdict: Verdict = Verdict.PARTIAL) -> FeedbackEnvelope:
    return FeedbackEnvelope(
        verdict=verdict,
        severity=Severity.LOW,
        confidence=Confidence.MEDIUM,
        error_spans=[
            ErrorSpan(text="foo", tag=ErrorTag.ARTICLES, severity=Severity.LOW, explanation="articles"),
        ],
        explanation="Close.",
        next_drill_hint="Practice.",
    )


def test_save_attempt_rejects_blank_learner_answer(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        with pytest.raises(TutorError) as exc:
            save_attempt(
                repo,
                SaveAttemptInput(
                    session_id="s1",
                    skill="writing",
                    prompt_ref="writing_abc",
                    learner_answer="   ",
                    idempotency_key="key-1",
                    support="independent",
                ),
            )
        assert exc.value.code
        assert exc.value.repair_hint
    finally:
        conn.close()


def test_save_attempt_rejects_vocab_skill(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        with pytest.raises(TutorError) as exc:
            save_attempt(
                repo,
                SaveAttemptInput(
                    session_id="s1",
                    skill="vocab",
                    prompt_ref="vocab_abc",
                    learner_answer="answer",
                    idempotency_key="key-1",
                    support="independent",
                ),
            )
        assert exc.value.code == "vocab_attempt_unsupported"
        assert "vocab answer" in exc.value.repair_hint
        assert "`vocabulary`" in exc.value.repair_hint
    finally:
        conn.close()


def test_save_attempt_rejects_unknown_skill(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        with pytest.raises(TutorError) as exc:
            save_attempt(
                repo,
                SaveAttemptInput(
                    session_id="s1",
                    skill="drawing",
                    prompt_ref="drawing_abc",
                    learner_answer="answer",
                    idempotency_key="key-1",
                    support="independent",
                ),
            )
        assert exc.value.code == "unsupported_attempt_skill"
        assert exc.value.repair_hint
    finally:
        conn.close()


def test_save_attempt_delegates_to_repo(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()
        assert attempt.session_id == "s1"
        assert attempt.learner_answer == "my essay"
    finally:
        conn.close()


def test_list_pending_returns_saved_attempts(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()

        result = list_pending(repo, PendingAttemptsInput(session_id="s1"))
        assert [a.prompt_ref for a in result.attempts] == ["writing_abc"]
    finally:
        conn.close()


def test_grade_attempt_completed_outcome_is_verdict(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()

        result = grade_attempt(
            repo,
            GradeAttemptInput(
                attempt_id=attempt.id,
                response_status="completed",
                candidate_feedback=_feedback(Verdict.PARTIAL),
            ),
        )
        conn.commit()
        assert result.outcome == "partial"
    finally:
        conn.close()


def test_grade_attempt_non_completed_outcome_is_response_status(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()

        result = grade_attempt(
            repo,
            GradeAttemptInput(
                attempt_id=attempt.id,
                response_status="abandoned",
                candidate_feedback=_feedback(Verdict.PARTIAL),
            ),
        )
        conn.commit()
        assert result.outcome == "abandoned"
        assert result.persisted_mistakes == 0
    finally:
        conn.close()


def test_grade_attempt_sanitizes_feedback_before_persisting(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()

        unsanitized = FeedbackEnvelope(
            verdict=Verdict.PARTIAL,
            severity=Severity.LOW,
            confidence=Confidence.LOW,
            error_spans=[
                ErrorSpan(text="foo", tag=ErrorTag.ARTICLES, severity=Severity.HIGH, explanation="x"),
            ],
            explanation="Close.",
            next_drill_hint="",
        )

        result = grade_attempt(
            repo,
            GradeAttemptInput(
                attempt_id=attempt.id,
                response_status="completed",
                candidate_feedback=unsanitized,
            ),
        )
        conn.commit()

        # sanitize_feedback downgrades HIGH severity to MEDIUM under low confidence
        # and fills a blank next_drill_hint.
        assert result.feedback.error_spans[0].severity == Severity.MEDIUM
        assert result.feedback.next_drill_hint
    finally:
        conn.close()


def test_grade_attempt_rejects_refused_response(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()

        with pytest.raises(TutorError) as exc:
            grade_attempt(
                repo,
                GradeAttemptInput(
                    attempt_id=attempt.id,
                    response_status="refused",
                    candidate_feedback=_feedback(),
                ),
            )
        assert exc.value.code == "refused_attempt_not_gradable"
        assert "attempt discard" in exc.value.repair_hint

        row = conn.execute(
            "SELECT outcome FROM answer_events WHERE id = ?", (attempt.id,)
        ).fetchone()
        assert row["outcome"] == "pending"
    finally:
        conn.close()


def test_discard_attempt_removes_the_saved_answer(tmp_path) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="writing",
                prompt_ref="writing_abc",
                learner_answer="my essay",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()

        discarded = discard_attempt(repo, DiscardAttemptInput(attempt_id=attempt.id))
        conn.commit()

        assert discarded.attempt_id == attempt.id
        assert list_pending(repo, PendingAttemptsInput(session_id="s1")).attempts == []
    finally:
        conn.close()


@pytest.mark.parametrize("skill", ["grammar", "vocabulary"])
def test_assessment_skill_is_saved_listed_and_graded_under_its_own_skill(  # type: ignore[no-untyped-def]
    tmp_path, skill: str
) -> None:
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill=skill,
                prompt_ref=f"day1/{skill}/01",
                learner_answer="an answer",
                idempotency_key="key-1",
                support="independent",
            ),
        )
        conn.commit()
        pending = list_pending(repo, PendingAttemptsInput(session_id="s1")).attempts
        assert [(a.id, a.skill) for a in pending] == [(attempt.id, skill)]

        result = grade_attempt(
            repo,
            GradeAttemptInput(
                attempt_id=attempt.id,
                response_status="completed",
                candidate_feedback=_feedback(),
            ),
        )
        conn.commit()
        assert result.attempt.skill == skill
        mistake_skills = [
            row["skill"]
            for row in conn.execute(
                "SELECT skill FROM mistake_events WHERE answer_event_id = ?", (attempt.id,)
            )
        ]
        assert mistake_skills == [skill]
    finally:
        conn.close()


@pytest.mark.parametrize("support", ["independent", "assisted"])
def test_save_attempt_stores_support(tmp_path, support: str) -> None:  # type: ignore[no-untyped-def]
    conn = connect(tmp_path / "db.sqlite3")
    try:
        repo = TutorRepository(conn)
        attempt = save_attempt(
            repo,
            SaveAttemptInput(
                session_id="s1",
                skill="grammar",
                prompt_ref="day1/grammar/01",
                learner_answer="an answer",
                idempotency_key="key-1",
                support=support,  # type: ignore[arg-type]
            ),
        )
        conn.commit()
        assert attempt.support == support
        [listed] = list_pending(repo, PendingAttemptsInput(session_id="s1")).attempts
        assert listed.support == support
    finally:
        conn.close()


def test_save_attempt_input_requires_a_known_support_value() -> None:
    payload = {
        "session_id": "s1",
        "skill": "grammar",
        "prompt_ref": "day1/grammar/01",
        "learner_answer": "an answer",
        "idempotency_key": "key-1",
    }
    with pytest.raises(ValidationError):
        SaveAttemptInput.model_validate(payload)
    with pytest.raises(ValidationError):
        SaveAttemptInput.model_validate({**payload, "support": "partial"})
