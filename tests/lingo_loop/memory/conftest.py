from __future__ import annotations

from datetime import UTC, datetime, timedelta

from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import (
    FoundMessage,
    FoundSource,
    HostEvent,
    ImportCall,
    Memory,
    open_memory,
    prepare_memory,
)

STAMP = "2026-03-01T09:00:00.000000Z"
OLD = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)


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
    kind: str = "learner",
    channel: str = "app",
    provider: str | None = None,
) -> str | None:
    """Give one host event to the memory, with the text as the default message id."""
    if event == "message" and message_id is None:
        message_id = text
    with memory_at(moment) as memory:
        return memory.take_event(
            HostEvent(
                event,  # pyright: ignore[reportArgumentType]
                host,
                chat,
                message_id,
                text,
                compacted,
                provider=provider,
                kind=kind,  # pyright: ignore[reportArgumentType]
                channel=channel,  # pyright: ignore[reportArgumentType]
            )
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


def add_message(text: str, origin: str = "live", sent_at: str = STAMP) -> int:
    """Make one stored message in one made chat."""
    found = rows("SELECT id FROM chats WHERE host_chat_id = 'made'")
    chat = (
        found[0][0]
        if found
        else insert("chats", host="claude_code", host_chat_id="made", changed_at=STAMP)
    )
    return insert(
        "messages",
        chat_id=chat,
        host_message_id=text,
        origin=origin,
        text=text,
        sent_at=sent_at,
        day=sent_at[:10],
    )


def add_item(
    kind: str,
    key: str,
    label: str,
    created_day: str = "2026-03-01",
    first_due: str | None = None,
) -> int:
    """Make one pattern or saved word."""
    return insert(
        "items",
        kind=kind,
        key=key,
        label=label,
        tag="articles" if kind == "pattern" else None,
        added_by="learner" if kind == "word" else None,
        created_day=created_day,
        first_due=first_due,
    )


def add_wrong(
    message: int,
    item: int | None,
    quote: str,
    better: str,
    *,
    unaided: int = 0,
    changes_meaning: int = 0,
) -> None:
    """Make one wrong use."""
    insert(
        "uses",
        item_id=item,
        message_id=message,
        result="wrong",
        quote=quote,
        better=better,
        unaided=unaided,
        changes_meaning=changes_meaning,
        old_tag=None if item else "tense",
    )


def add_right(message: int, item: int, quote: str, unaided: int = 1) -> None:
    """Make one right use."""
    insert(
        "uses",
        item_id=item,
        message_id=message,
        result="right",
        quote=quote,
        unaided=unaided,
    )


def add_fact(kind: str, text: str, on_day: str | None = None, closed_at: str | None = None) -> None:
    """Make one fact."""
    insert("facts", kind=kind, text=text, on_day=on_day, created_at=STAMP, closed_at=closed_at)


def add_level(skill: str, band: str, source: str, message: int, **values: object) -> None:
    """Make one level of a skill."""
    insert(
        "levels",
        skill=skill,
        band=band,
        source=source,
        message_id=message,
        **{"created_at": STAMP, **values},
    )


def add_setting(name: str, value: str) -> None:
    """Make one setting."""
    insert("settings", name=name, value=value, updated_at=STAMP)


def said(day: str, text: str | None = None, origin: str = "live") -> int:
    """Make one message of a day, or give the one that was made for it."""
    text = text or f"A text of {day}."
    found = rows(f"SELECT id FROM messages WHERE host_message_id = '{text}'")
    if found:
        return int(str(found[0][0]))
    return add_message(text, origin, f"2026-{day}T09:00:00.000000Z")


def source(name: str, *texts: str, after: timedelta = timedelta()) -> FoundSource:
    """Make a source with one minute between the messages and the last text as the newest."""
    return FoundSource(
        name,
        tuple(
            FoundMessage(text, OLD + after + timedelta(minutes=n)) for n, text in enumerate(texts)
        ),
    )


def call(*found: FoundSource, provider: str | None = "anthropic", **fields: object) -> str:
    with memory_at("2026-03-02T10:00:00Z") as memory:
        return memory.import_messages(
            ImportCall.model_validate(fields), found, "claude_code", provider
        )


def yes_import(*found: FoundSource) -> str:
    """Say yes in the chat, and import all the given sources."""
    take("2026-03-02T10:00:00Z", "message", "yes please")
    return call(*found, action="import", sources=[s.name for s in found], yes="yes please")
