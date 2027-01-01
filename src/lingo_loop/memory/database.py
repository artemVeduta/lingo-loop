"""The SQLite file of the memory: open, prepare, transaction, copy and log."""

from __future__ import annotations

import os
import secrets
import sqlite3
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from lingo_loop.errors import RUN_INIT, TutorError
from lingo_loop.learner_folder import LearnerFolder
from lingo_loop.memory.numbers import LOCK_SECONDS

Clock = Callable[[], datetime]
STEPS = Path(__file__).parent / "steps"
CANNOT_READ = "MEMORY STATUS: cannot read"
CANNOT_KEEP = "MEMORY STATUS: cannot keep"
_DAMAGED = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def system_clock() -> datetime:
    return datetime.now(UTC)


class MemoryUnavailable(TutorError):
    """The memory cannot be used: a status line for the model and an action for a person."""

    def __init__(self, status_line: str, summary: str, action: str) -> None:
        super().__init__(summary, action)
        self.status_line = status_line


class MemoryDamaged(MemoryUnavailable):
    """The file is damaged or is not our memory."""


@dataclass(frozen=True)
class Prepared:
    state: Literal["made", "changed", "ready"]
    copy: Path | None


def damaged(path: Path) -> MemoryDamaged:
    return MemoryDamaged(
        CANNOT_READ,
        f"The file {path} is damaged or is not a lingo-loop memory.",
        f"Ask for help with the file {path}. Do not delete or move it.",
    )


def _cannot_keep(summary: str) -> MemoryUnavailable:
    return MemoryUnavailable(
        CANNOT_KEEP,
        summary,
        "Close other programs that use the memory, examine the disk space and try again.",
    )


def _is_damage(error: sqlite3.Error) -> bool:
    # The low byte is the primary result code of SQLite.
    return getattr(error, "sqlite_errorcode", 0) & 0xFF in _DAMAGED


@contextmanager
def reading(path: Path) -> Generator[None]:
    """Change each SQLite error of a read of `path` into `MemoryUnavailable`."""
    try:
        yield
    except sqlite3.Error as error:
        if _is_damage(error):
            raise damaged(path) from error
        raise MemoryUnavailable(
            CANNOT_READ,
            f"The memory {path} cannot be read: {error}.",
            "Close other programs that use the memory and try again.",
        ) from error


@contextmanager
def _failures() -> Generator[None]:
    """Change an error of the file into `MemoryUnavailable`, and let an error of the program pass."""
    try:
        yield
    except sqlite3.DatabaseError as error:
        if _is_damage(error):
            raise MemoryUnavailable(
                CANNOT_READ,
                "The memory file is damaged.",
                "Ask for help. Do not delete or move the file.",
            ) from error
        if isinstance(error, sqlite3.OperationalError):
            raise _cannot_keep(f"The memory cannot be changed: {error}.") from error
        raise


@contextmanager
def write(db: sqlite3.Connection) -> Generator[None]:
    """Run one transaction that takes the write lock at its start."""
    with _failures():
        try:
            db.execute("BEGIN IMMEDIATE")
            yield
            db.execute("COMMIT")
        finally:
            if db.in_transaction:
                with suppress(sqlite3.Error):
                    db.execute("ROLLBACK")


def open_cleanup(db: sqlite3.Connection) -> None:
    """Mark in the transaction of a delete that the file still needs its cleanup."""
    # Each delete has its own number, so that a cleanup cannot close the mark of a later delete.
    db.execute(f"PRAGMA application_id = {secrets.randbelow(2**31 - 1) + 1}")


def _cleanup_mark(db: sqlite3.Connection) -> int:
    return db.execute("PRAGMA application_id").fetchone()[0]


def cleanup_is_open(db: sqlite3.Connection) -> bool:
    return _cleanup_mark(db) != 0


def clean(db: sqlite3.Connection) -> None:
    """Finish an open cleanup, or leave it for the next call when the file is in use."""
    # The rows are gone already, so a failure here must not change the answer of the caller.
    with suppress(sqlite3.Error, MemoryUnavailable):
        if not (mark := _cleanup_mark(db)):
            return
        # `secure_delete` leaves copies that SQLite made when it moved rows.
        db.execute("VACUUM")
        (busy, *_) = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            return
        with write(db):
            if _cleanup_mark(db) == mark:
                db.execute("PRAGMA application_id = 0")


def storable(text: str) -> str:
    """Change each lone surrogate to "?", because SQLite cannot store it."""
    return text.encode("utf-8", "replace").decode("utf-8")


def time_text(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def learner_time(db: sqlite3.Connection, moment: datetime) -> datetime:
    (zone,) = db.execute("SELECT value FROM settings WHERE name = 'time_zone'").fetchone()
    return moment.astimezone(ZoneInfo(zone))


def learner_day(db: sqlite3.Connection, moment: datetime) -> date:
    return learner_time(db, moment).date()


def _steps() -> dict[int, Path]:
    return {int(path.stem): path for path in sorted(STEPS.glob("*.sql"))}


def needed_version() -> int:
    return max(_steps())


def _connect(path: Path) -> sqlite3.Connection:
    """Open a file that is there, because `mode=rw` never makes one."""
    db = sqlite3.connect(
        f"{path.as_uri()}?mode=rw", uri=True, timeout=LOCK_SECONDS, isolation_level=None
    )
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
    except sqlite3.Error:
        db.close()
        raise
    return db


def _version(db: sqlite3.Connection, path: Path) -> int:
    """Give the version of our memory, and refuse a file that this program cannot know."""
    version: int = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        raise damaged(path)
    if version > needed_version():
        raise MemoryUnavailable(
            CANNOT_READ,
            f"The memory {path} is from a newer lingo-loop.",
            "Update lingo-loop.",
        )
    return version


def connect_current(path: Path) -> sqlite3.Connection:
    """Open the memory that has the version of the program, and change nothing."""
    if not path.exists():
        raise MemoryUnavailable(CANNOT_READ, f"There is no memory file {path}.", RUN_INIT)
    with reading(path):
        db = _connect(path)
        try:
            if _version(db, path) < needed_version():
                raise MemoryUnavailable(CANNOT_READ, f"The memory {path} is old.", RUN_INIT)
        except BaseException:
            db.close()
            raise
    return db


def check(db: sqlite3.Connection, path: Path) -> None:
    with reading(path):
        result = db.execute("PRAGMA quick_check").fetchall()
    if result != [("ok",)]:
        raise damaged(path)


def _new_private_file(path: Path) -> None:
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))


def _private_folder(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)


def copy_memory(db: sqlite3.Connection, folder: LearnerFolder, version: int, now: datetime) -> Path:
    """Copy the memory to `backups/`, and keep only this copy."""
    stamp = now.astimezone(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    copy = folder.backups / f"memory-v{version}-{stamp}.sqlite3"
    try:
        _private_folder(folder.backups)
        _new_private_file(copy)
        try:
            with closing(sqlite3.connect(copy)) as target:
                db.backup(target)
        except BaseException:
            copy.unlink()
            raise
        for old in folder.backups.glob("memory-v*"):
            if old != copy:
                old.unlink()
    except (OSError, sqlite3.Error) as error:
        raise _cannot_keep(f"The copy {copy} cannot be made: {error}.") from error
    return copy


def delete_copies(folder: LearnerFolder) -> None:
    """Delete each copy of the memory, because a copy also has what the learner deletes."""
    try:
        for copy in folder.backups.glob("*"):
            copy.unlink()
    except OSError as error:
        raise _cannot_keep(f"The copies in {folder.backups} cannot be deleted: {error}.") from error


def _run_steps(db: sqlite3.Connection, version: int) -> None:
    """Run each step after `version`, each one with its number in one transaction."""
    for number, step in _steps().items():
        if number <= version:
            continue
        sql = step.read_text(encoding="utf-8")
        try:
            db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {number};\nCOMMIT;")
        except sqlite3.Error as error:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise _cannot_keep(f"Step {number} of the memory structure failed: {error}.") from error


def _store_time_zone(db: sqlite3.Connection, time_zone: str, now: datetime) -> None:
    # A stored zone stays, because the learner can change it in the chat.
    with write(db):
        db.execute(
            "INSERT OR IGNORE INTO settings (name, value, updated_at) VALUES ('time_zone', ?, ?)",
            (time_zone, time_text(now)),
        )


def _unfinished(path: Path) -> Path:
    return path.with_name(f"{path.name}.new")


def _remove_unfinished(path: Path) -> None:
    """Remove the new memory that did not get its name, and its log files."""
    for suffix in ("", "-wal", "-shm", "-journal"):
        Path(f"{_unfinished(path)}{suffix}").unlink(missing_ok=True)


def _make(path: Path, time_zone: str, now: datetime) -> None:
    """Make the memory under another name, so that a stopped run leaves no memory."""
    new = _unfinished(path)
    try:
        _new_private_file(new)
        with reading(new), closing(_connect(new)) as db:
            db.execute("PRAGMA journal_mode = WAL")
            _run_steps(db, 0)
            _store_time_zone(db, time_zone, now)
        # A hard link never replaces a file, and a rename does.
        os.link(new, path)
    finally:
        _remove_unfinished(path)


def _change(folder: LearnerFolder, time_zone: str, now: datetime) -> Prepared:
    path = folder.memory
    with reading(path), closing(_connect(path)) as db:
        version = _version(db, path)
        check(db, path)
        copy = None
        if version < needed_version():
            copy = copy_memory(db, folder, version, now)
            _run_steps(db, version)
        _store_time_zone(db, time_zone, now)
    return Prepared("changed" if copy else "ready", copy)


def prepare_memory(folder: LearnerFolder, clock: Clock, time_zone: str) -> Prepared:
    """Make the memory or bring its structure to the version of the program."""
    now = clock()
    try:
        _private_folder(folder.root)
        _remove_unfinished(folder.memory)
        if folder.memory.exists():
            return _change(folder, time_zone, now)
        _make(folder.memory, time_zone, now)
    except OSError as error:
        raise _cannot_keep(f"The memory {folder.memory} cannot be made: {error}.") from error
    return Prepared("made", None)
