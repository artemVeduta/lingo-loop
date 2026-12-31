"""The stored results of the old product, which are the baseline for a new teacher."""

import subprocess

import pytest

from evals.case_file import load_cases
from evals.judge import result_hash
from evals.ledger import Ledger, is_stale
from evals.products.old import OldProduct
from evals.settings import EVALS, LIMIT_USD


def _need_full_history() -> None:
    """Stop with plain words in a clone that does not have the commit of the old product."""
    args = ["git", "-C", str(EVALS), "rev-parse", "--is-shallow-repository"]
    if subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip() == "true":
        pytest.fail(
            "This test needs the full history of git, because the old product is in an old commit. "
            "Run `git fetch --unshallow`, then try again.",
            pytrace=False,
        )


def test_ledger_has_the_old_product_for_each_case() -> None:
    _need_full_history()
    ledger = Ledger(EVALS / "ledger.jsonl")
    old = [line for line in ledger.lines() if line.product == "old"]
    text_hash = OldProduct().text_hash()
    for loaded in load_cases():
        name = loaded.case.name
        lines = [line for line in old if line.kind == "case" and line.name == name]
        assert lines, name
        assert not is_stale(lines[-1], text_hash=text_hash, case_hash=result_hash(loaded.hash)), (
            name
        )
        assert lines[-1].result in ("green", "red"), name
        if name != "import-first-pattern":
            assert any(line.runs == 1 and line.usd > 0 for line in lines), name
    assert ledger.spent() <= LIMIT_USD
