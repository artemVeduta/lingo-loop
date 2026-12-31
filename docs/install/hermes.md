---
type: Reference
title: Install lingo-loop for Hermes
description: How to set up the teacher in a profile of Hermes, its limits, and how to remove it.
timestamp: 2026-12-31
---

# Install lingo-loop for Hermes

Last checked against Hermes Agent v1.1.2.

## Before you start

- Python 3.12 or newer and [`uv`](https://docs.astral.sh/uv/).
- Hermes, with a model and its key set in your default profile. The profile of the teacher gets
  them from there when `tutor init` makes it.

## Install

The new teacher is not in a release yet. Install it from source:

```bash
uv tool install "git+https://github.com/artemVeduta/lingo-loop"
tutor init --provider hermes --yes
```

`tutor init` can need more than 30 seconds, because Hermes installs its own plugins in a new
profile.

The teacher gets its own profile, `english-teacher`, and your other profiles stay as they are.
`tutor init` makes it below `~/.hermes/profiles/`, or below `HERMES_HOME`. There it writes
`SOUL.md`, the plugin `plugins/lingo-loop/`, the empty folder `workspace/` and the settings of
the teacher in `config.yaml`. It selects no model and no effort.

## From version 0.1

`tutor init` removes the unchanged files of version 0.1. See
[From version 0.1](/install/index.md#from-version-01). The plugin list of the app is a step for
you, and so is the list of profiles of Hermes: if the profile `language-tutor` or `lingo-loop` of
version 0.1 is there, remove it.

## Start a lesson

```bash
hermes -p english-teacher --in ~/.hermes/profiles/english-teacher/workspace chat
```

`tutor init` prints this command with your path. `--in` is necessary: Hermes puts the rules
files of its start folder into the prompt, and this folder is empty. Then write anything, for
example: hi

Before the first chat, Hermes can ask if it can share usage data. `tutor` does not answer this
for you.

The profile has only the four tools of the teacher.

## Telegram

You can connect Telegram to this profile in Hermes. Telegram is tested only with a saved input.
Connect it only for yourself. Connect no group: the teacher saves each message as yours.

## Limits

- The teaching text is tested only with `claude-sonnet-5-6` in Claude Code.
- A reply of a real model in Hermes is not tested.
- A tool call of a model is not tested in Hermes.
- A background process of Hermes can stay for some minutes after the last chat, and it can
  keep an old copy of the plugin. After an update of `lingo-loop` and `tutor init`, end this
  process or wait until it ends.

## Check

```bash
tutor doctor
```

For a fault, see [troubleshooting](/troubleshooting.md).

## Remove the teacher

Close your lessons first. To remove the complete profile, with its chats, its settings and its
copy of the key:

```bash
rm -r ~/.hermes/profiles/english-teacher
```

To keep the profile, delete `SOUL.md` and `plugins/lingo-loop/` in it. In its `config.yaml`,
remove `mcp_servers.tutor`, `plugins.entries.lingo-loop` and `lingo-loop` in `plugins.enabled`.
Also remove `platform_toolsets.cli`, `platform_toolsets.telegram` and
`agent.disabled_toolsets`, else the profile has no other tools. The other keys stay.
`src/lingo_loop/hosts/hermes/setup.py` has each key that `tutor init` sets.

While you keep `tutor`, `tutor doctor` can name the removed files, and
`tutor init --provider hermes` makes them again. To remove the program too, run
`uv tool uninstall lingo-loop`. Your memory stays. To delete it, see [privacy](/privacy.md).
