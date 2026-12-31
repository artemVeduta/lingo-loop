---
type: Glossary
title: Opener
description: A text that the bot writes first, with no message of the learner before it.
timestamp: 2026-12-31
tags: [teacher, memory]
---

# Opener

An **opener** is a text that the bot writes first. A timer starts it, and it is not a reply to
a [message](/glossary/message.md). It is unanswered until the learner writes a message in any
app. The [state text](/glossary/state-text.md) shows the newest unanswered one, so that the
teacher goes on with its subject.

The memory decides if an opener goes out: `src/lingo_loop/memory/openers.py`. A run counts from its
start, also when its text cannot be stored, so that no second opener goes out on that day.

Used in: [the one teacher](/specifications/one-teacher.md) and
[the bot setup](/install/bot.md).
