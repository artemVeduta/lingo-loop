import json
import re
from pathlib import Path

import pytest

from evals import EvalError
from evals.case_file import Case, Checks, History, LoadedCase
from evals.claude_code import ClaudeRun, ToolCall
from evals.judge import Answer
from evals.saved_reply import final_file, read_reply, redact, save_reply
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


def test_a_saved_reply_is_read_again(tmp_path: Path):
    case = Case(
        name="park", situation="s", history=History(), message="m", checks=Checks(), questions=["q"]
    )
    run = ClaudeRun("r", [], [], 0.1, [], "", None, None, "")
    file = final_file("park", 2)
    assert read_reply(tmp_path, file) is None
    path = save_reply(
        LoadedCase(case, "case", False),
        "new",
        run,
        [],
        [Answer(number=1, passed=True, quote="r")],
        folder=tmp_path / "work",
        text_hash="text",
        case_hash="case",
        evals=tmp_path,
        file=file,
    )
    assert path == tmp_path / "replies" / "final" / "park-2.json"
    reply = read_reply(tmp_path, file)
    assert reply and (reply.message, reply.reply, reply.failed_checks) == ("m", "r", [])
    assert (reply.text_hash, reply.case_hash, reply.judge[0].passed) == ("text", "case", True)


def test_a_stop_during_the_write_keeps_the_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    old = tmp_path / "replies" / "new" / "park.json"
    old.parent.mkdir(parents=True)
    old.write_text("old", encoding="utf-8")
    write = Path.write_text

    def stops(self: Path, text: str, encoding: str) -> int:
        write(self, text[:5], encoding=encoding)
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "write_text", stops)
    case = Case(
        name="park", situation="s", history=History(), message="m", checks=Checks(), questions=["q"]
    )
    with pytest.raises(KeyboardInterrupt):
        save_reply(
            LoadedCase(case, "case", False),
            "new",
            ClaudeRun("r", [], [], 0.1, [], "", None, None, ""),
            [],
            [],
            folder=tmp_path / "work",
            text_hash="text",
            case_hash="case",
            evals=tmp_path,
        )
    assert old.read_text(encoding="utf-8") == "old"


def test_a_broken_reply_file_shows_no_text(tmp_path: Path):
    (tmp_path / "replies").mkdir()
    (tmp_path / "replies" / "park.json").write_text('{"reply": "Secret', encoding="utf-8")
    with pytest.raises(EvalError) as caught:
        read_reply(tmp_path, "park")
    assert str(caught.value) == "park.json: not a valid reply file"
    assert caught.value.__suppress_context__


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
