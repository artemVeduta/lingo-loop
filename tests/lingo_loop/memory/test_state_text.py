from __future__ import annotations

from collections.abc import Sequence

import pytest

from lingo_loop.memory import numbers

from .conftest import entries, insert, rows, take
from .test_remember import mistake, remember

MORNING = "2026-03-02T10:00:00Z"
LATER = "2026-03-02T11:00:00Z"
STAMP = "2026-03-01T09:00:00.000000Z"


def _state(moment: str = LATER) -> str:
    state = take(moment, "start", chat="reader")
    assert state is not None
    return state


def _headings(state: str) -> list[str]:
    return [line for line in state.split("\n")[1:] if not line.startswith("- ")]


def _message(text: str, origin: str = "live", sent_at: str = STAMP) -> int:
    found = rows("SELECT id FROM chats WHERE host_chat_id = 'made'")
    chat = (
        found[0][0]
        if found
        else insert("chats", host="claude_code", host_chat_id="made", changed_at=STAMP)
    )
    return insert(
        "messages",
        chat_id=chat,
        host_message_id=text,
        origin=origin,
        text=text,
        sent_at=sent_at,
        day=sent_at[:10],
    )


def _item(
    kind: str,
    key: str,
    label: str,
    created_day: str = "2026-03-01",
    first_due: str | None = None,
) -> int:
    return insert(
        "items",
        kind=kind,
        key=key,
        label=label,
        tag="articles" if kind == "pattern" else None,
        added_by="learner" if kind == "word" else None,
        created_day=created_day,
        first_due=first_due,
    )


def _wrong(
    message: int,
    item: int | None,
    quote: str,
    better: str,
    *,
    unaided: int = 0,
    changes_meaning: int = 0,
) -> None:
    insert(
        "uses",
        item_id=item,
        message_id=message,
        result="wrong",
        quote=quote,
        better=better,
        unaided=unaided,
        changes_meaning=changes_meaning,
        old_tag=None if item else "tense",
    )


def _right(message: int, item: int, quote: str, unaided: int = 1) -> None:
    insert(
        "uses",
        item_id=item,
        message_id=message,
        result="right",
        quote=quote,
        unaided=unaided,
    )


def _fact(kind: str, text: str, on_day: str | None = None, closed_at: str | None = None) -> None:
    insert("facts", kind=kind, text=text, on_day=on_day, created_at=STAMP, closed_at=closed_at)


def _level(skill: str, band: str, source: str, message: int, **values: object) -> None:
    insert(
        "levels",
        skill=skill,
        band=band,
        source=source,
        message_id=message,
        **{"created_at": STAMP, **values},
    )


def _setting(name: str, value: str) -> None:
    insert("settings", name=name, value=value, updated_at=STAMP)


def test_empty_memory() -> None:
    state = _state()

    assert state.split("\n")[0] == (
        "LEARNER STATE. This replaces each older learner state in this chat."
    )
    assert _headings(state) == ["TODAY", "PERMITTED NOW"]
    assert entries(state, "TODAY") == ["2026-03-02, Monday, 11:00. New learner. Host: Claude Code."]
    assert entries(state, "PERMITTED NOW") == ["Ask one time for the native language."]


def test_the_person_and_what_is_open() -> None:
    message = _message("I works here")
    pattern = _item("pattern", "third-person-s", 'no "s" after he or she')
    _wrong(message, pattern, "he work", "he works")
    _item("pattern", "no-use-left", "a pattern with no wrong use")
    _item("word", "deadline", "deadline", created_day="2026-03-02")
    _wrong(message, None, "I go yesterday", "I went yesterday")
    _setting("native_language", "Polish")
    _setting("target_level", "C1")
    _setting("corrections", "more")
    _level("reading", "B2", "test", message, test_name="IELTS", taken_on="2025-05")
    _level("reading", "A1", "test", message, taken_on="2024")
    _level("speaking", "B1", "test", message)
    _level("writing", "B1", "texts", message)
    _fact("interest", "Chess.")
    _fact("goal", "A job in Dublin.")
    _fact("wish", "No sport topics.")
    _fact("story", "The landlord has\nnot answered.", on_day="2026-03-05")
    _fact("story", "An old story.", closed_at=STAMP)
    for number in range(4):
        _fact("situation", f"Situation {number}.")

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
        "Writing level: B1, estimate from texts, low confidence.",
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
    message = _message("a text")
    _level("writing", "B1", "texts", message, unaided_task=1)
    _level("writing", "B2", "texts", message, unaided_task=1, created_at=LATER)

    assert "Writing level: B2, estimate from texts, medium confidence." in entries(
        _state(), "ABOUT THE LEARNER"
    )


def test_limit_drops_complete_entries_from_the_end() -> None:
    take(MORNING, "reply", "Write to the landlord.")
    take(MORNING, "message", "I write him tomorrow")
    for number in range(60):
        _fact("interest", f"Interest {number:02} " + "a" * 180)
    _fact("situation", "A situation at the end.")

    state = _state()

    assert len(state) <= 8000
    for heading in ("TODAY", "LAST EXCHANGE", "NOT CHECKED"):
        assert entries(state, heading)
    assert entries(state, "RECENT SITUATIONS") == []
    assert "RECENT SITUATIONS" not in state
    kept = [e for e in entries(state, "ABOUT THE LEARNER") if e.startswith("Interest")]
    assert 0 < len(kept) < 60
    assert all(entry.endswith("a" * 180) for entry in kept)


def test_limits_inside_the_parts() -> None:
    take(MORNING, "reply", "a" * 200 + "b" * 800)
    take(MORNING, "message", "c" * 3500)
    _message("too long to fit " + "d" * 100, sent_at="2026-03-01T10:00:00.000000Z")

    state = _state()

    teacher, learner = entries(state, "LAST EXCHANGE")
    assert teacher.endswith(": " + "b" * 800)
    assert learner == "Learner: " + "c" * 500
    assert entries(state, "NOT CHECKED") == ["c" * 3000]


def test_live_then_moved_then_imported() -> None:
    _message("imported one", "imported", "2026-03-01T12:00:00.000000Z")
    _message("moved one", "moved", "2026-02-01T10:00:00.000000Z")
    for day in range(1, 5):
        _message(f"live {day}", sent_at=f"2026-01-0{day}T10:00:00.000000Z")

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


def _said(day: str, text: str | None = None, origin: str = "live") -> int:
    """Make one message of a day, or give the one that was made for it."""
    text = text or f"A text of {day}."
    found = rows(f"SELECT id FROM messages WHERE host_message_id = '{text}'")
    if found:
        return int(str(found[0][0]))
    return _message(text, origin, f"2026-{day}T09:00:00.000000Z")


def _wrong_on(item: int, *days: str, unaided: int = 1, changes_meaning: int = 0) -> None:
    for day in days:
        _wrong(
            _said(day),
            item,
            f"bad {item}",
            "good",
            unaided=unaided,
            changes_meaning=changes_meaning,
        )


def _right_on(item: int, *days: str) -> None:
    for day in days:
        _right(_said(day), item, f"fine {item}")


def _due(kind: str, count: int, day: str = "02-09") -> dict[str, int]:
    """Make items that are due, each with the key of its number."""
    made: dict[str, int] = {}
    for number in range(count):
        key = f"{kind}-{number:02}"
        made[key] = _item(kind, key, "a label", created_day=f"2026-{day}")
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
    a, b, c, d = (_item("pattern", key, "a label") for key in "abcd")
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
        _item("word", word, word, created_day=f"2026-{day}")

    assert entries(_state(_on("03-10")), "BRING BACK") == [
        "to postpone (to postpone)",
        "deadline (deadline)",
        "landlord (landlord)",
    ]


def test_an_entry_has_the_key_the_label_and_the_sentence() -> None:
    item = _item("pattern", "article-first-mention", "a or an at the first mention")
    _wrong(_said("03-02", "I bought new phone"), item, "new phone", "a new phone")

    assert entries(_state(_on("03-03")), "BRING BACK") == [
        'article-first-mention (a or an at the first mention): "I bought new phone"'
    ]


def _agree_verb_learned_on_16() -> None:
    item = _item("pattern", "agree-verb", "agree without am")
    _wrong_on(item, "03-01")
    _right_on(item, "03-02", "03-05", "03-09", "03-16")


def test_a_learned_item_shows() -> None:
    _agree_verb_learned_on_16()

    assert entries(_state(_on("03-16")), "LEARNED") == ["agree-verb (agree without am)"]


@pytest.mark.parametrize(("later", "shown"), [(None, True), ("03-17", False)])
def test_learned_stays_until_the_next_day_with_a_message(later: str | None, shown: bool) -> None:
    _agree_verb_learned_on_16()
    if later:
        _said(later)

    assert bool(entries(_state(_on("03-20")), "LEARNED")) is shown


def test_open_has_no_due_and_no_learned_pattern() -> None:
    due = _item("pattern", "article-first-mention", "a label")
    _wrong_on(due, "02-20")
    fresh = _item("pattern", "present-perfect-since", "a label")
    _wrong_on(fresh, "03-02")
    learned = _item("pattern", "agree-verb", "a label")
    _wrong_on(learned, "02-01", unaided=0)
    _right_on(learned, "02-02", "02-09", "02-16")

    assert _keys(entries(_state(), "OPEN")) == ["present-perfect-since"]


def test_the_limit_counts_only_open_items() -> None:
    old = _item("pattern", "old-open", "a label", created_day="2026-02-01")
    _wrong_on(old, "03-02")
    for number in range(40):
        learned = _item("pattern", f"learned-{number}", "a label")
        _wrong_on(learned, "02-01", unaided=0)
        _right_on(learned, "02-02", "02-09", "02-16")

    assert _keys(entries(_state(), "OPEN")) == ["old-open"]


def test_a_first_mistake_of_today_brings_nothing_back() -> None:
    _wrong_on(_item("pattern", "agree-verb", "a label"), "03-02")

    assert "BRING BACK" not in _state()


@pytest.mark.parametrize("stored_before", [False, True])
def test_an_explained_pattern_has_the_sign(stored_before: bool) -> None:
    text = "I am agree with this plan."
    call: dict[str, object] = {"quote": "I am agree", "better": "I agree", "pattern": "agree-verb"}
    call |= {"label": "agree without am", "tag": "verb_form"}
    take(_on("03-02"), "message", text)
    if stored_before:
        remember(_on("03-02"), messages=[text], mistakes=[call])
    remember(_on("03-02"), messages=[text], mistakes=[call | {"explained": True}])

    (opened,) = entries(_state(_on("03-02")), "OPEN")
    (back,) = entries(_state(_on("03-03")), "BRING BACK")

    assert opened.startswith("agree-verb (") and opened.endswith("), explained")
    assert back.startswith("agree-verb (") and back.endswith(f'), explained: "{text}"')


def test_a_moved_pattern_waits_for_its_first_day() -> None:
    item = _item("pattern", "moved", "a label", "2026-03-02", first_due="2026-03-05")
    _wrong(_said("02-01", origin="moved"), item, "bad", "good")

    assert [_back(_on(day)) for day in ("03-03", "03-04", "03-05")] == [[], [], ["moved"]]


def test_imported_uses_do_not_change_learned() -> None:
    item = _item("pattern", "agree-verb", "a label")
    _wrong_on(item, "02-09", unaided=0)
    _right_on(item, "02-10", "02-17", "02-24")
    for number in range(5):
        message = _said("02-25", f"Imported {number}.", origin="imported")
        _wrong(message, item, "bad", "good")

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
    _right(_said("03-02"), made[first[0]], "fine", unaided=0)

    assert _back() == first[1:]
    assert len(_back(_on("03-03"))) == 2


def test_a_use_after_today_does_no_harm() -> None:
    _wrong_on(_item("pattern", "agree-verb", "a label"), "03-03")

    state = _state()

    assert _keys(entries(state, "OPEN")) == ["agree-verb"]
    assert "BRING BACK" not in state


def test_a_long_text_keeps_bring_back() -> None:
    _due("pattern", 1)
    learned = _item("pattern", "agree-verb", "a label")
    _wrong_on(learned, "02-01", unaided=0)
    _right_on(learned, "02-02", "02-09", "02-16")
    assert entries(_state(_on("02-16")), "LEARNED")
    for number in range(60):
        _fact("interest", f"Interest {number:02} " + "a" * 180)

    state = _state(_on("02-16"))

    assert entries(state, "BRING BACK")
    assert "LEARNED" not in state.split("\n")
