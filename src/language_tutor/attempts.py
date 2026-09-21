"""Core semantics for saving a learner answer before grading and attaching
feedback to it afterward, without ever losing or duplicating the answer.
"""

from __future__ import annotations

from language_tutor.dal.repositories import TutorRepository
from language_tutor.errors import TutorError
from language_tutor.feedback import render_feedback, sanitize_feedback
from language_tutor.schemas import (
    AttachFeedbackOutcome,
    GradeAttemptInput,
    PendingAttempt,
    PendingAttemptList,
    PendingAttemptsInput,
    SaveAttemptInput,
)
from language_tutor.text_modalities import (
    ensure_feedback_budget,
    feedback_outcome,
    safe_mistake_spans,
)


def save_attempt(repo: TutorRepository, request: SaveAttemptInput) -> PendingAttempt:
    """Persist a learner answer before it is graded.

    Rejects vocab, which is graded in one step and has no pending state.
    """
    if request.skill == "vocab":
        raise TutorError(
            "vocab_attempt_unsupported",
            "Vocabulary answers are graded in one step.",
            "Use `vocab answer` for vocabulary cards.",
        )
    if not request.learner_answer.strip():
        raise TutorError(
            "blank_learner_answer",
            "Learner answer is blank.",
            "Provide non-empty learner_answer text.",
        )
    return repo.save_pending_answer(
        session_id=request.session_id,
        skill=request.skill,
        prompt_ref=request.prompt_ref,
        learner_answer=request.learner_answer,
        idempotency_key=request.idempotency_key,
    )


def list_pending(repo: TutorRepository, request: PendingAttemptsInput) -> PendingAttemptList:
    return PendingAttemptList(attempts=repo.pending_attempts(request.session_id))


def grade_attempt(repo: TutorRepository, request: GradeAttemptInput) -> AttachFeedbackOutcome:
    feedback = sanitize_feedback(request.candidate_feedback)
    ensure_feedback_budget(render_feedback(feedback))
    spans = safe_mistake_spans(feedback, request.response_status)
    outcome = feedback_outcome(feedback, request.response_status)
    return repo.attach_feedback(
        attempt_id=request.attempt_id,
        outcome=outcome,
        feedback=feedback,
        safe_spans=spans,
    )
