from __future__ import annotations

import pytest

from lingo_loop.memory.names import (
    language_name,
    pattern_key,
    same_text,
    sentence_with,
    word_key,
)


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


@pytest.mark.parametrize(
    "text, quote, sentence",
    [
        ("Hi! I am agree with this plan. Bye.", "I am agree", "I am agree with this plan."),
        ("Hello there\nI am  agree with you\nBye", "i am agree", "I am agree with you"),
        ("I am here. You are there.", "here. You", "here. You"),
        ("No such words here.", "I am\nagree", "I am agree"),
        (
            "Yesterday Mr. Smith are late again.",
            "Smith are late",
            "Yesterday Mr. Smith are late again.",
        ),
        ("hi. mrs. Smith are here. Bye.", "Smith are here", "mrs. Smith are here."),
        ("The life of a sailor is hard. I like the life in London.", "the life", "the life"),
        ("I am agree that I am agree. Bye.", "I am agree", "I am agree that I am agree."),
    ],
)
def test_sentence_with(text: str, quote: str, sentence: str) -> None:
    assert sentence_with(text, quote) == sentence


def test_a_very_long_sentence_gives_the_quote() -> None:
    text = "I am agree " + "a" * 2000

    assert sentence_with(text, "I am agree") == "I am agree"


def test_a_very_long_quote_is_cut() -> None:
    quote = "b" * 400

    assert sentence_with(quote, quote) == "b" * 300
