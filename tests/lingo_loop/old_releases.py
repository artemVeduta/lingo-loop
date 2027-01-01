"""The files that the releases of version 0.1 installed, as git has them."""

from __future__ import annotations

import subprocess
from functools import cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

COMMITS = {
    "0.1.0": "e4d41ff237d33973f97dfe99f0af9d47b17c7f0d",
    "0.1.1": "0f1c513bf9e2c6414aa3b56cfdd324454201fc8c",
    "0.1.2": "37065d5ecd6fa666a6ad5185520e818be6ef8cc9",
    "0.1.3": "022a90f6a781fe7056b1851aeb7febcf2a2d6814",
    "0.1.4": "66acb31e782329d9a46f3ba10f23311aeb1d7825",
    "0.1.5": "03d4e39805919e1436590a02d8c0586b28ea84a6",
    "last": "670c1c295d99d42bd23ef1b565022fb7bace9904",
}

_SKILL_FILES = [
    "tutor-setup/SKILL.md",
    "tutor-vocab/SKILL.md",
    "tutor-vocab/scripts/run.py",
    "tutor-writing/SKILL.md",
    "tutor-writing/scripts/run.py",
    "tutor-reading/SKILL.md",
    "tutor-lesson/SKILL.md",
    "tutor-lesson/assessment-items.md",
    "tutor-progress/SKILL.md",
    "tutor-progress/scripts/run.py",
    "tutor-judge/SKILL.md",
    "tutor-book/SKILL.md",
]
_OPENCLAW_FILES = [
    "package.json",
    "openclaw.plugin.json",
    "tsconfig.json",
    "src/index.ts",
    "src/node-shims.d.ts",
    "dist/index.js",
    "dist/index.d.ts",
]
_SKILLS = {f"skills/{f}": f"skills/{f}" for f in _SKILL_FILES}
# For each app: the target below the folder of the app, and its source in git.
TARGETS = {
    "claude_code": {"plugins/lingo-loop/plugin.json": ".claude-plugin/plugin.json", **_SKILLS},
    "codex": {"plugins/lingo-loop/plugin.json": ".codex-plugin/plugin.json", **_SKILLS},
    "hermes": {
        f"profiles/lingo-loop/{f}": f"hermes-profile/{f}"
        for f in ("distribution.yaml", "config.yaml", "SOUL.md")
    }
    | _SKILLS,
    "openclaw": {f"plugins/lingo-loop/{f}": f"openclaw-plugin/{f}" for f in _OPENCLAW_FILES}
    | _SKILLS,
}


@cache
def _show(spec: str) -> bytes | None:
    done = subprocess.run(["git", "show", spec], cwd=REPO, capture_output=True, check=False)
    return done.stdout if done.returncode == 0 else None


def released(app: str, target: str, version: str) -> bytes | None:
    """Give the bytes of the file in this version, or nothing when the version has no such file."""
    return _show(f"{COMMITS[version]}:{TARGETS[app][target]}")


def write_old(root: Path, app: str, version: str, only: str = "") -> list[Path]:
    """Write the files of this version below `root`, and give their paths."""
    written: list[Path] = []
    for target in TARGETS[app]:
        data = released(app, target, version) if target.startswith(only) else None
        if data is not None:
            path = root / target
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            written.append(path)
    assert written, (app, version, only)
    return written
