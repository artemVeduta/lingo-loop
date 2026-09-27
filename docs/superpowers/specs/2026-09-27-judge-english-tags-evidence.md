# tutor-judge: English Error Tags — Skill Pressure Evidence

- **Date:** 2026-09-27
- **Branch:** `feature/save-before-grade`
- **Skill:** `skills/tutor-judge/SKILL.md` (tag table + root-cause rule)
- **Decision:** [English error tags](../../decisions/english-error-tags.md)

## Method

One fresh subagent read only `skills/tutor-judge/SKILL.md` and
`schemas/feedback_envelope.schema.json`, then graded 8 B2 free-writing answers
from a Ukrainian/Russian-L1 learner of English. Expected tags were set before the run.

## Result

| # | Answer | Expected | Judge tags | Pass |
|---|---|---|---|---|
| 1 | Yesterday I go to office and speak with manager about deadline. | tense, articles | tense ×2, articles ×3 | yes |
| 2 | Can you give me an advice how to prepare to interview? | countability, prepositions, articles | countability, prepositions ×2, articles | yes |
| 3 | I am working in this company since 2021. | tense | tense | yes |
| 4 | Is very cold today, so I stay at home. | pronouns | pronouns, tense | yes |
| 5 | I don't know where is the station. | word_order | word_order | yes |
| 6 | We made a lot of photos … did many mistakes … | collocation | collocation ×2 | yes |
| 7 | My team have much informations about this bug. | countability | countability | yes |
| 8 | I thought about this problem all night, it was hard. | punctuation | punctuation | yes |

- 8/8 pass. Every tag is an `ErrorTag` value; no `uncategorized`.
- Root-cause rule held: `an advice` → `countability`, not `articles` (item 2).
- The judge did not flag BrE `My team have` (item 7), which is correct.
