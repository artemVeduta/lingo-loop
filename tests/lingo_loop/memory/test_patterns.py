from __future__ import annotations

from collections import Counter

from language_tutor.schemas import ErrorTag as OldErrorTag
from lingo_loop.memory import PATTERNS, ErrorTag
from lingo_loop.memory.names import pattern_key


def test_tags_are_the_same_as_in_the_old_package() -> None:
    assert OldErrorTag is ErrorTag
    assert [tag.value for tag in ErrorTag] == [
        "articles",
        "prepositions",
        "tense",
        "verb_form",
        "agreement",
        "countability",
        "pronouns",
        "word_order",
        "vocabulary",
        "collocation",
        "spelling",
        "punctuation",
        "uncategorized",
    ]


def test_pattern_list() -> None:
    assert 40 <= len(PATTERNS) <= 70
    for key, pattern in PATTERNS.items():
        assert key == pattern.key == pattern_key(key)
        assert isinstance(pattern.tag, ErrorTag)
        assert pattern.label and pattern.wrong != pattern.right
    count = Counter(pattern.tag for pattern in PATTERNS.values())
    assert all(count[tag] >= 2 for tag in ErrorTag if tag is not ErrorTag.UNCATEGORIZED)
    assert PATTERNS["article-first-mention"].tag is ErrorTag.ARTICLES
    assert PATTERNS["article-known-thing"].tag is ErrorTag.ARTICLES
    assert "since-for-duration" not in PATTERNS
