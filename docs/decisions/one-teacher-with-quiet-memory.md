---
type: Decision
title: One teacher with a quiet memory
description: One teacher in one chat replaces the lesson skills, and hooks and four tools keep its memory.
timestamp: 2026-12-31
tags: [teacher, hooks, tools]
---

# One teacher with a quiet memory

## Context

The first product was a set of skills. Each skill told the model which `tutor` commands to
run. The learner had to select a flow. The lesson led nowhere, the explanations read like a
form, and the learner saw the machine. The first real use stopped after two lessons.

## Decision

- The learner opens one chat and writes anything. The teacher leads, finds mistakes, explains
  them and remembers. The learner selects no mode and manages no memory.
- The teaching text is the main agent of the learner folder, so a compaction of the chat cannot
  remove it. One source text makes the file of each host.
- Hooks save each message of the learner before the model reads it, save the last replies of
  the teacher, and give the model the learner state.
- The model has four tools and no other tool. In a usual turn it makes at most one small call
  before its reply. The first reply needs no call.
- Code decides each date, step and state. The model reports only what the learner wrote.
- A failure of the memory never stops the lesson.

This replaces the rule that no package needs a hook. The made settings of the learner folder
have the hooks of the teacher. The hooks are not in the old shipped packages.

## Alternatives

- **Keep the skills and improve their text.** Rejected: the skills are the cause. Each one
  turns a lesson into a list of command calls.
- **No hooks, and the model saves each message itself.** Rejected: the model can forget the
  call, and a closed window then loses the message.
- **A call after the reply.** Rejected: in Claude Code it gives a second text in the chat.

## Consequences

- A host is supported only when it can run the hooks and the tools.
- The learner must trust the learner folder, because the hooks run there.
- The old skills and commands stay until a later part of the rebuild removes them.
- See [the specification of the teacher](/specifications/one-teacher.md).

# Amendments

<!-- Append dated entries; never rewrite the decision above. -->

## 2026-12-31 - The old skills are removed

The skills and commands of version 0.1 are gone. `tutor init` removes the files that version 0.1
installed and that nobody changed (`src/lingo_loop/old_skills.py`).
