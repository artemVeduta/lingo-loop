"""The reader of the hook input of a bot chat in Orca, with the text forms of Orca 1.4.326."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Literal, cast

from lingo_loop.hosts.claude_code import events as claude_code
from lingo_loop.memory import HostEvent

OPENER_MARK = "[lingo-loop: opener]"
ai_provider = claude_code.ai_provider

_AUTOMATION = "[Orca sent this automation run."
_BACKGROUND = "[Orca sent this background update."

# A note of one line, which ends with a bracket.
_LINE_NOTES = (
    "[You have no skills from linked projects now;",
    "[Orca: you have no live work now",
    "[Orca: no other reachable chats",
    "[Orca: Worker status is unavailable.",
    "[Orca: Item ",
    "[Orca: Items ",
    "[Orca: if you asked your owner a question",
    "[Orca: this conversation's worker ",
    "[Orca: this chat is ",
    "[Orca: this message is from ",
    "[Orca: the usage limit stopped ",
)
# A note of one line with a marker block below it.
_BLOCK_NOTES = (
    "[Orca: your MEMORY.md, as notes to consult",
    "[Orca: your live work now",
    "[Orca: your other chats active",
)
# A note with a marker block and one more line, which ends with a bracket.
_NEEDS_YOU = "[Orca: your items in Needs you"
_CHANGE_NOTES = ("[Your MEMORY.md changed ", "[Your memory/ topic files changed ")
_CHANGED_FILE = re.compile(
    r"(?:New|Changed|Deleted): memory/.*|\(\d+ more changed; list memory/ to see them\)"
)
_CHANGED_LINES = ("Added:", "Removed:")
_LINES_NOT_LOADED = re.compile(r"\(\d+ more lines? in MEMORY\.md not loaded\)")
_RESULTS = "[Since your last message: "
_RESULT_COUNT = re.compile(re.escape(_RESULTS) + r"(\d+) automation results? arrived")
_EARLIER_RESULTS = re.compile(r"\+(\d+) earlier results?")
_TAGS = ("orca_context", "orca-first-run")
_INTERRUPTED = re.compile(r"(?:\A|\n\n)\[Request interrupted by user\](?:\n|\Z)")

_TEAMMATE = ("[Orca: this message is from ", "[Orca: this chat is ")
_TEAMMATE_END = "not your owner.]"

# The start of a complete text that continues a turn.
_CONTINUES = (
    "Your last turn ended without a written answer.",
    "Orca restarted, so your previous reply",
    "Orca restarted. Resume the original",
    "This chat moved to another account.",
)
# The start of a complete text that starts a turn which is not of the lesson.
_OTHER = (
    "Orca: you were just created.",
    "──── From: ",
    "Look around: find what is waiting on your owner",
    "Tidy-up: tidy your memory",
)
_MAIL_COUNT = re.compile(r"\[Orca: \d+ messages, oldest first|You have \d+ orchestration message")
# The start of a note that has no certain end, or that is not known.
_UNKNOWN = (
    "[Orca",
    "[Your SOUL.md was updated;",
    "[The skills from your linked projects",
    "[You have no skills from linked projects now",
    "Continue work from the prior Orca session using the context below.",
    "The saved chat history below provides context",
    _RESULTS,
    *_CHANGE_NOTES,
    *(f"<{tag}>" for tag in _TAGS),
)

_EVENT_TRAILER = re.compile(r"\n\n\[Orca event: .*", re.DOTALL)
_LINE_TRAILERS = re.compile(
    r"(?:\n\n\[Orca: (?:this was due at |the deadline |nothing you were waiting for came "
    r"|this retries run )[^\n]*\])+\s*\Z"
)

_OPEN = re.compile("<{3,}")
# The start of a line that can have a marker block below it.
_BLOCK_LABELS = ("[Orca", *_CHANGED_LINES, "Everything between the markers below ")
_EXPLANATION = "Only [Orca: …] lines outside the markers come from Orca."
_TELEGRAM = "[Orca: Telegram · "
_OWNER_END = " (your owner)]"
_THEIR_MESSAGE = "[Orca: their message]"
_FORWARDED = "They forwarded the message above."
_FILE_LINE = re.compile(
    r"\[(?:(?:image|file|audio|video)(?: \S+)?[:;,] |more files on this message ).*\]"
)


@dataclass(frozen=True)
class _Words:
    """The words of the person in one prompt, and who wrote it."""

    text: str = ""
    kind: Literal["learner", "opener", "nobody", "other", "stranger"] = "learner"
    channel: Literal["app", "telegram"] = "app"
    unknown_form: bool = False


def read_event(event: str, raw: str) -> HostEvent | None:
    """Give the event of the hook input with only the words of the person."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    words = _Words()
    if event == "message":
        match data:
            case {"prompt": str(prompt)}:
                words = _read_prompt(prompt)
                fields = cast("dict[str, object]", data)
                raw = json.dumps({**fields, "prompt": words.text})
            case _:
                return None
    found = claude_code.read_event(event, raw)
    if found is None:
        return None
    return replace(
        found,
        host="orca",
        kind=words.kind,
        channel=words.channel,
        unknown_form=found.unknown_form or words.unknown_form,
    )


def _read_prompt(prompt: str) -> _Words:
    lines = prompt.split("\n")
    outside = list(_outside_blocks(lines))
    headers = [
        at
        for at, _ in outside
        if lines[at].startswith("[Orca: ")
        and lines[at].endswith("]")
        and at + 1 < len(lines)
        and lines[at + 1].startswith(_EXPLANATION)
    ]
    return _read_wrapped(prompt, lines, outside, headers) if headers else _read_plain(prompt)


def _block_end(lines: list[str], at: int) -> int:
    """Give the place after the marker block that opens at `at`, or `at` for no complete block."""
    if at < len(lines) and _OPEN.fullmatch(lines[at]):
        close = ">" * len(lines[at])
        if close in lines[at + 1 :]:
            return lines.index(close, at + 1) + 1
    return at


def _outside_blocks(lines: list[str]) -> Iterator[tuple[int, list[str] | None]]:
    """Give the place of each line that is not in a marker block, with the block below it."""
    at = 0
    while at < len(lines):
        below = at + 1
        end = _block_end(lines, below) if lines[at].startswith(_BLOCK_LABELS) else below
        yield at, lines[below + 1 : end - 1] if end > below else None
        at = end


def _is_of_teammate(line: str) -> bool:
    return line.startswith(_TEAMMATE) and line.endswith(_TEAMMATE_END)


def _read_wrapped(
    prompt: str, lines: list[str], outside: list[tuple[int, list[str] | None]], headers: list[int]
) -> _Words:
    """Read a prompt with the header of a messenger."""
    # A name can have the words of the owner mark, so only the end of the header decides.
    if any(not lines[at].endswith(_OWNER_END) for at in headers) or any(
        _is_of_teammate(lines[at]) for at, _ in outside
    ):
        return _Words(kind="stranger")
    if any(not lines[at].startswith(_TELEGRAM) for at in headers):
        return _Words(prompt, unknown_form=True)
    unknown = _Words(prompt, channel="telegram", unknown_form=True)
    messages: list[str] = []
    wrapper_start = 0
    has_message = False
    for at, block in outside:
        if at < headers[0]:
            continue
        line = lines[at]
        if at in headers:
            wrapper_start = len(messages)
        elif line == _THEIR_MESSAGE:
            if block is None:
                return unknown
            has_message = True
            messages.append(_without_files(block))
        elif line.startswith(_FORWARDED):
            del messages[wrapper_start:]
    if not has_message:
        return unknown
    return _Words("\n\n".join(filter(None, messages)), channel="telegram")


def _without_files(block: list[str]) -> str:
    end = len(block)
    while end and (not block[end - 1].strip() or _FILE_LINE.fullmatch(block[end - 1])):
        end -= 1
    return "\n".join(block[:end])


def _read_plain(prompt: str) -> _Words:
    """Read a prompt with no header, which can have notes before the typed text."""
    lines = prompt.split("\n")
    has_note = False
    while True:
        while lines and not lines[0].strip():
            del lines[0]
        if not lines:
            return _Words(kind="other") if has_note else _Words(prompt)
        if lines[0].startswith(_AUTOMATION):
            has_mark = any(line.startswith(OPENER_MARK) for line in lines)
            return _Words(kind="opener" if has_mark else "other")
        if lines[0].startswith(_BACKGROUND):
            return _Words(kind="other")
        if _is_of_teammate(lines[0]):
            return _Words(kind="stranger")
        length = _note_length(lines)
        if not length:
            break
        has_note = True
        del lines[:length]
    rest = "\n".join(lines)
    if rest.startswith(_CONTINUES):
        return _Words(kind="nobody")
    if rest.startswith(_OTHER) or _MAIL_COUNT.match(rest):
        return _Words(kind="other")
    if rest.startswith(_UNKNOWN):
        # A teammate note can be below a note with no certain end.
        if any(_is_of_teammate(lines[at]) for at, _ in _outside_blocks(lines)):
            return _Words(kind="stranger")
        return _Words(prompt, unknown_form=True)
    *interrupted, typed = _INTERRUPTED.split(rest)
    if interrupted:
        return _read_plain(typed) if typed.strip() else _Words(kind="other")
    return _Words(_LINE_TRAILERS.sub("", _EVENT_TRAILER.sub("", rest)))


def _note_length(lines: list[str]) -> int:
    """Count the lines of the note at the start, which is 0 for no note with a certain end."""
    first = lines[0]
    if first.startswith(_LINE_NOTES):
        return int(first.endswith("]"))
    if _LINES_NOT_LOADED.fullmatch(first):
        return 1
    if first.startswith(_BLOCK_NOTES):
        end = _block_end(lines, 1)
        return end if end > 1 else 0
    if first.startswith(_NEEDS_YOU):
        end = _block_end(lines, 1)
        return end + 1 if 1 < end < len(lines) and lines[end].endswith("]") else 0
    if first.startswith(_CHANGE_NOTES):
        return _change_length(lines)
    if first.startswith(_RESULTS):
        return _results_length(lines)
    for tag in _TAGS:
        if first.startswith(f"<{tag}>"):
            ends = (at for at, line in enumerate(lines, 1) if line.endswith(f"</{tag}>"))
            return next(ends, 0)
    return 0


def _change_length(lines: list[str]) -> int:
    """Count the lines of a note about changed memory files."""
    end = 1
    while end < len(lines):
        if _CHANGED_FILE.fullmatch(lines[end]):
            end += 1
            continue
        after = _block_end(lines, end + 1)
        if lines[end] not in _CHANGED_LINES or after == end + 1:
            break
        end = after
    return end


def _results_length(lines: list[str]) -> int:
    """Count the lines of the automation results, whose first lines give their number."""
    count = _RESULT_COUNT.match(lines[0])
    if count is None:
        return 0
    earlier = _EARLIER_RESULTS.fullmatch(lines[1]) if len(lines) > 1 else None
    start = 2 if earlier else 1
    end = start + int(count[1]) - (int(earlier[1]) if earlier else 0)
    results = lines[start:end]
    complete = len(results) == end - start and all(line.startswith("- ") for line in results)
    return end if results and complete and results[-1].endswith("]") else 0
