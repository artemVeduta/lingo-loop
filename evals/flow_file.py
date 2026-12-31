"""The YAML sheets of the flows, which are chats of many messages."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from evals import EvalError
from evals.case_file import Checks, History, Strict, load_yaml
from evals.claude_code import ClaudeRun
from evals.settings import CHAT_MESSAGES, EVALS, FLOW_MESSAGES

Event = Literal["compact", "opener", "new_chat", "locked_memory"]


class Step(Strict):
    say: str | None = Field(default=None, min_length=1)
    # What the model learner must do.
    write: str | None = Field(default=None, min_length=1)
    event: Event | None = None
    # An opener with this text was sent from another chat.
    told: str | None = Field(default=None, min_length=1)
    checks: Checks = Checks()
    # No mistake is stored from this message.
    clean: bool = False
    # The one tool of this turn, when it is not `remember`.
    tool: Literal["recall", "forget", "import_messages"] | None = None

    @model_validator(mode="after")
    def _one_action(self) -> Self:
        actions = (self.say, self.write, self.event, self.told)
        if sum(action is not None for action in actions) != 1:
            raise ValueError("a step has exactly one of say, write, event and told")
        if not self.is_message and (self.checks != Checks() or self.clean or self.tool):
            raise ValueError("only a message has checks, clean and tool")
        return self

    @property
    def is_message(self) -> bool:
        """Say if the learner writes in this step."""
        return self.say is not None or self.write is not None


class Flow(Strict):
    name: str
    situation: str
    learner: str
    history: History
    steps: list[Step]
    questions: list[str] = Field(min_length=1)

    def chats(self) -> list[list[Step]]:
        """Give the steps of each chat, which a `new_chat` event starts."""
        chats: list[list[Step]] = [[]]
        for step in self.steps:
            if step.event == "new_chat":
                chats.append([])
            else:
                chats[-1].append(step)
        return chats

    @model_validator(mode="after")
    def _messages_are_in_the_limits(self) -> Self:
        counts = [sum(step.is_message for step in chat) for chat in self.chats()]
        if sum(counts) > FLOW_MESSAGES or max(counts) > CHAT_MESSAGES:
            raise ValueError(
                f"a flow has at most {FLOW_MESSAGES} messages, and {CHAT_MESSAGES} in one chat"
            )
        return self


@dataclass(frozen=True)
class LoadedFlow:
    flow: Flow
    hash: str


@dataclass(frozen=True)
class Turn:
    """One message of the learner, which is empty for an opener, with the text of the teacher."""

    message: str
    run: ClaudeRun


def load_flow(path: Path) -> LoadedFlow:
    """Read one sheet, whose stem must be the flow name."""
    data = path.read_bytes()
    flow = load_yaml(data, path.name, Flow)
    if flow.name != path.stem:
        raise EvalError(f"{path.name}: the flow name is {flow.name!r}, not the file name")
    return LoadedFlow(flow, hashlib.sha256(data).hexdigest())


def load_flows(evals: Path = EVALS) -> list[LoadedFlow]:
    """Read the sheets, sorted by name."""
    paths = sorted(evals.glob("flows/*.yaml"), key=lambda path: path.stem)
    return [load_flow(path) for path in paths]
