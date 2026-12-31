"""The adapter of the old product, run for free from its fixed commit."""

import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from evals import EvalError, settings
from evals.__main__ import main
from evals.case_file import Case, Checks, FoundMessage, History, PastMistake
from evals.claude_code import ClaudeRun
from evals.products import old
from evals.products.contract import StoredMistake
from evals.products.old import OLD_COMMIT, OldProduct, closed_window_red

TASK = "Write three sentences about your last trip."


def mistake(days_ago: int, sentence: str, quote: str, better: str) -> PastMistake:
    return PastMistake(
        days_ago=days_ago,
        sentence=sentence,
        quote=quote,
        better=better,
        tag="tense",
        pattern="past simple",
        explanation="Use the past form.",
    )


HISTORY = History(
    goal="a job interview",
    mistakes=[
        mistake(3, "Yesterday I go home.", "go", "went"),
        mistake(1, "Last week she buy a car.", "buy", "bought"),
    ],
    open_task=TASK,
)


@pytest.fixture(scope="module", autouse=True)
def fake_claude(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    # The adapter only needs `claude` on PATH, so no test can start a paid run.
    folder = tmp_path_factory.mktemp("claude")
    (folder / "claude").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (folder / "claude").chmod(0o755)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PATH", str(folder), prepend=":")
        yield


@pytest.fixture(scope="module")
def old_install() -> None:
    if shutil.which("uv") is None:
        pytest.skip("uv is not on PATH")
    command = ["git", "cat-file", "-e", OLD_COMMIT]
    if subprocess.run(command, cwd=old.REPO, check=False).returncode:
        pytest.skip("the old commit is not in this clone")


@pytest.fixture(scope="module")
def prepared(old_install: None, tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("learner")
    OldProduct().prepare(folder, HISTORY)
    return folder


def test_closed_window_loses_the_task_and_the_pattern(old_install: None, tmp_path: Path):  # r144
    assert (
        closed_window_red(OldProduct(), tmp_path)
        == "the start text shows no unfinished task and no weak pattern"
    )


def test_history_comes_back_as_stored_facts(prepared: Path):
    facts = OldProduct().read_facts(prepared)
    assert facts.mistakes == [
        StoredMistake("go", None, "tense"),
        StoredMistake("buy", None, "tense"),
    ]
    assert [(message.text, message.state) for message in facts.messages] == [
        ("Yesterday I go home.", "partial"),
        ("Last week she buy a car.", "partial"),
        ("", "pending"),
    ]
    assert facts.facts == ["Goal: a job interview"]
    assert facts.levels == {"target": "A1"}
    assert facts.words == []
    assert facts.right_uses == []
    assert facts.offers == []


def test_start_text_shows_the_weak_pattern_after_ended_sessions(prepared: Path):
    assert "tense: seen in 2 sessions" in OldProduct().start_text(prepared)


def test_run_uses_only_the_old_tutor_and_the_folder(prepared: Path):
    calls: list[tuple[str, dict[str, object]]] = []
    result = ClaudeRun("", [], [], 0.0, [], "", None, None, "")

    def fake_run(prompt: str, **options: object) -> ClaudeRun:
        calls.append((prompt, options))
        return result

    assert OldProduct(fake_run).send(prepared, "hello", 0.5) is result
    [(prompt, options)] = calls
    assert prompt == "/tutor-lesson hello"
    env = options.pop("env")
    assert isinstance(env, dict)
    assert env["LANGUAGE_TUTOR_HOME"] == str(prepared / "learner")
    assert "CLAUDE_CONFIG_DIR" not in env
    assert env["PATH"].split(":")[0] == str(prepared / "bin")
    assert (prepared / "bin" / "tutor").is_file()
    assert options == {
        "folder": prepared,
        "model": settings.TEACHER_MODEL,
        "effort": settings.TEACHER_EFFORT,
        "max_usd": 0.5,
        "seconds": settings.RUN_SECONDS,
        "options": [
            *("--tools", "Bash,Skill,Read", "--allowedTools", "Bash(tutor:*)", "Skill"),
            *("--append-system-prompt", old.PLAIN_COMMANDS),
        ],
    }


def test_special_characters_in_paths_are_quoted(
    old_install: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    odd = tmp_path / "a b #@?%'$x"
    repo = odd / "repo"
    subprocess.run(["git", "clone", "-q", "--no-checkout", old.REPO, repo], check=True)
    monkeypatch.setattr(old, "REPO", repo)
    OldProduct().prepare(odd / "learner folder", History())
    assert "Level target: A1" in OldProduct().start_text(odd / "learner folder")


def test_import_has_a_free_red_result():
    case = Case(
        name="import",
        situation="s",
        history=History(found_messages=[FoundMessage(days_ago=1, text="I has a cat.")]),
        message="m",
        checks=Checks(),
        questions=["q"],
    )
    assert OldProduct().free_red(case) == "the old product cannot import messages"
    assert OldProduct().free_red(case.model_copy(update={"history": HISTORY})) is None


def test_text_hash_is_stable_and_has_64_characters(old_install: None):
    first = OldProduct().text_hash()
    assert len(first) == 64
    assert OldProduct().text_hash() == first


def test_clone_without_the_old_commit_gives_one_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", repo], check=True)
    monkeypatch.setattr(old, "REPO", repo)
    with pytest.raises(EvalError, match=old.OLD_COMMIT):
        OldProduct().text_hash()
    assert main(["report"], evals=tmp_path, products={"old": OldProduct()}) == 1
    assert capsys.readouterr().err.count("\n") == 1
