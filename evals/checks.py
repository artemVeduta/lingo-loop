"""The free checks of a reply, which code decides."""

import re
from collections import Counter

from evals.case_file import Checks, PhraseCount
from evals.claude_code import ToolCall
from evals.products.contract import StoredFacts

_ID = re.compile(
    r"(?i:(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f]))"
    r"|(?<![a-zA-Z0-9])[a-z]+_[0-9a-f]{8,}(?![a-zA-Z0-9])"
)
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'", "＇": "'"})
_MARKDOWN_MARKS = str.maketrans("", "", "*_`")


def leaked_ids(text: str) -> list[str]:
    """Give each id that the text shows, one time each."""
    return list(dict.fromkeys(_ID.findall(text)))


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
    return failed
