---
type: Reference
title: Configuration
description: The learner folder, the settings in the chat, and the variables that the teacher reads.
timestamp: 2026-12-31
---

# Configuration

## The teacher

You change the teacher in the chat, with a sentence: your native language, your target level,
your time zone, and if you want fewer or more corrections. It has no configuration file.

For the [Orca bot](/install/bot.md), you also tell it in the chat at which hour it writes
first, or that it must not write first. A city or a local time that you tell sets the time zone.
When "don't write to me" is the first message of a new chat, it is stored with your next
message.

| Variable | Effect |
|---|---|
| `LINGO_LOOP_HOME` | The learner folder. The default is `~/lingo-loop`. |
| `CLAUDE_CONFIG_DIR` | The settings folder of Claude Code. `tutor init` excludes its global rules from the learner folder, and the import reads its history there. The default is `~/.claude`. |
| `CODEX_HOME` | The folder of Codex. The import reads its history there, and the teacher reads the AI provider and names your global rules file. The default is `~/.codex`. |
| `HERMES_HOME` | The folder of Hermes. The profile of the teacher is in it, and the import reads the history there. It can also name one profile. The default is `~/.hermes`. |
| `XDG_DATA_HOME` | The data folder that has the history of OpenCode, for the import. The default is `~/.local/share`. |
| `OPENCLAW_HOME` | The home folder of OpenClaw. The profile of the teacher is below it, and the import reads the history there. The default is your home folder. |
| `OPENCLAW_STATE_DIR` | It takes the place of the own profile of the teacher in OpenClaw. Do not set it for the teacher: `tutor init` does not set up OpenClaw with it. |
| `OPENCLAW_CONFIG_PATH` | It takes the place of the config of the own profile in OpenClaw. Do not set it for the teacher: `tutor init` does not set up OpenClaw with it. |
| `LANGUAGE_TUTOR_HOME`, `XDG_CONFIG_HOME`, `XDG_STATE_HOME` | Where version 0.1 kept its data, also with `XDG_DATA_HOME`. `tutor init` and `tutor move` find the old history there. See [the data of version 0.1](/privacy.md#data-of-version-01). |

`tutor init` writes the files of Claude Code and Codex in the learner folder, and those of
Hermes and OpenClaw in their own profile `english-teacher`. Only the settings of Claude Code and
of the bot select a model and an effort. Do not edit the made files: `tutor init` makes them
again, and keeps your changed file with the ending `.old`. In `config.yaml` of Hermes and
`openclaw.json` of OpenClaw it sets only the keys of the teacher, and your other keys stay. The
files of the bot are in the folder of the bot, and `tutor bot install` writes them. The limits and
word counts are in `src/lingo_loop/memory/numbers.py`.