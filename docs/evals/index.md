# Evals

This subsystem measures the quality of a language lesson. It gives proof that a teacher does
what a case asks, on an invented learner and invented sentences. It is outside the wheel.

A case is one message of a learner, with an invented history, free checks that code decides,
and yes-or-no questions that a judge model answers. The judge runs only after the free
checks pass. A flow is a result that spans more than one message.

The questions of a case ask about its content. All cases also share one set of quality
questions (`shared_questions` in `evals/case_file.py`). They ask about voice, pull (an end that
the learner wants to answer) and truth. They also ask about the explanation of a correction,
but not in a case with `explains: false`. The judge answers both sets in one call.

A no of the judge needs a fault that it can name. A usual simplification that does not mislead
a B1 learner is true. A false statement can also be about another language or about the meaning
of a sentence. A labelled reply is good, or it is a near miss with one planned fault. A
near miss names the question that must fail, and it counts as right only when the judge says no
to that question.

## Flows and the model learner

A flow is a sheet for a model learner (`evals/flows/`, `evals/flow_file.py`) with the same
kinds of checks and questions as a case. The model learner (`evals/learner.py`) has no tools,
writes only from its sheet and the chat, and never sees the checks. A flow has many chats of
many turns, and only the new teacher runs flows.

A step of a flow is a message, or an event: a new chat, a compaction, a memory that cannot be
written, or an opener run. A step can also store an opener of another chat with no paid run.

A history with `in_bot` runs in a bot folder. The adapter runs the real `tutor bot install`
with an invented home folder and an invented Orca, and starts the model in the bot folder with
`SOUL.md` added to the system prompt, as Orca does. See `evals/products/new.py`.

## Commands

Start each one with `uv run python -m evals`.

- `run --product old NAME...` - run the named cases (paid).
- `run --product new NAME...` - run the named cases and flows with the new teacher (paid).
- `run --product old --baseline` - run each case, and each flow that costs nothing, with no
  current `green` or `red` result (paid). This is the only way to run an unseen case.
  `--baseline` with `--product new` is refused, because it would start the unseen cases before
  the final check.
- `judge-check` - let the judge decide each labelled reply (paid). `run` starts no job until
  the newest check is `green` for the current judge and labels.
- `final [NAME...]` - run the final check of the new teacher (paid). See below.
- `pairs FOLDER` - write unlabelled pairs of replies (free). See below.
- `report` - show each state, the results of the final check, the trust of the judge, the money
  and the price estimate (free).

## Final check

`final` decides if the new teacher passes, from the reply files of its own runs. It takes all
cases, also the unseen ones, and all flows, or only the names that you give. It starts no run
until the judge is trusted. Each case runs three times and each flow runs one time. A run that
already has a reply file for the current teaching text and the current sheet is not paid again.

The result of a name is `green`, `red` or `not proved`, which means that a run is missing.

- A case is `green` when no run has a failed free check and each question of the judge passes in
  two of the three runs or more.
- In the case `meaning-reversing-error`, each own question of the case must pass in each run.
- A flow is `green` when its run has no failed free check and each of its questions passes.

The command ends with no error only when each name is `green`. `evals/final_check.py` has the
rule.

## Pairs

`pairs` lets the owner compare the two teachers without a label. It writes `pairs.md` with ten
pairs of replies and `key.md`, which says which teacher wrote each one. It uses the saved reply
of the old product and the first run of the final check, when both are current. A pair can come
from an unseen case, so only the owner reads these files. The command refuses a folder that git
tracks, a folder in which one of the two files is there, and fewer than ten current pairs.

## Homes

- `evals/harness.py` - the jobs, the money rule and the check of the judge.
- `evals/__main__.py` - the commands.
- `evals/settings.py` - models, limits and paths.
- `evals/case_file.py`, `evals/checks.py`, `evals/judge.py` - the case form with the shared
  questions, the free checks and the judge.
- `evals/flow_file.py`, `evals/learner.py`, `evals/flows/` - the flows and the model learner.
- `evals/claude_code.py` - the one part that starts Claude Code.
- `evals/products/` - one adapter for each product.
- `evals/ledger.py`, `evals/ledger.jsonl` - the public cost ledger.
- `evals/saved_reply.py` - the reply files, with private data replaced.
- `evals/final_check.py`, `evals/pairs.py` - the final check and the pairs.
- `evals/cases/`, `evals/replies/`, `evals/labelled/` - cases, saved replies and labelled
  replies. A saved reply is the one of the last `green` or `red` run of its case. The folder
  `replies/final/` has the replies of the final check.
- `evals/unseen/` - the unseen cases and their replies. `evals/unseen/runs/` has the raw output
  of these cases, and git ignores it.
- `evals/runs/` - the raw output of each other run. Git ignores it, and it can hold private
  text.

## Operations of a product

The evals see a teacher through three operations (`evals/products/contract.py`):

- prepare a learner folder from an invented history;
- send one message of the learner;
- read the stored facts.

The harness has one adapter for the old product and one for the new teacher
(`evals/products/`). The adapter of the new teacher makes the folder with the real
`tutor init`, and it gives the invented history to the memory with the same calls that the
hook and the tools use. For a history with explanations, the adapter also sets the sign that
the teacher [explained](/glossary/item.md) the form.

A case can give found messages for an import. The adapter writes them as an invented history of
Claude Code in the case folder, and it stores the offer of the import as the last reply of the
teacher. `tutor init` and the tool server of a case get the folders of all message sources inside
the case folder, so that no run reads a real history.

The old product is version 0.1. Its adapter installs it from a fixed commit (`OLD_COMMIT` in
`evals/products/old.py`), so it stays the same while the repo changes, and a clone needs the
full history of git.

The old product gets one more host line, which keeps each Bash call to plain `tutor`
commands, because Claude Code refuses all others and the run is then invalid.

The stored facts have this shape:

- messages: text and state;
- mistakes: quote, better form, and pattern or tag;
- right uses, words, facts and offers: lists of text;
- levels: name to level.

## Money

All paid runs together stay inside 25 USD. Each result adds one line to the ledger. A job
starts only when its reserve fits in the open money. A run that breaks, or that reports no
cost, counts the most that it could cost. The ledger never shows less than the real spend.
The reserve and the estimate follow only measured costs. After a stopped run, the command
starts no more paid jobs and names each of them as not proved.

Real prices on 2026-12-31: one run of an old case costs about 0.06 USD, and one judge call
costs about 0.01 USD. `report` gives the estimate for the work that is left.

## Unseen cases

An unseen case shows if work on the lesson text also helps a case that nobody worked on. Do
not open the folder or print text from it. A command shows only its name and its result. Its
ledger note holds no text of the case or of the reply.

## States

- `green`, `red` - the reply passes or fails the checks and the judge.
- `guard` - the old product passes the case. The case then guards against a loss.
- `stale` - the lesson text, the case file, a shared question of the case, or the text or the
  model of the judge changed after the result.
- `invalid` - the run does not count, because of a denied tool call or a bad judge answer.
- `stopped` - the run did not end, for example at a time limit, an interrupt, or a
  SIGTERM or SIGHUP signal.
- `not run` - the ledger has no result.
