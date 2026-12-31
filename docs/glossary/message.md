---
type: Glossary
title: Message
description: One text that the learner typed, imported or moved, as the memory stores it.
timestamp: 2026-12-31
tags: [teacher, memory]
---

# Message

A **message** is one text of the learner. It is saved after the filter and before the model
grades it. A text of the teacher is not a message.

A message is `unchecked` until the teacher names it in a call. It is `not_evidence` when it
has no English of the learner; a call can name it for a fact, a word or a level, but no mistake or
right use comes from it. It is `unknown_form` when the host sent it in a wrapper that the
reader of the host does not know. The learner did not type such a text, so nothing comes from it
and it is never a yes; `tutor doctor` counts these messages. See [mistake](/glossary/mistake.md) and
`src/lingo_loop/memory/events.py`.
