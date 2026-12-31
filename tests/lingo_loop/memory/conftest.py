from __future__ import annotations

from datetime import datetime

from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import HostEvent, Memory, open_memory, prepare_memory


def memory_at(moment: str) -> Memory:
    """Open the one made memory of the test with a clock that stands at `moment`."""
    folder = current_folder()

    def clock() -> datetime:
        return datetime.fromisoformat(moment)

    if not folder.memory.exists():
        prepare_memory(folder, clock, "Europe/Lisbon")
    return open_memory(folder, clock)


def take(
    moment: str,
    event: str,
    text: str = "",
    *,
    chat: str = "1",
    message_id: str | None = None,
    host: str = "claude_code",
    compacted: bool = False,
) -> str | None:
    """Give one host event to the memory, with the text as the default message id."""
    if event == "message" and message_id is None:
        message_id = text
    with memory_at(moment) as memory:
        return memory.take_event(
            HostEvent(event, host, chat, message_id, text, compacted)  # pyright: ignore[reportArgumentType]
        )


def rows(sql: str) -> list[tuple[object, ...]]:
    with memory_at("2026-03-02T10:00:00Z") as memory:
        return memory.db.execute(sql).fetchall()


def insert(table: str, **values: object) -> int:
    """Make one row that a later operation of the memory will write."""
    names = ", ".join(values)
    marks = ", ".join("?" * len(values))
    with memory_at("2026-03-02T10:00:00Z") as memory:
        row = memory.db.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(values.values())
        )
        assert row.lastrowid is not None
        return row.lastrowid


def entries(state: str, heading: str) -> list[str]:
    """Give the entries below one heading of a state text."""
    lines = state.split("\n")
    if heading not in lines:
        return []
    found: list[str] = []
    for line in lines[lines.index(heading) + 1 :]:
        if not line.startswith("- "):
            break
        found.append(line[2:])
    return found
