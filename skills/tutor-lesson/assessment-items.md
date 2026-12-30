# Assessment items (save before grade)

For each grammar, vocabulary, reading, or writing item in a teacher-led assessment
(the `SKILL.md` step 1 session rule applies), save now and judge after the section:

1. Before you show the item, checkpoint it as in `SKILL.md` step 6 (`modality` `lesson`
   for grammar/vocabulary items, `reading` or `writing` for those items).
2. When the learner answers, save it FIRST — before any feedback, correction, or
   "right/wrong":
   `tutor attempt save --json '{"session_id":"sess_...","skill":"grammar","prompt_ref":"<item id>","learner_answer":"<verbatim>","idempotency_key":"<new UUID per answer; reuse it on retry>","support":"independent"}'`.
   Keep the returned `id` as the `attempt_id`.
3. Once every item of the section (grammar, vocabulary, reading, or writing) is saved,
   invoke the `tutor-judge` skill in this conversation (never in a sub-agent) for a
   `FeedbackEnvelope` on each of its attempts. Until then the section's attempts stay
   pending and the learner sees no verdict.
4. Grade the whole section in one call on the SAME `attempt_id`s:
   `tutor attempt grade-batch --json '{"grades":[{"attempt_id":"ans_...","response_status":"completed","candidate_feedback":{...}},{...}]}'`
   (`tutor schema attempt_grade_batch`; results come back in order).
   `tutor attempt grade` (one item, the same payload) also works for a single attempt.
5. Render each with `tutor render feedback --json '<feedback>'` and show the section's feedback together.

## Rules

- `skill` is the item's skill: `grammar`, `vocabulary`, `reading`, or `writing` (`lesson`
  only for a lesson practice answer). `vocabulary` is an open vocabulary item graded by
  the judge (meaning in context, collocation, word form). Never `vocab`: that is an SRS
  vocab card, graded in one step by `vocab answer` (tutor-vocab); `attempt save` rejects it.
- `support` is required. `assisted` if the learner got any help on this item before
  answering (hint, translation, example, re-explanation), else `independent`. Set it at
  save; grade never changes it.
- Retry of the same save or grade payload is a safe no-op (`duplicate: true`). A reused
  `idempotency_key` with a different payload fails with `idempotency_key_reused`.
- After an interruption, run `tutor attempt pending --json '{"session_id":"sess_..."}'`
  and finish saving the section's remaining items, then grade (steps 3–5). Do not save
  the listed ones again.
- If the learner refuses to have an answer graded, run
  `tutor attempt discard --json '{"attempt_id":"ans_..."}'`. It deletes the saved answer.
  Never grade it.
- `tutor progress` returns `skill_evidence` per skill (`independent`, `assisted`,
  `not_recorded`, `graded`, `pending`). The CLI computes no CEFR level. A teacher
  estimate for a skill uses `independent` answers only; never count `assisted` or
  `not_recorded` answers as independent evidence.

## Payload schemas

- `attempt save` input → `tutor schema attempt_save`; output is the saved attempt (`id`, `support`, `duplicate`).
- `attempt grade` input → `tutor schema attempt_grade`; `candidate_feedback` → `tutor schema feedback_envelope`.
- `attempt grade-batch` input → `tutor schema attempt_grade_batch`; output → `tutor schema attempt_grade_batch_result`.
- `attempt pending` input: `{"session_id":"sess_..."}`. `attempt discard` input: `{"attempt_id":"ans_..."}`.
- `progress` output `skill_evidence` → `tutor schema progress_report`.
