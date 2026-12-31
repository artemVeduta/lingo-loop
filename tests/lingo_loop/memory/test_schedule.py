from __future__ import annotations

from datetime import date, timedelta

from lingo_loop.memory.numbers import RETURN_STEPS
from lingo_loop.memory.schedule import Standing, free_day, standing

DAY = date(2026, 3, 1)


def at(n: int) -> date:
    return DAY + timedelta(n)


def after(*uses: tuple[int, bool], first: int = 1) -> Standing:
    return standing([(at(n), right) for n, right in uses], at(first), RETURN_STEPS)


def rights(*days: int) -> list[tuple[int, bool]]:
    return [(day, True) for day in days]


def test_free_day_spreads() -> None:
    tomorrow = date(2026, 3, 3)
    taken: dict[date, int] = {}
    for _ in range(7):
        day = free_day(taken, tomorrow, 3)
        taken[day] = taken.get(day, 0) + 1

    assert taken == {tomorrow: 3, tomorrow + timedelta(1): 3, tomorrow + timedelta(2): 1}


def test_no_use_returns_on_the_first_day() -> None:
    assert after() == Standing(at(1), None)


def test_each_right_day_moves_one_step() -> None:
    assert after((0, False), *rights(1)).next_day == at(4)
    assert after((0, False), *rights(1, 4)).next_day == at(11)
    assert after((0, False), *rights(1, 4, 11)).next_day == at(25)


def test_two_right_uses_of_a_day_move_one_step() -> None:
    mistake, right = (date(2026, 3, 2), False), (date(2026, 3, 3), True)
    first = date(2026, 3, 3)

    assert standing([mistake, right], first, RETURN_STEPS).next_day == date(2026, 3, 6)

    twice = [(date(2026, 3, 4), True)] * 2
    assert standing([mistake, right, *twice], first, RETURN_STEPS).next_day == date(2026, 3, 11)


def test_the_last_step_repeats() -> None:
    assert after(*rights(1, 2, 3, 4)) == Standing(at(4 + 30), None)
    assert after(*rights(1, 2, 3, 4, 5)) == Standing(at(5 + 30), None)


def test_a_wrong_use_goes_back_to_the_first_step() -> None:
    assert after((0, False), (1, True), (4, True), (5, False), (5, True)).next_day == at(6)


def test_learned_needs_days_span_and_share() -> None:
    nine_of_ten = [*rights(1, 1, 1, 8, 8, 8, 15, 15, 15), (8, False)]
    seven_of_ten = [*rights(1, 1, 8, 8, 15, 15, 15), (8, False), (8, False), (8, False)]

    assert after(*nine_of_ten) == Standing(None, at(15))
    assert after(*rights(1, 2, 3)).learned_on is None
    assert after(*seven_of_ten).learned_on is None


def test_uses_before_the_window_do_not_count() -> None:
    assert after(*rights(1, 20, 31)).learned_on is None
    assert after(*rights(2, 20, 31)).learned_on == at(31)


def test_learned_stays_on_the_first_day() -> None:
    assert after(*rights(1, 8, 15, 20)) == Standing(None, at(15))


def test_learned_ends_with_a_wrong_use() -> None:
    learned_then_wrong = [*rights(1, 8, 15), (20, False)]

    assert after(*learned_then_wrong) == Standing(at(21), None)
    assert after(*learned_then_wrong, (21, True)) == Standing(at(24), None)


def test_a_wrong_use_on_the_day_of_learned_keeps_the_item_open() -> None:
    history = [*rights(1, 8, 8, 15), (15, False)]

    assert after(*history) == Standing(at(16), None)
    assert after(*history, (16, True)) == Standing(at(19), None)


def test_only_uses_after_the_wrong_one_count_for_the_next_learned() -> None:
    assert after(*rights(1, 8, 15), (16, False), (17, True)).learned_on is None


def test_uses_that_are_not_unaided_never_come_here() -> None:
    assert after(*rights(1, 8, 15)).learned_on == at(15)
