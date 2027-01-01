---
type: Glossary
title: Item
description: "One thing that the teacher follows over time: a pattern or a saved word."
timestamp: 2026-12-31
tags: [teacher, memory]
---

# Item

An **item** is a [pattern](/glossary/pattern.md) or a [saved word](/glossary/saved-word.md). Both
are followed in the same way: each place that needs the form is a [use](/glossary/use.md) of
the item. See the table `items` in the structure steps, `src/lingo_loop/memory/steps/`.

A saved word, and a pattern with a wrong use, is **open** until it is learned. An open item
**returns** when its day comes. A **learned** item is one that the learner now uses right with no
help. The file does not store these states: `src/lingo_loop/memory/schedule.py` computes them
from the [unaided](/glossary/unaided.md) uses.

The sign **explained** says that the teacher explained the form of the item. The
[state text](/glossary/state-text.md) shows it, and the teacher points at a form only when it
knows that it explained it.
