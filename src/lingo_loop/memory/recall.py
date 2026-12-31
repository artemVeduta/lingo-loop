"""The reading of the memory by the model."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from lingo_loop.memory.calls import RecallCall
from lingo_loop.memory.database import reading
from lingo_loop.memory.state_text import read_state, render


def recall(db: sqlite3.Connection, path: Path, now: datetime, call: RecallCall) -> str:
    """Give what the call names, which is only the state text of this moment."""
    with reading(path):
        return render(read_state(db, now, None))
