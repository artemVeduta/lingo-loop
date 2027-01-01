from __future__ import annotations

import json
from collections.abc import Sequence

import pytest

from lingo_loop.memory import HostEvent, numbers
from lingo_loop.memory.state_text import StateText, render

from .conftest import (
    STAMP,
    add_fact,
    add_item,
    add_level,
    add_message,
    add_right,
    add_setting,
    add_wrong,
    entries,
    memory_at,
    rows,
    said,
    take,
)
from .test_remember import mistake, remember

MORNING = "2026-03-02T10:00:00Z"
LATER = "2026-03-02T11:00:00Z"


def _state(moment: str = LATER) -> str:
    state = take(moment, "start", chat="reader")
    assert state is not None
    return state


def _headings(state: str) -> list[str]:
    return [line for line in state.split("\n")[1:] if not line.startswith("- ")]


def test_empty_memory() -> None:
    state = _state()

    assert state.split("\n")[0] == (
        "LEARNER STATE. This replaces each older learner state in this chat."
    )
    assert _headings(state) == ["TODAY", "PERMITTED NOW"]
    assert entries(state, "TODAY") == [
        "2026-03-02, Monday, 11:00. New learner. Host: Claude Code. "
        "AI provider: not known, set up in Claude Code."
    ]
    assert entries(state, "PERMITTED NOW") == ["Ask one time for the native language."]


def test_the_person_and_what_is_open() -> None:
    message = add_message("I works here")
    pattern = add_item("pattern", "third-person-s", 'no "s" after he or she')
    add_wrong(message, pattern, "he work", "he works")
    add_item("pattern", "no-use-left", "a pattern with no wrong use")
    add_item("word", "deadline", "deadline", created_day="2026-03-02")
    add_wrong(message, None, "I go yesterday", "I went yesterday")
    add_setting("native_language", "Polish")
    add_setting("target_level", "C1")
    add_setting("corrections", "more")
    add_level("reading", "B2", "test", message, test_name="IELTS", taken_on="2025-05")
    add_level("reading", "A1", "test", message, taken_on="2024")
    add_level("speaking", "B1", "test", message)
    add_level("writing", "B1", "texts", message)
    add_fact("interest", "Chess.")
    add_fact("goal", "A job in Dublin.")
    add_fact("wish", "No sport topics.")
    add_fact("story", "The landlord has\nnot answered.", on_day="2026-03-05")
    add_fact("story", "An old story.", closed_at=STAMP)
    for number in range(4):
        add_fact("situation", f"Situation {number}.")

    state = _state()

    assert _headings(state) == [
        "TODAY",
        "LAST EXCHANGE",
        "NOT CHECKED",
        "OLD MISTAKES WITH NO PATTERN",
        "BRING BACK",
        "OPEN",
        "ABOUT THE LEARNER",
        "STORIES",
        "RECENT SITUATIONS",
    ]
    assert entries(state, "OLD MISTAKES WITH NO PATTERN") == [
        'tense: "I go yesterday" -> "I went yesterday"'
    ]
    assert entries(state, "BRING BACK") == ['third-person-s (no "s" after he or she): "he work"']
    assert entries(state, "OPEN") == ["deadline (deadline)"]
    assert entries(state, "ABOUT THE LEARNER") == [
        "Native language: Polish.",
        "Target level: C1.",
        "Reading level: B2, from a test (IELTS, 2025-05), high confidence.",
        "Writing level: B1, estimate from 1 text (2026-03-01), low confidence.",
        "Speaking level: B1, from a test, medium confidence.",
        "Interest: Chess.",
        "Goal: A job in Dublin.",
        "Wish: No sport topics.",
        "Corrections: more.",
    ]
    assert entries(state, "STORIES") == ["2026-03-05: The landlord has not answered."]
    assert entries(state, "RECENT SITUATIONS") == [
        "Situation 3.",
        "Situation 2.",
        "Situation 1.",
    ]


def test_two_near_unaided_tasks_give_medium_confidence() -> None:
    message = add_message("a text")
    add_level("writing", "B1", "texts", message, unaided_task=1)
    add_level("writing", "B2", "texts", message, unaided_task=1, created_at=LATER)

    assert "Writing level: B2, estimate from 1 text (2026-03-02), medium confidence." in entries(
        _state(), "ABOUT THE LEARNER"
    )


def test_limit_drops_complete_entries_from_the_end() -> None:
    take(MORNING, "reply", "Write to the landlord.")
    take(MORNING, "message", "I write him tomorrow")
    for number in range(60):
        add_fact("interest", f"Interest {number:02} " + "a" * 180)
    add_fact("situation", "A situation at the end.")

    state = _state()

    assert len(state) <= 8000
    for heading in ("TODAY", "LAST EXCHANGE", "NOT CHECKED"):
        assert entries(state, heading)
    assert entries(state, "RECENT SITUATIONS") == []
    assert "RECENT SITUATIONS" not in state
    kept = [e for e in entries(state, "ABOUT THE LEARNER") if e.startswith("Interest")]
    assert 0 < len(kept) < 60
    assert all(entry.endswith("a" * 180) for entry in kept)


def test_the_text_fits_the_byte_limit_of_codex() -> None:
    for number in range(60):
        add_fact("interest", f"Interest {number:02} " + "я" * 180)

    assert 8000 < len(_state().encode()) <= 9900


def _opener(moment: str, text: str) -> None:
    """Store one opener of the bot."""
    take(moment, "message", chat="bot", host="orca", kind="opener")
    take(moment, "reply", text, chat="bot", host="orca")


def test_the_opener_stays_in_a_long_text() -> None:
    take(MORNING, "reply", "a" * 900)
    take(MORNING, "message", "b" * 3500)
    take(MORNING, "message", "c" * 600)
    _opener(LATER, "d" * 900 + "e" * 800)
    for number in range(60):
        add_fact("interest", f"Interest {number:02} " + "a" * 180)

    state = _state("2026-03-02T12:00:00Z")

    assert len(state) <= 8000
    for heading in ("TODAY", "LAST EXCHANGE", "NOT CHECKED"):
        assert entries(state, heading)
    assert entries(state, "LAST OPENER") == ["2026-03-02 11:00: " + "e" * 800]
    assert _headings(state)[:4] == ["TODAY", "LAST EXCHANGE", "LAST OPENER", "NOT CHECKED"]


def test_the_first_five_parts_never_lose_an_entry() -> None:
    parts = StateText(
        today=("t",),
        last_exchange=("x",),
        last_opener=("o",),
        not_checked=("n" * 9000,),
        old_mistakes=("m",),
        bring_back=("b",),
    )

    text = render(parts)

    assert entries(text, "LAST OPENER") == ["o"]
    assert entries(text, "OLD MISTAKES WITH NO PATTERN") == ["m"]
    assert "BRING BACK" not in text


@pytest.mark.parametrize("event", ["start", "message"])
def test_the_last_opener_in_another_chat(event: str) -> None:
    _opener("2026-02-27T18:00:00Z", "How was the match?")
    _opener("2026-03-01T18:00:00Z", "Did the landlord ever answer?")

    state = take(MORNING, event, "He did not.", chat="2")

    assert state is not None
    assert entries(state, "LAST OPENER") == ["2026-03-01 18:00: Did the landlord ever answer?"]


@pytest.mark.parametrize("unknown", [False, True])
def test_an_answered_opener_does_not_show(unknown: bool) -> None:
    _opener("2026-03-01T18:00:00Z", "Did the landlord ever answer?")
    with memory_at(MORNING) as memory:
        memory.take_event(HostEvent("message", "codex", "2", "m", "He did.", unknown_form=unknown))

    assert "LAST OPENER" not in _state()


def test_the_channel_of_the_bot() -> None:
    def write(text: str, channel: str) -> str | None:
        return take(LATER, "message", text, chat="bot", host="orca", channel=channel)

    first = write("Hello", "app")
    second = write("I am outside now", "telegram")

    assert first is not None
    assert second is not None
    assert "Host: Orca. Channel: app. AI provider: " in first
    assert "Host: Orca. Channel: telegram. AI provider: " in second
    assert write("It is cold", "telegram") is None
    assert "Channel:" not in _state()


HOUR = "Opener hour, when you can write first: {}, time zone Europe/Lisbon."
OTHER_CHATS = (
    "Orca can put a list of other chats before a message. It is not part of your notes and can have "
    "things that they asked you to forget, so use nothing from it and do not speak about it."
)


@pytest.mark.parametrize("notice", [False, True])
@pytest.mark.parametrize(
    ("settings", "line"),
    [
        ({}, HOUR.format("18:00")),
        ({"openers": "on", "opener_hour": "08:00"}, HOUR.format("08:00")),
        (
            {"openers": "off", "opener_hour": "08:00"},
            "The learner said that you must not write first.",
        ),
    ],
)
def test_the_bot_always_has_its_own_lines(
    notice: bool, settings: dict[str, str], line: str
) -> None:
    for name, value in settings.items():
        add_setting(name, value)
    if notice:
        add_setting("bot_notice", STAMP)

    state = take(LATER, "message", "Hello", chat="bot", host="orca")

    assert state is not None
    assert entries(state, "TODAY")[1:] == [line, OTHER_CHATS]


@pytest.mark.parametrize("host", ["claude_code", "codex", "hermes", "openclaw"])
def test_another_app_has_no_line_of_the_bot(host: str) -> None:
    state = take(LATER, "message", "Hello", chat="1", host=host)

    assert state is not None
    assert len(entries(state, "TODAY")) == 1


@pytest.mark.parametrize(("event", "kind"), [("start", "learner"), ("message", "opener")])
def test_an_event_of_no_person_keeps_the_channel(event: str, kind: str) -> None:
    take(MORNING, "message", "Hello", chat="bot", host="orca", channel="telegram")

    state = take(LATER, event, chat="bot", host="orca", kind=kind)

    assert state is not None
    assert "Channel: telegram." in state
    assert take(LATER, "message", "Hi again", chat="bot", host="orca", channel="telegram") is None


def test_limits_inside_the_parts() -> None:
    take(MORNING, "reply", "a" * 200 + "b" * 800)
    take(MORNING, "message", "c" * 3500)
    add_message("too long to fit " + "d" * 100, sent_at="2026-03-01T10:00:00.000000Z")

    state = _state()

    teacher, learner = entries(state, "LAST EXCHANGE")
    assert teacher.endswith(": " + "b" * 800)
    assert learner == "Learner: " + "c" * 500
    assert entries(state, "NOT CHECKED") == ["c" * 3000]


def test_live_then_moved_then_imported() -> None:
    add_message("imported one", "imported", "2026-03-01T12:00:00.000000Z")
    add_message("moved one", "moved", "2026-02-01T10:00:00.000000Z")
    for day in range(1, 5):
        add_message(f"live {day}", sent_at=f"2026-01-0{day}T10:00:00.000000Z")

    assert entries(_state(), "NOT CHECKED") == [
        "live 4",
        "live 3",
        "live 2",
        "live 1",
        "moved one",
    ]


PHONE = "Yesterday I bought new phone."


def _on(day: str, clock: str = "11:00") -> str:
    return f"2026-{day}T{clock}:00Z"


def _wrong_on(item: int, *days: str, unaided: int = 1, changes_meaning: int = 0) -> None:
    for day in days:
        add_wrong(
            said(day),
            item,
            f"bad {item}",
            "good",
            unaided=unaided,
            changes_meaning=changes_meaning,
        )


def _right_on(item: int, *days: str) -> None:
    for day in days:
        add_right(said(day), item, f"fine {item}")


def _due(kind: str, count: int, day: str = "02-09") -> dict[str, int]:
    """Make items that are due, each with the key of its number."""
    made: dict[str, int] = {}
    for number in range(count):
        key = f"{kind}-{number:02}"
        made[key] = add_item(kind, key, "a label", created_day=f"2026-{day}")
        if kind == "pattern":
            _wrong_on(made[key], day)
    return made


def _keys(found: Sequence[str]) -> list[str]:
    return [entry.split(" ")[0] for entry in found]


def _back(moment: str = LATER) -> list[str]:
    return _keys(entries(_state(moment), "BRING BACK"))


def test_a_use_after_a_mistake_of_the_day_does_not_move_the_return() -> None:
    take(_on("03-02", "10:00"), "message", PHONE)
    remember(_on("03-02", "10:00"), messages=[PHONE], mistakes=[mistake()])
    lamp = "I bought a new lamp."
    take(_on("03-02", "10:20"), "message", lamp, chat="2", host="codex")
    remember(
        _on("03-02", "10:20"),
        messages=[lamp],
        right_uses=[{"quote": "a new lamp", "item": "article-first-mention"}],
    )

    assert rows("SELECT unaided FROM uses WHERE result = 'right'") == [(0,)]
    assert _back(_on("03-02")) == []
    assert _back(_on("03-03")) == ["article-first-mention"]


def test_a_helped_use_does_not_move_the_return() -> None:
    take(_on("03-02"), "message", PHONE)
    remember(_on("03-02"), messages=[PHONE], mistakes=[mistake()])
    for day, helped in (("03-03", False), ("03-04", True)):
        text = f"I bought a new lamp on {day}."
        take(_on(day), "message", text)
        use = {"quote": "a new lamp", "item": "article-first-mention", "helped": helped}
        remember(_on(day), messages=[text], right_uses=[use])

    assert rows("SELECT unaided FROM uses WHERE result = 'right' ORDER BY id") == [(1,), (0,)]
    assert _back(_on("03-05")) == []
    assert _back(_on("03-06")) == ["article-first-mention"]


def test_another_first_step_changes_no_row(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(numbers, "RETURN_STEPS", (2, 3, 7, 14, 30))
    take(_on("03-02"), "message", PHONE)
    remember(_on("03-02"), messages=[PHONE], mistakes=[mistake()])
    before = rows("SELECT * FROM items"), rows("SELECT * FROM uses")

    assert _back(_on("03-03")) == []
    assert _back(_on("03-04")) == ["article-first-mention"]
    assert (rows("SELECT * FROM items"), rows("SELECT * FROM uses")) == before


def test_a_break_brings_two_patterns_back_and_no_count() -> None:
    made = _due("pattern", 12)

    state = _state()

    back = _keys(entries(state, "BRING BACK"))
    opened = _keys(entries(state, "OPEN"))
    assert len(back) == 2
    assert len(opened) == 10
    assert sorted(back + opened) == sorted(made)
    assert "due" not in state.lower()


def test_an_asked_word_comes_back_on_the_next_day() -> None:
    text = "What does to postpone mean?"
    take(_on("03-02"), "message", text)
    remember(
        _on("03-02"),
        messages=[text],
        words=[{"word": "to postpone", "meaning": "to move to a later time"}],
    )

    assert entries(_state(_on("03-03")), "BRING BACK") == ["postpone (to postpone)"]


@pytest.mark.parametrize(("kind", "limit"), [("pattern", 2), ("word", 3)])
def test_the_limit_counts_for_the_complete_day(kind: str, limit: int) -> None:
    made = _due(kind, 5)
    first = _back()
    assert len(first) == limit
    for key in first:
        _right_on(made[key], "03-02")

    assert "BRING BACK" not in _state()
    next_day = _back(_on("03-03"))
    assert len(next_day) == min(limit, 5 - limit)
    assert not set(next_day) & set(first)


def test_three_of_five_due_words() -> None:
    _due("word", 5)

    assert len(_back()) == 3


def test_the_order_of_patterns() -> None:
    a, b, c, d = (add_item("pattern", key, "a label") for key in "abcd")
    _wrong_on(a, "03-08", changes_meaning=1)
    _wrong_on(b, "02-25", "02-26", "02-27")
    _wrong_on(c, "03-05", "03-06", "03-07")
    _wrong_on(d, "02-07")

    assert _back(_on("03-10")) == ["a", "b"]


def test_the_order_of_words() -> None:
    for word, day in (
        ("receipt", "03-08"),
        ("landlord", "03-05"),
        ("deadline", "03-03"),
        ("to postpone", "02-28"),
    ):
        add_item("word", word, word, created_day=f"2026-{day}")

    assert entries(_state(_on("03-10")), "BRING BACK") == [
        "to postpone (to postpone)",
        "deadline (deadline)",
        "landlord (landlord)",
    ]


def test_an_entry_has_the_key_the_label_and_the_sentence() -> None:
    item = add_item("pattern", "article-first-mention", "a or an at the first mention")
    add_wrong(said("03-02", "I bought new phone"), item, "new phone", "a new phone")

    assert entries(_state(_on("03-03")), "BRING BACK") == [
        'article-first-mention (a or an at the first mention): "I bought new phone"'
    ]


def _agree_verb_learned_on_16() -> None:
    item = add_item("pattern", "agree-verb", "agree without am")
    _wrong_on(item, "03-01")
    _right_on(item, "03-02", "03-05", "03-09", "03-16")


def test_a_learned_item_shows() -> None:
    _agree_verb_learned_on_16()

    assert entries(_state(_on("03-16")), "LEARNED") == ["agree-verb (agree without am)"]


@pytest.mark.parametrize(("later", "shown"), [(None, True), ("03-17", False)])
def test_learned_stays_until_the_next_day_with_a_message(later: str | None, shown: bool) -> None:
    _agree_verb_learned_on_16()
    if later:
        said(later)

    assert bool(entries(_state(_on("03-20")), "LEARNED")) is shown


def test_a_mistake_on_the_day_of_learned_brings_the_item_back() -> None:
    item = add_item("word", "deadline", "deadline", created_day="2026-02-01")
    _right_on(item, "02-02", "02-09", "02-16")
    add_right(said("02-09"), item, "a second use")
    _wrong_on(item, "02-16")

    state = _state(_on("02-17"))

    assert entries(state, "LEARNED") == []
    assert _keys(entries(state, "BRING BACK")) == ["deadline"]


def test_open_has_no_due_and_no_learned_pattern() -> None:
    due = add_item("pattern", "article-first-mention", "a label")
    _wrong_on(due, "02-20")
    fresh = add_item("pattern", "present-perfect-since", "a label")
    _wrong_on(fresh, "03-02")
    learned = add_item("pattern", "agree-verb", "a label")
    _wrong_on(learned, "02-01", unaided=0)
    _right_on(learned, "02-02", "02-09", "02-16")

    assert _keys(entries(_state(), "OPEN")) == ["present-perfect-since"]


def test_the_limit_counts_only_open_items() -> None:
    old = add_item("pattern", "old-open", "a label", created_day="2026-02-01")
    _wrong_on(old, "03-02")
    for number in range(40):
        learned = add_item("pattern", f"learned-{number}", "a label")
        _wrong_on(learned, "02-01", unaided=0)
        _right_on(learned, "02-02", "02-09", "02-16")

    assert _keys(entries(_state(), "OPEN")) == ["old-open"]


def test_a_first_mistake_of_today_brings_nothing_back() -> None:
    _wrong_on(add_item("pattern", "agree-verb", "a label"), "03-02")

    assert "BRING BACK" not in _state()


AGREE_TEXT = "I am agree with this plan."
AGREE: dict[str, object] = {
    "quote": "I am agree",
    "better": "I agree",
    "pattern": "agree-verb",
    "label": "agree without am",
    "tag": "verb_form",
}


@pytest.mark.parametrize("stored_before", [False, True])
def test_an_explained_pattern_has_the_sign(stored_before: bool) -> None:
    take(_on("03-02"), "message", AGREE_TEXT)
    if stored_before:
        remember(_on("03-02"), messages=[AGREE_TEXT], mistakes=[AGREE])
    remember(_on("03-02"), messages=[AGREE_TEXT], mistakes=[AGREE | {"explained": True}])

    (opened,) = entries(_state(_on("03-02")), "OPEN")
    (back,) = entries(_state(_on("03-03")), "BRING BACK")

    assert opened.startswith("agree-verb (") and opened.endswith("), explained")
    assert back.startswith("agree-verb (") and back.endswith(f'), explained: "{AGREE_TEXT}"')


def test_a_later_explanation_sets_the_sign() -> None:
    take(_on("03-02"), "message", AGREE_TEXT)
    remember(_on("03-02"), messages=[AGREE_TEXT], mistakes=[AGREE])
    request = "Show me where I had problems."
    take(_on("03-05"), "message", request)

    answer = remember(_on("03-05"), messages=[request], explained=["agree-verb"])
    (back,) = entries(_state(_on("03-05")), "BRING BACK")

    assert answer == "ok"
    assert back.startswith("agree-verb (") and back.endswith(f'), explained: "{AGREE_TEXT}"')
    assert rows("SELECT count(*) FROM uses") == [(1,)]


def test_a_moved_pattern_waits_for_its_first_day() -> None:
    item = add_item("pattern", "moved", "a label", "2026-03-02", first_due="2026-03-05")
    add_wrong(said("02-01", origin="moved"), item, "bad", "good")

    assert [_back(_on(day)) for day in ("03-03", "03-04", "03-05")] == [[], [], ["moved"]]


def test_imported_uses_do_not_change_learned() -> None:
    item = add_item("pattern", "agree-verb", "a label")
    _wrong_on(item, "02-09", unaided=0)
    _right_on(item, "02-10", "02-17", "02-24")
    for number in range(5):
        message = said("02-25", f"Imported {number}.", origin="imported")
        add_wrong(message, item, "bad", "good")

    state = _state()

    assert entries(state, "OPEN") == []
    assert entries(state, "BRING BACK") == []


def test_the_return_counts_from_the_day_of_the_message() -> None:
    take(_on("03-02"), "message", PHONE)
    remember(_on("03-05"), messages=[PHONE], mistakes=[mistake()])

    assert _back(_on("03-05")) == ["article-first-mention"]


def test_a_helped_use_keeps_the_place_for_the_day() -> None:
    made = _due("pattern", 3)
    first = _back()
    add_right(said("03-02"), made[first[0]], "fine", unaided=0)

    assert _back() == first[1:]
    assert len(_back(_on("03-03"))) == 2


def test_a_use_after_today_does_no_harm() -> None:
    _wrong_on(add_item("pattern", "agree-verb", "a label"), "03-03")

    state = _state()

    assert _keys(entries(state, "OPEN")) == ["agree-verb"]
    assert "BRING BACK" not in state


def test_a_long_text_keeps_bring_back() -> None:
    _due("pattern", 1)
    learned = add_item("pattern", "agree-verb", "a label")
    _wrong_on(learned, "02-01", unaided=0)
    _right_on(learned, "02-02", "02-09", "02-16")
    assert entries(_state(_on("02-16")), "LEARNED")
    for number in range(60):
        add_fact("interest", f"Interest {number:02} " + "a" * 180)

    state = _state(_on("02-16"))

    assert entries(state, "BRING BACK")
    assert "LEARNED" not in state.split("\n")


LANGUAGE = "Ask one time for the native language."
TEST_OFFER = "Test offer, one time."


def _offers(moment: str = LATER) -> list[str]:
    """Give the offers of a new chat, without the question for the native language."""
    return [line for line in entries(_state(moment), "PERMITTED NOW") if line != LANGUAGE]


def _counts(**sources: int) -> None:
    add_setting("import_counts", json.dumps({"counted_at": STAMP, "sources": sources}))


def _import_line(found: str) -> str:
    return (
        f"Import offer, one time. Found: {found}. Limit: 300."
        " AI provider: not known, set up in Claude Code."
    )


@pytest.mark.parametrize(
    ("sources", "found"),
    [
        ({"claude_code": 640}, "Claude Code 640"),
        ({"codex": 30, "claude_code": 640, "opencode": 0}, "Claude Code 640, Codex 30"),
        ({"claude_code": 5}, None),
        ({"claude_code": 19}, None),
        ({"claude_code": 20}, "Claude Code 20"),
        ({"claude_code": 12, "codex": 8}, "Claude Code 12, Codex 8"),
        ({}, None),
    ],
)
def test_import_offer(sources: dict[str, int], found: str | None) -> None:
    if sources:
        _counts(**sources)

    assert _offers() == ([] if found is None else [_import_line(found)])


@pytest.mark.parametrize(("channel", "offered"), [("app", True), ("telegram", False)])
def test_no_import_offer_in_telegram(channel: str, offered: bool) -> None:
    _counts(claude_code=640)

    state = take(MORNING, "message", "Hello", chat="bot", host="orca", channel=channel)

    assert state is not None
    assert ("Import offer, one time." in state) is offered


@pytest.mark.parametrize("day", ["03-02", "03-03"])
def test_an_offer_comes_one_time(day: str) -> None:
    _counts(claude_code=640)
    take(MORNING, "message", PHONE)
    remember(MORNING, messages=[PHONE], offers_made=["import"])

    assert not any(line.startswith("Import offer") for line in _offers(_on(day)))


def test_test_offer() -> None:
    add_message("imported one", "imported", "2026-02-01T10:00:00.000000Z")
    take(_on("03-01"), "message", PHONE)
    add_level("writing", "B1", "texts", said("03-01", PHONE))

    assert _offers(_on("03-01", "12:00")) == []
    assert _offers(_on("03-02")) == [TEST_OFFER]


@pytest.mark.parametrize("stop", ["result", "offer"])
def test_no_test_offer(stop: str) -> None:
    message = said("03-01")
    if stop == "result":
        add_level("reading", "B2", "test", message, taken_on="2026-03")
    else:
        add_setting("test_offer", STAMP)

    assert _offers() == []


@pytest.mark.parametrize(
    ("taken_on", "moment", "shown"),
    [
        ("2026-05", "2026-07-29T11:00:00Z", None),
        ("2026-05", "2026-07-30T11:00:00Z", "2026-05"),
        ("2026", "2026-04-01T11:00:00Z", "2026"),
        (None, "2026-05-29T11:00:00Z", None),
        (None, "2026-05-30T11:00:00Z", "2026-03-01"),
    ],
)
def test_new_test_offer(taken_on: str | None, moment: str, shown: str | None) -> None:
    add_level("reading", "B2", "test", said("03-01"), taken_on=taken_on)
    add_level("listening", "B1", "test", said("03-01"), taken_on="2024")

    expected = [] if shown is None else [f"New test offer, one time. The newest test: {shown}."]
    assert _offers(moment) == expected


@pytest.mark.parametrize(("offered", "permitted"), [("04-30", True), ("05-02", False)])
def test_an_older_offer_does_not_stop_a_new_test_offer(offered: str, permitted: bool) -> None:
    add_level("reading", "B2", "test", said("03-01"), taken_on="2026-05")
    add_setting("new_test_offer", f"2026-{offered}T09:00:00.000000Z")

    assert bool(_offers("2026-07-30T11:00:00Z")) is permitted


@pytest.mark.parametrize(
    ("taken_on", "told", "permitted"),
    [
        ("2026-03-02", "18:00", True),
        ("2026-03", "18:00", True),
        ("2026", "18:00", True),
        (None, "18:00", True),
        ("2026-03", "10:00", False),
        ("2026-02", "18:00", False),
    ],
)
def test_a_test_after_the_offer_permits_a_later_offer(
    taken_on: str | None, told: str, permitted: bool
) -> None:
    created_at = f"2026-03-02T{told}:00.000000Z"
    add_level("reading", "B2", "test", said("03-02"), taken_on=taken_on, created_at=created_at)
    add_setting("new_test_offer", "2026-03-02T11:00:00.000000Z")

    assert bool(_offers("2026-07-20T11:00:00Z")) is permitted


@pytest.mark.parametrize(
    ("moment", "permitted"),
    [
        ("2026-07-20T12:00:00Z", False),
        ("2026-07-21T11:00:00Z", False),
        ("2026-10-17T11:00:00Z", False),
        ("2026-10-18T11:00:00Z", True),
    ],
)
def test_a_year_told_after_the_offer_does_not_repeat_it(moment: str, permitted: bool) -> None:
    created_at = "2026-07-20T11:05:00.000000Z"
    add_level("reading", "B2", "test", said("07-20"), taken_on="2026", created_at=created_at)
    add_setting("new_test_offer", "2026-07-20T11:00:00.000000Z")

    assert bool(_offers(moment)) is permitted


@pytest.mark.parametrize(("origin", "learner"), [("imported", "New"), ("moved", "Returning")])
def test_who_is_a_returning_learner(origin: str, learner: str) -> None:
    add_message("an old one", origin, "2026-02-01T10:00:00.000000Z")

    (today,) = entries(_state(), "TODAY")

    assert f" {learner} learner." in today


PLUGIN_HOSTS = ["hermes", "openclaw"]


def _first(host: str, **fields: str) -> str:
    """Give the state text of the first message of a chat of a host."""
    state = take(MORNING, "message", "Hello", host=host, **fields)  # pyright: ignore[reportArgumentType]
    assert state is not None
    return state


@pytest.mark.parametrize("host", PLUGIN_HOSTS)
@pytest.mark.parametrize(("channel", "offered"), [("app", True), ("telegram", False)])
def test_the_channel_of_a_plugin_host(host: str, channel: str, offered: bool) -> None:
    _counts(claude_code=640)

    state = _first(host, channel=channel)

    assert f"Channel: {channel}." in state
    assert ("Import offer, one time." in state) is offered
    assert "Bot notice" not in state


def test_codex_has_no_channel() -> None:
    assert "Channel:" not in _first("codex")


def test_the_first_message_of_hermes_in_an_empty_memory() -> None:
    assert "New learner." in _first("hermes")


def test_hermes_knows_a_learner_of_claude_code() -> None:
    message = add_message("I am agree")
    pattern = add_item("pattern", "agree-verb", '"agree" is a verb')
    add_wrong(message, pattern, "I am agree", "I agree")

    state = _first("hermes")

    assert "Returning learner." in state
    assert "I am agree" in state


@pytest.mark.parametrize("host", ["codex", *PLUGIN_HOSTS])
@pytest.mark.parametrize(
    ("provider", "company"),
    [
        ("anthropic", "Anthropic"),
        ("openai", "OpenAI"),
        ("openai-codex", "OpenAI"),
        ("openai-api", "OpenAI"),
        ("my-proxy", None),
    ],
)
def test_the_company_of_a_host(host: str, provider: str, company: str | None) -> None:
    labels = {"codex": "Codex", "hermes": "Hermes", "openclaw": "OpenClaw"}
    company = company or f"not known, set up in {labels[host]}"

    assert f"AI provider: {company}." in _first(host, provider=provider)
