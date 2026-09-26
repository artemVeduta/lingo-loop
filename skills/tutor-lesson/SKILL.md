---
name: tutor-lesson
description: Use when the learner wants a guided micro-lesson on one weak tag or one chosen topic, or when a teacher runs an assessment, test, or placement check with grammar, open vocabulary-in-context, reading, or writing items, or asks for a level estimate from that assessment. Not for due vocab card review, free writing practice, reading practice, or progress reports.
---

Use this for two flows: a micro-lesson (one bounded topic plus a single practice step,
steps 1–9), or a teacher-led assessment item (see "Assessment items" below).

Run only `tutor` for stateful work:

1. If this conversation has no `session_id` yet, call
   `tutor session-start --json '{"host":"<host>"}'` first and capture the returned
   `session_id` (e.g. `sess_ab12`). Thread that same `session_id` into every later
   `tutor` payload this conversation. Never use `"default"`. Never call
   `session-close` or `session-end` automatically — only on explicit learner request.
2. Pick one focus: a learner-chosen topic, or a weak tag from
   `tutor progress --json '{"session_id":"sess_..."}'`.
3. Generate a candidate lesson (JSON) for the learner's target language and level with one
   explanation and one practice step. The `candidate` object must match this schema:

   ```json
   {
     "modality": "lesson",
     "target_language": "<lang>",
     "level_target": "<CEFR level>",
     "focus": "<optional weak tag or topic>",
     "instructions": "<what the learner should do>",
     "content": "<the explanation>",
     "questions": ["<practice prompt>"],
     "answer_key": ["<expected answer>"],
     "rubric": [],
     "tags": ["<topic tag>"]
   }
   ```

   Required: `modality`, `target_language`, `level_target`, `instructions`, `content`,
   and at least one of `answer_key` or `rubric`. `focus` defaults to `""`; `questions`,
   `rubric`, `tags` default to `[]`.
4. Validate it: `tutor lesson start --json '{"session_id":"sess_...","candidate":{...}}'`.
5. If validation fails, regenerate the candidate once, then validate again. After one
   failed repair, stop and tell the learner the lesson could not be prepared.
6. Before showing the lesson to the learner, checkpoint it:
   `tutor checkpoint --json '{"session_id":"sess_...","modality":"lesson","step_kind":"prompt_shown","prompt_ref":"<id>","state":{"step_index":0,"total_steps":2},"summary":"<short>"}'`.
7. Ask `tutor-judge` for a `FeedbackEnvelope` JSON object about the practice answer.
8. Persist: `tutor lesson record --json '<TextModalityRecordInput with "session_id":"sess_...">'`.
9. Render feedback with `tutor render feedback --json '<feedback>'`.

The CLI owns validation, output budgets, scoring metadata, persistence, and progress.
Do not invent corrections, persist directly, render through another LLM step, or expand
the lesson beyond one bounded topic.

## Assessment items (save before grade)

For each grammar, vocabulary, reading, or writing item in a teacher-led assessment
(step 1 session rule applies):

1. Before you show the item, checkpoint it as in step 6 (`modality` `lesson` for
   grammar/vocabulary items, `reading` or `writing` for those items).
2. When the learner answers, save it FIRST — before any feedback, correction, or
   "right/wrong":
   `tutor attempt save --json '{"session_id":"sess_...","skill":"grammar","prompt_ref":"<item id>","learner_answer":"<verbatim>","idempotency_key":"<new UUID per answer; reuse it on retry>","support":"independent"}'`.
   Keep the returned `id` as the `attempt_id`.
3. Ask `tutor-judge` for a `FeedbackEnvelope`.
4. `tutor attempt grade --json '{"attempt_id":"ans_...","response_status":"completed","candidate_feedback":{...}}'`
   on the SAME `attempt_id`.
5. Render with `tutor render feedback --json '<feedback>'`.

Rules:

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
  and grade the listed `attempt_id`s (steps 3–5). Do not save them again.
- If the learner refuses to have an answer graded, run
  `tutor attempt discard --json '{"attempt_id":"ans_..."}'`. It deletes the saved answer.
  Never grade it.
- `tutor progress` returns `skill_evidence` per skill (`independent`, `assisted`,
  `not_recorded`, `graded`, `pending`). The CLI computes no CEFR level. A teacher
  estimate for a skill uses `independent` answers only; never count `assisted` or
  `not_recorded` answers as independent evidence.

## Payload schemas (build every request against these)

Read the referenced `schemas/*.schema.json` before constructing the payload; do not guess fields.

- `session-start` input: `{"host":"claude|codex|openclaw|hermes","host_conversation_id"?:str}` → output `schemas/boot_result.schema.json`.
- `progress` input → `schemas/progress_request.schema.json` → output `schemas/progress_report.schema.json` (`skill_evidence`).
- `attempt save` input → `schemas/attempt_save.schema.json`; output is the saved attempt (`id`, `support`, `duplicate`).
- `attempt grade` input → `schemas/attempt_grade.schema.json`; `candidate_feedback` → `schemas/feedback_envelope.schema.json`.
- `attempt pending` input: `{"session_id":"sess_..."}`. `attempt discard` input: `{"attempt_id":"ans_..."}`.
- `lesson start` input: `{"session_id":"sess_...","candidate":{...}}`; `candidate` → `schemas/lesson_exercise.schema.json` (also inlined in step 3).
- `checkpoint` input → `schemas/checkpoint.schema.json`. Required: `session_id`, `modality`, `step_kind`, `summary`. `prompt_ref` exists at BOTH the top level and inside `state` — when you have a prompt id, set `state.prompt_ref` (not only the top-level one). `state` also takes `step_index`, `total_steps`, `modality_hint`, `labels` (≤16).
- `lesson record` input (`TextModalityRecordInput`) → `schemas/text_modality_record.schema.json`; `candidate_feedback` → `schemas/feedback_envelope.schema.json`.
- `render feedback` input → `schemas/feedback_envelope.schema.json`.
