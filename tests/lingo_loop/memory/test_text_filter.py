from __future__ import annotations

import time

import pytest

from lingo_loop.memory.text_filter import REMOVED, clean_text, fingerprint, word_count


@pytest.mark.parametrize(
    "text, clean",
    [
        (
            "my password is hunter2, can you check my text",
            "my password is [removed], can you check my text",
        ),
        ("My password is wrong again", "My password is wrong again"),
        ("token: ghp_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8", "token: [removed]"),
        ("look: https://ann:s3cret@example.com/x", "look: https://[removed]@example.com/x"),
        (
            "Is it ok?\n```\nprint(1)\n```\nI think yes",
            "Is it ok?\n[removed]\nI think yes",
        ),
    ],
)
def test_clean_text(text: str, clean: str) -> None:
    assert clean_text(text) == clean


@pytest.mark.parametrize(
    "text, clean",
    [
        ("My PIN: 4821.", "My PIN: [removed]."),
        ('The passcode is "blue7fish".', 'The passcode is "[removed]".'),
        ("DB_PASSWORD=tiger99", "DB_PASSWORD=[removed]"),
        ("my api key is zebra", "my api key is [removed]"),
        ("my pin is 4821", "my pin is [removed]"),
        ("password is hunter", "password is [removed]"),
        ("my secret is: coffee", "my secret is: [removed]"),
        ("the token is ab_cd", "the token is [removed]"),
        ("the token is abcdefghijklmnopqrstuvwx", "the token is [removed]"),
        ("my pin is 48 21.", "my pin is [removed]."),
        (
            "my password is purple monkey dishwasher and it is new",
            "my password is [removed] and it is new",
        ),
        ("my password is correct horse battery staple", "my password is [removed]"),
        ('The password is "my old dog".', 'The password is "[removed]".'),
        ("password: I love big horses, ok", "password: [removed], ok"),
        ("My password is hunter2 can you check it?", "My password is [removed] can you check it?"),
        ("The password is blue fox. Dogs are nice.", "The password is [removed]. Dogs are nice."),
        ("password is wrong and pin is 4821", "password is wrong and pin is [removed]"),
        ("use sk-proj-abcdefgh now", "use [removed] now"),
        ("code Zx81kLm22QpR7sTu90VwXy13 ok", "code [removed] ok"),
        ("Run:\n$ cd app\n$ make\n$ make test\nWhy?", "Run:\n[removed]\nWhy?"),
        (
            "Help:\n    at a.B(B.java:1)\n    at a.C(C.java:2)\n    at a.D(D.java:3)",
            "Help:\n[removed]",
        ),
        ("```\na = 1\n```\n\n```\nb = 2\n```", "[removed]"),
        ("Why does this fail?\n```\nprint(1)", "Why does this fail?\n[removed]"),
    ],
)
def test_secrets_and_pastes_are_removed(text: str, clean: str) -> None:
    assert clean_text(text) == clean


@pytest.mark.parametrize(
    "text",
    [
        "The secret is to practise every day.",
        "My pin is broken",
        "The secret is cook it slowly",
        "My secret is coffee before work.",
        "My password is not accepted and I am angry.",
        "My password is wrong every time I try it.",
        "My password is too difficult for my old parents.",
        'It says my password is "wrong".',
        "The secret is don't stop.",
        "Her secret is well-known.",
        "I forgot what my password is.",
        "The token is very old, and the secret is not a secret.",
        "The word antidisestablishmentarianism is very long.",
        "My task-management application is new.",
        "Kisses, xoxoxoxoxoxo",
        "07:00 I get up.\n08:00 I eat.\n09:00 I work.",
        "At night I read.\nAt noon I eat.\nAt five I run.",
        "I read https://example.com/2026/03/how-to-learn yesterday.",
    ],
)
def test_ordinary_sentences_stay(text: str) -> None:
    assert clean_text(text) == text


def test_pasted_log_becomes_one_mark() -> None:
    log = "\n".join(f"2026-03-02 10:00:{second:02d} INFO started" for second in range(40))
    assert clean_text(log) == REMOVED


def test_a_long_own_text_stays() -> None:
    text = (
        "Yesterday I went to the market. It was very crowded.\n\n"
        "I bought apples and bread. The seller was kind to me.\n\n"
        "Then I walked home. Tomorrow I will cook a pie."
    )
    assert clean_text(text) == text


def test_private_key_block_is_removed() -> None:
    text = "Here:\n-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----\nbye"
    assert clean_text(text) == "Here:\n[removed]\nbye"


@pytest.mark.parametrize(
    "unit",
    [
        "a",
        "a1.",
        " ",
        "password is ",
        "password" + " " * 1000,
        "-----BEGIN PRIVATE KEY----- ",
        "-----BEGIN A",
        "://a",
        "[removed] ",
        "```",
        "\n",
        "a@a:",
        "password: ....",
        "password: a b ",
        'password is "',
    ],
)
def test_a_long_text_is_fast(unit: str) -> None:
    for start in ("", "password is", "a@", "$ "):
        text = start + (unit * (100_000 // len(unit) + 1))[:100_000] + ","
        began = time.perf_counter()
        clean_text(text)
        assert time.perf_counter() - began < 0.5


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("I has [removed] a - trumpet!", 4),
        ("Fix src/app/user_views/list_page.py please", 3),
        ("fix https://example.com/acme/app/pull/12 please", 3),
        ("I has a well-known trumpet", 5),
        ("Please read https://example.com/a/b before our stand-up", 6),
    ],
)
def test_word_count(text: str, words: int) -> None:
    assert word_count(text) == words


def test_fingerprint() -> None:
    assert fingerprint("I has a trumpet now") is None
    first = fingerprint("I has a very old red bicycle")
    assert first == fingerprint("i has a very OLD, red bicycle!")
    assert first is not None and len(first) == 64
    assert not any(word in first for word in ("has", "very", "old", "red", "bicycle"))
