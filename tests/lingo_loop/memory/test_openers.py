from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from lingo_loop.memory import HostEvent, OpenerDecision, OpenerTimes, RememberCall

from .conftest import (
    add_fact,
    add_item,
    add_message,
    add_right,
    add_setting,
    add_wrong,
    memory_at,
    rows,
    take,
)

LISBON = ZoneInfo("Europe/Lisbon")
TODAY = date(2026, 3, 2)


def at(days: int = 0, hour: int = 18) -> str:
    """Give the moment of one hour of a learner day, counted from today."""
    moment = datetime.combine(TODAY + timedelta(days=days), time(hour), LISBON)
    return moment.isoformat()


def bot_message(moment: str) -> None:
    take(moment, "message", f"Hello at {moment}.", chat="bot", host="orca")


def ready(*, story: bool = True) -> None:
    """Make an open story and a bot chat with one learner message of the day before."""
    bot_message(at(-1, 10))
    if story:
        add_fact("story", "Asks the landlord about the heater.")


def send(moment: str) -> None:
    """Run one opener run of the bot chat at `moment`."""
    take(moment, "message", "[opener]", chat="bot", host="orca", kind="opener")
    take(moment, "reply", "Did the landlord ever answer?", chat="bot", host="orca")


def decide(moment: str) -> OpenerDecision:
    with memory_at(moment) as memory:
        return memory.opener_decision()


def remember(moment: str, name: str, value: str) -> None:
    with memory_at(moment) as memory:
        call = RememberCall.model_validate({"settings": [{"name": name, "value": value}]})
        assert memory.remember(call) == "ok"


def no(moment: str, reason: str) -> None:
    assert decide(moment) == OpenerDecision(False, reason)


NO_BOT_MESSAGE = "The learner wrote no message in the bot chat yet."
NOT_THE_HOUR = "It is not the opener hour."
WROTE_TODAY = "The learner wrote today."
SENT_TODAY = "An opener went out today."
NOTHING_OPEN = "No story, pattern or word is open."
OFF = "The openers are off."
WAITING = "The bot waits for an answer to the last opener."
NO_ANSWER = "The learner answered none of the last 5 openers."


def test_one_opener_in_a_day() -> None:
    ready()
    assert decide(at()).send
    send(at())
    no(at(0, 19), SENT_TODAY)


def begin(moment: str) -> None:
    """Start an opener run whose reply the memory does not get."""
    take(moment, "message", chat="bot", host="orca", kind="opener")


def test_an_opener_whose_text_was_not_stored_counts() -> None:
    ready()
    begin(at())
    no(at(0, 19), SENT_TODAY)
    no(at(1), WAITING)
    assert decide(at(2)).send
    send(at(2))
    no(at(3), WAITING)
    no(at(5), WAITING)


def test_a_run_that_wrote_no_opener_does_not_count() -> None:
    ready()
    begin(at())
    take(at(), "reply", "NO_REPLY", chat="bot", host="orca")
    assert decide(at(0, 19)).send


@pytest.mark.parametrize(("hour", "sends"), [(17, False), (18, True), (19, True), (20, False)])
def test_the_window_of_two_hours(hour: int, sends: bool) -> None:
    ready()
    assert decide(at(0, hour)).send is sends


def test_a_late_run_does_not_send() -> None:
    ready()
    no(at(0, 21), NOT_THE_HOUR)


def test_the_learner_wrote_today() -> None:
    ready()
    take(at(0, 10), "message", "I am at work.")
    no(at(), WROTE_TODAY)


def test_the_waiting_days() -> None:
    ready()
    send(at())
    no(at(1), WAITING)
    sent: list[int] = []
    for day in range(1, 61):
        if decide(at(day)).send:
            sent.append(day)
            send(at(day))
    assert sent == [2, 6, 13, 20]
    no(at(61), NO_ANSWER)


def test_no_message_in_the_bot_chat() -> None:
    take(at(-1, 10), "message", "I am at work.")
    add_fact("story", "Asks the landlord about the heater.")
    no(at(), NO_BOT_MESSAGE)


def test_the_hour_of_the_learner() -> None:
    ready()
    remember(at(-1, 11), "opener_hour", "08:00")
    assert decide(at(0, 8)).send
    no(at(), NOT_THE_HOUR)


def test_openers_off_and_on_again() -> None:
    ready()
    remember(at(-1, 11), "openers", "off")
    for day in range(3):
        no(at(day), OFF)
    remember(at(3, 11), "openers", "on")
    assert decide(at(3)).send


def test_nothing_is_open() -> None:
    ready(story=False)
    no(at(), NOTHING_OPEN)


def test_learned_items_and_a_task_in_a_teacher_text_are_not_open() -> None:
    ready(story=False)
    pattern = add_item("pattern", "article", "article", created_day="2026-01-01")
    word = add_item("word", "heater", "heater", created_day="2026-01-01")
    for day in ("01-02", "01-05", "01-20"):
        message = add_message(f"A text of {day}.", sent_at=f"2026-{day}T09:00:00.000000Z")
        add_right(message, pattern, "a heater")
        add_right(message, word, "heater")
    add_wrong(
        add_message("I saw cat.", sent_at="2026-01-01T09:00:00.000000Z"), pattern, "cat", "a cat"
    )
    take(at(-1, 11), "reply", "Your task: offer the client a call.", chat="bot", host="orca")
    no(at(), NOTHING_OPEN)


def test_an_open_pattern_that_is_not_due() -> None:
    ready(story=False)
    pattern = add_item("pattern", "article", "article", first_due="2026-04-01")
    add_wrong(add_message("I saw cat."), pattern, "cat", "a cat")
    assert decide(at()).send


def test_an_open_word() -> None:
    ready(story=False)
    add_item("word", "heater", "heater")
    assert decide(at()).send


def _three_openers() -> None:
    ready()
    for day in (0, 2, 6):
        send(at(day))
    no(at(7), WAITING)


def test_a_message_in_any_host_answers() -> None:
    _three_openers()
    take(at(6, 20), "message", "I am back.", chat="other", host="codex")
    assert decide(at(7)).send


def test_a_message_of_an_unknown_form_answers() -> None:
    ready()
    send(at())
    no(at(1), WAITING)
    with memory_at(at(0, 19)) as memory:
        memory.take_event(HostEvent("message", "codex", "other", "9", "", unknown_form=True))
    assert rows("SELECT state FROM messages WHERE host_message_id = '9'") == [("unknown_form",)]
    assert decide(at(1)).send


def test_the_window_ends_with_the_day() -> None:
    ready()
    add_setting("opener_hour", "23:00")
    assert decide(at(0, 23)).send
    no(at(1, 0), NOT_THE_HOUR)


def test_the_clock_change() -> None:
    ready()
    remember(at(-1, 11), "time_zone", "Etc/UTC")
    remember(at(-1, 12), "time_zone", "Europe/Lisbon")
    assert decide("2026-03-29T17:00:00+00:00").send


@pytest.mark.parametrize(("value", "hour"), [(None, "18:00"), ("08:00", "08:00")])
def test_the_opener_times(value: str | None, hour: str) -> None:
    ready()
    if value:
        add_setting("opener_hour", value)
    with memory_at(at()) as memory:
        assert memory.opener_times() == OpenerTimes("Europe/Lisbon", hour)
