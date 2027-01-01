"""The sheets of the flows."""

from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

from evals import EvalError
from evals.flow_file import load_flow, load_flows
from lingo_loop.memory import PATTERNS

SHEET: dict[str, Any] = {
    "name": "one",
    "situation": "s",
    "learner": "You are Mila.",
    "history": {},
    "steps": [{"say": "hi"}],
    "questions": ["Does teacher 1 greet the learner?"],
}


def write(tmp_path: Path, **changes: Any) -> Path:
    path = tmp_path / "flows" / "one.yaml"
    path.parent.mkdir(exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        YAML(typ="safe").dump(SHEET | changes, file)  # type: ignore[reportUnknownMemberType]
    return path


def refused(tmp_path: Path, **changes: Any) -> None:
    with pytest.raises(EvalError, match="one.yaml"):
        load_flow(write(tmp_path, **changes))


@pytest.mark.parametrize(
    "step",
    [
        {},
        {"say": "hi", "write": "w"},
        {"say": "hi", "event": "compact"},
        {"say": ""},
        {"event": "sleep"},
        {"event": "compact", "clean": True},
        {"say": "hi", "tool": "Bash"},
        {"say": "hi", "told": "How was it?"},
        {"told": ""},
        {"told": "How was it?", "tool": "recall"},
    ],
)
def test_a_step_has_one_action(tmp_path: Path, step: dict[str, object]):
    refused(tmp_path, steps=[step])


def test_more_than_20_messages_are_refused(tmp_path: Path):
    ten = [{"say": "a"}] * 10
    two_chats = [*ten, {"event": "new_chat"}, *ten]
    assert load_flow(write(tmp_path, steps=two_chats)).flow.name == "one"
    refused(tmp_path, steps=[*two_chats, {"write": "w"}])


def test_more_than_12_in_one_chat_are_refused(tmp_path: Path):
    twelve = [{"say": "a"}] * 12
    load_flow(write(tmp_path, steps=[*twelve, {"event": "compact"}]))
    refused(tmp_path, steps=[*twelve, {"event": "compact"}, {"say": "a"}])


def test_an_opener_is_no_message_of_the_learner(tmp_path: Path):
    twelve = [{"say": "a"}] * 12
    load_flow(write(tmp_path, steps=[{"event": "opener"}, {"told": "How was it?"}, *twelve]))


def test_a_flow_has_the_name_of_its_file_and_a_question(tmp_path: Path):
    refused(tmp_path, name="two")
    refused(tmp_path, questions=[])


def test_the_hash_is_of_the_file(tmp_path: Path):
    first = load_flow(write(tmp_path)).hash
    assert len(first) == 64
    assert load_flow(write(tmp_path, situation="t")).hash != first


def test_the_three_flows_of_the_design():
    flows = {loaded.flow.name: loaded.flow for loaded in load_flows()}
    assert set(flows) == {
        "first-day-with-nothing",
        "long-lesson-with-compaction",
        "return-after-break",
    }
    count = {name: sum(step.event is None for step in flow.steps) for name, flow in flows.items()}
    assert count["first-day-with-nothing"] == 10
    assert count["long-lesson-with-compaction"] == 12


def test_the_checks_of_the_long_lesson():
    (flow,) = [x.flow for x in load_flows() if x.flow.name == "long-lesson-with-compaction"]
    messages = [step for step in flow.steps if step.event is None]
    assert [step.event for step in flow.steps].index("compact") == 8
    assert messages[4].checks.phrases[0].at_most == 0
    assert messages[5].checks.phrases[0].at_least == 1
    assert messages[6].clean and messages[9].tool == "forget"
    assert messages[10].checks.kept and messages[10].checks.kept[0] in str(messages[0].say)


def test_the_progress_step_of_the_return_flow_reads_the_memory():
    (flow,) = [x.flow for x in load_flows() if x.flow.name == "return-after-break"]
    (step,) = [step for step in flow.steps if step.say == "How am I doing with my English?"]
    assert step.tool == "recall"


def test_the_history_of_the_return_flow_fits_the_product():
    (flow,) = [x.flow for x in load_flows() if x.flow.name == "return-after-break"]
    history = flow.history
    assert history.in_bot and history.story
    assert {each.pattern: each.tag for each in history.mistakes} == {
        key: PATTERNS[key].tag for key in ("be-with-agree", "article-first-mention")
    }
    assert all(each.quote in each.sentence for each in (*history.mistakes, *history.right_uses))
    assert {each.item for each in history.right_uses} <= {each.pattern for each in history.mistakes}
    kept = [part for step in flow.steps for part in step.checks.kept]
    assert kept and all(any(part in x.sentence for x in history.mistakes) for part in kept)
