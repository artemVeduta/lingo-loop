from __future__ import annotations

import json

from language_tutor.cli import main
from tests.conftest import invoke_json


def _open_session(runner) -> str:  # type: ignore[no-untyped-def]
    result = invoke_json(runner, ["session-start", "--json", '{"host":"claude"}'])
    return str(result["session_id"])


def test_attempt_save_emits_pending_attempt(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    result = invoke_json(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_abc",
                    "learner_answer": "my essay",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )
    assert result["session_id"] == session_id
    assert result["learner_answer"] == "my essay"
    assert result["duplicate"] is False


def test_attempt_save_rejects_vocab_skill(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    result = main_invoke_error(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "vocab",
                    "prompt_ref": "vocab_abc",
                    "learner_answer": "answer",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )
    assert result["error"]["code"] == "vocab_attempt_unsupported"
    assert "vocab answer" in result["error"]["repair_hint"]


def test_attempt_save_rejects_unknown_skill(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    result = main_invoke_error(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "drawing",
                    "prompt_ref": "drawing_abc",
                    "learner_answer": "answer",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )
    assert result["error"]["code"] == "unsupported_attempt_skill"
    assert result["error"]["repair_hint"]


def test_attempt_save_invalid_payload_exits_nonzero_with_remedy(runner) -> None:  # type: ignore[no-untyped-def]
    result = main_invoke_error(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps({"session_id": "s1"}),
        ],
    )
    assert result["error"]["code"]
    assert result["error"]["repair_hint"]


def test_attempt_pending_defaults_to_empty_payload(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    invoke_json(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_abc",
                    "learner_answer": "my essay",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )

    all_sessions = invoke_json(runner, ["attempt", "pending", "--json"])
    assert len(all_sessions["attempts"]) == 1

    scoped = invoke_json(
        runner,
        ["attempt", "pending", "--json", json.dumps({"session_id": session_id})],
    )
    assert len(scoped["attempts"]) == 1

    other = invoke_json(
        runner,
        ["attempt", "pending", "--json", json.dumps({"session_id": "nope"})],
    )
    assert other["attempts"] == []


def test_attempt_grade_emits_attach_feedback_outcome(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    saved = invoke_json(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_abc",
                    "learner_answer": "my essay",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )

    feedback = {
        "verdict": "partial",
        "severity": "low",
        "confidence": "medium",
        "error_spans": [
            {"text": "foo", "tag": "articles", "severity": "low", "explanation": "articles"}
        ],
        "explanation": "Close.",
        "next_drill_hint": "Practice.",
    }
    graded = invoke_json(
        runner,
        [
            "attempt",
            "grade",
            "--json",
            json.dumps(
                {
                    "attempt_id": saved["id"],
                    "response_status": "completed",
                    "candidate_feedback": feedback,
                }
            ),
        ],
    )
    assert graded["outcome"] == "partial"
    assert graded["attempt"]["id"] == saved["id"]


def test_attempt_grade_invalid_payload_exits_nonzero_with_remedy(runner) -> None:  # type: ignore[no-untyped-def]
    result = main_invoke_error(runner, ["attempt", "grade", "--json", json.dumps({})])
    assert result["error"]["code"]
    assert result["error"]["repair_hint"]


def test_attempt_discard_removes_a_pending_attempt(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    saved = invoke_json(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_abc",
                    "learner_answer": "my essay",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )

    discarded = invoke_json(
        runner,
        ["attempt", "discard", "--json", json.dumps({"attempt_id": saved["id"]})],
    )
    assert discarded["attempt_id"] == saved["id"]

    pending = invoke_json(
        runner, ["attempt", "pending", "--json", json.dumps({"session_id": session_id})]
    )
    assert pending["attempts"] == []


def test_attempt_discard_invalid_payload_exits_nonzero_with_remedy(runner) -> None:  # type: ignore[no-untyped-def]
    result = main_invoke_error(runner, ["attempt", "discard", "--json", json.dumps({})])
    assert result["error"]["code"]
    assert result["error"]["repair_hint"]


def test_attempt_grade_refuses_refused_response_status(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    saved = invoke_json(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_abc",
                    "learner_answer": "my essay",
                    "idempotency_key": "key-1",
                    "support": "independent",
                }
            ),
        ],
    )
    result = main_invoke_error(
        runner,
        [
            "attempt",
            "grade",
            "--json",
            json.dumps(
                {
                    "attempt_id": saved["id"],
                    "response_status": "refused",
                    "candidate_feedback": {
                        "verdict": "partial",
                        "severity": "low",
                        "confidence": "medium",
                        "error_spans": [],
                        "explanation": "Close.",
                        "next_drill_hint": "Practice.",
                    },
                }
            ),
        ],
    )
    assert result["error"]["code"] == "refused_attempt_not_gradable"
    assert "attempt discard" in result["error"]["repair_hint"]


def main_invoke_error(runner, args: list[str]) -> dict[str, object]:  # type: ignore[no-untyped-def]
    result = runner.invoke(main, args)
    assert result.exit_code != 0, result.output
    return json.loads(result.output)


def test_attempt_save_requires_support(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    result = main_invoke_error(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "grammar",
                    "prompt_ref": "day1/grammar/01",
                    "learner_answer": "answer",
                    "idempotency_key": "key-1",
                }
            ),
        ],
    )
    assert result["error"]["code"] == "invalid_attempt_save"
    assert "support" in result["error"]["repair_hint"]


def test_attempt_save_accepts_assessment_skills_with_support(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    for index, (skill, support) in enumerate(
        [("grammar", "assisted"), ("vocabulary", "independent")]
    ):
        saved = invoke_json(
            runner,
            [
                "attempt",
                "save",
                "--json",
                json.dumps(
                    {
                        "session_id": session_id,
                        "skill": skill,
                        "prompt_ref": f"day1/{skill}/01",
                        "learner_answer": "answer",
                        "idempotency_key": f"key-{index}",
                        "support": support,
                    }
                ),
            ],
        )
        assert (saved["skill"], saved["support"]) == (skill, support)
    pending = invoke_json(runner, ["attempt", "pending", "--json"])
    assert [(a["skill"], a["support"]) for a in pending["attempts"]] == [
        ("grammar", "assisted"),
        ("vocabulary", "independent"),
    ]


def _save(runner, session_id: str, key: str) -> str:  # type: ignore[no-untyped-def]
    saved = invoke_json(
        runner,
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "grammar",
                    "prompt_ref": f"item_{key}",
                    "learner_answer": f"answer {key}",
                    "idempotency_key": key,
                    "support": "independent",
                }
            ),
        ],
    )
    return str(saved["id"])


def _grade_item(attempt_id: str) -> dict[str, object]:
    return {
        "attempt_id": attempt_id,
        "response_status": "completed",
        "candidate_feedback": {
            "verdict": "correct",
            "severity": "low",
            "confidence": "high",
            "error_spans": [],
            "explanation": "Good.",
            "next_drill_hint": "Practice.",
        },
    }


def _batch(*attempt_ids: str) -> str:
    return json.dumps({"grades": [_grade_item(a) for a in attempt_ids]})


def test_attempt_grade_batch_grades_all_and_retry_is_duplicate(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    ids = [_save(runner, session_id, f"k{i}") for i in range(3)]
    result = invoke_json(runner, ["attempt", "grade-batch", "--json", _batch(*ids)])
    results = result["results"]
    assert [r["attempt"]["id"] for r in results] == ids  # type: ignore[index]
    assert all(r["duplicate"] is False for r in results)  # type: ignore[index]
    retry = invoke_json(runner, ["attempt", "grade-batch", "--json", _batch(*ids)])
    assert all(r["duplicate"] is True for r in retry["results"])  # type: ignore[attr-defined,index]
    pending = invoke_json(
        runner, ["attempt", "pending", "--json", json.dumps({"session_id": session_id})]
    )
    assert pending["attempts"] == []


def test_attempt_grade_batch_unknown_id_stops_and_keeps_earlier_graded(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    first, third = _save(runner, session_id, "k0"), _save(runner, session_id, "k2")
    error = main_invoke_error(
        runner, ["attempt", "grade-batch", "--json", _batch(first, "ans_missing", third)]
    )
    assert "ans_missing" in error["error"]["message"]  # type: ignore[index]
    hint = error["error"]["repair_hint"]  # type: ignore[index]
    assert "1 earlier item(s) already graded" in hint
    assert "re-send the batch" in hint
    assert "duplicate: true" in hint
    assert not hint.startswith(" ")
    pending = invoke_json(
        runner, ["attempt", "pending", "--json", json.dumps({"session_id": session_id})]
    )
    assert [a["id"] for a in pending["attempts"]] == [third]  # type: ignore[attr-defined,index]


def test_attempt_grade_batch_first_item_failure_claims_nothing_graded(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    second = _save(runner, session_id, "k1")
    error = main_invoke_error(
        runner, ["attempt", "grade-batch", "--json", _batch("ans_missing", second)]
    )
    hint = error["error"]["repair_hint"]  # type: ignore[index]
    assert "already graded" not in hint
    assert "re-send the batch" in hint
    assert not hint.startswith(" ")


def test_attempt_grade_batch_invalid_payload_grades_nothing(runner) -> None:  # type: ignore[no-untyped-def]
    session_id = _open_session(runner)
    first = _save(runner, session_id, "k0")
    bad = {"grades": [_grade_item(first), {"attempt_id": "x"}]}
    error = main_invoke_error(runner, ["attempt", "grade-batch", "--json", json.dumps(bad)])
    assert error["error"]["code"] == "invalid_attempt_grade_batch"  # type: ignore[index]
    pending = invoke_json(
        runner, ["attempt", "pending", "--json", json.dumps({"session_id": session_id})]
    )
    assert [a["id"] for a in pending["attempts"]] == [first]  # type: ignore[attr-defined,index]


def test_attempt_grade_batch_rejects_empty_grades(runner) -> None:  # type: ignore[no-untyped-def]
    error = main_invoke_error(runner, ["attempt", "grade-batch", "--json", '{"grades": []}'])
    assert error["error"]["code"] == "invalid_attempt_grade_batch"  # type: ignore[index]
