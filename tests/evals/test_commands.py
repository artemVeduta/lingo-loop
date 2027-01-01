import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from evals import case_file
from evals.__main__ import main
from evals.judge import judge_hash, labelled_hash
from evals.ledger import Ledger, LedgerLine
from evals.settings import EVALS, LIMIT_USD
from tests.evals.test_harness import FLOWS, StubJudge, StubProduct

SECRET = "Secret sentence."


def write_case(folder: Path, name: str, message: str = "m") -> None:
    folder.mkdir(exist_ok=True)
    text = (
        f"name: {name}\nsituation: s\nhistory: {{}}\nmessage: {message}\n"
        "checks: {}\nquestions: [q]\n"
    )
    (folder / f"{name}.yaml").write_text(text, encoding="utf-8")


def add_line(evals: Path, **changes: object) -> None:
    fields: dict[str, object] = {
        "date": datetime.now(UTC),
        "kind": "judge",
        "name": "labelled-replies",
        "product": "judge",
        "text_hash": judge_hash(),
        "case_hash": labelled_hash(evals),
        "models": [],
        "host_version": "",
        "runs": 0,
        "result": "green",
        "usd": 0.0,
    }
    Ledger(evals / "ledger.jsonl").append(LedgerLine.model_validate(fields | changes))


def write_flow(evals: Path, name: str) -> None:
    (evals / "flows").mkdir(exist_ok=True)
    text = (
        f"name: {name}\nsituation: s\nlearner: l\nhistory: {{}}\n"
        "steps:\n  - say: hi\nquestions: [q]\n"
    )
    (evals / "flows" / f"{name}.yaml").write_text(text, encoding="utf-8")


class Stubs:
    def __init__(self, evals: Path) -> None:
        self.evals = evals
        self.product = StubProduct()
        self.judge = StubJudge(True, True)

    def __call__(self, *argv: str) -> int:
        return main(list(argv), evals=self.evals, products={"old": self.product}, judge=self.judge)  # type: ignore[dict-item]


@pytest.fixture
def evals(tmp_path: Path) -> Stubs:
    return Stubs(tmp_path)


def names(evals: Path) -> list[str]:
    return [line.name for line in Ledger(evals / "ledger.jsonl").lines()]


def test_run_prints_each_line_and_the_money(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "cases", "park")
    add_line(evals.evals)
    assert evals("run", "--product", "old", "park") == 0
    assert capsys.readouterr().out.splitlines() == [
        "park old green 0.22 USD: guard: the old product passes",
        "spent 0.22 of 28.00 USD",
    ]


def test_red_result_is_exit_0_and_a_stop_is_exit_1(evals: Stubs):
    write_case(evals.evals / "cases", "park")
    add_line(evals.evals)
    evals.judge = StubJudge(False, True)
    assert evals("run", "--product", "old", "park") == 0
    evals.judge = StubJudge(problem="broken")
    assert evals("run", "--product", "old", "park") == 1


def test_run_refuses_an_untrusted_judge(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "cases", "park")
    assert evals("run", "--product", "old", "--baseline") == 1
    assert "`judge-check`" in capsys.readouterr().err
    assert evals.product.sent == [] and names(evals.evals) == []


def test_report_does_not_trust_a_judge_with_a_wrong_label(
    evals: Stubs, capsys: pytest.CaptureFixture[str]
):  # r145
    add_line(evals.evals, result="red", note="wrong: park good")
    assert evals("report") == 0
    assert "judge: not trusted" in capsys.readouterr().out.splitlines()


def test_run_refuses_the_name_of_an_unseen_case(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "unseen", "hidden")
    add_line(evals.evals)
    assert evals("run", "--product", "old", "hidden") == 1
    err = capsys.readouterr().err
    assert "`run --product old --baseline`" in err and "`final`" in err
    assert evals.product.sent == []


def test_an_unseen_case_of_the_new_teacher_is_refused(
    evals: Stubs, capsys: pytest.CaptureFixture[str]
):
    write_case(evals.evals / "unseen", "hidden")
    add_line(evals.evals)
    new = StubProduct()
    new.name = "new"
    products: Any = {"new": new}
    assert main(["run", "--product", "new", "hidden"], evals=evals.evals, products=products) == 1
    err = capsys.readouterr().err
    assert "`run --product old --baseline`" in err and "`final`" in err
    with pytest.raises(SystemExit):
        main(["run", "--product", "new", "--baseline"], evals=evals.evals, products=products)
    assert new.sent == []


def test_report_shows_both_products(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "cases", "park")
    new = StubProduct()
    new.name = "new"
    products: Any = {"old": evals.product, "new": new}
    assert main(["report"], evals=evals.evals, products=products) == 0
    out = capsys.readouterr().out.splitlines()
    assert "park old not run" in out and "park new not run" in out
    assert "mistake-returns old not run" in out and "mistake-returns new not run" not in out


def test_run_refuses_an_unknown_name(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    add_line(evals.evals)
    assert evals("run", "--product", "old", "nothing") == 1
    assert "nothing" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [[], ["park", "--baseline"]])
def test_run_needs_names_or_baseline(evals: Stubs, argv: list[str]):
    with pytest.raises(SystemExit):
        evals("run", "--product", "old", *argv)


def test_unseen_case_prints_only_name_and_result(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "unseen", "hidden", SECRET)
    add_line(evals.evals)
    evals.judge = StubJudge(False, True)
    assert evals("run", "--product", "old", "--baseline") == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "hidden red"
    add_line(evals.evals, kind="flow", name="x", usd=LIMIT_USD - 0.1)
    write_case(evals.evals / "unseen", "other", SECRET)
    assert evals("run", "--product", "old", "--baseline") == 1
    assert "not proved: other" in capsys.readouterr().out.splitlines()


def test_bad_unseen_file_shows_no_text(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "unseen", "hidden", f"[{SECRET}]")
    assert evals("report") == 1
    assert capsys.readouterr().err == "hidden.yaml: not a valid case file\n"


def test_baseline_leaves_out_a_case_with_a_current_result(evals: Stubs):
    for name in ("done", "old-text", "broken"):
        write_case(evals.evals / "cases", name)
    add_line(evals.evals)
    assert evals("run", "--product", "old", "done") == 0
    hashes = Ledger(evals.evals / "ledger.jsonl").lines()[-1]
    case = {"kind": "case", "product": "old", "usd": 0.0}
    add_line(evals.evals, **case, name="old-text", text_hash="before", case_hash=hashes.case_hash)
    add_line(evals.evals, **case, name="broken", result="invalid", text_hash="text")
    before = len(names(evals.evals))
    assert evals("run", "--product", "old", "--baseline") == 0
    assert names(evals.evals)[before:] == ["broken", "old-text", *FLOWS]


def test_baseline_leaves_out_a_free_flow_with_a_current_result(evals: Stubs):
    add_line(evals.evals)
    current, old_text = FLOWS
    flow = {"kind": "flow", "product": "old", "result": "red", "case_hash": ""}
    add_line(evals.evals, **flow, name=current, text_hash="text")
    add_line(evals.evals, **flow, name=old_text, text_hash="before")
    assert evals("run", "--product", "old", "--baseline") == 0
    assert names(evals.evals)[3:] == [old_text]


def test_report_shows_an_old_result_as_stale(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "cases", "reacts-to-story")
    write_case(evals.evals / "cases", "fresh")
    add_line(evals.evals, kind="case", name="reacts-to-story", product="old", text_hash="before")
    assert evals("report") == 0
    out = capsys.readouterr().out.splitlines()
    assert "reacts-to-story old stale" in out  # r141
    assert "fresh old not run" in out
    assert "mistake-returns old not run" in out
    assert "judge: not trusted" in out


def test_another_shared_question_makes_a_result_stale(
    evals: Stubs, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
):
    write_case(evals.evals / "cases", "park")
    add_line(evals.evals)
    assert evals("run", "--product", "old", "park") == 0
    monkeypatch.setattr(case_file, "_QUALITY", ("Is it kind?",))
    assert evals("report") == 0
    out = capsys.readouterr().out.splitlines()
    assert "park old stale" in out and "judge: not trusted" in out  # r141
    add_line(evals.evals)
    assert evals("run", "--product", "old", "--baseline") == 0
    assert names(evals.evals).count("park") == 2


@pytest.mark.parametrize("name", ["JUDGE_TEXT", "JUDGE_MODEL"])
def test_another_judge_makes_a_result_stale(
    evals: Stubs, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, name: str
):  # r149
    write_case(evals.evals / "cases", "park")
    add_line(evals.evals)
    assert evals("run", "--product", "old", "park") == 0
    assert evals("report") == 0
    assert "park old guard" in capsys.readouterr().out.splitlines()
    monkeypatch.setattr(f"evals.judge.{name}", "other")
    assert evals("report") == 0
    assert "park old stale" in capsys.readouterr().out.splitlines()
    add_line(evals.evals)
    assert evals("run", "--product", "old", "--baseline") == 0
    assert names(evals.evals).count("park") == 2


@pytest.mark.parametrize(
    ("changes", "state"),
    [({"guard": True}, "guard"), ({}, "green"), ({"result": "stopped"}, "stopped")],
)
def test_report_shows_the_state(
    evals: Stubs, capsys: pytest.CaptureFixture[str], changes: dict[str, object], state: str
):
    add_line(evals.evals)
    add_line(
        evals.evals,
        **{"kind": "flow", "name": "mistake-returns", "product": "old"},
        text_hash="text",
        case_hash="",
        **changes,
    )
    assert evals("report") == 0
    out = capsys.readouterr().out.splitlines()
    assert f"mistake-returns old {state}" in out and "judge: trusted" in out


def test_report_shows_spent_left_and_estimate(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    assert evals("report") == 0
    out = capsys.readouterr().out
    assert "spent 0.00 of 28.00 USD\nleft 28.00 USD\n" in out
    assert "red baseline: 12 runs x 0.130 USD = 1.56 USD" in out
    assert "total 17.36 USD" in out and "the owner decides" not in out
    add_line(evals.evals, kind="flow", name="x", runs=1, usd=3.0)
    evals("report")
    assert "the owner decides" in capsys.readouterr().out


def test_judge_check_with_no_labels_is_red(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    assert evals("judge-check") == 1
    assert capsys.readouterr().out.splitlines() == [
        "labelled-replies judge red 0.00 USD",
        "spent 0.00 of 28.00 USD",
    ]


def test_empty_folders_run_the_free_flows(evals: Stubs):
    add_line(evals.evals)
    assert evals("run", "--product", "old", "--baseline") == 0
    assert names(evals.evals)[1:] == FLOWS


def new_teacher(evals: Path, *argv: str) -> tuple[int, StubProduct]:
    product = StubProduct()
    product.name = "new"
    products: Any = {"new": product}
    judge = StubJudge(*(True,) * 6)
    return main(list(argv), evals=evals, products=products, judge=judge), product


def test_final_with_a_name(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "cases", "park")
    write_case(evals.evals / "cases", "shop")
    write_flow(evals.evals, "talk")
    add_line(evals.evals)
    code, product = new_teacher(evals.evals, "final", "park", "park")
    assert code == 0 and len(product.sent) == 3
    assert names(evals.evals)[1:] == ["park"] * 3
    code, product = new_teacher(evals.evals, "final", "park", "nothing")
    assert code == 1 and product.sent == []
    assert "there is no case or flow 'nothing'" in capsys.readouterr().err


def test_final_needs_a_trusted_judge(evals: Stubs, capsys: pytest.CaptureFixture[str]):
    write_case(evals.evals / "cases", "park")
    code, product = new_teacher(evals.evals, "final")
    assert code == 1 and product.sent == [] and names(evals.evals) == []
    assert "`judge-check`" in capsys.readouterr().err


def test_report_shows_each_state_and_the_money(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):  # r608
    for folder in ("cases", "flows", "unseen", "labelled"):
        # The replies stay out, because the final check writes there later.
        ignore = shutil.ignore_patterns("replies")
        shutil.copytree(EVALS / folder, tmp_path / folder, ignore=ignore)
    add_line(tmp_path, kind="flow", name="earlier", product="new", usd=17.23)
    assert new_teacher(tmp_path, "report")[0] == 0
    out = capsys.readouterr().out.splitlines()
    assert "spent 17.23 of 28.00 USD" in out and "left 10.77 USD" in out
    cases = [p.stem for f in ("cases", "unseen") for p in (tmp_path / f).glob("*.yaml")]
    flows = [p.stem for p in (tmp_path / "flows").glob("*.yaml")]
    assert (len(cases), len(flows)) == (12, 3)
    for name in (*cases, *flows):
        assert f"{name} new not run" in out
        assert f"final check: {name} not proved" in out
