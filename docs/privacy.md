---
type: Reference
title: Privacy
description: What lingo-loop stores about a learner, who gets it, and how to delete it.
timestamp: 2027-01-01
---

# Privacy

`lingo-loop` keeps its data on your computer. It has no telemetry and no account, it opens no
network connection, and no server of the maintainer gets your data.

## Who gets your data

Your data goes only to the AI model that teaches you, and to Telegram when you connect it to the
bot or to the teacher in Hermes or OpenClaw. The bot is the [Orca bot](/install/bot.md). The
model is that of your app, such as Claude Code, and its provider gets what you write and what the
teacher remembers. Read the privacy policy of that provider.

Telegram is optional. Messages in that chat go through Telegram, also when the teacher quotes
your earlier sentences.

The messages that you import go to the same model, also when you typed them to another app.
The teacher gets them when it reads them for your lesson. The teacher names the provider before
an import, when `lingo-loop` knows it.

## What the teacher stores

- each message that you type in the learner folder, to the bot or in the profile of the teacher
  in Hermes or OpenClaw, after the filter;
- the last replies of the teacher, and the texts that the bot wrote first;
- your mistakes, your right uses and the words that it keeps;
- short facts about you, such as interests, goals and stories;
- level results, and settings such as your native language and time zone;
- the messages that you imported, and your words of yes for the import;
- the number of messages that each other AI tool has for an import;
- after `tutor move`, your old answers and mistakes.

The filter puts `[removed]` in the place of secrets that it knows and of large pastes, before
a message is saved. It does not find each secret. The model still gets your message as you
typed it. `tutor move` copies the old history with no filter.

`tutor init` tells you one time that your messages are saved on this computer.

## The profiles and plugins of Hermes and OpenClaw

In Hermes and OpenClaw the teacher has an own profile, `english-teacher`, in
`~/.hermes/profiles/english-teacher` and `~/.openclaw-english-teacher`. When
[`HERMES_HOME` or `OPENCLAW_HOME`](/configuration.md) is set, the profile is below that folder.
Its plugin gives each message and reply of a chat to `tutor` on your computer. It does not tell
persons apart, so connect no other person and no group. When `tutor init` makes the profile of
Hermes, the profile gets a copy of the model and the key of your default profile.

## Messages that you typed to other AI tools

`tutor init` counts the messages that you typed to other AI tools and keeps only the numbers.
For this it reads the histories of Claude Code, Codex, OpenCode, Hermes and OpenClaw on your
computer. Of Hermes it reads each profile but the one of the teacher. Of OpenClaw it reads only
the default profile. It does not change them.

An import needs your yes in the chat. With no yes, no text of these histories goes into the
memory or to the model. An import takes your newest typed messages, up to a limit, from the
apps that you permit. It puts each through the same filter. It leaves out:

- the replies of the AI, and the output of its tools;
- commands, and messages that a program wrote and marked, such as a prompt that Orca or a
  coordinator typed into a terminal;
- the older versions of a message that you changed and sent again in less than
  24 hours;
- the pasted text of a terminal message, when Claude Code marked the paste in its history;
- runs with no person, and the work of subagents;
- group chats of Hermes and OpenClaw;
- messages from temporary folders, from the learner folder and from the folder of Orca bots;
- messages that are very short or very long, have no English of yours, or are mostly
  in letters that are not Latin;
- messages that are there already, and messages that you made the teacher forget.

The rules are in `src/lingo_loop/message_sources.py` and in the `history.py` file of each app
in `src/lingo_loop/hosts/`.

Three kinds of text can pass as typed by you: a prompt of a headless run of a newer OpenCode,
which has no mark for such a run, a prompt that another tool wrote into an interactive
session, and a short paste that the app did not mark.

## Where it is

All of it is in one file, `~/lingo-loop/memory.sqlite3` (with its `-wal` and `-shm` files).
Copies of it can be in `~/lingo-loop/backups/`. `LINGO_LOOP_HOME` changes the folder. Only
your user can read the folder and these files. They are not encrypted.

Your app keeps its own transcript of each chat, and `lingo-loop` does not change or delete it.
Orca and Telegram also keep the chat of the bot. Claude Code keeps its transcripts in its
settings folder, usually `~/.claude`. Codex keeps its sessions in its folder, usually
`~/.codex`. Hermes and OpenClaw keep the chats of the teacher in its profile.

## Delete your data

- In the chat, say "forget that". The teacher names what it will remove. After your yes, it
  removes it from the memory and deletes the copies in `backups/`. When the computer cannot
  clean the file at once, a copy of the text can stay in the file until the next lesson.
  `tutor doctor` names this. The transcript of your app still has the text. For the bot, Orca keeps
  its own chats, and it can show the last reply of one chat to the teacher in another chat; the
  teacher is told not to use it.
- After you remove a message that you name, or its story, a fingerprint of a forgotten message
  stays, and it is not the text. With it, no import brings the message back. A very short
  message keeps none.
- To remove all imported messages, say "forget the messages you imported". The teacher also
  removes what came only from them. This keeps no fingerprint of them, so after a new yes an
  import can take them again.
- To delete all, close your lessons. [Remove the bot](/install/bot.md) and the profiles of the
  teacher in [Hermes](/install/hermes.md) and [OpenClaw](/install/openclaw.md) when you have
  them. Do this first, because a later `tutor init` does not replace a profile when the learner
  folder is gone. Then delete the learner folder:

```bash
rm -r ~/lingo-loop
```

Delete the transcripts of your app, and the chat of the bot, with the tools of that app. A
profile of Hermes or OpenClaw goes with its chats.

## Data of version 0.1

`tutor init` removes the unchanged files that version 0.1 installed in the folders of your apps.
It does not remove your data of version 0.1: the history, `profile.yaml` and
`preferences.yaml` stay. `tutor move` copies your history from them into the memory and leaves
them unchanged.

| System | Folders of version 0.1 |
|---|---|
| Linux | `~/.config/language-tutor/`, `~/.local/share/language-tutor/`, `~/.local/state/language-tutor/` |
| macOS | `~/Library/Application Support/language-tutor/` |
| Windows | `%LOCALAPPDATA%\language-tutor\` |

On Linux, `XDG_CONFIG_HOME`, `XDG_DATA_HOME` and `XDG_STATE_HOME` can move them. When you used
`LANGUAGE_TUTOR_HOME`, they are in that folder. To delete this data, delete these folders. You
cannot get them back, so run `tutor move` first if you want your history. On Linux:

```bash
rm -rf ~/.config/language-tutor ~/.local/share/language-tutor ~/.local/state/language-tutor
```

## Questions

Open a [GitHub Discussion](https://github.com/artemVeduta/lingo-loop/discussions) or, for a
security report, a private advisory in the Security tab of the repository (see `SECURITY.md`).
