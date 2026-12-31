import json
import re
from pathlib import Path

import pytest

from evals.case_file import Case, Checks, History, LoadedCase
from evals.claude_code import ClaudeRun, ToolCall
from evals.judge import Answer
from evals.saved_reply import redact, save_reply
from evals.settings import EVALS

PRIVATE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|/(?:home|Users)/")


def test_reply_file_has_no_private_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HOME", "/home/invented")
    monkeypatch.setenv("LOGNAME", "invented")
    folder = tmp_path / "work"
    text = f"someone@example.com /home/invented/notes invented {folder}/bin"
    case = Case(
        name="park",
        situation="s",
        history=History(),
        message=text,
        checks=Checks(),
        questions=["q"],
    )
    run = ClaudeRun(text, [ToolCall("Read", text)], [], 0.1, [], "", None, None, "")
    path = save_reply(
        LoadedCase(case, "case", False),
        "old",
        run,
        [text],
        [Answer(number=1, passed=True, quote=text)],
        folder=folder,
        text_hash="text",
        case_hash="case",
        evals=tmp_path,
    )
    assert path == tmp_path / "replies" / "old" / "park.json"
    clean = "<email> <home>/notes <user> <folder>/bin"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved == {
        "case": "park",
        "message": clean,
        "reply": clean,
        "tool_calls": ["Read"],
        "failed_checks": [clean],
        "judge": [{"number": 1, "passed": True, "quote": clean}],
        "text_hash": "text",
        "case_hash": "case",
    }


def test_login_name_is_replaced_only_as_a_word(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOGNAME", "art")
    assert redact("art starts an article", tmp_path) == "<user> starts an article"


def test_login_name_is_replaced_in_any_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LOGNAME", "invented")
    assert redact("Hello Invented and INVENTED", tmp_path) == "Hello <user> and <user>"


def test_pattern_finds_private_data():
    for text in ("write to someone@example.com", "/home/invented/x", "/Users/invented/x"):
        assert PRIVATE.search(text)
    assert not PRIVATE.search("<email> <home>/notes")


def test_stored_files_have_no_private_data():
    files = [
        *EVALS.glob("replies/**/*"),
        *EVALS.glob("unseen/replies/**/*"),
        *EVALS.glob("labelled/**/*"),
        *EVALS.glob("ledger.jsonl"),
    ]
    # Only the names go into the failure, because the text can be private.
    named = [
        str(path.relative_to(EVALS))
        for path in files
        if path.is_file() and PRIVATE.search(path.read_text(encoding="utf-8", errors="replace"))
    ]
    assert named == []
