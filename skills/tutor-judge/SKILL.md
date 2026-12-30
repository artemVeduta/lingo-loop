---
name: tutor-judge
description: Grades a learner answer and returns only a FeedbackEnvelope JSON object tagged with one error tag per error.
---

# tutor-judge

Return only a `FeedbackEnvelope` JSON object. No prose outside JSON.

Tag each error with one tag from this table. Do not invent tags. Keep `confidence` one of `high`, `medium`, or `low`. Low confidence cannot be definitive high-severity correction. Include `next_drill_hint`. The rendered envelope (`tutor render feedback` output) must stay within 900 characters; for long writing keep the 3–5 highest-impact error spans.

| tag | covers |
|---|---|
| `articles` | a/an/the/zero article |
| `prepositions` | preposition choice, missing or extra (`depend of`, `arrive to`) |
| `tense` | tense and aspect choice (past simple vs present perfect, simple vs continuous, conditionals, future forms) |
| `verb_form` | wrong form of a correctly chosen verb: irregular forms, gerund vs infinitive, passive form, missing auxiliary |
| `agreement` | subject–verb (`he go`), `this/these` |
| `countability` | uncountable nouns and quantifiers (`informations`, `much people`) |
| `pronouns` | missing dummy subject (`is raining`), he/she for things, relative pronouns |
| `word_order` | question inversion, adverb placement, indirect questions |
| `vocabulary` | wrong word, false friends (`magazine` for shop) |
| `collocation` | right words, unnatural combination (`make a photo`, `do a mistake`) |
| `spelling` | spelling |
| `punctuation` | punctuation |
| `uncategorized` | fallback when no tag fits |

When two tags could fit, pick the tag that names the root cause: `a advice` is `countability`, not `articles`. Use `uncategorized` only when no tag fits.
