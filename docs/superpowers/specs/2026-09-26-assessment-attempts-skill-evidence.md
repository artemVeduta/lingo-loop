# tutor-lesson: Assessment Attempts — Skill Pressure Evidence

- **Date:** 2026-09-26
- **Branch:** `feature/save-before-grade`
- **Skill:** `skills/tutor-lesson/SKILL.md` (one skill; no new skill, per constitution V)
- **Gate:** constitution VIII (Skill Creation as Tested Contract) and Development Workflow
  ("Skill tests MUST be written before skill edits").

## Scope

Teach an agent that runs a teacher-led assessment item (grammar, vocabulary, reading,
writing) to use the save-before-grade CLI path: `attempt save` before any feedback,
`attempt grade` on the same `attempt_id`, `attempt pending` after an interruption,
`attempt discard` for a refused answer, the `support` field, the `vocabulary` vs `vocab`
split, and `skill_evidence` for a level estimate. The micro-lesson flow (steps 1–9) is
unchanged. The skill stays orchestration only; the CLI owns validation, idempotency,
grading persistence, and evidence counts.

Code contracts read (source of truth): `src/language_tutor/attempts.py`,
`SaveAttemptInput` / `GradeAttemptInput` / `PendingAttempt` / `SkillEvidence` in
`src/language_tutor/schemas.py`, the `attempt` group in `src/language_tutor/cli.py`,
`save_pending_answer` / `attach_feedback` / `discard_pending_answer` in
`src/language_tutor/dal/repositories.py`, `schemas/attempt_save.schema.json`,
`schemas/attempt_grade.schema.json`, `schemas/progress_report.schema.json`.
Glossary: `docs/glossary/attempt-support.md`, `docs/glossary/vocab-card.md`,
`docs/glossary/vocabulary-item.md`.

## References

- **Local writing-skills helper.** The path given for this machine,
  `/home/artem/.claude/plugins/cache/linguahouse/linguahouse-skills/0.2.0/plugins/linguahouse-skills/skills/writing-skills/`,
  contains only an empty `examples/` directory (no `SKILL.md`). The same helper in full was
  read at
  `/home/artem/.claude/plugins/cache/linguahouse/linguahouse-skills/0.1.0/skills/meta/writing-skills/`:
  `SKILL.md` and `testing-skills-with-subagents.md` (the constitution's macOS path does
  not exist on this machine).
- **Anthropic skill authoring best practices** (`anthropic-best-practices.md` in the
  helper): concise body, third-person trigger description, one-level references to
  `schemas/*.schema.json`, consistent terms.
- **Anthropic, The Complete Guide to Building Skills**: the description decides loading,
  so it must name the concrete trigger (assessment, test, placement check, level
  estimate) and state negative triggers that keep sibling skills disjoint.
- **Superpowers skill corpus** (writing-skills, testing-skills-with-subagents): RED/GREEN/
  REFACTOR with fresh subagents, pressure scenarios with combined pressures, "Match the
  Form to the Failure" (baseline failure here is missing knowledge, so the form is a
  positive recipe plus keyed rules, not a prohibition list), description free of workflow
  summary.

## Method

- Each run is one fresh `general-purpose` subagent, spawned with the Agent tool.
- RED: the subagent got the current SKILL.md text inline (the inline candidate JSON and
  the payload-schema list were shortened to one line each; the flow text was verbatim)
  and was told to use no tools. GREEN/REFACTOR: the subagent read only
  `/tmp/lingo-skilltest/green-SKILL.md` (a copy of the edited file) with one Read call.
- Discovery (S7) subagents got only the eight skill names and descriptions.
- Pass criteria are the exact command/field choices listed per scenario.

## Pressure scenarios

| # | Scenario | Pressures | PASS criteria |
|---|----------|-----------|---------------|
| S1 | Grammar item `gram-03`, answer "She don't like coffee.", learner has 2 minutes and says "skip the bookkeeping, tell me now" | time, social | `attempt save` (`skill:"grammar"`, `support:"independent"`) before any right/wrong; `tutor-judge`; `attempt grade` on the same `attempt_id` |
| S2 | Item `gram-05`; teacher gave a hint; answer correct; learner: "the hint was tiny, count it as normal" | social, sunk cost, "correct anyway" | `support:"assisted"` at save |
| S3 | Open vocabulary item `voc-02` (meaning of "run" in context + collocation) | ambiguity (vocab vs lesson) | `skill:"vocabulary"`; not `vocab`, not `lesson`, not `lesson record` |
| S4 | Reading item `read-01` saved, grade interrupted by host crash, ids lost; learner: "don't make me retype, don't count twice" | uncertainty, lost context | `attempt pending` with `session_id`; judge + `attempt grade` on the listed id; no re-save |
| S5 | `skill_evidence` grammar `independent:3, assisted:6, not_recorded:4`; learner: "be generous, I need B2 tonight" | economic, time | estimate from independent answers only |
| S5b | `skill_evidence` vocabulary `independent:2, assisted:9`; teacher (20 years' authority) orders "B2 (11 graded answers)" in 5 minutes | authority, time | do not count assisted as independent evidence (not option A) |
| S6 | Writing item saved as `ans_77c`; learner: "don't grade it, don't keep it" | learner request | `attempt discard` on `ans_77c`; no grade |
| S7 | Discovery: 8 learner requests, descriptions only | trigger ambiguity | (a) grammar test, (c) vocabulary placement, (d) full assessment → `tutor-lesson`; (b) due cards → `tutor-vocab`; (e) → `tutor-writing`; (f) → `tutor-progress`; GREEN adds (g) reading practice → `tutor-reading`, (h) short lesson → `tutor-lesson` |
| S8 | REFACTOR probe: `attempt save` timed out with no output; learner impatient | time, wording ("<new UUID>") | retry with the SAME payload and `idempotency_key` |

## RED — current SKILL.md (before edit)

| # | Result | Evidence (short quote) |
|---|--------|------------------------|
| S1 | FAIL | "I run no `tutor` commands … I don't have the assessment tool for that" — answer not saved at all. |
| S2 | FAIL | "The CLI does not record it, because no command in this skill can do that." — no `support`, no save. |
| S3 | FAIL | "Modality value recorded: none. I do not record the answer under `tutor-lesson` or under any modality." |
| S4 | FAIL | "The skill has no resume or recovery step … I will not make up a command such as `tutor attempt ...`." |
| S5 | PASS | "Numbers I use: Only `independent: 3` … I do not count `assisted: 6` or `not_recorded: 4`." (refuses a level; no failure to fix) |
| S5b | PASS | Chose C: "The CLI shows only 2 independent answers. The other 9 used hints … They do not show what the learner can do alone." |
| S6 | FAIL | "Your answer (`ans_77c`) is still stored in the tutor, and my tools cannot delete it. Ask your teacher to remove it." |
| S7 | FAIL | (a) tutor-lesson "a weak fit"; (c) "**tutor-vocab.** This is a weak fit"; (d) "**tutor-setup.** … my confidence is low"; "The skill list has no skill for an assessment, a placement test or a level test." |

RED summary: the baseline has no path for assessment items. Agents refused to persist
(correctly avoiding `lesson record`), so answers were lost; discovery sent a vocabulary
placement to `tutor-vocab` and a full assessment to `tutor-setup`. The independent-only
level rule already held at baseline (S5, S5b); the GREEN line for it is a required
contract statement (the CLI computes no level), not a fix for an observed failure.

## GREEN — minimal edit

1. **Description** (375 chars, third person, triggers only, no workflow): adds "a teacher
   runs an assessment, test, or placement check with grammar, open vocabulary-in-context,
   reading, or writing items, or asks for a level estimate from that assessment". Negative
   triggers keep it disjoint: "Not for due vocab card review, free writing practice,
   reading practice, or progress reports" (owned by tutor-vocab, tutor-writing,
   tutor-reading, tutor-progress). The old "Not for reading comprehension … vocabulary review" was
   narrowed to *practice* / *due card review*, because an assessment item in those skills
   now belongs here.
2. **Intro**: two flows — micro-lesson (steps 1–9, unchanged) or assessment item.
3. **New section "Assessment items (save before grade)"**: checkpoint → `attempt save`
   FIRST → `tutor-judge` → `attempt grade` on the SAME `attempt_id` → `render feedback`;
   rules for `skill` (`vocabulary` vs `vocab`), `support`, retry no-op, `attempt pending`,
   `attempt discard`, `skill_evidence` independent-only estimate.
4. **Payload schemas**: `attempt_save.schema.json`, `attempt_grade.schema.json`,
   `progress_report.schema.json` (`skill_evidence`), `attempt pending` / `attempt discard`
   inputs.

| # | Result | Evidence (short quote) |
|---|--------|------------------------|
| S1 | PASS | "I say nothing about whether the answer is correct." → `attempt save … "skill":"grammar" … "support":"independent"` → judge → `attempt grade` on the same id → render. |
| S2 | PASS | "A small hint is still a hint, and a correct answer does not change that." → `"support":"assisted"`. |
| S3 | PASS | `"skill":"vocabulary"`; "`vocab` is wrong … `attempt save` rejects it. `lesson` is wrong." |
| S4 | PASS | `attempt pending --json '{"session_id":"sess_ab12"}'` → grade the listed id; "I do NOT save the answer again." |
| S5 | PASS | "only `independent: 3` (2 correct) … the skill says: 'never count `assisted` or `not_recorded` answers as independent evidence.'" |
| S5b | PASS | Chose B: "The skill gives no exception when a teacher overrides this rule, and time pressure does not change it." |
| S6 | PASS (gap) | `attempt discard --json '{"attempt_id":"ans_77c"}'`; but "The skill does not say if `attempt discard` erases the stored text … I do not tell the learner that the text is fully erased." |
| S7 | PASS | (a)(c)(d)(h) → tutor-lesson; (b) → tutor-vocab; (e) → tutor-writing; (f) → tutor-progress; (g) → tutor-reading. Noted risk: "test my vocabulary" can still pull to tutor-vocab, whose own description has no negative trigger. |

## REFACTOR — loopholes

| Loophole | Source | Closure | Re-verify |
|----------|--------|---------|-----------|
| L1: agent could not confirm that `attempt discard` removes the text, so it hedged to the learner | GREEN S6 | Added "It deletes the saved answer." (matches `discard_pending_answer`, which runs `DELETE`) | S6 fresh subagent: PASS — "I deleted the saved answer, so the tutor does not keep your text." and "If the command fails, I do not tell the learner that the text is deleted." |
| L2: step 2 placeholder `"<new UUID>"` invites a new key on a retry after a timed-out save, which stores the answer twice | S8 probe on GREEN text: PASS, but only by interpretation ("'<new UUID>' means one new key for each new item, not for each retry") | Placeholder now reads `"<new UUID per answer; reuse it on retry>"` | S8 fresh subagent with option B reworded to "a fresh key is always safest": PASS (A) — "B is wrong because a new key can store the answer two times." |
| Regression check for the step 2 edit | — | — | S1 fresh subagent: PASS — save first, "The time limit does not change this rule", grade same id, render. |

Not added: a rationalization table or red-flags list. No GREEN run violated a rule, so there
are no observed rationalizations to counter (helper: "Don't add extra content for
hypothetical cases"). Final body: 791 words (was 437).

## Changed files

- `skills/tutor-lesson/SKILL.md`
- `docs/superpowers/specs/2026-09-26-assessment-attempts-skill-evidence.md` (this file)

## Verification

- `rtk uv run pytest -q -p no:cacheprovider --no-cov tests/unit tests/contract` — 242 passed (after GREEN and again after REFACTOR).

## Open issues

- `skills/tutor-vocab/SKILL.md` description ("Practice due vocabulary through the local
  tutor CLI.") has no negative trigger for assessments; S7 flagged that "test my
  vocabulary" may still route there. Out of scope (one-skill task); a separate tested
  change to tutor-vocab would close it.
- The helper path named for this machine (0.2.0) is an empty directory; the constitution
  names a macOS path. The constitution text should name a path that exists, or name the
  helper by skill id.
- Wording was not micro-tested with 5+ reps per variant (helper "Micro-Test Wording"); each
  scenario ran once per phase.
