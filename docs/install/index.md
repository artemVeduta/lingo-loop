# Install

Guides for each host. All hosts that use one learner folder have one memory.

- [Install lingo-loop for Claude Code](/install/claude.md) - Set up the teacher in Claude Code.
- [Set up the teacher in an Orca bot](/install/bot.md) - Make a bot the teacher, which can write first.
- [Install lingo-loop for Codex](/install/codex.md) - Set up the teacher in Codex.
- [Install lingo-loop for Hermes](/install/hermes.md) - Set up the teacher in a profile of Hermes.
- [Install lingo-loop for OpenClaw](/install/openclaw.md) - Set up the teacher in a profile of OpenClaw.

# From version 0.1

`tutor init` removes the unchanged files that version 0.1 installed: its skills, its plugin
files and its Hermes profile files. It looks in the folders of Claude Code, Codex, Hermes and
OpenClaw, also when you select only one app. It names each file and asks before it removes.
With `--provider` and `--yes` it does not ask.

These stay:

- a file that you changed, a link, and a file that cannot be read. `tutor init` names each one
  with one line, and also a folder that it cannot open;
- your history, `profile.yaml` and `preferences.yaml`. See [privacy](/privacy.md);
- the plugin lists of the apps. That step is for you, and the page of each app names it.

It removes nothing when it finds no supported app, when you select none, or when it cannot set
up any selected app.

To copy your history into the new teacher, run the `tutor move` command that `tutor init` names.
