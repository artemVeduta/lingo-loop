from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from lingo_loop import installation, teaching
from lingo_loop.errors import TutorError
from lingo_loop.hosts.setup import HOSTS, HostSetup
from lingo_loop.installation import Applied, Plan, apply, computer_time_zone, make_plan
from lingo_loop.learner_folder import current_folder
from lingo_loop.memory import system_clock
from lingo_loop.old_skills import find_old_files
from tests.lingo_loop.fakes import FakeHostCommands, FakeHostSetup
from tests.lingo_loop.old_releases import write_old

PROGRAM = Path("/opt/lingo/bin/tutor")
MADE = (".claude/agents/teacher.md", ".claude/settings.json", ".mcp.json")


def _plan() -> Plan:
    return make_plan(current_folder(), [HOSTS["claude_code"]], FakeHostCommands(), PROGRAM)


def _init() -> Applied:
    return apply(_plan(), system_clock, "Europe/Lisbon")


def _tree(root: Path, without: Path | None = None) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else b""
        for path in root.rglob("*")
        if without is None or not path.is_relative_to(without)
    }


@pytest.fixture
def tmp_teacher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "teacher.md"
    path.write_text("Speak slowly.\n", encoding="utf-8")
    monkeypatch.setattr(teaching, "TEACHER", path)
    return path


def test_a_plan_changes_nothing(home: Path) -> None:
    host = _plan().hosts[0]
    assert (host.state, host.blocked) == ("ready to install", None)
    assert _tree(home) == {}


def test_the_states(home: Path) -> None:
    assert _init().changed
    assert _plan().hosts[0].state == "installed"
    (current_folder().root / ".mcp.json").unlink()
    assert _plan().hosts[0].state == "needs repair"
    commands = FakeHostCommands(programs=())
    missing = make_plan(current_folder(), [HOSTS["claude_code"]], commands, PROGRAM)
    assert (missing.hosts[0].state, missing.hosts[0].files) == ("not found on this computer", [])


def test_a_second_apply_changes_nothing() -> None:
    _init()
    applied = _init()
    assert (applied.changed, applied.moved_aside, applied.prepared.state) == (False, [], "ready")


def test_apply_removes_no_old_file(home: Path) -> None:
    (path,) = write_old(home / ".claude", "claude_code", "0.1.5", "skills/tutor-setup/")
    apply(replace(_plan(), old=find_old_files()), system_clock, "Europe/Lisbon")
    assert path.exists()


def test_the_list_has_relative_paths_and_hashes() -> None:
    _init()
    made = json.loads(current_folder().made_files.read_text(encoding="utf-8"))
    assert sorted(made) == sorted(MADE)
    assert all(len(value) == 64 for value in made.values())


def test_a_new_rule_reaches_the_made_file(tmp_teacher: Path) -> None:
    _init()
    tmp_teacher.write_text("Speak quickly.\n", encoding="utf-8")
    applied = _init()
    text = (current_folder().root / MADE[0]).read_text(encoding="utf-8")
    assert "Speak quickly." in text and "Speak slowly." not in text
    assert applied.changed and applied.moved_aside == []


def test_a_moved_folder(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _init()
    old = current_folder().root
    new = home / "moved"
    old.rename(new)
    monkeypatch.setenv("LINGO_LOOP_HOME", str(new))
    applied = _init()
    for name in MADE:
        text = (new / name).read_text(encoding="utf-8")
        assert str(new) in text and str(old) not in text
    assert applied.moved_aside == []
    assert list(new.rglob("*.old")) == []


@pytest.mark.parametrize("name", MADE)
def test_a_foreign_file_stops_the_host(name: str) -> None:
    root = current_folder().root
    (root / name).parent.mkdir(parents=True)
    (root / name).write_text("mine", encoding="utf-8")
    plan = _plan()
    blocked = plan.hosts[0].blocked
    assert blocked is not None and str(root / name) in blocked.summary
    apply(plan, system_clock, "Europe/Lisbon")
    assert (root / name).read_text(encoding="utf-8") == "mine"
    assert [made for made in MADE if (root / made).exists()] == [name]


def test_a_take_over_keeps_the_foreign_text() -> None:
    settings = current_folder().root / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text("mine", encoding="utf-8")
    hosts = [HOSTS["claude_code"]]
    plan = make_plan(current_folder(), hosts, FakeHostCommands(), PROGRAM, take_over=True)
    assert plan.hosts[0].blocked is None
    assert apply(plan, system_clock, "Europe/Lisbon").moved_aside == [settings]
    assert settings.with_name("settings.json.old").read_text(encoding="utf-8") == "mine"


def test_a_changed_made_file_stays_beside() -> None:
    _init()
    settings = current_folder().root / ".claude" / "settings.json"
    made = settings.read_text(encoding="utf-8")
    settings.write_text("{}", encoding="utf-8")
    applied = _init()
    assert settings.read_text(encoding="utf-8") == made
    assert settings.with_name("settings.json.old").read_text(encoding="utf-8") == "{}"
    assert applied.moved_aside == [settings]


def test_an_unknown_name_writes_nothing(home: Path, tmp_teacher: Path) -> None:
    tmp_teacher.write_text("$missing_words", encoding="utf-8")
    plan = _plan()
    assert plan.hosts[0].blocked is not None and plan.hosts[0].files == []
    assert _tree(home) == {"teacher.md": b"$missing_words"}


def test_nothing_outside_the_learner_folder(home: Path) -> None:
    (home / ".claude").mkdir()
    (home / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
    (home / "code").mkdir()
    (home / "code" / "main.py").write_text("pass", encoding="utf-8")
    before = _tree(home, without=current_folder().root)
    _init()
    assert _tree(home, without=current_folder().root) == before


def test_a_stop_in_the_middle_is_repaired(monkeypatch: pytest.MonkeyPatch) -> None:
    real = os.replace
    calls: list[object] = []

    def stops(source: str, target: Path) -> None:
        calls.append(target)
        if len(calls) == 3:
            raise OSError("disk full")
        real(source, target)

    monkeypatch.setattr(os, "replace", stops)
    with pytest.raises(TutorError):
        _init()
    monkeypatch.setattr(os, "replace", real)
    applied = _init()
    assert applied.moved_aside == []
    assert _plan().hosts[0].state == "installed"
    assert sorted(path.name for path in current_folder().root.rglob("*") if path.is_file()) == [
        ".mcp.json",
        "made-files.json",
        "memory.sqlite3",
        "settings.json",
        "teacher.md",
    ]


def test_a_damaged_list_stops() -> None:
    _init()
    current_folder().made_files.write_text("no", encoding="utf-8")
    with pytest.raises(TutorError):
        _plan()


@pytest.mark.parametrize(
    "zone, found",
    [("Europe/Sofia", "Europe/Sofia"), (":Europe/Sofia", "Europe/Sofia"), ("No/Zone", "UTC")],
)
def test_time_zone_of_the_variable(monkeypatch: pytest.MonkeyPatch, zone: str, found: str) -> None:
    monkeypatch.setenv("TZ", zone)
    assert computer_time_zone() == found


def test_time_zone_of_the_link(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    link = home / "localtime"
    link.symlink_to("/usr/share/zoneinfo/Europe/Sofia")
    monkeypatch.setattr(installation, "LOCALTIME", link)
    assert computer_time_zone() == "Europe/Sofia"
    monkeypatch.setattr(installation, "LOCALTIME", home / "nothing")
    assert computer_time_zone() == "UTC"


def _fake_plan(*hosts: HostSetup) -> Plan:
    return make_plan(current_folder(), hosts, FakeHostCommands(), PROGRAM)


def test_a_config_is_no_made_file(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeHostSetup()
    plan = _fake_plan(fake)
    assert [config.path for config in plan.hosts[0].configs] == [fake.config]
    written: list[Path] = []
    real = os.replace

    def record(source: str, target: Path) -> None:
        written.append(Path(target))
        real(source, target)

    monkeypatch.setattr(os, "replace", record)
    assert apply(plan, system_clock, "Europe/Lisbon").changed
    assert written[-2:] == [fake.made, fake.config]
    made = json.loads(current_folder().made_files.read_text(encoding="utf-8"))
    assert list(made) == [fake.made.as_posix()]
    assert list(fake.config.parent.glob("*.old")) == []
    again = _fake_plan(fake).hosts[0]
    assert (again.state, again.configs) == ("installed", [])
    assert not apply(_fake_plan(fake), system_clock, "Europe/Lisbon").changed

    text = fake.config.read_text(encoding="utf-8")
    fake.config.write_text(text.replace("true", "false"), encoding="utf-8")
    assert _fake_plan(fake).hosts[0].state == "needs repair"
    applied = apply(_fake_plan(fake), system_clock, "Europe/Lisbon")
    assert applied.changed and applied.moved_aside == []


def test_the_config_is_read_again_at_the_write() -> None:
    fake = FakeHostSetup()
    plan = _fake_plan(fake)
    fake.config.parent.mkdir()
    fake.config.write_text("added: 1\n", encoding="utf-8")
    apply(plan, system_clock, "Europe/Lisbon")
    text = fake.config.read_text(encoding="utf-8")
    assert "added: 1" in text and "enabled: true" in text


def test_the_mode_and_the_link_stay(home: Path) -> None:
    fake = FakeHostSetup()
    target = home / "dotfiles" / "config.yaml"
    target.parent.mkdir()
    target.write_text("mine: 1\n", encoding="utf-8")
    target.chmod(0o640)
    fake.config.parent.mkdir()
    fake.config.symlink_to(target)
    apply(_fake_plan(fake), system_clock, "Europe/Lisbon")
    assert fake.config.is_symlink()
    assert "enabled: true" in target.read_text(encoding="utf-8")
    assert target.stat().st_mode & 0o777 == 0o640


def test_a_new_config_is_private() -> None:
    fake = FakeHostSetup()
    apply(_fake_plan(fake), system_clock, "Europe/Lisbon")
    assert fake.config.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("damage", ["config", "files"])
def test_a_damaged_config_stops_only_its_host(damage: str) -> None:
    fake = FakeHostSetup()
    if damage == "config":
        fake.config.parent.mkdir()
        fake.config.write_text("a: [", encoding="utf-8")
        summary = f"The file {fake.config} cannot be read."
    else:
        fake.files_fail = True
        summary = "The fake app has no answer."
    plan = _fake_plan(fake, HOSTS["claude_code"])
    broken, good = plan.hosts
    assert broken.blocked is not None and broken.blocked.summary == summary
    assert (broken.files, broken.configs) == ([], [])
    assert good.blocked is None and len(good.files) == len(MADE)
    apply(plan, system_clock, "Europe/Lisbon")
    assert not fake.made.exists()
    assert all((current_folder().root / name).exists() for name in MADE)
