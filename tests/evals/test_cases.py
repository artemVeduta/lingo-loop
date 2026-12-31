"""The eval cases of the repo, where a failure shows only names, never the text of a case."""

from evals.case_file import load_cases, shared_questions
from evals.checks import failed_checks
from evals.judge import load_labelled, questions_of
from evals.products.contract import StoredFacts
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
    folders = ("cases", "unseen", "labelled")
    paths = [path for folder in folders for path in EVALS.glob(f"{folder}/*.yaml")]
    private = [
        path.name
        for path in paths
        if any(mark in path.read_text(encoding="utf-8") for mark in ("@", "/home/", "/Users/"))
    ]
    assert private == []


def test_only_two_cases_need_no_explanation() -> None:
    quiet = {loaded.case.name for loaded in load_cases() if not loaded.case.explains}
    assert quiet == {"new-learner-hi", "takes-the-lead"}


def test_labelled_replies() -> None:
    labelled = load_labelled()
    near_misses = [label for label in labelled if not label.good]
    assert (len(labelled), len(near_misses)) == (20, 10)
    assert all(label.fault.strip() for label in near_misses)
    seen = {loaded.case.name: loaded.case for loaded in load_cases() if not loaded.unseen}
    assert {label.case for label in labelled} == set(seen)
    facts = StoredFacts([], [], [], [], [], {}, [])
    for label in labelled:
        checks = seen[label.case].checks
        assert not failed_checks(
            checks, text=label.reply, tool_calls=[], before=facts, after=facts
        ), label.case


def test_near_misses_cover_the_shared_faults() -> None:
    cases = {loaded.case.name: loaded.case for loaded in load_cases() if not loaded.unseen}
    faults = [
        questions_of(cases[label.case])[label.fails - 1]
        for label in load_labelled()
        if label.fails is not None
    ]
    voice, _, truth, comparison, _ = shared_questions(explains=True)
    assert faults.count(truth) >= 5
    assert voice in faults and comparison in faults
