"""Cross-process acceptance for save-before-grade.

Drives the packaged CLI as separate OS processes, each with the same
isolated ``LANGUAGE_TUTOR_HOME``, so persistence across a stopped/restarted
process is exercised for real (not simulated in-process). No SQLite or YAML
is touched directly from this test.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SYNTHETIC_ANSWER = "zzqx-synthetic-writing-answer-save-before-grade-9f3c"


def _run(args: list[str], env: dict[str, str]) -> dict[str, object]:
    result = subprocess.run(
        [sys.executable, "-m", "language_tutor.cli", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stderr == ""
    return json.loads(result.stdout)


def test_save_before_grade_survives_process_restart_and_never_duplicates(
    tmp_path: Path,
) -> None:
    env = dict(os.environ)
    env["LANGUAGE_TUTOR_HOME"] = str(tmp_path)

    # 1. Isolated home + learner profile, each its own process.
    _run(
        [
            "setup",
            "write",
            "--json",
            json.dumps(
                {"profile": {"native_language": "en", "target_language": "uk", "level_target": "A2"}}
            ),
        ],
        env,
    )
    session = _run(["session-start", "--json", '{"host":"claude"}'], env)
    session_id = str(session["session_id"])

    # 2. `attempt save` a synthetic writing answer.
    saved = _run(
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_save_before_grade",
                    "learner_answer": SYNTHETIC_ANSWER,
                    "idempotency_key": "save-before-grade-key-1",
                    "support": "independent",
                }
            ),
        ],
        env,
    )
    attempt_id = str(saved["id"])
    assert saved["learner_answer"] == SYNTHETIC_ANSWER
    assert saved["duplicate"] is False

    # 3. That process has already exited; every following step is its own process.

    # 4. Recover the same attempt id and answer text from a fresh process.
    pending_after_save = _run(
        ["attempt", "pending", "--json", json.dumps({"session_id": session_id})], env
    )
    assert len(pending_after_save["attempts"]) == 1
    recovered = pending_after_save["attempts"][0]
    assert recovered["id"] == attempt_id
    assert recovered["learner_answer"] == SYNTHETIC_ANSWER

    # 5. Grade once; a second identical grade is a no-op duplicate.
    grade_payload = {
        "attempt_id": attempt_id,
        "response_status": "completed",
        "candidate_feedback": {
            "verdict": "partial",
            "severity": "low",
            "confidence": "medium",
            "error_spans": [
                {"text": "foo", "tag": "articles", "severity": "low", "explanation": "articles"}
            ],
            "explanation": "Close.",
            "next_drill_hint": "Practice.",
        },
    }
    first_grade = _run(["attempt", "grade", "--json", json.dumps(grade_payload)], env)
    assert first_grade["attempt"]["id"] == attempt_id
    assert first_grade["duplicate"] is False
    assert first_grade["persisted_mistakes"] == 1

    second_grade = _run(["attempt", "grade", "--json", json.dumps(grade_payload)], env)
    assert second_grade["duplicate"] is True
    assert second_grade["persisted_mistakes"] == 0
    assert second_grade["outcome"] == first_grade["outcome"]

    # 6. Now pending is empty.
    pending_after_grade = _run(
        ["attempt", "pending", "--json", json.dumps({"session_id": session_id})], env
    )
    assert pending_after_grade["attempts"] == []

    # 7. A saved-but-never-graded attempt is not completed practice.
    _run(
        [
            "attempt",
            "save",
            "--json",
            json.dumps(
                {
                    "session_id": session_id,
                    "skill": "writing",
                    "prompt_ref": "writing_save_before_grade_2",
                    "learner_answer": SYNTHETIC_ANSWER,
                    "idempotency_key": "save-before-grade-key-2",
                    "support": "independent",
                }
            ),
        ],
        env,
    )

    # 8. Close the session so it enters the progress recap window, then check
    # the report counts exactly one answer and never leaks the answer text.
    _run(
        [
            "session-close",
            "--json",
            json.dumps({"session_id": session_id, "analysis": {}, "costs": []}),
        ],
        env,
    )
    progress = _run(["progress", "--json"], env)
    assert progress["report_window"]["actual_session_count"] == 1
    assert progress["recent_recap"]["practice_totals"]["answers"] == 1
    assert progress["recent_recap"]["practice_totals"]["writing_answers"] == 1
    serialized = json.dumps(progress)
    assert SYNTHETIC_ANSWER not in serialized


def test_progress_totals_count_every_attempt_skill_regardless_of_prompt_ref(
    tmp_path: Path,
) -> None:
    env = dict(os.environ)
    env["LANGUAGE_TUTOR_HOME"] = str(tmp_path)
    _run(
        [
            "setup",
            "write",
            "--json",
            json.dumps(
                {"profile": {"native_language": "en", "target_language": "uk", "level_target": "A2"}}
            ),
        ],
        env,
    )
    session_id = str(_run(["session-start", "--json", '{"host":"claude"}'], env)["session_id"])

    for skill in ("grammar", "vocabulary", "reading", "writing"):
        saved = _run(
            [
                "attempt",
                "save",
                "--json",
                json.dumps(
                    {
                        "session_id": session_id,
                        "skill": skill,
                        "prompt_ref": f"day1/{skill}/01",
                        "learner_answer": f"synthetic {skill} answer",
                        "idempotency_key": f"totals-{skill}",
                        "support": "independent",
                    }
                ),
            ],
            env,
        )
        _run(
            [
                "attempt",
                "grade",
                "--json",
                json.dumps(
                    {
                        "attempt_id": saved["id"],
                        "response_status": "completed",
                        "candidate_feedback": {
                            "verdict": "correct",
                            "severity": "none",
                            "confidence": "high",
                            "explanation": "Good.",
                            "next_drill_hint": "Continue.",
                        },
                    }
                ),
            ],
            env,
        )

    _run(
        [
            "session-close",
            "--json",
            json.dumps({"session_id": session_id, "analysis": {}, "costs": []}),
        ],
        env,
    )
    totals = _run(["progress", "--json"], env)["recent_recap"]["practice_totals"]
    assert totals["answers"] == 4
    assert totals["grammar_answers"] == 1
    assert totals["vocabulary_answers"] == 1
    assert totals["reading_answers"] == 1
    assert totals["writing_answers"] == 1
