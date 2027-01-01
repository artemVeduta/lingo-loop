"""The input of the tools, which the model writes."""

from __future__ import annotations

from typing import Annotated, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from lingo_loop.memory.database import storable
from lingo_loop.memory.numbers import FACT_CHARACTERS, NAME_WORDS
from lingo_loop.memory.patterns import ErrorTag

# A plain `str`, so that code names a wrong tag and keeps the other entries.
Tag = Annotated[str, Field(json_schema_extra={"enum": [tag.value for tag in ErrorTag]})]
Skill = Literal["reading", "listening", "writing", "speaking"]
Band = Literal["A1", "A2", "B1", "B2", "C1", "C2"]
Offer = Literal["import", "test", "new_test", "language"]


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
    quote: str = Field(description="the words of the learner that have the mistake, as typed")
    better: str = Field(description="the same words without the mistake")
    pattern: str = Field(description="key of the pattern: a common key, or a new one")
    changes_meaning: bool = Field(False, description="true when the mistake changes the meaning")
    helped: bool = Field(False, description="true when the learner had help with these words")
    word: str | None = Field(None, description="a saved word that was used wrong")
    label: str | None = Field(None, description="plain label, only for a new pattern")
    tag: Tag | None = Field(None, description="error tag, only for a new pattern")
    explained: bool = Field(
        False,
        description="true when you explain this form in this reply, or explained it earlier in "
        "this chat, for example in the first reply, which had no call",
    )


class RightUse(_Input):
    quote: str = Field(description="the words of the learner that are right, as typed")
    item: str = Field(description="key of an open pattern or word")
    helped: bool = Field(False, description="true when the learner had help with these words")


class Word(_Input):
    word: str = Field(description="the word or phrase")
    meaning: str | None = Field(None, description="its meaning")
    asked: bool = Field(
        True, description="false when the teacher selected the word, not the learner"
    )


class Fact(_Input):
    kind: Literal["interest", "goal", "story", "situation", "wish"] = Field(
        description="kind of the fact"
    )
    text: str = Field(description=f"the fact, at most {FACT_CHARACTERS} characters")
    message: str = Field(
        description=f"the message that tells it: its first {NAME_WORDS} words, "
        "or the complete message when it is shorter"
    )
    on_day: str | None = Field(None, description="day of the fact, as YYYY-MM-DD")
    replaces: str | None = Field(None, description="text of the stored fact that this one corrects")


class Level(_Input):
    skill: Skill = Field(description="the skill")
    band: Band = Field(description="CEFR band")
    source: Literal["test", "texts"] = Field(
        description="test: a test result; texts: an estimate from texts, for writing only"
    )
    test_name: str | None = Field(None, description="name of the test")
    taken_on: str | None = Field(
        None, description="date of the test, as YYYY, YYYY-MM or YYYY-MM-DD"
    )
    unaided_task: bool = Field(
        False, description="true when the level comes from a task with no help"
    )


class Setting(_Input):
    name: Literal[
        "native_language", "time_zone", "target_level", "corrections", "openers", "opener_hour"
    ] = Field(description="name of the setting")
    value: str = Field(
        description="native_language: a language name or two-letter code; time_zone: an IANA name; "
        "target_level: A1 to C2; corrections: fewer, usual or more; openers: on or off; "
        "opener_hour: HH:MM"
    )


class OldMistake(_Input):
    tag: str = Field(description="tag of the old mistake")
    quote: str = Field(description="quote of the old mistake")
    pattern: str = Field(description="key of the pattern: a common key, or a new one")
    label: str | None = Field(None, description="plain label, only for a new pattern")
    pattern_tag: Tag | None = Field(
        None, description="error tag of a new pattern, when the old tag is not in the list"
    )


class RememberCall(_Input):
    messages: list[str] = Field(
        [],
        description=f"for each checked message, the first {NAME_WORDS} words that the learner typed, "
        "or the complete message when it is shorter",
    )
    batches: list[int] = Field(
        [], description="numbers of the batches of imported messages that you read"
    )
    mistakes: list[Mistake] = Field([], description="mistakes of the learner")
    explained: list[str] = Field(
        [],
        description="keys of stored patterns with no new mistake that you explain in this reply, "
        "or explained in your first reply, which had no call; "
        "a quoted old mistake goes here and not into mistakes",
    )
    right_uses: list[RightUse] = Field(
        [], description="right uses of open patterns and saved words"
    )
    words: list[Word] = Field([], description="words to save")
    facts: list[Fact] = Field([], description="new or corrected facts about the learner")
    closed: list[str] = Field(
        [], description="texts of facts that are finished or not true any more"
    )
    levels: list[Level] = Field([], description="test results and level estimates")
    settings: list[Setting] = Field([], description="settings that the learner told")
    offers_made: list[Offer] = Field(
        [],
        description="the offer that this reply makes, and an offer of an earlier reply "
        "that no call reported yet",
    )
    taken_back: list[str] = Field(
        [], description="quotes of stored mistakes that were not mistakes"
    )
    old_mistakes: list[OldMistake] = Field(
        [], description="old mistakes with no pattern, each with its pattern"
    )


class ForgetCall(_Input):
    messages: list[str] = Field(
        [],
        description=f"for each message to remove, its first {NAME_WORDS} words, "
        "or the complete message when it is shorter",
    )
    facts: list[str] = Field([], description="texts of the facts to remove")
    words: list[str] = Field([], description="saved words to remove")
    imported: bool = Field(False, description="true to remove all imported messages")
    yes: str | None = Field(
        None,
        description="words of yes from the newest message of the learner, "
        "or the emoji that is the complete message; without them, nothing is removed",
    )

    @model_validator(mode="after")
    def _named(self) -> Self:
        if not (self.messages or self.facts or self.words or self.imported):
            raise ValueError("name at least one of messages, facts, words and imported")
        return self


class RecallCall(_Input):
    what: Literal["state", "progress", "level", "about_me", "imported"] = Field(
        description="state: the learner state of this moment; "
        "progress: old and new sentences of the learner; "
        "level: the level of each of the four skills; "
        "about_me: what the memory knows about the learner, with the hard forms and their sentences; "
        "imported: the next batch of imported messages that you did not read"
    )


class ImportCall(_Input):
    action: Literal["count", "import"] = Field(description="count the messages, or import them")
    sources: list[Literal["claude_code", "codex", "opencode", "hermes", "openclaw"]] = Field(
        [], description="sources; empty means all for count and is refused for import"
    )
    yes: str | None = Field(None, description="words of yes of the learner, necessary for import")

    @model_validator(mode="after")
    def _permitted(self) -> Self:
        if self.action == "import":
            if not self.sources:
                raise ValueError("sources: name at least one source to import")
            if not self.yes:
                raise ValueError("yes: give the words of yes of the learner")
        return self
