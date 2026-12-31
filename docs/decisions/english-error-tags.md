---
type: Decision
title: English error tags
description: Error tags are one frozen, coarse list of English error categories for learners whose native language is Ukrainian, Russian, or Polish.
timestamp: 2026-12-31
tags: [error-tags, judge, contracts]
---

# English error tags

## Context

The first `ErrorTag` enum was written for a Slavic target language. It had tags for
Slavic grammar (`case`, `aspect`, `animacy`, `verbs_of_motion`) and an `interference`
tag. The real use is different: the target language is always English, and the learner's
native language is Ukrainian, Russian, or Polish.

Tags feed weak-pattern detection. A tag becomes a "repeated" weakness only when the same
tag occurs again, so the tag list must let signals accumulate on one tag.

Problems with the old list:

- The Slavic grammar tags do not name English errors.
- With a Slavic native language, almost every article or tense error is interference.
  `interference` competed with the category tags, so one error type split its count
  between two tags.

## Decision

- The target language is always English. There is one tag list. There is no
  per-language tag registry. Revisit this when a second target language exists.
- A tag names the English error category, not the cause of the error.
- `interference` is not a tag.
- Tags are coarse (about 13), so weak-tag signals accumulate. The judge puts the detail
  in its explanation and correction text.
- The source of truth for the values is `ErrorTag` in `src/language_tutor/schemas.py`.
  The judge definitions for each tag live in `skills/tutor-judge/SKILL.md`. A contract
  test keeps that table equal to the enum.
- Removed tags: `case`, `aspect`, `animacy`, `verbs_of_motion`, `interference`. There is
  no data migration: no learner data existed, and the database has no constraint on tag
  values.
- The Slavic evaluator fixture (`tests/fixtures/evaluator_slavic`) is deleted. Tests
  only checked its item count, and it never ran against a judge. Requirement
  QUAL-03 is deferred to a real judge evaluation run.

## Alternatives

- **Per-target-language tag registry.** Rejected (YAGNI): there is only one target
  language.
- **Keep `interference`.** Rejected: it names a cause, not a category, and splits counts
  with the category tags.
- **Fine-grained tags (about 30 to 40).** Rejected: signals spread over too many tags and
  seldom reach "repeated".
- **Two levels: tag plus a free-text detail field.** Rejected: the explanation and
  correction text already carry the detail.
- **Tag definitions in the Pydantic field description.** Rejected: the definitions would
  go into 8 exported schema files and spread judge guidance outside the judge skill.

## Consequences

- Weak-pattern counts collect on fewer, stable tags.
- Judge guidance has one home, the judge skill, and a test keeps it equal to the enum.
- The tag list does not describe errors that are specific to a non-English target
  language. A second target language needs a new decision.
- There is no automated check of judge quality until a real evaluation run exists.

## Amendments

<!-- Append dated entries; never rewrite the decision above.
## YYYY-MM-DD — <short title>
<what changed and why; link the driving work>
-->

## 2026-12-31 - A pattern is finer than a tag

The new teacher follows [patterns](/glossary/pattern.md). A pattern is finer than a tag and
belongs to exactly one tag. The tag list does not grow, so the rejected alternative
"fine-grained tags" stays rejected. For the new package, the source of truth for the values is
`ErrorTag` in `src/lingo_loop/memory/patterns.py`, and the old enum takes them from there.

## 2026-12-31 - The judge skill is removed

`src/language_tutor/schemas.py`, the skill `tutor-judge` and the test of its table are gone.
The only source of truth for the values is `ErrorTag` in `src/lingo_loop/memory/patterns.py`.
