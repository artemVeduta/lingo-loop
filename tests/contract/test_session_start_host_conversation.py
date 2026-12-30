"""session-start records the host conversation id; session-lookup finds sessions by it."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from click.testing import CliRunner

from language_tutor.adapters.registry import host_conversation_id_from_env
from language_tutor.cli import main
from language_tutor.schemas import HostId
from tests.conftest import invoke_json


def _host_conversation_id(tutor_home: Path, session_id: object) -> object:
    conn = sqlite3.connect(tutor_home / "state" / "history.sqlite3")
    try:
        row = conn.execute(
            "SELECT host_conversation_id FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    finally:
        conn.close()
    return row[0]


@pytest.mark.parametrize(
    ("payload", "env_id", "expected"),
    [
        ('{"host":"claude"}', "cc-123", "cc-123"),
        ('{"host":"claude","host_conversation_id":"explicit"}', "cc-123", "explicit"),
        ('{"host":"codex"}', "cc-123", None),
        ('{"host":"claude"}', None, None),
        ('{"host":"claude","host_conversation_id":""}', "cc-123", "cc-123"),
        ('{"host":"claude","host_conversation_id":"  "}', None, None),
        ('{"host":"claude","host_conversation_id":" cc-7 "}', None, "cc-7"),
    ],
)
def test_session_start_records_host_conversation_id(
    runner: CliRunner,
    tutor_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    payload: str,
    env_id: str | None,
    expected: str | None,
) -> None:
    if env_id is not None:
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", env_id)
    boot = invoke_json(runner, ["session-start", "--json", payload])
    assert _host_conversation_id(tutor_home, boot["session_id"]) == expected


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_env_value_gives_none(value: str) -> None:
    assert host_conversation_id_from_env(HostId.CLAUDE, {"CLAUDE_CODE_SESSION_ID": value}) is None


def test_session_lookup_lists_only_sessions_of_one_conversation(
    runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = invoke_json(
        runner, ["session-start", "--json", '{"host":"claude","host_conversation_id":"cc-999"}']
    )
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "cc-123")
    first = invoke_json(runner, ["session-start", "--json", '{"host":"claude"}'])
    second = invoke_json(runner, ["session-start", "--json", '{"host":"claude"}'])
    invoke_json(
        runner, ["session-start", "--json", '{"host":"codex","host_conversation_id":"cc-123"}']
    )

    from_env = invoke_json(runner, ["session-lookup", "--json", '{"host":"claude"}'])
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    explicit = invoke_json(
        runner, ["session-lookup", "--json", '{"host":"claude","host_conversation_id":"cc-123"}']
    )

    ids = [s["id"] for s in from_env["sessions"]]  # type: ignore[union-attr]
    assert set(ids) == {first["session_id"], second["session_id"]}
    assert other["session_id"] not in ids
    assert explicit == from_env


def test_session_lookup_without_conversation_id_fails(runner: CliRunner) -> None:
    result = runner.invoke(main, ["session-lookup", "--json", '{"host":"codex"}'])
    assert result.exit_code != 0
    assert "invalid_session_lookup" in result.output
