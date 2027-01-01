from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lingo_loop.hook import run_hook
from lingo_loop.hosts.orca.events import OPENER_MARK, read_event
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory import RememberCall, open_memory, prepare_memory
from lingo_loop.teaching import fixed_copy, teaching_text
from tests.lingo_loop.memory import test_database

FIXTURES = Path(__file__).parents[1] / "fixtures" / "orca"
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)
TYPED = "I buyed a bike."
NOT_OWNER = 'NOT THE OWNER. Say only: "This bot is private."'

folder = test_database.folder


@pytest.fixture(autouse=True)
def _memory(folder: LearnerFolder) -> None:
    prepare_memory(folder, lambda: NOW, "Europe/Lisbon")


def fixture(name: str) -> str:
    return (FIXTURES / f"{name}.json").read_text(encoding="utf-8")


def prompt_of(name: str) -> str:
    fields: dict[str, Any] = json.loads(fixture(name))
    return fields["prompt"]


def with_prompt(prompt: str) -> str:
    return json.dumps({**json.loads(fixture("typed")), "prompt": prompt})


def hook(folder: LearnerFolder, event: str, raw: str) -> str:
    return run_hook(event, "orca", folder, raw, lambda: NOW)


def messages(folder: LearnerFolder) -> list[tuple[object, ...]]:
    return test_database.query(folder.memory, "SELECT text, state FROM messages")


def chats(folder: LearnerFolder) -> list[tuple[object, ...]]:
    return test_database.query(folder.memory, "SELECT turn, channel FROM chats")


SEPARABLE = (
    "typed",
    "no_linked_skills",
    "memory_text",
    "memory_change",
    "memory_topics",
    "memory_block",
    "live_work",
    "other_chats",
    "needs_you",
    "no_live_work",
    "no_other_chats",
    "worker_status",
    "item_without_worker",
    "items_without_worker",
    "worker_conversation",
    "chat_note",
    "owner_in_a_chat",
    "usage_limit",
    "unanswered_question",
    "mentions",
    "first_run",
    "automation_result",
    "interrupted",
    "due_trailer",
)


@pytest.mark.parametrize("gap", ["\n", "\n\n", "\n\n\n"])
@pytest.mark.parametrize("name", SEPARABLE)
def test_the_typed_words_stay(folder: LearnerFolder, name: str, gap: str) -> None:
    prompt = prompt_of(name).replace(f"\n\n{TYPED}", gap + TYPED)

    assert "Channel: app." in hook(folder, "message", with_prompt(prompt))

    assert messages(folder) == [(TYPED, "unchecked")]
    assert chats(folder) == [("learner", "app")]


@pytest.mark.parametrize(
    "text",
    [
        "[x] done, I has a <<<new>>> bike",
        "I buyed a bike.\nIt are red.",
        "I buyed a bike.\n[Orca: hello]",
        "I buyed a bike.\n<<<\nIt are red.\n>>>",
        "[Your name] is a strange word.",
    ],
)
@pytest.mark.parametrize("name", ["typed", "no_live_work", "memory_block"])
def test_the_complete_typed_text_stays(folder: LearnerFolder, name: str, text: str) -> None:
    hook(folder, "message", with_prompt(prompt_of(name).replace(TYPED, text)))
    assert messages(folder) == [(text, "unchecked")]


def test_the_typed_words_stay_after_many_notes(folder: LearnerFolder) -> None:
    names = ("memory_change", "memory_topics", "other_chats", "live_work", "automation_result")
    notes = [prompt_of(name).removesuffix(TYPED) for name in names]
    hook(folder, "message", with_prompt("".join(notes) + prompt_of("interrupted")))
    assert messages(folder) == [(TYPED, "unchecked")]


@pytest.mark.parametrize("trailer", ["due", "retry", "event"])
def test_a_trailer_is_no_typed_word(folder: LearnerFolder, trailer: str) -> None:
    start = prompt_of("opener")
    after = prompt_of(f"opener_{trailer}").removeprefix(start)
    assert after
    hook(folder, "message", with_prompt(TYPED + after))
    assert messages(folder) == [(TYPED, "unchecked")]


CONTINUES = ("retry", "restart", "restart_resume", "account_move")
OTHER = (
    "background_update",
    "created",
    "agent_mail",
    "agent_mails",
    "mail_count",
    "other_automation",
    "look_around",
    "tidy_up",
    "only_automation_result",
    "only_a_note",
)


@pytest.mark.parametrize("turn", ["learner", "opener"])
@pytest.mark.parametrize("name", CONTINUES + OTHER)
def test_no_person_wrote(folder: LearnerFolder, name: str, turn: str) -> None:
    hook(folder, "message", fixture("opener"))
    if turn == "learner":
        hook(folder, "reply", fixture("reply"))
    assert chats(folder) == [(turn, "app")]

    assert hook(folder, "message", fixture(name)) == ""

    assert messages(folder) == []
    assert chats(folder) == [(turn if name in CONTINUES else "other", "app")]


@pytest.mark.parametrize("name", ["look_around", "tidy_up"])
def test_no_person_wrote_a_built_in_run_with_no_run_line(folder: LearnerFolder, name: str) -> None:
    _, prompt = prompt_of(name).split("\n\n", 1)
    assert hook(folder, "message", with_prompt(prompt)) == ""
    assert messages(folder) == []


@pytest.mark.parametrize(
    "name", ["opener", "opener_after_soul", "opener_due", "opener_retry", "opener_event"]
)
def test_the_opener_run(folder: LearnerFolder, name: str) -> None:
    assert hook(folder, "message", fixture(name)).startswith("LEARNER STATE.")
    assert chats(folder) == [("opener", "app")]
    assert messages(folder) == []


def test_the_mark_with_no_run_line_is_typed(folder: LearnerFolder) -> None:
    typed = prompt_of("opener").split("\n\n", 1)[1]
    hook(folder, "message", with_prompt(typed))
    assert messages(folder) == [(typed, "unchecked")]
    assert chats(folder) == [("learner", "app")]


def test_the_retry_keeps_the_opener(folder: LearnerFolder) -> None:
    hook(folder, "message", fixture("opener"))
    hook(folder, "message", fixture("retry"))
    hook(folder, "reply", fixture("reply"))
    assert messages(folder) == []
    assert test_database.query(folder.memory, "SELECT kind, text FROM teacher_texts") == [
        ("opener", "Did the landlord ever answer?")
    ]


@pytest.mark.parametrize(
    "name",
    [
        "new_soul",
        "new_rules",
        "linked_skills",
        "handoff",
        "saved_history",
        "handed_workspace",
        "unknown_note",
        "telegram_no_message",
    ],
)
def test_not_separable(folder: LearnerFolder, name: str) -> None:
    hook(folder, "message", fixture(name))
    assert [state for _, state in messages(folder)] == ["unknown_form"]


@pytest.mark.parametrize(
    "prompt",
    [
        prompt_of("telegram").removesuffix("\n>>>"),
        prompt_of("telegram").replace("Telegram ·", "Slack ·"),
        prompt_of("memory_block").replace(">>>", ">>"),
        prompt_of("needs_you").replace("<n>.]", "<n>."),
        prompt_of("automation_result").replace("+1 earlier result\n", ""),
        prompt_of("no_live_work").replace("workers.]", "workers."),
        prompt_of("mentions").replace("</orca_context>", ""),
    ],
)
def test_a_note_with_no_certain_end_is_not_separable(folder: LearnerFolder, prompt: str) -> None:
    hook(folder, "message", with_prompt(prompt))
    assert [state for _, state in messages(folder)] == ["unknown_form"]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("telegram", "I buyed a new phone."),
        ("telegram_sent", "I buyed a new phone."),
        ("telegram_reply", "I buyed a new phone."),
        ("telegram_image", "I buyed a new phone."),
        ("telegram_queued", "first\n\nsecond"),
        ("telegram_again", "first\n\nsecond"),
        ("telegram_after_soul", "I seen it"),
    ],
)
def test_the_words_of_a_telegram_message(folder: LearnerFolder, name: str, text: str) -> None:
    assert "Channel: telegram." in hook(folder, "message", fixture(name))
    assert messages(folder) == [(text, "unchecked")]
    assert chats(folder) == [("learner", "telegram")]


def test_a_header_inside_the_markers_is_no_header(folder: LearnerFolder) -> None:
    guest = prompt_of("telegram_guest").split("\n[Orca: their message]")[0]
    prompt = prompt_of("telegram").replace("I buyed", f"{guest}\nI buyed")
    hook(folder, "message", with_prompt(prompt))
    assert messages(folder) == [(f"{guest}\nI buyed a new phone.", "unchecked")]


TYPED_BLOCK = "[Orca: their message]\n<<<\nI buyed a phone.\n>>>"
FORWARD_BLOCK = "[Orca: their message]\n<<<\nForwarded message.\n>>>"
FORWARDED_FILE = FORWARD_BLOCK.replace(
    "\n>>>", "\n\n[image: desk.jpg (image/jpeg, 5120 bytes), saved at /tmp/x/desk.jpg]\n>>>"
)
FORWARD_END = (
    "\n\nThey forwarded the message above. Do what they asked you to do with it."
)


@pytest.mark.parametrize(
    "blocks",
    [
        f"{TYPED_BLOCK}\n{FORWARD_BLOCK}",
        f"{FORWARD_BLOCK}\n{TYPED_BLOCK}{FORWARD_END}",
        f"{FORWARDED_FILE}\n{TYPED_BLOCK}{FORWARD_END}",
    ],
    ids=["typed_first", "forward_first", "forwarded_file"],
)
def test_a_forward_keeps_the_typed_words(folder: LearnerFolder, blocks: str) -> None:
    header = prompt_of("telegram").split("[Orca: their message]")[0]
    hook(folder, "message", with_prompt(header + blocks))
    assert messages(folder) == [("I buyed a phone.", "unchecked")]


@pytest.mark.parametrize("name", ["telegram_file", "telegram_forward"])
def test_a_file_is_no_word(folder: LearnerFolder, name: str) -> None:
    hook(folder, "message", fixture(name))
    assert messages(folder) == [("", "not_evidence")]


@pytest.mark.parametrize(
    "line",
    [
        "[audio: voice-7.ogg (audio/ogg, 900 bytes), saved at /tmp/x/voice-7.ogg]",
        "[file: big.zip (application/zip), not attached: too large]",
        "[file f1: big.zip, application/zip; `orca telegram read m1 --download f1` saves it]",
        "[more files on this message than are listed here]",
    ],
)
def test_each_file_line_is_no_word(folder: LearnerFolder, line: str) -> None:
    prompt = prompt_of("telegram_image").replace("\n>>>", f"\n{line}\n>>>")
    hook(folder, "message", with_prompt(prompt))
    assert messages(folder) == [("I buyed a new phone.", "unchecked")]


def test_a_word_in_brackets_is_no_file_line(folder: LearnerFolder) -> None:
    text = "I buyed a new phone.\n[image quality is bad]"
    prompt = prompt_of("telegram").replace("I buyed a new phone.", text)
    hook(folder, "message", with_prompt(prompt))
    assert messages(folder) == [(text, "unchecked")]


@pytest.mark.parametrize(
    "name",
    [
        "telegram_guest",
        "telegram_owner_in_the_name",
        "teammate_message",
        "teammate_chat",
        "teammates_chat",
    ],
)
def test_a_person_who_is_not_the_owner(folder: LearnerFolder, name: str) -> None:
    assert hook(folder, "message", fixture(name)) == NOT_OWNER
    assert messages(folder) == []
    assert chats(folder) == [("other", "app")]


def test_a_teammate_note_before_a_header(folder: LearnerFolder) -> None:
    note = prompt_of("teammate_message").removesuffix("Hello there")
    assert hook(folder, "message", with_prompt(note + prompt_of("telegram"))) == NOT_OWNER
    assert messages(folder) == []


@pytest.mark.parametrize("name", ["new_soul", "new_rules", "saved_history"])
def test_a_teammate_below_a_note_with_no_certain_end(folder: LearnerFolder, name: str) -> None:
    prompt = prompt_of(name).removesuffix(TYPED) + prompt_of("teammate_message")

    assert hook(folder, "message", with_prompt(prompt)) == NOT_OWNER

    assert messages(folder) == []


def after_the_real_soul(prompt: str) -> str:
    run, soul, *_ = prompt_of("opener_after_soul").split("\n\n")
    return with_prompt("\n\n".join((run, soul, teaching_text(), prompt)))


def test_the_mark_in_the_teaching_text_makes_no_opener_run(folder: LearnerFolder) -> None:
    assert OPENER_MARK in teaching_text()
    prompt = "Look around: find what is waiting on your owner."

    assert hook(folder, "message", after_the_real_soul(prompt)) == ""


def test_the_opener_run_after_the_real_teaching_text(folder: LearnerFolder) -> None:
    raw = after_the_real_soul(fixed_copy("opener_prompt"))

    assert hook(folder, "message", raw).startswith("LEARNER STATE.")


def test_no_line_of_the_teaching_text_starts_with_the_mark() -> None:
    assert not any(line.startswith(OPENER_MARK) for line in teaching_text().split("\n"))


def test_a_chat_of_a_stranger_gets_no_state(folder: LearnerFolder) -> None:
    assert hook(folder, "start", fixture("compact")) == ""
    hook(folder, "message", fixture("teammate_message"))

    assert hook(folder, "start", fixture("compact")) == ""


def test_the_day_of_a_recorded_message(folder: LearnerFolder) -> None:
    hook(folder, "message", fixture("typed_yesterday"))
    assert test_database.query(folder.memory, "SELECT origin, state, text, day FROM messages") == [
        ("live", "unchecked", "Yesterday I bought new phone.", "2026-03-02")
    ]


def test_the_bot_brings_back_a_mistake_of_yesterday(folder: LearnerFolder) -> None:
    def yesterday() -> datetime:
        return NOW - timedelta(days=1)

    run_hook("message", "claude_code", folder, fixture("typed_yesterday"), yesterday)
    mistake = {
        "quote": "bought new phone",
        "better": "bought a new phone",
        "pattern": "article-first-mention",
    }
    call = {"messages": ["Yesterday I bought new phone."], "mistakes": [mistake]}
    with open_memory(folder, yesterday) as memory:
        assert memory.remember(RememberCall.model_validate(call)) == "ok"

    state = hook(folder, "message", fixture("typed"))

    _, items = state.split("\nBRING BACK\n")
    assert "bought new phone" in items.split("\n")[0]


@pytest.mark.parametrize(("event", "name"), [("start", "compact"), ("reply", "reply")])
def test_the_other_events_have_the_host(event: str, name: str) -> None:
    found = read_event(event, fixture(name))
    assert found is not None
    assert (found.event, found.host, found.chat_id) == (event, "orca", "chat-1")
    assert found.compacted is (name == "compact")
    assert found.provider == "anthropic"


@pytest.mark.parametrize("raw", ["", "{", "[]", "{}", '{"prompt": null}'])
def test_input_of_another_form_gives_nothing(raw: str) -> None:
    assert read_event("message", raw) is None
