"""Models, limits and paths of the evals."""

from pathlib import Path

TEACHER_MODEL = "claude-sonnet-5-6"
TEACHER_EFFORT = "medium"
JUDGE_MODEL = "claude-sonnet-5-6"
LIMIT_USD = 25.0
RUN_SECONDS = 300
JUDGE_SECONDS = 120
# The money limit of one judge call.
JUDGE_USD = 0.10
RESERVE_USD = {"old case": 0.60, "new case": 0.30, "flow": 2.00, "judge": 1.00}
EVALS = Path(__file__).parent
