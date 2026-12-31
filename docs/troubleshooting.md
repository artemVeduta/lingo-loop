---
type: Reference
title: Troubleshooting
description: Faults of the teacher and of the old product, with recovery steps.
timestamp: 2026-12-31
---

# Troubleshooting

## The teacher

Start with:

```bash
tutor doctor
```

It gives one line for each check and one action for each fault.

### The teacher says that it cannot remember this chat, or cannot reach its notes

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
| The last opener run of the bot failed. | Open the automation in the Orca app and correct the cause. A run that Orca skipped is no failure. |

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

### The teacher says `cannot read` or `not found` for an app

The import continues with the other apps.

- `not found`: the folder or the database of that app is not at its place. When you use the app
  with another folder, set its [variable](/configuration.md) before you start the lesson.
- `cannot read`: the history is there, and nothing in it can be read. Make sure that your user
  can read it. A new version of the app can also have a format that `lingo-loop` does not know.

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

## The old product

The rest of this page is for the commands and skills of version 0.1.

## Migrating from `language-tutor`

Earlier pre-releases were published under the distribution name `language-tutor`. The PyPI distribution is now `lingo-loop` (the Python module and the `tutor` CLI command are unchanged). If you installed the old name, swap it in place:

```bash
uv tool uninstall language-tutor
uv tool install lingo-loop
```

Your config, data, and state directories are untouched — only the wheel name changed.

## Install-time

### `tutor: command not found`
The `uv tool install` bin directory is not on `PATH`. Run `uv tool update-shell` and restart the shell. The default tool bin directory is `~/.local/bin` (Linux/macOS) or `%USERPROFILE%\.local\bin` (Windows); confirm the exact path with `uv tool dir --bin`.

### `ModuleNotFoundError: No module named 'language_tutor'`
You attempted to run from a source checkout without installing dependencies. Run `uv pip install -e ".[dev]"` from the repo root, or install the published CLI with `uv tool install lingo-loop`.

> Note: the distribution is named `lingo-loop` but the Python module is `language_tutor` and the CLI is `tutor`. This split is intentional.

### `pyright` / `ruff` complaints when running from a clone
You are seeing developer tooling output. End users do not need either tool — install the CLI via `uv tool install`. See `CONTRIBUTING.md` for the dev setup.

## Runtime

### `Invalid YAML at <path>`
A YAML file was hand-edited into an invalid state. Move it aside and regenerate defaults:

```bash
mv ~/.config/language-tutor/profile.yaml ~/.config/language-tutor/profile.yaml.bak
tutor setup write
```

Then add your edits again one field at a time.

### The boot context is missing sections
The boot context renders up to six sections (Profile, Session, Due Review, Weak Patterns, Latest Recap, Local Status). If any are absent, the underlying repository is empty (no prior sessions) — this is normal on first run.

### SQLite migration errors
The old database is older than the installed version expects. Close your lessons, copy
`~/.local/state/language-tutor/` (lingo-loop 0.1 history) to another place, then ask for help.

### `LANGUAGE_TUTOR_HOME` not honored
The env var must be set in the shell that launches the host (Claude/Codex/Hermes/OpenClaw), not just the one where you run `tutor` directly. Add it to your shell profile (`~/.zshrc`, `~/.bashrc`) and relaunch the host.

## Host wiring

### Skill does not activate in the host
Confirm the plugin/profile is installed and enabled. Each host's panel/list command:

- Claude: `/plugin`
- Codex: plugins pane
- Hermes: `hermes profile list`
- OpenClaw: plugins panel

Then re-check the install doc's *Verify* section.

### Host loads the plugin but `tutor` itself is unreachable from the host
The host runs the plugin's skill markdown, which invokes `tutor` as an external CLI. If `tutor` is not on the host's `PATH`, the skill will fail. Easiest fix: install the CLI globally with `uv tool install lingo-loop` (puts it in `~/.local/bin`) and ensure your shell's `PATH` is inherited by the host.

## Still stuck

Open a [GitHub Discussion](https://github.com/artemVeduta/lingo-loop/discussions) and include the output of `tutor doctor`, your host and its version, and the OS. Remove private paths first.
