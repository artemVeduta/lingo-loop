from __future__ import annotations

from dataclasses import dataclass

import click

KEY_LINE = "Up and Down move, Space selects, Enter continues, Esc stops"

_KEYS = {
    "\r": "enter",
    "\n": "enter",
    " ": "toggle",
    "\x1b": "escape",
    "\x1b[A": "up",
    "\x00H": "up",
    "\x1b[B": "down",
    "\x00P": "down",
    "\x1b[C": "right",
    "\x00M": "right",
    "\x1b[D": "left",
    "\x00K": "left",
}


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    state: str
    selectable: bool
    selected: bool


def _read_key() -> str:
    try:
        key = click.getchar()
    except (KeyboardInterrupt, EOFError):
        raise click.Abort from None
    if key == "\x03":
        raise click.Abort
    return _KEYS.get(key, "other")


def _draw(lines: list[str], drawn: int) -> int:
    """Write the lines over the `drawn` lines of the last view, and give their number."""
    if drawn:
        click.echo(f"\x1b[{drawn}F\x1b[J", nl=False)
    for line in lines:
        click.echo(line)
    return len(lines)


def choose(items: list[MenuItem]) -> list[str] | None:
    """Give the keys of the selected items, or `None` after Esc."""
    stops = [index for index, item in enumerate(items) if item.selectable]
    selected = {item.key for item in items if item.selectable and item.selected}
    at = 0
    drawn = 0
    note: list[str] = []
    while True:
        lines: list[str] = []
        for index, item in enumerate(items):
            pointer = ">" if stops and index == stops[at] else " "
            box = "x" if item.key in selected else " "
            lines.append(f"  {pointer} [{box}] {item.label:<14} {item.state}")
        drawn = _draw([*lines, KEY_LINE, *note], drawn)
        note = []
        key = _read_key()
        if key == "escape":
            return None
        if key in ("up", "down") and stops:
            at = (at + (1 if key == "down" else -1)) % len(stops)
        elif key == "toggle" and stops:
            selected ^= {items[stops[at]].key}
        elif key == "enter":
            if selected:
                return [item.key for item in items if item.key in selected]
            note = ["Select at least one."]


def confirm(question: str) -> bool | None:
    """Ask a question that starts on "No", and give `None` after Esc."""
    yes = False
    drawn = 0
    while True:
        no_mark, yes_mark = (" ", ">") if yes else (">", " ")
        drawn = _draw([question, f"  {no_mark} No", f"  {yes_mark} Yes", KEY_LINE], drawn)
        key = _read_key()
        if key == "escape":
            return None
        if key == "enter":
            return yes
        if key != "other":
            yes = not yes
