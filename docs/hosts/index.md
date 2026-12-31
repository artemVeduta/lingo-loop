# Hosts

A host is the program in which the learner talks with the teacher. The new teacher supports
Claude Code and an Orca bot that runs on it. From Codex and OpenCode it only imports the
messages that the learner typed. The other hosts of the old product come in a later part.

## What a host has

Each host has one folder in `src/lingo_loop/hosts/`. It can have three files: the reader of its
hook input (`events.py`), the reader of its history (`history.py`, with the shared parts in
`hosts/history.py`) and the files that it needs (`setup.py`, with the interface in
`hosts/base.py`). The folders of Codex and OpenCode have only `history.py` now. A host file has
no teaching rule, no number and no database access.

The readers do not read the compressed session files of Codex (`.jsonl.zst`).

In Claude Code the learner folder has the agent file, the settings with the hooks and the
exclusions, and the entry of the tool server. The start command is `claude` in that folder.

In an Orca bot, the folder of the bot has these files, and the teaching text is in `SOUL.md`.

## The notes of Orca

Orca puts its own notes into the hook input of a bot chat. The reader
(`hosts/orca/events.py`) keeps only the words of the person. The note forms follow Orca 1.4.326.
A message with a form that the reader does not know is stored as `unknown_form`, and
`tutor doctor` counts it.

## Proved in Claude Code 2.1.358

- `claudeMdExcludes` with `<config>/CLAUDE.md` and `<config>/rules/**` keeps the global rules
  of the person out of the learner folder.
- `claudeMdExcludes` also keeps out `CLAUDE.local.md`, `.claude/CLAUDE.md` and
  `.claude/rules/**` of the folders above the learner folder.
- `permissions.defaultMode` with `default` starts the folder in the normal (manual) mode, also
  when the user settings select another mode. A permitted tool then runs with no question.
- The hooks of the user settings still run in the learner folder.
- The label of a tool call comes from the `title` in the annotations of the tool. The closed
  row of a call shows `Called tutor`.
- A large paste arrives in the hook input between `pasted_content` tags.

## Concepts

- [Install lingo-loop for Claude Code](/install/claude.md) - what the learner sees
- [Set up the teacher in an Orca bot](/install/bot.md) - what the learner sees in the bot
- [The one teacher](/specifications/one-teacher.md) - the hook and tool seams
