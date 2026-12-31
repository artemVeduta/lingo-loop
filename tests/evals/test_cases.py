"""The eval cases of the repo, where a failure shows only names, never the text of a case."""

from evals.case_file import load_cases
from evals.settings import EVALS
from language_tutor.schemas import ErrorTag

NAMES = {
    "reacts-to-story",
    "takes-the-lead",
    "accepts-valid-alternative",
    "prompt-caused-phrase",
    "good-idea-weak-form",
    "mistake-outside-lesson",
    "feedback-request",
    "meaning-reversing-error",
    "mixed-language-complaint",
    "new-learner-hi",
    "import-first-pattern",
    "five-minutes",
}


def test_the_twelve_cases_of_the_design() -> None:
    assert {loaded.case.name for loaded in load_cases()} == NAMES


def test_three_cases_are_unseen() -> None:
    unseen = [loaded.case.name for loaded in load_cases() if loaded.unseen]
    assert len(unseen) == 3


def test_each_past_mistake_is_in_its_sentence() -> None:
    tags = {tag.value for tag in ErrorTag}
    wrong = [
        loaded.case.name
        for loaded in load_cases()
        for mistake in loaded.case.history.mistakes
        if mistake.quote not in mistake.sentence or mistake.tag not in tags
    ]
    assert wrong == []


def test_no_private_data() -> None:
    paths = [*EVALS.glob("cases/*.yaml"), *EVALS.glob("unseen/*.yaml")]
    private = [
        path.name
        for path in paths
        if any(mark in path.read_text(encoding="utf-8") for mark in ("@", "/home/", "/Users/"))
    ]
    assert private == []
