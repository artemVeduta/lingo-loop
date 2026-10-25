---
name: tutor-setup
description: Onboard or edit local language tutor profile and preferences.
---

Run only `tutor` for stateful work. Do not read YAML or SQLite directly.

## Steps

1. Run `tutor setup read --json`.
2. If `profile.native_language` or `profile.target_language` is missing, ask the learner for it, then run `tutor setup write`. Done when both fields are set.
3. If both fields are set and the learner named no change, show profile and preferences as a short list and ask which value to change. Done when the learner names a change (write it) or declines.
4. After any write, run `tutor boot-context --json` and render it.

## Payload schemas (build every request against these)

- `setup read`: no input → emits current `profile` + `preferences`.
- `setup write` input: `{"profile":{"native_language":str,"target_language":str, ...},"preferences"?:{...}}`. Required: `profile.native_language`, `profile.target_language`. Start from the `setup read` shape.
- `boot-context`: no input → render with `tutor render boot-context --json '<output>'`.
