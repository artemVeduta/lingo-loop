from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner

from language_tutor.cli import main


@pytest.fixture(autouse=True)
def _no_host_conversation_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # Remove the harness session id so that no test depends on the host that runs it.
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)


@pytest.fixture()
def tutor_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("LANGUAGE_TUTOR_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture()
def runner(tutor_home: Path) -> Iterator[CliRunner]:
    del tutor_home
    yield CliRunner()


@pytest.fixture(scope="session")
def built_wheel(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("uv") is None:
        pytest.skip("uv not on PATH; cannot build wheel")
    out_dir = tmp_path_factory.mktemp("wheel-out")
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(out_dir)],
        cwd=Path(__file__).resolve().parents[1],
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


def invoke_json(runner: CliRunner, args: list[str]) -> dict[str, object]:
    result = runner.invoke(main, args)
    assert result.exit_code == 0, result.output
    import json

    return json.loads(result.output)
