from __future__ import annotations

from datetime import timedelta

import pytest

from lingo_loop.memory import ForgetCall, RecallCall, numbers

from .conftest import (
    OLD,
    STAMP,
    add_fact,
    add_item,
    add_level,
    add_message,
    add_right,
    add_setting,
    add_wrong,
    call,
    entries,
    memory_at,
    said,
    source,
    take,
)
from .test_remember import remember

MORNING = "2026-03-02T10:00:00Z"
NOON = "2026-03-02T12:00:00Z"
ZONE = "- Time zone: Europe/Lisbon."


def _recall(what: str) -> str:
    with memory_at(NOON) as memory:
        call = RecallCall.model_validate({"what": what})
        return memory.recall(call, "claude_code", "anthropic")


def _agree(label: str = "agree without am") -> int:
    return add_item("pattern", "agree-verb", label)


def _wrong_agree(pattern: int, day: str, text: str = "I am agree with this plan.") -> None:
    add_wrong(said(day, text), pattern, "I am agree", "I agree")


def _right_agree(pattern: int, day: str, text: str = "I agree with this plan.", **use: int) -> None:
    add_right(said(day, text), pattern, "I agree", **use)


def test_recall_gives_the_state_text() -> None:
    take(MORNING, "message", "I has a dog.")

    state = _recall("state")

    assert entries(state, "NOT CHECKED") == ["I has a dog."]
    assert entries(state, "TODAY") == [
        "2026-03-02, Monday, 12:00. Returning learner. Host: Claude Code. AI provider: Anthropic."
    ]


@pytest.mark.parametrize(
    ("day", "unaided", "sign"), [("03-09", 1, "unaided"), ("03-04", 0, "not unaided")]
)
def test_a_pair_has_both_sentences_and_dates(day: str, unaided: int, sign: str) -> None:
    pattern = _agree()
    _wrong_agree(pattern, "03-02")
    _right_agree(pattern, day, unaided=unaided)

    assert _recall("progress") == (
        '- agree without am: 2026-03-02 "I am agree with this plan.";'
        f' 2026-{day} "I agree with this plan.", {sign}'
    )


def test_a_pair_needs_a_right_use_after_the_last_mistake() -> None:
    pattern = _agree()
    _wrong_agree(pattern, "03-02")
    _right_agree(pattern, "03-03")
    _wrong_agree(pattern, "03-04", "I am agree again.")
    add_right(said("03-05", "I agree, imported.", "imported"), pattern, "I agree")
    word = add_item("word", "deadline", "deadline")
    add_wrong(said("03-06", "A dead line."), word, "dead line", "deadline")
    add_right(said("03-07", "The deadline is near."), word, "deadline")

    assert _recall("progress") == "no pair yet"

    _right_agree(pattern, "03-08", "I agree now.")

    assert _recall("progress") == (
        '- agree without am: 2026-03-02 "I am agree with this plan.";'
        ' 2026-03-08 "I agree now.", unaided'
    )


def test_the_three_newest_right_uses_give_the_pairs() -> None:
    for name, day in (("A", "03-08"), ("B", "03-10"), ("C", "03-12"), ("D", "03-15")):
        pattern = add_item("pattern", name, name)
        add_wrong(said("03-01", "Bad."), pattern, "Bad", "Good")
        add_right(said(day, f"Good {name}."), pattern, "Good")

    assert _recall("progress").split("\n") == [
        f'- {name}: 2026-03-01 "Bad."; 2026-{day} "Good {name}.", unaided'
        for name, day in (("D", "03-15"), ("C", "03-12"), ("B", "03-10"))
    ]


def _checked(text: str, day: str = "03-02") -> int:
    made = add_message(text, sent_at=f"2026-{day}T09:00:00.000000Z")
    with memory_at(NOON) as memory:
        memory.db.execute("UPDATE messages SET state = 'checked' WHERE id = ?", (made,))
    return made


def test_with_no_pair_a_good_message_shows() -> None:
    _checked("Yesterday I cooked dinner for my two friends")

    assert _recall("progress") == (
        "no pair yet\n- 2026-03-02: Yesterday I cooked dinner for my two friends"
    )


def test_only_a_checked_message_with_no_mistake_shows() -> None:
    add_message("Yesterday I have seen the new office")
    add_wrong(_checked("I am agree with this new plan"), _agree(), "I am agree", "I agree")
    _checked("We moved the meeting to Friday")

    assert _recall("progress") == "no pair yet\n- 2026-03-02: We moved the meeting to Friday"


def test_a_short_or_unchecked_message_does_not_show() -> None:
    _checked("Good morning")
    add_message("I want to book a table for two")

    assert _recall("progress") == "no pair yet"


def test_no_more_than_five_messages() -> None:
    long = "a " * 1000
    for day in range(1, 6):
        _checked(f"This is the good message number {day}", f"03-0{day}")
    _checked(long, "03-06")

    assert _recall("progress").split("\n") == [
        "no pair yet",
        f"- 2026-03-06: {long[: numbers.LAST_MESSAGE_CHARACTERS]}",
        *(f"- 2026-03-0{d}: This is the good message number {d}" for d in (5, 4, 3, 2)),
    ]


def test_about_me_has_the_person_and_the_hard_forms() -> None:
    text = said("03-02", "I am agree with this plan")
    add_setting("native_language", "Polish")
    add_level("writing", "B1", "texts", text)
    add_fact("interest", "likes climbing")
    add_fact("story", "The landlord has not answered.", on_day="2026-03-05")
    add_fact("story", "An old story.", closed_at=STAMP)
    add_fact("situation", "At the bank.")
    add_wrong(text, _agree(), "I am agree", "I agree")
    learned = add_item("pattern", "learned", "a learned pattern")
    add_wrong(said("02-01"), learned, "bad", "good")
    for day in ("02-02", "02-09", "02-16"):
        add_right(said(day), learned, "fine")

    assert _recall("about_me").split("\n") == [
        "- Native language: Polish.",
        "- Writing level: B1, estimate from 1 text (2026-03-01), low confidence.",
        "- Interest: likes climbing",
        ZONE,
        "- Story: 2026-03-05: The landlord has not answered.",
        '- Hard form: agree without am: "I am agree with this plan" -> "I agree"',
    ]


def test_about_me_with_an_empty_memory() -> None:
    assert _recall("about_me") == ZONE


@pytest.mark.parametrize("way", ["taken_back", "forget"])
def test_a_taken_back_mistake_leaves_no_trace(way: str) -> None:
    text = "I am agree with this plan."
    take(MORNING, "message", text)
    call = {"quote": "I am agree", "better": "I agree", "pattern": "agree-verb"}
    call |= {"label": "agree without am", "tag": "verb_form"}
    remember(MORNING, messages=[text], mistakes=[call])
    (stored,) = entries(_recall("state"), "OPEN")
    assert stored.startswith("agree-verb")
    later = "I agree with you."
    take("2026-03-02T11:00:00Z", "message", later)
    remember(
        "2026-03-02T11:00:00Z",
        messages=[later],
        right_uses=[{"quote": "I agree", "item": "agree-verb"}],
    )
    assert _recall("progress").startswith("- agree without am: ")

    if way == "taken_back":
        remember(NOON, taken_back=["I am agree"])
    else:
        take(NOON, "message", "yes, forget it")
        with memory_at(NOON) as memory:
            memory.forget(ForgetCall(messages=[text], yes="forget it"))

    for what in ("state", "progress", "about_me"):
        answer = _recall(what)
        assert "agree-verb" not in answer
        assert "agree without am" not in answer


def test_level_of_each_skill() -> None:
    first, second = said("03-01"), said("03-02")
    add_level("reading", "B2", "test", first, test_name="EF SET", taken_on="2026-05")
    add_level("listening", "B2", "test", first, test_name="EF SET")
    add_level("writing", "B1", "texts", first, created_at="2026-03-01T09:00:00.000000Z")
    add_level("writing", "B1", "texts", second, created_at="2026-03-02T09:00:00.000000Z")

    assert _recall("level").split("\n") == [
        "- Reading level: B2, from a test (EF SET, 2026-05), high confidence.",
        "- Listening level: B2, from a test (EF SET), medium confidence.",
        "- Writing level: B1, estimate from 2 texts (2026-03-02), low confidence.",
        "- Speaking level: unknown.",
    ]


def test_no_level() -> None:
    assert _recall("level").split("\n") == [
        f"- {skill} level: unknown." for skill in ("Reading", "Listening", "Writing", "Speaking")
    ]


def test_confidence() -> None:
    first, second = said("03-01"), said("03-02")
    add_level("reading", "B2", "test", first, taken_on="2026-05")
    add_level("listening", "B2", "test", first)
    add_level("writing", "B1", "texts", first, unaided_task=1)
    add_level("writing", "B2", "texts", second, unaided_task=1, created_at=NOON)

    reading, listening, writing, _ = _recall("level").split("\n")

    assert reading.endswith(", high confidence.")
    assert listening.endswith(", medium confidence.")
    assert writing.endswith(", medium confidence.")


def test_a_test_wins() -> None:
    message = said("03-01")
    add_level("writing", "B2", "test", message, created_at="2026-03-01T09:00:00.000000Z")
    add_level("writing", "B1", "texts", message, created_at=NOON)

    assert _recall("level").split("\n")[2] == (
        "- Writing level: B2, from a test, medium confidence."
    )


def test_the_next_batch() -> None:
    texts = [f"I has the dog number {number} at home" for number in range(150)]
    take(MORNING, "message", "yes")
    call(source("claude_code", *texts), action="import", sources=["claude_code"], yes="yes")
    remember(NOON, batches=[1])

    lines = _recall("imported").split("\n")

    assert lines[0] == "batch 2:"
    # The import takes the newest messages first, so batch 2 has the oldest ones.
    days = [(OLD + timedelta(days=number)).date() for number in range(50)]
    shown = [f"- {day}: {text}" for day, text in zip(days, texts[:50], strict=True)]
    assert lines[1:] == shown[::-1]


def test_no_imported_message() -> None:
    take(MORNING, "message", "I has a dog.")

    assert _recall("imported") == "no imported message is left to read"


def test_an_imported_sentence_is_the_old_one() -> None:
    pattern = _agree()
    old = add_message("I am agree with this plan.", "imported", "2026-02-02T09:00:00.000000Z")
    add_wrong(old, pattern, "I am agree", "I agree")
    _right_agree(pattern, "03-02", "I agree with you.")

    assert _recall("progress") == (
        '- agree without am: 2026-02-02 "I am agree with this plan.";'
        ' 2026-03-02 "I agree with you.", unaided'
    )
