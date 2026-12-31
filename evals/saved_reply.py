"""The reply files of the evals, with no private data."""

import getpass
import json
import re
from pathlib import Path

from evals.case_file import LoadedCase
from evals.claude_code import ClaudeRun
from evals.flow_file import Event, Turn
from evals.judge import Answer
from evals.settings import EVALS

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def redact(text: str, folder: Path) -> str:
    """Replace the learner folder, email addresses, the home path and the login name."""
    # The longer resolved path goes first, and the folder goes before the home that can hold it.
    for path in (str(folder.resolve()), str(folder)):
        text = text.replace(path, "<folder>")
    text = _EMAIL.sub("<email>", text)
    home = str(Path.home())
    if home != "/":
        text = text.replace(home, "<home>")
    login = rf"(?<!\w){re.escape(getpass.getuser())}(?!\w)"
    return re.sub(login, "<user>", text, flags=re.IGNORECASE)


def _write(
    path: Path,
    content: dict[str, object],
    failed: list[str],
    answers: list[Answer],
    *,
    folder: Path,
    text_hash: str,
    case_hash: str,
) -> Path:
    """Write the content with what the checks and the judge said about it."""
    saved = content | {
        "failed_checks": [redact(sentence, folder) for sentence in failed],
        "judge": [
            answer.model_dump() | {"quote": redact(answer.quote, folder)} for answer in answers
        ],
        "text_hash": text_hash,
        "case_hash": case_hash,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _exchange(message: str, run: ClaudeRun, folder: Path) -> dict[str, object]:
    return {
        "message": redact(message, folder),
        "reply": redact(run.text, folder),
        "tool_calls": [call.name for call in run.tool_calls],
    }


def save_reply(
    loaded: LoadedCase,
    product: str,
    run: ClaudeRun,
    failed: list[str],
    answers: list[Answer],
    *,
    folder: Path,
    text_hash: str,
    case_hash: str,
    evals: Path = EVALS,
) -> Path:
    """Write the reply of one case."""
    return _write(
        loaded.home(evals) / "replies" / product / f"{loaded.case.name}.json",
        {"case": loaded.case.name} | _exchange(loaded.case.message, run, folder),
        failed,
        answers,
        folder=folder,
        text_hash=text_hash,
        case_hash=case_hash,
    )


def save_flow(
    name: str,
    product: str,
    turns: list[Turn | Event],
    failed: list[str],
    answers: list[Answer],
    *,
    folder: Path,
    text_hash: str,
    case_hash: str,
    evals: Path = EVALS,
) -> Path:
    """Write each turn and event of one flow."""
    saved = [
        _exchange(turn.message, turn.run, folder) if isinstance(turn, Turn) else {"event": turn}
        for turn in turns
    ]
    return _write(
        evals / "replies" / product / f"{name}.json",
        {"flow": name, "turns": saved},
        failed,
        answers,
        folder=folder,
        text_hash=text_hash,
        case_hash=case_hash,
    )
