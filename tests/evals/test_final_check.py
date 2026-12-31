"""The final check: its result from the reply files, and its command with stubs."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from evals.__main__ import main
from evals.case_file import Case, Checks, History, LoadedCase
from evals.claude_code import ClaudeRun
from evals.final_check import case_result, flow_result
from evals.flow_file import Flow, LoadedFlow, Step
from evals.judge import Answer, result_hash
from evals.ledger import Ledger, LedgerLine
from evals.saved_reply import final_file, save_flow, save_reply
from tests.evals.test_commands import SECRET, add_line, names, write_case, write_flow
from tests.evals.test_flow_job import StubJudge as StubFlowJudge
from tests.evals.test_flow_job import StubLearner, StubTeacher
from tests.evals.test_harness import RUN, StubJudge

LEAD = "takes-the-lead"
REVERSED = "meaning-reversing-error"
# Two questions of the case and three shared questions.
RIGHT = (True,) * 5


def lead(name: str = LEAD) -> LoadedCase:
    case = Case(
        name=name,
        situation="s",
        history=History(),
        message="m",
        checks=Checks(),
        questions=["q1", "q2"],
        explains=False,
    )
    return LoadedCase(case, "case", False)


def answers(*passed: bool) -> list[Answer]:
    return [Answer(number=n, passed=yes, quote="went") for n, yes in enumerate(passed, 1)]


def save(
    evals: Path,
    loaded: LoadedCase,
    number: int,
    passed: tuple[bool, ...] = RIGHT,
    failed: list[str] | None = None,
    text_hash: str = "text",
    case_hash: str = result_hash("case"),
) -> None:
    save_reply(
        loaded,
        "new",
        RUN,
        failed or [],
        [] if failed else answers(*passed),
        folder=evals / "work",
        text_hash=text_hash,
        case_hash=case_hash,
        evals=evals,
        file=final_file(loaded.case.name, number),
    )


def failing(number: int) -> tuple[bool, ...]:
    return tuple(n != number for n in range(1, len(RIGHT) + 1))


def outcome(evals: Path, loaded: LoadedCase) -> tuple[str, str]:
    result = case_result(loaded, "text", evals)
    assert result.name == loaded.case.name
    return result.result, result.note


def test_two_of_three_is_green(tmp_path: Path):  # r630
    for number, passed in enumerate((RIGHT, failing(1), RIGHT), 1):
        save(tmp_path, lead(), number, passed)
    assert outcome(tmp_path, lead()) == ("green", "")
    save(tmp_path, lead(), 3, failing(1))
    assert outcome(tmp_path, lead()) == ("red", "question 1: 1 of 3 runs")


@pytest.mark.parametrize(("question", "result"), [(1, "red"), (3, "green")])
def test_a_reversed_meaning_needs_each_run(tmp_path: Path, question: int, result: str):  # r601
    for number, passed in enumerate((RIGHT, failing(question), RIGHT), 1):
        save(tmp_path, lead(REVERSED), number, passed)
    assert outcome(tmp_path, lead(REVERSED))[0] == result


def test_a_failed_check_is_red(tmp_path: Path):  # r602
    for number in (1, 2, 3):
        failed = ["the reply shows an id"] if number == 2 else None
        save(tmp_path, lead(), number, failed=failed)
    assert outcome(tmp_path, lead()) == ("red", "run 2: 1 failed checks")


@pytest.mark.parametrize("third", [None, {"text_hash": "old"}, {"case_hash": "old"}])
def test_a_run_that_is_not_there(tmp_path: Path, third: dict[str, str] | None):
    save(tmp_path, lead(), 1)
    save(tmp_path, lead(), 2)
    if third is not None:
        save(tmp_path, lead(), 3, **third)  # type: ignore[arg-type]
    assert outcome(tmp_path, lead()) == ("not proved", "")


@pytest.mark.parametrize(
    ("passed", "failed", "result", "note"),
    [
        ((True, True), [], "green", ""),
        ((True, False), [], "red", "failed questions: 2"),
        ((True, True), ["turn 1: no"], "red", "1 failed checks"),
    ],
)
def test_a_flow_needs_each_question(
    tmp_path: Path, passed: tuple[bool, ...], failed: list[str], result: str, note: str
):
    flow = Flow(
        name="talk",
        situation="s",
        learner="l",
        history=History(),
        steps=[Step(say="hi")],
        questions=["q1", "q2"],
    )
    loaded = LoadedFlow(flow, "flow")
    assert flow_result(loaded, "text", tmp_path).result == "not proved"
    save_flow(
        "talk",
        "new",
        [],
        failed,
        answers(*passed),
        folder=tmp_path / "work",
        text_hash="text",
        case_hash=result_hash("flow"),
        evals=tmp_path,
        file=final_file("talk"),
    )
    got = flow_result(loaded, "text", tmp_path)
    assert (got.name, got.result, got.note) == ("talk", result, note)


class Teacher(StubTeacher):
    """Give the queued run or break to each next case, and then the usual run."""

    def __init__(self) -> None:
        super().__init__()
        self.queue: list[ClaudeRun | BaseException] = []

    def send(self, folder: Path, message: str, max_usd: float) -> ClaudeRun:
        run = super().send(folder, message, max_usd)
        queued = self.queue.pop(0) if self.queue else run
        if isinstance(queued, BaseException):
            raise queued
        return queued


class Final:
    def __init__(self, evals: Path) -> None:
        self.evals = evals
        self.product = Teacher()
        # `write_case` has one question, and six shared questions apply to it.
        self.judge = StubJudge(*(True,) * 6)
        add_line(evals)

    def __call__(self, *argv: str) -> int:
        products: Any = {"new": self.product}
        return main(
            ["final", *argv],
            evals=self.evals,
            products=products,
            judge=self.judge,
            flow_judge=StubFlowJudge(),
            learner=StubLearner(),
        )

    def lines(self) -> list[LedgerLine]:
        return Ledger(self.evals / "ledger.jsonl").lines()[1:]


@pytest.fixture
def final(tmp_path: Path) -> Final:
    return Final(tmp_path)


def test_each_run_has_a_line_and_a_file(final: Final, capsys: pytest.CaptureFixture[str]):  # r603
    write_case(final.evals / "cases", "park")
    assert final() == 0
    assert [(line.runs, line.note) for line in final.lines()] == [
        (1, "final check, run 1"),
        (1, "final check, run 2"),
        (1, "final check, run 3"),
    ]
    files = sorted(path.name for path in (final.evals / "replies" / "final").iterdir())
    assert files == ["park-1.json", "park-2.json", "park-3.json"]
    assert capsys.readouterr().out.splitlines() == [
        "park new green 0.22 USD: final check, run 1",
        "park new green 0.22 USD: final check, run 2",
        "park new green 0.22 USD: final check, run 3",
        "final check: park green",
        "spent 0.66 of 28.00 USD",
    ]


@pytest.mark.parametrize("broken", [{"stopped": "overloaded"}, {"denied": ["Bash: x"]}])
def test_only_the_missing_run_is_paid(
    final: Final, capsys: pytest.CaptureFixture[str], broken: dict[str, Any]
):  # r604
    write_case(final.evals / "cases", "park")
    final.product.queue = [RUN, RUN, replace(RUN, **broken)]
    assert final() == 1
    assert "final check: park not proved" in capsys.readouterr().out.splitlines()
    assert final() == 0 and len(final.product.sent) == 4
    second = capsys.readouterr().out.splitlines()
    assert final() == 0 and len(final.product.sent) == 4
    assert capsys.readouterr().out.splitlines() == second[1:]


def test_an_interrupt_keeps_the_money(final: Final):
    write_case(final.evals / "cases", "park")
    final.product.queue = [RUN, KeyboardInterrupt()]
    with pytest.raises(KeyboardInterrupt):
        final()
    stopped = final.lines()[-1]
    assert (stopped.result, stopped.note) == ("stopped", "final check, run 2: KeyboardInterrupt")
    # The reserve is two times the highest measured cost.
    assert stopped.usd == pytest.approx(0.44)
    assert final() == 0 and len(final.product.sent) == 4
    assert [line.note for line in final.lines()[2:]] == ["final check, run 2", "final check, run 3"]


def test_a_red_case_is_not_paid_again(final: Final):
    write_case(final.evals / "cases", "park")
    final.judge = StubJudge(False, *(True,) * 5)
    assert final() == 1 and len(final.product.sent) == 3
    assert final() == 1 and len(final.product.sent) == 3 and final.judge.calls == 3


def test_an_unseen_case_shows_only_its_result(
    final: Final, capsys: pytest.CaptureFixture[str]
):  # r609
    write_case(final.evals / "unseen", "hidden", SECRET)
    final.product.run = replace(RUN, text=SECRET)
    said = [Answer(number=n, passed=n > 1, quote=SECRET) for n in range(1, 7)]
    final.judge.verdict = replace(final.judge.verdict, answers=said)
    assert final() == 1
    out = capsys.readouterr().out
    assert "final check: hidden red\n" in out and SECRET not in out
    assert len(list((final.evals / "unseen" / "replies" / "final").iterdir())) == 3
    assert not (final.evals / "replies").exists()
    assert not any(SECRET in line.note for line in final.lines())


def test_flows_come_first(final: Final):
    write_case(final.evals / "cases", "park")
    write_flow(final.evals, "talk")
    assert final() == 0
    assert names(final.evals)[1:] == ["talk", "park", "park", "park"]
    assert final.lines()[0].note == "final check"
    assert (final.evals / "replies" / "final" / "talk.json").is_file()
