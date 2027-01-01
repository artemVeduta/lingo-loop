# lingo-loop

> Learn English with one teacher in your AI assistant, with a local memory and no telemetry.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/artemVeduta/lingo-loop/actions/workflows/ci.yml/badge.svg)](https://github.com/artemVeduta/lingo-loop/actions/workflows/ci.yml)

<!-- TODO(oss-baseline-assets): record top-level demo cast and render gif via agg, then restore the image + cast links below.
     Until the assets land, omit them to avoid broken-image rendering on GitHub. -->
*(Demo recording pending.)*

## What it is

An English teacher in your AI assistant. You write anything, and it answers as a teacher: it
finds a real mistake, explains it in simple words, gives you one thing to write, and remembers
for the next time. You select no mode and manage no memory.

- **Local memory.** What it remembers is in one folder on your computer.
- **No telemetry.** Your data goes only to the AI model that teaches you, and to Telegram when
  you connect it to the bot or to the teacher in Hermes or OpenClaw.
- **One memory in your apps.** The teacher runs in Claude Code, Codex, Hermes and OpenClaw, and
  in an Orca bot that can write to you first.

## Quick start

> You need [`uv`](https://docs.astral.sh/uv/) and one of the apps. These steps use Claude Code.
> The new teacher is not in a release yet, so install it from source.

```bash
# 1. Install
uv tool install "git+https://github.com/artemVeduta/lingo-loop"

# 2. Set up the teacher
tutor init

# 3. Open the folder and write anything
cd ~/lingo-loop && claude
```

Claude Code asks if you trust the folder. Select "Yes, I trust this folder".

If you used version 0.1, read [From version 0.1](docs/install/index.md#from-version-01).

`tutor doctor` checks the teacher. Full page: [`docs/install/claude.md`](docs/install/claude.md).

## Orca bot

Make a bot with the name "English Teacher" in Orca, then run `tutor bot install`. Full page:
[`docs/install/bot.md`](docs/install/bot.md).

## Other hosts

`tutor init` also sets up these apps. Each page has the start command and the limits.

- Codex — [`docs/install/codex.md`](docs/install/codex.md)
- Hermes — [`docs/install/hermes.md`](docs/install/hermes.md)
- OpenClaw — [`docs/install/openclaw.md`](docs/install/openclaw.md)

## How it works

You write in your app. The teacher answers, and `lingo-loop` saves what you wrote and what the
teacher noticed in one file on your computer. The next lesson starts from there.

For developers: [the specification](docs/specifications/one-teacher.md).

## Privacy

Each message that you type to the teacher is saved on your computer. You can delete it
at any time. See [privacy](docs/privacy.md).

## Roadmap

Tracked publicly on GitHub:

- [Milestones](https://github.com/artemVeduta/lingo-loop/milestones) — versioned scope.
- [Projects](https://github.com/artemVeduta/lingo-loop/projects) — in-flight work.
- [Discussions](https://github.com/artemVeduta/lingo-loop/discussions) — propose ideas before they become issues.

## Contributing

Pull requests welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for dev setup, branch naming, commit conventions, and the DCO sign-off policy.

## License

[MIT](LICENSE) © 2026 Artem Veduta
