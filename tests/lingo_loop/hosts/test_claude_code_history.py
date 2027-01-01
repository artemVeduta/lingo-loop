from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from lingo_loop.hosts import history
from lingo_loop.hosts.claude_code.history import read_history
from lingo_loop.hosts.history import CannotRead
from lingo_loop.learner_folder import current_folder
from lingo_loop.message_sources import find_messages

from ..histories import WORK, claude_history, claude_transcript, queued, typed
from ..memory.conftest import rows, yes_import


@pytest.fixture
def root(home: Path) -> Path:
    return home / ".claude"


def texts() -> list[str]:
    return [message.text for _, message in read_history()]


def test_only_typed_records_count(root: Path) -> None:
    person = "I am agree with the plan number one."
    app = "I am agree with the plan number two."
    later = "I am agree with the plan number three."
    other = "I am agree with a text of a machine."
    claude_transcript(
        root,
        typed(person),
        typed([{"type": "text", "text": app}], entrypoint="orca", origin=None, promptSource="sdk"),
        queued(later),
        typed(other, entrypoint="sdk-cli", promptSource="sdk"),
        typed(other, isSidechain=True),
        typed(other, isMeta=True),
        typed(other, isCompactSummary=True),
        typed(other, origin={"kind": "peer"}),
        typed(other, origin={"kind": "task-notification"}),
        typed(other, entrypoint="orca", origin={"kind": "peer"}, promptSource="sdk"),
        queued(other, origin={"kind": "peer"}),
        queued(other, "cli"),
        queued(other, commandMode="task-notification"),
        typed(f"<command-name>{other}</command-name>"),
        typed([{"type": "tool_result", "content": other}]),
        typed(f"[Orca: a note] {other}"),
        typed(other, origin=None),
        typed(other, cwd="/tmp/work"),
        typed(other, cwd=str(current_folder().root)),
        typed(other, cwd=f"{current_folder().root}/below"),
    )
    claude_transcript(root, typed(other), name="chat/subagents/agent.jsonl")

    (found,) = find_messages(current_folder(), ["claude_code"])

    assert [message.text for message in found.messages] == [person, app, later]
    assert found.messages[0].sent_at == datetime(2026, 3, 1, 9, tzinfo=UTC)


def test_the_wrapper_of_a_paste_and_the_marks(root: Path) -> None:
    claude_transcript(
        root,
        typed('Look at <pasted_content id="1">a paste</pasted_content id="1"> now'),
        typed([{"type": "text", "text": "See [Image #1] here"}, {"type": "image"}]),
    )
    claude_history(root, "Read [...Truncated text #2 +9 lines...] now")

    assert sorted(texts()) == ["Look at [removed] now", "Read [removed] now", "See [removed] here"]


def test_two_places_are_one_source(root: Path) -> None:
    a = "I am agree with the plan of Anna."
    b = "Yesterday we was late for the meeting."
    c = "Can you explain me how this test works?"
    claude_history(
        root,
        a,
        b,
        "/model and then some more words for the count",
        {
            "display": "Please look at this [Pasted text #1 +20 lines] before Friday.",
            "pastedContents": {"1": {"content": "The secret words of the paste stay here."}},
        },
        {"display": "I am agree with a temporary plan today.", "project": "/tmp/x"},
    )
    claude_transcript(root, typed(b), typed(c, entrypoint="orca", origin=None, promptSource="sdk"))

    yes_import(*find_messages(current_folder(), ["claude_code"]))

    assert sorted(
        str(t) for (t,) in rows("SELECT text FROM messages WHERE origin = 'imported'")
    ) == [
        c,
        a,
        "Please look at this [removed] before Friday.",
        b,
    ]


@pytest.mark.parametrize(
    ("display", "typed_text"),
    [
        (
            "Please look at this [Pasted text #1 +2 lines] before Friday.",
            "Please look at this {} before Friday.",
        ),
        ("Fix it: [Pasted text #1 +2 lines]", "Fix it: {}"),
        ("[Pasted text #1]", "{}"),
        (
            "[Pasted text #1 +2 lines] and [Pasted text #2 +2 lines] has a error",
            "{} and {} has a error",
        ),
        ("My long text [...Truncated text #1 +2 lines...] ends here", "My long text {} ends here"),
    ],
)
def test_a_paste_that_the_terminal_marked_is_not_read(
    root: Path, display: str, typed_text: str
) -> None:
    paste = "One line of a report.\nAnother line of it.\nThe last line of it."
    # The transcript has the message a moment later than the terminal history.
    claude_history(root, display, "I has a other question about it.")
    claude_transcript(
        root,
        typed(typed_text.replace("{}", paste), timestamp="2026-03-01T09:00:02.000Z"),
        typed("The app has a own message.", entrypoint="orca", origin=None, promptSource="sdk"),
    )

    found = texts()

    assert not [text for text in found if "report" in text]
    assert len(found) == 3
    assert "The app has a own message." in found


def test_a_message_that_does_not_fit_the_paste_mark_is_read(root: Path) -> None:
    claude_history(root, "Please look at this [Pasted text #1 +2 lines] before Friday.")
    other = "Please look at this report before Monday."
    late = "Please look at this report before Friday."
    claude_transcript(root, typed(other), typed(late, timestamp="2026-03-09T09:00:00.000Z"))

    assert texts()[1:] == [other, late]


def test_a_record_with_no_time_is_skipped(root: Path) -> None:
    claude_transcript(
        root, typed("no time", timestamp=None), typed("bad", timestamp="x"), typed("good")
    )
    claude_history(root, {"display": "no time", "timestamp": None})

    assert texts() == ["good"]


def test_one_broken_line(root: Path) -> None:
    claude_transcript(root, typed("one"), '{"broken', "[1]", typed("two"))

    assert texts() == ["one", "two"]


def test_nothing_can_be_read(root: Path) -> None:
    for lines in (["no json"], ['{"broken', '{"also "user" broken']):
        claude_transcript(root, *lines)

        with pytest.raises(CannotRead):
            texts()


def test_no_folder_and_an_empty_folder(root: Path) -> None:
    with pytest.raises(FileNotFoundError):
        texts()
    root.mkdir()
    assert texts() == []


def test_the_folder_is_the_working_folder(root: Path) -> None:
    claude_history(root, "one")

    assert [folder for folder, _ in read_history()] == [WORK]


def test_a_linked_project_folder_is_read(root: Path, tmp_path: Path) -> None:
    claude_transcript(tmp_path / "other", typed("one"))
    (root / "projects").mkdir(parents=True)
    (root / "projects" / "link").symlink_to(tmp_path / "other" / "projects" / "-invented-work")

    assert texts() == ["one"]


def test_a_line_with_no_mark_is_not_parsed(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    claude_transcript(root, typed("I has a dog."), *[{"type": "assistant"}] * 3)
    parsed: list[bytes] = []
    parse = history.json_object

    def spy(raw: bytes) -> dict[str, object] | None:
        parsed.append(raw)
        return parse(raw)

    monkeypatch.setattr(history, "json_object", spy)
    assert [message.text for _, message in read_history()] == ["I has a dog."]
    assert len(parsed) == 1
