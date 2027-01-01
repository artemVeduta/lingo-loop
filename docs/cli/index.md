# CLI

The `tutor` command. Its root is `src/lingo_loop/cli.py`, which loads a command only when it
runs.

## Commands for a person

```bash
tutor init
tutor init --provider claude_code --yes
tutor init --provider codex --yes
tutor doctor
tutor move ~/old-tutor-folder
tutor bot install
```

- `tutor init` makes or repairs the learner folder, the memory and the files of the host. It
  shows the plan and asks before a change. The hosts are Claude Code, Codex,
  Hermes, OpenClaw and an installed [bot](/install/bot.md). In the menu, Up and Down move, Space selects, Enter
  continues, and Esc or Ctrl-C stops with no change. With `--provider` and `--yes` it shows no
  menu and asks nothing. It also counts the messages that you typed to Claude Code, Codex,
  OpenCode, Hermes and OpenClaw, for an [import](/privacy.md). With many old messages it can take some seconds longer.
- `tutor doctor` checks the folder, the memory and the files of the host. It gives one line
  for each check and one action for each fault, and ends with an error when a check fails. It
  changes nothing.
- `tutor move` copies the history of version 0.1 into the memory one time, and does not
  change the old folder.
- `tutor bot install` makes an Orca bot the teacher. It takes `--bot "<name>"` and `--yes`.
  See [the bot setup](/install/bot.md). After that, `tutor init` also repairs the bot.

Each of the four commands accepts `--json`, which prints one object with `ok`, `summary`,
`details` and `action`.

## Files of version 0.1

`tutor init` removes the unchanged files that version 0.1 installed. It looks in the folders of
Claude Code, Codex, Hermes and OpenClaw, also of an app that you did not select: in the default
folder and in the folder that the variable of the app names. The plan names each file before
the question. With `--provider` and `--yes` there is no question. See
[From version 0.1](/install/index.md#from-version-01) for what stays.

## Commands for a host

The made files start the commands `hook` and `mcp`, and the automation of the bot starts
`nudge check`. A person does not run them. See [the one teacher](/specifications/one-teacher.md).

