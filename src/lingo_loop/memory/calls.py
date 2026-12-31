"""The input of the tools, which the model writes."""

from __future__ import annotations

from typing import Annotated, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from lingo_loop.memory.database import storable
from lingo_loop.memory.patterns import ErrorTag

# A plain `str`, so that code names a wrong tag and keeps the other entries.
Tag = Annotated[str, Field(json_schema_extra={"enum": [tag.value for tag in ErrorTag]})]
Skill = Literal["reading", "listening", "writing", "speaking"]
Band = Literal["A1", "A2", "B1", "B2", "C1", "C2"]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("*")
    @classmethod
    def _storable(cls, value: object) -> object:
        if isinstance(value, str):
            return storable(value)
        if isinstance(value, list):
            items = cast("list[object]", value)
            return [storable(item) if isinstance(item, str) else item for item in items]
        return value


class Mistake(_Input):
    quote: str
    better: str
    pattern: str
    changes_meaning: bool = False
    helped: bool = False
    word: str | None = None
    label: str | None = None
    tag: Tag | None = None


class RightUse(_Input):
    quote: str
    item: str
    helped: bool = False


class Word(_Input):
    word: str
    meaning: str | None = None
    asked: bool = True


class Fact(_Input):
    kind: Literal["interest", "goal", "story", "situation", "wish"]
    text: str
    on_day: str | None = None
    replaces: str | None = None


class Level(_Input):
    skill: Skill
    band: Band
    source: Literal["test", "texts"]
    test_name: str | None = None
    taken_on: str | None = None
    unaided_task: bool = False


class Setting(_Input):
    name: Literal["native_language", "time_zone", "target_level", "corrections"]
    value: str


class OldMistake(_Input):
    tag: Tag
    quote: str
    pattern: str
    label: str | None = None


class RememberCall(_Input):
    messages: list[str] = []
    mistakes: list[Mistake] = []
    right_uses: list[RightUse] = []
    words: list[Word] = []
    facts: list[Fact] = []
    closed: list[str] = []
    levels: list[Level] = []
    settings: list[Setting] = []
    offers_made: list[Literal["language"]] = []
    taken_back: list[str] = []
    old_mistakes: list[OldMistake] = []


class ForgetCall(_Input):
    messages: list[str] = []
    facts: list[str] = []
    words: list[str] = []
    yes: str | None = None

    @model_validator(mode="after")
    def _named(self) -> Self:
        if not (self.messages or self.facts or self.words):
            raise ValueError("name at least one of messages, facts and words")
        return self


class RecallCall(_Input):
    what: Literal["state"]


class ImportCall(_Input):
    action: Literal["count", "import"]
    sources: list[str] = []
    yes: str | None = None
