"""The commands of the evals: `run`, `judge-check` and `report`."""

import argparse
import signal
import sys
from pathlib import Path
from types import FrameType

from evals import EvalError
from evals.case_file import LoadedCase, load_cases
from evals.harness import (
    FLOWS,
    Job,
    Judge,
    case_job,
    closed_window_jobs,
    judge_check,
    judge_is_trusted,
    run_jobs,
)
from evals.judge import ask_judge, result_hash
from evals.ledger import DECIDED, Kind, Ledger, LedgerLine, estimate, is_stale
from evals.products.old import OldProduct
from evals.settings import EVALS, LIMIT_USD

_STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run cases of one product (paid)")
    run.add_argument("--product", choices=["old"], required=True)
    run.add_argument("names", nargs="*", metavar="NAME")
    run.add_argument("--baseline", action="store_true", help="run each result that is not current")
    commands.add_parser("judge-check", help="check the judge with the labelled replies (paid)")
    commands.add_parser("report", help="show the results and the money (free)")
    args = parser.parse_args(argv)
    if args.command == "run" and bool(args.names) == args.baseline:
        run.error("give the names of cases, or --baseline")
    return args


def _text(line: LedgerLine, unseen: set[str]) -> str:
    if line.name in unseen:
        return f"{line.name} {line.result}"
    text = f"{line.name} {line.product} {line.result} {line.usd:.2f} USD"
    return f"{text}: {line.note}" if line.note else text


def _spent(ledger: Ledger) -> str:
    return f"spent {ledger.spent():.2f} of {LIMIT_USD:.2f} USD"


def _is_current(ledger: Ledger, job: Job) -> bool:
    line = ledger.newest(job.kind, job.name, job.product)
    return (
        line is not None
        and line.result in DECIDED
        and not is_stale(line, text_hash=job.text_hash, case_hash=job.case_hash)
    )


def _jobs(
    args: argparse.Namespace,
    ledger: Ledger,
    cases: list[LoadedCase],
    product: OldProduct,
    judge: Judge,
    evals: Path,
) -> list[Job]:
    def job(loaded: LoadedCase) -> Job:
        return case_job(loaded, product, judge=judge, evals=evals)

    if args.baseline:
        jobs = [*map(job, cases), *closed_window_jobs(product)]
        return [each for each in jobs if not _is_current(ledger, each)]
    by_name = {loaded.case.name: loaded for loaded in cases}
    for name in args.names:
        if name not in by_name:
            raise EvalError(f"there is no case {name!r}")
        if by_name[name].unseen:
            raise EvalError(f"{name} is an unseen case: run it with `--baseline`")
    return [job(by_name[name]) for name in args.names]


def _run(
    args: argparse.Namespace, ledger: Ledger, product: OldProduct, judge: Judge, evals: Path
) -> int:
    cases = load_cases(evals)
    if not judge_is_trusted(ledger, evals):
        raise EvalError("the judge is not trusted: run `judge-check` first")
    unseen = {loaded.case.name for loaded in cases if loaded.unseen}
    report = run_jobs(_jobs(args, ledger, cases, product, judge, evals), ledger)
    for line in report.lines:
        print(_text(line, unseen))
    for entry in report.not_proved:
        name = entry.partition(":")[0]
        print(f"not proved: {name if name in unseen else entry}")
    print(_spent(ledger))
    bad = any(line.result in ("invalid", "stopped") for line in report.lines)
    return 1 if bad or report.not_proved else 0


def _judge_check(ledger: Ledger, judge: Judge, evals: Path) -> int:
    line = judge_check(ledger, judge=judge, evals=evals)
    print(_text(line, set()))
    print(_spent(ledger))
    return 0 if line.result == "green" else 1


def _state(line: LedgerLine | None, text_hash: str, case_hash: str) -> str:
    if line is None:
        return "not run"
    if is_stale(line, text_hash=text_hash, case_hash=case_hash):
        return "stale"
    return "guard" if line.guard else line.result


def _report(ledger: Ledger, product: OldProduct, evals: Path) -> int:
    text_hash = product.text_hash()
    rows: list[tuple[Kind, str, str]] = [
        *(("case", loaded.case.name, result_hash(loaded.hash)) for loaded in load_cases(evals)),
        *(("flow", name, "") for name in FLOWS),
    ]
    for kind, name, case_hash in rows:
        state = _state(ledger.newest(kind, name, product.name), text_hash, case_hash)
        print(f"{name} {product.name} {state}")
    print(f"judge: {'trusted' if judge_is_trusted(ledger, evals) else 'not trusted'}")
    print(_spent(ledger))
    print(f"left {ledger.left():.2f} USD")
    print("estimate:")
    parts = estimate(ledger.lines())
    for part in parts:
        print(f"  {part.part}: {part.runs} runs x {part.price_usd:.3f} USD = {part.usd:.2f} USD")
    total = sum(part.usd for part in parts)
    print(f"  total {total:.2f} USD")
    if total > LIMIT_USD:
        print(f"the total is above {LIMIT_USD:.0f} USD: the owner decides")
    return 0


def _stop(number: int, _frame: FrameType | None) -> None:
    """End the command as an interrupt does, so that a paid run is killed and has its line."""
    for each in _STOP_SIGNALS:
        # A second signal must not break the write of the line.
        signal.signal(each, signal.SIG_IGN)
    raise SystemExit(128 + number)


def _catch_stop_signals() -> None:
    for each in _STOP_SIGNALS:
        # A signal that the caller ignores, for example with `nohup`, stays ignored.
        if signal.getsignal(each) != signal.SIG_IGN:
            signal.signal(each, _stop)


def main(
    argv: list[str] | None = None,
    *,
    evals: Path = EVALS,
    product: OldProduct | None = None,
    judge: Judge = ask_judge,
) -> int:
    """Run one command, and give its exit code."""
    args = _parse(argv)
    _catch_stop_signals()
    product = product or OldProduct()
    ledger = Ledger(evals / "ledger.jsonl")
    try:
        if args.command == "run":
            return _run(args, ledger, product, judge, evals)
        if args.command == "judge-check":
            return _judge_check(ledger, judge, evals)
        return _report(ledger, product, evals)
    except EvalError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
