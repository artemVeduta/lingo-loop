from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep each test away from the real folders of the person."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.setenv("LINGO_LOOP_HOME", str(tmp_path / "lingo-loop"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / ".local" / "share"))
    openclaw = ("OPENCLAW_HOME", "OPENCLAW_STATE_DIR", "OPENCLAW_CONFIG_PATH")
    others = ("TZ", "LANGUAGE_TUTOR_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "HERMES_HOME")
    for name in (*openclaw, *others):
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        if name == "ANTHROPIC_BASE_URL" or name.startswith("CLAUDE_CODE_USE_"):
            monkeypatch.delenv(name)
    return tmp_path


@pytest.fixture(scope="session")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("uv") is None:
        pytest.skip("uv not on PATH; cannot build wheel")
    out_dir = tmp_path_factory.mktemp("wheel-out")
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(out_dir)],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        sys.stdout.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise AssertionError(f"`uv build --wheel` failed (exit {result.returncode})")
    wheels = sorted(out_dir.glob("lingo_loop-*.whl"))
    assert wheels, f"no wheel produced in {out_dir}"
    return wheels[-1]
