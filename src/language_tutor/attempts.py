"""Core semantics for saving a learner answer before grading and attaching
feedback to it afterward, without ever losing or duplicating the answer.
"""

from __future__ import annotations

from typing import get_args

from language_tutor.dal.repositories import TutorRepository
from language_tutor.errors import TutorError
from language_tutor.feedback import render_feedback, sanitize_feedback
from language_tutor.schemas import (
    AttachFeedbackOutcome,
    DiscardAttemptInput,
    DiscardedAttempt,
    GradeAttemptBatchInput,
    GradeAttemptBatchResult,
    GradeAttemptInput,
    PendingAttempt,
    PendingAttemptList,
    PendingAttemptsInput,
    PendingSkill,
    SaveAttemptInput,
)
from language_tutor.text_modalities import (
    ensure_feedback_budget,
    feedback_outcome,
    safe_mistake_spans,
)

_PENDING_SKILLS: tuple[str, ...] = get_args(PendingSkill)


def _narrow_pending_skill(skill: str) -> PendingSkill:
    """Reject values ``PendingSkill`` cannot represent, with a learner-facing remedy.

    ``SaveAttemptInput.skill`` is typed ``str`` at the CLI boundary so this
    guard is reachable from the real CLI path, not only from a test that
    bypasses validation with ``model_construct``.
    """
    if skill == "vocab":
        raise TutorError(
            "vocab_attempt_unsupported",
            "Vocabulary card answers are graded in one step.",
            "Use `vocab answer` for vocabulary cards. "
            "Use `vocabulary` for a judge-graded vocabulary item.",
        )
    if skill not in _PENDING_SKILLS:
        raise TutorError(
            "unsupported_attempt_skill",
            f"Unsupported skill: {skill!r}.",
            f"Use one of: {', '.join(_PENDING_SKILLS)}.",
        )
    return skill  # type: ignore[return-value]


def save_attempt(repo: TutorRepository, request: SaveAttemptInput) -> PendingAttempt:
    """Persist a learner answer before it is graded.

    Rejects vocab cards, which are graded in one step and have no pending
    state, and any other value outside ``PendingSkill``.
    """
    skill = _narrow_pending_skill(request.skill)
    if not request.learner_answer.strip():
        raise TutorError(
            "blank_learner_answer",
            "Learner answer is blank.",
            "Provide non-empty learner_answer text.",
        )
    return repo.save_pending_answer(
        session_id=request.session_id,
        skill=skill,
        prompt_ref=request.prompt_ref,
        learner_answer=request.learner_answer,
        idempotency_key=request.idempotency_key,
        support=request.support,
    )


def list_pending(repo: TutorRepository, request: PendingAttemptsInput) -> PendingAttemptList:
    return PendingAttemptList(attempts=repo.pending_attempts(request.session_id))


def discard_attempt(repo: TutorRepository, request: DiscardAttemptInput) -> DiscardedAttempt:
    """Delete a saved answer the learner refused to have graded.

    A refused response is never stored with feedback, so the saved text must
    leave the database instead of staying there forever.
    """
    return repo.discard_pending_answer(attempt_id=request.attempt_id)


def grade_attempt(repo: TutorRepository, request: GradeAttemptInput) -> AttachFeedbackOutcome:
    if request.response_status == "refused":
        raise TutorError(
            "refused_attempt_not_gradable",
            "A refused response is never stored with feedback.",
            "Use `attempt discard` to delete the saved answer.",
        )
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


def grade_attempt_batch(
    repo: TutorRepository, request: GradeAttemptBatchInput
) -> GradeAttemptBatchResult:
    """Grade each item in order through ``grade_attempt``; each grade commits itself.

    Stops at the first failing item. Earlier items stay graded, and a retry of the
    same payload returns them as duplicates once the failing item is fixed.
    """
    results: list[AttachFeedbackOutcome] = []
    for position, item in enumerate(request.grades):
        try:
            results.append(grade_attempt(repo, item))
        except TutorError as exc:
            graded = f"{position} earlier item(s) already graded; " if position else ""
            remedy = (
                f"{graded}fix attempt_id {item.attempt_id}, then re-send the batch "
                "(graded items return duplicate: true)."
            )
            raise TutorError(
                exc.code,
                f"Grading stopped at attempt_id {item.attempt_id}: {exc.message}",
                f"{exc.repair_hint} {remedy}"
                if exc.repair_hint
                else remedy[0].upper() + remedy[1:],
            ) from exc
    return GradeAttemptBatchResult(results=results)
