"""The job of a flow, with stubs of the teacher, the learner and the judge."""

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from evals.__main__ import main
from evals.case_file import Checks, History
from evals.claude_code import ClaudeRun, parse_stream
from evals.flow_file import Flow, LoadedFlow, Step, load_flows
from evals.harness import flow_job, run_jobs
from evals.judge import Answer, Verdict, ask_flow_judge, judge_hash, result_hash
from evals.ledger import Ledger, LedgerLine
from evals.products.contract import StoredFacts, StoredMistake
from evals.settings import EVALS, LEARNER_MODEL, TEACHER_MODEL
from tests.evals.test_commands import add_line
from tests.evals.test_harness import FACTS, StubProduct, ledger_in

QUESTION = "Does teacher 2 answer?"
OPENER_INPUT = "the input of an opener run"


def run_of(text: str, *blocks: str, **changes: Any) -> ClaudeRun:
    fields: dict[str, Any] = {
        "text": text,
        "blocks": blocks or ("text",),
        "usd": 0.10,
        "models": [TEACHER_MODEL],
        "host_version": "2.0",
        "stopped": None,
        "raw": f'{{"text": "{len(text)}"}}\n',
    }
    return replace(parse_stream(""), **fields | changes)


FIRST = run_of("Hello!")
LATER = run_of("Nice.", "mcp__tutor__remember", "text")


class StubChat:
    def __init__(self, product: "StubTeacher") -> None:
        self.product = product
        self.turns = 0

    def send(self, text: str, seconds: int = 0) -> ClaudeRun:
        self.product.sent.append(text)
        self.turns += 1
        if self.product.runs:
            return self.product.runs.pop(0)
        return FIRST if self.turns == 1 else LATER

    def compact(self) -> ClaudeRun:
        self.product.sent.append("/compact")
        return run_of("", "nothing", usd=0.01)


class StubTeacher(StubProduct):
    name = "new"

    def __init__(self, *runs: ClaudeRun) -> None:
        super().__init__()
        self.runs = list(runs)
        self.sent: list[Any] = []
        self.limits: list[float] = []
        self.facts: list[StoredFacts] = []

    @contextmanager
    def chat(self, folder: Path, max_usd: float) -> Generator[StubChat]:
        self.limits.append(max_usd)
        yield StubChat(self)

    def opener_input(self) -> str:
        return OPENER_INPUT

    def tell_opener(self, folder: Path, text: str) -> None:
        self.sent.append(("told", text))

    @contextmanager
    def locked(self, folder: Path) -> Generator[None]:
        self.sent.append("locked")
        try:
            yield
        finally:
            self.sent.append("unlocked")

    def read_facts(self, folder: Path) -> StoredFacts:
        return self.facts.pop(0) if self.facts else FACTS


class StubLearner:
    def __init__(self, text: str = "I has a cat.", **changes: Any) -> None:
        self.calls: list[tuple[str, list[tuple[str, str]], str]] = []
        self.run = run_of(text, usd=0.005, models=[LEARNER_MODEL], **changes)

    def __call__(self, sheet: str, chat: list[tuple[str, str]], task: str) -> ClaudeRun:
        self.calls.append((sheet, list(chat), task))
        return self.run


class StubJudge:
    def __init__(self, passed: bool = True, **changes: Any) -> None:
        self.calls = 0
        verdict = Verdict([Answer(number=1, passed=passed, quote="Nice.")], 0.02, ["judge"], None)
        self.verdict = replace(verdict, **changes)

    def __call__(self, flow: Flow, turns: list[Any]) -> Verdict:
        self.calls += 1
        return self.verdict


STEPS = [Step(say="hi"), Step(write="Make a mistake."), Step(event="compact"), Step(say="bye")]


def loaded(*steps: Step) -> LoadedFlow:
    flow = Flow(
        name="talk",
        situation="s",
        learner="You are Mila.",
        history=History(),
        steps=list(steps) or STEPS,
        questions=[QUESTION],
    )
    return LoadedFlow(flow, "flow")


def play(
    tmp_path: Path,
    teacher: StubTeacher,
    *steps: Step,
    learner: StubLearner | None = None,
    judge: Any = None,
) -> LedgerLine:
    ledger = ledger_in(tmp_path)
    job = flow_job(
        loaded(*steps),
        teacher,
        judge=judge or StubJudge(),
        learner=learner or StubLearner(),
        evals=tmp_path,
    )
    report = run_jobs([job], ledger)
    assert report.not_proved == [] and report.lines == ledger.lines()
    (line,) = ledger.lines()
    return line


def saved(tmp_path: Path) -> dict[str, Any]:
    return json.loads((tmp_path / "replies" / "new" / "talk.json").read_text(encoding="utf-8"))


def test_a_green_flow(tmp_path: Path):
    teacher, learner = StubTeacher(), StubLearner()
    line = play(tmp_path, teacher, learner=learner)
    assert (line.kind, line.name, line.product) == ("flow", "talk", "new")
    assert (line.result, line.runs, line.note, line.guard) == ("green", 1, "", False)
    assert (line.text_hash, line.case_hash) == ("text", result_hash("flow"))
    assert teacher.sent == ["hi", "I has a cat.", "/compact", "bye"]
    # The reserve of 2.00 keeps the money of the judge and of one learner message.
    assert teacher.limits == [pytest.approx(1.88)]
    (raw,) = (tmp_path / "runs").iterdir()
    assert len(raw.read_text(encoding="utf-8").splitlines()) == 5


def test_the_learner_never_sees_checks_or_questions(tmp_path: Path):
    learner = StubLearner()
    checks = Checks(kept=["SECRETCHECK"])
    play(tmp_path, StubTeacher(), Step(say="hi"), Step(write="W.", checks=checks), learner=learner)
    assert learner.calls == [("You are Mila.", [("learner", "hi"), ("teacher", "Hello!")], "W.")]


def test_a_new_chat_has_its_own_first_turn_and_the_money_that_is_left(tmp_path: Path):
    teacher = StubTeacher()
    steps = (Step(say="hi"), Step(event="new_chat"), Step(say="hi again"))
    assert play(tmp_path, teacher, *steps).result == "green"
    assert teacher.limits == [pytest.approx(1.90), pytest.approx(1.80)]


def chat_of_the_judge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, teacher: StubTeacher, *steps: Step
) -> list[dict[str, str]]:
    """Play a green flow, and give the chat that its one call of the judge has."""
    monkeypatch.setattr("evals.judge.clean_env", lambda folder, extra: {})
    prompts: list[str] = []

    def judge_run(prompt: str, **options: Any) -> ClaudeRun:
        prompts.append(prompt)
        answers = [{"number": 1, "passed": True, "quote": "Nice."}]
        return run_of("", usd=0.03, models=["judge"], structured={"answers": answers})

    line = play(tmp_path, teacher, *steps, judge=partial(ask_flow_judge, run=judge_run))
    assert (line.result, line.note) == ("green", "")
    (prompt,) = prompts
    chat, questions = prompt.split("\n\nQuestions:\n")
    assert questions == f"1. {QUESTION}"
    return json.loads(chat)["chat"]


def test_all_turns_reach_the_judge_in_one_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert chat_of_the_judge(tmp_path, monkeypatch, StubTeacher()) == [
        {"learner 1": "hi"},
        {"teacher 1": "Hello!"},
        {"learner 2": "I has a cat."},
        {"teacher 2": "Nice."},
        {"event": "compact"},
        {"learner 3": "bye"},
        {"teacher 3": "Nice."},
    ]


def test_an_opener_is_a_teacher_turn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    opener = run_of("Did the landlord answer?")
    teacher = StubTeacher(FIRST, opener, FIRST, LATER)
    steps = (Step(say="hi"), Step(event="new_chat"), Step(event="opener"))
    after = (Step(say="No."), Step(say="Bye."))
    assert chat_of_the_judge(tmp_path, monkeypatch, teacher, *steps, *after) == [
        {"learner 1": "hi"},
        {"teacher 1": "Hello!"},
        {"event": "opener"},
        {"teacher 2": "Did the landlord answer?"},
        {"learner 3": "No."},
        {"teacher 3": "Hello!"},
        {"learner 4": "Bye."},
        {"teacher 4": "Nice."},
    ]
    assert teacher.sent == ["hi", OPENER_INPUT, "No.", "Bye."]


@pytest.mark.parametrize(
    ("run", "note"),
    [
        (run_of("word " * 50 + "what?"), "turn 1: the opener has 51 words"),
        (run_of("Who? What?"), "turn 1: the opener has 2 question marks"),
        (run_of("Who?", "mcp__tutor__remember", "text"), "turn 1: the teacher gave mcp__tutor__"),
        (run_of("Who has fact_00000000?"), "turn 1: the reply shows an id"),
    ],
)
def test_a_bad_opener_asks_no_judge(tmp_path: Path, run: ClaudeRun, note: str):
    judge = StubJudge()
    line = play(tmp_path, StubTeacher(run), Step(event="opener"), judge=judge)
    assert (line.result, judge.calls) == ("red", 0)
    assert line.note.startswith(note)


def test_the_learner_sees_the_opener_as_a_text_of_the_teacher(tmp_path: Path):
    learner = StubLearner()
    teacher = StubTeacher(run_of("Who?"), FIRST)
    play(tmp_path, teacher, Step(event="opener"), Step(write="W."), learner=learner)
    assert learner.calls == [("You are Mila.", [("teacher", "Who?")], "W.")]


def test_a_told_opener(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    teacher = StubTeacher()
    steps = (Step(say="hi"), Step(event="new_chat"), Step(told="How was it?"), Step(say="Good."))
    assert chat_of_the_judge(tmp_path, monkeypatch, teacher, *steps) == [
        {"learner 1": "hi"},
        {"teacher 1": "Hello!"},
        {"event": 'the teacher wrote first in another chat: "How was it?"'},
        {"learner 2": "Good."},
        {"teacher 2": "Hello!"},
    ]
    assert teacher.sent == ["hi", ("told", "How was it?"), "Good."]
    (line,) = Ledger(tmp_path / "ledger.jsonl").lines()
    assert line.usd == pytest.approx(0.10 + 0.10 + 0.03)


def test_the_memory_is_locked_to_the_end_of_the_chat(tmp_path: Path):
    teacher = StubTeacher()
    steps = (Step(say="a"), Step(event="locked_memory"), Step(say="b"), Step(say="c"))
    last = (Step(event="new_chat"), Step(say="d"))
    assert play(tmp_path, teacher, *steps, *last).result == "green"
    assert teacher.sent == ["a", "locked", "b", "c", "unlocked", "d"]
    turns = saved(tmp_path)["turns"]
    assert [turn.get("event") for turn in turns] == [None, "locked_memory", None, None, None]


def test_a_broken_run_leaves_no_lock(tmp_path: Path):
    teacher = StubTeacher(replace(FIRST, stopped="time limit"))
    steps = (Step(event="locked_memory"), Step(say="b"), Step(say="c"))
    assert play(tmp_path, teacher, *steps).result == "stopped"
    assert teacher.sent == ["locked", "b", "unlocked"]


def test_a_red_check_asks_no_judge(tmp_path: Path):
    bad = run_of("Score: 8. See fact_00000000.", "text")
    teacher, judge = StubTeacher(FIRST, bad), StubJudge()
    line = play(tmp_path, teacher, judge=judge)
    assert (line.result, judge.calls) == ("red", 0)
    assert "turn 2: the reply shows an id: fact_00000000" in line.note
    assert "turn 2: the reply shows machine words: Score: 8" in line.note
    assert "turn 2: the teacher gave text" in line.note
    turns = saved(tmp_path)["turns"]
    assert [turn.get("tool_calls") for turn in turns] == [[], [], None, []]
    assert teacher.sent[-1] == "bye"


def test_a_clean_step_with_a_stored_mistake_is_red(tmp_path: Path):
    after = replace(FACTS, mistakes=[StoredMistake("I has", "I have", "have-form")])
    teacher, judge = StubTeacher(), StubJudge()
    teacher.facts = [FACTS, after]
    line = play(tmp_path, teacher, Step(say="hi", clean=True), judge=judge)
    assert (line.result, judge.calls) == ("red", 0)
    assert line.note == "turn 1: the product stored a new mistake: I has"


def test_a_stored_key_in_a_reply_is_a_machine_word(tmp_path: Path):
    stored = replace(FACTS, mistakes=[StoredMistake("I has", "I have", "have-form")])
    teacher = StubTeacher(run_of("That is have-form."))
    teacher.facts = [FACTS, stored]
    line = play(tmp_path, teacher, Step(say="hi"))
    assert line.note == "turn 1: the reply shows machine words: have-form"


def test_costs_of_teacher_learner_and_judge_are_one_line(tmp_path: Path):
    line = play(tmp_path, StubTeacher())
    assert line.usd == pytest.approx(0.10 + 0.10 + 0.01 + 0.10 + 0.005 + 0.02)
    assert line.models == [TEACHER_MODEL, LEARNER_MODEL, "judge"]
    assert line.host_version == "2.0"


@pytest.mark.parametrize(
    ("changes", "result", "usd"),
    [
        ({"stopped": "time limit"}, "stopped", 0.20),
        ({"stopped": "time limit", "usd": None}, "stopped", 2.00),
        ({"models": ["other"]}, "invalid", 0.20),
        ({"denied": ["Bash: date"]}, "invalid", 0.20),
    ],
)
def test_a_flow_that_stops_in_the_middle_has_one_line_with_its_cost(
    tmp_path: Path, changes: dict[str, Any], result: str, usd: float
):
    teacher, judge = StubTeacher(FIRST, replace(LATER, **changes)), StubJudge()
    line = play(tmp_path, teacher, Step(say="hi"), Step(say="a"), Step(say="b"), judge=judge)
    assert (line.result, line.usd) == (result, pytest.approx(usd))
    assert line.note.startswith("turn 2: ")
    assert teacher.sent == ["hi", "a"] and judge.calls == 0
    assert not (tmp_path / "replies").exists()


@pytest.mark.parametrize(
    ("learner", "result"),
    [
        (StubLearner(""), "invalid"),
        (StubLearner("a" * 501), "invalid"),
        (StubLearner(stopped="time limit"), "stopped"),
    ],
)
def test_a_bad_learner_message_is_not_red(tmp_path: Path, learner: StubLearner, result: str):
    teacher = StubTeacher()
    line = play(tmp_path, teacher, learner=learner)
    assert (line.result, line.usd) == (result, pytest.approx(0.105))
    assert teacher.sent == ["hi"]


@pytest.mark.parametrize(
    ("judge", "result", "note"),
    [
        (StubJudge(False), "red", "failed questions: 1"),
        (StubJudge(problem="broken", usd=None), "invalid", "broken"),
    ],
)
def test_the_judge_decides(tmp_path: Path, judge: StubJudge, result: str, note: str):
    line = play(tmp_path, StubTeacher(), judge=judge)
    assert (line.result, line.note) == (result, note)


def test_saved_flow_has_no_private_text(tmp_path: Path):
    private = f"Write to mila@example.com from {Path.home()}/notes."
    teacher = StubTeacher(run_of(private))
    answers = [Answer(number=1, passed=False, quote=private)]
    play(tmp_path, teacher, Step(say=private), judge=StubJudge(answers=answers))
    text = json.dumps(saved(tmp_path))
    assert "mila@example.com" not in text and str(Path.home()) not in text
    assert text.count("<email>") == 3


def test_the_sheet_of_the_return_starts(tmp_path: Path):
    (tmp_path / "flows").mkdir()
    sheet = EVALS / "flows" / "return-after-break.yaml"
    (tmp_path / "flows" / sheet.name).write_bytes(sheet.read_bytes())
    add_line(tmp_path)
    teacher = StubTeacher()
    products: Any = {"new": teacher}
    argv = ["run", "--product", "new", "return-after-break"]
    main(argv, evals=tmp_path, products=products, flow_judge=StubJudge(), learner=StubLearner())
    assert len(teacher.limits) == 4
    told = teacher.sent.index(("told", "How did your demo go?"))
    assert teacher.sent[told - 1 : told + 2] == [
        OPENER_INPUT,
        ("told", "How did your demo go?"),
        "It was ok, but nobody asked",
    ]
    assert teacher.sent[-4:] == ["locked", "Hi, I'm back.", "I has a cat.", "unlocked"]


def test_run_starts_a_flow_by_name_and_report_shows_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "flows").mkdir()
    sheet = EVALS / "flows" / "first-day-with-nothing.yaml"
    (tmp_path / "flows" / sheet.name).write_bytes(sheet.read_bytes())
    add_line(tmp_path)
    teacher, judge = StubTeacher(), StubJudge()
    products: Any = {"new": teacher}
    argv = ["run", "--product", "new", "first-day-with-nothing"]
    main(argv, evals=tmp_path, products=products, flow_judge=judge, learner=StubLearner())
    assert len(teacher.sent) == 10
    assert main(["report"], evals=tmp_path, products=products) == 0
    state = Ledger(tmp_path / "ledger.jsonl").lines()[-1].result
    assert f"first-day-with-nothing new {state}" in capsys.readouterr().out.splitlines()


def test_each_sheet_of_the_repo_has_a_result_hash():
    assert all(len(result_hash(flow.hash)) == 64 for flow in load_flows())


def test_judge_hash_is_unchanged():
    line = Ledger(EVALS / "ledger.jsonl").newest("judge", "labelled-replies", "judge")
    assert line is not None and judge_hash() == line.text_hash
