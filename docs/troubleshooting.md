---
type: Reference
title: Troubleshooting
description: Faults of the teacher, with recovery steps.
timestamp: 2026-12-31
---

# Troubleshooting

## `tutor: command not found`

The folder with the program is not on your `PATH`. Run `uv tool update-shell`, then open a new
terminal.

## The teacher

Start with:

```bash
tutor doctor
```

It gives one line for each check and one action for each fault.

### The teacher says "I can't remember this chat" or "I can't reach my notes"

Run `tutor doctor` and do the action that it names. The lesson continues without the memory.

### A new plugin of Claude Code

Run `tutor init`. It turns the plugin off in the learner folder only.

### `tutor doctor` names the bot

Each line starts with `FAIL`. Do the action below it.

| Line | Cause and action |
|---|---|
| The bot of the teacher is not in Orca. | The bot was deleted. Make it again and run `tutor bot install`, or [remove the bot setup](/install/bot.md). |
| Two bots in Orca have the name of the teacher. | Orca finds a bot by its name, so lingo-loop changes none of them. Give one of them another name in the Orca app, then run `tutor doctor` again. |
| Orca is not on this computer. | Install Orca, then try again. |
| The command `orca-ide` failed. (or `orca`) | Run the command that the action shows, to see the cause. |
| I cannot read the list of bots, automations or runs of Orca. | Update Orca and lingo-loop. |
| The program ... that the teacher starts is not there. | Run `tutor init`. |
| The file ... is not there, or is not as I made it. | Run `tutor init`. A changed file stays with the ending `.old`. |
| Claude Code has a new plugin that can change the teacher. | Run `tutor init`. |
| I cannot read the list of plugins of Claude Code. | Update Claude Code, then run `tutor init`. |
| The bot has no automation, so it cannot write first. | Run `tutor bot install`. |
| The automation of the bot is not as I made it. | Run `tutor bot install`. You also need it after you connect or remove Telegram. |
| The automation of the bot is turned off. | Turn it on in Orca. |
| The last opener run of the bot failed. | Open the automation in the Orca app and correct the cause. A run that Orca skipped for the check, for a computer that was off or for an earlier run is no failure. |

### `tutor doctor` names Codex, Hermes or OpenClaw

| Line | Cause and action |
|---|---|
| Codex, Hermes or OpenClaw is not found on this computer. | Install the app, then run `tutor init`. |
| OpenClaw is not set up, because ... takes (or take) the place of its own profile. | Run `tutor init` without the named variables, as the action shows, and start the lesson in the same way. |
| Codex does not trust the learner folder. | Start `codex` in the learner folder and answer yes to trust the folder. |
| Codex does not trust the hooks of the teacher. | Start `codex` in the learner folder and trust all three hooks. |
| A hook of the teacher is turned off in Codex. | Start `codex` in the learner folder, enter `/hooks`, and turn on all three hooks of the teacher. |
| The trust of Codex could not be checked. | Run `codex` in a terminal to see the cause, then run `tutor doctor` again. Update Codex when it is old. |
| The program ... that the teacher starts is not there. | Run `tutor init`. |
| The file ... is not there, or is not as I made it. | Run `tutor init`. A changed file stays with the ending `.old`. |
| The key ... in ... is not as I set it. | Run `tutor init`. It sets only the keys of the teacher. |
| The file ... cannot be read. | Correct that file, then run `tutor init`. See the next section for `openclaw.json`. |
| ... is not set up, because the file ... is not from lingo-loop. | Move that file to another place, then run `tutor init`. |

The line `Codex also reads your global rules file` is not a fault. See
[the Codex page](/install/codex.md).

### `openclaw.json` has comments

OpenClaw can read a config with comments, and `tutor init` cannot. It says that the file cannot
be read, and it changes nothing of OpenClaw. Remove the comments, and the other forms that are
not strict JSON, then run `tutor init` again.

### Hermes still uses an old plugin

A background process of Hermes can keep an old copy of the plugin of the teacher until it ends.
It ends some minutes after the last chat.

### The bot does not write first

[The bot setup](/install/bot.md) says when it is silent. Each hour, Orca shows one skipped run
when no opener goes out. A check that cannot read the memory shows as the same skip, so run
`tutor doctor`.

### The teacher says "I couldn't open the ... messages, so I skipped them."

The import continues with the other apps. There are two causes:

- The folder or the database of that app is not at its place. When you use the app with another
  folder, set its [variable](/configuration.md), run `tutor init`, and start a new lesson.
- The history is there, but nothing in it can be read. Make sure that your user can read it. A
  new version of the app can also have a format that `lingo-loop` does not know.

### The memory is damaged

Do not delete or move the memory. `tutor doctor` names a copy when there is one. Messages
after that copy are not in it. To restore the copy:

1. Close all lessons.
2. Copy the complete learner folder, so that the damaged file is kept:

   ```bash
   cp -a ~/lingo-loop ~/lingo-loop-damaged
   ```

3. Remove the two log files of the damaged file. They must not stay beside the restored file.

   ```bash
   rm -f ~/lingo-loop/memory.sqlite3-wal ~/lingo-loop/memory.sqlite3-shm
   ```

4. Copy the copy that `tutor doctor` named over the memory:

   ```bash
   cp ~/lingo-loop/backups/NAME-OF-THE-COPY ~/lingo-loop/memory.sqlite3
   ```

5. Run `tutor init`, then `tutor doctor`.

When there is no copy, ask for help in a
[GitHub Discussion](https://github.com/artemVeduta/lingo-loop/discussions). Keep the file.

## Still stuck

Open a [GitHub Discussion](https://github.com/artemVeduta/lingo-loop/discussions) and include the
output of `tutor doctor`, your host and its version, and the OS. Remove private paths first.