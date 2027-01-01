# Hosts

A host is the program in which the learner talks with the teacher. The new teacher supports
Claude Code, Codex, Hermes, OpenClaw and an Orca bot that runs on Claude Code. From OpenCode it
only imports the messages that the learner typed.

## What a host has

Each host has one folder in `src/lingo_loop/hosts/`. It can have three files: the reader of its
hook input (`events.py`), the reader of its history (`history.py`, with the shared parts in
`hosts/history.py`) and the files that it needs (`setup.py`, with the interface in
`hosts/base.py`). The folder of OpenCode has only `history.py`. Hermes and OpenClaw also have a
`plugin/` folder, and `hosts/plugin_events.py` reads the input of both plugins. A host file has
no teaching rule, no number and no database access.

The readers do not read the compressed session files of Codex (`.jsonl.zst`).

In Claude Code the learner folder has the agent file, the settings with the hooks and the
exclusions, and the entry of the tool server. The start command is `claude` in that folder.

In Codex the learner folder has `AGENTS.md`, the hooks and the project config with the tool
server. Hermes and OpenClaw each have an own profile `english-teacher` with the teaching text,
the plugin and the settings of the teacher.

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

## Proved in Codex, Hermes and OpenClaw

| Fact | Codex 0.180.0 | Hermes Agent v1.1.2 | OpenClaw 2026.12.23 |
|---|---|---|---|
| The model of the test | real | stub | stub |
| One message gets exactly one reply, and both are stored | yes | yes | yes |
| The model gets exactly the four tools of the teacher | not tested | yes | yes |
| The teaching text and the state text are in the request one time | not tested | yes | yes |
| `tutor doctor` and a second `tutor init` find no fault and no change | not tested | yes | yes |
| The import finds a typed message of the default profile | not tested | yes | yes |
| After a compaction, the next message gets a new state text (one trial by hand) | not tested | `/compress` in the local chat | `/compact` in a chat through the gateway |

Also proved:

- Codex: the real run left the config of the person with the same bytes. It ran `codex exec`
  with no trust questions.
- Hermes: the new profile has the model and the key of the default profile.

Not proved:

- A reply of a real model in Hermes and OpenClaw.
- A tool call of a model in Hermes and OpenClaw.
- Telegram, which is tested only with a saved input.
- The automatic compaction of the local chat of OpenClaw.

## Tests with the real hosts

```bash
uv run --extra dev pytest -m real_host --no-cov
```

The tests in `tests/lingo_loop/real_hosts/` need Docker, the network and the two large images
that they name, for Hermes and OpenClaw. The Codex test needs `codex` on the computer. It uses
a real model when Codex is signed in, and else a stub. The usual test run leaves them out.

## Concepts

- [Install lingo-loop for Claude Code](/install/claude.md) - what the learner sees
- [Set up the teacher in an Orca bot](/install/bot.md) - what the bot does, and what is not tested
- [Install lingo-loop for Codex](/install/codex.md) - what the learner sees in Codex
- [Install lingo-loop for Hermes](/install/hermes.md) - the profile in Hermes
- [Install lingo-loop for OpenClaw](/install/openclaw.md) - the profile in OpenClaw
- [The one teacher](/specifications/one-teacher.md) - the hook and tool seams
