---
type: Glossary
title: State text
description: The plain text that tells the model what the memory knows about the learner now.
timestamp: 2026-12-31
tags: [teacher, memory]
---

# State text

The **state text** is what a hook gives the model: the day, the last exchange, the messages
that are not checked, the [items](/glossary/item.md) that return, are open or became learned
lately, and the facts. Its first line says that it replaces each
older state. It has a length limit, and it has no id.

The code is `src/lingo_loop/memory/state_text.py`.
