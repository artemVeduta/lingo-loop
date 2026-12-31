from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from lingo_loop.old_skills import OldFiles, Removed, find_old_files, remove_old_files
from tests.lingo_loop.old_releases import COMMITS, REPO, TARGETS, released, write_old

FOLDERS = {
    "claude_code": ".claude",
    "codex": ".codex",
    "hermes": ".hermes",
    "openclaw": ".openclaw",
}
BOOK = "skills/tutor-book/SKILL.md"


def _remove() -> Removed:
    return remove_old_files(find_old_files().remove)


@contextmanager
def with_mode(path: Path, mode: int) -> Iterator[None]:
    before = path.stat().st_mode
    path.chmod(mode)
    try:
        yield
    finally:
        path.chmod(before)


def test_the_list_is_what_the_releases_have() -> None:
    known = json.loads((REPO / "src/lingo_loop/old_skills.json").read_text(encoding="utf-8"))
    assert set(known) == {"skills", *TARGETS}
    for app, targets in TARGETS.items():
        listed = {**known["skills"], **known[app]}
        assert set(listed) == set(targets)
        for target in targets:
            found = (released(app, target, version) for version in COMMITS)
            hashes = {hashlib.sha256(data).hexdigest() for data in found if data is not None}
            assert set(listed[target]) == hashes, (app, target)


def test_the_old_files_of_claude_code_go(home: Path) -> None:
    root = home / ".claude"
    written = write_old(root, "claude_code", "0.1.5", only="skills/")
    written += write_old(root, "claude_code", "0.1.2", only="plugins/")

    done = _remove()

    assert sorted(done.removed) == sorted(written)
    assert not done.kept and not done.failed
    assert not any(path.exists() for path in written)
    assert list((root / "skills").iterdir()) == []
    assert list((root / "plugins").iterdir()) == []


@pytest.mark.parametrize("version", COMMITS)
@pytest.mark.parametrize("app", FOLDERS)
def test_each_release_goes(home: Path, app: str, version: str) -> None:
    root = home / FOLDERS[app]
    written = write_old(root, app, version)

    _remove()

    assert not any(path.exists() for path in written)
    assert not [*root.rglob("tutor-*"), *root.rglob("lingo-loop")]


@pytest.mark.parametrize("linked", [False, True])
def test_one_folder_counts_one_time(
    home: Path, monkeypatch: pytest.MonkeyPatch, linked: bool
) -> None:
    written = write_old(home / ".codex", "codex", "0.1.5", only="skills/")
    if linked:
        (home / "link").symlink_to(home / ".codex")
        monkeypatch.setenv("CODEX_HOME", str(home / "link"))

    found = find_old_files()

    assert len(found.remove) == len(written)
    assert sorted(path.resolve() for path in found.remove) == sorted(written)
    assert not found.kept


def test_the_folders_that_are_searched(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / "claude-env"))
    monkeypatch.setenv("CODEX_HOME", str(home / "codex-env"))
    monkeypatch.setenv("HERMES_HOME", str(home / "hermes-env" / "profiles" / "other"))
    monkeypatch.setenv("OPENCLAW_HOME", str(home / "openclaw-env"))
    folders = {
        "claude-env": "claude_code",
        ".claude": "claude_code",
        "codex-env": "codex",
        ".codex": "codex",
        "hermes-env/profiles/other": "hermes",
        "hermes-env": "hermes",
        ".hermes": "hermes",
        "openclaw-env/.openclaw": "openclaw",
        ".openclaw": "openclaw",
    }
    written = [
        path
        for folder, app in folders.items()
        for path in write_old(home / folder, app, "0.1.5", only=BOOK)
    ]

    assert sorted(find_old_files().remove) == sorted(written)


def test_one_file_of_an_older_release(home: Path) -> None:
    [path] = write_old(home / ".claude", "claude_code", "0.1.4", only="skills/tutor-vocab/SKILL")

    _remove()

    assert not path.parent.exists()
    assert path.parent.parent.is_dir()


@pytest.mark.parametrize(
    "change",
    [lambda data: data + b"mine\n", lambda data: data.replace(b"\n", b"\r\n")],
    ids=["added line", "CRLF"],
)
def test_a_changed_file_stays(home: Path, change: object) -> None:
    [path] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)
    assert callable(change)
    data = change(path.read_bytes())
    path.write_bytes(data)

    found = find_old_files()
    _remove()

    assert found == OldFiles([], [path])
    assert path.read_bytes() == data


@pytest.mark.parametrize("ends", [b"\r\n", b"\n"], ids=["CRLF", "LF"])
def test_an_old_file_goes_on_windows(
    home: Path, monkeypatch: pytest.MonkeyPatch, ends: bytes
) -> None:
    [path] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)
    path.write_bytes(path.read_bytes().replace(b"\n", ends))
    monkeypatch.setattr(sys, "platform", "win32")

    done = _remove()

    assert done == Removed(removed=[path])
    assert not path.parent.exists()


def test_a_changed_file_stays_on_windows(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    [path] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n") + b"mine\r\n")
    monkeypatch.setattr(sys, "platform", "win32")

    assert find_old_files() == OldFiles([], [path])


@pytest.mark.parametrize("link", [BOOK, "skills/tutor-book", "skills"])
def test_a_link_stays(home: Path, link: str) -> None:
    [path] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)
    at = home / ".claude" / link
    target = home / "dotfiles" / at.name
    target.parent.mkdir()
    at.rename(target)
    at.symlink_to(target)
    data = path.read_bytes()

    found = find_old_files()
    remove_old_files([path])

    assert found == OldFiles([], [path])
    assert at.is_symlink()
    assert path.read_bytes() == data


def test_a_file_of_the_person_stays(home: Path) -> None:
    written = write_old(home / ".claude", "claude_code", "0.1.5", only="skills/tutor-writing/")
    notes = home / ".claude" / "skills" / "tutor-writing" / "notes.txt"
    notes.write_text("mine", encoding="utf-8")

    _remove()

    assert not any(path.exists() for path in written)
    assert notes.read_text(encoding="utf-8") == "mine"


def test_a_file_that_cannot_go(home: Path) -> None:
    root = home / ".claude"
    [book] = write_old(root, "claude_code", "0.1.5", only=BOOK)
    [judge] = write_old(root, "claude_code", "0.1.5", only="skills/tutor-judge/")

    with with_mode(book.parent, 0o500):
        done = _remove()

    assert done.removed == [judge]
    [(path, error)] = done.failed
    assert path == book and "Permission denied" in error
    assert book.exists() and not judge.exists()


def test_a_folder_that_cannot_be_listed(home: Path) -> None:
    [book] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)

    with with_mode(book.parent, 0o000):
        found = find_old_files()
        done = remove_old_files([book])

    assert found == OldFiles([], [], [book.parent])
    assert done == Removed(kept=[book])
    assert book.exists()


def test_a_closed_folder_counts_one_time(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = home / ".codex"
    folder.mkdir()
    (home / "link").symlink_to(folder)
    monkeypatch.setenv("CODEX_HOME", str(home / "link"))

    with with_mode(folder, 0o000):
        found = find_old_files()

    assert (found.remove, found.kept) == ([], [])
    assert [path.resolve() for path in found.hidden] == [folder]


def test_a_drive_that_is_not_ready(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    drive, lstat = home / "drive", Path.lstat
    monkeypatch.setenv("CODEX_HOME", str(drive))

    def not_ready(self: Path) -> os.stat_result:
        if self.is_relative_to(drive):
            raise OSError("the device is not ready")
        return lstat(self)

    # A locked drive of Windows shows no part of its path, also not its root.
    monkeypatch.setattr(Path, "lstat", not_ready)
    monkeypatch.setattr(os.path, "lexists", lambda _: False)

    assert find_old_files() == OldFiles([], [], [Path(home.anchor)])


def test_a_second_run_removes_the_rest(home: Path) -> None:
    written = write_old(home / ".claude", "claude_code", "0.1.5", only="skills/")
    planned = find_old_files().remove
    skills = sorted({path.relative_to(home / ".claude").parts[1] for path in written})
    assert len(skills) == 8
    first = [p for p in planned if p.relative_to(home / ".claude").parts[1] in skills[:4]]
    remove_old_files(first)

    done = _remove()

    assert sorted(done.removed) == sorted(set(planned) - set(first))
    assert not any(path.exists() for path in written)


def test_a_file_that_changed_after_the_plan(home: Path) -> None:
    [path] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)
    planned = find_old_files().remove
    path.write_bytes(b"mine")

    done = remove_old_files(planned)

    assert done == Removed(kept=[path])
    assert path.read_bytes() == b"mine"


def test_no_old_file(home: Path) -> None:
    assert find_old_files() == OldFiles([], [])
    assert _remove() == Removed()
    assert list(home.iterdir()) == []


@pytest.mark.parametrize("link, real", [(".codex", ".claude"), (".claude", ".codex")])
def test_two_apps_share_a_folder(home: Path, link: str, real: str) -> None:
    [book] = write_old(home / real, "claude_code", "0.1.5", only=BOOK)
    [judge] = write_old(home / real, "claude_code", "0.1.5", only="skills/tutor-judge/")
    judge.write_bytes(b"mine")
    (home / link).mkdir()
    (home / link / "skills").symlink_to(home / real / "skills")

    found = find_old_files()
    done = remove_old_files(found.remove)

    assert found == OldFiles([book], [judge])
    assert done == Removed(removed=[book])
    assert not book.exists()
    assert (home / link / "skills").is_symlink()


def test_two_apps_link_to_one_folder_of_the_person(home: Path) -> None:
    [book] = write_old(home / "dotfiles", "claude_code", "0.1.5", only=BOOK)
    for app in (".claude", ".codex"):
        (home / app).mkdir()
        (home / app / "skills").symlink_to(home / "dotfiles" / "skills")

    assert find_old_files() == OldFiles([], [home / ".claude" / BOOK])
    assert book.exists()


@pytest.mark.parametrize("link", [BOOK, "skills/tutor-book"])
def test_a_lower_link_to_a_file_of_another_app_stays(home: Path, link: str) -> None:
    [book] = write_old(home / ".claude", "claude_code", "0.1.5", only=BOOK)
    at = home / ".codex" / link
    at.parent.mkdir(parents=True)
    at.symlink_to(home / ".claude" / link)

    found = find_old_files()
    remove_old_files(found.remove)

    assert found == OldFiles([book], [home / ".codex" / BOOK])
    assert not book.exists()
    assert at.is_symlink()
