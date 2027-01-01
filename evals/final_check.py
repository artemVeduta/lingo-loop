"""The final check of the new teacher: its runs, and the result of each name from its files."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from evals.case_file import LoadedCase
from evals.flow_file import LoadedFlow
from evals.harness import FlowJudge, Job, Judge, Learner, case_job, flow_job
from evals.judge import questions_of, result_hash
from evals.products.contract import ChatProduct
from evals.saved_reply import SavedReply, final_file, read_reply
from evals.settings import EVALS

# The runs of one case, and the runs in which a question of the judge must pass.
RUNS = 3
PASSES = 2
# In these cases, each own question must pass in each run.
EACH_RUN = ("meaning-reversing-error",)


@dataclass(frozen=True)
class FinalResult:
    name: str
    result: Literal["green", "red", "not proved"]
    note: str


def _current(home: Path, file: str, text_hash: str, sheet_hash: str) -> SavedReply | None:
    """Give the reply of this run, only when it is of this text and this case or flow."""
    reply = read_reply(home, file)
    if reply is None or (reply.text_hash, reply.case_hash) != (text_hash, result_hash(sheet_hash)):
        return None
    return reply


def _case_reply(loaded: LoadedCase, number: int, text_hash: str, evals: Path) -> SavedReply | None:
    file = final_file(loaded.case.name, number)
    return _current(loaded.home(evals), file, text_hash, loaded.hash)


def _flow_reply(loaded: LoadedFlow, text_hash: str, evals: Path) -> SavedReply | None:
    return _current(evals, final_file(loaded.flow.name), text_hash, loaded.hash)


def _passed(reply: SavedReply, number: int) -> bool:
    return any(answer.number == number and answer.passed for answer in reply.judge)


def _decided(name: str, faults: list[str]) -> FinalResult:
    return FinalResult(name, "red" if faults else "green", "; ".join(faults))


def case_result(loaded: LoadedCase, text_hash: str, evals: Path = EVALS) -> FinalResult:
    """Decide one case from the files of its runs."""
    case = loaded.case
    found = [_case_reply(loaded, number, text_hash, evals) for number in range(1, RUNS + 1)]
    replies = [reply for reply in found if reply is not None]
    if len(replies) < RUNS:
        return FinalResult(case.name, "not proved", "")
    faults = [
        f"run {number}: {len(reply.failed_checks)} failed checks"
        for number, reply in enumerate(replies, 1)
        if reply.failed_checks
    ]
    # A failed check keeps the judge out, so that run has no answers to count.
    if not faults:
        for number in range(1, len(questions_of(case)) + 1):
            passes = sum(_passed(reply, number) for reply in replies)
            each_run = case.name in EACH_RUN and number <= len(case.questions)
            if passes < (RUNS if each_run else PASSES):
                faults.append(f"question {number}: {passes} of {RUNS} runs")
    return _decided(case.name, faults)


def flow_result(loaded: LoadedFlow, text_hash: str, evals: Path = EVALS) -> FinalResult:
    """Decide one flow from the file of its one run."""
    flow = loaded.flow
    reply = _flow_reply(loaded, text_hash, evals)
    if reply is None:
        return FinalResult(flow.name, "not proved", "")
    if reply.failed_checks:
        return _decided(flow.name, [f"{len(reply.failed_checks)} failed checks"])
    numbers = range(1, len(flow.questions) + 1)
    failed = ", ".join(str(number) for number in numbers if not _passed(reply, number))
    return _decided(flow.name, [f"failed questions: {failed}"] if failed else [])


def final_jobs(
    cases: list[LoadedCase],
    flows: list[LoadedFlow],
    product: ChatProduct,
    *,
    judge: Judge,
    flow_judge: FlowJudge,
    learner: Learner,
    evals: Path = EVALS,
) -> list[Job]:
    """Make one job for each run with no current file, with the flows before the cases."""
    text_hash = product.text_hash()
    # The flows go first, because their reserve is the largest.
    jobs = [
        flow_job(loaded, product, judge=flow_judge, learner=learner, evals=evals, final=True)
        for loaded in flows
        if _flow_reply(loaded, text_hash, evals) is None
    ]
    jobs += [
        case_job(loaded, product, judge=judge, evals=evals, final_run=number)
        for loaded in cases
        for number in range(1, RUNS + 1)
        if _case_reply(loaded, number, text_hash, evals) is None
    ]
    return jobs
