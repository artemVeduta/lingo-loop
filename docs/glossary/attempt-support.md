---
type: Glossary
title: Attempt support
description: Whether a saved attempt was answered without help (`independent`) or with help (`assisted`).
timestamp: 2026-09-26
tags: [assessment, attempts, progress]
---

# Attempt support

**Support** records the help that a learner got before an answer. It is set once, at
`attempt save`, and never changes at grade.

- `independent` — the learner got no help.
- `assisted` — the learner got any help: a hint, a translation, an example, or a new
  explanation.
- `NULL` (reported as `not_recorded`) — an answer saved before support was recorded, or an
  answer from a one-step command. Never count it as independent.

`progress` reports these counts per skill in `skill_evidence`. A skill estimate uses
independent answers only.
