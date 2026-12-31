"""The jobs of the evals: each paid result fits in the money limit and goes into the ledger."""

import json
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import TypeAdapter

from evals import EvalError
from evals.case_file import Case, LoadedCase, load_case
from evals.checks import failed_checks, machine_words, opener_failures, turn_failures
from evals.claude_code import ClaudeRun
from evals.flow_file import Flow, LoadedFlow, Step, Turn
from evals.judge import (
    Labelled,
    Verdict,
    ask_flow_judge,
    ask_judge,
    judge_hash,
    labelled_hash,
    load_labelled,
    result_hash,
    wrong_labels,
)
from evals.learner import write_message
from evals.ledger import DECIDED, Kind, Ledger, LedgerLine, Result, is_stale
from evals.products.contract import Chat, ChatProduct, Product, StoredFacts
from evals.products.old import OldProduct, closed_window_red
from evals.saved_reply import final_file, redact, save_flow, save_reply
from evals.settings import (
    EVALS,
    JUDGE_USD,
    LEARNER_CHARACTERS,
    LEARNER_USD,
    RESERVE_USD,
    TEACHER_MODEL,
)

FLOWS = ("mistake-returns", "return-after-break")
# The kind, the name and the product of the ledger line of `judge-check`.
JUDGE_LINE: tuple[Kind, str, str] = ("judge", "labelled-replies", "judge")
_GUARD_NOTE = "guard: the old product passes"
Judge = Callable[[Case, str], Verdict]
FlowJudge = Callable[[Flow, list[Turn | str]], Verdict]
Learner = Callable[[str, list[tuple[str, str]], str], ClaudeRun]


@dataclass(frozen=True)
class Job:
    """One result to get, with what its ledger line needs when its start breaks."""

    kind: Kind
    name: str
    product: str
    start: Callable[[float], LedgerLine]
    text_hash: str = ""
    case_hash: str = ""
    free: bool = False
    # The start of each note of this job.
    label: str = ""


@dataclass(frozen=True)
class RunReport:
    lines: list[LedgerLine]
    not_proved: list[str]


def _noted(label: str, note: str) -> str:
    return ": ".join(part for part in (label, note) if part)


def _line(
    kind: Kind,
    name: str,
    product: str,
    *,
    text_hash: str,
    case_hash: str,
    result: Result,
    usd: float,
    runs: int,
    note: str,
    models: list[str] | None = None,
    host_version: str = "",
    guard: bool = False,
) -> LedgerLine:
    return LedgerLine(
        date=datetime.now(UTC),
        kind=kind,
        name=name,
        product=product,
        text_hash=text_hash,
        case_hash=case_hash,
        models=list(dict.fromkeys(models or [])),
        host_version=host_version,
        runs=runs,
        result=result,
        usd=usd,
        guard=guard,
        note=note,
    )


def _raw_file(evals: Path, name: str) -> Path:
    """Give a new path in the folder for raw output, which git ignores."""
    runs = evals / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    return runs / f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}-{name}.jsonl"


def _keep_verdict(path: Path, label: Labelled, verdict: Verdict) -> None:
    """Add one line with the label and the answers of the judge."""
    kept = {"label": label.model_dump(), "verdict": TypeAdapter(Verdict).dump_python(verdict)}
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(kept, ensure_ascii=False) + "\n")


def run_jobs(jobs: list[Job], ledger: Ledger) -> RunReport:
    """Start each job whose reserve fits, and no more paid jobs after a stopped run."""
    report = RunReport([], [])
    stopped: str | None = None
    for job in jobs:
        if stopped and not job.free:
            report.not_proved.append(
                f"{job.name}: not started, because the run of {stopped} stopped"
            )
            continue
        reserve = 0.0 if job.free else ledger.reserve(job.kind, job.product)
        if not job.free and reserve > ledger.left():
            report.not_proved.append(
                f"{job.name}: needs {reserve:.2f} USD, {ledger.left():.2f} USD left"
            )
            continue
        try:
            line = job.start(reserve)
        except EvalError:
            raise
        except BaseException as error:
            # The run can be paid, so the ledger counts all the money that it could spend.
            ledger.append(
                _line(
                    job.kind,
                    job.name,
                    job.product,
                    text_hash=job.text_hash,
                    case_hash=job.case_hash,
                    result="stopped",
                    usd=reserve,
                    runs=0 if job.free else 1,
                    note=_noted(job.label, type(error).__name__),
                )
            )
            raise
        ledger.append(line)
        report.lines.append(line)
        if line.result == "stopped":
            stopped = job.name
    return report


def case_job(
    loaded: LoadedCase,
    product: Product,
    *,
    judge: Judge = ask_judge,
    evals: Path = EVALS,
    final_run: int | None = None,
) -> Job:
    """Make the job of one case: one run of the teacher, the free checks, then the judge."""
    case, unseen = loaded.case, loaded.unseen
    label = "" if final_run is None else f"final check, run {final_run}"
    file = None if final_run is None else final_file(case.name, final_run)
    text_hash, case_hash = product.text_hash(), result_hash(loaded.hash)
    red = product.free_red(case)

    def line(
        result: Result,
        usd: float,
        note: str,
        *,
        runs: int = 1,
        models: list[str] | None = None,
        host_version: str = "",
        guard: bool = False,
    ) -> LedgerLine:
        return _line(
            "case",
            case.name,
            product.name,
            text_hash=text_hash,
            case_hash=case_hash,
            result=result,
            usd=usd,
            runs=runs,
            note=_noted(label, note),
            models=models,
            host_version=host_version,
            guard=guard,
        )

    def start(reserve: float) -> LedgerLine:
        if red:
            return line("red", 0.0, red, runs=0)
        paid = False
        try:
            with TemporaryDirectory() as name:
                folder = Path(name)
                product.prepare(folder, case.history)
                before = product.read_facts(folder)
                run = product.send(folder, case.message, reserve - JUDGE_USD)
                paid = True
                _raw_file(loaded.home(evals), case.name).write_text(run.raw, encoding="utf-8")
                after = product.read_facts(folder)

                usd = reserve if run.usd is None else run.usd
                models = run.models
                failed: list[str] = []
                verdict: Verdict | None = None
                guard = False
                # `public` is the note of an unseen case, so it holds no text.
                result: Result
                if run.stopped or run.usd is None:
                    result, public = "stopped", "the run stopped"
                    note = run.stopped or "no reported cost"
                elif TEACHER_MODEL not in run.models:
                    result, public = "invalid", "wrong model"
                    note = f"the teacher model is not in: {', '.join(run.models)}"
                elif run.denied:
                    result, public = "invalid", "denied call"
                    note = f"denied: {', '.join(run.denied)}"
                elif failed := failed_checks(
                    case.checks,
                    text=run.text,
                    tool_calls=run.tool_calls,
                    before=before,
                    after=after,
                ):
                    result, public = "red", f"{len(failed)} failed checks"
                    note = "; ".join(failed)
                else:
                    verdict = judge(case, run.text)
                    usd += JUDGE_USD if verdict.usd is None else verdict.usd
                    models = run.models + verdict.models
                    if verdict.problem is not None:
                        result, public, note = "invalid", "judge problem", verdict.problem
                    elif verdict.green:
                        result, guard = "green", product.name == "old"
                        public = note = _GUARD_NOTE if guard else ""
                    else:
                        numbers = ", ".join(str(a.number) for a in verdict.answers if not a.passed)
                        result, public = "red", f"failed questions: {numbers}"
                        note = public

                if result in DECIDED:
                    save_reply(
                        loaded,
                        product.name,
                        run,
                        failed,
                        verdict.answers if verdict else [],
                        folder=folder,
                        text_hash=text_hash,
                        case_hash=case_hash,
                        evals=evals,
                        file=file,
                    )
                return line(
                    result,
                    usd,
                    public if unseen else redact(note, folder),
                    models=models,
                    host_version=run.host_version,
                    guard=guard,
                )
        except Exception as error:
            # An `EvalError` says that no money is spent, which is not true after the run.
            free = isinstance(error, EvalError) and not paid
            if unseen:
                kind = EvalError if free else RuntimeError
                raise kind(f"{case.name}: {type(error).__name__}") from None
            if isinstance(error, EvalError) and paid:
                raise RuntimeError(str(error)) from error
            raise

    return Job("case", case.name, product.name, start, text_hash, case_hash, bool(red), label)


class _Broken(Exception):
    """A run of a flow that does not count, or that did not end."""

    def __init__(self, result: Result, note: str) -> None:
        super().__init__(note)
        self.result: Result = result
        self.note = note


@dataclass
class _Play:
    """The run of one flow, which keeps its cost and its turns also when it breaks."""

    flow: Flow
    product: ChatProduct
    learner: Learner
    folder: Path
    raw: Path
    reserve: float
    usd: float = 0.0
    teacher_usd: float = 0.0
    # A text between the turns names an event.
    turns: list[Turn | str] = field(default_factory=list[Turn | str])
    failed: list[str] = field(default_factory=list[str])
    models: list[str] = field(default_factory=list[str])
    host_version: str = ""
    # The number of the newest turn.
    number: int = 0

    def _count(self, run: ClaudeRun, most: float) -> None:
        """Add the cost of one call, and keep its raw output."""
        self.usd += most if run.usd is None else run.usd
        self.models += run.models
        with self.raw.open("a", encoding="utf-8") as file:
            file.write(run.raw)

    def _teacher(self, run: ClaudeRun) -> None:
        """Count one run of the teacher, and break the flow when it does not count."""
        # With no reported cost, the flow counts the most that it could spend.
        self._count(run, self.reserve - self.usd)
        self.teacher_usd += run.usd or 0.0
        self.host_version = run.host_version or self.host_version
        if run.stopped or run.usd is None:
            raise _Broken("stopped", run.stopped or "no reported cost")
        if run.denied:
            raise _Broken("invalid", f"denied: {', '.join(run.denied)}")

    def _write(self, task: str) -> str:
        chat = [
            line
            for turn in self.turns
            if isinstance(turn, Turn)
            for line in (("learner", turn.message), ("teacher", turn.run.text))
            if line[1]
        ]
        run = self.learner(self.flow.learner, chat, task)
        self._count(run, LEARNER_USD)
        if run.stopped or run.usd is None:
            raise _Broken("stopped", f"learner: {run.stopped or 'no reported cost'}")
        if not run.text or len(run.text) > LEARNER_CHARACTERS:
            raise _Broken("invalid", f"the learner wrote {len(run.text)} characters")
        return run.text

    def _check(self, step: Step, run: ClaudeRun, before: StoredFacts) -> None:
        after = self.product.read_facts(self.folder)
        checks = step.checks
        if step.clean:
            checks = checks.model_copy(update={"no_new_mistake": True})
        failed = failed_checks(
            checks, text=run.text, tool_calls=run.tool_calls, before=before, after=after
        )
        mistakes = self.flow.history.mistakes
        keys = {mistake.pattern_or_tag for mistake in after.mistakes}
        keys |= {key for mistake in mistakes for key in (mistake.tag, mistake.pattern)}
        if words := machine_words(run.text, keys):
            failed.append(f"the reply shows machine words: {', '.join(words)}")
        self.failed.extend(f"turn {self.number}: {sentence}" for sentence in failed)

    def _turn(self, chat: Chat, step: Step, text: str, message: str) -> ClaudeRun:
        """Send the text, and check the reply to the message of the learner, if there is one."""
        before = self.product.read_facts(self.folder)
        run = chat.send(text)
        self.turns.append(Turn(message, run))
        self._teacher(run)
        if TEACHER_MODEL not in run.models:
            raise _Broken("invalid", f"the teacher model is not in: {', '.join(run.models)}")
        self._check(step, run, before)
        return run

    def _opener(self, chat: Chat, step: Step) -> None:
        """Start an opener run, which has its own rules and is no first reply of the chat."""
        self.number += 1
        run = self._turn(chat, step, self.product.opener_input(), "")
        failed = opener_failures(run.text)
        self.failed.extend(f"turn {self.number}: {sentence}" for sentence in failed)
        self.failed.extend(turn_failures([run], [None], first=self.number))

    def _chat(self, chat: Chat, steps: list[Step]) -> None:
        runs: list[ClaudeRun] = []
        tools: list[str | None] = []
        with ExitStack() as held:
            for step in steps:
                if step.told:
                    self.product.tell_opener(self.folder, step.told)
                    self.turns.append(f'the teacher wrote first in another chat: "{step.told}"')
                    continue
                if step.event:
                    self.turns.append(step.event)
                match step.event:
                    case "opener":
                        self._opener(chat, step)
                    case "locked_memory":
                        held.enter_context(self.product.locked(self.folder))
                    case "compact":
                        self._teacher(chat.compact())
                    case _:
                        self.number += 1
                        message = step.say or self._write(step.write or "")
                        runs.append(self._turn(chat, step, message, message))
                        tools.append(step.tool)
        # An opener run is the first turn of its chat, so the messages have the last numbers.
        self.failed.extend(turn_failures(runs, tools, first=self.number - len(runs) + 1))

    def play(self) -> None:
        """Run each chat, with the money that the judge and the learner leave for the teacher."""
        writes = sum(step.write is not None for step in self.flow.steps)
        teacher_limit = self.reserve - JUDGE_USD - writes * LEARNER_USD
        self.product.prepare(self.folder, self.flow.history)
        for steps in self.flow.chats():
            with self.product.chat(self.folder, teacher_limit - self.teacher_usd) as chat:
                self._chat(chat, steps)


def flow_job(
    loaded: LoadedFlow,
    product: ChatProduct,
    *,
    judge: FlowJudge = ask_flow_judge,
    learner: Learner = write_message,
    evals: Path = EVALS,
    final: bool = False,
) -> Job:
    """Make the job of one flow: each turn with its free checks, then one call of the judge."""
    flow = loaded.flow
    label = "final check" if final else ""
    file = final_file(flow.name) if final else None
    text_hash, case_hash = product.text_hash(), result_hash(loaded.hash)

    def start(reserve: float) -> LedgerLine:
        with TemporaryDirectory() as name:
            folder = Path(name)
            raw = _raw_file(evals, flow.name)
            play = _Play(flow, product, learner, folder, raw, reserve)
            verdict: Verdict | None = None
            result: Result
            try:
                play.play()
                if play.failed:
                    result, note = "red", "; ".join(play.failed)
                else:
                    verdict = judge(flow, play.turns)
                    play.usd += JUDGE_USD if verdict.usd is None else verdict.usd
                    play.models += verdict.models
                    if verdict.problem is not None:
                        result, note = "invalid", verdict.problem
                    elif verdict.green:
                        result, note = "green", ""
                    else:
                        numbers = ", ".join(str(a.number) for a in verdict.answers if not a.passed)
                        result, note = "red", f"failed questions: {numbers}"
            except _Broken as broken:
                result, note = broken.result, f"turn {play.number}: {broken.note}"
            except EvalError as error:
                # An `EvalError` says that no money is spent, which is not true after a call.
                if play.usd:
                    raise RuntimeError(str(error)) from error
                raise

            if result in DECIDED:
                save_flow(
                    flow.name,
                    product.name,
                    play.turns,
                    play.failed,
                    verdict.answers if verdict else [],
                    folder=folder,
                    text_hash=text_hash,
                    case_hash=case_hash,
                    evals=evals,
                    file=file,
                )
            return _line(
                "flow",
                flow.name,
                product.name,
                text_hash=text_hash,
                case_hash=case_hash,
                result=result,
                usd=play.usd,
                runs=1,
                note=_noted(label, redact(note, folder)),
                models=play.models,
                host_version=play.host_version,
            )

    return Job("flow", flow.name, product.name, start, text_hash, case_hash, label=label)


def closed_window_jobs(product: OldProduct) -> list[Job]:
    """Give the two flows that the old product fails at no cost after a closed window."""
    text_hash = product.text_hash()

    def job(name: str) -> Job:
        def start(reserve: float) -> LedgerLine:
            with TemporaryDirectory() as folder:
                red = closed_window_red(product, Path(folder))
            return _line(
                "flow",
                name,
                product.name,
                text_hash=text_hash,
                case_hash="",
                result="red" if red else "green",
                usd=0.0,
                runs=0,
                note=red or _GUARD_NOTE,
                guard=red is None,
            )

        return Job("flow", name, product.name, start, text_hash, free=True)

    return [job(name) for name in FLOWS]


def judge_check(ledger: Ledger, *, judge: Judge = ask_judge, evals: Path = EVALS) -> LedgerLine:
    """Let the judge decide each labelled reply, and record if it agrees with the labels."""
    labelled = load_labelled(evals)
    text_hash, case_hash = judge_hash(), labelled_hash(evals)
    cases = {
        label.case: load_case(evals / "cases" / f"{label.case}.yaml").case for label in labelled
    }
    reserve = RESERVE_USD["judge"]
    if labelled and reserve > ledger.left():
        raise EvalError(f"judge-check: needs {reserve:.2f} USD, {ledger.left():.2f} USD left")
    raw_file = _raw_file(evals, "judge-check")
    verdicts: list[Verdict] = []
    spent = 0.0

    def line(result: Result, usd: float, runs: int, note: str) -> LedgerLine:
        kind, name, product = JUDGE_LINE
        return _line(
            kind,
            name,
            product,
            text_hash=text_hash,
            case_hash=case_hash,
            result=result,
            usd=usd,
            runs=runs,
            note=note,
            models=[model for verdict in verdicts for model in verdict.models],
            host_version=next((v.host_version for v in verdicts if v.host_version), ""),
        )

    try:
        for label in labelled:
            if spent + JUDGE_USD > reserve:
                break
            verdict = judge(cases[label.case], label.reply)
            verdicts.append(verdict)
            spent += JUDGE_USD if verdict.usd is None else verdict.usd
            _keep_verdict(raw_file, label, verdict)
    except BaseException as error:
        # An `EvalError` comes before the run, but each other break can come after the payment.
        unsure = 0 if isinstance(error, EvalError) else 1
        if usd := spent + unsure * JUDGE_USD:
            ledger.append(line("stopped", usd, len(verdicts) + unsure, type(error).__name__))
        raise

    decided = labelled[: len(verdicts)]
    wrong = wrong_labels(decided, verdicts)
    notes = [f"wrong: {', '.join(wrong)}"] if wrong else []
    result: Result
    if len(decided) < len(labelled):
        result = "stopped"
        notes.insert(0, f"{len(decided)} of {len(labelled)} labels")
    else:
        near_misses = sum(not label.good for label in labelled)
        enough = len(labelled) >= 20 and near_misses >= 10
        result = "green" if enough and not wrong else "red"
    done = line(result, spent, len(verdicts), "; ".join(notes))
    ledger.append(done)
    return done


def judge_is_trusted(ledger: Ledger, evals: Path = EVALS) -> bool:
    """Say if the newest check of the judge is green for this judge and these labels."""
    line = ledger.newest(*JUDGE_LINE)
    if line is None or line.result != "green":
        return False
    return not is_stale(line, text_hash=judge_hash(), case_hash=labelled_hash(evals))
