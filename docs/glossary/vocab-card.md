---
type: Glossary
title: Vocab card
description: An SRS vocabulary card that the CLI grades in one step against its accepted answers.
timestamp: 2026-09-26
tags: [vocab, srs, skills]
---

# Vocab card

A **vocab card** is a spaced-repetition item in `vocabulary_items`. Its stored skill is
`vocab`. The CLI grades a card answer in one step with `vocab answer`: it compares the
answer with the card's `accepted_answers` and updates the SRS schedule. There is no
pending state, so `attempt save` rejects the `vocab` skill.

Do not confuse it with a [vocabulary item](/glossary/vocabulary-item.md), which a judge
grades through the save-before-grade path.
