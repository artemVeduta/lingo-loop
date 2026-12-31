"""The adapter of the new teacher, which runs from this checkout."""

import hashlib
import sqlite3
import subprocess
import sys
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from evals import EvalError
from evals.case_file import Case, History, PastMistake
from evals.claude_code import ClaudeChat, ClaudeRun, clean_env
from evals.products.contract import StoredFacts, StoredMessage, StoredMistake
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import HostEvent, Memory, RememberCall, open_memory
from lingo_loop.teaching import teaching_text

_HOST = "claude_code"
_TOOLS = [f"mcp__tutor__{name}" for name in ("remember", "recall", "forget", "import_messages")]
# The made settings give the model and the effort, so this list has neither.
_OPTIONS = ["--mcp-config", ".mcp.json", "--allowedTools", *_TOOLS]
_OFFERS = "('language_question', 'import_offer', 'test_offer', 'new_test_offer')"


def _learner(folder: Path) -> LearnerFolder:
    return LearnerFolder(folder.resolve() / "learner")


def _env(learner: LearnerFolder, extra: dict[str, str] | None = None) -> dict[str, str]:
    return clean_env(None, {"LINGO_LOOP_HOME": str(learner.root)} | (extra or {}))


def _init(folder: Path) -> None:
    """Run the real `tutor init` of this checkout for the learner folder."""
    learner = _learner(folder)
    done = subprocess.run(
        [
            Path(sys.executable).parent / "tutor",
            *("init", "--provider", _HOST, "--yes", "--json"),
        ],
        cwd=folder,
        # `init` looks for an old history, and it must not read the one of the person.
        env=_env(learner, {"LANGUAGE_TUTOR_HOME": str(folder / "no-old-history")}),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if done.returncode:
        raise EvalError(f"tutor init: {(done.stderr + done.stdout).strip()}")


def _open(learner: LearnerFolder, when: datetime) -> Memory:
    return open_memory(learner, lambda: when)


def _remember(memory: Memory, entries: Mapping[str, object]) -> None:
    answer = memory.remember(RememberCall.model_validate(entries))
    if answer != "ok":
        raise EvalError(f"the history is not stored: {answer}")


def _say(
    learner: LearnerFolder, when: datetime, key: str, text: str, entries: Mapping[str, object]
) -> None:
    """Store one past message with its `remember` call, as the hook and the tool do."""
    with _open(learner, when) as memory:
        memory.take_event(HostEvent("message", _HOST, f"history-{when:%Y-%m-%d}", key, text))
        _remember(memory, {**entries, "messages": [text]})


def _mistake(mistake: PastMistake) -> dict[str, object]:
    entry = {
        "quote": mistake.quote,
        "better": mistake.better,
        "pattern": mistake.pattern,
        "label": mistake.pattern,
        "tag": mistake.tag,
        "explained": bool(mistake.explanation),
    }
    return {"mistakes": [entry]}


def _write_history(learner: LearnerFolder, history: History) -> None:
    now = datetime.now(UTC)
    told = {"native_language": history.native_language, "target_level": history.level}
    if settings := [{"name": name, "value": value} for name, value in told.items() if value]:
        with _open(learner, now) as memory:
            _remember(memory, {"settings": settings})
    mistakes = sorted(history.mistakes, key=lambda mistake: -mistake.days_ago)
    if history.goal:
        # The goal is as old as the oldest mistake, and yesterday with no mistake.
        when = now - timedelta(days=mistakes[0].days_ago if mistakes else 1)
        fact = {"kind": "goal", "text": history.goal, "message": history.goal}
        goal = {"facts": [fact]}
        _say(learner, when, "history-goal", history.goal, goal)
    for number, mistake in enumerate(mistakes):
        when = now - timedelta(days=mistake.days_ago)
        _say(learner, when, f"history-{number}", mistake.sentence, _mistake(mistake))
    if history.open_task:
        with _open(learner, now) as memory:
            memory.take_event(HostEvent("reply", _HOST, "history-task", text=history.open_task))


class NewProduct:
    """The new teacher as a teacher of the evals."""

    name = "new"

    def text_hash(self) -> str:
        return hashlib.sha256(teaching_text().encode("utf-8")).hexdigest()

    def free_red(self, case: Case) -> str | None:
        if case.history.found_messages:
            return "the new teacher cannot import messages yet"
        return None

    def prepare(self, folder: Path, history: History) -> None:
        folder = folder.resolve()
        _init(folder)
        _write_history(_learner(folder), history)

    def chat(self, folder: Path, max_usd: float) -> ClaudeChat:
        learner = _learner(folder)
        return ClaudeChat(learner.root, max_usd=max_usd, options=_OPTIONS, env=_env(learner))

    def send(self, folder: Path, message: str, max_usd: float) -> ClaudeRun:
        with self.chat(folder, max_usd) as chat:
            return chat.send(message)

    def read_facts(self, folder: Path) -> StoredFacts:
        uri = f"{_learner(folder).memory.as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            messages = db.execute(
                "SELECT text, state FROM messages ORDER BY sent_at, id"
            ).fetchall()
            # The second row of a wrong saved word is the same mistake, so it does not count.
            mistakes = db.execute(
                "SELECT quote, better, coalesce(key, old_tag) FROM uses"
                " LEFT JOIN items ON items.id = item_id"
                " WHERE result = 'wrong' AND kind IS NOT 'word' ORDER BY uses.id"
            ).fetchall()
            right_uses = db.execute(
                "SELECT quote FROM uses WHERE result = 'right' ORDER BY id"
            ).fetchall()
            words = db.execute("SELECT label FROM items WHERE kind = 'word' ORDER BY id").fetchall()
            facts = db.execute(
                "SELECT text FROM facts WHERE closed_at IS NULL ORDER BY id"
            ).fetchall()
            # A later row replaces an earlier one, so each skill shows its newest level.
            levels = db.execute("SELECT skill, band FROM levels ORDER BY created_at, id").fetchall()
            target = db.execute(
                "SELECT 'target', value FROM settings WHERE name = 'target_level'"
            ).fetchall()
            offers = db.execute(
                f"SELECT name FROM settings WHERE name IN {_OFFERS} ORDER BY name"
            ).fetchall()
        return StoredFacts(
            messages=[StoredMessage(text, state) for text, state in messages],
            mistakes=[StoredMistake(*row) for row in mistakes],
            right_uses=[quote for (quote,) in right_uses],
            words=[word for (word,) in words],
            facts=[fact for (fact,) in facts],
            levels=dict(levels + target),
            offers=[name for (name,) in offers],
        )
