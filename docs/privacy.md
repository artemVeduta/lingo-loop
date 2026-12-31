---
type: Reference
title: Privacy
description: What lingo-loop stores about a learner, who gets it, and how to delete it.
timestamp: 2026-12-31
---

# Privacy

`lingo-loop` keeps its data on your computer. It has no telemetry and no account, it opens no
network connection, and no server of the maintainer gets your data.

## Who gets your data

Your data goes only to the AI model that teaches you, and to Telegram when you connect it to
the bot. The model is that of your app, such as Claude Code, and its provider gets what you
write and what the teacher remembers. Read the privacy policy of that provider. This version
has no bot.

## What the teacher stores

- each message that you type in the learner folder, after the filter;
- the last replies of the teacher;
- your mistakes, your right uses and the words that it keeps;
- short facts about you, such as interests, goals and stories;
- level results, and settings such as your native language and time zone;
- after `tutor move`, your old answers and mistakes.

The filter puts `[removed]` in the place of secrets that it knows and of large pastes, before
a message is saved. It does not find each secret. The model still gets your message as you
typed it. `tutor move` copies the old history with no filter.

`tutor init` tells you one time that your messages are saved on this computer.

## Where it is

All of it is in one file, `~/lingo-loop/memory.sqlite3` (with its `-wal` and `-shm` files).
Copies of it can be in `~/lingo-loop/backups/`. `LINGO_LOOP_HOME` changes the folder. Only
your user can read the folder and these files. They are not encrypted.

Your app keeps its own transcript of each chat, and `lingo-loop` does not change or delete it.
Claude Code keeps its transcripts in its settings folder, usually `~/.claude`.

## Delete your data

- In the chat, say "forget that". The teacher names what it will remove. After your yes, it
  removes it from the memory and deletes the copies in `backups/`. When the computer cannot
  clean the file at once, a copy of the text can stay in the file until the next lesson.
  `tutor doctor` names this. The transcript of your app still has the text.
- To delete all, close your lessons and delete the learner folder:

```bash
rm -r ~/lingo-loop
```

Delete the transcripts of your app with the tools of that app.

## The old product

The commands and skills of version 0.1 use other folders, and `tutor move` leaves them
unchanged:

| Data | Default location (Linux / macOS) |
|---|---|
| Profile and preferences | `~/.config/language-tutor/` (lingo-loop 0.1) |
| Learning history | `~/.local/state/language-tutor/` (lingo-loop 0.1) |

On Windows they are below `%APPDATA%` and `%LOCALAPPDATA%`. `LANGUAGE_TUTOR_HOME` changes
them. Delete these folders to delete that data.

The Hermes profile of the old product excludes secrets, sessions, memories, databases, logs and
caches from its package (`hermes-profile/distribution.yaml`).

## Questions

Open a [GitHub Discussion](https://github.com/artemVeduta/lingo-loop/discussions) or, for a
security report, a private advisory in the Security tab of the repository (see `SECURITY.md`).
