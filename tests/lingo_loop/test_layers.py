from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"

# Each part uses only itself and the parts above it.
ORDER = (
    "errors",
    "learner_folder",
    "memory",
    "hosts/events",
    "hosts/history",
    "message_sources",
    "hook",
    "tool_server",
    "teaching",
    "host_config",
    "hosts/base",
    "hosts/setup",
    "installation",
    "old_history",
    "old_skills",
    "host_commands",
    "doctor",
    "terminal",
    "commands",
    "cli",
)
# Each part can use these two, and they use only `errors`.
SHARED = ("lingo_loop.host_commands", "lingo_loop.terminal.output")


def _imports(path: Path) -> Iterator[str]:
    """Give the full dotted name of each import of one file."""
    package = path.relative_to(SRC).parent.parts
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = list(package[: len(package) - node.level + 1]) if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            yield from (f"{module}.{alias.name}" for alias in node.names)


def _of(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def _rank(name: str) -> int:
    parts = name.split(".")[1:]
    if parts[:2] == ["hosts", "plugin_events"]:
        part = "hosts/events"
    elif parts[0] == "hosts":
        part = next(f"hosts/{p}" for p in parts[1:] if p in {"events", "history", "base", "setup"})
    else:
        part = parts[0]
    return ORDER.index(part)


def test_imports_follow_the_direction() -> None:
    wrong: list[str] = []
    for path in sorted((SRC / "lingo_loop").rglob("*.py")):
        if "plugin" in path.relative_to(SRC).parts:
            continue  # A plugin runs in the program of its host and imports nothing of ours.
        module = ".".join(path.relative_to(SRC).with_suffix("").parts).removesuffix(".__init__")
        for name in _imports(path):
            if _of(name, "language_tutor") and module != "lingo_loop.cli":
                wrong.append(f"{module} imports {name}")
            if not _of(name, "lingo_loop") or _of(name, "lingo_loop.errors"):
                continue
            up = not any(_of(name, s) for s in SHARED) and _rank(name) > _rank(module)
            if up or any(_of(module, s) for s in SHARED):
                wrong.append(f"{module} imports {name}")
    assert not wrong


def test_old_package_imports_only_the_menu_and_the_tags() -> None:
    allowed = ("lingo_loop.terminal.menu", "lingo_loop.memory.ErrorTag")
    wrong = [
        f"{path.relative_to(SRC)} imports {name}"
        for path in sorted((SRC / "language_tutor").rglob("*.py"))
        for name in _imports(path)
        if _of(name, "lingo_loop") and not any(_of(name, a) for a in allowed)
    ]
    assert not wrong
