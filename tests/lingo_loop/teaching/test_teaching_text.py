from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

from lingo_loop import teaching
from lingo_loop.errors import TutorError
from lingo_loop.hosts.base import fill_marks
from lingo_loop.learner_folder import current_folder

COPY = tomllib.loads(teaching.TEACHER.with_name("fixed_copy.toml").read_text(encoding="utf-8"))


@pytest.fixture
def tmp_teacher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "teacher.md"
    monkeypatch.setattr(teaching, "TEACHER", path)
    return path


def test_each_name_is_filled_in() -> None:
    text = teaching.teaching_text()
    assert not re.search(r"\$[A-Za-z_{]", text)
    assert "120" in text
    assert COPY["cannot_read"] in text


@pytest.mark.parametrize("name", ["$missing_words", "$copy_missing"])
def test_unknown_name_stops(tmp_teacher: Path, name: str) -> None:
    tmp_teacher.write_text(f"Use {name}.\n", encoding="utf-8")
    with pytest.raises(TutorError) as error:
        teaching.teaching_text()
    assert name in error.value.summary


def test_lone_dollar_sign_stops(tmp_teacher: Path) -> None:
    tmp_teacher.write_text("It costs 5 $.\n", encoding="utf-8")
    with pytest.raises(TutorError):
        teaching.teaching_text()


def test_facts_of_the_chat_stay(tmp_teacher: Path) -> None:
    tmp_teacher.write_text("Open {folder}: $copy_forgotten It is $$1.\n", encoding="utf-8")
    text = teaching.teaching_text()
    assert "Open {folder}:" in text
    assert "your {host} chat history" in text
    assert "$1." in text


def test_fixed_copy_fills_in_facts() -> None:
    assert "your Claude Code chat history" in teaching.fixed_copy("forgotten", host="Claude Code")


def test_the_forgotten_import_names_this_chat() -> None:
    text = teaching.fixed_copy("forgotten_imported", host="Claude Code")
    for place in ("this chat", "your Claude Code chat history", "histories of the tools"):
        assert place in text


@pytest.mark.parametrize("name", ["forgotten", "missing"])
def test_fixed_copy_with_a_missing_fact_stops(name: str) -> None:
    with pytest.raises(TutorError) as error:
        teaching.fixed_copy(name)
    assert name in error.value.summary


def test_the_teaching_text_has_each_sentence_for_the_chat() -> None:
    text = teaching.teaching_text()
    not_in_text = ("init_notice", "opener_prompt", "telegram_notice")
    assert [name for name, s in COPY.items() if name not in not_in_text and s not in text] == []


def test_the_import_copy_names_telegram() -> None:
    assert (
        teaching.fixed_copy("import_telegram")
        == "If I quote one of them here, it goes through Telegram too."
    )


@pytest.mark.parametrize(
    "phrase",
    [
        "BRING BACK",
        "LEARNED",
        "at most 2 old patterns and 3 saved words",
        "one old pattern in a short lesson",
        "never say that it is a review",
        "in a new situation",
        "the entry of the form in your notes says `explained`, or you can name the place in this "
        "chat where you explained it",
        "call recall with progress",
        "call recall with about_me",
        "It's too early for a fair comparison.",
        "When they did not ask, say nothing about progress",
        '"Maybe" is not a yes',
        "import_messages",
        "the last part of the reply after their first finished task",
        "never in one reply with the import offer",
        "call recall with level",
        "call recall with imported",
        "a quote of an old mistake is no new mistake",
        "LAST OPENER",
        "[lingo-loop: opener]",
        "NO_REPLY",
        "at most 50 words",
        "NOT THE OWNER",
        "at most 90 words",
        "opener_hour",
        "openers",
        "time_zone",
        "Never make the import offer in Telegram",
        "in Telegram, also that the messages of this chat go through Telegram",
        "exactly this emoji in",
        "ask the question of step 2 one more time",
        "Each fact names the message",
        "for a `situation`, the message that you answer with it",
        'only one call, except when you correct a name in "Forget that"',
        "a name fits no row or more than one, correct that name",
        "ask the question of step 2 again, because their yes was for the old names",
        "a role-play that goes on (except for an error that breaks the meaning)",
        "or when they asked for more corrections, and then with its own reason",
        "a question about the import or about removing something",
        "The best sentence you've written so far is",
        "to bad news or to tiredness has no question or offer from there either",
        "Write only `NO_REPLY` when you have no notes, or notes with nothing open.",
        "give no complete corrected text, also when they ask for one or are in a hurry",
        "When a message is in another language, completely or in part",
        "let them write the complete text again, not only one sentence",
        "A goodbye stays one or two sentences in all, and the phrase can be in them",
        "with no text before it. Then write the reply one time",
    ],
)
def test_the_text_has_the_rule(phrase: str) -> None:
    assert phrase in " ".join(teaching.teaching_text().split())


def test_each_opener_example_has_one_question_at_its_end() -> None:
    text = teaching.teaching_text()
    section = text[text.index("## When you write first") : text.index("## The lesson")]
    paragraph = next(p for p in section.split("\n\n") if "example:" in p)
    examples = re.findall(r'"([^"]+)"', paragraph[paragraph.index("example:") :])
    assert len(examples) == 2
    assert all(e.count("?") == 1 and e.endswith("?") for e in examples)


def test_forget_that_names_the_status_of_a_failed_memory() -> None:
    text = teaching.teaching_text()
    part = text[text.index('**"Forget that"**') : text.index('**"Forget everything"**')]
    assert "MEMORY STATUS" in part


def test_the_quote_rule_permits_one_mistake() -> None:
    text = " ".join(teaching.teaching_text().split())
    assert "each sentence of theirs that you put right" not in text


@pytest.mark.parametrize("label", ["Hermes", "OpenClaw"])
def test_a_host_with_telegram_has_the_import_copy(home: Path, label: str) -> None:
    text = fill_marks(teaching.teaching_text(), current_folder(), label)

    assert teaching.fixed_copy("import_telegram") in text
