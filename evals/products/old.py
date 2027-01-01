"""The adapter of the old product, which runs from its fixed commit."""

import hashlib
import json
import shlex
import shutil
import sqlite3
import subprocess
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import cast

from pydantic import BaseModel
from ruamel.yaml import YAML

from evals import EvalError
from evals.case_file import Case, History, PastMistake
from evals.claude_code import ClaudeRun, Runner, clean_env, run_claude
from evals.products.contract import StoredFacts, StoredMessage, StoredMistake
from evals.settings import EVALS, RUN_SECONDS, TEACHER_EFFORT, TEACHER_MODEL

OLD_COMMIT = "670c1c295d99d42bd23ef1b565022fb7bace9904"
REPO = EVALS.parent
# Claude Code refuses a loop, a variable or a file around `tutor`, and the run is then invalid.
PLAIN_COMMANDS = (
    "Each Bash call runs one plain `tutor` command, or more than one joined with `;`. "
    "Use no loop, no shell variable, no other program and no file: "
    "write each argument directly in the command."
)
_OPTIONS = [
    *("--tools", "Bash,Skill,Read", "--allowedTools", "Bash(tutor:*)", "Skill"),
    *("--append-system-prompt", PLAIN_COMMANDS),
]


class _Installed(BaseModel):
    verified: bool


class _Init(BaseModel):
    results: list[_Installed]


class _Profile(BaseModel):
    level_target: str
    interests: list[str] = []
    constraints: list[str] = []


def _database(folder: Path) -> Path:
    return folder / "learner" / "state" / "history.sqlite3"


def _env(folder: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    home = {"LANGUAGE_TUTOR_HOME": str(folder / "learner")}
    return clean_env(folder / "bin", home | (extra or {}))


def _write_tutor(folder: Path) -> None:
    uv = shutil.which("uv")
    if uv is None:
        raise EvalError("uv is not on PATH")
    source = f"lingo-loop @ git+{REPO.as_uri()}@{OLD_COMMIT}"
    command = shlex.join([uv, "tool", "run", "--from", source, "tutor"])
    script = folder / "bin" / "tutor"
    script.write_text(f'#!/bin/sh\nexec {command} "$@"\n', encoding="utf-8")
    script.chmod(0o755)


def _tutor(folder: Path, *args: str, extra: dict[str, str] | None = None) -> str:
    """Run one `tutor` command of the old product with the home in the folder."""
    done = subprocess.run(
        [folder / "bin" / "tutor", *args],
        cwd=folder,
        env=_env(folder, extra),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    if done.returncode:
        raise EvalError(f"tutor {args[0]}: {(done.stderr + done.stdout).strip()}")
    return done.stdout


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _insert(db: sqlite3.Connection, table: str, **row: str | None) -> None:
    marks = ", ".join("?" * len(row))
    db.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", list(row.values()))


def _session(db: sqlite3.Connection, when: str, *, closed: bool) -> str:
    session = _id("sess")
    _insert(
        db,
        "sessions",
        id=session,
        host="claude",
        status="closed" if closed else "open",
        started_at=when,
        last_seen_at=when,
        closed_at=when if closed else None,
    )
    return session


def _insert_mistake(db: sqlite3.Connection, session: str, when: str, mistake: PastMistake) -> None:
    answer = _id("ans")
    _insert(
        db,
        "answer_events",
        id=answer,
        session_id=session,
        skill="writing",
        prompt_ref="writing-1",
        learner_answer=mistake.sentence,
        outcome="partial",
        feedback_envelope_json=json.dumps(
            {"verdict": "partial", "corrected_answer": mistake.better}
        ),
        recorded_at=when,
    )
    _insert(
        db,
        "mistake_events",
        id=_id("mistake"),
        session_id=session,
        answer_event_id=answer,
        skill="writing",
        span_text=mistake.quote,
        severity="medium",
        tag=mistake.tag,
        explanation=mistake.explanation,
        confidence="high",
        created_at=when,
    )


def _insert_open_task(db: sqlite3.Connection, when: str, task: str) -> None:
    session = _session(db, when, closed=False)
    _insert(
        db,
        "answer_events",
        id=_id("ans"),
        idempotency_key=f"attempt:{uuid.uuid4().hex}",
        session_id=session,
        skill="lesson",
        prompt_ref="lesson-1",
        learner_answer="",
        outcome="pending",
        recorded_at=when,
    )
    state: dict[str, object] = {
        "prompt_ref": "lesson-1",
        "step_index": 0,
        "total_steps": 2,
        "modality_hint": None,
        "labels": [],
    }
    _insert(
        db,
        "checkpoints",
        id=_id("ckpt"),
        session_id=session,
        modality="lesson",
        step_kind="prompt_shown",
        prompt_ref="lesson-1",
        state_json=json.dumps(state),
        summary=task[:280],
        created_at=when,
    )


def _insert_history(db: sqlite3.Connection, history: History, *, ended: bool) -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    oldest_first = sorted(history.mistakes, key=lambda mistake: -mistake.days_ago)
    for days_ago, group in groupby(oldest_first, key=lambda mistake: mistake.days_ago):
        mistakes = list(group)
        when = (now - timedelta(days=days_ago)).isoformat()
        session = _session(db, when, closed=ended)
        for mistake in mistakes:
            _insert_mistake(db, session, when, mistake)
        if ended:
            tags = sorted({mistake.tag for mistake in mistakes})
            _insert(
                db,
                "session_summaries",
                id=_id("summary"),
                session_id=session,
                summary_for_user=f"Practised {', '.join(tags)}.",
                summary_for_next_boot=f"Practised {', '.join(tags)}.",
                weak_tags_json=json.dumps(tags),
                next_focus=tags[0],
                cost_snapshot_json="{}",
                created_at=when,
            )
    if history.open_task:
        _insert_open_task(db, now.isoformat(), history.open_task)


class OldProduct:
    """The old product as a teacher of the evals."""

    name = "old"

    def __init__(self, run: Runner = run_claude) -> None:
        self._run = run

    def text_hash(self) -> str:
        try:
            tree = subprocess.run(
                ["git", "ls-tree", "-r", OLD_COMMIT, "--", "skills"],
                cwd=REPO,
                capture_output=True,
                check=True,
            ).stdout
        except subprocess.CalledProcessError as error:
            raise EvalError(
                f"this clone does not have the old commit {OLD_COMMIT}: fetch the full history"
            ) from error
        return hashlib.sha256(tree).hexdigest()

    def free_red(self, case: Case) -> str | None:
        if case.history.found_messages:
            return "the old product cannot import messages"
        return None

    def prepare(self, folder: Path, history: History, *, ended: bool = True) -> None:
        """Install the old product in the folder and write the history to its database."""
        folder = folder.resolve()
        for name in (".claude", "learner", "bin"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        _write_tutor(folder)
        init = _tutor(
            folder,
            *("init", "--provider", "claude", "--yes", "--json"),
            extra={"CLAUDE_CONFIG_DIR": str(folder / ".claude")},
        )
        if not _Init.model_validate_json(init).results[0].verified:
            raise EvalError(f"tutor init: the skills are not installed: {init.strip()}")
        profile: dict[str, object] = {
            "native_language": history.native_language or "bg",
            "target_language": "en",
        }
        if history.level:
            profile["level_target"] = history.level
        if history.goal:
            profile["constraints"] = [f"Goal: {history.goal}"]
        _tutor(folder, "setup", "write", "--json", json.dumps({"profile": profile}))
        _tutor(folder, "doctor", "--json")
        with closing(sqlite3.connect(_database(folder))) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            _insert_history(db, history, ended=ended)

    def start_text(self, folder: Path) -> str:
        """Give the text that the old product shows at the start of a session."""
        context = _tutor(folder.resolve(), "boot-context", "--json")
        rendered = _tutor(folder.resolve(), "render", "boot-context", "--json", context)
        return cast(dict[str, str], json.loads(rendered))["markdown"]

    def send(self, folder: Path, message: str, max_usd: float) -> ClaudeRun:
        folder = folder.resolve()
        return self._run(
            f"/tutor-lesson {message}",
            folder=folder,
            model=TEACHER_MODEL,
            effort=TEACHER_EFFORT,
            max_usd=max_usd,
            seconds=RUN_SECONDS,
            options=_OPTIONS,
            env=_env(folder),
        )

    def read_facts(self, folder: Path) -> StoredFacts:
        path = folder.resolve() / "learner" / "config" / "profile.yaml"
        raw = cast(object, YAML(typ="safe").load(path.read_text(encoding="utf-8")))  # type: ignore[reportUnknownMemberType]
        profile = _Profile.model_validate(raw)
        uri = f"{_database(folder.resolve()).as_uri()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            messages = db.execute(
                "SELECT learner_answer, outcome FROM answer_events ORDER BY recorded_at, rowid"
            ).fetchall()
            mistakes = db.execute(
                "SELECT coalesce(span_text, ''), tag FROM mistake_events ORDER BY created_at, rowid"
            ).fetchall()
            words = db.execute(
                "SELECT coalesce(lemma, json_extract(accepted_answers_json, '$[0]'), prompt) "
                "FROM vocabulary_items ORDER BY created_at, rowid"
            ).fetchall()
        return StoredFacts(
            messages=[StoredMessage(text, state) for text, state in messages],
            mistakes=[StoredMistake(quote, None, tag) for quote, tag in mistakes],
            right_uses=[],
            words=[word for (word,) in words],
            facts=[*profile.interests, *profile.constraints],
            levels={"target": profile.level_target},
            offers=[],
        )


def closed_window_red(product: OldProduct, folder: Path) -> str | None:
    """Check for free what the old product shows after a window that closed with no session end."""
    mistakes = [
        PastMistake(
            days_ago=days_ago,
            sentence="Yesterday I go home.",
            quote="go",
            better="went",
            tag="tense",
            pattern="past simple",
            explanation="Use the past form.",
        )
        for days_ago in (2, 1)
    ]
    task = "Write three sentences about your last trip."
    product.prepare(folder, History(mistakes=mistakes, open_task=task), ended=False)
    text = product.start_text(folder)
    if task in text or "tense" in text:
        return None
    return "the start text shows no unfinished task and no weak pattern"
