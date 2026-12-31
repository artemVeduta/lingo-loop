"""The stored results of the old product, which are the baseline for a new teacher."""

from evals.case_file import load_cases
from evals.ledger import Ledger
from evals.settings import EVALS, LIMIT_USD


def test_ledger_has_the_old_product_for_each_case() -> None:
    ledger = Ledger(EVALS / "ledger.jsonl")
    old = [line for line in ledger.lines() if line.product == "old"]
    for loaded in load_cases():
        name = loaded.case.name
        lines = [line for line in old if line.kind == "case" and line.name == name]
        assert lines, name
        assert {line.text_hash for line in old} == {lines[-1].text_hash}, name
        assert lines[-1].result in ("green", "red"), name
        if name != "import-first-pattern":
            assert any(line.runs == 1 and line.usd > 0 for line in lines), name
    assert ledger.spent() <= LIMIT_USD
