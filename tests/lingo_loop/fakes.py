"""The fakes of the programs of a host, which are the only fakes of the tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from lingo_loop.errors import TutorError

_ORCA = ("orca-ide", "orca")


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
    ) -> None:
        self.programs = programs
        self.plugins = plugins
        self.fails = fails
        self.orca = orca

    def which(self, program: str) -> Path | None:
        found = program in self.programs or (self.orca is not None and program == _ORCA[0])
        return Path("/usr/bin") / program if found else None

    def run(self, args: list[str], cwd: Path | None = None) -> str:
        if args[0] in _ORCA:
            assert self.orca is not None, args
            return self.orca.run(args[1:])
        assert args == ["claude", "plugin", "list", "--json"]
        if self.fails:
            raise TutorError("The command `claude` failed.", "Run it in a terminal.")
        return json.dumps([{"id": plugin} for plugin in self.plugins])
