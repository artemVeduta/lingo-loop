"""The reply files of the evals, with no private data."""

import getpass
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel

from evals import EvalError
from evals.case_file import LoadedCase
from evals.claude_code import ClaudeRun
from evals.flow_file import Turn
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


class SavedReply(BaseModel):
    """The parts of a reply file that a result is computed from."""

    # The file of a flow has no message and no reply of its own.
    message: str = ""
    reply: str = ""
    failed_checks: list[str]
    judge: list[Answer]
    text_hash: str
    case_hash: str


def final_file(name: str, number: int | None = None) -> str:
    """Name the reply file of one run of the final check, where a flow has no number."""
    return f"final/{name}" if number is None else f"final/{name}-{number}"


def _path(home: Path, file: str) -> Path:
    return home / "replies" / f"{file}.json"


def read_reply(home: Path, file: str) -> SavedReply | None:
    """Read one reply file, if it is there."""
    path = _path(home, file)
    if not path.is_file():
        return None
    try:
        return SavedReply.model_validate_json(path.read_bytes())
    except ValueError:
        # The error quotes the file, and the text of an unseen case is never printed.
        raise EvalError(f"{path.name}: not a valid reply file") from None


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
    """Write the content with the checks and the judge in one step, so no file is ever half."""
    saved = content | {
        "failed_checks": [redact(sentence, folder) for sentence in failed],
        "judge": [
            answer.model_dump() | {"quote": redact(answer.quote, folder)} for answer in answers
        ],
        "text_hash": text_hash,
        "case_hash": case_hash,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_suffix(".new")
    new.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(new, path)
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
    file: str | None = None,
) -> Path:
    """Write the reply of one case."""
    return _write(
        _path(loaded.home(evals), file or f"{product}/{loaded.case.name}"),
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
    turns: list[Turn | str],
    failed: list[str],
    answers: list[Answer],
    *,
    folder: Path,
    text_hash: str,
    case_hash: str,
    evals: Path = EVALS,
    file: str | None = None,
) -> Path:
    """Write each turn and event of one flow."""
    saved = [
        _exchange(turn.message, turn.run, folder) if isinstance(turn, Turn) else {"event": turn}
        for turn in turns
    ]
    return _write(
        _path(evals, file or f"{product}/{name}"),
        {"flow": name, "turns": saved},
        failed,
        answers,
        folder=folder,
        text_hash=text_hash,
        case_hash=case_hash,
    )
