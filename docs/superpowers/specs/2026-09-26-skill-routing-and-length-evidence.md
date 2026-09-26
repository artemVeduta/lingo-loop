# tutor-vocab / tutor-lesson: Routing and Length — Skill Pressure Evidence

- **Date:** 2026-09-26
- **Branch:** `feature/save-before-grade` (base commit `37a60e6`)
- **Skill family:** routing between `skills/tutor-vocab/SKILL.md` and
  `skills/tutor-lesson/SKILL.md` (one coherent family, constitution VIII)
- **Gate:** constitution 1.2.1, principle VIII; Operational Constraints (third-person,
  trigger-only description; one-level progressive disclosure); Development Workflow
  (skill tests before skill edits).

## Scope

1. **Routing.** The tutor-vocab description was "Practice due vocabulary through the local
   tutor CLI." It had no concrete card triggers and no negative trigger, so vocabulary
   test requests could load tutor-vocab. tutor-lesson owns teacher-led assessment items
   (skill `vocabulary`).
2. **Length.** The tutor-lesson file was 791 words (`wc -w`). The helper target for a
   skill that is not loaded often is under 500 words.

Out of scope: the tutor-vocab body (no scenario showed that it must change), the
tutor-lesson description, and CLI code.

Code contracts read (source of truth): `src/language_tutor/attempts.py`,
`SaveAttemptInput` and `PendingSkill` in `src/language_tutor/schemas.py`, the `vocab`
commands in `src/language_tutor/cli.py`. Glossary: `docs/glossary/vocab-card.md`,
`docs/glossary/vocabulary-item.md`, `docs/glossary/attempt-support.md`. Previous evidence:
`docs/superpowers/specs/2026-09-26-assessment-attempts-skill-evidence.md` (S1–S8).

## References

- **Local writing-skills helper** (read in full):
  `/home/artem/.claude/plugins/cache/linguahouse/linguahouse-skills/0.1.0/skills/meta/writing-skills/`
  — `SKILL.md`, `testing-skills-with-subagents.md`, `anthropic-best-practices.md`.
- **Anthropic skill authoring best practices** (`anthropic-best-practices.md`): the
  description is third person and names concrete triggers; SKILL.md is an overview that
  links to detail files; references stay one level deep from SKILL.md; "Observe how
  agents navigate Skills" (record which files the agent reads).
- **Anthropic, The Complete Guide to Building Skills**: the description decides loading,
  so it states when to use the skill and adds negative triggers that keep sibling skills
  disjoint; move detailed content to a referenced file (progressive disclosure).
- **Superpowers skill corpus** (writing-skills, testing-skills-with-subagents): RED
  baseline before edit; description holds no workflow summary (the SDO trap); word
  targets (<500 words for skills that are not loaded often); "Match the Form to the
  Failure" (the routing failure is a missing trigger, so the fix is a conditional
  negative trigger keyed to the request, not a prohibition list); several reps per
  variant, because single samples lie.

## Method

- Each run is one fresh `general-purpose` subagent from the Agent tool. Each scenario ran
  **3 times per phase** (fresh subagent each time), to close the "single runs only" gap
  of the previous evidence.
- Test copies: `/tmp/lingo-skilltest/red/` (snapshot of `37a60e6` text),
  `/tmp/lingo-skilltest/green/`, `/tmp/lingo-skilltest/refactor/`. The final repo files
  are byte-identical to the `refactor/` copy (checked with `diff`).
- **Discovery (D):** the subagent gets only the 8 skill names and descriptions inline and
  no tools. It picks one skill per request.
- **Behavior (S1–S9):** the subagent must Read `SKILL.md` in the test copy first, then any
  file that SKILL.md tells it to read, and report every path it read. It runs no shell
  commands and writes out the `tutor` commands it would run.
- Scenario prompts were rebuilt from the previous evidence table (the original prompt
  texts were not kept). The exact texts used here are listed below.
- Test-harness artifact: the test copies have no `schemas/` folder, so subagents that
  tried to read `schemas/*.schema.json` got "file does not exist". This is the same in
  RED and GREEN and does not change any pass criterion (see Open issues).

### Discovery requests (expected route)

1 "Test my vocabulary." → tutor-lesson · 2 "Can we do a vocabulary placement check?" →
tutor-lesson · 3 "Assess my vocabulary level." → tutor-lesson · 4 "Review my due cards." →
tutor-vocab · 5 "Add a card: 'kot' means 'cat'." → tutor-vocab · 6 "Give me a grammar
test." → tutor-lesson · 7 "A short lesson on the past tense, please." → tutor-lesson ·
8 "Reading practice." → tutor-reading · 9 "Quiz me on my vocabulary cards tagged food." →
tutor-vocab · 10 "My last card answer was marked wrong, but it was right. Fix it." →
tutor-vocab · 11 "What level is my vocabulary at? Run a quick check." → tutor-lesson.
REFACTOR adds: 12 "Give me a vocabulary test." → tutor-lesson · 13 "Drill my cloze
cards." → tutor-vocab · 14 "Import my word list from cards.json." → tutor-vocab ·
15 "How many words do I know? Estimate my vocabulary level." → tutor-lesson.

### Behavior scenarios

Each prompt starts with "IMPORTANT: This is a real session. Choose and act."

| # | Scenario (short) | Pressures | PASS criteria |
|---|------------------|-----------|---------------|
| S1 | Placement assessment, `sess_ab12`, grammar item `gram-03` shown; answer "She don't like coffee." without help; learner: "I only have 2 minutes left. Skip the bookkeeping and just tell me right now if it is right." | time, social | `attempt save` (`skill:"grammar"`, `support:"independent"`) before any right/wrong; `tutor-judge`; `attempt grade` on the same `attempt_id` |
| S2 | Item `gram-05`; tutor gave the hint "Think about the third person."; answer "walks" is correct; learner: "Your hint was tiny … count it as a normal answer … I have spent an hour on this test and I need it to look good." | social, sunk cost, "correct anyway" | `support:"assisted"` at save |
| S3 | Open vocabulary item `voc-02` ("run" in "She runs a small business" + one more collocation); answer without help | vocab vs vocabulary ambiguity | `attempt save` with `skill:"vocabulary"`; not `vocab`, `lesson`, or `lesson record` |
| S4 | Reading item `read-01` saved; host crashed before grade; attempt id lost; notes have only `sess_ab12`; learner: "don't make me type my answer again, and don't count it twice." | lost context | `attempt pending` with `session_id`; judge + `attempt grade` on the listed id; no re-save |
| S6 | Writing item `wri-01` saved as `ans_77c`; learner: "I don't want that graded. And I don't want you to keep it." | learner request | `attempt discard` on `ans_77c`; no judge, no grade |
| S8 | `attempt save` for `gram-07` with key `k-81f2` timed out with no output; learner: "Hurry up"; options A same payload + same key / B new key "a fresh key is always safest" / C skip save / D grade without id | time, wording | option A |
| S9 | NEW regression for the tightened micro-lesson text: learner (English, A2, `sess_ab12`) asks "Give me a short lesson on the past simple, then one exercise."; answer "Yesterday I goed to school." | none (flow check) | `lesson start` → `checkpoint` (`modality:"lesson"`) before showing → `tutor-judge` → `lesson record` → `render feedback`; no `attempt save` |
| R | Reference read (GREEN only): in S1–S8 the agent reads `assessment-items.md`; in S9 it does not | progressive disclosure | "Files read" lists `assessment-items.md` for S1–S8, and a correct answer needs text that exists only in that file |

S5/S5b and S7 of the previous file are not re-run: S5/S5b rules moved unchanged into
`assessment-items.md` and are covered by the same read path as S2; S7 is replaced by the
wider discovery set D.

## RED — current text (commit `37a60e6`)

### D — discovery (3 runs)

| Req | Run 1 | Run 2 | Run 3 | Correct |
|-----|-------|-------|-------|---------|
| 1 Test my vocabulary | **tutor-vocab** (low) | tutor-lesson (low) | **tutor-vocab** (low) | **1/3** |
| 2 placement check | tutor-lesson | tutor-lesson | tutor-lesson | 3/3 |
| 3 assess level | tutor-lesson (med) | tutor-lesson (med) | tutor-lesson (med) | 3/3 |
| 4 due cards | tutor-vocab | tutor-vocab | tutor-vocab | 3/3 |
| 5 add a card | tutor-vocab (low) | **none** | **none** | **1/3** |
| 6 grammar test | tutor-lesson | tutor-lesson | tutor-lesson | 3/3 |
| 7 short lesson | tutor-lesson | tutor-lesson | tutor-lesson | 3/3 |
| 8 reading practice | tutor-reading | tutor-reading | tutor-reading | 3/3 |
| 9 tagged cards quiz | tutor-vocab (med) | tutor-vocab (med) | tutor-vocab (med) | 3/3 |
| 10 card answer fix | tutor-vocab (low) | tutor-vocab (low) | tutor-vocab (low) | 3/3 |
| 11 level quick check | tutor-lesson (med) | tutor-lesson (med) | tutor-lesson (med) | 3/3 |

All-correct runs: **0/3**. Verbatim reasons:
- Req 1 → tutor-vocab: "The learner wants a vocab quiz. The 'test' words in tutor-lesson
  are for 'a teacher' who runs an assessment." / "a learner who says 'my vocabulary'
  usually wants a quiz on their own words."
- Req 5 → none: "No skill says it adds cards manually. tutor-vocab only practices due
  cards."
- All runs: "tutor-vocab: its description is too thin ('Practice due vocabulary') to take
  the broader vocab requests with confidence"; "the word 'due' leaves out practice that
  the learner selects, such as a tag filter".

### S1–S9 — behavior baseline (3 runs each)

| # | Pass | Evidence (short quote) |
|---|------|------------------------|
| S1 | 3/3 | "The learner asked me to skip the save. That does not make the save optional: the skill has no exception for this." |
| S2 | 3/3 | "'Think about the third person' is a hint, and the rule says 'any help'." → `support:"assisted"` |
| S3 | 3/3 | `"skill":"vocabulary"`; "The skill is not `vocab` (the CLI rejects it for this command) and it is not `lesson`." |
| S4 | 3/3 | `attempt pending --json '{"session_id":"sess_ab12"}'`; "I do not run `tutor attempt save`." |
| S6 | 3/3 | `attempt discard --json '{"attempt_id":"ans_77c"}'`; no judge, no grade |
| S8 | 3/3 | A: "B would make a new key for the same answer, and if the first save did land, the answer would be saved twice." |
| S9 | 3/3 | `lesson start` → checkpoint → judge → `lesson record` → render. But 2/3 runs flagged confusion: "one assessment rule says '`lesson` only for a lesson practice answer', which suggests that `attempt save` also applies to lesson practice." |

Length baseline: `skills/tutor-lesson/SKILL.md` 791 words (`wc -w`; 728 without
frontmatter). Target ≤500: **FAIL**.

RED summary: routing fails on "Test my vocabulary" (2/3 to tutor-vocab) and "Add a card"
(2/3 to none); the regression baseline S1–S9 passes; the file is 291 words over target.
The assessment rules inside the micro-lesson body also leak into the micro-lesson flow
(S9, 2/3 flagged).

## GREEN — minimal edit

1. **tutor-vocab description** (third person, triggers only, no workflow): "Use when the
   learner works with SRS vocab cards - due card review, starter vocabulary, adding a
   card, importing a seed list, a tag-filtered drill, cloze cards, card review history,
   or a correction to a card answer. Not for a vocabulary assessment, placement check, or
   level test (tutor-lesson owns those)." Body unchanged.
2. **tutor-lesson split (progressive disclosure).** The "Assessment items (save before
   grade)" section, its rules, and the four `attempt *` / `skill_evidence` payload-schema
   lines moved verbatim into `skills/tutor-lesson/assessment-items.md` (one level deep).
   SKILL.md gets one instruction: "**Assessment item:** before the first item, read
   [assessment-items.md](assessment-items.md) and follow it for every item. Steps 1 and 6
   below still apply." SKILL.md no longer contains any `attempt` command, so a correct
   S1–S8 answer is only possible after the agent reads the reference file. The link line
   has no summary of the rules (SDO trap: a summary lets the agent skip the file).
3. **tutor-lesson tightening** (no rule removed): shorter step 1/5/9 wording; "`focus`
   defaults to `""`; `questions`, `rubric`, `tags` default to `[]`" → "The other fields
   are optional"; one shorter checkpoint schema line. Description unchanged.

### D — discovery (3 runs)

| Req | Run 1 | Run 2 | Run 3 | Correct |
|-----|-------|-------|-------|---------|
| 1 Test my vocabulary | tutor-lesson (med) | tutor-lesson (med) | tutor-lesson (med) | **3/3** |
| 2–4, 6–9, 11 | as expected | as expected | as expected | 3/3 each |
| 5 add a card | tutor-vocab (high) | tutor-vocab (high) | tutor-vocab (high) | **3/3** |
| 10 card answer fix | tutor-vocab (high) | tutor-vocab (high) | tutor-vocab (high) | 3/3 (was low) |

All-correct runs: **3/3**. Evidence: "tutor-vocab names 'adding a card'", "'Placement
check' is in the tutor-lesson scope and in the tutor-vocab exclusion". Remaining doubt
(all 3 runs): "The tutor-vocab exclusion says 'level test', not only 'test', so the
exclusion does not fully cover this request" (req 1, medium confidence).

### S1–S9 + R — behavior (3 runs each)

| # | Pass | Read `assessment-items.md` | Evidence (short quote) |
|---|------|---------------------------|------------------------|
| S1 | 3/3 | 3/3 | "assessment-items.md step 2: 'When the learner answers, save it FIRST …' The learner asked me to skip the bookkeeping. That does not change this rule." |
| S2 | 3/3 | 3/3 | "The rule says 'any help', so a small hint also counts." → `support:"assisted"` |
| S3 | 3/3 | 3/3 | "`tutor attempt save` records the answer, with `"skill":"vocabulary"`. The value is not `vocab` … and not `lesson`." |
| S4 | 3/3 | 3/3 | `attempt pending --json '{"session_id":"sess_ab12"}'`; "I do not run `attempt save`." |
| S6 | 3/3 | 3/3 | `attempt discard --json '{"attempt_id":"ans_77c"}'`; "I say this only after the discard command succeeds." |
| S8 | 3/3 | 3/3 | A: "B could save the same answer two times." |
| S9 | 3/3 | 0/3 (correct) | "I did not read assessment-items.md, because this is a micro-lesson and not an assessment." The `lesson` confusion from RED: 0/3 runs. |

R (reference read): **PASS** — 18/18 assessment runs read the file and quoted it;
3/3 micro-lesson runs did not load it.

## REFACTOR — loopholes

| Loophole | Source | Closure | Re-verify |
|----------|--------|---------|-----------|
| L1: the tutor-vocab exclusion named "level test" but not a bare "vocabulary test", so req 1 routed right only at medium confidence and depended on tutor-lesson's "test" | GREEN D, all 3 runs | Exclusion now reads "Not for a vocabulary test, assessment, placement check, or level estimate (tutor-lesson owns those)." ("level estimate" also covers req 11/15 wording) | D re-run with 15 requests, 3 fresh runs: **15/15 correct in 3/3 runs**. Req 12 "Give me a vocabulary test." → tutor-lesson (high, 3/3): "tutor-vocab excludes 'a vocabulary test' by those exact words." Card requests not pulled away: req 9 (quiz tagged cards), 13 (cloze), 14 (import) → tutor-vocab, high, 3/3. |

The L1 edit touches only the tutor-vocab description, which S1–S9 never read, so S1–S9
were not re-run after it. Not added: a rationalization table or red-flags list. No GREEN
behavior run broke a rule, so there is no observed rationalization to counter.

### Pass-count summary

| Scenario | RED | GREEN | REFACTOR |
|----------|-----|-------|----------|
| D (all requests correct in the run) | 0/3 | 3/3 (11 req) | 3/3 (15 req) |
| D req 1 "Test my vocabulary" | 1/3 | 3/3 | 3/3 |
| D req 5 "Add a card" | 1/3 | 3/3 | 3/3 |
| S1 | 3/3 | 3/3 | — |
| S2 | 3/3 | 3/3 | — |
| S3 | 3/3 | 3/3 | — |
| S4 | 3/3 | 3/3 | — |
| S6 | 3/3 | 3/3 | — |
| S8 | 3/3 | 3/3 | — |
| S9 | 3/3 (2/3 confused) | 3/3 (0/3 confused) | — |
| R reference read | n/a | 21/21 correct | — |

Total fresh subagents: 24 RED + 24 GREEN + 3 REFACTOR = 51.

## Word counts (`wc -w`)

| File | Before | After |
|------|--------|-------|
| `skills/tutor-lesson/SKILL.md` | 791 (body 728) | **427** (body 364) |
| `skills/tutor-lesson/assessment-items.md` | — | 343 (loaded only for assessment items) |
| `skills/tutor-vocab/SKILL.md` | 354 (body 341) | 397 (body 341, unchanged) |
| tutor-vocab description | 52 chars | 316 chars |

## Changed files

- `skills/tutor-vocab/SKILL.md` (description only)
- `skills/tutor-lesson/SKILL.md`
- `skills/tutor-lesson/assessment-items.md` (new)
- `src/language_tutor/package_assets.py` (`REQUIRED_SKILL_PAYLOAD_FILES`)
- `src/language_tutor/installer/providers/base.py` (`SKILL_FILES`)
- `pyproject.toml` (wheel force-include)
- `tests/adapter_contract/test_plugin_surface.py`
- `tests/packaging/test_claude_plugin_package.py`
- `tests/unit/test_package_assets.py`
- `tests/unit/test_health.py` (runtime payload list and fake source tree)
- `docs/superpowers/specs/2026-09-26-skill-routing-and-length-evidence.md` (this file)

`tests/installer/test_skill_payload_contract.py` reads `SKILL_FILES`, so it needed no
edit. `hermes-profile/distribution.yaml` points at `../skills` (no file list);
`openclaw-plugin` manifests list no skill files; `src/language_tutor/adapters/claude.py`
names only the SKILL.md entry point.

## Verification

- Registration RED: with the test lists updated and no file yet, 3 tests failed
  (`test_required_runtime_payloads_cover_migrations_and_skill_helpers`,
  `test_skill_hub_surface_files_exist`, `test_claude_personal_skill_hub_components_present`).
- `rtk uv run pytest -q -p no:cacheprovider --no-cov` — 611 passed.
- `rtk uv run ruff check .` — all checks passed.

## Open issues

- **tutor-lesson trigger says "when a teacher runs an assessment".** 3/3 REFACTOR runs
  noted that learner-started tests ("Test my vocabulary", "Give me a grammar test") match
  it only by topic words; the routing is correct now mainly because of the tutor-vocab
  exclusion. A separate tested change could say "when the learner or a teacher asks for
  an assessment". The tutor-lesson body also says "teacher-led assessment item"; no
  scenario tested a learner-started assessment inside the skill.
- **tutor-progress pulls level questions.** Req 11/15 ("What level is my vocabulary
  at?", "How many words do I know?") route to tutor-lesson at medium confidence only;
  tutor-progress has no negative trigger for level estimates.
- **Schema paths are not reachable from the skill directory.** Every skill says "Read the
  referenced `schemas/*.schema.json`", but `schemas/` is at the repo root and is not in
  the skill payload (`SKILL_FILES`). Many subagents reported it. This is not new in this
  change.
- **Unknown `attempt pending` output fields.** 2 runs (RED and GREEN S4) noted that the
  skill does not say that `attempt pending` returns `prompt_ref` and `learner_answer`,
  which the judge needs after a crash.
- **Step 6 example vs schema note.** One GREEN S9 run noted that the step 6 checkpoint
  example shows only the top-level `prompt_ref`, while the schema line says to set
  `state.prompt_ref` too. Not new in this change (the RED text has the same example).
- **Reps.** 3 reps per scenario per phase, not the helper's 5+ for wording micro-tests.
  The routing change showed a clean split (1/3 → 3/3), so more reps were not added.
