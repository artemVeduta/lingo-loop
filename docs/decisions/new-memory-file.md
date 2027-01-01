---
type: Decision
title: A new memory file
description: One new SQLite file stores events only, code computes the schedule, and the old database is only a source.
timestamp: 2026-12-31
tags: [memory, sqlite, migration]
---

# A new memory file

## Context

The old product had a profile file, a preferences file and a database with tables for
sessions, cards and schedules. Its stored schedule state could differ from the history that
made it. The new teacher has no session and no card drill.

## Decision

- One file, `memory.sqlite3` in the learner folder, has all learner data. There is no profile
  file and no preferences file.
- The file stores what occurred: messages, uses of forms, words, facts, level results,
  settings and the last texts of the teacher.
- Code computes what follows from these rows, such as the learner state. A change of a number
  then applies to all old rows with no migration.
- Only `tutor init` makes the file or changes its structure, and it makes a copy before a
  change. A hook and a tool never make a file or a folder.
- The structure has one version number in the file. A program with another number writes
  nothing.
- The database of the old product is only a source. `tutor move` copies it one time and never
  changes it.

## Alternatives

- **Migrate the old database.** Rejected: its tables describe sessions and cards, and the new
  teacher has neither. No compatibility with the old product is necessary.
- **Store each next return date and state.** Rejected: a second source of truth that can
  differ from the history.

## Consequences

- An old program does not read or write the new file.
- The old commands still write to the old folder, and those later writes do not move.
- SQLite in its write-ahead log mode is safe only when all programs that use the file run on
  one system kernel.

# Amendments

<!-- Append dated entries; never rewrite the decision above. -->

### 2026-12-31 — A mark for an open cleanup

After a delete the file is written again and its log is emptied, so that no copy of the text
stays. When another program holds the file at that moment, the rows are gone and the copy is not.

- The answer follows the rows, so it is "forgotten".
- The delete sets a mark in the file, the SQLite number `application_id`. The next `remember` or
  `forget` finishes the cleanup and removes the mark. The structure keeps its version.
- `tutor doctor` reports an open cleanup.
- Each delete sets a new number, and a cleanup removes only the number that it saw. So the mark of
  a delete that comes during a cleanup stays.

Rejected: a separate answer for this state, because the learner can do nothing with it.

### 2026-12-31 — A sign for an explained form

The table of items stores a sign that the teacher explained the form. The structure step
`memory/steps/002.sql` adds it. A pointer to a form that nobody explained is a riddle, and only
the teacher knows what it explained, so code cannot compute the sign from the other rows.

- The teacher reports it with a mistake in `remember`. It is never cleared.
- An explanation that the old product stored does not set it.

### 2026-12-31 — A fingerprint of a forgotten message

A forgotten message can still be in the history of another tool. An import must not bring back
what the learner made the teacher forget. The structure step `memory/steps/003.sql` adds a
fingerprint to the messages.

- A message that the learner removes by name or with its story keeps a hash of its filtered
  text, unless it is very short (`memory/text_filter.py` → `fingerprint`). An import skips a
  text with a stored hash.
- "Forget the messages you imported" deletes their rows and keeps no fingerprint of them.
- The same story in other words is not recognised.

Rejected: to keep the text, because the learner asked to remove it.

### 2026-12-31 — The bot install and the turn of a foreign run

A learner can start with a bot and no other app. `tutor bot install` thus also makes the file and
changes its structure, with the same copy before a change, because it uses the same path as
`tutor init`. A hook and a tool still never make a file or a folder.

The structure step `memory/steps/004.sql` adds the turn `other` to the chats. A run or a person
that is not of the lesson can also start a turn in a bot chat. The teacher answers it, but the
reply is not stored, because it is not a part of the lesson.

### 2026-12-31 — The old commands are removed

The program has no command of version 0.1 now, so it does not write to the old folder. The old
database stays a source for `tutor move` only, and `tutor init` never removes it.
