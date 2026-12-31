---
type: Reference
title: Install lingo-loop for Codex
description: How to set up the teacher in Codex, what Codex asks, its limits, and how to remove it.
timestamp: 2026-12-31
---

# Install lingo-loop for Codex

Last checked against Codex 0.180.0.

## Before you start

- Python 3.12 or newer and [`uv`](https://docs.astral.sh/uv/).
- Codex, installed and signed in.

## Install

The new teacher is not in a release yet. Install it from source:

```bash
uv tool install "git+https://github.com/artemVeduta/lingo-loop"
tutor init --provider codex --yes
```

`tutor init` without flags shows a menu of the apps and asks before it writes. It writes
`AGENTS.md`, `.codex/hooks.json` and `.codex/config.toml` in the learner folder
`~/lingo-loop`. It does not change your own settings of Codex, and it selects no model and no
effort. To use another folder, see [configuration](/configuration.md).

## From version 0.1

`tutor init` removes the unchanged files of version 0.1. See
[From version 0.1](/install/index.md#from-version-01). The plugin list of the app is a step for
you: if the plugin `language-tutor` of version 0.1 is there, remove it.

## Start a lesson

```bash
cd ~/lingo-loop && codex
```

Then write anything, for example: hi

## What Codex asks

1. It asks if you trust the folder: answer yes to trust the folder.
2. It asks you to review the hooks: trust the hooks, all three.

Codex asks both again when the learner folder has a new path, and only about the hooks when the
program `tutor` has one.
`tutor doctor` asks Codex for this trust, with no call of a model.

## Limits

- Codex keeps its shell, with a read-only sandbox. The model can read files, also outside the
  learner folder. Web search is off.
- Codex also reads your global rules file (`AGENTS.md` or `AGENTS.override.md` in the folder of
  Codex), and no setting of the folder stops this. `tutor doctor` names the file.
- The teaching text is tested only with `claude-sonnet-5-6` in Claude Code.
- One message and one reply are tested with a real model in `codex exec`, with no trust
  questions. The trust questions, the list of tools and a compaction are not tested with a real
  Codex.

## Check

```bash
tutor doctor
```

For a fault, see [troubleshooting](/troubleshooting.md).

## Remove the teacher

Close your lessons first.

```bash
rm -r ~/lingo-loop/AGENTS.md ~/lingo-loop/.codex
```

While you keep `tutor`, `tutor doctor` names the removed files, and
`tutor init --provider codex` makes them again. To remove the program too, run
`uv tool uninstall lingo-loop`. Your memory stays. To delete it, see [privacy](/privacy.md).

Codex keeps its own sessions and its trust entries. Remove them with the tools of Codex.
