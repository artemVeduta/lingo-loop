---
type: Reference
title: Maintainer guide
description: The setup, the full check, the evals and the release of lingo-loop for maintainers.
timestamp: 2026-12-31
---

# Maintainer guide

## Setup

You need Python 3.12 or newer and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync --all-extras --dev
```

## Full check

```bash
uv run ruff check .
uv run pyright
uv run pytest
npm run docs:validate
```

`.github/workflows/ci.yml` runs the first three and also guards the words of the public docs.

## Where each part is

[The one teacher](/specifications/one-teacher.md) names each part of `src/lingo_loop/` and its
owner. The evals are in `evals/`, outside the wheel.

## Evals

[The evals page](/evals/index.md) has the rules. Start each command with `uv run python -m evals`.

| Command | What it does | Money |
|---|---|---|
| `run` | Runs named cases and flows of one product, or the baseline of the old product | paid |
| `final` | Runs the final check of the new teacher | paid |
| `pairs FOLDER` | Writes unlabelled pairs of replies of the old and the new teacher | free |
| `judge-check` | Checks the judge with the labelled replies | paid |
| `report` | Shows the results, the money and the price estimate | free |

- **Money rule.** All paid runs together stay inside the limit `LIMIT_USD` of
  `evals/settings.py`, and `evals/ledger.jsonl` records each result. Run `report` before a paid
  command.
- **Unseen cases.** Do not open `evals/unseen/`, and do not print a text from it. A command shows
  only the name and the result of an unseen case.
- **The old product.** The evals install version 0.1 from a fixed commit, so a clone needs the
  full history of git.

## Release

See [RELEASING.md](../../RELEASING.md).
