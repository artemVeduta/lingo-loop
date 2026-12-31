from __future__ import annotations

import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path

from lingo_loop.teaching import teaching_text

REPO_ROOT = Path(__file__).resolve().parents[2]


def _run(args: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, f"{done.stdout}{done.stderr}"
    return done.stdout


def _install(wheel: Path, venv: Path) -> Path:
    """Install the wheel in a new environment that gets the dependencies of this one, so with no network."""
    _run(["uv", "venv", "--python", sys.executable, str(venv)])
    python = venv / "bin" / "python"
    _run(["uv", "pip", "install", "--offline", "--no-deps", "--python", str(python), str(wheel)])
    ask = "import sysconfig; print(sysconfig.get_path('purelib'))"
    site = Path(_run([str(python), "-c", ask]).strip())
    # A path line in a `.pth` file does not load the editable install of the repo.
    (site / "dependencies.pth").write_text(sysconfig.get_path("purelib") + "\n", encoding="utf-8")
    return venv / "bin"


def test_the_wheel_has_each_file_of_the_package(built_wheel: Path) -> None:
    tracked = _run(["git", "ls-files", "src/lingo_loop"], cwd=REPO_ROOT).splitlines()
    with zipfile.ZipFile(built_wheel) as wheel:
        shipped = {name for name in wheel.namelist() if name.startswith("lingo_loop/")}

    assert shipped == {name.removeprefix("src/") for name in tracked}


def test_init_from_the_installed_wheel(built_wheel: Path, tmp_path: Path) -> None:
    programs = _install(built_wheel, tmp_path / "venv")
    fake = tmp_path / "path" / "claude"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\n[ "$*" = "plugin list --json" ] && echo "[]"\n', encoding="utf-8")
    fake.chmod(0o755)
    folder = tmp_path / "lingo-loop"
    env = {
        "PATH": str(fake.parent),
        "HOME": str(tmp_path / "home"),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
        "LINGO_LOOP_HOME": str(folder),
        "LANGUAGE_TUTOR_HOME": str(tmp_path / "old"),
    }

    package = _run(
        [str(programs / "python"), "-c", "import lingo_loop; print(lingo_loop.__file__)"],
        cwd=tmp_path,
        env=env,
    )
    assert Path(package.strip()).is_relative_to(tmp_path / "venv")

    _run(
        [str(programs / "tutor"), "init", "--provider", "claude_code", "--yes"],
        cwd=tmp_path,
        env=env,
    )

    agent = (folder / ".claude" / "agents" / "teacher.md").read_text(encoding="utf-8")
    text = teaching_text().replace("{folder}", str(folder)).replace("{host}", "Claude Code")
    assert agent.endswith(text)
