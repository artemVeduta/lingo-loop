from __future__ import annotations

RUN_INIT = "Run `tutor init`."
RUN_BOT_INSTALL = "Run `tutor bot install`."


class TutorError(Exception):
    """What is wrong, and the one action that a person can do."""

    def __init__(self, summary: str, action: str) -> None:
        super().__init__(summary)
        self.summary = summary
        self.action = action
