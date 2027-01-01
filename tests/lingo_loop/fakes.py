"""The fakes of the programs of a host, which are the only fakes of the tests."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import cast

from ruamel.yaml import YAML

from lingo_loop.errors import TutorError
from lingo_loop.host_commands import RUN_SECONDS, HostCommands
from lingo_loop.host_config import HostConfig
from lingo_loop.hosts.base import Check, MadeFile
from lingo_loop.hosts.hermes.events import hermes_home
from lingo_loop.learner_folder import LearnerFolder

_ORCA = ("orca-ide", "orca")


def fake_program(path: Path, prints: str = "", exit_code: int = 0, sleeps: float = 0) -> Path:
    """Make a `tutor` that records each call, and then waits, prints and ends as told."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"""#!{sys.executable}
import json, sys, time
with open(__file__ + ".calls", "a") as calls:
    calls.write(json.dumps([sys.argv[1:], sys.stdin.read()]) + "\\n")
time.sleep({sleeps!r})
print({prints!r})
sys.exit({exit_code!r})
""",
        encoding="utf-8",
    )
    path.chmod(0o755)
    return path


def calls_of(program: Path) -> list[tuple[list[str], dict[str, object]]]:
    """Give the arguments and the input of each call of a fake program."""
    log = program.with_name(f"{program.name}.calls")
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return [(args, json.loads(raw)) for args, raw in map(json.loads, lines)]


# The toolsets that a person can turn on or off in Hermes 1.1.2.
HERMES_TOOLSETS = [
    "web",
    "browser",
    "terminal",
    "file",
    "code_execution",
    "vision",
    "video",
    "image_gen",
    "video_gen",
    "x_search",
    "tts",
    "stt",
    "skills",
    "todo",
    "kanban",
    "memory",
    "context_engine",
    "session_search",
    "connections",
    "clarify",
    "delegation",
    "cronjob",
    "discord",
    "discord_admin",
    "computer_use",
    "mobile_device",
]


class FakeOrca:
    """An Orca that keeps its bots and automations, with the JSON forms of Orca 1.4.326."""

    def __init__(self, *bots: tuple[str, str]) -> None:
        """Take each bot as its id and its name."""
        self.bots: list[dict[str, object]] = [
            {
                "id": id,
                "name": name,
                "agent": "claude",
                "paused": False,
                "linked": [],
                "specialty": "",
                "chats": {"count": 1, "home": True},
            }
            for id, name in bots
        ]
        self.clients: list[dict[str, object]] = []
        self.automations: list[dict[str, object]] = []
        self.runs: list[dict[str, object]] = []
        self.calls: list[list[str]] = []
        self.answers = True
        self.refuses: set[str] = set()
        """The commands that fail, for example `bot set`."""

    def run(self, args: list[str]) -> str:
        self.calls.append(args)
        words = [word for word in args if word != "--json"]
        command = " ".join(words[:2])
        if not self.answers or command in self.refuses:
            raise TutorError("The command `orca-ide` failed.", "Run it in a terminal.")
        result: object = {}
        if command == "bot list":
            result = {"bots": self.bots, "unreachable": [], "clients": self.clients}
        elif command == "automations list":
            result = {"automations": self.automations}
        elif command == "automations runs":
            result = {"runs": self.runs}
        elif command == "automations create":
            automation: dict[str, object] = {
                "id": f"automation-{len(self.automations) + 1}",
                "timezone": "Etc/UTC",
                "enabled": True,
                "bot": {},
                "precheck": {},
            }
            self.automations.append(automation)
            self._set(automation, words[2:])
        elif command == "automations edit":
            (automation,) = [a for a in self.automations if a["id"] == words[2]]
            self._set(automation, words[3:])
        else:
            assert command == "bot set", args
        return json.dumps({"id": "1", "ok": True, "result": result, "_meta": {"runtimeId": "r"}})

    def _set(self, automation: dict[str, object], words: list[str]) -> None:
        bot = cast("dict[str, object]", automation["bot"])
        precheck = cast("dict[str, object]", automation["precheck"])
        for flag, value in zip(words[::2], words[1::2], strict=True):
            match flag:
                case "--name":
                    automation["name"] = value
                case "--prompt":
                    automation["prompt"] = value
                case "--trigger":
                    automation["rrule"] = value
                case "--precheck":
                    precheck["command"] = value
                case "--precheck-timeout":
                    precheck["timeoutSeconds"] = int(value)
                case "--bot":
                    (bot["botId"],) = [b["id"] for b in self.bots if b["name"] == value]
                case "--runs-in":
                    bot["runsIn"] = value
                case "--results-to":
                    bot["resultsTo"] = value
                case _:
                    raise AssertionError(flag)


class FakeHostCommands:
    """A computer with the named programs and plugins."""

    def __init__(
        self,
        programs: tuple[str, ...] = ("claude",),
        plugins: tuple[str, ...] = ("coding@market",),
        fails: bool = False,
        orca: FakeOrca | None = None,
        trust: Sequence[dict[str, object]] | None = (),
        hermes: bool = False,
    ) -> None:
        self.programs = programs
        self.plugins = plugins
        self.fails = fails
        self.orca = orca
        self.trust = trust
        """The hooks of the answer of Codex, or none for no answer."""
        self.asked: list[str] = []
        self.hermes = hermes
        self.hermes_calls: list[list[str]] = []
        self.hermes_stops: BaseException | None = None
        """What stops the next `profile create` after it made the folder."""

    def ask(self, args: list[str], lines: list[str], accepts: Callable[[str], bool]) -> str:
        assert args == ["codex", "app-server"]
        self.asked = lines
        if self.trust is None:
            raise TutorError("The command `codex` gave no answer.", "Run it in a terminal.")
        assert not accepts('{"method": "a notification"}')
        answer = json.dumps({"id": 2, "result": {"data": [{"hooks": self.trust}]}})
        assert accepts(answer)
        return answer

    def which(self, program: str) -> Path | None:
        found = program in self.programs or (self.orca is not None and program == _ORCA[0])
        found = found or (self.hermes and program == "hermes")
        return Path("/usr/bin") / program if found else None

    def run(
        self, args: list[str], cwd: Path | None = None, seconds: float = RUN_SECONDS
    ) -> str:
        if args[0] in _ORCA:
            assert self.orca is not None, args
            return self.orca.run(args[1:])
        if args[0] == "hermes":
            assert self.hermes, args
            # Hermes waits up to 120 seconds for its own plugins when it makes a profile.
            assert seconds > 120
            self.hermes_calls.append(args)
            return self._create_profile(args)
        assert args == ["claude", "plugin", "list", "--json"]
        if self.fails:
            raise TutorError("The command `claude` failed.", "Run it in a terminal.")
        return json.dumps([{"id": plugin} for plugin in self.plugins])

    def _create_profile(self, args: list[str]) -> str:
        """Make a profile as Hermes 1.1.2 does, with the model and the keys of the default one."""
        name = args[5]
        assert args[1:] == ["-p", "default", "profile", "create", name, "--no-skills", "--no-alias"]
        default = hermes_home()
        profile = default / "profiles" / name
        if profile.exists():
            raise TutorError("The command `hermes` failed.", "Run it in a terminal.")
        profile.mkdir(parents=True)
        yaml = YAML(typ="safe", pure=True)
        config: dict[str, object] = {"_config_version": 30}
        (profile / "SOUL.md").write_text("You are Hermes.\n", encoding="utf-8")
        if self.hermes_stops is not None:
            # Hermes copies the keys only after it installed its plugins, which takes long.
            stop, self.hermes_stops = self.hermes_stops, None
            yaml.dump(config, profile / "config.yaml")  # pyright: ignore[reportUnknownMemberType]
            raise stop
        if (default / "config.yaml").exists():
            model: object = yaml.load(default / "config.yaml")["model"]  # pyright: ignore[reportUnknownMemberType]
            config["model"] = model
        yaml.dump(config, profile / "config.yaml")  # pyright: ignore[reportUnknownMemberType]
        if (default / ".env").exists():
            (profile / ".env").write_bytes((default / ".env").read_bytes())
        return ""


class FakeHostSetup:
    """A small host with one made file and one config, both in `~/.fake`."""

    name = "fake"
    label = "Fake App"

    def __init__(self) -> None:
        self.prepared = 0
        self.prepare_fails = False
        self.files_fail = False

    @property
    def made(self) -> Path:
        return Path.home() / ".fake" / "rules.md"

    @property
    def config(self) -> Path:
        return Path.home() / ".fake" / "config.yaml"

    def find(self, folder: LearnerFolder, commands: HostCommands) -> bool:
        return True

    def included(self, folder: LearnerFolder) -> bool:
        return True

    def files(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[MadeFile]:
        if self.files_fail:
            raise TutorError("The fake app has no answer.", "Start the fake app.")
        return [MadeFile(self.made, "rules\n")]

    def configs(
        self, folder: LearnerFolder, program: Path, commands: HostCommands
    ) -> list[HostConfig]:
        values = {"tool.command": str(program), "tool.enabled": True}
        return [HostConfig(self.config, "yaml", values, {})]

    def prepare(self, folder: LearnerFolder, commands: HostCommands) -> None:
        assert not self.made.exists()
        if self.prepare_fails:
            raise TutorError("The fake app was not prepared.", "Start the fake app.")
        self.prepared += 1

    def finish(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[str]:
        return []

    def next_steps(self, folder: LearnerFolder) -> list[str]:
        return ["fake"]

    def checks(self, folder: LearnerFolder, program: Path, commands: HostCommands) -> list[Check]:
        return []
