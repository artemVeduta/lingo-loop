from __future__ import annotations

import json

from tests.conftest import invoke_json


def test_doctor_reports_no_mutation(runner) -> None:  # type: ignore[no-untyped-def]
    report = invoke_json(runner, ["doctor", "--json"])
    assert report["learner_data_changed"] is False
    assert report["status"] == "ok"
    names = {check["name"] for check in report["checks"]}  # type: ignore[index]
    assert "runtime_payload:migrations/001_initial.sql" in names
    assert "runtime_payload:skills/tutor-vocab/SKILL.md" in names


def test_doctor_accepts_empty_payload(runner) -> None:  # type: ignore[no-untyped-def]
    full = invoke_json(runner, ["doctor", "--json"])
    empty = invoke_json(runner, ["doctor", "--json", "{}"])
    assert empty == full
    assert len(empty["checks"]) > 1  # type: ignore[arg-type]


def test_doctor_only_failures_lists_no_ok_checks(runner) -> None:  # type: ignore[no-untyped-def]
    report = invoke_json(runner, ["doctor", "--json", '{"only_failures": true}'])
    assert report["checks"] == []
    assert report["status"] == "ok"
    assert report["learner_data_changed"] is False


def test_doctor_rejects_unknown_payload_field(runner) -> None:  # type: ignore[no-untyped-def]
    from language_tutor.cli import main

    result = runner.invoke(main, ["doctor", "--json", '{"only_failure": true}'])
    assert result.exit_code != 0
    assert json.loads(result.output)["error"]["code"] == "invalid_doctor"
