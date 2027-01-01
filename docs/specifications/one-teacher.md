---
type: Specification
title: The one teacher
description: The parts of the new package, its three seams, and the owner of each seam.
timestamp: 2026-12-31
tags: [teacher, architecture, seams]
---

# The one teacher

The product is the package `src/lingo_loop/`. The decisions
[One teacher with a quiet memory](/decisions/one-teacher-with-quiet-memory.md) and
[A new memory file](/decisions/new-memory-file.md) govern it.

## Parts

| Part | What it owns |
|---|---|
| `memory/` | The memory file: filter, patterns, names, the calls, the import, the schedule of the items, the facts, the openers (`openers.py`), the state text and the numbers |
| `hook.py`, `commands/hook.py` | One hook event: its time limit and its status line |
| `commands/nudge.py` | The check before the bot writes first |
| `tool_server.py` | The four tools over MCP |
| `host_commands.py` | The calls of the programs of a host, each with a time limit |
| `teaching/` | The teaching text and the fixed sentences |
| `hosts/` | For each host: the readers of its hook input and of its history, and the files that it needs. `hosts/orca/` has the reader and the setup of a bot. OpenCode has only the history reader |
| `message_sources.py` | The message sources of an import, and the rules of what they leave out |
| `installation.py` | The plan and the write of all made files and configs |
| `host_config.py` | Our keys in a config file that the host and the person also write |
| `old_history.py` | The reader of the history of version 0.1 |
| `old_skills.py`, `old_skills.json` | The files that version 0.1 installed: the hash of each released file, the search and the removal |
| `doctor.py` | The list of checks |
| `folders.py` | The folder of each app: its variable, and its usual place |
| `terminal/`, `commands/`, `cli.py` | The commands for a person. `commands/plan.py` has the steps that `tutor init` and `tutor bot install` share |

A part uses only the parts before it in the order of `tests/lingo_loop/test_layers.py`, which
fails on a wrong direction.

## Seam 1: hosts and the hook command

Owner: `hook.py` with the memory core. There are three events.

| Event | When | Effect |
|---|---|---|
| `start` | A chat starts, continues, is cleared or was compacted | Prints the learner state. In a bot, only for a chat that has a message of the learner or an opener run |
| `message` | Before the model reads a message | Saves the message; prints a new state only when the state in this chat is old |
| `reply` | After the last text of the teacher | Saves that text; prints nothing |

The reader of a host (`events.py` in its folder) changes the JSON of the host into one
event form, which also names the AI provider when the host knows it. Claude Code and Codex call
`tutor hook` from their hooks. In Hermes and OpenClaw a plugin of ours (`plugin/` in the folder
of the host) calls it, and `hosts/plugin_events.py` reads the one form of both plugins, which
also names the channel. In these two hosts, `start` comes only after a compaction. The plugin
does not use its output, and the next message gets the new state. A message of Hermes that
starts with a bracket is stored as `unknown_form`, because Hermes puts its own notes there, and
the import leaves such a text out.

A failed hook ends with no error, so that the message of the learner goes to the model. A failed
`start` or `message` prints one status line, and a failed `reply` prints nothing. In a bot chat that got no learner state yet, the learner state comes after the status line when
the message cannot be saved but the memory can be read.
The kinds `other` and `stranger` get no status line. A failed run of the kind `opener` prints the
line `NO_OPENER` of `memory/events.py` in its place, so that no opener goes out that
`tutor nudge check` cannot see.

The reader of a bot (`hosts/orca/events.py`) gives each message event one kind:

| Kind | Effect of `message` |
|---|---|
| `learner` | As in the table above |
| `opener` | A run of the timer: saves no message, gives the state, and the next reply is stored as an [opener](/glossary/opener.md) |
| `nobody` | A text that continues a turn, such as a retry or a restart of Orca: saves and prints nothing, and the turn stays |
| `other` | A turn that is not of the lesson, such as another automation run, a background update or agent mail: saves no message, prints nothing, and its reply is not stored |
| `stranger` | Another person: saves no message, prints the line `NOT_OWNER` of `memory/events.py`, and the reply is not stored |

## The check before an opener

The automation of the bot runs `tutor nudge check`, which only reads. It ends with 0 when an
opener can go out, with 1 when not, and with 2 when it cannot read the memory. Orca starts the
model only after 0. The rules are in `memory/openers.py`.

## Seam 2: the model and the tool server

Owner: `tool_server.py`, which the host starts as `tutor mcp --host <host>`. The tools are
`remember`, `recall`, `forget` and `import_messages`. `memory/calls.py` has their input. No answer
has an id, a path or a traceback. `recall` gives the learner state, the progress of the learner, the
level of each skill, what the memory knows about the learner, or the next batch of imported
messages. The host argument of the server selects the reader that gives the AI provider, and
`memory/providers.py` names its company. `import_messages` counts or imports the typed messages that
`message_sources.py` finds, and `tutor init` stores the count of each source. The count and the
import use the same rules: `message_sources.py` leaves out the prompts of programs,
`memory/imports.py` leaves out a text with mostly letters that are not Latin, and
`memory/drafts.py` keeps only the newest version of a message that was edited and sent again. A
version is in the same source, less than 24 hours and only a few messages later, and has the
same start or almost the same text. A forgotten newest version also keeps its older versions out.
When the terminal history of Claude Code marks a paste, its reader leaves out the version of the
transcript, which has the full paste. The learner state
names the AI provider and permits each offer only when `memory/state_text.py` finds its facts. The
tool server does not know its chat, so in a bot, in Hermes and in OpenClaw the learner state of
`recall` names no channel and permits no import offer.

A host does not give all variables of the person to a tool server. So `tutor init` writes each
variable that moves the folder of an app into the entry of the server, and an import finds the
history there.

## Seam 3: the memory of all hosts

Owner: the memory core. Callers use only what `memory/__init__.py` gives. All hosts that use
one learner folder see the same messages and mistakes.

## Teaching text

`teaching/teacher.md` is the one source. `teaching/__init__.py` fills in the numbers of
`memory/numbers.py` and the sentences of `teaching/fixed_copy.toml`. `tutor init` writes the
result into the file that each host reads: the agent file of Claude Code, `AGENTS.md` for Codex,
and `SOUL.md` in the profile of Hermes or OpenClaw. For a bot, `tutor bot install` writes it
into `SOUL.md`.

## Made files

Claude Code and Codex read their made files in the learner folder. Hermes and OpenClaw read
them in their profile `english-teacher`, with a copy of our plugin. Before the files,
`HostSetup.prepare` makes what must be there: Hermes makes its own profile, because it takes
each folder that is there as a profile. When that command is stopped, the new folder is removed,
because the profile can have no key. OpenClaw gets a private profile folder, and a folder that
is there does not change. The other hosts need nothing. That profile is below `OPENCLAW_HOME`
when it is set. With `OPENCLAW_STATE_DIR` or `OPENCLAW_CONFIG_PATH`, OpenClaw has no own
profile, so `tutor init` does not set it up.

`tutor init` records each file that it makes in `made-files.json`. It does not replace a file
that is not in the list. A made file that a person changed is made again, and the changed file
stays beside it with the ending `.old`. `tutor doctor` checks a host only when `made-files.json`
has one of its files, and it uses the same plan to find a difference. A host that cannot give
its files is also checked, so that the fault has a line. `tutor bot install` also replaces a
file in the folder of the bot that is not in the list, after a yes, and keeps the old text in
the same way. The automation and the model of the bot are no files: the setup of
`hosts/orca/setup.py` sets them after the files.

## Files of version 0.1

`tutor init` looks for them in the folders of all four apps, puts them in its plan and removes
them as its last step, so that a fault before it removes nothing. It removes only a file that is
byte for byte a file that a release wrote. On Windows, the line ends can be CRLF or LF. A folder
that cannot be opened gives one line. See [the command](/cli/index.md).

## Configs of a host

A config is a file that the host and the person also write: `config.yaml` of the Hermes profile
and `openclaw.json` of the OpenClaw profile. The `.codex/config.toml` of the learner folder is a
made file. `tutor init` sets only the keys of the teacher in a config, so a config is not in
`made-files.json` and gets no `.old` copy. The plan reads each config, and the write reads it again.
The file keeps its mode and its symbolic link. A config that cannot be read stops only its host.
`tutor doctor` names each different key.