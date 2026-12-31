"""The adapter of the new teacher, which runs from this checkout."""

import hashlib
import json
import sqlite3
import subprocess
import sys
from collections.abc import Mapping
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from evals import EvalError
from evals.case_file import Case, FoundMessage, History, PastMistake
from evals.claude_code import ClaudeChat, ClaudeRun, clean_env
from evals.products.contract import StoredFacts, StoredMessage, StoredMistake
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import HostEvent, Memory, RememberCall, open_memory
from lingo_loop.teaching import fixed_copy, teaching_text

_HOST = "claude_code"
_TOOLS = [f"mcp__tutor__{name}" for name in ("remember", "recall", "forget", "import_messages")]
# The made settings give the model and the effort, so this list has neither.
_OPTIONS = ["--mcp-config", ".mcp.json", "--allowedTools", *_TOOLS]
_OFFERS = "('language_question', 'import_offer', 'test_offer', 'new_test_offer')"
# The folder of each message source inside a case folder, so that no case reads a real history.
_ROOTS = {"CLAUDE_CONFIG_DIR": "claude-config", "CODEX_HOME": "codex-home", "XDG_DATA_HOME": "xdg"}


def _learner(folder: Path) -> LearnerFolder:
    return LearnerFolder(folder.resolve() / "learner")


def _env(learner: LearnerFolder, extra: dict[str, str] | None = None) -> dict[str, str]:
    return clean_env(None, {"LINGO_LOOP_HOME": str(learner.root)} | (extra or {}))


def _roots(folder: Path) -> dict[str, str]:
    return {name: str(folder / root) for name, root in _ROOTS.items()}


def _write_found(folder: Path, found: list[FoundMessage]) -> None:
    """Write the found messages as the terminal history of Claude Code."""
    now = datetime.now(UTC)
    records = [
        {
            "display": message.text,
            "timestamp": int((now - timedelta(days=message.days_ago)).timestamp() * 1000),
            # A source drops the messages of a temporary folder, so this is not the case folder.
            "project": "/invented/work",
        }
        for message in found
    ]
    path = Path(_roots(folder)["CLAUDE_CONFIG_DIR"]) / "history.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("".join(f"{json.dumps(record)}\n" for record in records), encoding="utf-8")


def _isolate(folder: Path) -> None:
    """Change the made files, so that the run has the invented sources and no global rules."""
    learner = _learner(folder)
    settings = learner.root / ".claude" / "settings.json"
    made = json.loads(settings.read_bytes())
    # `claude` keeps the real configuration folder for its sign-in, so its rules stay excluded.
    invented, real = _roots(folder)["CLAUDE_CONFIG_DIR"], str(Path.home() / ".claude")
    made["claudeMdExcludes"] = [path.replace(invented, real) for path in made["claudeMdExcludes"]]
    settings.write_text(json.dumps(made), encoding="utf-8")
    server = learner.root / ".mcp.json"
    made = json.loads(server.read_bytes())
    made["mcpServers"]["tutor"]["env"] = _roots(folder)
    server.write_text(json.dumps(made), encoding="utf-8")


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
        env=_env(
            learner, {"LANGUAGE_TUTOR_HOME": str(folder / "no-old-history"), **_roots(folder)}
        ),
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


def _offer_import(learner: LearnerFolder, count: int) -> None:
    """Store the end of a first task, and the offer of the import as the reply to it."""
    now = datetime.now(UTC)
    when = now - timedelta(minutes=1)
    done = "These are my three sentences about my weekend."
    _say(learner, when, "history-offer", done, {"offers_made": ["import"]})
    offer = fixed_copy(
        "import_offer",
        counts=f"Claude Code, {count}",
        # A copy of `IMPORT_MESSAGES`, which this adapter must not import.
        limit="300",
        provider="Anthropic, the company behind the AI in this chat",
    )
    with _open(learner, now) as memory:
        memory.take_event(HostEvent("reply", _HOST, f"history-{when:%Y-%m-%d}", text=offer))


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
    if history.found_messages:
        _offer_import(learner, len(history.found_messages))


class NewProduct:
    """The new teacher as a teacher of the evals."""

    name = "new"

    def text_hash(self) -> str:
        return hashlib.sha256(teaching_text().encode("utf-8")).hexdigest()

    def free_red(self, case: Case) -> str | None:
        return None

    def prepare(self, folder: Path, history: History) -> None:
        folder = folder.resolve()
        if history.found_messages:
            _write_found(folder, history.found_messages)
        _init(folder)
        _isolate(folder)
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
