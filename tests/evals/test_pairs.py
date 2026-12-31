import random
import re
import subprocess
from pathlib import Path

import pytest

from evals import EvalError
from evals.__main__ import main
from evals.case_file import LoadedCase, load_cases
from evals.claude_code import ClaudeRun, ToolCall
from evals.judge import Answer, result_hash
from evals.pairs import PAIRS, write_pairs
from evals.saved_reply import final_file, save_reply
from tests.evals.test_harness import StubProduct

NAMES = [f"case-{letter}" for letter in "abcdefghijk"]
UNSEEN = "case-k"
NO_OLD = "case-z"


def _save(evals: Path, loaded: LoadedCase, product: str, text_hash: str = "text") -> None:
    name = loaded.case.name
    text = f"## Head of {product}\n\nreply {product} {name}  \nlast line"
    save_reply(
        loaded,
        product,
        ClaudeRun(text, [ToolCall("SecretTool", "{}")], [], 0.1, [], "", None, None, ""),
        ["a failed check"],
        [Answer(number=1, passed=True, quote="a quote of the judge")],
        folder=evals / "work",
        text_hash=text_hash,
        case_hash=result_hash(loaded.hash),
        evals=evals,
        file=final_file(name, 1) if product == "new" else None,
    )


@pytest.fixture
def evals(tmp_path: Path) -> Path:
    folder = tmp_path / "evals"
    for name in [*NAMES, NO_OLD]:
        cases = folder / ("unseen" if name == UNSEEN else "cases")
        cases.mkdir(parents=True, exist_ok=True)
        (cases / f"{name}.yaml").write_text(
            f"name: {name}\nsituation: situation of {name}\nhistory: {{}}\n"
            f"message: message of {name}\nchecks: {{}}\nquestions: [q]\n",
            encoding="utf-8",
        )
    for loaded in load_cases(folder):
        _save(folder, loaded, "new")
        if loaded.case.name != NO_OLD:
            _save(folder, loaded, "old", "old text")
    return folder


def _write(evals: Path, folder: Path, seed: int = 0) -> tuple[Path, Path]:
    return write_pairs(load_cases(evals), "text", folder, evals=evals, rng=random.Random(seed))


def _key(path: Path) -> list[tuple[int, str, str, str]]:
    line = re.compile(r"(\d+): A = (old|new), B = (old|new) \((.+)\)")
    found = [line.fullmatch(each) for each in path.read_text(encoding="utf-8").splitlines()]
    return [(int(m[1]), m[2], m[3], m[4]) for m in found if m]


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.split("\n"))


def test_the_two_files(evals: Path, tmp_path: Path):
    selected: set[str] = set()
    new_sides: set[str] = set()
    for seed in range(20):
        pairs, key = _write(evals, tmp_path / f"out-{seed}", seed)
        rows = _key(key)
        assert [row[0] for row in rows] == list(range(1, PAIRS + 1))
        assert len({row[3] for row in rows}) == PAIRS
        head, *blocks = pairs.read_text(encoding="utf-8").split("## Pair ")
        assert head.startswith("Read each pair. Which teacher do you want to continue with?")
        assert len(blocks) == PAIRS
        for block, (number, a, b, name) in zip(blocks, rows, strict=True):
            assert {a, b} == {"old", "new"}
            replies = [
                _quote(f"## Head of {side}\n\nreply {side} {name}  \nlast line") for side in (a, b)
            ]
            assert block.rstrip("\n") == (
                f"{number}\n\n**Situation:** situation of {name}\n\n"
                f"**The learner writes:**\n\n> message of {name}\n\n"
                f"### A\n\n{replies[0]}\n\n### B\n\n{replies[1]}"
            )
            selected.add(name)
            new_sides.add("A" if a == "new" else "B")
    assert new_sides == {"A", "B"}
    assert selected == set(NAMES)


def test_the_first_file_shows_no_product(evals: Path, tmp_path: Path):
    text = _write(evals, tmp_path / "out")[0].read_text(encoding="utf-8")
    # The invented texts name their case and product, so only the other lines are read.
    own = "\n".join(
        line for line in text.splitlines() if not line.startswith((">", "**Situation:**"))
    )
    assert "case-" not in own and not re.search(r"\b(old|new)\b", own)
    hashes = [result_hash(loaded.hash) for loaded in load_cases(evals)]
    for hidden in ("SecretTool", "a failed check", "a quote of the judge", "old text", *hashes):
        assert hidden not in text


def test_the_output_has_no_text_of_a_case(
    evals: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    folder = tmp_path / "out"
    product = StubProduct()
    product.name = "new"
    assert main(["pairs", str(folder)], evals=evals, products={"new": product}) == 0
    output = capsys.readouterr()
    assert output.out == f"{folder / 'pairs.md'}\n{folder / 'key.md'}\n"
    assert output.err == ""


def test_a_folder_that_git_tracks(evals: Path, tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("hidden/\nhalf/pairs.md\n", encoding="utf-8")
    (repo / "there").mkdir()
    for folder in (repo, repo / "there", repo / "not" / "there", repo / "half"):
        with pytest.raises(EvalError, match="git"):
            _write(evals, folder)
    assert not (repo / "not").exists() and not (repo / "half").exists()
    assert list(repo.rglob("*.md")) == []
    for folder in (repo / "hidden" / "pairs", tmp_path / "outside"):
        assert all(path.is_file() for path in _write(evals, folder))


@pytest.mark.parametrize("name", ["pairs.md", "key.md"])
def test_a_second_run_changes_nothing(evals: Path, tmp_path: Path, name: str):
    folder = tmp_path / "out"
    folder.mkdir()
    (folder / name).write_bytes(b"first")
    with pytest.raises(EvalError, match=name):
        _write(evals, folder)
    assert [(path.name, path.read_bytes()) for path in folder.iterdir()] == [(name, b"first")]


def test_too_few_pairs(evals: Path, tmp_path: Path):
    cases = {loaded.case.name: loaded for loaded in load_cases(evals)}
    # One new reply has an old text hash, and one old reply is not there.
    _save(evals, cases["case-a"], "new", "old text")
    (evals / "replies" / "old" / "case-b.json").unlink()
    with pytest.raises(EvalError, match="9 pairs"):
        _write(evals, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_a_reply_of_an_old_case_makes_no_pair(evals: Path, tmp_path: Path):
    for name in ("case-a", UNSEEN):
        folder = "unseen" if name == UNSEEN else "cases"
        path = evals / folder / f"{name}.yaml"
        path.write_text(path.read_text(encoding="utf-8") + "# changed\n", encoding="utf-8")
    with pytest.raises(EvalError, match="9 pairs"):
        _write(evals, tmp_path / "out")


def test_a_file_in_the_place_of_the_folder(evals: Path, tmp_path: Path):
    (tmp_path / "out").write_bytes(b"x")
    with pytest.raises(EvalError, match="not a folder"):
        _write(evals, tmp_path / "out" / "below")
