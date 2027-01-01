"""The commands of the evals: `run`, `final`, `pairs`, `judge-check` and `report`."""

import argparse
import signal
import sys
from collections.abc import Mapping
from pathlib import Path
from types import FrameType
from typing import cast

from evals import EvalError
from evals.case_file import LoadedCase, load_cases
from evals.final_check import case_result, final_jobs, flow_result
from evals.flow_file import LoadedFlow, load_flows
from evals.harness import (
    FLOWS,
    FlowJudge,
    Job,
    Judge,
    Learner,
    RunReport,
    case_job,
    closed_window_jobs,
    flow_job,
    judge_check,
    judge_is_trusted,
    run_jobs,
)
from evals.judge import ask_flow_judge, ask_judge, result_hash
from evals.learner import write_message
from evals.ledger import DECIDED, Kind, Ledger, LedgerLine, estimate, is_stale
from evals.pairs import write_pairs
from evals.products.contract import ChatProduct, Product
from evals.products.new import NewProduct
from evals.products.old import OldProduct
from evals.settings import EVALS, LIMIT_USD

_STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run cases and flows of one product (paid)")
    run.add_argument("--product", choices=["old", "new"], required=True)
    run.add_argument("names", nargs="*", metavar="NAME")
    run.add_argument(
        "--baseline",
        action="store_true",
        help="run each result of the old product that is not current",
    )
    final = commands.add_parser("final", help="run the final check of the new teacher (paid)")
    final.add_argument("names", nargs="*", metavar="NAME")
    pairs = commands.add_parser("pairs", help="write unlabelled pairs of replies (free)")
    pairs.add_argument("folder", type=Path, metavar="FOLDER")
    commands.add_parser("judge-check", help="check the judge with the labelled replies (paid)")
    commands.add_parser("report", help="show the results and the money (free)")
    args = parser.parse_args(argv)
    if args.command == "run" and bool(args.names) == args.baseline:
        run.error("give the names of cases or flows, or --baseline")
    if args.command == "run" and args.baseline and args.product != "old":
        # The baseline starts the unseen cases, which the new teacher gets only in the final check.
        run.error("--baseline is for the old product only")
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
    product: Product,
    judge: Judge,
    flow_judge: FlowJudge,
    learner: Learner,
    evals: Path,
) -> list[Job]:
    def job(loaded: LoadedCase) -> Job:
        return case_job(loaded, product, judge=judge, evals=evals)

    if args.baseline:
        jobs = [*map(job, cases), *closed_window_jobs(cast(OldProduct, product))]
        return [each for each in jobs if not _is_current(ledger, each)]
    by_name = {loaded.case.name: loaded for loaded in cases}
    # Only the new teacher has a chat of many turns.
    flows = (
        {loaded.flow.name: loaded for loaded in load_flows(evals)} if product.name == "new" else {}
    )

    def named(name: str) -> Job:
        if name in flows:
            chat_product = cast(ChatProduct, product)
            return flow_job(
                flows[name], chat_product, judge=flow_judge, learner=learner, evals=evals
            )
        if name not in by_name:
            raise EvalError(f"there is no case or flow {name!r}")
        if by_name[name].unseen:
            raise EvalError(
                f"{name} is an unseen case: only `run --product old --baseline` and `final` run it"
            )
        return job(by_name[name])

    return [named(name) for name in args.names]


def _require_trust(ledger: Ledger, evals: Path) -> None:
    if not judge_is_trusted(ledger, evals):
        raise EvalError("the judge is not trusted: run `judge-check` first")


def _unseen(cases: list[LoadedCase]) -> set[str]:
    return {loaded.case.name for loaded in cases if loaded.unseen}


def _start(jobs: list[Job], ledger: Ledger, unseen: set[str]) -> RunReport:
    """Run the jobs, and print each line and each result that the run did not get."""
    report = run_jobs(jobs, ledger)
    for line in report.lines:
        print(_text(line, unseen))
    for entry in report.not_proved:
        name = entry.partition(":")[0]
        print(f"not proved: {name if name in unseen else entry}")
    return report


def _run(
    args: argparse.Namespace,
    ledger: Ledger,
    product: Product,
    judge: Judge,
    flow_judge: FlowJudge,
    learner: Learner,
    evals: Path,
) -> int:
    cases = load_cases(evals)
    _require_trust(ledger, evals)
    jobs = _jobs(args, ledger, cases, product, judge, flow_judge, learner, evals)
    report = _start(jobs, ledger, _unseen(cases))
    print(_spent(ledger))
    bad = any(line.result in ("invalid", "stopped") for line in report.lines)
    return 1 if bad or report.not_proved else 0


def _print_final(
    cases: list[LoadedCase], flows: list[LoadedFlow], text_hash: str, evals: Path
) -> bool:
    """Print the result of the final check for each name, and say if each one is green."""
    unseen = _unseen(cases)
    results = [flow_result(loaded, text_hash, evals) for loaded in flows]
    results += [case_result(loaded, text_hash, evals) for loaded in cases]
    for result in results:
        text = f"final check: {result.name} {result.result}"
        print(f"{text}: {result.note}" if result.note and result.name not in unseen else text)
    return all(result.result == "green" for result in results)


def _final(
    names: list[str],
    ledger: Ledger,
    product: ChatProduct,
    judge: Judge,
    flow_judge: FlowJudge,
    learner: Learner,
    evals: Path,
) -> int:
    cases, flows = load_cases(evals), load_flows(evals)
    if names:
        known = {c.case.name for c in cases} | {f.flow.name for f in flows}
        for name in names:
            if name not in known:
                raise EvalError(f"there is no case or flow {name!r}")
        # A name that is given two times must not be paid two times.
        cases = [loaded for loaded in cases if loaded.case.name in names]
        flows = [loaded for loaded in flows if loaded.flow.name in names]
    _require_trust(ledger, evals)
    jobs = final_jobs(
        cases, flows, product, judge=judge, flow_judge=flow_judge, learner=learner, evals=evals
    )
    _start(jobs, ledger, _unseen(cases))
    green = _print_final(cases, flows, product.text_hash(), evals)
    print(_spent(ledger))
    return 0 if green else 1


def _pairs(folder: Path, product: Product, evals: Path) -> int:
    for path in write_pairs(load_cases(evals), product.text_hash(), folder, evals=evals):
        print(path)
    return 0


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


def _report(ledger: Ledger, products: Mapping[str, Product], evals: Path) -> int:
    cases: list[tuple[Kind, str, str]] = [
        ("case", loaded.case.name, result_hash(loaded.hash)) for loaded in load_cases(evals)
    ]
    for product in products.values():
        text_hash = product.text_hash()
        # Only the old product has the flows of a closed window.
        rows: list[tuple[Kind, str, str]] = list(cases)
        if product.name == "old":
            rows.extend(("flow", name, "") for name in FLOWS)
        else:
            rows.extend(
                ("flow", loaded.flow.name, result_hash(loaded.hash)) for loaded in load_flows(evals)
            )
        for kind, name, case_hash in rows:
            state = _state(ledger.newest(kind, name, product.name), text_hash, case_hash)
            print(f"{name} {product.name} {state}")
    if new := products.get("new"):
        _print_final(load_cases(evals), load_flows(evals), new.text_hash(), evals)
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
    products: Mapping[str, Product] | None = None,
    judge: Judge = ask_judge,
    flow_judge: FlowJudge = ask_flow_judge,
    learner: Learner = write_message,
) -> int:
    """Run one command, and give its exit code."""
    args = _parse(argv)
    _catch_stop_signals()
    products = products or {"old": OldProduct(), "new": NewProduct()}
    ledger = Ledger(evals / "ledger.jsonl")
    try:
        if args.command == "run":
            product = products[args.product]
            return _run(args, ledger, product, judge, flow_judge, learner, evals)
        if args.command == "final":
            new = cast(ChatProduct, products["new"])
            return _final(args.names, ledger, new, judge, flow_judge, learner, evals)
        if args.command == "pairs":
            return _pairs(args.folder, products["new"], evals)
        if args.command == "judge-check":
            return _judge_check(ledger, judge, evals)
        return _report(ledger, products, evals)
    except EvalError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
