from __future__ import annotations

from .conftest import entries, insert, rows, take

MORNING = "2026-03-02T10:00:00Z"
LATER = "2026-03-02T11:00:00Z"
STAMP = "2026-03-01T09:00:00.000000Z"


def _state() -> str:
    state = take(LATER, "start", chat="reader")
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


def _item(kind: str, key: str, label: str, created_day: str = "2026-03-01") -> int:
    return insert(
        "items",
        kind=kind,
        key=key,
        label=label,
        tag="articles" if kind == "pattern" else None,
        added_by="learner" if kind == "word" else None,
        created_day=created_day,
    )


def _wrong(message: int, item: int | None, quote: str, better: str) -> None:
    insert(
        "uses",
        item_id=item,
        message_id=message,
        result="wrong",
        quote=quote,
        better=better,
        unaided=0,
        old_tag=None if item else "tense",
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
        "OPEN",
        "ABOUT THE LEARNER",
        "STORIES",
        "RECENT SITUATIONS",
    ]
    assert entries(state, "OLD MISTAKES WITH NO PATTERN") == [
        'tense: "I go yesterday" -> "I went yesterday"'
    ]
    assert entries(state, "OPEN") == [
        "deadline (deadline)",
        'third-person-s (no "s" after he or she)',
    ]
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
