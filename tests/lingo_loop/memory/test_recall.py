from __future__ import annotations

from lingo_loop.memory import RecallCall

from .conftest import entries, memory_at, take

MORNING = "2026-03-02T10:00:00Z"


def test_recall_gives_the_state_text() -> None:
    take(MORNING, "message", "I has a dog.")

    with memory_at(MORNING) as memory:
        state = memory.recall(RecallCall(what="state"))

    assert entries(state, "NOT CHECKED") == ["I has a dog."]
    assert entries(state, "TODAY") == ["2026-03-02, Monday, 10:00. Returning learner."]
