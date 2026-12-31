"""The adapter of the new teacher, with the real `tutor init` and a fake `claude`."""

import asyncio
import json
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from mcp import Client, types
from mcp.client.stdio import StdioServerParameters

from evals.__main__ import main
from evals.case_file import (
    Case,
    Checks,
    FoundMessage,
    History,
    PastMistake,
    PastRightUse,
    PastStory,
)
from evals.ledger import Ledger
from evals.products.contract import StoredMessage, StoredMistake
from evals.products.new import NewProduct
from evals.settings import EVALS, TEACHER_MODEL
from lingo_loop.hook import run_hook
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import (
    CANNOT_KEEP,
    Fact,
    HostEvent,
    Level,
    Mistake,
    RememberCall,
    RightUse,
    Word,
    open_memory,
)
from lingo_loop.memory.numbers import IMPORT_MESSAGES
from tests.evals import fake_claude
from tests.evals.test_commands import add_line
from tests.evals.test_harness import StubJudge
from tests.lingo_loop.histories import (
    claude_history,
    codex_message,
    codex_meta,
    codex_session,
    hermes_database,
    openclaw_database,
    opencode_database,
)

ROOTS = ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_DATA_HOME", "HOME")
FOUND = History(
    native_language="bg",
    level="B1",
    found_messages=[
        FoundMessage(days_ago=number + 1, text=f"I am agree with the plan number {number}.")
        for number in range(6)
    ],
)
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

TASK = "Offer the client a call: write that message in two sentences."
STORY = "The landlord did not answer the letter about the broken heater."
IN_BOT = History(
    in_bot=True,
    native_language="es",
    level="B1",
    open_task=TASK,
    story=PastStory(days_ago=6, text=STORY),
    mistakes=[
        PastMistake(
            days_ago=60,
            sentence="I am agree with this plan.",
            quote="am agree",
            better="agree",
            tag="verb_form",
            pattern="be-with-agree",
            explanation="It is a verb.",
        )
    ],
    right_uses=[
        PastRightUse(
            days_ago=1,
            sentence="I agree with your idea about the price.",
            quote="I agree with your idea",
            item="be-with-agree",
        )
    ],
)
BOT = Path("home/.orca/bots/english-teacher")


@pytest.fixture(autouse=True)
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("LINGO_LOOP_HOME", *ROOTS):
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


def server_entry(folder: Path) -> dict[str, object]:
    made = (folder / "learner" / ".mcp.json").read_text(encoding="utf-8")
    return json.loads(made)["mcpServers"]["tutor"]


def test_no_real_history_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    home = tmp_path / "home"
    folders = (home / ".claude", home / ".codex", home / ".local/share", home)
    real = dict(zip(ROOTS, folders, strict=True))
    for name, root in real.items():
        monkeypatch.setenv(name, str(root))
    texts = [f"This invented sentence has the number {number}." for number in range(30)]
    claude_history(real["CLAUDE_CONFIG_DIR"], *texts)
    codex_session(real["CODEX_HOME"], codex_meta(), *map(codex_message, texts))
    opencode_database(
        real["XDG_DATA_HOME"], messages=[("s1", "user", {"text": text}) for text in texts]
    )
    hermes_database(home / ".hermes", messages=[{"content": text} for text in texts])
    openclaw_database(home / ".openclaw", messages=[{"text": text} for text in texts])
    folder = prepared(tmp_path, History())
    ((counts,),) = rows(folder, "SELECT value FROM settings WHERE name = 'import_counts'")
    assert json.loads(str(counts))["sources"] == {}
    env = server_entry(folder)["env"]
    assert isinstance(env, dict) and set(env) == set(ROOTS)
    assert all(Path(root).is_relative_to(folder) for root in env.values())


def test_the_global_rules_stay_excluded(tmp_path: Path):
    folder = prepared(tmp_path, History())
    made = (folder / "learner" / ".claude" / "settings.json").read_text(encoding="utf-8")
    excluded = json.loads(made)["claudeMdExcludes"]
    assert str(tmp_path / "home" / ".claude" / "CLAUDE.md") in excluded
    assert str(tmp_path / "home" / ".claude" / "rules" / "**") in excluded
    invented = server_entry(folder)["env"]
    assert isinstance(invented, dict)
    assert not any(path.startswith(str(root)) for path in excluded for root in invented.values())


def test_found_messages_are_offered(tmp_path: Path):
    folder = prepared(tmp_path, FOUND)
    ((counts,),) = rows(folder, "SELECT value FROM settings WHERE name = 'import_counts'")
    assert json.loads(str(counts))["sources"] == {"claude_code": 6}
    assert NewProduct().read_facts(folder).offers == ["import_offer"]
    state = start_text(folder)
    assert "Returning learner." in state
    assert "Import offer" not in state
    exchange = state.split("LAST EXCHANGE\n")[1].split("\nABOUT THE LEARNER")[0].splitlines()
    assert exchange[-1].startswith("- Teacher, ")
    assert f"Claude Code, 6. I can read the newest ones, {IMPORT_MESSAGES} at most" in exchange[-1]
    assert "go to Anthropic, the company behind the AI in this chat." in exchange[-1]
    assert rows(folder, "SELECT count(*) FROM messages WHERE origin = 'imported'") == [(0,)]


def test_the_import_of_a_case(tmp_path: Path):
    folder = prepared(tmp_path, FOUND)
    yes = "Yes, please import all six messages."
    with open_memory(LearnerFolder(folder / "learner")) as memory:
        memory.take_event(HostEvent("message", "claude_code", "new", "live", yes))
    entry = server_entry(folder)
    server = StdioServerParameters.model_validate(
        entry | {"env": dict(os.environ) | entry["env"]}  # type: ignore[operator]
    )

    async def call() -> types.CallToolResult:
        async with Client(server, mode="legacy") as client:
            arguments = {"action": "import", "sources": ["claude_code"], "yes": yes}
            return await client.call_tool("import_messages", arguments)

    (block,) = asyncio.run(call()).content
    assert isinstance(block, types.TextContent)
    assert block.text.startswith("stored: 6\n")


def test_no_history_has_a_free_red_result():
    for history in (FOUND, HISTORY, History()):
        case = Case(
            name="import",
            situation="s",
            history=history,
            message="m",
            checks=Checks(),
            questions=["q"],
        )
        assert NewProduct().free_red(case) is None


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


def bot_hook(folder: Path, event: str, chat: str, **fields: str) -> str:
    raw = json.dumps({"session_id": chat, "prompt_id": "p", **fields})
    return run_hook(event, "orca", LearnerFolder(folder / "learner"), raw)


def test_a_bot_folder_is_made(tmp_path: Path, fake: Path):
    # The folder of `claude` is on each `PATH`, as the real Orca can be.
    real = fake / "orca-ide"
    real.write_text(f"#!/bin/sh\ntouch '{fake}/called'\nexit 1\n", encoding="utf-8")
    real.chmod(0o755)
    folder = prepared(tmp_path, IN_BOT)
    bot = folder / BOT
    assert (bot / "SOUL.md").is_file() and (bot / ".claude/agents/teacher.md").is_file()
    settings = json.loads((bot / ".claude/settings.local.json").read_text(encoding="utf-8"))
    commands = [group[0]["hooks"][0]["command"] for group in settings["hooks"].values()]
    assert len(commands) == 3 and all("--host orca" in command for command in commands)
    assert str(tmp_path / "home" / ".claude" / "CLAUDE.md") in settings["claudeMdExcludes"]
    server = json.loads((bot / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["tutor"]
    assert server["args"][:3] == ["mcp", "--host", "orca"]
    assert all(Path(root).is_relative_to(folder) for root in server["env"].values())
    assert set(server["env"]) == set(ROOTS)
    assert not (fake / "called").exists()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["case", "fake"]


def test_the_chat_of_a_bot(tmp_path: Path, fake: Path):
    folder = prepared(tmp_path, IN_BOT)
    assert NewProduct().send(folder, "hi", 0.2).stopped is None
    cwd, *argv = json.loads((fake / "argv.json").read_text(encoding="utf-8"))
    assert cwd == str(folder / BOT)
    assert argv.count("--setting-sources") == 1
    assert argv[argv.index("--setting-sources") + 1] == "project,local"
    assert argv[argv.index("--append-system-prompt-file") + 1] == "SOUL.md"
    assert argv[argv.index("--mcp-config") + 1] == ".mcp.json"
    assert str(folder) not in (fake / "path").read_text(encoding="utf-8")


def test_the_history_of_the_bot(tmp_path: Path):
    folder = prepared(tmp_path, IN_BOT)
    facts = NewProduct().read_facts(folder)
    assert [message.text for message in facts.messages] == [
        "I am agree with this plan.",
        STORY,
        "I agree with your idea about the price.",
    ]
    assert facts.right_uses == ["I agree with your idea"]
    assert rows(folder, "SELECT kind, text FROM facts") == [("story", STORY)]
    assert rows(folder, "SELECT 1 FROM settings WHERE name = 'bot_notice'") == []
    state = bot_hook(folder, "message", "first", prompt="Hello.")
    assert TASK in state.split("LAST EXCHANGE\n")[1].split("\nABOUT THE LEARNER")[0]
    assert f"STORIES\n- {STORY}" in state
    assert "Bot notice, one time" in state and "LAST OPENER" not in state


def test_a_told_opener_waits_for_its_answer(tmp_path: Path):
    folder = prepared(tmp_path, IN_BOT)
    NewProduct().tell_opener(folder, "How did your demo go?")
    openers = rows(folder, "SELECT text FROM teacher_texts WHERE kind = 'opener'")
    assert openers == [("How did your demo go?",)]
    state = bot_hook(folder, "message", "new", prompt="Hello.")
    (line, *_) = state.split("LAST OPENER\n")[1].splitlines()
    assert line.endswith(": How did your demo go?")
    assert rows(folder, "SELECT 1 FROM settings WHERE name = 'bot_notice'") == []


def test_the_input_of_an_opener_run(tmp_path: Path):
    folder = prepared(tmp_path, IN_BOT)
    before = NewProduct().read_facts(folder).messages
    state = bot_hook(folder, "message", "timer", prompt=NewProduct().opener_input())
    assert state.startswith("LEARNER STATE")
    assert rows(folder, "SELECT turn FROM chats WHERE host_chat_id = 'timer'") == [("opener",)]
    assert NewProduct().read_facts(folder).messages == before


def test_the_lock_of_the_memory(tmp_path: Path):
    folder = prepared(tmp_path, IN_BOT)
    product = NewProduct()
    before = product.read_facts(folder)
    with product.locked(folder):
        assert bot_hook(folder, "start", "c") == ""
        state = bot_hook(folder, "message", "c", prompt="Hi, I'm back.")
        assert state.startswith(f"{CANNOT_KEEP}\nLEARNER STATE") and STORY in state
        assert product.read_facts(folder) == before
    assert bot_hook(folder, "message", "c", prompt="Hi again.").startswith("LEARNER STATE")
    assert product.read_facts(folder).messages[-1] == StoredMessage("Hi again.", "unchecked")
    with pytest.raises(KeyboardInterrupt), product.locked(folder):
        raise KeyboardInterrupt
    bot_hook(folder, "message", "d", prompt="Me again.")
    assert product.read_facts(folder).messages[-1] == StoredMessage("Me again.", "unchecked")
