"""Models, limits and paths of the evals."""

from pathlib import Path

TEACHER_MODEL = "claude-sonnet-5-6"
TEACHER_EFFORT = "medium"
JUDGE_MODEL = "claude-sonnet-5-6"
LEARNER_MODEL = "claude-haiku-5-5"
# The money limit of one message of the model learner.
LEARNER_USD = 0.02
LEARNER_CHARACTERS = 500
# The most messages of the learner in one flow, and in one chat of a flow.
FLOW_MESSAGES = 20
CHAT_MESSAGES = 12
LIMIT_USD = 25.0
RUN_SECONDS = 300
JUDGE_SECONDS = 120
# The money limit of one judge call.
JUDGE_USD = 0.10
RESERVE_USD = {"old case": 0.60, "new case": 0.30, "flow": 2.00, "judge": 1.00}
EVALS = Path(__file__).parent
