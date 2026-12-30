from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from language_tutor.dal import sqlite_store


class _FailingPragmaConnection:
    row_factory: object = None
    closed = False

    def execute(self, sql: str) -> None:
        raise sqlite3.OperationalError("pragma failed")

    def close(self) -> None:
        self.closed = True


def test_connect_closes_connection_when_foreign_keys_pragma_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _FailingPragmaConnection()
    monkeypatch.setattr(sqlite_store.sqlite3, "connect", lambda _path: fake)
    with pytest.raises(sqlite3.OperationalError):
        sqlite_store.connect(tmp_path / "t.db")
    assert fake.closed
