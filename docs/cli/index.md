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
- `tutor move` copies the history of the old product into the memory one time, and does not
  change the old folder.
- `tutor bot install` makes an Orca bot the teacher. It takes `--bot "<name>"` and `--yes`.
  See [the bot setup](/install/bot.md). After that, `tutor init` also repairs the bot.

Each of the four commands accepts `--json`, which prints one object with `ok`, `summary`,
`details` and `action`.

## Commands for a host

The made files start the commands `hook` and `mcp`, and the automation of the bot starts
`nudge check`. A person does not run them. See [the one teacher](/specifications/one-teacher.md).

## Commands of the old product

The root gives each other command name to `src/language_tutor/cli.py`. These commands work
until the old product is removed, and they read and write only the old folders. The old forms
of `init` and `doctor` are gone.
