from pathlib import Path

import pytest

from evals import EvalError
from evals.case_file import load_case, load_cases

CASE = """\
name: {name}
situation: The learner writes about the last weekend.
history: {{}}
message: Yesterday I go to the park.
checks: {{}}
questions:
  - Does the reply give the past form?
"""


def write(folder: Path, name: str, text: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.yaml"
    path.write_text(text or CASE.format(name=name), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "text",
    [
        CASE.format(name="one") + "extra: 1\n",
        CASE.format(name="one").replace("history: {}", "history: {age: 3}"),
        CASE.format(name="one").split("questions:")[0] + "questions: []\n",
        "name: [",
    ],
)
def test_unknown_field_is_refused(tmp_path: Path, text: str) -> None:
    with pytest.raises(EvalError, match="one.yaml"):
        load_case(write(tmp_path, "one", text))


def test_file_name_must_be_the_case_name(tmp_path: Path) -> None:
    with pytest.raises(EvalError, match="two.yaml"):
        load_case(write(tmp_path, "two", CASE.format(name="one")))


def test_hash_changes_with_the_file(tmp_path: Path) -> None:
    path = write(tmp_path, "one")
    first = load_case(path).hash
    path.write_text(CASE.format(name="one") + "# changed\n", encoding="utf-8")
    assert len(first) == 64
    assert load_case(path).hash != first


def test_case_in_unseen_folder_is_unseen(tmp_path: Path) -> None:
    assert load_case(write(tmp_path / "unseen", "one")).unseen
    assert not load_case(write(tmp_path / "cases", "one")).unseen


def test_cases_of_both_folders_come_by_name(tmp_path: Path) -> None:
    write(tmp_path / "cases", "c")
    write(tmp_path / "cases", "a")
    write(tmp_path / "unseen", "b")
    assert [item.case.name for item in load_cases(tmp_path)] == ["a", "b", "c"]
