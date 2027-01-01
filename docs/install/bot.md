---
type: Reference
title: Set up the teacher in an Orca bot
description: How a person makes an Orca bot the teacher, what it does, and how to remove it.
timestamp: 2027-01-01
---

# Set up the teacher in an Orca bot

The bot is the same teacher with the same memory, and it can write to you first. You need
[Orca](https://github.com/stablyai/orca), Claude Code and the `tutor` program of
[the Claude Code install](/install/claude.md). The bot runs on this computer, so it is silent
when the computer is off.

## Make the bot

1. In the Orca app, select + in the section Bots, then New bot.
2. Give it the name English Teacher and select the agent Claude Code.
3. Select Create. When an agent in Orca makes the bot for you, accept its card first.

Use a new bot only for the lessons.

## Install

```bash
tutor bot install
```

The command shows the files that it will write and asks one time. `tutor bot install --yes`
does not ask. For a bot with another name, add `--bot "My Teacher"` the first time. After
that, the learner folder keeps the id of the bot, so you can give the bot a new name.
When your learner folder is not `~/lingo-loop`, set `LINGO_LOOP_HOME` for this command too, else the
bot gets a second, empty memory.

The command writes `SOUL.md`, `.claude/agents/teacher.md`, `.claude/settings.local.json` and
`.mcp.json` in the folder of the bot. A file that had another text stays beside the new one,
for example as `SOUL.md.old`. The command does not write the other files of Orca. It also sets
the model of the bot and makes one automation with the name `lingo-loop opener`.

## Your steps

The command prints the time zone and the hour at which the bot writes first. To change them,
tell your teacher your city or a better hour. Then do the steps that the command shows:

1. Share the bot with nobody: leave "Who can ask" in its settings empty.
2. Turn off "Look around" and "Memory upkeep" in its settings.
3. When Orca did not set the model, select the model and the effort that the command names.
4. When the automation of the bot is turned off, turn it on in Orca.
5. Send `/clear` in the Home Chat of the bot, which starts a new one. Then write `hi`.

Do the last step again after each later run that changed a file, and in the Telegram chat too.

## What the bot does

It teaches in the chat as the teacher of Claude Code does. It can also write first: one short
text with one question. A timer of Orca starts a check each hour, and the check starts no
model. The bot does not write:

- before you wrote one time in the bot chat;
- at another time than your opener hour or the hour after it, or on a day on which you wrote;
- a second time on one day;
- when it has no open story, pattern or word;
- when you do not answer: it waits longer each time, and then it stops;
- when you told it not to write. When this is the first message of a new chat, the wish is
  stored with your next message, so write one more.

The rules are in `src/lingo_loop/memory/openers.py`. When another person writes to the bot, it
says that the bot is private, and it saves no message of that person and no reply to them.

The command permits the four tools of the teacher, so a memory call asks for no permission. A
plugin of Claude Code that you install later can change the teacher. `tutor doctor` names it,
and `tutor init` turns it off in the folder of the bot.

## Telegram

Connect Telegram in the settings of the bot, turn topics off, and run `tutor bot install`
again. Do the same after you remove Telegram. With topics on, Orca makes a new topic for `/clear`
and gives it to the teacher as normal text, so it starts no clean chat: turn topics off. Messages
in that chat go through Telegram, also when the teacher quotes your earlier sentences. See
[privacy](/privacy.md).

## Not tested

- What the chat of Orca shows of a memory call.
- What you see when the bot writes first: the alert and the unread mark.
- A first message from the bot in Telegram. A first chat there was tested: your messages arrive and
  get a reply.

## Check

`tutor doctor` checks the bot, its files, its automation and the last run of the automation.
`tutor init` repairs the files and the automation. See [troubleshooting](/troubleshooting.md).

## Remove the bot

1. Find the automation `lingo-loop opener` and remove it with its id:

   ```bash
   orca automations list
   orca automations remove <id>
   ```

2. Set the model of the bot back:

   ```bash
   orca bot set --bot "English Teacher" --model default --effort default
   ```

   On Linux, the program is `orca-ide` outside an Orca terminal.

3. In the folder of the bot, below `~/.orca/bots/`, delete `SOUL.md`,
   `.claude/agents/teacher.md`, `.claude/settings.local.json` and `.mcp.json`. When a file has
   a copy with the ending `.old`, give the copy the old name.
4. Delete the file `bot.json` in the learner folder. While it is there, `tutor init` sets up
   the bot again.

   ```bash
   rm ~/lingo-loop/bot.json
   ```

5. If you do not need the bot any more, delete it in the Orca app.

Your memory stays. To delete it, see [privacy](/privacy.md).
