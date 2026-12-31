---
type: Reference
title: Install lingo-loop for OpenClaw
description: How to set up the teacher in a profile of OpenClaw, its limits, and how to remove it.
timestamp: 2026-12-31
---

# Install lingo-loop for OpenClaw

Last checked against OpenClaw 2026.12.23.

## Before you start

- Python 3.12 or newer and [`uv`](https://docs.astral.sh/uv/).
- OpenClaw, and the key of an AI provider for it.

## Install

The new teacher is not in a release yet. Install it from source:

```bash
uv tool install "git+https://github.com/artemVeduta/lingo-loop"
tutor init --provider openclaw --yes
```

The teacher gets its own profile, `english-teacher`, in `~/.openclaw-english-teacher`. Your
default profile stays as it is. When `OPENCLAW_HOME` is set, the profile is in
`.openclaw-english-teacher` below that folder. `OPENCLAW_STATE_DIR` and `OPENCLAW_CONFIG_PATH`
must not be set for the teacher, because each one takes the place of its profile.

`tutor init` writes the teaching text `workspace/SOUL.md`, the plugin folder
`lingo-loop-plugin/` and the settings of the teacher in `openclaw.json`. It selects no model and
no effort.

The new profile has no model. Set it one time:

```bash
openclaw --profile english-teacher configure
```

## From version 0.1

`tutor init` removes the unchanged files of version 0.1. See
[From version 0.1](/install/index.md#from-version-01). The plugin list of the app is a step for
you: if the plugin `language-tutor` of version 0.1 is there, remove it.

## Start a lesson

```bash
openclaw --profile english-teacher chat
```

Then write anything, for example: hi

The teacher has only its four tools. OpenClaw adds some rules of its own to the prompt.

## Telegram

You can connect Telegram to this profile in OpenClaw. Telegram is tested only with a saved
input. Connect it only for yourself. Connect no group: the teacher saves each message of a
person as yours.

## Limits

- The teaching text is tested only with `claude-sonnet-5-6` in Claude Code.
- A reply of a real model in OpenClaw is not tested.
- A tool call of a model is not tested in OpenClaw.
- `/compact` is not available in the local chat, which is the start command above. The
  automatic compaction of the local chat is not tested.

## Check

```bash
tutor doctor
```

For a fault, see [troubleshooting](/troubleshooting.md).

## Remove the teacher

Close your lessons first. To remove the complete profile, with its chats and its settings:

```bash
rm -r ~/.openclaw-english-teacher
```

When `OPENCLAW_HOME` is set, remove `.openclaw-english-teacher` below that folder.

To keep the profile, delete `workspace/SOUL.md` and `lingo-loop-plugin/` in it. In its
`openclaw.json`, remove `mcp.servers.tutor`, `plugins.entries.lingo-loop`, the plugin folder in
`plugins.load.paths`, and `tools.allow`, which permits only the tools of the teacher. The other
keys stay. `src/lingo_loop/hosts/openclaw/setup.py` has each key that `tutor init` sets.

While you keep `tutor`, `tutor doctor` can name the removed files, and
`tutor init --provider openclaw` makes them again. To remove the program too, run
`uv tool uninstall lingo-loop`. Your memory stays. To delete it, see [privacy](/privacy.md).
