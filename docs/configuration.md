---
type: Reference
title: Configuration
description: The settings of the teacher, and the files and variables of the old product.
timestamp: 2026-12-31
---

# Configuration

## The teacher

You change the teacher in the chat, with a sentence: your native language, your target level,
your time zone, and if you want fewer or more corrections. It has no configuration file.

For the [Orca bot](/install/bot.md), you also tell it in the chat at which hour it writes
first, or that it must not write first. A city or a local time that you tell sets the time zone.
When "don't write to me" is the first message of a new chat, it is stored with your next
message.

| Variable | Effect |
|---|---|
| `LINGO_LOOP_HOME` | The learner folder. The default is `~/lingo-loop`. |
| `CLAUDE_CONFIG_DIR` | The settings folder of Claude Code. `tutor init` excludes its global rules from the learner folder, and the import reads its history there. The default is `~/.claude`. |
| `CODEX_HOME` | The folder of Codex. The import reads its history there, and the teacher reads the AI provider and names your global rules file. The default is `~/.codex`. |
| `HERMES_HOME` | The folder of Hermes. The profile of the teacher is in it, and the import reads the history there. It can also name one profile. The default is `~/.hermes`. |
| `XDG_DATA_HOME` | The data folder that has the history of OpenCode, for the import. The default is `~/.local/share`. |
| `OPENCLAW_HOME` | The home folder of OpenClaw. The profile of the teacher is below it, and the import reads the history there. The default is your home folder. |
| `OPENCLAW_STATE_DIR` | It takes the place of the own profile of the teacher in OpenClaw. Do not set it for the teacher: `tutor init` does not set up OpenClaw with it. |
| `OPENCLAW_CONFIG_PATH` | It takes the place of the config of the own profile in OpenClaw. Do not set it for the teacher: `tutor init` does not set up OpenClaw with it. |

`tutor init` writes the files of Claude Code and Codex in the learner folder, and those of
Hermes and OpenClaw in their own profile `english-teacher`. Only the settings of Claude Code and
of the bot select a model and an effort. Do not edit the made files: `tutor init` makes them
again, and keeps your changed file with the ending `.old`. In `config.yaml` of Hermes and
`openclaw.json` of OpenClaw it sets only the keys of the teacher, and your other keys stay. The files of the bot are in the folder of the bot, and
`tutor bot install` writes them. The limits and word counts are in
`src/lingo_loop/memory/numbers.py`.

## The old product

The rest of this page is for the commands and skills of version 0.1.

## File locations

Resolved by [`platformdirs`](https://pypi.org/project/platformdirs/) under the application name `language-tutor`:

| File | Default path (Linux / macOS) | Purpose |
|---|---|---|
| `profile.yaml` | `~/.config/language-tutor/profile.yaml` | Who you are: languages, level, interests, constraints |
| `preferences.yaml` | `~/.config/language-tutor/preferences.yaml` | How sessions run: length, intensity, verbosity |
| `history.sqlite3` | `~/.local/state/language-tutor/history.sqlite3` | Learning history, SRS schedule, vocab |

On Windows the paths follow `%APPDATA%\language-tutor\` and `%LOCALAPPDATA%\language-tutor\`.

> The on-disk app folder name is `language-tutor` (matching the Python module path). The distribution name on PyPI will be `lingo-loop`. Both refer to the same project.

## Environment variables of the old product

| Variable | Effect |
|---|---|
| `LANGUAGE_TUTOR_HOME` | Override the resolved root. The CLI uses `$LANGUAGE_TUTOR_HOME/config`, `.../data`, `.../state` instead of platform defaults. Useful for sandboxing or per-project profiles. |

The tutor CLI itself makes no network calls. The AI host (Claude, Codex, Hermes, OpenClaw) supplies the LLM and uses its own credentials. The only host-side env var declared by a shipped manifest today is `ANTHROPIC_API_KEY` (Hermes profile), which the host reads — not the tutor.

## `profile.yaml`

Schema (see `LearnerProfile` in `src/language_tutor/schemas.py`):

```yaml
schema_version: 1
native_language: en          # ISO 639-1 code or free-form string
target_language: uk          # language you are learning
level_target: A1             # CEFR level you aim for
interests: []                # list[str] — topical seeds for content
constraints: []              # list[str] — things to avoid or accommodate
created_at: 2026-05-24T00:00:00+00:00
updated_at: 2026-05-24T00:00:00+00:00
```

Defaults if the file is absent: `en → uk`, `level_target: A1`, empty `interests` and `constraints`. Run `tutor setup write` to generate the file with current defaults.

## `preferences.yaml`

Schema (see `LearnerPreferences`):

```yaml
schema_version: 1
session_length: 10           # minutes, 1..60
review_intensity: normal     # one of: light | normal | heavy
feedback_verbosity: concise  # one of: concise | standard | detailed
transliteration_tolerance: false   # true: accept transliterated input
ascii_fallback: false              # true: render without non-ASCII glyphs
streak_grace_days: 1               # 0..14
updated_at: 2026-05-24T00:00:00+00:00
```

`transliteration_tolerance` defaults to `true` for non-Cyrillic target languages and `false` for `uk`/`ru`/`bg`/`sr`.

## Overriding configuration

There are three ways to change config, in order of preference:

1. **Edit the YAML files directly.** The next old command reports a file that does not parse.
2. **`tutor setup write`** — regenerates files from defaults; existing fields you have set are preserved where possible.
3. **`LANGUAGE_TUTOR_HOME=/tmp/sandbox tutor ...`** — point the entire config/data/state tree at a different root for a one-off run.
