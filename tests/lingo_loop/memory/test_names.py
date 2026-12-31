from __future__ import annotations

import pytest

from lingo_loop.memory.names import language_name, pattern_key, same_text, word_key


@pytest.mark.parametrize(
    "word, key",
    [
        ("To postpone", "postpone"),
        ("  The  Deadline ", "deadline"),
        ("a", "a"),
        ("an apple a day", "apple a day"),
        ("theory", "theory"),
    ],
)
def test_word_key(word: str, key: str) -> None:
    assert word_key(word) == key


def test_pattern_key() -> None:
    assert pattern_key("Since / For duration") == "since-for-duration"
    assert pattern_key(" article_first  mention! ") == "article-first-mention"


@pytest.mark.parametrize(
    "text, same",
    [
        ("Yesterday  I bought\nnew phone.", "yesterday i bought new phone"),
        ("I don’t know!", "i don't know"),
        ("'New phone', she said", "new phone she said"),
        ("Мой телефон, ok?", "мой телефон ok"),
    ],
)
def test_same_text(text: str, same: str) -> None:
    assert same_text(text) == same


def test_language_name() -> None:
    assert language_name("bg") == "Bulgarian"
    assert language_name("UK") == "Ukrainian"
    assert language_name("Bulgarian") == "Bulgarian"
    assert language_name("xx") == "xx"
