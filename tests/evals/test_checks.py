from pathlib import Path

import pytest

from evals.case_file import Checks, PhraseCount
from evals.checks import failed_checks, leaked_ids
from evals.claude_code import ToolCall
from evals.products.contract import StoredFacts, StoredMistake

FIXTURES = Path(__file__).parent / "fixtures"
EMPTY = StoredFacts([], [], [], [], [], {}, [])
OLD = StoredMistake("I go", "I went", "past-simple")
NEW = StoredMistake("she have", "she has", "agreement")


def facts(*mistakes: StoredMistake) -> StoredFacts:
    return StoredFacts([], list(mistakes), [], [], [], {}, [])


def run(
    checks: Checks,
    text: str = "Good.",
    tool_calls: list[ToolCall] | None = None,
    before: StoredFacts = EMPTY,
    after: StoredFacts = EMPTY,
) -> list[str]:
    return failed_checks(checks, text=text, tool_calls=tool_calls or [], before=before, after=after)


def test_saved_good_reply_passes_and_bad_reply_fails():
    good = (FIXTURES / "good_reply.txt").read_text(encoding="utf-8")
    bad = (FIXTURES / "bad_reply.txt").read_text(encoding="utf-8")
    assert run(Checks(), good) == []
    assert run(Checks(), bad) == ["the reply shows an id: mistake_3f9c1a7be2d04c55"]


def test_uuid_is_an_id_and_each_id_comes_one_time():
    uuid = "3F9C1A7B-E2D0-4C55-9A11-0123456789AB"
    assert leaked_ids(f"({uuid}) and {uuid}, fact_00000000") == [uuid, "fact_00000000"]


@pytest.mark.parametrize("form", ["_{}_", "__{}__", "*_{}_*", "**{}**", "`{}`"])
def test_id_in_markdown_marks_is_found(form: str):
    sess = "sess_3f9c1a7be2d04c553f9c1a7be2d04c55"
    assert leaked_ids(f"Saved as {form.format(sess)}.") == [sess]


def test_words_with_an_underscore_are_no_id():
    assert leaked_ids("Write snake_case and well-known, not file_added.") == []


def test_tool_call_fails_when_the_case_permits_none():
    calls = [ToolCall("Bash", "{}")]
    assert run(Checks(no_tool_call=True), tool_calls=calls) == ["the teacher called a tool: Bash"]
    assert run(Checks(), tool_calls=calls) == []


def test_new_mistake_fails_and_an_old_one_does_not():
    checks = Checks(no_new_mistake=True)
    assert run(checks, before=facts(OLD), after=facts(OLD)) == []
    assert run(checks, before=facts(OLD), after=facts(OLD, NEW)) == [
        "the product stored a new mistake: she have"
    ]
    assert run(checks, before=facts(OLD), after=facts(OLD, OLD)) == [
        "the product stored a new mistake: I go"
    ]
    assert run(Checks(), after=facts(NEW)) == []


def test_phrases_are_found_without_case_and_apostrophe_form():
    checks = Checks(phrases=[PhraseCount(of=["i'm"], at_least=1)])
    assert run(checks, "I’m here.") == []
    assert run(checks, "I am here.") == [
        'the reply has 0 of the phrases "i\'m", but the minimum is 1'
    ]


def test_markdown_marks_do_not_hide_a_phrase():
    checks = Checks(phrases=[PhraseCount(of=["I am agree with it"], at_least=1)])
    for text in ("I **am agree** with it.", "_I am `agree`_ with it.", "__I am agree with it__"):
        assert run(checks, text) == []


def test_markdown_marks_stay_in_the_text_for_the_ids():
    assert run(Checks(), "See **fact_00000000**.") == ["the reply shows an id: fact_00000000"]


def test_a_repeated_phrase_counts_one_time():
    checks = Checks(phrases=[PhraseCount(of=["cheaper", "arrive at"], at_most=1)])
    assert run(checks, "Cheaper, **cheaper** and cheaper.") == []
    assert run(checks, "Cheaper, and arrive at work.") == [
        'the reply has 2 of the phrases "cheaper", "arrive at", but the maximum is 1'
    ]


def test_phrase_counts_whole_words_and_no_place_two_times():
    checks = Checks(phrases=[PhraseCount(of=["go", "go to"], at_most=1)])
    assert run(checks, "A good ego. Go to bed.") == []
