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

In the bot, only the words of the person are a message. A run that a timer or Orca started, and
a text of another person, give no message. There is one exception, `unknown_form` below. See
`src/lingo_loop/hosts/orca/events.py`.

An imported message is one that the learner typed to an AI tool before, and that an import
stored after a yes. It has a batch, in which the teacher reads it. It does not make the learner a
returning learner.

A forgotten message has no text. One that the learner named, or whose story the learner named,
keeps a fingerprint of the text, unless it is very short, so that no import brings it back.
"Forget the messages you imported" removes them with no fingerprint. See
`src/lingo_loop/memory/forget.py`.

A message is `unchecked` until the teacher names it in a call. It is `not_evidence` when it
has no English of the learner; a call can name it for a fact, a word or a level, but no mistake or
right use comes from it. It is `unknown_form` when the host sent it in a wrapper that the
reader of the host does not know. The complete input is then stored, with the words of the host.
The learner typed perhaps a part of it, and the reader cannot tell which, so nothing comes from it
and it is never a yes; `tutor doctor` counts these messages. See [mistake](/glossary/mistake.md) and
`src/lingo_loop/memory/events.py`.
