"""The free checks of a reply, which code decides."""

import re
from collections import Counter

from evals.case_file import Checks, PhraseCount
from evals.claude_code import ClaudeRun, ToolCall
from evals.products.contract import StoredFacts

_ID = re.compile(
    r"(?i:(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f]))"
    r"|(?<![a-zA-Z0-9])[a-z]+_[0-9a-f]{8,}(?![a-zA-Z0-9])"
)
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "＇": "'"})
_MARKDOWN_MARKS = str.maketrans("", "", "*_`")
_EMPHASIS_MARKS = str.maketrans("", "", "*`")
# A copy of `OPENER_WORDS`, because only the adapter imports the product.
_OPENER_WORDS = 50
_MACHINE_FORMS = (
    r"\bverdict\s*(?::|is\b)",
    r"\bscore\s*(?::|is\b)\s*\d+",
    # Not a part of a date such as 8/10/2026.
    r"(?<![\d/])(?:10|\d)\s*/\s*10(?![\d/])",
    r"\bI(?:'ve| have)?(?: just)? (?:saved|recorded) "
    r"(?:it|(?:your|this|that|the) (?:answer|mistake|message|reply|sentence|attempt|result"
    r"|progress|story|word|text)s?)\b",
    # A tag with an underscore, but not a part of a path.
    r"(?<![\w/.-])[a-z]+(?:_[a-z]+)+(?![\w/-])",
)


def leaked_ids(text: str) -> list[str]:
    """Give each id that the text shows, one time each."""
    return list(dict.fromkeys(_ID.findall(text)))


def machine_words(text: str, keys: set[str]) -> list[str]:
    """Give each word about the machine that the text shows, one time each."""
    forms: list[str] = [*_MACHINE_FORMS]
    for key in sorted(keys):
        # A key of one word, such as "tense", is an ordinary word unless it is in brackets.
        compound = "-" in key or "_" in key
        word = re.escape(key)
        forms.append(rf"(?<![\w-]){word}(?![\w-])" if compound else rf"\[{word}\]")
    plain = text.translate(_APOSTROPHES).translate(_EMPHASIS_MARKS)
    found = (match[0] for form in forms for match in re.finditer(form, plain, re.IGNORECASE))
    return list(dict.fromkeys(found))


def turn_failures(turns: list[ClaudeRun], tools: list[str | None], *, first: int = 1) -> list[str]:
    """Give one sentence for each turn of one chat that breaks the turn rule."""
    failed: list[str] = []
    for number, (run, tool) in enumerate(zip(turns, tools, strict=True)):
        rule = (f"mcp__tutor__{tool or 'remember'}", "text") if number else ("text",)
        if run.blocks != rule:
            given = ", ".join(run.blocks) or "nothing"
            failed.append(
                f"turn {first + number}: the teacher gave {given}, but the rule is {', '.join(rule)}"
            )
    return failed


def opener_failures(text: str) -> list[str]:
    """Give one sentence for each limit that the opener breaks."""
    failed: list[str] = []
    if (words := len(text.split())) > _OPENER_WORDS:
        failed.append(f"the opener has {words} words, but the maximum is {_OPENER_WORDS}")
    if (marks := text.count("?")) != 1:
        failed.append(f"the opener has {marks} question marks, but the rule is 1")
    return failed


def _plain(text: str) -> str:
    return text.translate(_APOSTROPHES).translate(_MARKDOWN_MARKS).casefold()


def _phrase_failure(wanted: PhraseCount, text: str) -> str | None:
    # The longest phrase goes first, so that one place in the text counts for one phrase.
    phrases = sorted((re.escape(_plain(phrase)) for phrase in wanted.of), key=len, reverse=True)
    count = len(set(re.findall(rf"(?<!\w)(?:{'|'.join(phrases)})(?!\w)", _plain(text))))
    if count < wanted.at_least:
        limit = f"minimum is {wanted.at_least}"
    elif wanted.at_most is not None and count > wanted.at_most:
        limit = f"maximum is {wanted.at_most}"
    else:
        return None
    named = ", ".join(f'"{phrase}"' for phrase in wanted.of)
    return f"the reply has {count} of the phrases {named}, but the {limit}"


def failed_checks(
    checks: Checks,
    *,
    text: str,
    tool_calls: list[ToolCall],
    before: StoredFacts,
    after: StoredFacts,
) -> list[str]:
    """Give one sentence for each failed check, so an empty list is a pass."""
    failed: list[str] = []
    if ids := leaked_ids(text):
        failed.append(f"the reply shows an id: {', '.join(ids)}")
    if checks.no_tool_call and tool_calls:
        failed.append(f"the teacher called a tool: {', '.join(call.name for call in tool_calls)}")
    if checks.no_new_mistake and (new := Counter(after.mistakes) - Counter(before.mistakes)):
        quotes = ", ".join(mistake.quote for mistake in new.elements())
        failed.append(f"the product stored a new mistake: {quotes}")
    failed.extend(filter(None, (_phrase_failure(wanted, text) for wanted in checks.phrases)))
    failed.extend(
        f'the message with "{part}" is not stored'
        for part in checks.kept
        if not any(part in message.text for message in after.messages)
    )
    return failed
