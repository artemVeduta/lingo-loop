from __future__ import annotations

import json
import shlex
import sqlite3
from collections.abc import Callable, Collection
from pathlib import Path
from typing import cast

import pytest
from click.testing import CliRunner, Result

from lingo_loop.cli import main
from lingo_loop.commands import doctor as command
from lingo_loop.commands import init
from lingo_loop.doctor import run_checks
from lingo_loop.hosts.setup import HOSTS
from lingo_loop.installation import apply, make_plan
from lingo_loop.learner_folder import LearnerFolder, current_folder
from lingo_loop.memory import system_clock
from tests.lingo_loop.commands.test_bot import install_bot, make_folder
from tests.lingo_loop.fakes import FakeHostCommands, FakeHostSetup, FakeOrca


@pytest.fixture
def program(home: Path) -> Path:
    path = home / "bin" / "tutor"
    path.parent.mkdir()
    path.touch()
    return path


@pytest.fixture
def computer(monkeypatch: pytest.MonkeyPatch, program: Path) -> FakeHostCommands:
    """Give the command the fake programs and the `tutor` of the test."""
    fake = FakeHostCommands()
    monkeypatch.setattr(command, "RealHostCommands", lambda: fake)
    monkeypatch.setattr(command, "tutor_program", lambda: program)
    return fake


@pytest.fixture
def folder(computer: FakeHostCommands, program: Path) -> LearnerFolder:
    """Give a learner folder that `tutor init` set up."""
    folder = current_folder()
    _init(folder, computer, program)
    return folder


def _init(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    plan = make_plan(folder, [HOSTS["claude_code"]], computer, program)
    apply(plan, system_clock, "UTC")


def _doctor(*args: str) -> Result:
    return CliRunner().invoke(main, ["doctor", *args])


def _failures(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> list[str]:
    checks = run_checks(folder, computer, program)
    return [f"{check.subject} | {check.action}" for check in checks if not check.ok]


def _damage(folder: LearnerFolder) -> None:
    folder.memory.write_bytes(b"not a database " * 100)


def test_all_works(folder: LearnerFolder) -> None:
    result = _doctor()
    assert result.exit_code == 0, result.output
    *lines, last = result.stdout.splitlines()
    assert lines and all(line.startswith("OK  ") for line in lines)
    assert last == "Everything works."


def test_no_line_about_a_bot_that_is_not_installed(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.orca = FakeOrca(("bot-1", "English Teacher"))
    assert all("Orca" not in check.subject for check in run_checks(folder, computer, program))
    assert computer.orca.calls == []


def test_one_fault_exits_1(folder: LearnerFolder) -> None:
    (folder.root / ".mcp.json").unlink()
    result = _doctor()
    assert result.exit_code == 1
    lines = result.stdout.splitlines()
    (fail,) = [i for i, line in enumerate(lines) if line.startswith("FAIL  ")]
    assert ".mcp.json" in lines[fail]
    assert lines[fail + 1] == "Run `tutor init`."
    assert lines[-1] == "1 problem."


def test_json_has_four_fields(folder: LearnerFolder) -> None:
    found = json.loads(_doctor("--json").stdout)
    assert sorted(found) == ["action", "details", "ok", "summary"]
    assert found["summary"] == "Everything works."


def test_damaged_memory_with_no_copy(folder: LearnerFolder) -> None:
    _damage(folder)
    result = _doctor()
    assert result.exit_code == 1
    assert f"Ask for help with the file {folder.memory}.\n" in result.stdout
    assert "delete" not in result.stdout.lower()
    assert "move" not in result.stdout.lower()


def test_damaged_memory_with_a_copy(folder: LearnerFolder) -> None:
    folder.backups.mkdir()
    copy = folder.backups / "memory-v1-20260101T000000000000Z.sqlite3"
    copy.touch()
    _damage(folder)
    result = _doctor()
    page = "https://github.com/artemVeduta/lingo-loop/blob/main/docs/troubleshooting.md"
    action = (
        f'Follow "The memory is damaged" in {page} to restore the copy {copy}'
        f" as the file {folder.memory}.\n"
    )
    assert action in result.stdout
    assert "Ask for help" not in result.stdout


@pytest.mark.parametrize("version, action", [(99, "Update lingo-loop."), (0, "Ask for help")])
def test_a_memory_of_another_version(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path, version: int, action: str
) -> None:
    db = sqlite3.connect(folder.memory)
    db.execute(f"PRAGMA user_version = {version}")
    db.close()
    (failure,) = _failures(folder, computer, program)
    assert action in failure


def test_later_plugin(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    computer.plugins = ("coding@market", "later@market")
    (failure,) = _failures(folder, computer, program)
    assert "later@market" in failure and "coding@market" not in failure
    assert failure.endswith("| Run `tutor init`.")
    _init(folder, computer, program)
    assert _failures(folder, computer, program) == []


def test_no_folder(computer: FakeHostCommands, home: Path) -> None:
    before = sorted(home.rglob("*"))
    result = _doctor()
    assert result.exit_code == 1
    assert result.stdout.splitlines()[1:] == ["Run `tutor init`.", "1 problem."]
    assert sorted(home.rglob("*")) == before


def test_no_app_is_set_up(computer: FakeHostCommands) -> None:
    current_folder().root.mkdir(mode=0o700)
    result = _doctor()
    assert "FAIL  No app has the teacher yet.\nRun `tutor init`.\n" in result.stdout
    assert result.stdout.endswith("2 problems.\n")
    assert list(current_folder().root.iterdir()) == []


def test_a_folder_that_others_can_read(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    folder.root.chmod(0o755)
    (failure,) = _failures(folder, computer, program)
    assert "0755" in failure and failure.endswith("| Run `tutor init`.")


def test_program_that_moved(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path, home: Path
) -> None:
    program.unlink()
    (failure,) = _failures(folder, computer, home / "new" / "tutor")
    assert str(program) in failure and failure.endswith("| Run `tutor init`.")


def test_the_app_is_gone(folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    computer.programs = ()
    (failure,) = _failures(folder, computer, program)
    assert "Claude Code" in failure and "Install Claude Code" in failure


def test_a_plugin_list_that_fails_is_one_line(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.fails = True
    assert _failures(folder, computer, program) == [
        "The command `claude` failed. | Run it in a terminal."
    ]


def test_a_variable_that_takes_the_profile_of_openclaw(
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    computer.programs = ("claude", "openclaw")
    monkeypatch.setenv("OPENCLAW_STATE_DIR", str(home / "own"))
    assert _failures(folder, computer, program) == []

    monkeypatch.delenv("OPENCLAW_STATE_DIR")
    apply(make_plan(folder, [HOSTS["openclaw"]], computer, program), system_clock, "UTC")
    monkeypatch.setenv("OPENCLAW_STATE_DIR", str(home / "own"))

    (failure,) = _failures(folder, computer, program)
    assert "OPENCLAW_STATE_DIR takes the place" in failure


def test_unknown_forms_are_counted(folder: LearnerFolder) -> None:
    with sqlite3.connect(folder.memory) as db:
        db.execute(
            "INSERT INTO chats (id, host, host_chat_id, changed_at) VALUES (1, 'claude_code', 'c', 'x')"
        )
        db.executemany(
            "INSERT INTO messages (chat_id, host_message_id, origin, state, text, sent_at, day)"
            " VALUES (1, ?, 'live', ?, '', 'x', 'x')",
            [("1", "unknown_form"), ("2", "checked"), ("3", "unknown_form")],
        )
    db.close()
    assert "messages of an unknown form: 2." in _doctor().stdout


def test_an_open_cleanup_is_named(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    db = sqlite3.connect(folder.memory)
    db.execute("PRAGMA application_id = 1")
    db.close()
    assert _failures(folder, computer, program) == [
        f"A text that you removed can still be in the file {folder.memory}."
        " | Answer the teacher one time in your next lesson."
    ]
    assert "OK  The memory is good" in _doctor().stdout


def test_a_plugin_that_is_gone_is_no_fault(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.plugins = ("a@m", "b@m")
    _init(folder, computer, program)
    settings = folder.root / ".claude" / "settings.json"
    before = settings.read_bytes()
    computer.plugins = ("a@m",)
    assert _failures(folder, computer, program) == []
    _init(folder, computer, program)
    assert settings.read_bytes() == before


def test_each_different_key_is_one_line(
    computer: FakeHostCommands, program: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeHostSetup()
    monkeypatch.setitem(HOSTS, fake.name, fake)
    folder = current_folder()
    folder.root.mkdir(mode=0o700)
    assert not [line for line in _failures(folder, computer, program) if "The key" in line]
    apply(make_plan(folder, [fake], computer, program), system_clock, "UTC")
    assert _failures(folder, computer, program) == []
    fake.config.write_text("tool: {}\n", encoding="utf-8")
    assert _failures(folder, computer, program) == [
        f"The key {key} in {fake.config} is not as I set it. | Run `tutor init`."
        for key in ("tool.command", "tool.enabled")
    ]


INSTALL = "Run `tutor bot install`."


@pytest.fixture
def orca(home: Path, folder: LearnerFolder, computer: FakeHostCommands, program: Path) -> FakeOrca:
    """Give the Orca of an installed bot."""
    make_folder(home, "bot-1", "English Teacher")
    computer.orca = FakeOrca(("bot-1", "English Teacher"))
    install_bot(computer, program)
    return computer.orca


def test_a_good_bot(orca: FakeOrca) -> None:
    orca.calls.clear()
    result = _doctor()
    assert result.exit_code == 0, result.output
    *lines, last = result.stdout.splitlines()
    assert all(line.startswith("OK  ") for line in lines)
    assert any("automation" in line for line in lines)
    assert len(set(lines)) == len(lines)
    assert last == "Everything works."
    assert [call[:2] for call in orca.calls].count(["automations", "list"]) == 1


def test_a_teacher_only_in_the_bot_gives_no_check_of_claude_code(
    computer: FakeHostCommands, program: Path, home: Path
) -> None:
    make_folder(home, "bot-1", "English Teacher")
    computer.orca = FakeOrca(("bot-1", "English Teacher"))
    install_bot(computer, program)
    folder = current_folder()

    checks = run_checks(folder, computer, program)

    assert [check.subject for check in checks if not check.ok] == []
    assert any("automation" in check.subject for check in checks)
    made = HOSTS["claude_code"].files(folder, program, computer)
    assert made and not [c for c in checks if any(str(file.path) in c.subject for file in made)]


def _gone(orca: FakeOrca, folder: LearnerFolder) -> None:
    orca.bots = []


def _damaged(orca: FakeOrca, folder: LearnerFolder) -> None:
    folder.bot.write_text("{", encoding="utf-8")


def _silent(orca: FakeOrca, folder: LearnerFolder) -> None:
    orca.answers = False


@pytest.mark.parametrize(
    "change, action",
    [(_gone, INSTALL), (_damaged, INSTALL), (_silent, "Run it in a terminal.")],
)
def test_the_bot_is_gone(
    orca: FakeOrca,
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    change: Callable[[FakeOrca, LearnerFolder], None],
    action: str,
) -> None:
    change(orca, folder)
    (failure,) = _failures(folder, computer, program)
    assert failure.endswith(f"| {action}")


def _link(value: str) -> Callable[[FakeOrca], None]:
    def change(orca: FakeOrca) -> None:
        cast("dict[str, object]", orca.automations[0]["bot"])["resultsTo"] = value

    return change


def _telegram(orca: FakeOrca) -> None:
    orca.bots[0]["linked"] = ["Telegram @invented"]


def _values(**values: object) -> Callable[[FakeOrca], None]:
    return lambda orca: orca.automations[0].update(values)


@pytest.mark.parametrize(
    "change, named, action",
    [
        (_link("owner"), "results-to is owner.", INSTALL),
        (_telegram, "results-to is chat.", INSTALL),
        (_values(prompt="Say hello."), "prompt is Say hello.", INSTALL),
        (_values(rrule="0 0 * * *"), "trigger is 0 0 * * *.", INSTALL),
        (_values(precheck={"command": "true", "timeoutSeconds": 10}), "precheck is true.", INSTALL),
        (_values(precheck=None), "precheck is None, precheck-timeout is None.", INSTALL),
        (lambda orca: orca.automations.clear(), "no automation", INSTALL),
        (_values(enabled=False), "turned off", "Turn it on in Orca."),
    ],
    ids=["owner", "chat", "prompt", "trigger", "check", "no_check", "none", "off"],
)
def test_the_wrong_place_of_the_result(
    orca: FakeOrca,
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    change: Callable[[FakeOrca], None],
    named: str,
    action: str,
) -> None:
    change(orca)
    (failure,) = _failures(folder, computer, program)
    assert named in failure and failure.endswith(f"| {action}")
    assert _doctor().exit_code == 1


def _runs(*statuses: str) -> list[dict[str, object]]:
    """Give the runs with the newest first."""
    errors = {"dispatch_failed": "usage limit"}
    return [{"status": status, "error": errors.get(status)} for status in statuses]


@pytest.mark.parametrize("newer", [(), ("skipped_precheck", "skipped_missed")])
def test_a_failed_run(
    orca: FakeOrca,
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    newer: tuple[str, ...],
) -> None:
    orca.runs = _runs(*newer, "dispatch_failed", "completed")
    (failure,) = _failures(folder, computer, program)
    assert "usage limit" in failure
    assert ["automations", "runs", "--id", "automation-1", "--limit", "100", "--json"] in orca.calls
    orca.runs = _runs("completed", "dispatch_failed")
    assert _failures(folder, computer, program) == []


def test_a_moved_program_is_one_line_for_the_bot(
    orca: FakeOrca, folder: LearnerFolder, computer: FakeHostCommands, program: Path, home: Path
) -> None:
    program.unlink()
    (failure,) = _failures(folder, computer, home / "new" / "tutor")
    assert str(program) in failure and failure.endswith("| Run `tutor init`.")


def test_a_new_plugin_is_one_line_with_a_bot(
    orca: FakeOrca, folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.plugins = ("coding@market", "later@market")
    (failure,) = _failures(folder, computer, program)
    assert "later@market" in failure


@pytest.mark.parametrize(
    "statuses",
    [
        ("skipped_missed", "completed"),
        ("dispatched", "dispatch_failed"),
        ("pending", "dispatch_failed"),
        ("dispatching", "dispatch_failed"),
        ("skipped_precheck", "skipped_missed"),
    ],
)
def test_no_failed_run(
    orca: FakeOrca,
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    statuses: tuple[str, ...],
) -> None:
    orca.runs = _runs(*statuses)
    assert _failures(folder, computer, program) == []


def test_a_run_behind_an_earlier_run_is_no_failure(
    orca: FakeOrca, folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    queued: dict[str, object] = {
        "status": "skipped_unavailable",
        "error": "An earlier scheduled run is queued.",
        "errorCode": "earlierRunQueued",
    }
    orca.runs = [queued, *_runs("completed")]
    assert _failures(folder, computer, program) == []
    orca.runs = [{**queued, "error": "No computer can run it.", "errorCode": "noHost"}]
    (failure,) = _failures(folder, computer, program)
    assert "No computer can run it." in failure


@pytest.mark.parametrize("output", ["not JSON", '{"result": {}}', '{"result": {"runs": [1]}}'])
def test_runs_that_cannot_be_read(
    orca: FakeOrca,
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    monkeypatch: pytest.MonkeyPatch,
    output: str,
) -> None:
    real = orca.run
    monkeypatch.setattr(orca, "run", lambda args: output if "runs" in args else real(args))
    (failure,) = _failures(folder, computer, program)
    assert "runs of Orca" in failure


UNTRUSTED_FOLDER = "Codex does not trust the learner folder."
UNTRUSTED_HOOKS = "Codex does not trust the hooks of the teacher."
NOT_CHECKED = "The trust of Codex could not be checked."
HOOK_NAMES = ("sessionStart", "userPromptSubmit", "stop")


def _codex_hooks(path: Path, *statuses: str, off: Collection[str] = ()) -> list[dict[str, object]]:
    """Give the hooks of an answer of `hooks/list`."""
    return [
        {
            "eventName": name,
            "sourcePath": str(path),
            "enabled": name not in off,
            "trustStatus": status,
        }
        for name, status in zip(HOOK_NAMES, statuses, strict=False)
    ]


@pytest.fixture
def codex(computer: FakeHostCommands, program: Path) -> LearnerFolder:
    """Give a learner folder that has the teacher only in a trusted Codex."""
    computer.programs = ("codex",)
    folder = current_folder()
    apply(make_plan(folder, [HOSTS["codex"]], computer, program), system_clock, "UTC")
    ours = folder.root / ".codex" / "hooks.json"
    computer.trust = _codex_hooks(ours, "trusted", "trusted", "trusted")
    return folder


@pytest.mark.parametrize(
    "statuses, subject, action",
    [
        ((), UNTRUSTED_FOLDER, "trust the folder"),
        (("trusted", "modified", "trusted"), UNTRUSTED_HOOKS, "trust the hooks"),
        (("untrusted", "trusted", "trusted"), UNTRUSTED_HOOKS, "trust the hooks"),
    ],
)
def test_codex_without_trust(
    codex: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    statuses: tuple[str, ...],
    subject: str,
    action: str,
) -> None:
    other = _codex_hooks(codex.root / "other.json", "trusted", "trusted", "trusted")
    computer.trust = other + _codex_hooks(codex.root / ".codex" / "hooks.json", *statuses)
    (failure,) = _failures(codex, computer, program)
    assert failure.startswith(f"{subject} | ") and action in failure


@pytest.mark.parametrize("second", ["trusted", "untrusted"])
def test_codex_with_a_hook_that_is_off(
    codex: LearnerFolder, computer: FakeHostCommands, program: Path, second: str
) -> None:
    computer.trust = _codex_hooks(
        codex.root / ".codex" / "hooks.json",
        "trusted",
        second,
        "trusted",
        off=("userPromptSubmit",),
    )
    (failure,) = _failures(codex, computer, program)
    if second == "untrusted":
        assert failure.startswith(f"{UNTRUSTED_HOOKS} | ")
    else:
        start = f"cd {shlex.quote(str(codex.root))} && codex"
        assert failure == (
            "A hook of the teacher is turned off in Codex. | "
            f"Run `{start}`, enter `/hooks`, and turn on all three hooks of the teacher."
        )


def test_codex_with_trust(
    codex: LearnerFolder, computer: FakeHostCommands, program: Path, home: Path
) -> None:
    link = home / "link"
    link.symlink_to(codex.root)
    ours = _codex_hooks(link / ".codex" / "hooks.json", "trusted", "managed", "trusted")
    computer.trust = ours + _codex_hooks(codex.root / "other.json", "untrusted")
    checks = run_checks(codex, computer, program)
    assert all(check.ok for check in checks)
    assert [check.subject for check in checks if check.subject.startswith("Codex trust")] == [
        "Codex trusts the learner folder and the hooks of the teacher."
    ]
    requests = [json.loads(line) for line in computer.asked]
    assert [request["method"] for request in requests] == [
        "initialize",
        "initialized",
        "hooks/list",
    ]
    assert requests[-1]["params"] == {"cwds": [str(codex.root)]}


def test_codex_gives_no_answer(
    codex: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.trust = None
    (failure,) = _failures(codex, computer, program)
    assert failure.startswith(f"{NOT_CHECKED} | ")


def test_codex_gives_an_error(
    codex: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(computer, "ask", lambda *args: '{"id": 2, "error": {}}')
    (failure,) = _failures(codex, computer, program)
    assert failure.startswith(f"{NOT_CHECKED} | ")


@pytest.mark.parametrize("name", ["AGENTS.md", "AGENTS.override.md"])
def test_a_global_rules_file_is_named(
    codex: LearnerFolder, computer: FakeHostCommands, program: Path, home: Path, name: str
) -> None:
    path = home / ".codex" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("Be brief.", encoding="utf-8")
    (line,) = [c for c in run_checks(codex, computer, program) if str(path) in c.subject]
    assert line.ok and "Codex also reads" in line.subject


def test_a_folder_with_no_codex_file_gives_no_codex_line(
    folder: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    computer.programs = ("claude", "codex")
    assert all("Codex" not in check.subject for check in run_checks(folder, computer, program))
    assert computer.asked == []


def test_the_program_of_codex_that_moved(
    codex: LearnerFolder, computer: FakeHostCommands, program: Path, home: Path
) -> None:
    program.unlink()
    (failure,) = _failures(codex, computer, home / "new" / "tutor")
    assert (
        failure
        == f"The program {program} that the teacher starts is not there. | Run `tutor init`."
    )


def test_codex_is_gone(codex: LearnerFolder, computer: FakeHostCommands, program: Path) -> None:
    computer.programs = ()
    (failure,) = _failures(codex, computer, program)
    assert failure == "Codex is not found on this computer. | Install Codex, then run `tutor init`."


def test_the_own_settings_of_a_person_with_no_claude_code(
    codex: LearnerFolder, computer: FakeHostCommands, program: Path
) -> None:
    for path in codex.root.glob(".claude/**/*.md"):
        path.unlink()
    settings = codex.root / ".claude" / "settings.json"
    settings.parent.mkdir(exist_ok=True)
    settings.write_text("{}", encoding="utf-8")
    computer.programs = ("codex",)
    assert all("Claude" not in check.subject for check in run_checks(codex, computer, program))


def test_a_folder_of_a_user_that_is_not_there(
    codex: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CODEX_HOME", "~invented-nobody/x")
    assert any("no user invented-nobody" in line for line in _failures(codex, computer, program))


def test_a_teacher_is_known_after_the_home_folder_moved(
    computer: FakeHostCommands, program: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer.programs = ("claude", "openclaw")
    computer.hermes = True
    monkeypatch.setattr(init, "RealHostCommands", lambda: computer)
    monkeypatch.setattr(init, "tutor_program", lambda: program)

    def install(user: Path, *hosts: str) -> None:
        monkeypatch.setenv("HOME", str(user))
        monkeypatch.setenv("LINGO_LOOP_HOME", str(user / "lingo-loop"))
        providers = [word for host in hosts for word in ("--provider", host)]
        done = CliRunner().invoke(main, ["init", *providers, "--yes"])
        assert done.exit_code == 0, done.output

    old, new = home / "old", home / "new"
    old.mkdir()
    install(old, "claude_code", "hermes", "openclaw")
    old.rename(new)
    install(new, "claude_code")

    result = _doctor()

    assert result.exit_code == 1, result.output
    failed = [line for line in result.stdout.splitlines() if line.startswith("FAIL")]
    for name in ("Hermes", "openclaw"):
        assert any(name.lower() in line.lower() for line in failed), result.stdout


def test_a_teacher_of_another_openclaw_home_is_known(
    computer: FakeHostCommands, program: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer.programs = ("openclaw",)
    folder = current_folder()
    monkeypatch.setenv("OPENCLAW_HOME", str(home / "other"))
    apply(make_plan(folder, [HOSTS["openclaw"]], computer, program), system_clock, "UTC")
    monkeypatch.delenv("OPENCLAW_HOME")

    failures = _failures(folder, computer, program)

    assert any("openclaw" in failure.lower() for failure in failures)


@pytest.mark.parametrize("installed", [False, True], ids=["no program", "the three programs"])
def test_no_teacher_in_the_new_hosts(
    folder: LearnerFolder,
    computer: FakeHostCommands,
    program: Path,
    home: Path,
    installed: bool,
) -> None:
    own = {
        folder.root / "AGENTS.md": "mine",
        home / ".hermes/profiles/english-teacher/SOUL.md": "My own soul.",
        home / ".openclaw-english-teacher/openclaw.json": "// mine\n{}",
    }
    for path, text in own.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if installed:
        computer.programs = ("claude", "codex", "openclaw")
        computer.hermes = True
    checks = run_checks(folder, computer, program)
    assert all(check.ok for check in checks)
    names = ("Codex", "Hermes", "OpenClaw")
    assert not [check for check in checks if any(name in check.subject for name in names)]


@pytest.mark.parametrize(
    "name, rules",
    [
        ("codex", "AGENTS.md"),
        ("hermes", ".hermes/profiles/english-teacher/SOUL.md"),
        ("openclaw", ".openclaw-english-teacher/workspace/SOUL.md"),
    ],
)
def test_deleted_files_of_a_teacher_are_named(
    computer: FakeHostCommands, program: Path, home: Path, name: str, rules: str
) -> None:
    computer.programs = ("codex", "openclaw")
    computer.hermes = True
    folder = current_folder()
    apply(make_plan(folder, [HOSTS[name]], computer, program), system_clock, "UTC")
    for path in json.loads(folder.made_files.read_bytes()):
        (folder.root / path).unlink()
    teaching = (folder.root if name == "codex" else home) / rules
    failures = _failures(folder, computer, program)
    assert f"The file {teaching} is not there. | Run `tutor init`." in failures


def test_all_works_with_the_new_hosts(
    computer: FakeHostCommands, program: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer.programs = ("codex", "openclaw")
    computer.hermes = True
    hooks = str(current_folder().root / ".codex" / "hooks.json")
    computer.trust = [{"sourcePath": hooks, "enabled": True, "trustStatus": "trusted"}] * 3
    monkeypatch.setattr(init, "RealHostCommands", lambda: computer)
    monkeypatch.setattr(init, "tutor_program", lambda: program)
    providers = ["--provider", "codex", "--provider", "hermes", "--provider", "openclaw"]
    done = CliRunner().invoke(main, ["init", *providers, "--yes"])
    assert done.exit_code == 0, done.output
    result = _doctor()
    assert result.exit_code == 0, result.output
    *lines, last = result.stdout.splitlines()
    assert all(line.startswith("OK  ") for line in lines)
    for name in ("Codex", "Hermes", "OpenClaw"):
        assert any(name in line for line in lines)
    assert last == "Everything works."
