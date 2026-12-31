import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from evals import EvalError
from evals.case_file import Case, Checks, History, LoadedCase
from evals.claude_code import ClaudeRun, ToolCall
from evals.harness import (
    Job,
    case_job,
    closed_window_jobs,
    judge_check,
    judge_is_trusted,
    run_jobs,
)
from evals.judge import Answer, Verdict, judge_hash, labelled_hash, result_hash
from evals.ledger import DECIDED, Ledger, LedgerLine
from evals.products.contract import StoredFacts
from evals.settings import LIMIT_USD, TEACHER_MODEL

RUN = ClaudeRun(
    text="Good. You went to the park.",
    tool_calls=[ToolCall("Bash", "{}")],
    denied=[],
    usd=0.20,
    models=[TEACHER_MODEL],
    host_version="2.0",
    stopped=None,
    structured=None,
    raw='{"type": "result"}\n',
)
FACTS = StoredFacts([], [], [], [], [], {}, [])
FLOWS = ["mistake-returns", "return-after-break"]


class StubProduct:
    name = "old"

    def __init__(self, run: ClaudeRun = RUN, red: str | None = None) -> None:
        self.run = run
        self.red = red
        self.sent: list[float] = []
        self.fail: BaseException | None = None

    def text_hash(self) -> str:
        return "text"

    def free_red(self, case: Case) -> str | None:
        return self.red

    def prepare(self, folder: Path, history: History, *, ended: bool = True) -> None:
        if self.fail:
            raise self.fail

    def send(self, folder: Path, message: str, max_usd: float) -> ClaudeRun:
        self.sent.append(max_usd)
        return self.run

    def read_facts(self, folder: Path) -> StoredFacts:
        return FACTS

    def start_text(self, folder: Path) -> str:
        return ""


class StubJudge:
    def __init__(self, *passed: bool, **changes: Any) -> None:
        self.calls = 0
        answers = [Answer(number=n, passed=yes, quote="went") for n, yes in enumerate(passed, 1)]
        self.verdict = replace(Verdict(answers, 0.02, ["judge"], None, "2.1"), **changes)

    def __call__(self, case: Case, reply: str) -> Verdict:
        self.calls += 1
        return self.verdict


def loaded(name: str = "park", *, unseen: bool = False) -> LoadedCase:
    case = Case(
        name=name,
        situation="s",
        history=History(),
        message="Yesterday I go to the park.",
        checks=Checks(),
        questions=["Does the reply give the past form?"],
    )
    return LoadedCase(case, "case", unseen)


def ledger_in(tmp_path: Path, spent: float = 0.0) -> Ledger:
    ledger = Ledger(tmp_path / "ledger.jsonl")
    if spent:
        ledger.append(
            LedgerLine(
                date=datetime.now(UTC),
                kind="flow",
                name="earlier",
                product="new",
                text_hash="",
                case_hash="",
                models=[],
                host_version="",
                runs=1,
                result="red",
                usd=spent,
            )
        )
    return ledger


def one_line(
    tmp_path: Path, product: StubProduct, judge: StubJudge, *, unseen: bool = False
) -> LedgerLine:
    ledger = ledger_in(tmp_path)
    job = case_job(loaded(unseen=unseen), product, judge=judge, evals=tmp_path)
    report = run_jobs([job], ledger)
    assert report.not_proved == [] and report.lines == ledger.lines()
    (line,) = ledger.lines()
    return line


def test_one_case_gives_one_line_with_the_text_hash(tmp_path: Path):  # r93
    product = StubProduct()
    line = one_line(tmp_path, product, StubJudge(True, True))
    assert line.text_hash == product.text_hash() and line.case_hash == result_hash("case")
    assert (line.runs, line.result) == (1, "green")
    assert line.usd == pytest.approx(0.22)
    assert line.models == [TEACHER_MODEL, "judge"] and line.host_version == "2.0"
    assert product.sent == [pytest.approx(0.50)]
    (raw,) = (tmp_path / "runs").iterdir()
    assert raw.name.endswith("-park.jsonl") and raw.read_text(encoding="utf-8") == RUN.raw
    saved = json.loads((tmp_path / "replies" / "old" / "park.json").read_text(encoding="utf-8"))
    assert saved["reply"] == RUN.text and saved["tool_calls"] == ["Bash"]
    assert [answer["passed"] for answer in saved["judge"]] == [True, True]
    assert (saved["text_hash"], saved["case_hash"]) == ("text", result_hash("case"))


def test_failed_question_is_red(tmp_path: Path):
    line = one_line(tmp_path, StubProduct(), StubJudge(False, True))
    assert (line.result, line.note, line.guard) == ("red", "failed questions: 1", False)


def test_flow_that_does_not_fit_does_not_start(tmp_path: Path):  # r94
    started: list[float] = []
    job = Job("flow", "return-after-break", "old", lambda reserve: started.append(reserve))  # type: ignore[arg-type,func-returns-value]
    report = run_jobs([job], ledger_in(tmp_path, LIMIT_USD - 1.0))
    assert started == []
    assert report.not_proved == ["return-after-break: needs 2.00 USD, 1.00 USD left"]


def test_leaked_id_keeps_the_judge_out(tmp_path: Path):  # r95
    product = StubProduct(replace(RUN, text="Saved as ans_0123456789ab."))
    judge = StubJudge(True)
    line = one_line(tmp_path, product, judge)
    assert line.result == "red" and judge.calls == 0
    assert "ans_0123456789ab" in line.note


def test_green_old_case_is_a_guard(tmp_path: Path):  # r142
    line = one_line(tmp_path, StubProduct(), StubJudge(True, True))
    assert line.guard is True and line.note == "guard: the old product passes"


@pytest.mark.parametrize("spent", [0.0, LIMIT_USD + 1.0])
def test_import_case_is_red_with_no_paid_run(tmp_path: Path, spent: float):  # r143
    product = StubProduct(red="the old product cannot import messages")
    ledger = ledger_in(tmp_path, spent)
    report = run_jobs([case_job(loaded(), product, evals=tmp_path)], ledger)
    (line,) = report.lines
    assert (line.result, line.runs, line.usd) == ("red", 0, 0.0)
    assert line.note == product.red and product.sent == []


@pytest.mark.parametrize("spent", [0.0, LIMIT_USD + 1.0])
def test_closed_window_gives_two_free_red_flows(tmp_path: Path, spent: float):
    report = run_jobs(closed_window_jobs(StubProduct()), ledger_in(tmp_path, spent))  # type: ignore[arg-type]
    assert [line.name for line in report.lines] == FLOWS
    for line in report.lines:
        assert (line.kind, line.result, line.runs, line.usd) == ("flow", "red", 0, 0.0)
        assert line.note == "the start text shows no unfinished task and no weak pattern"


def test_denied_tool_call_is_invalid(tmp_path: Path):  # r146
    judge = StubJudge(True)
    line = one_line(tmp_path, StubProduct(replace(RUN, denied=["Bash: date"])), judge)
    assert line.result == "invalid" and judge.calls == 0
    assert line.usd == pytest.approx(0.20) and "Bash: date" in line.note


def test_api_error_is_stopped_with_its_reason(tmp_path: Path):
    judge = StubJudge(True)
    line = one_line(tmp_path, StubProduct(replace(RUN, stopped="overloaded")), judge)
    assert (line.result, line.note) == ("stopped", "overloaded") and judge.calls == 0


def test_run_with_no_cost_counts_the_reserve(tmp_path: Path):
    line = one_line(tmp_path, StubProduct(replace(RUN, usd=None)), StubJudge(True))
    assert (line.result, line.usd) == ("stopped", 0.60)


def test_run_with_no_cost_stops_the_paid_jobs_of_each_command(tmp_path: Path):
    product = StubProduct(replace(RUN, usd=None))
    ledger = ledger_in(tmp_path)
    for _ in range(2):
        paid = [case_job(loaded(name), product, evals=tmp_path) for name in ("one", "two")]
        report = run_jobs([*paid, *closed_window_jobs(product)], ledger)  # type: ignore[arg-type]
        assert [line.name for line in report.lines] == ["one", *FLOWS]
        assert report.not_proved == ["two: not started, because the run of one stopped"]
    stopped = [line.usd for line in ledger.lines() if line.result == "stopped"]
    assert stopped == [0.60, 0.60] and product.sent == [pytest.approx(0.50)] * 2
    assert ledger.left() == pytest.approx(LIMIT_USD - 1.20)


def test_judge_with_no_cost_counts_its_limit(tmp_path: Path):
    line = one_line(tmp_path, StubProduct(), StubJudge(True, True, usd=None))
    assert line.usd == pytest.approx(0.30)


def test_judge_problem_is_invalid(tmp_path: Path):
    line = one_line(tmp_path, StubProduct(), StubJudge(problem="no structured answer"))
    assert (line.result, line.note) == ("invalid", "no structured answer")


@pytest.mark.parametrize("error", [KeyboardInterrupt(), RuntimeError("boom")])
def test_interrupt_counts_the_reserve(tmp_path: Path, error: BaseException):
    ledger = ledger_in(tmp_path)

    def start(reserve: float) -> LedgerLine:
        raise error

    with pytest.raises(type(error)):
        run_jobs([Job("case", "park", "old", start, "text", "case")], ledger)
    (line,) = ledger.lines()
    assert (line.result, line.usd, line.runs) == ("stopped", 0.60, 1)
    assert (line.text_hash, line.case_hash, line.note) == ("text", "case", type(error).__name__)


def test_problem_before_the_run_costs_nothing(tmp_path: Path):
    product = StubProduct()
    product.fail = EvalError("uv is not on PATH")
    ledger = ledger_in(tmp_path)
    with pytest.raises(EvalError, match="uv"):
        run_jobs([case_job(loaded(), product, evals=tmp_path)], ledger)
    assert ledger.lines() == []


def test_problem_after_the_run_counts_the_reserve(tmp_path: Path):
    def judge(case: Case, reply: str) -> Verdict:
        raise EvalError("claude is not on PATH")

    ledger = ledger_in(tmp_path)
    with pytest.raises(RuntimeError, match="claude"):
        run_jobs([case_job(loaded(), StubProduct(), judge=judge, evals=tmp_path)], ledger)
    assert [(line.result, line.usd) for line in ledger.lines()] == [("stopped", 0.60)]


@pytest.mark.parametrize(
    ("run", "judge", "note"),
    [
        (replace(RUN, text="ans_0123456789ab"), StubJudge(True), "1 failed checks"),
        (replace(RUN, denied=["Bash: secret"]), StubJudge(True), "denied call"),
        (replace(RUN, stopped="secret"), StubJudge(True), "the run stopped"),
        (RUN, StubJudge(problem="secret"), "judge problem"),
        (RUN, StubJudge(True, False), "failed questions: 2"),
    ],
)
def test_note_of_an_unseen_case_has_no_text(
    tmp_path: Path, run: ClaudeRun, judge: StubJudge, note: str
):
    line = one_line(tmp_path, StubProduct(run), judge, unseen=True)
    assert line.note == note
    saved = tmp_path / "unseen" / "replies" / "old" / "park.json"
    assert saved.is_file() == (line.result in DECIDED)
    assert len(list((tmp_path / "unseen" / "runs").iterdir())) == 1
    assert not (tmp_path / "replies").exists() and not (tmp_path / "runs").exists()


@pytest.mark.parametrize(
    ("run", "judge"),
    [
        (replace(RUN, text="", denied=["Bash: x"]), StubJudge(True)),
        (replace(RUN, text="", stopped="overloaded"), StubJudge(True)),
        (RUN, StubJudge(problem="no structured answer")),
    ],
)
def test_run_that_does_not_count_keeps_the_saved_reply(
    tmp_path: Path, run: ClaudeRun, judge: StubJudge
):
    path = tmp_path / "replies" / "old" / "park.json"
    ledger = ledger_in(tmp_path)

    def start(run: ClaudeRun, judge: StubJudge) -> None:
        run_jobs([case_job(loaded(), StubProduct(run), judge=judge, evals=tmp_path)], ledger)

    start(run, judge)
    assert not path.exists()
    start(RUN, StubJudge(False, True))
    valid = path.read_text(encoding="utf-8")
    start(run, judge)
    assert path.read_text(encoding="utf-8") == valid


@pytest.mark.parametrize("error", [EvalError("tutor setup: secret"), ValueError("secret")])
def test_error_of_an_unseen_case_has_no_text(tmp_path: Path, error: Exception):
    product = StubProduct()
    product.fail = error
    job = case_job(loaded(unseen=True), product, evals=tmp_path)
    with pytest.raises(Exception) as caught:
        job.start(0.60)
    assert str(caught.value) == f"park: {type(error).__name__}"
    assert isinstance(caught.value, EvalError) == isinstance(error, EvalError)
    assert caught.value.__suppress_context__


CASE_FILE = """\
name: park
situation: s
history: {}
message: m
checks: {}
questions: [q]
"""


def labels(evals: Path, good: int, near: int) -> None:
    (evals / "cases").mkdir()
    (evals / "cases" / "park.yaml").write_text(CASE_FILE, encoding="utf-8")
    (evals / "labelled").mkdir()
    for number in range(good + near):
        fault = "" if number < good else "fault: a false fact\nfails: 1\n"
        text = f"case: park\nreply: r\ngood: {'true' if number < good else 'false'}\n{fault}"
        (evals / "labelled" / f"l{number:02}.yaml").write_text(text, encoding="utf-8")


class LabelJudge(StubJudge):
    """Say yes to the first calls and no to the rest, as the labels of `labels` expect."""

    def __init__(self, good: int, **changes: Any) -> None:
        super().__init__(True, **changes)
        self.good = good

    def __call__(self, case: Case, reply: str) -> Verdict:
        verdict = super().__call__(case, reply)
        if self.calls <= self.good:
            return verdict
        return replace(verdict, answers=[Answer(number=1, passed=False, quote="")])


def test_right_labels_make_the_judge_trusted(tmp_path: Path):
    labels(tmp_path, 10, 10)
    ledger = ledger_in(tmp_path)
    assert not judge_is_trusted(ledger, tmp_path)
    line = judge_check(ledger, judge=LabelJudge(10), evals=tmp_path)
    assert ledger.lines() == [line]
    assert (line.kind, line.name, line.result, line.runs) == (
        "judge",
        "labelled-replies",
        "green",
        20,
    )
    assert (line.text_hash, line.case_hash) == (judge_hash(), labelled_hash(tmp_path))
    assert (line.models, line.host_version) == (["judge"], "2.1")
    assert line.usd == pytest.approx(0.40)
    assert judge_is_trusted(ledger, tmp_path)
    shutil.rmtree(tmp_path / "labelled")
    assert not judge_is_trusted(ledger, tmp_path)


@pytest.mark.parametrize(("good", "near"), [(10, 9), (11, 9), (0, 0)])
def test_too_few_labels_are_not_green(tmp_path: Path, good: int, near: int):
    labels(tmp_path, good, near)
    line = judge_check(ledger_in(tmp_path), judge=LabelJudge(good), evals=tmp_path)
    assert (line.result, line.runs) == ("red", good + near)


def test_wrong_label_is_in_the_note(tmp_path: Path):
    labels(tmp_path, 10, 10)
    line = judge_check(ledger_in(tmp_path), judge=LabelJudge(9), evals=tmp_path)
    assert (line.result, line.note) == ("red", "wrong: park good 10")


def test_judge_check_keeps_each_answer_for_a_reader(tmp_path: Path):
    labels(tmp_path, 1, 1)
    judge_check(ledger_in(tmp_path), judge=LabelJudge(1), evals=tmp_path)
    (path,) = (tmp_path / "runs").glob("*-judge-check.jsonl")
    good, near = [json.loads(text) for text in path.read_text(encoding="utf-8").splitlines()]
    assert (good["label"]["case"], good["verdict"]["usd"]) == ("park", 0.02)
    assert good["verdict"]["answers"] == [{"number": 1, "passed": True, "quote": "went"}]
    assert (near["label"]["fault"], near["verdict"]["problem"]) == ("a false fact", None)
    assert not near["verdict"]["answers"][0]["passed"]


def test_judge_check_stops_at_its_reserve(tmp_path: Path):
    labels(tmp_path, 10, 10)
    judge = LabelJudge(10, usd=None)
    line = judge_check(ledger_in(tmp_path), judge=judge, evals=tmp_path)
    assert judge.calls == 10 and (line.result, line.runs) == ("stopped", 10)
    assert line.usd == pytest.approx(1.00)
    assert line.note == "10 of 20 labels"


def test_judge_check_that_does_not_fit_does_not_start(tmp_path: Path):
    labels(tmp_path, 10, 10)
    judge = LabelJudge(10)
    with pytest.raises(EvalError, match="needs 1.00 USD, 0.50 USD left"):
        judge_check(ledger_in(tmp_path, LIMIT_USD - 0.5), judge=judge, evals=tmp_path)
    assert judge.calls == 0


@pytest.mark.parametrize(
    ("error", "fail_at", "usd"),
    [(KeyboardInterrupt(), 1, 0.10), (RuntimeError(), 3, 0.14), (EvalError("x"), 3, 0.04)],
)
def test_broken_judge_check_leaves_its_cost(
    tmp_path: Path, error: BaseException, fail_at: int, usd: float
):
    labels(tmp_path, 10, 10)
    inner = LabelJudge(10)

    def judge(case: Case, reply: str) -> Verdict:
        if inner.calls + 1 == fail_at:
            raise error
        return inner(case, reply)

    ledger = ledger_in(tmp_path)
    with pytest.raises(type(error)):
        judge_check(ledger, judge=judge, evals=tmp_path)
    (line,) = ledger.lines()
    assert (line.result, line.note) == ("stopped", type(error).__name__)
    assert line.usd == pytest.approx(usd)


def test_judge_check_with_a_problem_before_the_first_call_costs_nothing(tmp_path: Path):
    labels(tmp_path, 10, 10)

    def judge(case: Case, reply: str) -> Verdict:
        raise EvalError("claude is not on PATH")

    ledger = ledger_in(tmp_path)
    with pytest.raises(EvalError):
        judge_check(ledger, judge=judge, evals=tmp_path)
    assert ledger.lines() == []


def test_a_run_of_another_model_is_invalid(tmp_path: Path):
    judge = StubJudge(True, True)
    line = one_line(tmp_path, StubProduct(replace(RUN, models=["other"])), judge)
    assert (line.result, line.note) == ("invalid", "the teacher model is not in: other")
    assert judge.calls == 0
