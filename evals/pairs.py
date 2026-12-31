"""The unlabelled pairs of the old and the new teacher for the owner, and their key."""

import os
import random
import subprocess
from pathlib import Path
from typing import NamedTuple

from evals import EvalError
from evals.case_file import LoadedCase
from evals.judge import result_hash
from evals.saved_reply import final_file, read_reply
from evals.settings import EVALS

PAIRS = 10
_INTRO = "Read each pair. Which teacher do you want to continue with? Write the number and A or B."


class _Pair(NamedTuple):
    loaded: LoadedCase
    old: str
    new: str


def _pairs(cases: list[LoadedCase], text_hash: str, evals: Path) -> list[_Pair]:
    """Give each case with an old reply and a first new reply that are both current."""
    found: list[_Pair] = []
    for loaded in cases:
        name, home = loaded.case.name, loaded.home(evals)
        old = read_reply(home, f"old/{name}")
        new = read_reply(home, final_file(name, 1))
        case_hash = result_hash(loaded.hash)
        if old is None or new is None or new.text_hash != text_hash:
            continue
        if old.case_hash == new.case_hash == case_hash:
            found.append(_Pair(loaded, old.reply, new.reply))
    return found


def _tracked(path: Path, existing: Path) -> bool:
    """Say if the path is in a work tree of git and not ignored."""
    if not any((folder / ".git").exists() for folder in (existing, *existing.parents)):
        return False
    command = ["git", "-C", str(existing), "check-ignore", "-q", str(path)]
    # Each exit code but 0 refuses the path, so an error of git does not let a text into a commit.
    return subprocess.run(command, capture_output=True, check=False).returncode != 0


def _check_folder(folder: Path, files: tuple[Path, Path]) -> None:
    existing = next(path for path in (folder, *folder.parents) if path.exists())
    if not existing.is_dir():
        raise EvalError(f"{existing} is not a folder")
    for path in files:
        if os.path.lexists(path):
            raise EvalError(f"{path} is there, and a new run would not agree with it")
        if _tracked(path, existing):
            raise EvalError(f"git tracks {folder}: give a folder that git ignores or outside git")


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.split("\n"))


def write_pairs(
    cases: list[LoadedCase],
    text_hash: str,
    folder: Path,
    *,
    evals: Path = EVALS,
    rng: random.Random | None = None,
) -> tuple[Path, Path]:
    """Write `pairs.md` with no label and `key.md`, and give their paths."""
    folder = folder.resolve()
    files = folder / "pairs.md", folder / "key.md"
    _check_folder(folder, files)
    found = _pairs(cases, text_hash, evals)
    if len(found) < PAIRS:
        raise EvalError(f"there are only {len(found)} pairs of current replies, not {PAIRS}")
    rng = rng or random.Random()
    pairs, key = [_INTRO], ["# Key"]
    for number, (loaded, old, new) in enumerate(rng.sample(found, PAIRS), 1):
        sides = [("old", old), ("new", new)]
        rng.shuffle(sides)
        (a, first), (b, second) = sides
        pairs += [
            f"## Pair {number}",
            f"**Situation:** {loaded.case.situation.strip()}",
            "**The learner writes:**",
            _quote(loaded.case.message.strip()),
            "### A",
            _quote(first),
            "### B",
            _quote(second),
        ]
        key.append(f"{number}: A = {a}, B = {b} ({loaded.case.name})")
    folder.mkdir(parents=True, exist_ok=True)
    for path, blocks in zip(files, (pairs, key), strict=True):
        path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return files
