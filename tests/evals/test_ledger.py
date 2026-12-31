import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from evals import EvalError
from evals.ledger import Ledger, LedgerLine, estimate, is_stale


def line(**changes: object) -> LedgerLine:
    fields: dict[str, object] = {
        "date": datetime(2026, 12, 31, 12, 0, tzinfo=UTC),
        "kind": "case",
        "name": "past-simple",
        "product": "old",
        "text_hash": "t1",
        "case_hash": "c1",
        "models": ["claude-sonnet-5-6"],
        "host_version": "2.0.0",
        "runs": 1,
        "result": "red",
        "usd": 0.13,
    }
    return LedgerLine.model_validate(fields | changes)


def ledger_of(tmp_path: Path, *lines: LedgerLine) -> Ledger:
    ledger = Ledger(tmp_path / "l.jsonl", 25.0)
    for item in lines:
        ledger.append(item)
    return ledger


def stored(tmp_path: Path, item: LedgerLine) -> dict[str, object]:
    ledger_of(tmp_path, item)
    (text,) = (tmp_path / "l.jsonl").read_text(encoding="utf-8").splitlines()
    return json.loads(text)


def test_empty_ledger_leaves_the_full_limit(tmp_path: Path) -> None:
    assert ledger_of(tmp_path).lines() == []
    assert ledger_of(tmp_path).left() == 25.0


def test_stopped_run_counts_its_cost(tmp_path: Path) -> None:
    ledger = ledger_of(tmp_path, line(result="stopped", usd=0.40))
    assert ledger.spent() == pytest.approx(0.40)
    assert ledger.left() == pytest.approx(24.60)


def test_line_keeps_each_field(tmp_path: Path) -> None:
    data = stored(tmp_path, line())
    assert list(data) == sorted(data)
    assert data["date"] == "2026-12-31T12:00:00Z"
    assert data["text_hash"] == "t1"
    assert data["case_hash"] == "c1"
    assert data["models"] == ["claude-sonnet-5-6"]
    assert data["host_version"] == "2.0.0"
    assert data["runs"] == 1
    assert data["result"] == "red"
    assert data["usd"] == 0.13


def test_append_keeps_the_earlier_lines(tmp_path: Path) -> None:
    ledger = ledger_of(tmp_path, line(), line(name="other"))
    assert ledger.lines() == [line(), line(name="other")]


@pytest.mark.parametrize(
    "changes", [{"usd": -1.0}, {"usd": float("nan")}, {"date": datetime(2026, 12, 31)}]
)
def test_line_refuses_a_bad_value(changes: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        line(**changes)


def test_other_case_hash_is_stale() -> None:
    assert is_stale(line(case_hash="a"), text_hash=line().text_hash, case_hash="b")
    assert is_stale(line(), text_hash="other", case_hash=line().case_hash)
    assert not is_stale(line(), text_hash="t1", case_hash="c1")


def test_newest_is_the_last_line_of_that_kind_name_and_product(tmp_path: Path) -> None:
    ledger = ledger_of(tmp_path, line(usd=0.1), line(usd=0.2), line(product="new"))
    assert ledger.newest("case", "past-simple", "old") == line(usd=0.2)
    assert ledger.newest("flow", "past-simple", "old") is None


def test_guard_is_on_the_line(tmp_path: Path) -> None:
    assert stored(tmp_path, line(result="green", guard=True))["guard"] is True


def test_broken_line_names_its_number(tmp_path: Path) -> None:
    ledger = ledger_of(tmp_path, line())
    with (tmp_path / "l.jsonl").open("a", encoding="utf-8") as file:
        file.write('{"date":')
    with pytest.raises(EvalError, match="line 2"):
        ledger.left()


def test_reserve_is_twice_the_highest_cost_when_that_is_more(tmp_path: Path) -> None:
    assert ledger_of(tmp_path).reserve("case", "old") == 0.60
    assert ledger_of(tmp_path, line(usd=0.10)).reserve("case", "old") == 0.60
    ledger = ledger_of(tmp_path, line(usd=0.50))
    assert ledger.reserve("case", "old") == 1.00
    assert ledger.reserve("case", "new") == 0.30
    assert ledger.reserve("flow", "new") == 2.00
    assert ledger.reserve("judge", "old") == 1.00


def test_reserve_does_not_read_an_assumed_cost(tmp_path: Path) -> None:
    ledger = ledger_of(tmp_path, line(usd=0.40), line(result="stopped", usd=5.0))
    assert ledger.reserve("case", "old") == 0.80


def test_estimate_uses_real_prices_when_there_are_some() -> None:
    assert sum(row.usd for row in estimate([])) == pytest.approx(17.36)
    lines = [line(usd=0.20), line(usd=0.60, runs=2), line(usd=9.0, runs=0)]
    rows = {row.part: row for row in estimate(lines)}
    baseline = rows["red baseline"]
    assert (baseline.runs, baseline.price_usd, baseline.usd) == (
        12,
        pytest.approx(0.25),
        pytest.approx(3.00),
    )
    assert rows["work on the text"].price_usd == 0.05


def test_estimate_does_not_read_an_assumed_cost() -> None:
    stopped = [line(kind="flow", result="stopped", usd=2.0), line(result="stopped", usd=0.60)]
    assert sum(row.usd for row in estimate(stopped)) == pytest.approx(17.36)
