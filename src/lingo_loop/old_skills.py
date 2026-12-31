"""Find and remove the files that version 0.1 installed in the folders of the apps."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from lingo_loop.hosts.claude_code.events import claude_home
from lingo_loop.hosts.codex.events import codex_home
from lingo_loop.hosts.hermes.events import hermes_home
from lingo_loop.hosts.openclaw.events import openclaw_home

# The hashes of each released file, by the path below the folder of its app.
_KNOWN = cast(
    "dict[str, dict[str, list[str]]]",
    json.loads((Path(__file__).parent / "old_skills.json").read_text(encoding="utf-8")),
)
# The old product did not make these folders for itself only, so they stay.
_SHARED_FOLDERS = ("skills", "plugins", "profiles")


@dataclass(frozen=True)
class OldFiles:
    remove: list[Path]
    kept: list[Path]
    hidden: list[Path] = field(default_factory=list[Path])
    """The folders that the rights of the person do not open."""


@dataclass(frozen=True)
class Removed:
    removed: list[Path] = field(default_factory=list[Path])
    kept: list[Path] = field(default_factory=list[Path])
    failed: list[tuple[Path, str]] = field(default_factory=list[tuple[Path, str]])


def _folders() -> dict[str, list[Path]]:
    """Give each folder in which version 0.1 could install the files of an app."""
    home = Path.home()
    # The old installer used `HERMES_HOME` as it is, also when it names a profile.
    named = os.environ.get("HERMES_HOME")
    return {
        "claude_code": [claude_home(), home / ".claude"],
        "codex": [codex_home(), home / ".codex"],
        "hermes": [
            *([Path(named).expanduser()] if named else []),
            hermes_home(),
            home / ".hermes",
        ],
        "openclaw": [openclaw_home() / ".openclaw", home / ".openclaw"],
    }


def _hidden_in(path: Path) -> Path | None:
    """Give the nearest folder that is there, when nobody can see if `path` is there."""
    try:
        path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        seen = (folder for folder in path.parents if os.path.lexists(folder))
        return next(seen, path.parents[-1])
    return None


def _is_old(path: Path, depth: int, hashes: list[str]) -> bool | None:
    """Tell if `path` is a released file with no link in its last `depth` parts, or nothing."""
    try:
        mode = path.lstat().st_mode
        below = [path, *path.parents][:depth]
        # Only a regular file is read, because a pipe blocks the reader.
        if not stat.S_ISREG(mode) or any(part.is_symlink() for part in below):
            return False
        data = path.read_bytes()
        if sys.platform == "win32":
            # Version 0.1 wrote its files in text mode, which gives CRLF on Windows.
            data = data.replace(b"\r\n", b"\n")
        return hashlib.sha256(data).hexdigest() in hashes
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError:
        return False


def find_old_files() -> OldFiles:
    """Give the old files that can go and the ones that stay, each file one time."""
    found: dict[str, tuple[tuple[bool, bool], Path]] = {}
    hidden: dict[str, Path] = {}
    for app, folders in _folders().items():
        for folder in folders:
            for target, hashes in (_KNOWN["skills"] | _KNOWN[app]).items():
                first, *rest = Path(target).parts
                path = folder / target
                if closed := _hidden_in(path):
                    hidden.setdefault(os.path.realpath(closed), closed)
                    continue
                old = _is_old(path, len(rest) + 1, hashes)
                if old is None:
                    continue
                # Apps can share the first folder by a link, but a lower link is a file of its own.
                key = os.path.join(os.path.realpath(folder / first), *rest)
                # A file that can go wins, then the path that does not go through the link.
                rank = (old, not os.path.islink(folder / first))
                if key not in found or rank > found[key][0]:
                    found[key] = (rank, path)
    return OldFiles(
        [path for (old, _), path in found.values() if old],
        [path for (old, _), path in found.values() if not old],
        list(hidden.values()),
    )


def _remove_empty_folders(path: Path) -> None:
    for folder in path.parents:
        if folder.name in _SHARED_FOLDERS:
            return
        try:
            folder.rmdir()
        except OSError:
            return


def remove_old_files(planned: list[Path]) -> Removed:
    """Remove each planned file that is still an old file."""
    now = find_old_files()
    done = Removed()
    for path in planned:
        if path in now.kept or _hidden_in(path):
            done.kept.append(path)
        elif path in now.remove:
            try:
                path.unlink()
            except OSError as error:
                done.failed.append((path, str(error)))
            else:
                done.removed.append(path)
                _remove_empty_folders(path)
    return done
