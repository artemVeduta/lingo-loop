from __future__ import annotations

from collections.abc import Iterator

import click
import pytest

from lingo_loop.terminal.menu import MenuItem, choose, confirm

KEY_LINE = "Up and Down move, Space selects, Enter continues, Esc stops"
UP, DOWN, ESC = "\x1b[A", "\x1b[B", "\x1b"


@pytest.fixture()
def press(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Give the menu whole keys, and keep the keys that it did not read."""
    keys: list[str] = []
    monkeypatch.setattr(click, "getchar", lambda: keys.pop(0))
    yield keys


def _items() -> list[MenuItem]:
    return [
        MenuItem("a", "Alpha", "ready", True, False),
        MenuItem("b", "Beta", "blocked", False, False),
        MenuItem("c", "Gamma", "ready", True, False),
    ]


def test_one_esc_stops(press: list[str]) -> None:
    press += [ESC, "not read"]
    assert choose(_items()) is None
    assert press == ["not read"]


def test_arrows_skip_an_item_that_cannot_be_selected(press: list[str]) -> None:
    press += [DOWN, " ", "\r"]
    assert choose(_items()) == ["c"]


def test_focus_starts_on_the_first_selectable_item(press: list[str]) -> None:
    press += [" ", "\r"]
    assert choose(_items()[1:]) == ["c"]


def test_selected_items_come_back_in_list_order(press: list[str]) -> None:
    items = [MenuItem("a", "Alpha", "ready", True, False), MenuItem("c", "C", "ready", True, True)]
    press += [" ", "\r"]
    assert choose(items) == ["a", "c"]


def test_enter_needs_one_selected_item(
    press: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    press += ["\r", UP, " ", "\r"]
    assert choose(_items()) == ["c"]
    assert "Select at least one." in capsys.readouterr().out


def test_confirm_starts_on_no(press: list[str]) -> None:
    press += ["\r"]
    assert confirm("Apply the plan?") is False


def test_confirm_moves_to_yes(press: list[str]) -> None:
    press += [DOWN, "\r"]
    assert confirm("Apply the plan?") is True


def test_confirm_stops_on_esc(press: list[str]) -> None:
    press += [ESC]
    assert confirm("Apply the plan?") is None


def test_ctrl_c_stops(press: list[str]) -> None:
    press += ["\x03"]
    with pytest.raises(click.Abort):
        choose(_items())


def test_ctrl_c_of_the_real_terminal_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt() -> str:
        raise KeyboardInterrupt

    monkeypatch.setattr(click, "getchar", interrupt)
    with pytest.raises(click.Abort):
        confirm("Apply the plan?")


def test_key_line_is_always_visible(press: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    press += [DOWN, ESC, ESC]
    choose(_items())
    assert capsys.readouterr().out.count(KEY_LINE) == 2  # the first view and one redraw
    confirm("Apply the plan?")
    assert KEY_LINE in capsys.readouterr().out
