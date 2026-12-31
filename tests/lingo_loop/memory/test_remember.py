from __future__ import annotations

import multiprocessing
from datetime import UTC, datetime
from multiprocessing.synchronize import Barrier

import pytest
from pydantic import ValidationError

from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import (
    ErrorTag,
    FoundMessage,
    FoundSource,
    HostEvent,
    ImportCall,
    RememberCall,
    open_memory,
)

from .conftest import add_item, add_message, entries, insert, memory_at, rows, take

MORNING = "2026-03-02T10:00:00Z"
LATER = "2026-03-02T11:00:00Z"
NOON = "2026-03-02T12:00:00Z"
NEXT_DAY = "2026-03-03T10:00:00Z"
PHONE = "Yesterday I bought new phone."
NOT_STORED = "ok, but not stored:"


def remember(moment: str = LATER, **call: object) -> str:
    with memory_at(moment) as memory:
        return memory.remember(RememberCall.model_validate(call))


def mistake(quote: str = "new phone", **more: object) -> dict[str, object]:
    return {"quote": quote, "better": "better", "pattern": "article-first-mention"} | more


def tables() -> list[list[tuple[object, ...]]]:
    names = ("chats", "messages", "items", "uses", "facts", "levels", "settings")
    return [rows(f"SELECT * FROM {name}") for name in names]


def test_a_mistake_is_stored() -> None:
    take(MORNING, "message", PHONE)

    answer = remember(
        messages=["Yesterday I bought new phone"], mistakes=[mistake(better="a new phone")]
    )

    assert answer == "ok"
    assert rows("SELECT state FROM messages") == [("checked",)]
    assert rows(
        "SELECT result, quote, better, unaided, key, kind, tag FROM uses"
        " JOIN items ON items.id = item_id"
    ) == [("wrong", "new phone", "a new phone", 1, "article-first-mention", "pattern", "articles")]


def _signs() -> list[tuple[object, ...]]:
    return rows("SELECT kind, explained FROM items ORDER BY id")


@pytest.mark.parametrize(("more", "sign"), [({"explained": True}, 1), ({}, 0)])
def test_explained_is_stored(more: dict[str, object], sign: int) -> None:
    take(MORNING, "message", PHONE)
    remember(messages=[PHONE], words=[{"word": "phone"}])

    remember(messages=[PHONE], mistakes=[mistake(word="phone", **more)])

    assert _signs() == [("word", 0), ("pattern", sign)]


def test_the_same_mistake_can_get_the_sign() -> None:
    take(MORNING, "message", PHONE)
    remember(messages=[PHONE], mistakes=[mistake()])

    assert remember(NOON, messages=[PHONE], mistakes=[mistake(explained=True)]) == "ok"

    assert _signs() == [("pattern", 1)]
    assert rows("SELECT count(*) FROM uses") == [(1,)]


def test_the_sign_stays() -> None:
    take(MORNING, "message", PHONE)
    remember(messages=[PHONE], mistakes=[mistake(explained=True)])
    take(LATER, "message", "I saw cat.")

    remember(NOON, messages=["I saw cat."], mistakes=[mistake("saw cat", explained=False)])

    assert _signs() == [("pattern", 1)]
    assert rows("SELECT count(*) FROM uses") == [(2,)]


def _on_the_next_day(**more: object) -> str:
    take(NEXT_DAY, "message", "Show me my problems.")
    return remember(NEXT_DAY, messages=["Show me my problems."], mistakes=[mistake() | more])


@pytest.mark.parametrize(
    "more",
    [
        {},
        {"explained": True},
        {"explained": True, "quote": "saw cat"},
        {"explained": True, "pattern": "agree-verb", "label": "a label", "tag": "verb_form"},
    ],
)
def test_an_old_quote_is_refused(more: dict[str, object]) -> None:
    take(MORNING, "message", PHONE)
    remember(messages=[PHONE], mistakes=[mistake()])

    assert "the quote is in no message that this call names" in _on_the_next_day(**more)

    assert _signs() == [("pattern", 0)]
    assert rows("SELECT count(*) FROM uses") == [(1,)]


def test_the_same_call_twice() -> None:
    take(MORNING, "message", PHONE)
    call: dict[str, object] = {
        "messages": [PHONE],
        "mistakes": [mistake()],
        "facts": [{"kind": "story", "text": "bought a phone", "message": PHONE}],
        "words": [{"word": "bargain"}],
        "levels": [{"skill": "writing", "band": "B1", "source": "texts"}],
        "settings": [{"name": "corrections", "value": "more"}],
        "offers_made": ["language"],
    }
    assert remember(**call) == "ok"
    before = tables()

    assert remember(NOON, **call) == "ok"

    assert tables() == before
    assert [len(rows(f"SELECT * FROM {t}")) for t in ("uses", "items", "facts")] == [1, 2, 1]


def test_a_repeat_after_a_newer_message() -> None:
    take(MORNING, "message", "Yesterday I bought new phone.")
    call: dict[str, object] = {
        "messages": ["Yesterday I bought new phone"],
        "mistakes": [mistake()],
        "facts": [{"kind": "story", "text": "bought a phone", "message": PHONE}],
    }
    remember(**call)
    take(LATER, "message", "My brother wants new phone too.")

    assert remember(NOON, **call) == "ok"
    # A call with no message name must also find its stored quote.
    remember(NOON, messages=["My brother wants"])
    assert remember(NOON, mistakes=[mistake()]) == "ok"

    assert rows("SELECT message_id FROM uses") == [(1,)]
    assert rows("SELECT count(*) FROM facts") == [(1,)]


def test_the_newest_named_message_gets_the_quote() -> None:
    take(MORNING, "message", "I want new phone.")
    take(LATER, "message", "She has new phone too.")

    remember(messages=["I want", "She has"], mistakes=[mistake()])

    assert rows("SELECT message_id FROM uses") == [(2,)]


def test_a_bad_quote_leaves_the_good_entries() -> None:
    take(MORNING, "message", "I bought new phone and she go to office.")

    answer = remember(
        messages=["I bought new phone and"],
        mistakes=[
            mistake(),
            mistake("to office"),
            mistake("she go home", pattern="subject-verb-agreement"),
        ],
    )

    assert answer.split("\n")[0] == NOT_STORED
    assert len(answer.split("\n")) == 2
    assert "she go home" in answer
    assert rows("SELECT count(*) FROM uses") == [(2,)]
    assert rows("SELECT count(*) FROM items") == [(1,)]


def test_a_tag_outside_the_list() -> None:
    take(MORNING, "message", PHONE)

    answer = remember(
        messages=[PHONE], mistakes=[mistake(pattern="new-key", label="a label", tag="grammar")]
    )

    assert "grammar" in answer
    assert rows("SELECT count(*) FROM items") == [(0,)]
    assert rows("SELECT count(*) FROM uses") == [(0,)]


def test_a_new_pattern() -> None:
    take(MORNING, "message", "I live here since two years.")

    remember(
        messages=["I live here since two"],
        mistakes=[
            mistake(
                "since two years",
                pattern="Since for Duration",
                label="since or for with a period",
                tag="prepositions",
            )
        ],
    )

    assert rows("SELECT key, label, tag FROM items") == [
        ("since-for-duration", "since or for with a period", "prepositions")
    ]


def test_a_listed_pattern_keeps_its_label_and_tag() -> None:
    take(MORNING, "message", PHONE)

    remember(messages=[PHONE], mistakes=[mistake(label="other", tag="tense")])

    assert rows("SELECT label, tag FROM items") == [('no "a" or "an" for a new thing', "articles")]


def test_taken_back_removes_the_use_and_the_pattern() -> None:
    take(MORNING, "message", "I lost a key.")
    remember(messages=["I lost a key"], mistakes=[mistake("a key")])

    assert remember(taken_back=["A key"]) == "ok"

    assert rows("SELECT count(*) FROM uses") == [(0,)]
    assert rows("SELECT count(*) FROM items") == [(0,)]
    assert remember(taken_back=["a key"]).startswith(NOT_STORED)


def test_taken_back_removes_the_rows_of_the_pattern_and_of_the_word() -> None:
    old, new = "We postponed to do it.", "They postponed to do it."
    wrong = mistake("postponed to do", word="postpone")
    take(MORNING, "message", old)
    remember(messages=[old], words=[{"word": "postpone"}], mistakes=[wrong])
    take(NEXT_DAY, "message", new)
    remember(NEXT_DAY, messages=[new], mistakes=[wrong])

    assert remember(NEXT_DAY, taken_back=["postponed to do"]) == "ok"

    assert rows(
        "SELECT kind, uses.message_id FROM uses JOIN items ON items.id = item_id ORDER BY kind"
    ) == [
        ("pattern", 1),
        ("word", 1),
    ]
    assert remember(NEXT_DAY, taken_back=["postponed to do"]) == "ok"
    assert rows("SELECT * FROM uses") == []
    assert rows("SELECT kind FROM items") == [("word",)]


def test_a_message_in_another_script_tells_a_fact() -> None:
    story = "Искам нова работа в Лондон"
    take(MORNING, "message", story)

    answer = remember(
        messages=[story],
        facts=[{"kind": "goal", "text": "wants a new job in London", "message": story}],
        words=[{"word": "job"}],
        levels=[{"skill": "writing", "band": "B1", "source": "texts"}],
    )

    assert answer == "ok"
    assert rows("SELECT message_id FROM facts") == [(1,)]
    assert rows("SELECT message_id FROM items") == [(1,)]
    assert rows("SELECT message_id FROM levels") == [(1,)]
    assert rows("SELECT state FROM messages") == [("not_evidence",)]


def test_a_pasted_log_gives_no_mistake_and_no_right_use() -> None:
    log = "\n".join(f"2026-03-02 10:00:{n:02} ERROR the disk are full" for n in range(40))
    take(MORNING, "message", log)
    assert rows("SELECT state FROM messages") == [("not_evidence",)]

    answer = remember(
        messages=["removed"],
        words=[{"word": "disk"}],
        mistakes=[mistake("removed")],
        right_uses=[{"item": "disk", "quote": "removed"}],
    )

    assert answer.startswith(NOT_STORED)
    assert answer.count("the quote is in no message that this call names") == 2
    assert rows("SELECT * FROM uses") == []
    assert rows("SELECT state FROM messages") == [("not_evidence",)]


def test_an_unchecked_message_wins_over_one_that_is_not_evidence() -> None:
    take(MORNING, "message", "Лондон город")
    take(LATER, "message", "Лондон is big.")

    remember(messages=["Лондон"])

    assert rows("SELECT state FROM messages ORDER BY id") == [("not_evidence",), ("checked",)]


def test_an_old_day_does_not_change() -> None:
    take("2026-03-02T23:30:00Z", "message", "I can not sleep")

    remember(settings=[{"name": "time_zone", "value": "Asia/Tokyo"}])
    take("2026-03-02T23:30:00Z", "message", "I am awake")

    assert rows("SELECT day FROM messages ORDER BY id") == [("2026-03-02",), ("2026-03-03",)]


def test_a_time_zone_that_does_not_exist() -> None:
    answer = remember(
        settings=[
            {"name": "time_zone", "value": "Mars/Olympus"},
            {"name": "native_language", "value": "pl"},
            {"name": "target_level", "value": "Z9"},
        ]
    )

    assert "Mars/Olympus" in answer
    assert "Z9" in answer
    assert rows("SELECT name, value FROM settings ORDER BY name") == [
        ("native_language", "Polish"),
        ("time_zone", "Europe/Lisbon"),
    ]


def test_a_corrected_fact_changes_its_row() -> None:
    take(MORNING, "message", "The exam is in May.")
    remember(
        messages=["The exam is in May"],
        facts=[{"kind": "story", "text": "the exam is in May", "message": "The exam is in May"}],
    )
    take(LATER, "message", "No, it is in June.")
    call: dict[str, object] = {
        "messages": ["No, it is in June"],
        "facts": [
            {
                "kind": "story",
                "text": "the exam is in June",
                "on_day": "2026-06-10",
                "replaces": "The exam is in May!",
                "message": "No, it is in June",
            }
        ],
    }

    assert remember(NOON, **call) == "ok"
    assert remember(NOON, **call) == "ok"

    assert rows("SELECT text, on_day, message_id FROM facts") == [
        ("the exam is in June", "2026-06-10", 1)
    ]


def test_a_fact_that_names_no_message_of_the_call_is_not_stored() -> None:
    take(MORNING, "message", "My exam is in May.")
    told = {"kind": "goal", "message": "My exam is in May"}
    remember(messages=["My exam is in May"], facts=[told | {"text": "the exam is in May"}])
    take(LATER, "message", "I like tea.")
    other = {"kind": "goal", "message": "My exam is in May"}

    answer = remember(
        NOON,
        messages=["I like tea"],
        words=[{"word": "tea"}],
        facts=[
            {"kind": "interest", "text": "likes tea", "message": "I like tea"},
            other | {"text": "a new job"},
            other | {"text": "the exam is in June", "replaces": "the exam is in May"},
            other | {"text": "the exam is in May", "on_day": "2026-05-10"},
        ],
    )

    reason = "its message is not one that this call names"
    assert answer.split("\n") == [
        NOT_STORED,
        f"- a new job: {reason}",
        f"- the exam is in June: {reason}",
        f"- the exam is in May: {reason}",
    ]
    assert rows("SELECT text, on_day, message_id FROM facts ORDER BY id") == [
        ("the exam is in May", None, 1),
        ("likes tea", None, 2),
    ]
    assert rows("SELECT key FROM items") == [("tea",)]


def test_a_fact_that_fits_two_named_messages_gets_the_newest() -> None:
    take(MORNING, "message", "My neighbour has a dog.")
    take(LATER, "message", "My neighbour has a cat.")

    remember(
        messages=["My neighbour has a dog", "My neighbour has a cat"],
        facts=[{"kind": "story", "text": "a pet", "message": "My neighbour has a"}],
    )

    assert rows("SELECT message_id FROM facts") == [(2,)]


def test_a_fact_name_fits_one_text_that_contains_it() -> None:
    take(MORNING, "message", "I like tea.")
    remember(
        messages=["I like tea"],
        facts=[
            {"kind": "interest", "text": "likes green tea", "message": "I like tea"},
            {"kind": "interest", "text": "likes black tea", "message": "I like tea"},
        ],
    )

    assert remember(closed=["tea"]).startswith(NOT_STORED)
    assert remember(closed=["green"]) == "ok"
    assert remember(NOON, closed=["green"]) == "ok"

    assert rows("SELECT text FROM facts WHERE closed_at IS NULL") == [("likes black tea",)]


def test_a_bad_fact_is_named() -> None:
    take(MORNING, "message", "I like tea.")

    told = {"message": "I like tea"}

    answer = remember(
        messages=["I like tea"],
        facts=[
            {"kind": "interest", "text": "x" * 201} | told,
            {"kind": "story", "text": "a trip", "on_day": "soon"} | told,
            {"kind": "story", "text": "\ud800 trip"} | told,
        ],
    )

    assert len(answer.split("\n")) == 3
    assert rows("SELECT text FROM facts") == [("? trip",)]


def test_an_entry_with_no_message() -> None:
    answer = remember(
        facts=[{"kind": "goal", "text": "a new job", "message": "I want a new job"}],
        words=[{"word": "bargain"}],
        levels=[{"skill": "writing", "band": "B1", "source": "texts"}],
    )

    assert len(answer.split("\n")) == 4
    assert rows("SELECT count(*) FROM items") == [(0,)]


def test_the_input_refuses_a_wrong_shape() -> None:
    for wrong in (
        {"mood": []},
        {"messages": "one"},
        {"offers_made": ["lesson"]},
        {"batches": ["1"]},
    ):
        with pytest.raises(ValidationError):
            RememberCall.model_validate(wrong)

    schema = RememberCall.model_json_schema()["$defs"]
    old = schema["OldMistake"]["properties"]
    # The old tag finds a stored row, so it can be each text.
    assert "enum" not in old["tag"]
    assert old["pattern_tag"]["anyOf"][0]["enum"] == [tag.value for tag in ErrorTag]


def test_the_same_level_twice() -> None:
    take(MORNING, "message", "Here is my essay.")
    level = {"skill": "writing", "band": "B1", "source": "texts"}

    remember(levels=[level])
    remember(NOON, levels=[level])

    assert rows("SELECT skill, band, source FROM levels") == [("writing", "B1", "texts")]


def test_levels_from_texts_are_for_writing_only() -> None:
    take(MORNING, "message", "Here is my essay.")

    answer = remember(
        levels=[
            {"skill": "speaking", "band": "B1", "source": "texts"},
            {"skill": "writing", "band": "B1", "source": "texts", "taken_on": "2026"},
            {"skill": "speaking", "band": "B2", "source": "test", "taken_on": "2026-13"},
            {"skill": "reading", "band": "C1", "source": "test", "taken_on": "2026-02"},
        ]
    )

    assert len(answer.split("\n")) == 4
    assert rows("SELECT skill, taken_on FROM levels") == [("reading", "2026-02")]


def test_a_word_has_one_row() -> None:
    take(MORNING, "message", "What is postpone?")
    remember(words=[{"word": "postpone"}])

    assert remember(words=[{"word": "To postpone", "meaning": "to do it later"}]) == "ok"

    assert rows("SELECT key, label, meaning, added_by, message_id, first_due FROM items") == [
        ("postpone", "postpone", "to do it later", "learner", 1, None)
    ]


def test_a_fourth_word_of_the_teacher() -> None:
    take(MORNING, "message", "Give me some words.")
    remember(words=[{"word": w, "asked": False} for w in ("one", "two", "three")])

    answer = remember(words=[{"word": "deadline", "asked": False}])

    assert answer.startswith(NOT_STORED)
    assert "deadline" in answer
    assert rows("SELECT count(*) FROM items WHERE key = 'deadline'") == [(0,)]
    assert remember(words=[{"word": "deadline"}]) == "ok"


def test_another_chat_gets_a_new_state() -> None:
    take(MORNING, "start")
    take(LATER, "message", PHONE, chat="2")
    remember(NOON, messages=[PHONE], mistakes=[mistake()])

    state = take("2026-03-02T12:10:00Z", "message", "More")

    assert state is not None
    assert any("article-first-mention" in entry for entry in entries(state, "OPEN"))


def test_the_change_belongs_to_the_chat_of_the_newest_live_message() -> None:
    take(MORNING, "message", PHONE)
    take(LATER, "start", chat="2")

    remember(NOON, messages=[PHONE], mistakes=[mistake()])
    state = take("2026-03-02T12:10:00Z", "message", "More", chat="2")

    assert state is not None
    assert any("article-first-mention" in entry for entry in entries(state, "OPEN"))


def test_first_words_that_fit_no_message() -> None:
    take(MORNING, "message", "I have new laptop")

    answer = remember(messages=["Yesterday the projector stop working"])

    assert answer.startswith(NOT_STORED)
    assert "Yesterday the projector stop working" in answer
    assert rows("SELECT state FROM messages") == [("unchecked",)]


def test_first_words_after_a_removed_paste() -> None:
    paste = "\n".join(f"line {number}" for number in range(12))
    take(MORNING, "message", f"{paste}\n\nWhy it don’t work?")

    assert remember(messages=["why IT don't work"]) == "ok"

    assert rows("SELECT state FROM messages") == [("checked",)]


def test_each_entry_checks_the_oldest_message() -> None:
    take(MORNING, "message", "I am agree.", message_id="a")
    take(LATER, "message", "I am agree.", message_id="b")

    remember(messages=["I am agree"])

    assert rows("SELECT state FROM messages ORDER BY id") == [("checked",), ("unchecked",)]


def test_the_second_mistake_of_a_day_is_not_unaided() -> None:
    take(MORNING, "message", "I bought new phone.")
    remember(messages=["I bought new phone"], mistakes=[mistake()])
    take(NOON, "message", "I want new case.")
    take(NEXT_DAY, "message", "I have new plan.")

    remember(NOON, messages=["I want new case"], mistakes=[mistake("new case")])
    remember(NEXT_DAY, messages=["I have new plan"], mistakes=[mistake("new plan", helped=True)])

    assert rows("SELECT unaided FROM uses ORDER BY id") == [(1,), (0,), (0,)]


def test_a_right_use_of_a_form_that_is_not_open() -> None:
    take(MORNING, "message", "I bought new phone. Please postpone it.")
    remember(mistakes=[mistake()], messages=["I bought new phone"], words=[{"word": "postpone"}])
    take(NEXT_DAY, "message", "I see a dog, postpone the walk.")

    answer = remember(
        NEXT_DAY,
        messages=["I see a dog"],
        right_uses=[
            {"quote": "a dog", "item": "article-first-mention"},
            {"quote": "postpone the walk", "item": "To postpone", "helped": True},
            {"quote": "I see", "item": "subject-verb-agreement"},
        ],
    )

    assert answer.startswith(NOT_STORED)
    assert "I see" in answer
    assert len(answer.split("\n")) == 2
    assert rows("SELECT quote, unaided FROM uses WHERE result = 'right' ORDER BY id") == [
        ("a dog", 1),
        ("postpone the walk", 0),
    ]


def test_a_wrong_use_of_a_saved_word() -> None:
    take(MORNING, "message", "We postponed to do it.")

    remember(
        messages=["We postponed to do it"],
        mistakes=[
            mistake(
                "postponed to do",
                pattern="gerund-after-verb",
                word="To postpone",
                label="-ing after a verb",
                tag="verb_form",
            )
        ],
        words=[{"word": "postpone"}],
    )
    answer = remember(mistakes=[mistake("do it", word="unsaved")])

    assert rows(
        "SELECT kind, count(*) FROM uses JOIN items ON items.id = item_id GROUP BY kind"
    ) == [("pattern", 2), ("word", 1)]
    assert "unsaved" in answer


def test_a_quote_of_a_message_that_the_call_does_not_name() -> None:
    take(MORNING, "message", PHONE)
    assert remember(mistakes=[mistake()]).startswith(NOT_STORED)

    remember(messages=[PHONE])
    assert remember(NEXT_DAY, mistakes=[mistake()]).startswith(NOT_STORED)
    assert remember(NOON, mistakes=[mistake()]) == "ok"

    assert rows("SELECT message_id FROM uses") == [(1,)]


def test_old_mistakes_get_a_pattern() -> None:
    chat = insert("chats", host="old_lingo_loop", host_chat_id="old", changed_at=MORNING)
    for number in (1, 2):
        message = insert(
            "messages",
            chat_id=chat,
            host_message_id=str(number),
            origin="moved",
            state="checked",
            text="I bought new phone.",
            sent_at=MORNING,
            day="2026-03-01",
        )
        insert(
            "uses",
            message_id=message,
            result="wrong",
            quote="new phone",
            unaided=0,
            old_tag="articles",
        )
    call: dict[str, object] = {
        "old_mistakes": [
            {"tag": "articles", "quote": "New phone", "pattern": "article-first-mention"}
        ]
    }

    assert remember(**call) == "ok"
    assert remember(**call) == "ok"

    assert rows("SELECT key, first_due, message_id FROM items") == [
        ("article-first-mention", "2026-03-03", None)
    ]
    assert rows("SELECT count(*) FROM uses JOIN items ON items.id = item_id") == [(2,)]
    assert remember(
        old_mistakes=[{"tag": "tense", "quote": "nothing", "pattern": "article-first-mention"}]
    ).startswith(NOT_STORED)


def test_moved_messages_spread_their_new_items() -> None:
    chat = insert("chats", host="old_lingo_loop", host_chat_id="old", changed_at=MORNING)
    insert(
        "messages",
        chat_id=chat,
        host_message_id="1",
        origin="moved",
        text="alpha beta gamma delta",
        sent_at=MORNING,
        day="2026-03-01",
    )

    remember(
        messages=["alpha beta gamma delta"],
        words=[{"word": w} for w in ("alpha", "beta", "gamma", "delta")],
        right_uses=[{"quote": "alpha", "item": "alpha"}],
    )

    assert rows("SELECT first_due FROM items ORDER BY id") == [
        ("2026-03-03",),
        ("2026-03-03",),
        ("2026-03-03",),
        ("2026-03-04",),
    ]
    assert rows("SELECT unaided FROM uses") == [(0,)]


def _remember_at_the_barrier(folder: LearnerFolder, text: str, barrier: Barrier) -> None:
    with open_memory(folder) as memory:
        barrier.wait(timeout=30)
        memory.remember(
            RememberCall.model_validate({"messages": [text], "mistakes": [mistake(text)]})
        )


def test_two_calls_at_once() -> None:
    texts = ("new phone", "new laptop")
    for text in texts:
        take(MORNING, "message", text)
    context = multiprocessing.get_context("spawn")
    barrier = context.Barrier(2)
    calls = [
        context.Process(target=_remember_at_the_barrier, args=(current_folder(), text, barrier))
        for text in texts
    ]
    for process in calls:
        process.start()
    for process in calls:
        process.join(timeout=60)

    assert [process.exitcode for process in calls] == [0, 0]
    assert rows("SELECT count(*) FROM uses") == [(2,)]
    assert rows("SELECT count(*) FROM items") == [(1,)]


def _old_mistakes(*quotes: str, note: str | None = None) -> None:
    """Store moved mistakes with the tag "article", each in its own message."""
    chat = insert("chats", host="old_lingo_loop", host_chat_id="old", changed_at=MORNING)
    for number, quote in enumerate(quotes):
        message = insert(
            "messages",
            chat_id=chat,
            host_message_id=str(number),
            origin="moved",
            state="checked",
            text=quote,
            sent_at=MORNING,
            day="2026-03-01",
        )
        insert(
            "uses",
            message_id=message,
            result="wrong",
            quote=quote,
            unaided=0,
            old_tag="article",
            note=note,
        )


def _sort(quote: str) -> str:
    return remember(
        old_mistakes=[{"tag": "article", "quote": quote, "pattern": "article-first-mention"}]
    )


def test_an_old_mistake_with_a_cut_quote_gets_a_pattern() -> None:
    _old_mistakes("I bought new phone " * 200)
    state = take(LATER, "start")
    assert state is not None
    (entry,) = entries(state, "OLD MISTAKES WITH NO PATTERN")
    shown = entry.removeprefix('article: "')
    assert len(shown) < 3000

    assert _sort(shown) == "ok"

    assert rows("SELECT count(*) FROM uses WHERE item_id IS NOT NULL") == [(1,)]


def test_an_old_explanation_gives_no_sign() -> None:
    _old_mistakes("new phone", note="Use an article before the first mention.")

    assert _sort("new phone") == "ok"

    assert _signs() == [("pattern", 0)]


@pytest.mark.parametrize("quote", ["new phone", "..."])
def test_a_start_that_fits_two_old_mistakes_changes_nothing(quote: str) -> None:
    _old_mistakes("new phone in the shop", "new phone at home")

    assert "no old mistake has this tag and these words" in _sort(quote)

    assert rows("SELECT count(*) FROM uses WHERE item_id IS NOT NULL") == [(0,)]


def test_an_unchecked_message_wins_over_a_checked_one_that_starts_so() -> None:
    take(MORNING, "message", "Can you check this text for me please")
    remember(messages=["Can you check this text"])
    take(LATER, "message", "[removed]\nCan you check this text again, I have new version")

    answer = remember(
        NOON, messages=["Can you check this text"], mistakes=[mistake("have new version")]
    )

    assert answer == "ok"
    assert rows("SELECT state FROM messages") == [("checked",), ("checked",)]
    assert rows("SELECT message_id FROM uses") == [(2,)]


def test_a_right_use_of_a_word_that_looks_like_a_pattern() -> None:
    text = "I depend of him, so depend on me."
    take(MORNING, "message", text)

    answer = remember(
        messages=[text],
        mistakes=[
            mistake(
                "depend of him",
                pattern="depend-on",
                label="wrong preposition after depend",
                tag="prepositions",
            )
        ],
        words=[{"word": "depend on"}],
        right_uses=[
            {"quote": "depend on", "item": "depend on"},
            {"quote": "depend on me", "item": "depend-on"},
        ],
    )

    assert answer == "ok"
    assert rows(
        "SELECT kind, quote FROM uses JOIN items ON items.id = item_id"
        " WHERE result = 'right' ORDER BY uses.id"
    ) == [("word", "depend on"), ("pattern", "depend on me")]


@pytest.mark.parametrize("replaces", [None, "the exam is in spring"])
def test_a_known_fact_gets_its_new_date(replaces: str | None) -> None:
    take(MORNING, "message", "My exam is soon.")
    fact = {"kind": "situation", "message": "My exam is soon", "text": "the exam is soon"}
    spring = [fact | {"text": replaces}] if replaces else []
    remember(messages=["My exam is soon"], facts=[fact, *spring])

    answer = remember(
        NOON,
        messages=["My exam is soon"],
        facts=[fact | {"on_day": "2026-05-01", "replaces": replaces}],
    )

    assert answer == "ok"
    assert rows("SELECT text, on_day FROM facts WHERE closed_at IS NULL") == [
        ("the exam is soon", "2026-05-01")
    ]


def test_the_second_call_that_corrects_and_closes_a_fact() -> None:
    take(MORNING, "message", "My exam is soon.")
    fact = {"kind": "story", "message": "My exam is soon", "text": "the exam is soon"}
    remember(messages=["My exam is soon"], facts=[fact])
    take(LATER, "message", "It is over now.")
    call: dict[str, object] = {
        "messages": ["It is over now"],
        "facts": [
            {
                "kind": "story",
                "message": "It is over now",
                "text": "the exam is over",
                "replaces": "the exam is soon",
            }
        ],
        "closed": ["the exam is over"],
    }
    assert remember(NOON, **call) == "ok"
    before = rows("SELECT * FROM facts")

    assert remember(NOON, **call) == "ok"

    assert rows("SELECT * FROM facts") == before


def test_a_machine_message_owns_no_word() -> None:
    take(MORNING, "message", PHONE)
    with memory_at(LATER) as memory:
        memory.take_event(
            HostEvent("message", "claude_code", "1", "m", "<a-b>done</a-b>", unknown_form=True)
        )

    remember(NOON, words=[{"word": "bargain"}])

    assert rows("SELECT message_id FROM items") == [(1,)]


def test_a_repeat_leaves_a_new_message_that_only_holds_the_words() -> None:
    take(MORNING, "message", "I am tired")
    assert remember(messages=["I am tired"]) == "ok"
    take(LATER, "message", "Sorry, I am tired because I not slept")

    assert remember(NOON, messages=["I am tired"]) == "ok"

    assert rows("SELECT state FROM messages ORDER BY id") == [("checked",), ("unchecked",)]


PLAN = "I am agree with this plan today"
AGREE = mistake("I am agree", pattern="agree-verb", label="a label", tag="verb_form")


def _import_the_plan() -> None:
    """Store the plan as the imported message of batch 1."""
    take(MORNING, "message", "yes please")
    text = FoundMessage(PLAN, datetime(2026, 1, 5, 12, 0, tzinfo=UTC))
    with memory_at(MORNING) as memory:
        memory.import_messages(
            ImportCall(action="import", sources=["codex"], yes="yes please"),
            (FoundSource("codex", (text,)),),
            "claude_code",
            None,
        )


def test_a_batch_is_checked_and_owns_a_quote() -> None:
    _import_the_plan()

    assert remember(batches=[1], mistakes=[AGREE]) == "ok"

    assert rows("SELECT origin, unaided FROM uses JOIN messages ON messages.id = message_id") == [
        ("imported", 0)
    ]
    assert rows("SELECT state FROM messages WHERE batch = 1") == [("checked",)]
    before = tables()

    assert remember(NOON, batches=[1], mistakes=[AGREE]) == "ok"

    assert tables() == before


def test_a_batch_owns_no_fact_and_no_level() -> None:
    _import_the_plan()
    take(LATER, "message", PHONE)

    answer = remember(
        batches=[1],
        facts=[{"kind": "story", "text": "has a plan", "message": PLAN}],
        levels=[{"skill": "writing", "band": "B1", "source": "texts"}],
    )

    assert "its message is not one that this call names" in answer
    assert rows("SELECT text FROM levels JOIN messages ON messages.id = message_id") == [(PHONE,)]


def test_an_unknown_batch_is_refused() -> None:
    _import_the_plan()

    assert "batch 9" in remember(batches=[9])


def _next_days() -> list[list[str]]:
    """Give the keys that come back on each of the next days."""
    states = (take(f"2026-03-{day:02}T11:00:00Z", "start", chat="reader") for day in range(5, 15))
    return [[e.split(" ")[0] for e in entries(state or "", "BRING BACK")] for state in states]


def test_a_question_about_an_old_mistake_adds_no_use() -> None:
    take(MORNING, "message", PLAN)
    remember(messages=[PLAN], mistakes=[AGREE])
    question = 'Why is "I am agree" wrong?'
    moment = "2026-03-05T10:00:00Z"
    take(moment, "message", question)
    days = _next_days()
    uses = rows("SELECT * FROM uses")

    assert remember(moment, messages=[question], explained=["agree-verb"]) == "ok"

    assert rows("SELECT * FROM uses") == uses
    assert len(uses) == 1
    assert _signs() == [("pattern", 1)]
    assert _next_days() == days
    assert ["agree-verb"] in days


def test_an_unknown_explained_key_is_refused() -> None:
    take(MORNING, "message", PHONE)

    answer = remember(messages=[PHONE], mistakes=[mistake()], explained=["no-such-pattern"])

    assert answer.startswith(NOT_STORED)
    assert "no-such-pattern" in answer
    assert rows("SELECT count(*) FROM uses") == [(1,)]


def test_a_pattern_of_the_same_call_can_be_explained() -> None:
    take(MORNING, "message", PHONE)

    answer = remember(messages=[PHONE], mistakes=[mistake()], explained=["article-first-mention"])

    assert answer == "ok"
    assert _signs() == [("pattern", 1)]


def _offers() -> list[tuple[object, ...]]:
    return rows(
        "SELECT name, updated_at FROM settings WHERE name LIKE '%offer'"
        " OR name = 'language_question' ORDER BY name"
    )


def test_each_offer_is_stored() -> None:
    offers = ["import", "test", "new_test", "language"]

    assert remember(offers_made=offers) == "ok"
    first = _offers()

    assert [name for name, _ in first] == [
        "import_offer",
        "language_question",
        "new_test_offer",
        "test_offer",
    ]
    assert remember(NOON, offers_made=offers) == "ok"
    assert _offers() == first

    remember(NEXT_DAY, offers_made=["new_test"])

    assert dict(_offers())["new_test_offer"] == "2026-03-03T10:00:00.000000Z"


BEFORE = "2026-01-05T12:00:00.000000Z"


def _checked() -> list[tuple[object, ...]]:
    return rows("SELECT text FROM messages WHERE state = 'checked' ORDER BY id")


def test_a_short_live_message_goes_before_a_longer_imported_one() -> None:
    add_message("I agree, but why does it has two titles", "imported", BEFORE)
    add_item("pattern", "article-first-mention", "a label")
    take(MORNING, "message", "I agree")
    call: dict[str, object] = {
        "messages": ["I agree"],
        "right_uses": [{"item": "article-first-mention", "quote": "I agree"}],
    }

    assert remember(**call) == "ok"
    # The same call a second time must not take the imported message.
    assert remember(NOON, **call) == "ok"

    assert _checked() == [("I agree",)]
    assert rows("SELECT text, unaided FROM uses JOIN messages ON messages.id = message_id") == [
        ("I agree", 1)
    ]


def test_a_live_message_goes_before_an_imported_one_with_the_same_five_words() -> None:
    add_message("Can you please check the old one", "imported", BEFORE)
    take(MORNING, "message", "Can you please check the text what I writed")

    answer = remember(messages=["Can you please check the"], mistakes=[mistake("I writed")])

    assert answer == "ok"
    assert rows("SELECT text FROM uses JOIN messages ON messages.id = message_id") == [
        ("Can you please check the text what I writed",)
    ]


def test_the_newest_imported_message_is_checked_first() -> None:
    add_message("Can you please check the old one", "imported", BEFORE)
    add_message("Can you please check the new one", "imported")

    remember(messages=["Can you please check the"])

    assert _checked() == [("Can you please check the new one",)]


def test_a_moved_message_goes_before_an_imported_one() -> None:
    add_message("Can you please check the moved one", "moved", BEFORE)
    add_message("Can you please check the imported one", "imported")

    remember(messages=["Can you please check the"])

    assert _checked() == [("Can you please check the moved one",)]


def test_a_fact_of_a_short_name_belongs_to_the_complete_message() -> None:
    take(MORNING, "message", "I agree")
    take(LATER, "message", "I agree, but not today")

    remember(
        NOON,
        messages=["I agree", "I agree, but not today"],
        facts=[{"kind": "story", "text": "agrees", "message": "I agree"}],
    )

    sql = "SELECT messages.text FROM facts JOIN messages ON messages.id = message_id"
    assert rows(sql) == [("I agree",)]


def _set(name: str, value: str) -> str:
    return remember(MORNING, settings=[{"name": name, "value": value}])


@pytest.mark.parametrize(
    ("value", "stored"),
    [
        ("07:40", "08:00"),
        ("8:00", "08:00"),
        ("18:29", "18:00"),
        ("18:30", "19:00"),
        ("23:40", "00:00"),
    ],
)
def test_the_opener_hour_goes_to_the_full_hour(value: str, stored: str) -> None:
    assert _set("opener_hour", value) == "ok"
    assert rows("SELECT value FROM settings WHERE name = 'opener_hour'") == [(stored,)]


@pytest.mark.parametrize(
    ("name", "value"), [("opener_hour", "25:00"), ("opener_hour", "later"), ("openers", "no")]
)
def test_a_wrong_opener_setting_is_refused(name: str, value: str) -> None:
    assert _set(name, value) == f"{NOT_STORED}\n- {name} {value}: this value is not permitted"
    assert rows(f"SELECT * FROM settings WHERE name = '{name}'") == []


@pytest.mark.parametrize("value", ["on", "off"])
def test_openers_takes_on_and_off(value: str) -> None:
    assert _set("openers", value) == "ok"
    assert rows("SELECT value FROM settings WHERE name = 'openers'") == [(value,)]
