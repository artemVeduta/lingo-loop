---
type: Reference
title: Install lingo-loop for Claude Code
description: How to set up the teacher in Claude Code, what you see in a lesson, its limits, and how to remove it.
timestamp: 2026-12-31
---

# Install lingo-loop for Claude Code

Last checked against Claude Code 2.1.358.

## Before you start

- Python 3.12 or newer and [`uv`](https://docs.astral.sh/uv/).
- [Claude Code](https://docs.claude.com/claude-code), installed and signed in.

## Install

The new teacher is not in a release yet. Install it from source:

```bash
uv tool install "git+https://github.com/artemVeduta/lingo-loop"
tutor init
```

`tutor init` shows the apps that it can set up. Up and Down move, Space selects, Enter
continues, and Esc or Ctrl-C stops with no change. Then it shows the files that it will write,
and it asks before it writes them. Without a menu, for scripts and screen readers:

```bash
tutor init --provider claude_code --yes
```

`tutor init` also counts the messages that you typed to Claude Code, Codex, OpenCode, Hermes and
OpenClaw, and it keeps only the numbers. With many old messages this can take some seconds
longer. The teacher can then offer an import, and it imports nothing without your yes. See
[privacy](../privacy.md).

The learner folder is `~/lingo-loop`. To use another folder, set `LINGO_LOOP_HOME` when you run
`tutor init`, `tutor bot install`, `tutor doctor` and `tutor move`.

## Start a lesson

```bash
cd ~/lingo-loop && claude
```

Then write anything, for example: hi

## What Claude Code asks

- At the first start in this folder it asks if you trust the folder. The selection starts on
  "No, exit". Select "Yes, I trust this folder". The hooks and the tools of the teacher run
  only in a trusted folder.
- A Claude Code that never ran before also asks its own first questions, such as the text
  style and the sign-in.
- It asks no permission for a memory call, because `tutor init` permits the four tools.
- The lesson starts in the normal permission mode, which Claude Code shows as `manual mode on`,
  also when your user settings select another mode.

## What you see of the memory

- A memory call shows as one short closed row: `Called tutor`. It has no mistake list.
- When you open the details (Ctrl-O), you see the complete call with the label
  `Remembering this`, with your mistakes and the answer of the memory. Claude Code cannot hide
  this.
- `/mcp` shows the tool server `tutor` and its four tools.
- The hooks print nothing that you see.

## Limits

- A plugin that you install after `tutor init` is on in the learner folder, and it can change
  the teacher. `tutor doctor` names it, and `tutor init` turns it off there.
- Hooks in your user settings run in the learner folder too. `tutor` cannot turn them off.
- `tutor init` turns off your global rules, the rules of the folders above the learner folder,
  the automatic memory and the suggested answers in the learner folder only.
- Claude Code keeps its own transcript of each chat. See [privacy](../privacy.md).
- Do not use one learner folder from your computer and from a container of Docker Desktop on
  macOS or Windows. The memory file is safe only when all programs run on one system kernel. A
  container on Linux with a local mount is safe.
- After you move the learner folder, give its new path to `tutor init`, for example
  `LINGO_LOOP_HOME=~/english tutor init`. Set `LINGO_LOOP_HOME` for each later `tutor` command
  too, else `tutor` uses `~/lingo-loop`.
- After you install `lingo-loop` again in another place, run `tutor init` again.

## From version 0.1

When you used version 0.1, `tutor init` names the command that copies your history:

```bash
tutor move ~/old-tutor-folder
```

`tutor init` removes the unchanged files of version 0.1, also the old skills. See
[From version 0.1](/install/index.md#from-version-01). The plugin list of the app is a step for
you: if the plugin `language-tutor` of version 0.1 is there, remove it.

## Check

```bash
tutor doctor
```

For a fault, see [troubleshooting](../troubleshooting.md).

## Remove the teacher

Close your lessons first. When you have an [Orca bot](/install/bot.md) for the teacher, remove it
first, because it uses the same program and memory.

To remove the teacher and keep what it remembers:

```bash
rm -r ~/lingo-loop/.claude ~/lingo-loop/.mcp.json
uv tool uninstall lingo-loop
```

To remove also all that it remembers, delete the folder. You cannot get it back:

```bash
rm -r ~/lingo-loop
```

Claude Code keeps its transcripts and its trust entry for the folder. Remove them with the
tools of Claude Code.
