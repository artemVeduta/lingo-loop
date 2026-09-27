"""Cross-process acceptance for assessment attempts with skill and support.

Each CLI call is its own OS process on one isolated ``LANGUAGE_TUTOR_HOME``,
so a stop and restart between save and grade is real, not simulated.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ANSWER_MARKER = "zzqx-synthetic-assessment-answer"

SAVES = [
    ("grammar", "independent"),
    ("grammar", "assisted"),
    ("vocabulary", "independent"),
    ("reading", "assisted"),
    ("writing", "independent"),
]

GRADE_FEEDBACK = {
    "verdict": "partial",
    "severity": "low",
    "confidence": "medium",
    "error_spans": [{"text": "foo", "tag": "articles", "severity": "low", "explanation": "articles"}],
    "explanation": "Close.",
    "next_drill_hint": "Practice.",
}


def _invoke(args: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "language_tutor.cli", *args],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _run(args: list[str], env: dict[str, str]) -> dict[str, object]:
    result = _invoke(args, env)
    assert result.returncode == 0, result.stderr or result.stdout
    return json.loads(result.stdout)


def _save(session_id: str, index: int, skill: str, support: str) -> list[str]:
    payload = {
        "session_id": session_id,
        "skill": skill,
        "prompt_ref": f"day1/{skill}/{index:02d}",
        "learner_answer": f"{ANSWER_MARKER}-{index}",
        "idempotency_key": f"day1-{skill}-{index:02d}",
        "support": support,
    }
    return ["attempt", "save", "--json", json.dumps(payload)]


def test_assessment_attempts_survive_restart_and_report_per_skill_support(tmp_path: Path) -> None:
    env = dict(os.environ)
    env["LANGUAGE_TUTOR_HOME"] = str(tmp_path)
    _run(
        [
            "setup",
            "write",
            "--json",
            json.dumps(
                {"profile": {"native_language": "uk", "target_language": "en", "level_target": "B1"}}
            ),
        ],
        env,
    )
    session_id = str(_run(["session-start", "--json", '{"host":"claude"}'], env)["session_id"])

    saved_ids = [
        str(_run(_save(session_id, index, skill, support), env)["id"])
        for index, (skill, support) in enumerate(SAVES)
    ]

    pending = _run(["attempt", "pending", "--json", json.dumps({"session_id": session_id})], env)
    assert [(a["id"], a["skill"], a["support"]) for a in pending["attempts"]] == [
        (attempt_id, skill, support) for attempt_id, (skill, support) in zip(saved_ids, SAVES, strict=True)
    ]

    for attempt_id in saved_ids:
        grade = ["attempt", "grade", "--json", json.dumps(
            {"attempt_id": attempt_id, "response_status": "completed", "candidate_feedback": GRADE_FEEDBACK}
        )]
        assert _run(grade, env)["duplicate"] is False
        retry = _run(grade, env)
        assert retry["duplicate"] is True
        assert retry["persisted_mistakes"] == 0

    assert _run(["attempt", "pending", "--json"], env)["attempts"] == []

    progress = _run(["progress", "--json"], env)
    evidence = {row["skill"]: row for row in progress["skill_evidence"]}
    assert evidence == {
        "grammar": {"skill": "grammar", "independent": 1, "assisted": 1, "not_recorded": 0, "graded": 2, "pending": 0},
        "vocabulary": {"skill": "vocabulary", "independent": 1, "assisted": 0, "not_recorded": 0, "graded": 1, "pending": 0},
        "reading": {"skill": "reading", "independent": 0, "assisted": 1, "not_recorded": 0, "graded": 1, "pending": 0},
        "writing": {"skill": "writing", "independent": 1, "assisted": 0, "not_recorded": 0, "graded": 1, "pending": 0},
    }
    assert ANSWER_MARKER not in json.dumps(progress)

    rejected = _invoke(_save(session_id, 99, "vocab", "independent"), env)
    assert rejected.returncode != 0
    error = json.loads(rejected.stdout)["error"]
    assert error["code"] == "vocab_attempt_unsupported"
    assert "vocab answer" in error["repair_hint"]
    assert "`vocabulary`" in error["repair_hint"]
