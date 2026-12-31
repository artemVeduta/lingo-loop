"""The adapter of the new teacher, with the real `tutor init` and a fake `claude`."""

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from evals.__main__ import main
from evals.case_file import Case, Checks, FoundMessage, History, PastMistake
from evals.ledger import Ledger
from evals.products.contract import StoredMessage, StoredMistake
from evals.products.new import NewProduct
from evals.settings import EVALS, TEACHER_MODEL
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import (
    Fact,
    HostEvent,
    Level,
    Mistake,
    RememberCall,
    RightUse,
    Word,
    open_memory,
)
from tests.evals import fake_claude
from tests.evals.test_commands import add_line
from tests.evals.test_harness import StubJudge

HISTORY = History(
    native_language="bg",
    level="B1",
    mistakes=[
        PastMistake(
            days_ago=3,
            sentence="Yesterday I go home.",
            quote="go",
            better="went",
            tag="tense",
            pattern="past simple",
            explanation="Use the past form.",
        )
    ],
)


@pytest.fixture(autouse=True)
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("HOME", "CLAUDE_CONFIG_DIR", "LINGO_LOOP_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    fake_claude.install(tmp_path / "fake", monkeypatch)
    return tmp_path / "fake"


def prepared(tmp_path: Path, history: History) -> Path:
    folder = tmp_path / "case"
    folder.mkdir()
    NewProduct().prepare(folder, history)
    return folder


def rows(folder: Path, query: str) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(folder / "learner" / "memory.sqlite3")) as db:
        return db.execute(query).fetchall()


def start_text(folder: Path) -> str:
    with open_memory(LearnerFolder(folder / "learner")) as memory:
        return memory.take_event(HostEvent("start", "claude_code", "now")) or ""


def test_prepare_uses_the_real_init(tmp_path: Path):
    folder = prepared(tmp_path, History())
    assert (folder / "learner" / ".claude" / "agents" / "teacher.md").is_file()
    assert (folder / "learner" / "memory.sqlite3").is_file()
    assert not (tmp_path / "lingo_loop_home").exists()
    assert not (tmp_path / "claude_config_dir").exists()


def test_history_is_in_the_past(tmp_path: Path):
    folder = prepared(tmp_path, HISTORY)
    ((zone,),) = rows(folder, "SELECT value FROM settings WHERE name = 'time_zone'")
    then = datetime.now(UTC) - timedelta(days=3)
    day = then.astimezone(ZoneInfo(str(zone))).date().isoformat()
    assert rows(
        folder, "SELECT day, state, result FROM messages JOIN uses ON message_id = messages.id"
    ) == [(day, "checked", "wrong")]
    assert str(rows(folder, "SELECT sent_at FROM messages")[0][0]).startswith(f"{then:%Y-%m-%d}")
    facts = NewProduct().read_facts(folder)
    assert facts.mistakes == [StoredMistake("go", "went", "past-simple")]
    assert facts.levels == {"target": "B1"}
    assert rows(folder, "SELECT value FROM settings WHERE name = 'native_language'") == [
        ("Bulgarian",)
    ]


def test_history_has_the_explained_sign(tmp_path: Path):
    folder = prepared(tmp_path, HISTORY)
    assert rows(folder, "SELECT explained FROM items WHERE kind = 'pattern'") == [(1,)]
    entry = 'past-simple (past simple), explained: "Yesterday I go home."'
    assert f"BRING BACK\n- {entry}" in start_text(folder)


def test_goal_and_open_task(tmp_path: Path):
    task = "Write three sentences about your last trip."
    folder = prepared(tmp_path, History(goal="I have a job interview soon.", open_task=task))
    assert NewProduct().read_facts(folder).facts == ["I have a job interview soon."]
    assert rows(folder, "SELECT kind FROM facts") == [("goal",)]
    assert rows(folder, "SELECT kind, text FROM teacher_texts") == [("reply", task)]
    assert task in start_text(folder)


def test_a_history_with_no_message_is_a_new_learner(tmp_path: Path):
    folder = prepared(tmp_path, History(level="A2"))
    assert NewProduct().read_facts(folder).messages == []
    assert "New learner." in start_text(folder)


def test_read_facts_after_a_hook_and_a_call(tmp_path: Path):
    folder = prepared(tmp_path, History())
    text = "I has a umbrella and my sister runs."
    with open_memory(LearnerFolder(folder / "learner")) as memory:
        memory.take_event(HostEvent("message", "claude_code", "c", "m", text))
        answer = memory.remember(
            RememberCall(
                messages=[text],
                mistakes=[
                    Mistake(
                        quote="I has",
                        better="I have",
                        pattern="have form",
                        label="have or has",
                        tag="agreement",
                    )
                ],
                right_uses=[RightUse(quote="my sister runs", item="umbrella")],
                words=[Word(word="umbrella")],
                facts=[Fact(kind="interest", text="has a sister", message=text)],
                levels=[Level(skill="writing", band="B1", source="texts")],
                offers_made=["language"],
            )
        )
        assert answer.startswith("ok")
    facts = NewProduct().read_facts(folder)
    assert facts.messages == [StoredMessage(text, "checked")]
    assert facts.mistakes == [StoredMistake("I has", "I have", "have-form")]
    assert facts.words == ["umbrella"]
    assert facts.facts == ["has a sister"]
    assert facts.levels == {"writing": "B1"}
    assert facts.offers == ["language_question"]
    assert facts.right_uses == ["my sister runs"]


def test_send_runs_the_host_in_the_learner_folder(tmp_path: Path, fake: Path):
    folder = prepared(tmp_path, History())
    run = NewProduct().send(folder, "hi", 0.2)
    assert (run.blocks, run.models) == (("text",), [TEACHER_MODEL])
    cwd, *argv = json.loads((fake / "argv.json").read_text(encoding="utf-8"))
    assert cwd == str(folder / "learner")
    assert "--model" not in argv and "--effort" not in argv
    assert argv[argv.index("--mcp-config") + 1] == ".mcp.json"
    assert argv[argv.index("--allowedTools") + 1 :] == [
        f"mcp__tutor__{name}" for name in ("remember", "recall", "forget", "import_messages")
    ]
    assert argv[argv.index("--max-budget-usd") + 1] == "0.2"


def test_import_has_a_free_red_result():
    case = Case(
        name="import",
        situation="s",
        history=History(found_messages=[FoundMessage(days_ago=1, text="I has a cat.")]),
        message="m",
        checks=Checks(),
        questions=["q"],
    )
    assert NewProduct().free_red(case) == "the new teacher cannot import messages yet"
    assert NewProduct().free_red(case.model_copy(update={"history": HISTORY})) is None


def test_run_new_writes_one_line(tmp_path: Path):  # r150
    evals = tmp_path / "evals"
    (evals / "cases").mkdir(parents=True)
    shutil.copy(EVALS / "cases" / "new-learner-hi.yaml", evals / "cases")
    add_line(evals)
    argv = ["run", "--product", "new", "new-learner-hi"]
    assert main(argv, evals=evals, judge=StubJudge(True)) == 0
    _, line = Ledger(evals / "ledger.jsonl").lines()
    assert (line.name, line.product, line.result) == ("new-learner-hi", "new", "green")
    assert line.text_hash == NewProduct().text_hash() and len(line.text_hash) == 64
    assert not line.guard and line.models == [TEACHER_MODEL, "judge"]
