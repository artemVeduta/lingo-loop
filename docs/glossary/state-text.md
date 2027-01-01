---
type: Glossary
title: State text
description: The plain text that tells the model what the memory knows about the learner now.
timestamp: 2027-01-01
tags: [teacher, memory]
---

# State text

The **state text** is what a hook gives the model: the day, the last exchange, the newest
unanswered [opener](/glossary/opener.md), the messages that are not checked, the
[items](/glossary/item.md) that return, are open or became learned lately, and the facts. It
also names the AI provider, and the offers that the teacher can make now, such as an import of
old messages or a level test. In the bot, in Hermes and in OpenClaw, the text of a hook also names
the channel, which is the app or Telegram. In the bot, it always gives the opener hour with the time
zone, or says that the learner wants no openers. In the bot, it also tells the teacher to use nothing
from the list of other chats that Orca can put before a message. While the openers are on, it permits
the one notice that the bot can write first. Its first line says that it replaces each older state.
It has a limit in characters and in bytes, because Codex cuts a long output of a hook, and it has no
id.

The code is `src/lingo_loop/memory/state_text.py`.
