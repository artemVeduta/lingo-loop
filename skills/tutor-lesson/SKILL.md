---
name: tutor-lesson
description: Use when the learner wants a guided micro-lesson on one weak tag or one chosen topic, or when a teacher runs an assessment, test, or placement check with grammar, open vocabulary-in-context, reading, or writing items, or asks for a level estimate from that assessment. Not for due vocab card review, free writing practice, reading practice, or progress reports.
---

Use this for two flows: a micro-lesson (one bounded topic plus a single practice step,
steps 1–9), or a teacher-led assessment item.

**Assessment item:** before the first item, read
[assessment-items.md](assessment-items.md) and follow it for every item. Steps 1 and 6
below still apply.

Run only `tutor` for stateful work:

1. If this conversation has no `session_id` yet, call
   `tutor session-start --json '{"host":"<host>"}'` first and capture the returned
   `session_id` (e.g. `sess_ab12`). Thread it into every later `tutor` payload. Never
   use `"default"`. Call `session-close` or `session-end` only on explicit learner request.
2. Pick one focus: a learner-chosen topic, or a weak tag from
   `tutor progress --json '{}'`.
3. Generate a candidate lesson for the learner's target language and level with one
   explanation and one practice step:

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
   and at least one of `answer_key` or `rubric`. The other fields are optional.
4. Validate it: `tutor lesson start --json '{"session_id":"sess_...","candidate":{...}}'`.
5. If validation fails, regenerate once and validate again. After one failed repair,
   stop and tell the learner the lesson could not be prepared.
6. Before showing the lesson, checkpoint it:
   `tutor checkpoint --json '{"session_id":"sess_...","modality":"lesson","step_kind":"prompt_shown","prompt_ref":"<id>","state":{"step_index":0,"total_steps":2},"summary":"<short>"}'`.
7. Invoke the `tutor-judge` skill in this conversation (never in a sub-agent) for a `FeedbackEnvelope` JSON object about the practice answer.
8. Persist: `tutor lesson record --json '<TextModalityRecordInput with "session_id":"sess_...">'`.
9. Render: `tutor render feedback --json '<feedback>'`.

The CLI owns validation, output budgets, scoring metadata, persistence, and progress.
Do not invent corrections, persist directly, render through another LLM step, or expand
the lesson beyond one bounded topic.

## Payload schemas

Run `tutor schema <name>` for the payload schema of each referenced name before constructing the payload; do not guess fields.

- `session-start` input: `{"host":"claude|codex|openclaw|hermes","host_conversation_id"?:str}` → output `tutor schema boot_result`.
- `progress` input → `tutor schema progress_request` → output `tutor schema progress_report`.
- `lesson start` input: `{"session_id":"sess_...","candidate":{...}}`; `candidate` → `tutor schema lesson_exercise`.
- `checkpoint` input → `tutor schema checkpoint`. Required: `session_id`, `modality`, `step_kind`, `summary`. With a prompt id, set `state.prompt_ref`, not only the top-level `prompt_ref`. `state` also takes `step_index`, `total_steps`, `modality_hint`, `labels` (≤16).
- `lesson record` input (`TextModalityRecordInput`) → `tutor schema text_modality_record`; `candidate_feedback` → `tutor schema feedback_envelope`.
- `render feedback` input → `tutor schema feedback_envelope`.
